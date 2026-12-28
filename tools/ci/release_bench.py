#!/usr/bin/env python3
"""The release check: can this published image replace the one in production?

The one job of ``.github/workflows/release-bench.yml`` runs this and nothing else, on
GitHub's own machine.  **It runs once per change, at the end, before the change's one
promotion.**  No work unit needs it, it holds up no merge, and it needs nothing on
anyone's computer.  Any published image can be checked, whatever ``main`` holds by then.

It answers four questions about the exact image, and gives one line,
``RELEASE_CHECK:PASS`` or ``RELEASE_CHECK:FAIL:<what failed>``:

1. ``error_codes``: the nine failure cases, run and verified inside the image.
2. ``limits``: one ``default`` series passes ``python -m tools.bench verify``: the
   absolute limits of HDE Governance §6.2, correctness, parity, transport (A7), rails.
3. ``speed``: the image is not slower than production's (``tools/bench/release_speed.py``):
   production and candidate alternate for five short rounds.
4. ``installed``: each image's installed set equals its own lock.

A fault in 1, 2 or 4 ends the check with ``FAIL``, and speed is not measured.  What changed
between the two images, packages and Python included, is recorded and fails nothing.

* The harness and the corpus come from this checkout, mounted read-only.  The code under
  test, its interpreter, its installed set and its bench expectations come from each
  image, run by digest with ``--network none``.
* ``workflow_dispatch`` takes ``CANDIDATE`` and ``BASELINE`` (production's image), each
  ``ghcr.io/amthorn78/glow-hdengine-v2@sha256:<64 hex>``.
* A ``pull_request`` that changes this check runs it on the published image of its base
  commit against itself.  That version is not slower than itself, so anything but
  ``PASS`` is a fault of the check.

Exit 0: checked, ``PASS``; 3: checked, ``FAIL``; 1: the check could not complete and says
nothing about the image, so run it again; 2: invalid inputs.  Standard library only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = "hde_release_check.v1"
REPOSITORY = "ghcr.io/amthorn78/glow-hdengine-v2"
REFERENCE = re.compile(re.escape(REPOSITORY) + r"@sha256:[0-9a-f]{64}")
COMMIT = re.compile(r"[0-9a-f]{40}")
RELEASE_ID = re.compile(r"[0-9a-f]{64}")
RAILS_DEFINITION = "ci/jobs/bench_math_transport.yml"
VERIFY_DEFINITION = "ci/jobs/slo_verify.yml"
HARNESS_MOUNTS = (("tools/bench", "/app/tools/bench"), ("fixtures/charts", "/app/fixtures/charts"))
CONTAINER_EXPECTATIONS = "/app/tools/bench/expected_results.json"
CONTAINER_PYTHON = "/opt/venv/bin/python"
CONTAINER_OUT = "/out"
#: Read inside an image by its own interpreter (``-I``: nothing of the working directory or the environment).
RUNTIME_PROBE = (
    "import hashlib, json, platform; print(json.dumps({"
    "'dependency_lock_sha256': hashlib.sha256(open('/app/requirements.lock', 'rb').read()).hexdigest(), "
    "'python.version': platform.python_version()}))"
)
RUNTIME_FACTS = ("dependency_lock_sha256", "python.version")
INSTALLED_COMMAND = ("/app/tools/ci/requirements_lock.py", "installed", "--mode", "exact")
LABEL_REVISION = "org.opencontainers.image.revision"
LABEL_SOURCE = "hde.release.source_commit"
LABEL_RELEASE_ID = "hde.release.release_id"
REPORT_NAME = "bench_report.json"
GOVERNED = ("compat_engine_core", "presenter_emission", "reader_dev_harness", "narrative_selection_router")
LIMITS_PROFILE = "default"
ERROR_CODE_PROOF = ("-m", "tools.errors.failure_code_proof")
EXIT_COMPLETE = 0
EXIT_INCOMPLETE = 1
EXIT_INPUT = 2
EXIT_CHECK_FAILED = 3

#: (argv, capture) -> (returncode, stdout).  Injected by tests; nothing here starts a
#: container except through it.
Runner = Callable[[Sequence[str], bool], tuple[int, str]]


class ReleaseBenchError(Exception):
    def __init__(self, code: str, exit_code: int = EXIT_INCOMPLETE) -> None:
        super().__init__(code)
        self.code = code
        self.exit_code = exit_code


@dataclass(frozen=True)
class Inputs:
    event: str
    head_sha: str
    candidate: str  # a tag reference on a pull request, a digest reference on dispatch
    baseline: str
    expected_commit: str | None  # a pull request's base commit, which both references name


@dataclass(frozen=True)
class Image:
    role: str
    reference: str
    digest: str
    source_commit: str
    release_id: str


@dataclass
class Record:
    steps: list[dict[str, Any]] = field(default_factory=list)
    images: list[Image] = field(default_factory=list)
    expectations: dict[str, str] = field(default_factory=dict)
    facts: dict[str, dict[str, str | None]] = field(default_factory=dict)
    checks: dict[str, dict[str, Any]] = field(default_factory=dict)


def default_runner(argv: Sequence[str], capture: bool) -> tuple[int, str]:
    completed = subprocess.run(list(argv), text=True, stdout=subprocess.PIPE if capture else None)
    return completed.returncode, completed.stdout or ""


def parse_inputs(env: Mapping[str, str]) -> Inputs:
    event = env.get("EVENT_NAME", "")
    head = env.get("HEAD_SHA", "")
    if not COMMIT.fullmatch(head):
        raise ReleaseBenchError("RELEASE_BENCH_INPUT_INVALID", EXIT_INPUT)
    if event == "pull_request":
        base = env.get("BASE_SHA", "")
        if not COMMIT.fullmatch(base):
            raise ReleaseBenchError("RELEASE_BENCH_INPUT_INVALID", EXIT_INPUT)
        return Inputs(event, head, f"{REPOSITORY}:{base}", f"{REPOSITORY}:{base}", base)
    if event == "workflow_dispatch":
        candidate, baseline = env.get("CANDIDATE", ""), env.get("BASELINE", "")
        if not REFERENCE.fullmatch(candidate) or not REFERENCE.fullmatch(baseline):
            raise ReleaseBenchError("RELEASE_BENCH_INPUT_INVALID", EXIT_INPUT)
        return Inputs(event, head, candidate, baseline, None)
    raise ReleaseBenchError("RELEASE_BENCH_INPUT_INVALID", EXIT_INPUT)


def _import_from(root: Path) -> None:
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))


def job_rails(root: Path = ROOT) -> dict[str, str]:
    """The container's rails: the validated ``bench_math_transport`` definition's own."""

    _import_from(root)
    from ci.checks import run_rails_job_definitions as runner

    try:
        rails = runner.validate(root / RAILS_DEFINITION)["rails"]
        runner.validate(root / VERIFY_DEFINITION)
    except Exception:
        raise ReleaseBenchError("RELEASE_BENCH_JOB_DEFINITION_INVALID") from None
    return {str(key): str(value) for key, value in sorted(rails.items())}


def image_identity(inspected: Mapping[str, Any], role: str, expected_commit: str | None) -> Image:
    """The image's digest reference and identity, from its digest-addressed configuration."""

    labels = ((inspected.get("Config") or {}).get("Labels")) or {}
    digests = [d for d in inspected.get("RepoDigests") or [] if isinstance(d, str) and REFERENCE.fullmatch(d)]
    revision, source, release_id = labels.get(LABEL_REVISION), labels.get(LABEL_SOURCE), labels.get(LABEL_RELEASE_ID)
    if (
        len(set(digests)) != 1
        or not isinstance(revision, str) or not COMMIT.fullmatch(revision) or revision != source
        or (expected_commit is not None and revision != expected_commit)
        or not isinstance(release_id, str) or not RELEASE_ID.fullmatch(release_id)
    ):
        raise ReleaseBenchError(f"RELEASE_BENCH_IMAGE_LABEL_MISMATCH:{role}")
    reference = digests[0]
    return Image(role, reference, reference.split("@", 1)[1], revision, release_id)


