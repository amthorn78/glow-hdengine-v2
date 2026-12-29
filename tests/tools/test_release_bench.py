"""S21 process attribution, real workflow inputs and container lifecycle."""
import json
import re
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest

from ci.checks import classify_ci_changes as ci
from tools.bench import release_record as rr, release_speed as speed
from tools.ci import release_bench as driver


def step(kind="bench", role="candidate", rc=1, started=True, code=None, **kw):
    state = dict(started=started, exit_code=rc, timeout=False, oom=False)
    state.update(kw)
    return dict(role=role, kind=kind, part={"proof": "failure_codes", "installed": "installed"}.get(kind, "limits"),
                external=None, fault=None, refusals=[code] if code else [], state=state)


@pytest.mark.parametrize("rc", [0, 1, 5, 126, 127, 134, 137, 139])
@pytest.mark.parametrize("kind", ["bench", "proof", "installed", "identity"])
def test_started_without_result_fails_only_candidate(kind, rc):
    s = step(kind, rc=rc)
    s["fault"] = "missing_result"
    assert rr.ending(s) == (s["part"], None)
    assert rr.ending(dict(s, role="baseline")) == (None, "production")


@pytest.mark.parametrize("role", ["baseline", "candidate"])
def test_infrastructure_and_attribution(role):
    assert rr.ending(step(role=role, rc=127, started=False)) == (None, "never_started")
    for reason in ("registry", "runner", "mount", "docker", "write"):
        assert rr.ending(dict(step(role=role), external=reason)) == (None, reason)
    assert rr.ending(step(role=role, rc=2)) == (None, "usage")
    for code in ("OUTPUT_PATH_INVALID", "OUTPUT_PATH_EXISTS", "ENV_PINS_MISMATCH",
                 "MANIFEST_INVALID:order", "HOST_FACT_UNAVAILABLE:cpu_model"):
        assert rr.ending(step(role=role, rc=5, code="BENCH_" + code)) == (None, "check")
    assert rr.ending(step(role=role, rc=5, code="BENCH_OTHER")) == (None, "unattributed")
    assert rr.ending(step(role=role, rc=5, code="BENCH_EXPECTATION_INVALID:new")) == (None, "unattributed")


def test_failure_is_sticky():
    for s in [step("proof", rc=2), step(rc=137, oom=True), step(rc=137, timeout=True),
              step(rc=5, code="BENCH_EXPECTATION_INVALID:keys"), step(code="BENCH_CHILD_FAILED:-9"),
              step(code="BENCH_CHILD_FAILED:-11"), step(code="BENCH_NETWORK_ATTEMPT")]:
        for code in s["refusals"]:
            assert rr.bounded_code(code) == code
        lost = dict(step(), external="runner")
        assert rr.decide([s, lost]) == rr.decide([lost, s]) == ("FAIL", s["part"], None)


BASE = "b" * 40
HEAD = "a" * 40
DISPATCH = dict(EVENT_NAME="workflow_dispatch", HEAD_SHA=HEAD, CANDIDATE=rr.SLOW, BASELINE=rr.STAGE_ONE,
                GITHUB_RUN_ID="321", GITHUB_RUN_ATTEMPT="2")
PR = dict(EVENT_NAME="pull_request", HEAD_SHA=HEAD, BASE_SHA=BASE, GITHUB_RUN_ID="1", GITHUB_RUN_ATTEMPT="1")


def test_two_subjects_independent_of_head_and_unambiguous_purpose():
    ctx, images = driver.parse_inputs(DISPATCH)
    assert ctx["purpose"] == "slow_control" and ctx["check_commit"] == HEAD
    assert rr.purpose(images["baseline"], images["candidate"]) == "release"
    ctx, images = driver.parse_inputs(PR)
    assert ctx["purpose"] == "unchanged_control" and images == dict.fromkeys(speed.ROLES, rr.REPOSITORY + ":" + BASE)
    assert driver.parse_inputs(dict(DISPATCH, CANDIDATE=rr.STAGE_ONE))[0]["purpose"] == "unchanged_control"
    assert driver.job_rails() == rr.RAILS


