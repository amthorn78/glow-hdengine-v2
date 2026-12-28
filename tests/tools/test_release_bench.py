"""HDE-EPIC044 WU-PR-05: the release bench driver (``tools/ci/release_bench.py``).

Docker is injected: these tests start no container.  The runner below answers the
driver's commands the way the engine, the registry and the harness answer them on
the hosted runner, writing the files the real commands write, so the driver's
argv, checks, sequencing, manifest and exit status are exercised end to end.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Sequence

import pytest

from tools.bench import cold_start_record, declared_updates
from tools.ci import release_bench as rb

ROOT = Path(__file__).resolve().parents[2]
HEAD = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True, capture_output=True, check=True).stdout.strip()
BASE = "06f1e671ac31caa6a7a39515cb19153b7e025b2a"
DIGEST = "sha256:d20ef1e6e9ab287b40750c7d04de11c800a920bd0a517cb3a98d02aa90754ef6"
BASELINE_DIGEST = "sha256:" + "b" * 64
BASELINE_COMMIT = "b29599ff43d45882043c922e5e978feb62b3f46e"
RELEASE_ID = "c66d7e84231d6c6ec479870e53441cd4ae9390cd5f72ab7e6b6b82e039858c70"
BASELINE_RELEASE_ID = "a" * 64
EXPECTATIONS = b'{"release":"candidate"}\n'
BASELINE_EXPECTATIONS = b'{"release":"baseline"}\n'
DISPATCH_ENV = {"EVENT_NAME": "workflow_dispatch", "HEAD_SHA": HEAD, "CANDIDATE": f"{rb.REPOSITORY}@{DIGEST}",
                "BASELINE": f"{rb.REPOSITORY}@{BASELINE_DIGEST}"}
PR_ENV = {"EVENT_NAME": "pull_request", "HEAD_SHA": HEAD, "BASE_SHA": BASE}
#: What each image itself holds, as the driver's two reads answer (HDE-CRD-0006 WU-PR-03).
FACTS = {"dependency_lock_sha256": "2" * 64, "installed_set": "INSTALLED_SET_OK:exact:17", "python.version": "3.12.16"}
BASELINE_FACTS = {**FACTS, "dependency_lock_sha256": "1" * 64, "installed_set": "INSTALLED_SET_OK:exact:16"}
UNREADABLE = dict.fromkeys(FACTS)
DECLARED = "an-update"
DECLARED_ENV = {**DISPATCH_ENV, "DECLARED_UPDATE": DECLARED}
CLOSED = {"ALLOW_NETWORK": "0", "LANG": "C", "LC_ALL": "C", "SAFE_MODE": "1", "TZ": "UTC"}


def _inspect(digest: str, commit: str, release_id: str = RELEASE_ID) -> str:
    labels = {
        "org.opencontainers.image.revision": commit,
        "hde.release.source_commit": commit,
        "hde.release.release_id": release_id,
    }
    return json.dumps([{"RepoDigests": [f"{rb.REPOSITORY}@{digest}"], "Config": {"Labels": labels}}])


class FakeDocker:
    """Answers the driver's commands as the hosted runner would."""

    def __init__(self, *, compare_result: str = "PASS", pull_fails: bool = False, inspect_commit: str | None = None,
                 run_exit: int = 0, baseline_release_id: str = RELEASE_ID, copy_fails: tuple[str, str] | None = None,
                 facts: dict | None = None, baseline_facts: dict | None = None,
                 records: dict[str, str | None] | None = None) -> None:
        self.calls: list[list[str]] = []
        self.compare_result = compare_result
        self.pull_fails = pull_fails
        self.inspect_commit = inspect_commit
        self.run_exit = run_exit
        self.baseline_release_id = baseline_release_id
        self.copy_fails = copy_fails  # (the docker command that fails, the digest of the image it fails for)
        self.records = records or {}  # what a series that was asked to record writes instead; None: nothing
        self.facts = {DIGEST: {**FACTS, **(facts or {})}, BASELINE_DIGEST: {**BASELINE_FACTS, **(baseline_facts or {})}}

    def __call__(self, argv: Sequence[str], capture: bool) -> tuple[int, str]:
        argv = list(argv)
        self.calls.append(argv)
        if argv[:2] == ["git", "-C"]:
            return 0, HEAD + "\n"
        if argv[:2] == ["docker", "info"]:
            return 0, ""
        if argv[:2] == ["docker", "pull"]:
            return (1, "") if self.pull_fails else (0, "")
        if argv[:3] == ["docker", "image", "inspect"]:
            if BASELINE_DIGEST in argv[3]:
                return 0, _inspect(BASELINE_DIGEST, BASELINE_COMMIT, self.baseline_release_id)
            return 0, _inspect(DIGEST, self.inspect_commit or BASE)
        if argv[:2] == ["docker", "create"]:
            digest = argv[-1].split("@", 1)[1]
            return (1, "") if self.copy_fails == ("create", digest) else (0, f"container-of-{digest}\n")
        if argv[:2] == ["docker", "cp"]:
            container, _, source = argv[2].rpartition(":")
            assert source == "/app/tools/bench/expected_results.json"
            digest = container.removeprefix("container-of-")
            if self.copy_fails == ("cp", digest):
                return 1, ""
            Path(argv[3]).write_bytes(BASELINE_EXPECTATIONS if digest == BASELINE_DIGEST else EXPECTATIONS)
            return 0, ""
        if argv[:2] == ["docker", "rm"]:
            return 0, ""
        assert argv[:2] == ["docker", "run"]
        if "tools.bench" not in argv:
            return self._read(argv, capture)
        out_dir = Path(next(a.split(":")[0] for a in argv if a.endswith(":" + rb.CONTAINER_OUT)))
        command = argv[argv.index("tools.bench") + 1:]
        image = next(a for a in argv if a.startswith(rb.REPOSITORY + "@"))
        commit, release_id = (BASELINE_COMMIT, self.baseline_release_id) if BASELINE_DIGEST in image else (self.inspect_commit or BASE, RELEASE_ID)
        if command[0] == "run":
            target = out_dir / command[command.index("--out") + 1].removeprefix(rb.CONTAINER_OUT + "/")
            target.write_text(json.dumps({"comparability": {"release_id": release_id, "source": {"commit": commit, "tree": "image"}}}))
            for series in _recorded([argv]):
                record = self.records.get(series, json.dumps({"starts": [{"outcome": "sample"}] * 300}))
                if record is not None:
                    (target.parent / rb.COLD_START_RECORD).write_text(record)
            return self.run_exit, ""
        if command[0] == "compare":
            target = out_dir / command[command.index("--out") + 1].removeprefix(rb.CONTAINER_OUT + "/")
            target.write_text(json.dumps({"comparisons": [{"result": self.compare_result}]}))
            return (0 if self.compare_result == "PASS" else 1), ""
        assert command[0] == "verify"
        return (0, "SLO_VERIFY:PASS\n") if self.compare_result == "PASS" else (1, "SLO_VERIFY:FAIL\n")

    def _read(self, argv: list[str], capture: bool) -> tuple[int, str]:
        assert capture and argv[:5] == ["docker", "run", "--rm", "--network", "none"] and argv[6] == rb.CONTAINER_PYTHON
        facts = self.facts[argv[5].split("@", 1)[1]]
        if argv[7:] == ["/app/tools/ci/requirements_lock.py", "installed", "--mode", "exact"]:
            return (1, "") if facts["installed_set"] is None else (0, facts["installed_set"] + "\n")
        assert argv[7:] == ["-I", "-c", rb.RUNTIME_PROBE]
        runtime = {name: facts[name] for name in rb.RUNTIME_FACTS}
        return (1, "") if None in runtime.values() else (0, json.dumps(runtime) + "\n")

    def bench_calls(self) -> list[list[str]]:
        return [call for call in self.calls if "tools.bench" in call]


