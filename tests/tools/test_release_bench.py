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
                 run_exit: int = 0, baseline_release_id: str = RELEASE_ID, copy_fails: tuple[str, str] | None = None) -> None:
        self.calls: list[list[str]] = []
        self.compare_result = compare_result
        self.pull_fails = pull_fails
        self.inspect_commit = inspect_commit
        self.run_exit = run_exit
        self.baseline_release_id = baseline_release_id
        self.copy_fails = copy_fails  # (the docker command that fails, the digest of the image it fails for)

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
        out_dir = Path(next(a.split(":")[0] for a in argv if a.endswith(":" + rb.CONTAINER_OUT)))
        command = argv[argv.index("tools.bench") + 1:]
        image = next(a for a in argv if a.startswith(rb.REPOSITORY + "@"))
        commit, release_id = (BASELINE_COMMIT, self.baseline_release_id) if BASELINE_DIGEST in image else (BASE, RELEASE_ID)
        if command[0] == "run":
            target = out_dir / command[command.index("--out") + 1].removeprefix(rb.CONTAINER_OUT + "/")
            target.write_text(json.dumps({"comparability": {"release_id": release_id, "source": {"commit": commit, "tree": "image"}}}))
            return self.run_exit, ""
        if command[0] == "compare":
            target = out_dir / command[command.index("--out") + 1].removeprefix(rb.CONTAINER_OUT + "/")
            target.write_text(json.dumps({"comparisons": [{"result": self.compare_result}]}))
            return (0 if self.compare_result == "PASS" else 1), ""
        assert command[0] == "verify"
        return (0, "SLO_VERIFY:PASS\n") if self.compare_result == "PASS" else (1, "SLO_VERIFY:FAIL\n")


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
    assert kinds == ["head", "engine", "pull", "inspect", *per_profile, *per_profile]
    assert manifest["results"] == {p: {"repeatability": "PASS", "verify": "PASS"} for p in rb.PROFILES}
    assert manifest["rails"] == CLOSED
    assert docker.calls[2] == ["docker", "pull", f"{rb.REPOSITORY}:{BASE}"]
    assert "RELEASE_BENCH_COMPLETE" in capsys.readouterr().out


def test_each_run_has_no_network_and_the_checkouts_harness_and_corpus_read_only(tmp_path: Path) -> None:
    docker = FakeDocker()
    _main(tmp_path, PR_ENV, docker)
    run = next(call for call in docker.calls if call[:2] == ["docker", "run"])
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
    for call in (c for c in docker.calls if c[:2] == ["docker", "run"]):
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
