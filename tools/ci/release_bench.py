"""Run the single S21 release check. Only the two digest inputs select images.

The runner uses the standard library. Installed code and the tracked harness
meet inside the isolated image. No report or previous output supplies commands.
"""
from __future__ import annotations

import argparse
import base64
import datetime
import json
import os
import platform
import re
import signal
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.bench import release_record as rr, release_speed as speed  # noqa: E402

PROBE = """\
import base64,hashlib,json,os,platform,sys
from pathlib import Path
def raw(name):
    f=Path(name)
    if not f.resolve().is_relative_to('/app') or f.is_symlink():
        raise ValueError('member')
    return f.read_bytes()
def sha(name):
    return hashlib.sha256(raw(name)).hexdigest()
def encode(name):
    return base64.b64encode(raw(name)).decode()
m=json.loads(raw('catalog/manifest.json'))
rows=[]
for item in m['files']:
    name=item['path']
    data=raw(name)
    rows.append(dict(path=name,size=len(data),sha256=hashlib.sha256(data).hexdigest()))
print(json.dumps(dict(manifest=encode('catalog/manifest.json'),lock=encode('requirements.lock'),
    expectations=encode('tools/bench/expected_results.json'),version=m['version'],members=rows,
    effective=[os.geteuid(),os.getegid()],machine=platform.machine(),executable=sys.executable,
    python=dict(implementation=platform.python_implementation(),version=platform.python_version()),
    workdir=os.getcwd(),proof_inputs={p:sha(p) for p in sys.argv[1:-1]},
    goldens=dict(sha256=sha(sys.argv[-1]),count=len(json.loads(raw(sys.argv[-1]))['cases'])))))
"""
SLOTS = """\
from tools.errors import failure_code_proof as p
import hashlib,json
slots=[p.expected(*slot) for slot in p._slots()]
print(json.dumps([hashlib.sha256((json.dumps(r,sort_keys=True,separators=(',',':'))+'\\n').encode()).hexdigest()
                  for r in slots]))
"""
MOUNT = """\
import hashlib,json,os,sys
from pathlib import Path
root=Path('/app')
folder=Path('/out')/sys.argv[1]
if (os.getuid(),os.getgid())!=(10001,10001) or list(Path('/out').iterdir()):
    sys.exit(1)
folder.mkdir(parents=True)
(folder/'probe.new').write_bytes(b'ready')
(folder/'probe.new').rename(folder/'probe')
hashes={}
for name in ('tools/bench','fixtures/charts'):
    for path in (root/name).rglob('*'):
        if path.is_file():
            hashes[str(path.relative_to(root))]=hashlib.sha256(path.read_bytes()).hexdigest()
hashes['descriptor']=hashlib.sha256(Path('/run-input.json').read_bytes()).hexdigest()
print(json.dumps(hashes))
"""


def utc():
    return datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_inputs(env):
    event, head = env["EVENT_NAME"], env["HEAD_SHA"]
    rr.require(rr.COMMIT.fullmatch(head) and "DECLARED_UPDATE" not in env, "inputs")
    for key in ("GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT"):
        rr.require(re.fullmatch("[1-9][0-9]*", env[key]), "run")
    base = env.get("BASE_SHA")
    candidate, baseline = env.get("CANDIDATE"), env.get("BASELINE")
    if event == "pull_request":
        rr.require(rr.COMMIT.fullmatch(base or "") and not candidate and not baseline, "base")
        candidate = baseline = rr.REPOSITORY + ":" + base
    else:
        rr.require(event == "workflow_dispatch" and not base and rr.REFERENCE.fullmatch(candidate or "")
                   and rr.REFERENCE.fullmatch(baseline or ""), "dispatch")
    return dict(event=event, base_commit=base or None, check_commit=head, run_id=int(env["GITHUB_RUN_ID"]),
                run_attempt=int(env["GITHUB_RUN_ATTEMPT"]), purpose=rr.purpose(candidate, baseline)), {
                    "candidate": candidate, "baseline": baseline}


def job_rails(root=ROOT):
    from ci.checks import run_rails_job_definitions as runner

    for name in ("bench_math_transport", "slo_verify"):
        rr.same(runner.validate(root / f"ci/jobs/{name}.yml")["rails"], rr.RAILS, "rails")
    return rr.RAILS.copy()