def _recorded(calls: list[list[str]]) -> list[str]:
    """The series named by the recording switch, one for each command that has it."""

    return [argument.removeprefix(rb.COLD_START_VARIABLE + "=") for call in calls for argument in call
            if argument.startswith(rb.COLD_START_VARIABLE)]


def _main(tmp_path: Path, env: dict[str, str], docker: FakeDocker) -> tuple[int, dict]:
    code = rb.main(["--output", str(tmp_path / "out")], env=env, runner=docker)
    manifest = json.loads((tmp_path / "out" / "run_manifest.json").read_text(encoding="utf-8"))
    return code, manifest


def test_a_pull_request_measures_the_base_image_twice_per_profile_and_completes(tmp_path: Path, capsys) -> None:
    docker = FakeDocker()
    code, manifest = _main(tmp_path, PR_ENV, docker)
    assert code == 0 and manifest["failure"] is None and manifest["mode"] == "repeatability"
    assert manifest["images"] == [{"digest": DIGEST, "reference": f"{rb.REPOSITORY}@{DIGEST}", "release_id": RELEASE_ID,
                                   "role": "candidate", "source_commit": BASE}]
    kinds = [step["kind"] for step in manifest["steps"]]
    per_profile = ["run:candidate-1", "run:candidate-2", "compare:repeatability", "verify"]
    reads = ["read:runtime:candidate", "read:installed:candidate"]
    assert kinds == ["head", "engine", "pull", "inspect", *reads, *per_profile, *per_profile]
    assert manifest["image_facts"] == {"candidate": FACTS} and manifest["declared_update"] is None
    assert manifest["results"] == {p: {"repeatability": "PASS", "verify": "PASS"} for p in rb.PROFILES}
    assert manifest["rails"] == CLOSED
    assert docker.calls[2] == ["docker", "pull", f"{rb.REPOSITORY}:{BASE}"]
    out = capsys.readouterr().out
    assert "RELEASE_BENCH_COMPLETE" in out and "RELEASE_BENCH_DECLARED_UPDATE" not in out
    for name, value in FACTS.items():
        assert f"RELEASE_BENCH_IMAGE:candidate:{name}:{value}\n" in out