@pytest.mark.parametrize("bad", ["", rr.REPOSITORY + ":main", rr.SLOW + "\n", " " + rr.SLOW, rr.SLOW.upper(),
                                rr.SLOW[:-1], rr.SLOW + ";false", rr.SLOW.replace("amthorn78", "other")])
def test_strict_dispatch(bad):
    for name in ("BASELINE", "CANDIDATE"):
        with pytest.raises(ValueError):
            driver.parse_inputs(dict(DISPATCH, **{name: bad}))


def test_no_old_modes_or_overrides(tmp_path):
    for env in (dict(DISPATCH, DECLARED_UPDATE=""), dict(PR, CANDIDATE=rr.SLOW), dict(PR, BASE_SHA=""),
                dict(DISPATCH, EVENT_NAME="push"), dict(PR, HEAD_SHA="HEAD"), dict(PR, GITHUB_RUN_ID="0")):
        with pytest.raises(ValueError):
            driver.parse_inputs(env)
    for path in ci._RETIRED_BENCH:
        assert not (rr.ROOT / path).exists()
        assert "tests/tools/test_release_bench.py" in ci.changed_test_targets(rr.ROOT, [path])
    with pytest.raises(ValueError, match="CI_BENCH_TOOL_OWNER_TEST_MISSING"):
        ci._bench_tool_owner_targets(rr.ROOT, "tools/bench/cold_start_record.py")
    for args in (["cold-starts", "--run", str(tmp_path)],
                 ["compare", "regression", "--candidate", "a", "--baseline", "b", "--out", "c", "--declared-update", "old"],
                 ["run", "--profile", "small", "--out", "a", "--release-times"]):
        got = subprocess.run([sys.executable, "-m", "tools.bench", *args], cwd=rr.ROOT, capture_output=True)
        assert got.returncode == 2


def test_host_has_no_product_dependency_and_uses_only_service_uid(tmp_path):
    cmd = subprocess.run([sys.executable, "-S", "tools/ci/release_bench.py", "--help"], cwd=rr.ROOT, capture_output=True)
    assert cmd.returncode == 0, cmd.stderr
    argv = driver.container_argv(rr.SLOW, [rr.PYTHON], {"/out": tmp_path, "/run-input.json": tmp_path / "d"})
    assert argv[:9] == ["create", "--init", "--network", "none", "--read-only", "--cap-drop", "ALL", "--tmpfs", "/tmp"]
    assert "--user" not in argv and "--rm" not in argv
    assert {x for i, x in enumerate(argv) if argv[i - 1] == "-e"} == {f"{k}={v}" for k, v in rr.RAILS.items()}
    assert argv[-2:] == [rr.SLOW, rr.PYTHON] and argv[-3].endswith("dst=/run-input.json,readonly")


@pytest.mark.parametrize("case,rc,expected", [
    ("mount", 127, (None, "never_started")), ("missing", 127, ("limits", None)),
    ("nonexec", 126, ("limits", None)), ("crash", 139, ("limits", None)), ("abort", 134, ("limits", None)),
    ("oom", 137, ("limits", None)), ("timeout", 137, ("limits", None)), ("usage", 2, (None, "usage")),
    ("success", 0, (None, None)), ("lost", 0, (None, "unattributed")),
])
def test_container_final_state_before_cleanup(tmp_path, case, rc, expected):
    history = []

    def run(argv, timeout):
        cmd = argv[1]
        history.append(cmd)
        if case == "timeout" and cmd == "start":
            raise subprocess.TimeoutExpired(argv, timeout)
        state = dict(Status="created" if case == "mount" else "exited", Running=False, ExitCode=rc, OOMKilled=case == "oom",
                     Error="mount" if case == "mount" else "", StartedAt="0001-01-01" if case == "mount" else "2026-12-29",
                     FinishedAt="2026-12-29")
        data = {"create": "c" * 64, "inspect": json.dumps(state), "wait": str(rc)}.get(cmd, "")
        status = rc if cmd == "start" else int(case == "lost" and cmd == "inspect")
        return subprocess.CompletedProcess(argv, status, data.encode(), b"")

    d = driver.Driver(*driver.parse_inputs(DISPATCH), tmp_path, tmp_path, run)
    s = d.begin("bench", "candidate")
    try:
        d.container(rr.SLOW, [rr.PYTHON])
        d.conclude()
    except driver.Stopped:
        pass
    assert rr.ending(s) == expected
    assert history[:2] == ["create", "start"] and history[-2:] == ["inspect", "rm"]
    assert ("wait" in history) == (case not in ("mount", "lost"))
    assert ("kill" in history) == (case == "timeout")
    assert s["cleanup"] == 0
    rr.validate_step(s)