def install(path, data, staging=None):
    """Atomically publish without replacing another writer's file.

    A failed write removes its own fragment. ``staging`` keeps the fragment of
    a killed process out of the destination too. It is on the same file system.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.NamedTemporaryFile(dir=staging or path.parent, delete=False)
    try:
        with tmp:
            tmp.write(data)
        os.chmod(tmp.name, 0o644)
        os.link(tmp.name, path)
    finally:
        os.unlink(tmp.name)


def export(check, dest):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT)
    rr.require(git("rev-parse", "HEAD").decode().strip() == check, "head")
    files = rr.check_files()
    tree = git("ls-tree", "-rz", check, "--", *rr.CHECK_PATHS)
    tracked = {}
    for line in tree.split(b"\0")[:-1]:
        meta, name = line.decode().split("\t")
        mode, kind, oid = meta.split()
        rr.require(kind == "blob" and mode in ("100644", "100755"), "export")
        data = git("cat-file", "blob", oid)
        tracked[name] = dict(sha256=rr.digest(data), size=len(data))
        if name.startswith(("tools/bench/", "fixtures/charts/")):
            install(dest / name, data)
    rr.same(files, tracked, "checkout")
    return files


def grant_access(leaf, *, read_only=False):
    # Linux POSIX ACL xattr v2. Only the named UID has service access to
    # this one bind root. The host owner can read the service's descendants.
    def acl(uid, permissions):
        entries = [(1, 7, -1), (2, permissions, uid), (4, 0, -1), (16, permissions, -1), (32, 0, -1)]
        return struct.pack("<I", 2) + b"".join(struct.pack("<HHi", *e) for e in entries)
    os.setxattr(leaf, "system.posix_acl_access", acl(10001, 5 if read_only else 7))
    if read_only:
        return
    os.setxattr(leaf, "system.posix_acl_default", acl(os.getuid(), 7))


def default_runner(argv, timeout):
    return subprocess.run(argv, capture_output=True, timeout=timeout)


def new_step(kind, role, part, number):
    return dict(kind=kind, role=role, part=part, number=number, external=None, fault=None, refusals=[],
                state=None, container=None, create=None, start=None, attach=None, wait=None, inspect=None,
                cleanup=None, daemon=None, command_sha256=None, verdict=None)


def container_argv(image, command, mounts):
    rr.require(rr.REFERENCE.fullmatch(image), "reference")
    args = ["create", "--init", "--network", "none", "--read-only", "--cap-drop", "ALL", "--tmpfs", "/tmp"]
    for key, value in rr.RAILS.items():
        args += ["-e", f"{key}={value}"]
    for destination, path in mounts.items():
        rr.require(path.is_absolute() and "," not in str(path), "mount")
        access = "" if destination == "/out" else ",readonly"
        args += ["--mount", f"type=bind,src={path},dst={destination}{access}"]
    return [*args, image, *command]


def observe(raw, timeout, kill):
    return dict(status=raw["Status"], running=raw["Running"], exit_code=raw["ExitCode"], oom=raw["OOMKilled"],
                error="runtime" if raw["Error"] else None, started_at=raw["StartedAt"], finished_at=raw["FinishedAt"],
                started=bool(raw["StartedAt"] and not raw["StartedAt"].startswith("0001-")), timeout=timeout, kill=kill)


class Stopped(Exception):
    """A classified ending. Finalize the record."""


class Driver:
    def __init__(self, context, references, output, scratch, runner=default_runner):
        self.output, self.scratch, self.runner = output, scratch, runner
        self.references = references
        self.start = time.monotonic_ns()
        self.run = dict(**context, requested=dict(references), started_at_utc=utc(), schema_version=rr.RUN_SCHEMA,
                        steps=[], images={},
                        expected_counts=rr.EXPECTED, check_files={}, rails=rr.RAILS, copies=[],
                        environment=dict(machine=platform.machine(), os=platform.system(), kernel=platform.release(),
                                         affinity=len(os.sched_getaffinity(0)), order=speed.ORDER, timeout_minutes=120))
        self.rows = []
        self.export = scratch / "check"
        self.failed = None
        self.step = None

    def keep(self, path, data):
        """The one way into the record."""
        install(path, data, self.scratch)

    def begin_record(self):
        # The first file. It says whose record this is if no manifest follows.
        self.keep(self.output / "dispatch.json", rr.canonical({key: self.run[key] for key in rr.DISPATCH}))

    def docker(self, *args, timeout=60):
        return self.runner(["docker", *args], timeout)

    def begin(self, kind, role, part="limits", number=0):
        self.step = new_step(kind, role, part, number)
        self.run["steps"].append(self.step)
        return self.step

    def latch(self, part, cause="program"):
        if part and not self.failed:
            self.failed = part
            s = self.step
            print(f"RELEASE_FAILURE step={s['kind']} role={s['role']} part={part} cause={cause}", flush=True)

    def conclude(self, *, fault=None, external=None, keep=False):
        s = self.step
        s["fault"], s["external"] = fault, external
        part, reason = rr.ending(s)
        s["verdict"] = "FAIL" if part else "NOT_JUDGED" if reason else "PASS"
        self.latch(part, fault or "program")
        if (reason or part) and not keep:
            raise Stopped

    def interruption(self, reason):
        if self.step and self.step["verdict"] is None:
            try:
                self.conclude(external=reason)
            except Stopped:
                return
        self.begin("interruption", "check")
        self.conclude(external=reason, keep=True)

    def container(self, image, command, mounts=None, *, timeout=300):
        s = self.step
        s["command_sha256"] = rr.digest(rr.canonical(command))
        created = self.docker(*container_argv(image, command, mounts or {}))
        s["create"] = created.returncode
        cid = created.stdout.decode().strip()
        if created.returncode or not rr.SHA.fullmatch(cid):
            self.conclude(external="mount" if mounts else "docker")
        s["container"] = cid
        timeout_hit, kill, result = False, None, None
        try:
            try:
                result = self.docker("start", "-a", cid, timeout=timeout)
                s["attach"] = result.returncode
            except subprocess.TimeoutExpired:
                timeout_hit, kill = True, "deadline"
                self.docker("kill", cid)
            except KeyboardInterrupt:
                kill = "runner"
                self.docker("kill", cid)
            if result is not None and s["kind"] == "bench":
                for line in result.stderr.decode(errors="replace").splitlines():
                    if line.startswith("BENCH_"):
                        s["refusals"].append(rr.bounded_code(line))
            # Never block on 'wait' for a container that did not start.
            inspected = self.docker("inspect", "--format", "{{json .State}}", cid)
            s["inspect"] = inspected.returncode
            if inspected.returncode:
                self.conclude(external="unattributed")
            state = observe(json.loads(inspected.stdout), timeout_hit, kill)
            s.update(state=state, start=state["started"], daemon=True)
            self.latch(rr.confirmed_failure(s))
            if not state["started"]:
                self.conclude(external="never_started")
            if state["running"] and not kill:
                kill = "attach"
                self.docker("kill", cid)
            waited = self.docker("wait", cid, timeout=30)
            if waited.returncode == 0:
                s["wait"] = int(waited.stdout)
                self.latch(rr.confirmed_failure(s))
            inspected = self.docker("inspect", "--format", "{{json .State}}", cid)
            s["inspect"] = inspected.returncode
            if not inspected.returncode:
                state = observe(json.loads(inspected.stdout), timeout_hit, kill)
                s["state"] = state
                self.latch(rr.confirmed_failure(s))
            if kill in ("runner", "attach"):
                self.conclude(external="runner" if kill == "runner" else "unattributed")
            if inspected.returncode or state["running"] or s["wait"] != state["exit_code"]:
                self.conclude(external="unattributed")
            if timeout_hit or state["oom"]:
                self.conclude(fault="program")
            if not state["exit_code"] and s["attach"]:
                self.conclude(external="unattributed")
            return result
        finally:
            try:
                s["cleanup"] = self.docker("rm", "-f", cid).returncode
            except (OSError, subprocess.SubprocessError):
                s["cleanup"] = -1

    def call(self, kind, command, *, part="limits", number=0, mounts=None, timeout=300):
        self.begin(kind, self.role, part, number)
        return self.container(self.identity["image"], [rr.PYTHON, *command], mounts, timeout=timeout)

    def check(self, result, operation=None):
        if result.returncode or self.step["state"]["exit_code"]:
            self.conclude(fault="program")
        try:
            value = operation(result.stdout) if operation else None
        except (ValueError, IndexError, KeyError, TypeError, AttributeError):
            self.conclude(fault="contradiction" if result.stdout else "missing_result")
        self.conclude()
        return value

    def pull(self, role):
        s = self.begin("pull", role)
        requested = self.references[role]
        base = self.run["base_commit"]
        ref = self.run["images"]["candidate"]["image"] if base and role == "baseline" else requested
        s["command_sha256"] = rr.digest(rr.canonical(["pull", ref]))
        if self.docker("pull", ref, timeout=600).returncode:
            self.conclude(external="registry")
        inspected = self.docker("image", "inspect", ref)
        if inspected.returncode:
            self.conclude(external="docker")
        s["daemon"] = True
        try:
            info, = json.loads(inspected.stdout)
            resolved, = [x for x in info["RepoDigests"] if rr.REFERENCE.fullmatch(x)]
            rr.require(ref == resolved or ref == f"{rr.REPOSITORY}:{base}", "digest")
            labels = info["Config"]["Labels"]
            commit = labels["org.opencontainers.image.revision"]
            selected = {key: labels[key] for key in ("org.opencontainers.image.source", "org.opencontainers.image.revision",
                        "hde.release.source_commit", "hde.release.lock_sha256", "hde.release.packaged_manifest_sha256",
                        "hde.release.release_id")}
            rr.require(info["Os"] == "linux" and info["Architecture"] == "amd64"
                       and info["Config"]["User"] == "10001:10001" and info["Config"]["WorkingDir"] == "/app"
                       and not info["Config"].get("Entrypoint") and rr.COMMIT.fullmatch(commit)
                       and (not base or commit == base), "config")
        except (ValueError, KeyError, TypeError, AttributeError):
            self.conclude(fault="contradiction")
        self.conclude()
        return dict(image=resolved, requested=requested, source_commit=commit, labels=selected,
                    os=info["Os"], architecture=info["Architecture"], user=info["Config"]["User"])


    def bind(self, role):
        self.role = role
        image = self.identity = self.pull(role)
        self.run["images"][role] = image
        folder = self.output / "images" / role
        probe = self.call("identity", ["tools/ci/release_image.py", "probe", "--identity"])
        def parse_probe(raw):
            value = json.loads(raw, object_pairs_hook=rr.unique)
            rr.keys(value, "release_id lock_sha256 packaged_manifest_sha256")
            rr.require(all(rr.SHA.fullmatch(x) for x in value.values()), "probe")
            return value
        image["probe"] = self.check(probe, parse_probe)

        def unpack(raw):
            facts = json.loads(raw, object_pairs_hook=rr.unique)
            for key, name in (("manifest", "manifest.json"), ("lock", "requirements.lock"),
                              ("expectations", "expected_results.json")):
                self.keep(folder / name, base64.b64decode(facts.pop(key), validate=True))
            image.update(facts)
            image["expectations_sha256"] = rr.fingerprint(folder / "expected_results.json")["sha256"]
            rr.verify_labels(image, self.run["base_commit"])
            rr.require(image["probe"]["release_id"] == rr.fingerprint(folder / "manifest.json")["sha256"], "release")
        self.check(self.call("manifest", ["-c", PROBE, *rr.PROOF_INPUTS, rr.GOLDENS]), unpack)
        self.check(self.call("sanity", ["scripts/release_id_recompute.py", "--check-manifest-only"]))

        def parse_inventory(raw):
            value = json.loads(raw, object_pairs_hook=rr.unique)
            rr.keys(value, "distributions prefix base_prefix")
            rr.require(isinstance(value["distributions"], list) and value["prefix"] == "/opt/venv"
                       and value["base_prefix"] != value["prefix"], "inventory")
            return value
        inventory = self.check(self.call("inventory", ["tools/ci/release_image.py", "probe", "--installed"],
                                         part="installed"), parse_inventory)
        result = self.call("installed", ["tools/ci/requirements_lock.py", "installed", "--mode", "exact"], part="installed")
        expected = f"INSTALLED_SET_OK:exact:{len(inventory['distributions'])}\n".encode()
        ok = result.stdout == expected and result.returncode == 0
        self.keep(folder / "installed.json", rr.canonical(dict(**inventory, result="PASS" if ok else "FAIL")))
        self.check(result, lambda _: rr.require(ok, "inventory"))

        def golden(raw):
            data = json.loads(raw, object_pairs_hook=rr.unique)
            g = image["goldens"]
            rr.require(data["ok"] is True and data["mismatches"] == [] and data["goldens_sha256"] == g["sha256"]
                       and data["candidate_release_id"] == image["probe"]["release_id"]
                       and len(data["cases"]) == g["count"] and all(c["outcome"] == "match" for c in data["cases"]),
                       "goldens")
            g.update(result="PASS", config_id=data["config_id"])
            rr.verify_image(folder, image, self.run["base_commit"])
        self.check(self.call("goldens", ["tools/config/generate_config_artifacts.py", "--compare-goldens", "/app"]), golden)
        self.keep(folder / "identity.json", rr.canonical(image))

    def proofs(self):
        self.role = "candidate"
        self.identity = self.run["images"][self.role]
        folder = self.output / "failure_codes"
        slots = self.check(self.call("expectations", ["-c", SLOTS], part="failure_codes"), json.loads)
        expected = dict(inputs=self.identity["proof_inputs"], slots=slots)
        self.keep(folder / "expected.json", rr.canonical(expected))
        command = ["-m", "tools.errors.failure_code_proof"]
        image = ["--image", self.identity["image"]]
        for n in (1, 2):
            dest = folder / f"{n:02}"
            record = dest / "record.json"
            result = self.call("proof", [*command, "run", *image], part="failure_codes", number=n)
            if result.stdout:
                try:
                    parsed = json.loads(result.stdout, object_pairs_hook=rr.unique)
                    rr.keys(parsed, "schema subject captures")
                    rr.require(rr.canonical(parsed) == result.stdout, "record")
                except (TypeError, ValueError):
                    self.conclude(fault="contradiction")
                self.keep(record, result.stdout)
            if result.stderr.startswith((b"case-", b"FAILURE_CODE_PROOF:", b"DIFFERENCE:")):
                self.keep(dest / "run_verdict.txt", result.stderr)
            if not record.exists():
                self.conclude(fault="missing_result")
            self.conclude(fault="program" if result.returncode else None, keep=True)
            check = self.call("verify", [*command, "verify", "/record.json", *image],
                              part="failure_codes", number=n, mounts={"/record.json": record})
            if check.stdout.startswith((b"case-", b"FAILURE_CODE_PROOF:", b"DIFFERENCE:")):
                self.keep(dest / "verify_verdict.txt", check.stdout)

            def compare(verdict):
                info = self.identity
                line = f"FAILURE_CODE_PROOF:PASS:{info['version']}:{info['probe']['release_id']}\n".encode()
                rr.require(verdict.endswith(line) and len(verdict.splitlines()) == 31
                           and verdict == result.stderr and len(slots) == 60, "proof")
                rr.same(rr.proof_hashes(parsed, info["proof_inputs"]), expected, "matrix")
                rr.same(parsed["subject"], dict(executable=rr.PYTHON, image=info["image"], version=info["version"],
                        python=info["python"]["version"], release_id=info["probe"]["release_id"]), "subject")
                rr.require(parsed["schema"] == "failure_code_proof.v1"
                           and result.stdout == (folder / "01/record.json").read_bytes(), "repeat")
            self.check(check, compare)
            if self.failed:
                raise Stopped

    def mounts(self, d, leaf):
        rr.require(not leaf.exists(), "occupied")
        leaf.mkdir(mode=0o700)
        grant_access(leaf)
        name = rr.series_dir(d["round"], d["role"])
        descriptor = self.scratch / name / "descriptor"
        install(descriptor, rr.canonical(d))
        inputs = {"/app/" + p: self.export / p for p in ("tools/bench", "fixtures/charts")}
        inputs["/app/tools/bench/expected_results.json"] = self.output / "images" / self.role / "expected_results.json"
        inputs["/run-input.json"] = descriptor
        inputs["/out"] = leaf
        result = self.call("mount", ["-c", MOUNT, name], number=d["round"], mounts=inputs)
        folder = leaf / name
        wanted = {k: v["sha256"] for k, v in self.run["check_files"].items()
                  if k.startswith(("tools/bench/", "fixtures/charts/"))}
        wanted["tools/bench/expected_results.json"] = self.identity["expectations_sha256"]
        wanted["descriptor"] = rr.fingerprint(descriptor)["sha256"]
        try:
            rr.same(json.loads(result.stdout), wanted, "mount")
            probe = folder / "probe"
            rr.regular(probe)
            rr.require(probe.read_bytes() == b"ready", "probe")
            probe.unlink()
            rr.require(not list(folder.iterdir()), "dirty")
        except (ValueError, TypeError, OSError):
            self.conclude(external="mount")
        self.check(result)
        return inputs

    def measure(self, slot):
        n, position, role = slot
        self.role, self.identity = role, self.run["images"][role]
        name = rr.series_dir(n, role)
        d = rr.descriptor(self.run, slot)
        leaf = self.scratch / f"out-{n}-{position}"
        mounts = self.mounts(d, leaf)
        image = rr.subject(self.identity)
        args = ["-m", "tools.bench", *rr.bench_args(name, image)]
        result = self.call("bench", args, mounts=mounts, number=n, timeout=3600)
        release = self.identity["probe"]["release_id"]
        names = ["bench_report.json", "times.json", *rr.companions(release)]
        present = []
        for item in names:
            path = leaf / name / item
            if path.exists():
                rr.regular(path)
                present.append(item)
        if "times.json" in present:
            # The bench writes this one in place. Half a file is no evidence
            # and would keep the manifest from closing.
            try:
                rr.read(leaf / name / "times.json")
            except ValueError:
                present.remove("times.json")
        missing = names != present
        if missing and self.step["state"]["exit_code"] == 1 and re.search(
                rb"^(?:PermissionError: \[Errno 13\] Permission denied|OSError: \[Errno 30\] Read-only file system): '/out/",
                result.stderr, re.MULTILINE):
            self.conclude(external="write")
        if "bench_report.json" in present:
            try:
                native = rr.read(leaf / name / "bench_report.json")
                for code in rr.failure_codes(native):
                    if code not in self.step["refusals"]:
                        self.step["refusals"].append(code)
            except (TypeError, ValueError, KeyError):
                self.conclude(fault="contradiction")
        fault = "missing_result" if missing else "program" if self.step["state"]["exit_code"] else None
        self.conclude(fault=fault, keep=True)
        for item in present:
            self.keep(self.output / name / item, (leaf / name / item).read_bytes())
        part, cause = rr.ending(self.step)
        if missing or cause or (part and len(self.rows) < len(speed.ORDER) - 1):
            raise Stopped
        context = self.scratch / name / "context"
        install(context, rr.canonical(dict(descriptor=d, identity=self.identity)))
        del mounts["/out"]
        mounts.update({"/evidence": leaf, "/run-input.json": context})
        judge = self.call("judge", ["-m", "tools.bench.release_record"], mounts=mounts, number=n)
        if judge.returncode:
            self.conclude(fault="contradiction")
        try:
            row = json.loads(judge.stdout, object_pairs_hook=rr.unique)
            rr.same(row["files"], {f"{name}/{k}": rr.fingerprint(self.output / name / k) for k in names}, "copy")
            delta = set().union(*(rr.differences(other, row) for other in self.rows))
            if delta and delta <= rr.HOST_FIELDS:
                self.conclude(external="host")
            rr.require(not delta and (part or row["result"] == "PASS"), "facts")
        except (KeyError, TypeError, ValueError):
            self.conclude(fault="contradiction")
        self.rows.append(row)
        self.conclude()

    def execute(self):
        self.run["check_files"] = export(self.run["check_commit"], self.export)
        self.run["rails"] = job_rails()
        rr.require(all(os.environ.get(k) == v for k, v in rr.RAILS.items()), "pins")
        if (platform.system(), platform.machine()) != ("Linux", "x86_64") or self.docker("info").returncode:
            self.interruption("docker")
            return
        for role in ("candidate", "baseline"):
            self.bind(role)
        self.proofs()
        for slot in speed.ORDER:
            self.measure(slot)

    def recheck(self):
        # Reuse the complete offline verifier inside the candidate, with
        # read-only inputs. The manifest has not yet been published.
        context = self.scratch / "final.json"
        install(context, rr.canonical(dict(draft=self.run)))
        grant_access(self.output, read_only=True)
        mounts = {"/app/" + p: self.export / p for p in ("tools/bench", "fixtures/charts")}
        mounts.update({"/run-input.json": context, "/evidence": self.output})
        validation = new_step("replay", "check", None, 0)
        self.step = validation
        result = self.container(self.run["images"]["candidate"]["image"], [rr.PYTHON, "-m", "tools.bench.release_record"], mounts)
        self.check(result, lambda raw: rr.same(json.loads(raw), [self.run[k] for k in ("answer", "part", "reason")],
                                               "replay"))
        rr.validate_step(validation)
        rr.require(validation["cleanup"] == 0, "cleanup")
        self.run["steps"].append(validation)

    def finish(self):
        run = self.run
        if any(s["cleanup"] for s in run["steps"]):
            self.interruption("docker")
        run.update(finished_at_utc=utc(), duration_ns=time.monotonic_ns() - self.start, actual_counts=rr.counts(self.output))
        decision, report = rr.summary(run, self.rows)
        run.update(decision)
        if run["answer"] == "FAIL" and not self.failed:
            self.failed = run["part"]
            print(f"RELEASE_FAILURE step=answer role=candidate part={self.failed} cause=vote", flush=True)
        if report is not None:
            image = run["images"]["candidate"]
            release = image["probe"]["release_id"]
            for name in rr.companions(release):
                self.keep(self.output / name, (self.output / rr.series_dir(1, "candidate") / name).read_bytes())
            run["copies"] = rr.copies(self.output, image)
            self.keep(self.output / f"bench_report_{release}.json", rr.canonical(report))
        run["files"], run["missing"] = rr.inventory(self.output, run["images"], run["part"] or run["reason"])
        if report is not None:
            rr.require(not run["missing"], "files")
        for step in run["steps"]:
            rr.validate_step(step)
        if report is not None:
            self.recheck()
        data = rr.canonical(run)
        self.keep(self.output / "run_manifest.json", data)
        rr.same(rr.read(self.output / "run_manifest.json"), run, "readback")
        print(f"RELEASE_MANIFEST size={len(data)} sha256={rr.digest(data)}", flush=True)
        return run["answer"], run["part"], run["reason"], rr.digest(data)


def main(argv=None, *, env=None, runner=default_runner):
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--output", type=Path, required=True)
    output = parser.parse_args(argv).output.absolute()
    context, driver, sha = {}, None, "missing"
    env = os.environ if env is None else env
    answer, part, reason = "NOT_JUDGED", None, "check"
    try:
        context, references = parse_inputs(env)
        rr.require(output == output.resolve() and not output.is_relative_to(ROOT), "destination")
        output.mkdir(mode=0o700)
        # Publish the upload location only after reserving a new root.
        if env.get("GITHUB_OUTPUT"):
            with open(env["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
                print(f"record={output}", file=out)
        with tempfile.TemporaryDirectory(dir=output.parent) as scratch:
            driver = Driver(context, references, output, Path(scratch), runner)
            try:
                driver.begin_record()
                driver.execute()
            except Stopped:
                pass
            except KeyboardInterrupt:
                driver.interruption("runner")
            except (OSError, subprocess.SubprocessError):
                driver.interruption("unattributed")
            except Exception as exc:
                print(f"RELEASE_DRIVER {type(exc).__name__}", flush=True)
                driver.interruption("check")
            answer, part, reason, sha = driver.finish()
    except (Exception, KeyboardInterrupt) as exc:
        print(f"RELEASE_RECORD {type(exc).__name__}", flush=True)
        if driver and driver.failed:
            answer, part, reason = "FAIL", driver.failed, None
        else:
            answer, part, reason = "NOT_JUDGED", None, "write" if driver else "check"
    line = rr.answer_line(context.get("purpose", "unknown"), answer, part, reason)
    print(f"{line} run={context.get('run_id', 'missing')} attempt={context.get('run_attempt', 'missing')} "
          f"manifest_sha256={sha}", flush=True)
    return rr.EXIT[answer]


if __name__ == "__main__":
    def cancel(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, cancel)
    sys.exit(main())
