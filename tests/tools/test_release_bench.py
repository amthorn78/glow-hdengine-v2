"""The release check (``tools/ci/release_bench.py``).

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

from tools.bench import governance_table, surfaces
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
CLOSED = {"ALLOW_NETWORK": "0", "LANG": "C", "LC_ALL": "C", "SAFE_MODE": "1", "TZ": "UTC"}


def _inspect(digest: str, commit: str, release_id: str = RELEASE_ID) -> str:
    labels = {
        "org.opencontainers.image.revision": commit,
        "hde.release.source_commit": commit,
        "hde.release.release_id": release_id,
    }
    return json.dumps([{"RepoDigests": [f"{rb.REPOSITORY}@{digest}"], "Config": {"Labels": labels}}])


def _report(profile: str, release_id: str, commit: str, factor: float) -> str:
    """What the harness writes for one series: every governed surface with its median."""

    entries = [{"cache_temperature": t, "profile": profile, "result": "PASS", "surface": cls.name,
                "statistics": {"percentiles": {"p50": {"ns": int(factor * (900_000_000 if t == "cold" else 30_000_000))}}}}
               for cls in surfaces.UNIT_CLASSES if cls.kind == "governed_surface" for t in ("warm", "cold")]
    return json.dumps({"comparability": {"release_id": release_id, "source": {"commit": commit}}, "entries": entries})


class FakeDocker:
    """Answers the driver's commands as the hosted runner would."""

    def __init__(self, *, factor: float = 1.0, verify: int = 0, proof: tuple[int, int] = (0, 0), pull_fails: bool = False,
                 inspect_commit: str | None = None, run_exit: int = 0, baseline_release_id: str = RELEASE_ID,
                 copy_fails: tuple[str, str] | None = None, facts: dict | None = None, wrong: str = "") -> None:
        self.calls: list[list[str]] = []
        self.wrong = wrong  # whose rounds hold a wrong answer: the harness writes the report and exits 1
        self.factor = factor  # how much longer than production the candidate takes
        self.verify, self.proof, self.run_exit = verify, proof, run_exit
        self.pull_fails, self.inspect_commit, self.copy_fails = pull_fails, inspect_commit, copy_fails
        self.baseline_release_id = baseline_release_id
        self.facts = {DIGEST: {**FACTS, **(facts or {})}, BASELINE_DIGEST: BASELINE_FACTS}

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
            digest = argv[2].rpartition(":")[0].removeprefix("container-of-")
            if self.copy_fails == ("cp", digest):
                return 1, ""
            Path(argv[3]).write_bytes(BASELINE_EXPECTATIONS if digest == BASELINE_DIGEST else EXPECTATIONS)
            return 0, ""
        if argv[:2] == ["docker", "rm"]:
            return 0, ""
        assert argv[:2] == ["docker", "run"] and argv[argv.index("--network") + 1] == "none"
        digest = next(a for a in argv if a.startswith(rb.REPOSITORY + "@")).split("@", 1)[1]
        if "tools.errors.failure_code_proof" in argv:
            assert capture and "--read-only" in argv and digest == DIGEST
            return (self.proof[0], '{"captures":[]}\n') if "run" == argv[-3] else (self.proof[1], "")
        if "tools.bench" not in argv:
            return self._read(argv, digest)
        command = argv[argv.index("tools.bench") + 1:]
        if command[0] == "verify":
            return self.verify, "SLO_VERIFY:release_performance_admission:NOT_APPLICABLE:no_comparison\nSLO_VERIFY:PASS\n"
        out_dir = Path(next(a.split(":")[0] for a in argv if a.endswith(":" + rb.CONTAINER_OUT)))
        target = out_dir / command[command.index("--out") + 1].removeprefix(rb.CONTAINER_OUT + "/")
        commit, release_id = (BASELINE_COMMIT, self.baseline_release_id) if digest == BASELINE_DIGEST else (BASE, RELEASE_ID)
        slow = self.factor if "candidate" in target.as_posix() else 1.0
        if self.run_exit in (0, 1):
            target.write_text(_report(command[command.index("--profile") + 1], release_id, commit, slow))
        return (1 if self.wrong and target.parent.name == self.wrong else self.run_exit), ""

    def _read(self, argv: list[str], digest: str) -> tuple[int, str]:
        facts = self.facts[digest]
        if argv[7:] == ["/app/tools/ci/requirements_lock.py", "installed", "--mode", "exact"]:
            return (1, "") if facts["installed_set"] is None else (0, facts["installed_set"] + "\n")
        assert argv[7:] == ["-I", "-c", rb.RUNTIME_PROBE]
        return 0, json.dumps({name: facts[name] for name in rb.RUNTIME_FACTS}) + "\n"

    def series(self) -> list[tuple[str, str]]:
        """(series, image digest) of every measured series, in order."""

        return [(call[call.index("--out") + 1].split("/", 2)[2].rsplit("/", 1)[0],
                 next(a for a in call if a.startswith(rb.REPOSITORY + "@")).split("@", 1)[1])
                for call in self.calls if "tools.bench" in call and "run" in call[call.index("tools.bench"):]]