def test_unavailable_registry_and_occupied_output_are_never_pass(tmp_path, capsys):
    seen = []

    def denied(argv, timeout):
        seen.append(argv)
        return subprocess.CompletedProcess(argv, 125, b"", b"")

    d = driver.Driver(*driver.parse_inputs(PR), tmp_path, tmp_path, denied)
    with pytest.raises(driver.Stopped):
        d.pull("candidate")
    assert rr.ending(d.step) == (None, "registry")
    sentinel = tmp_path / "old"
    sentinel.write_bytes(b"old")
    alias = tmp_path / "alias"
    alias.symlink_to(tmp_path)
    for path in (tmp_path, alias / "new", rr.ROOT / "release-output"):
        assert driver.main(["--output", str(path)], env=PR, runner=denied) == 2
        assert "NOT_JUDGED:check" in capsys.readouterr().out
    assert sentinel.read_bytes() == b"old" and len(seen) == 1 and not (tmp_path / "new").exists()


@pytest.mark.parametrize("code", [
    "BENCH_WORKING_DIRECTORY_INVALID", "BENCH_CODE_IMAGE_INVALID", "BENCH_OUTPUT_PATH_IN_REPOSITORY",
    "BENCH_MANIFEST_DIGEST_MISMATCH", "BENCH_FIXTURE_DIGEST_MISMATCH:fixtures/charts/alice.json",
    "BENCH_REPORT_FIELD_MISSING:comparability.os.version",
])
def test_known_check_refusals_only(code):
    assert rr.ending(step(rc=5, code=code)) == (None, "check")
    assert rr.ending(step(rc=5, code=code + ":other")) == (None, "unattributed")


@pytest.mark.parametrize("code", [
    "EXPECTATION_CORPUS_MISMATCH", "EXPECTATION_RELEASE_MISMATCH", "CHILD_IDENTITY_MISMATCH", "CHILD_RECORD_INVALID",
    "REPLICA_BOUND_EXCEEDED", "TIMEOUT", "PREPARE_ERROR:ValueError", "INVOCATION_ERROR:RuntimeError",
    "OUTCOME_FAIL:compat_engine_core", "CORRECTNESS_FAIL:score", "NETWORK_REFUSED:socket.connect",
    "PARITY_BOUND_EXCEEDED", "PARITY_FAILED:-11", "PARITY_IDENTITY_MISMATCH", "PARITY_ERROR:TypeError",
    "PARITY_FAIL:presenter_canonical_bytes",
])
def test_image_refusals(code):
    s = step(code=rr.bounded_code("BENCH_" + code))
    assert rr.ending(s) == ("limits", None)
    assert rr.ending(dict(s, role="baseline")) == (None, "production")