def test_each_run_has_no_network_and_the_checkouts_harness_and_corpus_read_only(tmp_path: Path) -> None:
    docker = FakeDocker()
    _main(tmp_path, PR_ENV, docker)
    run = docker.bench_calls()[0]
    assert run[:10] == ["docker", "run", "--rm", "--init", "--network", "none", "--user", run[7], "--tmpfs", "/tmp"]
    assert [run[i + 1] for i, a in enumerate(run) if a == "-e"] == [f"{k}={v}" for k, v in CLOSED.items()]
    mounts = [run[i + 1] for i, a in enumerate(run) if a == "-v"]
    assert mounts[:2] == [f"{ROOT / 'tools/bench'}:/app/tools/bench:ro", f"{ROOT / 'fixtures/charts'}:/app/fixtures/charts:ro"]
    assert mounts[2] == f"{tmp_path / 'out' / 'default'}:/out"
    image = f"{rb.REPOSITORY}@{DIGEST}"
    assert run[run.index(image):] == [image, "/opt/venv/bin/python", "-m", "tools.bench", "run", "--profile", "default",
                                      "--out", "/out/candidate-1/bench_report.json", "--code-image", image, "--code-commit", BASE]


def test_a_comparator_fail_is_recorded_and_the_run_still_completes(tmp_path: Path, capsys) -> None:
    code, manifest = _main(tmp_path, PR_ENV, FakeDocker(compare_result="FAIL"))
    assert code == 0 and manifest["failure"] is None
    assert manifest["results"]["default"] == {"repeatability": "FAIL", "verify": "FAIL"}
    out = capsys.readouterr().out
    assert "RELEASE_BENCH_RESULT:default:repeatability:FAIL" in out and "RELEASE_BENCH_COMPLETE" in out


def test_a_dispatch_with_a_baseline_runs_regression_on_the_repeatability_output(tmp_path: Path) -> None:
    env = {"EVENT_NAME": "workflow_dispatch", "HEAD_SHA": HEAD, "CANDIDATE": f"{rb.REPOSITORY}@{DIGEST}",
           "BASELINE": f"{rb.REPOSITORY}@{BASELINE_DIGEST}"}
    docker = FakeDocker()
    code, manifest = _main(tmp_path, env, docker)
    assert code == 0 and manifest["mode"] == "regression"
    assert [image["role"] for image in manifest["images"]] == ["candidate", "baseline"]
    regression = next(call for call in docker.calls if "regression" in call)
    tail = regression[regression.index("regression"):]
    assert tail == ["regression", "--baseline", "/out/baseline/bench_report.json", "--candidate", "/out/repeatability.json",
                    "--out", "/out/regression.json"]
    assert manifest["results"]["long"] == {"regression": "PASS", "repeatability": "PASS", "verify": "PASS"}