def _main(tmp_path: Path, env: dict[str, str], docker: FakeDocker) -> tuple[int, dict]:
    code = rb.main(["--output", str(tmp_path / "out")], env=env, runner=docker)
    return code, json.loads((tmp_path / "out" / "run_manifest.json").read_text(encoding="utf-8"))


def test_a_sound_image_passes_and_the_last_line_says_so(tmp_path: Path, capsys) -> None:
    code, manifest = _main(tmp_path, DISPATCH_ENV, FakeDocker(baseline_release_id=BASELINE_RELEASE_ID))
    assert (code, manifest["result"], manifest["failure"]) == (0, "PASS", None)
    assert {name: check["result"] for name, check in manifest["checks"].items()} == dict.fromkeys(
        ("error_codes", "installed", "limits", "speed"), "PASS")
    assert [image["role"] for image in manifest["images"]] == ["candidate", "baseline"] and manifest["rails"] == CLOSED
    assert capsys.readouterr().out.splitlines()[-1] == "RELEASE_CHECK:PASS"


def test_production_and_candidate_alternate_and_each_uses_its_own_expectations(tmp_path: Path) -> None:
    docker = FakeDocker(baseline_release_id=BASELINE_RELEASE_ID)
    _main(tmp_path, DISPATCH_ENV, docker)
    expected = [("limits", DIGEST)]
    for number in range(1, governance_table.RELEASE_ROUNDS + 1):
        pair = [(f"round-{number}/production", BASELINE_DIGEST), (f"round-{number}/candidate", DIGEST)]
        expected += pair if number % 2 else pair[::-1]
    assert docker.series() == expected
    for call in (c for c in docker.calls if "tools.bench" in c):
        assert "--read-only" in call, "a writable image hides slow starts (found by running it as root)"
        mounts = [call[i + 1] for i, a in enumerate(call) if a == "-v"]
        assert mounts[:2] == [f"{ROOT / 'tools/bench'}:/app/tools/bench:ro", f"{ROOT / 'fixtures/charts'}:/app/fixtures/charts:ro"]
        own = BASELINE_EXPECTATIONS if any(BASELINE_DIGEST in a for a in call) else EXPECTATIONS
        assert Path(mounts[3].removesuffix(":/app/tools/bench/expected_results.json:ro")).read_bytes() == own
        assert [call[i + 1] for i, a in enumerate(call) if a == "-e"] == [f"{k}={v}" for k, v in CLOSED.items()]


@pytest.mark.parametrize(("docker", "failed"), [
    (FakeDocker(factor=1.2), "speed"),
    (FakeDocker(verify=1), "limits"),
    (FakeDocker(proof=(1, 1)), "error_codes"),
    (FakeDocker(proof=(0, 1)), "error_codes"),
    (FakeDocker(facts={"installed_set": None}), "installed"),
    (FakeDocker(factor=1.2, verify=1), "limits"),
    (FakeDocker(proof=(1, 1), verify=1), "error_codes,limits"),
    (FakeDocker(wrong="candidate"), "speed"),
])
def test_a_faulty_image_fails_and_the_last_line_names_what_failed(tmp_path: Path, docker: FakeDocker, failed: str, capsys) -> None:
    code, manifest = _main(tmp_path, DISPATCH_ENV, docker)
    assert (code, manifest["result"], manifest["failure"]) == (3, "FAIL", None)
    assert capsys.readouterr().out.splitlines()[-1] == f"RELEASE_CHECK:FAIL:{failed}"


def test_a_broken_image_is_never_called_not_judged_and_its_speed_is_not_measured(tmp_path: Path) -> None:
    """Otherwise the advice to run the check again would send an operator round in circles."""

    docker = FakeDocker(verify=1)
    code, manifest = _main(tmp_path, DISPATCH_ENV, docker)
    assert code == 3 and [name for name, _ in docker.series()] == ["limits"] and "speed" not in manifest["checks"]


def test_another_python_and_other_packages_are_said_and_fail_nothing(tmp_path: Path, capsys) -> None:
    code, _ = _main(tmp_path, DISPATCH_ENV, FakeDocker(facts={"python.version": "3.14.11"}))
    out = capsys.readouterr().out
    assert code == 0 and "RELEASE_CHECK_CHANGED:python.version:3.12.16->3.14.11\n" in out
    assert f"RELEASE_CHECK_CHANGED:dependency_lock_sha256:{'1' * 64}->{'2' * 64}\n" in out