@pytest.mark.parametrize("kind,rc,part", [
    ("bench", 137, "limits"), ("bench", 139, "limits"),
    ("proof", 2, "failure_codes"), ("verify", 139, "failure_codes"),
    ("installed", 1, "installed"),
    ("bench", 2, None), ("bench", 5, None), ("mount", 1, None),
])
@pytest.mark.parametrize("lost", ["wait", "last_inspect", "write"])
def test_confirmed_exit_survives_later_evidence_loss(tmp_path, capsys, kind, rc, part, lost):
    # The attached process and Docker's first final State agree. The
    # daemon or the output disk then disappears, before conclude().
    history = []

    def runner(argv, timeout):
        cmd = argv[1]
        history.append(cmd)
        if cmd == "wait" and lost == "wait":
            raise subprocess.TimeoutExpired(argv, timeout)
        if cmd == "inspect" and history.count(cmd) == 2 and lost == "last_inspect":
            return subprocess.CompletedProcess(argv, 1, b"", b"")
        state = dict(Status="exited", Running=False, ExitCode=rc, OOMKilled=False, Error="",
                     StartedAt="2026-12-29T09:22:00Z", FinishedAt="2026-12-29T09:22:01Z")
        data = {"create": "c" * 64, "inspect": json.dumps(state), "wait": str(rc)}.get(cmd, "")
        return subprocess.CompletedProcess(argv, rc if cmd == "start" else 0, data.encode(), b"")

    for role in ("candidate", "baseline"):
        history.clear()
        d = driver.Driver(*driver.parse_inputs(DISPATCH), tmp_path, tmp_path, runner)
        s = d.begin(kind, role, part or "limits")
        try:
            d.container(d.references[role], [rr.PYTHON])
            assert lost == "write"
            raise OSError("record unavailable")
        except driver.Stopped:
            pass
        except (OSError, subprocess.SubprocessError):
            d.interruption("unattributed")
        expected = part if role == "candidate" else None
        assert d.failed == expected
        assert s["external"] == "unattributed" and history[-1] == "rm"
        assert rr.decide(d.run["steps"]) == (("FAIL", expected, None) if expected else
                                            ("NOT_JUDGED", None, "unattributed"))
        assert capsys.readouterr().out.count("RELEASE_FAILURE ") == int(bool(expected))
        rr.validate_step(s)


@pytest.mark.parametrize("case,expected", [
    ("timeout", ("limits", None)), ("budget", ("limits", None)),
    ("check", (None, "check")), ("ok", (None, "write")),
])
def test_release_write_loss_keeps_the_measured_outcome(tmp_path, case, expected, monkeypatch, capsys):
    from tools.bench import harness, report

    def disk_full(*args, **kwargs):
        raise OSError(28, "No space left on device")

    failure = {"timeout": "BENCH_TIMEOUT", "check": "BENCH_ENV_PINS_MISMATCH"}.get(case)
    entry = dict(correctness=dict(failure=dict(code=failure) if failure else None),
                 budget=dict(result="FAIL" if case == "budget" else "PASS"))
    native = dict(overall_result="PASS" if case == "ok" else "FAIL", entries=[entry], parity=dict(failure=None))
    monkeypatch.setattr(report, "write_run_outputs", disk_full)
    monkeypatch.setattr(rr, "write_times", disk_full)
    native.update(provenance=dict(code_under_test={}), comparability=dict(release_id="a" * 64))
    rc = harness.write_outputs(native, tmp_path / "bench_report.json", tmp_path, {}, {}, [])
    s = step(rc=rc)
    s["refusals"] = capsys.readouterr().err.splitlines()
    assert rr.ending(s) == expected
    assert all(rr.bounded_code(code) == code for code in s["refusals"])


# Three published subjects of one release question. No control pair.
A, B, C = (rr.PREFIX + digit * 64 for digit in "789")
SOURCES = {A: "a" * 40, B: "b" * 40, C: "c" * 40}


def binding_row(candidate, baseline, sha, env, sources=SOURCES):
    subjects = {role: dict(image=ref, source_commit=sources[ref])
                for role, ref in (("candidate", candidate), ("baseline", baseline))}
    return dict(ordinal=1, event=env["EVENT_NAME"], purpose=rr.purpose(candidate, baseline), manifest_sha256=sha,
                run_id=int(env["GITHUB_RUN_ID"]), run_attempt=int(env["GITHUB_RUN_ATTEMPT"]),
                check_commit=env["HEAD_SHA"], interruption=None, **subjects)


def offline(tmp_path, capsys, record, row):
    """The answer of both read-only commands to one binding. They have to agree."""
    capsys.readouterr()
    folder = tmp_path / "offline"
    shutil.rmtree(folder, ignore_errors=True)
    parent = folder / row["candidate"]["image"].removeprefix(rr.PREFIX)
    shutil.copytree(record, parent / "attempt-01")
    binding = folder / "binding"
    binding.write_bytes(rr.canonical([row]))
    results = []
    for source in (dict(run=record), dict(attempts=parent)):
        code = rr.verify(binding, **source)
        results.append((code, *capsys.readouterr()))
    assert results[0] == results[1]
    return results[0]