@pytest.mark.parametrize(
    "env",
    [
        {"EVENT_NAME": "push", "HEAD_SHA": HEAD},
        {"EVENT_NAME": "pull_request", "HEAD_SHA": HEAD, "BASE_SHA": "main"},
        {"EVENT_NAME": "workflow_dispatch", "HEAD_SHA": HEAD, "CANDIDATE": f"{rb.REPOSITORY}:latest"},
        {"EVENT_NAME": "workflow_dispatch", "HEAD_SHA": HEAD, "CANDIDATE": f"ghcr.io/other/image@{DIGEST}"},
    ],
)
def test_invalid_inputs_are_refused_before_anything_runs(tmp_path: Path, env: dict[str, str], capsys) -> None:
    docker = FakeDocker()
    assert rb.main(["--output", str(tmp_path / "out")], env=env, runner=docker) == 2
    assert docker.calls == [] and capsys.readouterr().err.strip() == "RELEASE_BENCH_INPUT_INVALID"


def test_an_unpublished_base_image_is_a_missing_precondition(tmp_path: Path, capsys) -> None:
    code, manifest = _main(tmp_path, PR_ENV, FakeDocker(pull_fails=True))
    assert code == 1 and manifest["failure"] == f"RELEASE_BENCH_PRECONDITION_MISSING:image_not_published:{BASE}"
    assert not any(step["kind"].startswith("run:") for step in manifest["steps"])


def test_an_image_whose_labels_disagree_with_the_base_commit_is_refused(tmp_path: Path) -> None:
    code, manifest = _main(tmp_path, PR_ENV, FakeDocker(inspect_commit=BASELINE_COMMIT))
    assert code == 1 and manifest["failure"] == "RELEASE_BENCH_IMAGE_LABEL_MISMATCH:candidate"


def test_a_run_that_ends_without_a_report_is_incomplete(tmp_path: Path) -> None:
    code, manifest = _main(tmp_path, PR_ENV, FakeDocker(run_exit=5))
    assert code == 1 and manifest["failure"] == "RELEASE_BENCH_RUN_INCOMPLETE:default:run:candidate-1:5"


def test_a_head_other_than_the_event_head_is_refused(tmp_path: Path) -> None:
    code, manifest = _main(tmp_path, {**PR_ENV, "HEAD_SHA": "f" * 40}, FakeDocker())
    assert code == 1 and manifest["failure"] == "RELEASE_BENCH_HEAD_MISMATCH"


def _expectations_mounts(docker: FakeDocker) -> list[tuple[str, bytes]]:
    """(image digest, bytes mounted read-only at the harness's expectations path) of every bench container."""

    seen = []
    for call in docker.bench_calls():
        mounts = [call[i + 1] for i, a in enumerate(call) if a == "-v"]
        assert mounts[:2] == [f"{ROOT / 'tools/bench'}:/app/tools/bench:ro", f"{ROOT / 'fixtures/charts'}:/app/fixtures/charts:ro"]
        sources = [m.removesuffix(":/app/tools/bench/expected_results.json:ro") for m in mounts[3:]]
        assert len(sources) == 1 and sources[0] != mounts[3], "one read-only expectations mount"
        image = next(a for a in call if a.startswith(rb.REPOSITORY + "@"))
        seen.append((image.split("@", 1)[1], Path(sources[0]).read_bytes()))
    return seen


def test_images_of_different_releases_are_each_checked_against_their_own_expectations(tmp_path: Path) -> None:
    docker = FakeDocker(baseline_release_id=BASELINE_RELEASE_ID)
    code, manifest = _main(tmp_path, DISPATCH_ENV, docker)
    assert code == 0 and manifest["failure"] is None and manifest["mode"] == "regression"
    assert [image["release_id"] for image in manifest["images"]] == [RELEASE_ID, BASELINE_RELEASE_ID]
    candidate, baseline = (DIGEST, EXPECTATIONS), (BASELINE_DIGEST, BASELINE_EXPECTATIONS)
    # Per profile: two candidate runs, the baseline run, then compare, compare and verify in the candidate's image.
    assert _expectations_mounts(docker) == [candidate, candidate, baseline, candidate, candidate, candidate] * 2
    recorded = {"baseline": hashlib.sha256(BASELINE_EXPECTATIONS).hexdigest(), "candidate": hashlib.sha256(EXPECTATIONS).hexdigest()}
    assert manifest["expectations_sha256"] == recorded
    outputs = {entry["path"]: entry["sha256"] for entry in manifest["outputs"]}
    assert {role: outputs[f"expectations/{role}.json"] for role in recorded} == recorded