def test_any_published_image_can_be_checked_whatever_main_holds(tmp_path: Path) -> None:
    code, manifest = _main(tmp_path, DISPATCH_ENV, FakeDocker())
    assert code == 0 and HEAD not in {image["source_commit"] for image in manifest["images"]}


def test_a_change_to_the_check_runs_it_on_an_unchanged_version(tmp_path: Path) -> None:
    docker = FakeDocker()
    code, manifest = _main(tmp_path, PR_ENV, docker)
    assert code == 0 and {image["digest"] for image in manifest["images"]} == {DIGEST}
    assert docker.calls[2] == ["docker", "pull", f"{rb.REPOSITORY}:{BASE}"]


@pytest.mark.parametrize("env", [
    {"EVENT_NAME": "push", "HEAD_SHA": HEAD},
    {**PR_ENV, "BASE_SHA": "main"},
    {**DISPATCH_ENV, "HEAD_SHA": "main"},
    {**DISPATCH_ENV, "CANDIDATE": f"{rb.REPOSITORY}:latest"},
    {**DISPATCH_ENV, "CANDIDATE": f"ghcr.io/other/image@{DIGEST}"},
    {**DISPATCH_ENV, "BASELINE": ""},
])
def test_invalid_inputs_are_refused_before_anything_runs(tmp_path: Path, env: dict[str, str], capsys) -> None:
    docker = FakeDocker()
    assert rb.main(["--output", str(tmp_path / "out")], env=env, runner=docker) == 2
    assert docker.calls == [] and capsys.readouterr().err.strip() == "RELEASE_BENCH_INPUT_INVALID"


@pytest.mark.parametrize(("env", "docker", "failure"), [
    (PR_ENV, FakeDocker(pull_fails=True), f"RELEASE_BENCH_PRECONDITION_MISSING:image_not_published:{BASE}"),
    (DISPATCH_ENV, FakeDocker(pull_fails=True), "RELEASE_BENCH_IMAGE_UNAVAILABLE:candidate"),
    (PR_ENV, FakeDocker(inspect_commit=BASELINE_COMMIT), "RELEASE_BENCH_IMAGE_LABEL_MISMATCH:candidate"),
    ({**PR_ENV, "HEAD_SHA": "f" * 40}, FakeDocker(), "RELEASE_BENCH_HEAD_MISMATCH"),
    (DISPATCH_ENV, FakeDocker(run_exit=5), "RELEASE_BENCH_RUN_INCOMPLETE:limits:5"),
    (DISPATCH_ENV, FakeDocker(verify=5), "RELEASE_BENCH_RUN_INCOMPLETE:verify:5"),
    (DISPATCH_ENV, FakeDocker(proof=(2, 0)), "RELEASE_BENCH_RUN_INCOMPLETE:error_codes:2"),
    (DISPATCH_ENV, FakeDocker(proof=(0, 2)), "RELEASE_BENCH_RUN_INCOMPLETE:error_codes:2"),
    (DISPATCH_ENV, FakeDocker(copy_fails=("create", DIGEST)), "RELEASE_BENCH_EXPECTATIONS_UNAVAILABLE:candidate"),
    (DISPATCH_ENV, FakeDocker(copy_fails=("cp", BASELINE_DIGEST)), "RELEASE_BENCH_EXPECTATIONS_UNAVAILABLE:baseline"),
])
def test_a_check_that_cannot_finish_judges_nothing(tmp_path: Path, env: dict, docker: FakeDocker, failure: str, capsys) -> None:
    code, manifest = _main(tmp_path, env, docker)
    assert (code, manifest["result"], manifest["failure"]) == (1, None, failure)
    assert capsys.readouterr().out.splitlines()[-1] == f"RELEASE_CHECK:NOT_JUDGED:{failure}"


def test_the_governed_surfaces_and_the_rails_have_one_home(tmp_path: Path) -> None:
    assert rb.GOVERNED == tuple(cls.name for cls in surfaces.UNIT_CLASSES if cls.kind == "governed_surface")
    assert rb.job_rails(ROOT) == CLOSED


def test_the_manifest_lists_every_output_with_its_digest(tmp_path: Path) -> None:
    _, manifest = _main(tmp_path, DISPATCH_ENV, FakeDocker())
    for entry in manifest["outputs"]:
        assert hashlib.sha256((tmp_path / "out" / entry["path"]).read_bytes()).hexdigest() == entry["sha256"]
    assert len(manifest["outputs"]) == 2 + 1 + 1 + 2 * governance_table.RELEASE_ROUNDS