def runner_with(case):
    def run(argv, timeout):
        cmd, ref = argv[1], argv[-1]
        data, code = b"", 0
        if cmd == "info":
            code = int(case == "engine")
        elif cmd == "pull":
            code = 125 if case == "registry" else 0
        elif cmd == "image":
            labels = {"org.opencontainers.image.source": rr.SOURCE, "org.opencontainers.image.revision": "main"}
            data = json.dumps([dict(RepoDigests=[ref if "@" in ref else A], Os="linux", Architecture="amd64",
                                    Config=dict(User="10001:10001", WorkingDir="/app", Labels=labels))]).encode()
        return subprocess.CompletedProcess(argv, code, data, b"")
    return run


@pytest.fixture
def hosted(monkeypatch):
    for key, value in rr.RAILS.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(driver.platform, "machine", lambda: "x86_64")
    monkeypatch.setattr(driver, "export", lambda check, dest: rr.check_files())


@pytest.mark.parametrize("case,code,answer", [
    ("registry", 2, "NOT_JUDGED:registry"), ("engine", 2, "NOT_JUDGED:docker"), ("labels", 1, "FAIL:limits"),
])
def test_early_ending_is_bound_to_both_requested_images(tmp_path, capsys, hosted, case, code, answer):
    # A run that ends before it has seen an image still knows which two it
    # was asked for. Its answer must not pass for another pair.
    env = dict(DISPATCH, CANDIDATE=A, BASELINE=B)
    record = tmp_path / "record"
    assert driver.main(["--output", str(record)], env=env, runner=runner_with(case)) == code
    sha = re.search("manifest_sha256=([a-f0-9]{64})", capsys.readouterr().out).group(1)
    assert rr.read(record / "run_manifest.json")["images"] == {}
    assert offline(tmp_path, capsys, record, binding_row(A, B, sha, env)) == (code, f"RELEASE_CHECK release {answer}\n", "")
    for candidate, baseline in ((B, A), (C, B), (A, C)):
        got = offline(tmp_path, capsys, record, binding_row(candidate, baseline, sha, env))
        assert got[:2] == (5, ""), (candidate, baseline, got)
        assert got[2].startswith("RELEASE_CHECK_INVALID:")


def test_early_ending_of_a_pull_request_is_bound_to_its_base(tmp_path, capsys, hosted):
    record = tmp_path / "record"
    assert driver.main(["--output", str(record)], env=PR, runner=runner_with("registry")) == 2
    sha = re.search("manifest_sha256=([a-f0-9]{64})", capsys.readouterr().out).group(1)
    known = {A: BASE}
    line = "RELEASE_CHECK unchanged_control NOT_JUDGED:registry\n"
    assert offline(tmp_path, capsys, record, binding_row(A, A, sha, PR, known)) == (2, line, "")
    assert rr.read(record / "run_manifest.json")["requested"] == dict.fromkeys(speed.ROLES, f"{rr.REPOSITORY}:{BASE}")
    assert offline(tmp_path, capsys, record, binding_row(A, A, sha, PR, {A: "c" * 40}))[0] == 5
    assert offline(tmp_path, capsys, record, binding_row(A, B, sha, dict(PR, EVENT_NAME="workflow_dispatch")))[0] == 5


FULL_DISK = """
import json, os, resource, signal, subprocess, sys
from pathlib import Path
from tools.bench import release_record as rr
from tools.ci import release_bench as driver
driver.export = lambda check, dest: rr.check_files()
driver.platform.machine = lambda: "x86_64"
signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
def run(argv, timeout):
    # From here on the kernel refuses to write a file past 1,000 bytes.
    resource.setrlimit(resource.RLIMIT_FSIZE, (1000, resource.getrlimit(resource.RLIMIT_FSIZE)[1]))
    return subprocess.CompletedProcess(argv, 1, b"", b"")
sys.exit(driver.main(["--output", sys.argv[1]], env=json.loads(sys.argv[2]), runner=run))
"""