def test_a_pull_request_checks_the_base_image_against_its_own_expectations(tmp_path: Path) -> None:
    docker = FakeDocker()
    code, manifest = _main(tmp_path, PR_ENV, docker)
    assert code == 0 and _expectations_mounts(docker) == [(DIGEST, EXPECTATIONS)] * 8
    assert manifest["expectations_sha256"] == {"candidate": hashlib.sha256(EXPECTATIONS).hexdigest()}


@pytest.mark.parametrize("command", ["create", "cp"])
@pytest.mark.parametrize(("role", "digest"), [("candidate", DIGEST), ("baseline", BASELINE_DIGEST)])
def test_unreadable_expectations_end_the_run_before_any_measurement(tmp_path: Path, capsys, command: str, role: str, digest: str) -> None:
    docker = FakeDocker(copy_fails=(command, digest))
    code, manifest = _main(tmp_path, DISPATCH_ENV, docker)
    assert code == 1 and manifest["failure"] == f"RELEASE_BENCH_EXPECTATIONS_UNAVAILABLE:{role}"
    assert capsys.readouterr().err.strip() == f"RELEASE_BENCH_EXPECTATIONS_UNAVAILABLE:{role}"
    assert role not in manifest["expectations_sha256"]
    assert not any(call[:2] == ["docker", "run"] for call in docker.calls)
    created = [c for c in docker.calls if c[:2] == ["docker", "create"]]
    removed = [c for c in docker.calls if c[:2] == ["docker", "rm"]]
    assert len(removed) == len(created) - (command == "create")


def test_the_rails_come_from_the_validated_job_definition() -> None:
    assert rb.job_rails(ROOT) == CLOSED


# --- Declared updates and what each image holds (HDE-CRD-0006 WU-PR-03) ---------