def container_argv(
    image: Image, *, rails: Mapping[str, str], checkout: Path, expectations: Path, out_dir: Path, uid: int, gid: int,
    command: Sequence[str]
) -> list[str]:
    """One bench command inside ``image``: no network; the checkout's harness and corpus and the image's own
    expectations read-only."""

    # Read-only, as in production.  Without it a user who may write into the image saves
    # compiled files at the first start, and every later start hides a slow one.
    argv = ["docker", "run", "--rm", "--init", "--network", "none", "--read-only", "--user", f"{uid}:{gid}", "--tmpfs", "/tmp"]
    for key, value in rails.items():
        argv += ["-e", f"{key}={value}"]
    for source, target in HARNESS_MOUNTS:
        argv += ["-v", f"{checkout / source}:{target}:ro"]
    argv += ["-v", f"{out_dir}:{CONTAINER_OUT}", "-v", f"{expectations}:{CONTAINER_EXPECTATIONS}:ro"]
    argv += [image.reference, CONTAINER_PYTHON, "-m", "tools.bench", *command]
    return argv


def run_command(profile: str, name: str, image: Image) -> list[str]:
    """One series: the whole harness for the limits, only the governed surfaces for a round."""

    units = [] if profile == LIMITS_PROFILE else [x for unit in GOVERNED for x in ("--unit", unit)]
    return ["run", "--profile", profile, *units, "--out", f"{CONTAINER_OUT}/{name}/{REPORT_NAME}",
            "--code-image", image.reference, "--code-commit", image.source_commit]