def test_failed_write_leaves_no_fragment_and_a_readable_record(tmp_path, capsys):
    record = tmp_path / "record"
    env = dict(DISPATCH, CANDIDATE=A, BASELINE=B)
    got = subprocess.run([sys.executable, "-c", FULL_DISK, str(record), json.dumps(env)], cwd=rr.ROOT, text=True,
                         capture_output=True, env={**driver.os.environ, **rr.RAILS, "PYTHONPATH": str(rr.ROOT)})
    assert got.returncode == 2, got.stderr
    assert "RELEASE_RECORD OSError" in got.stdout
    assert got.stdout.splitlines()[-1].endswith("NOT_JUDGED:write run=321 attempt=2 manifest_sha256=missing")
    assert [p.name for p in record.rglob("*")] == ["dispatch.json"]
    assert [p.name for p in tmp_path.iterdir()] == ["record"]
    row = dict(binding_row(A, B, None, env), interruption=dict(step="interruption", reason="write", part=None))
    code, out, err = offline(tmp_path, capsys, record, row)
    assert (code, out) == (2, "RELEASE_CHECK release NOT_JUDGED:write\n")
    assert err == "RELEASE_CHECK_GAP run=321 attempt=2 step=interruption reason=write part=none\n"


def test_kept_file_is_never_replaced(tmp_path):
    record, scratch = tmp_path / "record", tmp_path / "scratch"
    scratch.mkdir()
    d = driver.Driver(*driver.parse_inputs(DISPATCH), record, scratch)
    d.keep(record / "images/one", b"first")
    with pytest.raises(FileExistsError):
        d.keep(record / "images/one", b"second")
    assert (record / "images/one").read_bytes() == b"first" and not list(scratch.iterdir())


@pytest.mark.parametrize("role,rc,codes,expected", [
    ("candidate", 5, ["BENCH_RELEASE_LIMITS_FAILED", "BENCH_OUTPUT_WRITE_FAILED"], ("FAIL", "limits", None)),
    ("candidate", 137, [], ("FAIL", "limits", None)),
    ("candidate", 5, ["BENCH_OUTPUT_WRITE_FAILED"], ("NOT_JUDGED", None, "write")),
    ("baseline", 137, [], ("NOT_JUDGED", None, "production")),
])
def test_torn_times_do_not_cost_the_record(tmp_path, monkeypatch, role, rc, codes, expected):
    # The bench writes times.json in place. A full disk or a kill in the
    # middle leaves half a file, and the record still has to close.
    record, scratch = tmp_path / "record", tmp_path / "scratch"
    record.mkdir()
    scratch.mkdir()
    d = driver.Driver(*driver.parse_inputs(DISPATCH), record, scratch)
    release = "2" * 64
    d.run["images"] = {side: dict(image=ref, source_commit="a" * 40, probe=dict(release_id=release))
                       for side, ref in d.references.items()}
    slot = next(slot for slot in speed.ORDER if slot[2] == role)
    name = rr.series_dir(slot[0], role)

    def outputs(descriptor, leaf):
        for item in ("times.json", *rr.companions(release)):
            driver.install(leaf / name / item, b'{"entries":[{"processes":[')
        return {}

    def bench(kind, command, *, part="limits", number=0, mounts=None, timeout=300):
        d.begin(kind, role, part, number).update(
            command_sha256="d" * 64, container="c" * 64, create=0, start=True, attach=rc, wait=rc, inspect=0, cleanup=0,
            daemon=True, refusals=list(codes),
            state=dict(status="exited", started=True, started_at=driver.utc(), finished_at=driver.utc(), running=False,
                       exit_code=rc, oom=False, error=None, timeout=False, kill=None))
        return SimpleNamespace(returncode=rc, stdout=b"", stderr=b"")

    monkeypatch.setattr(d, "mounts", outputs)
    monkeypatch.setattr(d, "call", bench)
    with pytest.raises(driver.Stopped):
        d.measure(slot)
    assert d.finish()[:3] == expected
    run = rr.read(record / "run_manifest.json")
    torn = f"{name}/times.json"
    assert not (record / torn).exists() and torn not in [f["path"] for f in run["files"]]
    assert dict(path=torn, reason=expected[1] or expected[2]) in run["missing"]