@pytest.fixture()
def declared_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An invented declaration of the lock, from the baseline image's value to the candidate's."""

    path = tmp_path / "declared_updates.json"
    fields = {"dependency_lock_sha256": {"baseline": BASELINE_FACTS["dependency_lock_sha256"],
                                         "candidate": FACTS["dependency_lock_sha256"]}}
    path.write_text(json.dumps({"schema_version": declared_updates.SCHEMA, "declarations": [
        {"authority": "invented", "baseline_image": DISPATCH_ENV["BASELINE"], "fields": fields, "name": DECLARED}]}))
    load = declared_updates.load
    monkeypatch.setattr(declared_updates, "load", lambda name: load(name, path))
    return path


def test_a_declared_dispatch_checks_both_images_first_and_names_the_declaration(
    tmp_path: Path, declared_file: Path, capsys
) -> None:
    docker = FakeDocker(inspect_commit=HEAD)
    code, manifest = _main(tmp_path, DECLARED_ENV, docker)
    assert code == 0 and manifest["failure"] is None and manifest["declared_update"] == DECLARED
    assert manifest["image_facts"] == {"baseline": BASELINE_FACTS, "candidate": FACTS}
    kinds = [step["kind"] for step in manifest["steps"]]
    first_run = kinds.index("run:candidate-1")
    assert [k for k in kinds if k.startswith("read:")] == [k for k in kinds[:first_run] if k.startswith("read:")] == [
        "read:runtime:candidate", "read:installed:candidate", "read:runtime:baseline", "read:installed:baseline"]
    named = [call for call in docker.calls if "--declared-update" in call]
    assert len(named) == 2 and all(call[-2:] == ["--declared-update", DECLARED] and "regression" in call for call in named)
    assert f"RELEASE_BENCH_DECLARED_UPDATE:{DECLARED}\n" in capsys.readouterr().out


@pytest.mark.parametrize(("facts", "baseline_facts", "failure"), [
    ({"dependency_lock_sha256": "3" * 64}, {}, "candidate:dependency_lock_sha256"),
    ({}, {"dependency_lock_sha256": "3" * 64}, "baseline:dependency_lock_sha256"),
    ({"python.version": "3.14.11"}, {}, "candidate:python.version"),
    ({}, {"python.version": "3.12.15"}, "candidate:python.version"),
    ({"installed_set": None}, {}, "candidate:installed_set"),
    ({}, {"installed_set": None}, "baseline:installed_set"),
    (UNREADABLE, {}, "candidate:dependency_lock_sha256"),
    ({}, UNREADABLE, "baseline:dependency_lock_sha256"),
])
def test_an_image_that_disagrees_with_the_declaration_stops_the_run_before_measuring(
    tmp_path: Path, declared_file: Path, facts: dict, baseline_facts: dict, failure: str
) -> None:
    docker = FakeDocker(inspect_commit=HEAD, facts=facts, baseline_facts=baseline_facts)
    code, manifest = _main(tmp_path, DECLARED_ENV, docker)
    assert code == 1 and manifest["failure"] == f"RELEASE_BENCH_DECLARED_UPDATE_MISMATCH:{failure}"
    assert docker.bench_calls() == [] and manifest["results"] == {}
    assert set(manifest["image_facts"]) == {"baseline", "candidate"}


def test_a_declared_candidate_must_be_the_dispatched_commits_image(tmp_path: Path, declared_file: Path) -> None:
    docker = FakeDocker()  # an image of BASE, not of HEAD
    code, manifest = _main(tmp_path, DECLARED_ENV, docker)
    assert code == 1 and manifest["failure"] == "RELEASE_BENCH_IMAGE_LABEL_MISMATCH:candidate"
    assert docker.bench_calls() == []


@pytest.mark.parametrize(("change", "failure"), [
    ({"DECLARED_UPDATE": "no-such-update"}, "BENCH_DECLARED_UPDATE_UNKNOWN"),
    ({"BASELINE": f"{rb.REPOSITORY}@{DIGEST}", "CANDIDATE": DISPATCH_ENV["BASELINE"]},
     "RELEASE_BENCH_DECLARED_UPDATE_MISMATCH:baseline:image"),
    ({"BASELINE": f"{rb.REPOSITORY}@sha256:{'e' * 64}"}, "RELEASE_BENCH_DECLARED_UPDATE_MISMATCH:baseline:image"),
    (None, "BENCH_DECLARED_UPDATE_INVALID"),
], ids=["unknown-name", "reversed", "another-baseline", "broken-file"])
def test_a_declaration_that_cannot_apply_stops_the_run_before_any_pull(
    tmp_path: Path, declared_file: Path, change: dict | None, failure: str
) -> None:
    if change is None:
        declared_file.write_text("{}")
    docker = FakeDocker(inspect_commit=HEAD)
    code, manifest = _main(tmp_path, {**DECLARED_ENV, **(change or {})}, docker)
    assert code == 2 and manifest["failure"] == failure
    assert not any(call[0] == "docker" for call in docker.calls)


@pytest.mark.parametrize("change", [{"BASELINE": ""}, {"DECLARED_UPDATE": "Not A Name"}])
def test_a_declaration_without_a_baseline_or_with_a_malformed_name_is_an_invalid_input(
    tmp_path: Path, change: dict, capsys
) -> None:
    docker = FakeDocker()
    assert rb.main(["--output", str(tmp_path / "out")], env={**DECLARED_ENV, **change}, runner=docker) == 2
    assert docker.calls == [] and capsys.readouterr().err.strip() == "RELEASE_BENCH_INPUT_INVALID"
    assert rb.DECLARED_NAME.pattern == declared_updates.NAME.pattern


def test_without_a_declaration_the_reads_are_recorded_and_decide_nothing(tmp_path: Path, capsys) -> None:
    docker = FakeDocker(baseline_facts=UNREADABLE)
    code, manifest = _main(tmp_path, DISPATCH_ENV, docker)
    assert code == 0 and manifest["failure"] is None and manifest["declared_update"] is None
    assert manifest["image_facts"] == {"baseline": UNREADABLE, "candidate": FACTS}
    assert not any("--declared-update" in call for call in docker.calls)
    assert "RELEASE_BENCH_IMAGE:baseline:python.version:UNREADABLE\n" in capsys.readouterr().out


def test_a_pull_request_never_uses_a_declaration(tmp_path: Path) -> None:
    docker = FakeDocker()
    code, manifest = _main(tmp_path, {**PR_ENV, "BASELINE": DISPATCH_ENV["BASELINE"], "DECLARED_UPDATE": DECLARED}, docker)
    assert code == 0 and manifest["mode"] == "repeatability" and manifest["declared_update"] is None
    assert not any("--declared-update" in call for call in docker.calls)


# --- The record of cold starts (HDE-CRD-0006 WU-PR-12) --------------------------


def test_a_named_dispatch_asks_exactly_its_six_measured_runs_to_record(tmp_path: Path, declared_file: Path, capsys) -> None:
    docker = FakeDocker(inspect_commit=HEAD)
    code, manifest = _main(tmp_path, DECLARED_ENV, docker)
    assert code == 0 and manifest["failure"] is None
    measured = [call for call in docker.bench_calls() if call[call.index("tools.bench") + 1] == "run"]
    assert _recorded(docker.calls) == _recorded(measured) == ["candidate-1", "candidate-2", "baseline"] * 2
    for call, series in zip(measured, _recorded(measured)):
        assert [call[i + 1] for i, a in enumerate(call) if a == "-e"] == [
            *(f"{k}={v}" for k, v in CLOSED.items()), f"{rb.COLD_START_VARIABLE}={series}"]
        assert f"/out/{series}/bench_report.json" in call  # a report keeps its command line, which stays as it was
    listed = [output["path"] for output in manifest["outputs"] if output["path"].endswith(rb.COLD_START_RECORD)]
    assert listed == sorted(f"{profile}/{series}/cold_starts.json" for profile in rb.PROFILES for series in rb.SERIES)
    out = capsys.readouterr().out
    for profile in rb.PROFILES:
        for series in rb.SERIES:
            assert f"RELEASE_BENCH_COLD_STARTS:{profile}:{series}:300/300\n" in out
    assert (rb.SERIES, rb.COLD_START_VARIABLE, rb.COLD_START_RECORD) == (
        cold_start_record.SERIES, cold_start_record.SERIES_VARIABLE, cold_start_record.FILE_NAME)


@pytest.mark.parametrize("env", [PR_ENV, DISPATCH_ENV], ids=["pull-request", "strict-dispatch"])
def test_no_other_mode_records(tmp_path: Path, env: dict[str, str], capsys) -> None:
    docker = FakeDocker()
    code, manifest = _main(tmp_path, env, docker)
    assert code == 0 and _recorded(docker.calls) == []
    assert not any(output["path"].endswith(rb.COLD_START_RECORD) for output in manifest["outputs"])
    assert "COLD_STARTS" not in capsys.readouterr().out


def test_a_missing_or_broken_record_is_said_and_fails_nothing(tmp_path: Path, declared_file: Path, capsys) -> None:
    partial = json.dumps({"starts": [{"outcome": "sample"}] * 7 + [{"outcome": "missing"}] * 293})
    docker = FakeDocker(inspect_commit=HEAD, records={"candidate-1": None, "candidate-2": '{"starts": [', "baseline": partial})
    code, manifest = _main(tmp_path, DECLARED_ENV, docker)
    assert code == 0 and manifest["failure"] is None
    assert manifest["results"] == {p: {"regression": "PASS", "repeatability": "PASS", "verify": "PASS"} for p in rb.PROFILES}
    out = capsys.readouterr().out
    assert "RELEASE_BENCH_COMPLETE\n" in out
    for series, state in (("candidate-1", "NO_RECORD"), ("candidate-2", "NO_RECORD"), ("baseline", "7/300")):
        assert f"RELEASE_BENCH_COLD_STARTS:long:{series}:{state}\n" in out


def test_a_run_that_ends_early_keeps_its_own_failure_and_names_the_missing_records(
    tmp_path: Path, declared_file: Path, capsys
) -> None:
    code, manifest = _main(tmp_path, DECLARED_ENV, FakeDocker(inspect_commit=HEAD, run_exit=5))
    assert code == 1 and manifest["failure"] == "RELEASE_BENCH_RUN_INCOMPLETE:default:run:candidate-1:5"
    out = capsys.readouterr().out
    assert "RELEASE_BENCH_COLD_STARTS:default:candidate-1:300/300\n" in out
    assert out.count(":NO_RECORD\n") == 5