def _load(path: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _canonical(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")


class Driver:
    def __init__(self, inputs: Inputs, output: Path, *, runner: Runner = default_runner, root: Path = ROOT,
                 uid: int | None = None, gid: int | None = None) -> None:
        self.inputs = inputs
        self.output = output
        self.run = runner
        self.root = root
        self.uid = os.getuid() if uid is None else uid
        self.gid = os.getgid() if gid is None else gid
        self.record = Record()
        self.rails: dict[str, str] = {}

    def _step(self, kind: str, argv: Sequence[str], *, capture: bool = False) -> tuple[int, str]:
        started = time.monotonic()
        code, out = self.run(argv, capture)
        self.record.steps.append(
            {"argv": list(argv), "exit": code, "kind": kind, "wall_seconds": round(time.monotonic() - started, 3)}
        )
        return code, out

    def check_head(self) -> None:
        code, out = self._step("head", ["git", "-C", str(self.root), "rev-parse", "HEAD"], capture=True)
        if code != 0 or out.strip() != self.inputs.head_sha:
            raise ReleaseBenchError("RELEASE_BENCH_HEAD_MISMATCH")

    def check_engine(self) -> None:
        code, _ = self._step("engine", ["docker", "info"], capture=True)
        if code != 0:
            raise ReleaseBenchError("TOOLING_BLOCKED:container_engine_unavailable")

    def pull(self, role: str, reference: str, expected_commit: str | None) -> Image:
        code, _ = self._step("pull", ["docker", "pull", reference])
        if code != 0:
            if self.inputs.event == "pull_request":
                raise ReleaseBenchError(f"RELEASE_BENCH_PRECONDITION_MISSING:image_not_published:{expected_commit}")
            raise ReleaseBenchError(f"RELEASE_BENCH_IMAGE_UNAVAILABLE:{role}")
        code, out = self._step("inspect", ["docker", "image", "inspect", reference], capture=True)
        try:
            inspected = json.loads(out)[0] if code == 0 else None
        except (ValueError, IndexError):
            inspected = None
        if not isinstance(inspected, dict):
            raise ReleaseBenchError(f"RELEASE_BENCH_IMAGE_UNAVAILABLE:{role}")
        image = image_identity(inspected, role, expected_commit)
        if "@" in reference and reference != image.reference:
            raise ReleaseBenchError(f"RELEASE_BENCH_IMAGE_LABEL_MISMATCH:{role}")
        return image

    def expectations_path(self, image: Image) -> Path:
        return self.output / "expectations" / f"{image.role}.json"

    def read_expectations(self, image: Image) -> None:
        """Copy the image's own bench expectations out of a container that is created and never started."""

        target = self.expectations_path(image)
        target.parent.mkdir(exist_ok=True)
        code, out = self.run(["docker", "create", "--network", "none", image.reference], True)
        container = out.strip()
        if code == 0 and container:
            code, _ = self.run(["docker", "cp", f"{container}:{CONTAINER_EXPECTATIONS}", str(target)], True)
            self.run(["docker", "rm", container], True)
        if code != 0 or not target.is_file():
            raise ReleaseBenchError(f"RELEASE_BENCH_EXPECTATIONS_UNAVAILABLE:{image.role}")
        self.record.expectations[image.role] = _sha256(target)

    def read_facts(self, image: Image) -> None:
        """Record what the image itself holds; a fact is ``None`` when its read fails."""

        run = ["docker", "run", "--rm", "--network", "none", image.reference, CONTAINER_PYTHON]
        code, out = self._step(f"read:runtime:{image.role}", [*run, "-I", "-c", RUNTIME_PROBE], capture=True)
        facts = json.loads(out) if code == 0 else dict.fromkeys(RUNTIME_FACTS)
        code, out = self._step(f"read:installed:{image.role}", [*run, *INSTALLED_COMMAND], capture=True)
        self.record.facts[image.role] = {**facts, "installed_set": out.strip() if code == 0 else None}

    def series(self, name: str, image: Image, profile: str) -> tuple[dict[str, Any], bool]:
        """Measure one series: this image's report, and whether every answer in it was right and in time."""

        (self.output / name).mkdir(parents=True, exist_ok=False)
        code, _ = self._step(f"series:{name}", container_argv(
            image, rails=self.rails, checkout=self.root, expectations=self.expectations_path(image), out_dir=self.output,
            uid=self.uid, gid=self.gid, command=run_command(profile, name, image)))
        value = _load(self.output / name / REPORT_NAME)
        if code not in (0, 1) or value is None:
            raise ReleaseBenchError(f"RELEASE_BENCH_RUN_INCOMPLETE:{name}:{code}")
        comparability = value.get("comparability") or {}
        if (comparability.get("release_id") != image.release_id
                or (comparability.get("source") or {}).get("commit") != image.source_commit):
            raise ReleaseBenchError(f"RELEASE_BENCH_IDENTITY_MISMATCH:{name}")
        return value, code == 0

    def check_installed(self) -> None:
        wrong = [role for role, facts in self.record.facts.items() if facts["installed_set"] is None]
        self.record.checks["installed"] = {"failed": wrong, "result": "FAIL" if wrong else "PASS"}

    def check_error_codes(self, image: Image) -> None:
        """The nine failure cases in the image itself, then the tool's own check of the record."""

        out = self.output / "error_codes"
        out.mkdir()
        run = ["docker", "run", "--rm", "--network", "none", "--read-only", "--tmpfs", "/tmp", "--cap-drop", "ALL",
               "--security-opt", "no-new-privileges", "-e", "SAFE_MODE=1", "-e", "ALLOW_NETWORK=0"]
        code, record = self._step("error_codes:run", [*run, image.reference, CONTAINER_PYTHON, *ERROR_CODE_PROOF, "run",
                                                      "--image", image.reference], capture=True)
        (out / "record.json").write_text(record, encoding="utf-8")
        if code not in (0, 1) or not record:
            raise ReleaseBenchError(f"RELEASE_BENCH_RUN_INCOMPLETE:error_codes:{code}")
        checked, _ = self._step("error_codes:verify", [
            *run, "-v", f"{out}:/record:ro", image.reference, CONTAINER_PYTHON, *ERROR_CODE_PROOF, "verify",
            "/record/record.json", "--image", image.reference], capture=True)
        if checked not in (0, 1):
            raise ReleaseBenchError(f"RELEASE_BENCH_RUN_INCOMPLETE:error_codes:{checked}")
        self.record.checks["error_codes"] = {"result": "PASS" if (code, checked) == (0, 0) else "FAIL"}

    def check_limits(self, image: Image) -> None:
        self.series("limits", image, LIMITS_PROFILE)
        code, out = self._step("verify", container_argv(
            image, rails=self.rails, checkout=self.root, expectations=self.expectations_path(image), out_dir=self.output,
            uid=self.uid, gid=self.gid, command=["verify", "--report", f"{CONTAINER_OUT}/limits/{REPORT_NAME}"]), capture=True)
        if code not in (0, 1) or not out.strip():
            raise ReleaseBenchError(f"RELEASE_BENCH_RUN_INCOMPLETE:verify:{code}")
        lines = [line for line in out.splitlines() if not line.startswith("SLO_VERIFY:release_performance_admission:")]
        self.record.checks["limits"] = {"lines": lines, "result": "PASS" if code == 0 else "FAIL"}

    def check_speed(self, candidate: Image, baseline: Image) -> None:
        """Alternate the two images, first one first and then the other, and judge each round on its own."""

        _import_from(self.root)
        from tools.bench import governance_table, release_speed

        rounds = []
        for number in range(1, governance_table.RELEASE_ROUNDS + 1):
            pair = [("production", baseline), ("candidate", candidate)]
            measured = {}
            for name, image in pair if number % 2 else pair[::-1]:
                measured[name], sound = self.series(f"round-{number}/{name}", image, governance_table.RELEASE_ROUND_PROFILE)
                if not sound and name == "candidate":  # a wrong answer or a timeout is the image's fault, not the run's
                    self.record.checks["speed"] = {"failed_series": f"round-{number}/{name}", "result": "FAIL"}
                    return
            rounds.append((measured["production"], measured["candidate"]))
        try:
            self.record.checks["speed"] = release_speed.judge(rounds)
        except release_speed.RoundsInvalid as error:
            raise ReleaseBenchError(f"RELEASE_BENCH_RUN_INCOMPLETE:speed:{error}") from None

    def execute(self) -> None:
        self.check_head()
        self.rails = job_rails(self.root)
        self.check_engine()
        for role, reference in (("candidate", self.inputs.candidate), ("baseline", self.inputs.baseline)):
            image = self.pull(role, reference, self.inputs.expected_commit)
            self.record.images.append(image)
            self.read_expectations(image)
            self.read_facts(image)
        candidate, baseline = self.record.images
        self.check_installed()
        self.check_error_codes(candidate)
        self.check_limits(candidate)
        if not self.failed():  # a broken image has its answer; how fast it is does not matter
            self.check_speed(candidate, baseline)

    def failed(self) -> list[str]:
        return sorted(name for name, check in self.record.checks.items() if check["result"] != "PASS")

    def manifest(self, failure: str | None) -> dict[str, Any]:
        outputs = []
        if self.output.exists():
            for path in sorted(p for p in self.output.rglob("*") if p.is_file() and p.name != "run_manifest.json"):
                outputs.append({"path": path.relative_to(self.output).as_posix(), "sha256": _sha256(path),
                                "size_bytes": path.stat().st_size})
        return {
            "checks": self.record.checks,
            "event": self.inputs.event,
            "expectations_sha256": self.record.expectations,
            "failure": failure,
            "head_commit": self.inputs.head_sha,
            "image_facts": self.record.facts,
            "images": [image.__dict__ for image in self.record.images],
            "outputs": outputs,
            "rails": self.rails,
            "result": None if failure else "FAIL" if self.failed() else "PASS",
            "run": {"attempt": os.environ.get("GITHUB_RUN_ATTEMPT", ""), "id": os.environ.get("GITHUB_RUN_ID", "")},
            "schema_version": SCHEMA,
            "steps": self.record.steps,
        }


def _summary(manifest: Mapping[str, Any]) -> list[str]:
    lines = [f"RELEASE_CHECK_IMAGE:{image['role']}:{image['reference']}" for image in manifest["images"]]
    facts = manifest["image_facts"]
    if len(facts) == 2:
        for name in RUNTIME_FACTS:
            old, new = facts["baseline"][name], facts["candidate"][name]
            lines.append(f"RELEASE_CHECK_CHANGED:{name}:" + ("no" if old == new else f"{old}->{new}"))
    for check in (manifest["checks"].get("speed") or {}).get("checks", []):
        changes = ",".join(row["change_percent"] for row in check["rounds"])
        lines.append(f"RELEASE_CHECK_SPEED:{check['surface']}.{check['temperature']}:{check['result']}:percent={changes}")
    for name, check in sorted(manifest["checks"].items()):
        lines.append(f"RELEASE_CHECK_PART:{name}:{check['result']}")
    return lines


def main(argv: Sequence[str] | None = None, *, env: Mapping[str, str] | None = None, runner: Runner = default_runner) -> int:
    parser = argparse.ArgumentParser(prog="python tools/ci/release_bench.py")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    env = os.environ if env is None else env
    try:
        inputs = parse_inputs(env)
    except ReleaseBenchError as error:
        print(error.code, file=sys.stderr)
        return error.exit_code
    args.output.mkdir(parents=True, exist_ok=True)
    driver = Driver(inputs, args.output, runner=runner)
    failure, code = None, EXIT_COMPLETE
    try:
        driver.execute()
    except ReleaseBenchError as error:
        failure, code = error.code, error.exit_code
        print(error.code, file=sys.stderr)
    manifest = driver.manifest(failure)
    (args.output / "run_manifest.json").write_bytes(_canonical(manifest))
    lines = _summary(manifest)
    if failure is not None:
        lines.append(f"RELEASE_CHECK:NOT_JUDGED:{failure}")
    elif manifest["result"] == "PASS":
        lines.append("RELEASE_CHECK:PASS")
    else:
        code = EXIT_CHECK_FAILED
        lines.append(f"RELEASE_CHECK:FAIL:{','.join(driver.failed())}")
    for line in lines:
        print(line)
    summary = env.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write("### Release check\n\n" + "\n".join(f"- `{line}`" for line in lines) + "\n")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
