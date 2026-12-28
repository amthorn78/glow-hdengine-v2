#!/usr/bin/env python3
"""The release bench driver (HDE-EPIC044 WU-PR-05; HDE-DIST004.3).

The one job of ``.github/workflows/release-bench.yml`` runs this driver and
nothing else.  It is the release comparator of HDE Governance §6.1.3: both reports
of each comparison come from this one job, on one runner, with no intentionally
concurrent workload.

* The harness and the corpus come from this checkout: ``tools/bench/`` and
  ``fixtures/charts/`` are mounted read-only over the image's own copies.
* The bench expectations come from each image: its own
  ``tools/bench/expected_results.json`` is copied out once and mounted read-only
  over the checkout's in every container of that image, so images of different
  releases can be compared (HDE-CRD-0005 WU-PR-15).  The harness still refuses
  expectations that do not belong to the image's admitted release.
* The code under test comes from each published image, run by digest: its tree
  at ``/app`` (the harness's root, because the harness file is mounted there),
  its interpreter and its installed set.  ``--code-image``/``--code-commit``
  give the run the image's identity, which its tree cannot supply through git.
* Before the first measurement the driver reads from each image itself the SHA-256
  of its ``requirements.lock``, its interpreter's version and whether its installed
  set equals its lock (HDE-CRD-0006 WU-PR-03).  Every mode records and prints them.
* Every container runs with ``--network none``; the harness's guard still counts
  attempts.  The rails are read from the validated ``bench_math_transport`` job
  definition, the one home of those values.

Inputs come from the environment the workflow sets:

* ``pull_request``: the candidate is the published image of the pull request's
  base commit (``BASE_SHA``); repeatability only.  An unpublished image is a
  missing precondition, reported and never emulated or rebuilt.
* ``workflow_dispatch``: ``CANDIDATE`` and, optionally, ``BASELINE``, each
  ``ghcr.io/amthorn78/glow-hdengine-v2@sha256:<64 hex>``; with a baseline the
  regression comparison runs on the repeatability output.  ``DECLARED_UPDATE``
  optionally names one declaration of ``tools/bench/declared_updates.json`` in this
  checkout.  The run then stops before the first measurement unless the baseline is
  the declared image, the candidate was built from the dispatched commit, and both
  images hold what the declaration states and agree on every other runtime fact.  An
  installed set is not compared between the images: each only has to equal its own
  image's lock, so the two package counts may differ.

For each of ``default`` and ``long``: candidate run 1, candidate run 2, the
baseline run when given, ``compare repeatability``, ``compare regression`` when a
baseline is given, then ``verify`` on the last output.  Everything is written
under ``--output`` with ``run_manifest.json``, which holds the SHA-256 of each
image's expectations by role.

Only a dispatch that names a declared update records its cold starts (HDE-CRD-0006
WU-PR-12): each measured run gets its series' name in the environment of its container
and writes ``cold_starts.json`` beside its report.  One line per series says how many of
its planned starts have a time.  A missing or broken record fails nothing here;
``python -m tools.bench cold-starts --run <output>`` checks the records.

Exit 0 when every run, comparison and verification completed, whatever the
comparisons found: a comparator FAIL is a recorded measurement, not a failure of
this job.  Non-zero only when the run could not complete (one value-free token on
stderr): 2 for invalid inputs, 1 otherwise.  Standard library only.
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
from itertools import product
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = "hde_release_bench_run.v1"
REPOSITORY = "ghcr.io/amthorn78/glow-hdengine-v2"
REFERENCE = re.compile(re.escape(REPOSITORY) + r"@sha256:[0-9a-f]{64}")
COMMIT = re.compile(r"[0-9a-f]{40}")
RELEASE_ID = re.compile(r"[0-9a-f]{64}")
PROFILES = ("default", "long")
DECLARED_NAME = re.compile(r"[a-z0-9][a-z0-9.-]{0,63}")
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
#: The three measured runs of a profile, and the names of ``tools/bench/cold_start_record.py``.
SERIES = ("candidate-1", "candidate-2", "baseline")
COLD_START_VARIABLE = "HDE_BENCH_COLD_START_SERIES"
COLD_START_RECORD = "cold_starts.json"
EXIT_COMPLETE = 0
EXIT_INCOMPLETE = 1
EXIT_INPUT = 2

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
    baseline: str | None
    expected_candidate_commit: str | None
    declared_update: str | None = None

    @property
    def mode(self) -> str:
        return "regression" if self.baseline else "repeatability"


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
    results: dict[str, dict[str, str]] = field(default_factory=dict)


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
        return Inputs(event, head, f"{REPOSITORY}:{base}", None, base)
    if event == "workflow_dispatch":
        candidate = env.get("CANDIDATE", "")
        baseline = env.get("BASELINE", "") or None
        if not REFERENCE.fullmatch(candidate) or (baseline is not None and not REFERENCE.fullmatch(baseline)):
            raise ReleaseBenchError("RELEASE_BENCH_INPUT_INVALID", EXIT_INPUT)
        declared = env.get("DECLARED_UPDATE", "") or None
        if declared is None:
            return Inputs(event, head, candidate, baseline, None)
        if baseline is None or not DECLARED_NAME.fullmatch(declared):
            raise ReleaseBenchError("RELEASE_BENCH_INPUT_INVALID", EXIT_INPUT)
        # The candidate is the image of the reviewed commit that carries the declaration.
        return Inputs(event, head, candidate, baseline, head, declared)
    raise ReleaseBenchError("RELEASE_BENCH_INPUT_INVALID", EXIT_INPUT)


def _import_from(root: Path) -> None:
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))


def load_declaration(inputs: Inputs, root: Path = ROOT) -> Any:
    """The named declaration of this checkout, or ``None`` when the dispatch names none."""

    if inputs.declared_update is None:
        return None
    _import_from(root)
    from tools.bench import declared_updates

    try:
        declared = declared_updates.load(inputs.declared_update)
    except declared_updates.BenchRefusal as refusal:
        raise ReleaseBenchError(refusal.code, EXIT_INPUT) from None
    if declared.baseline_image != inputs.baseline:
        raise ReleaseBenchError("RELEASE_BENCH_DECLARED_UPDATE_MISMATCH:baseline:image", EXIT_INPUT)
    return declared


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
    command: Sequence[str], recorded_series: str | None = None
) -> list[str]:
    """One bench command inside ``image``: no network; the checkout's harness and corpus and the image's own
    expectations read-only.  ``recorded_series`` turns on the record of cold starts."""

    argv = ["docker", "run", "--rm", "--init", "--network", "none", "--user", f"{uid}:{gid}", "--tmpfs", "/tmp"]
    for key, value in rails.items():
        argv += ["-e", f"{key}={value}"]
    if recorded_series is not None:
        argv += ["-e", f"{COLD_START_VARIABLE}={recorded_series}"]
    for source, target in HARNESS_MOUNTS:
        argv += ["-v", f"{checkout / source}:{target}:ro"]
    argv += ["-v", f"{out_dir}:{CONTAINER_OUT}", "-v", f"{expectations}:{CONTAINER_EXPECTATIONS}:ro"]
    argv += [image.reference, CONTAINER_PYTHON, "-m", "tools.bench", *command]
    return argv


def run_command(profile: str, role: str, image: Image) -> list[str]:
    return [
        "run", "--profile", profile, "--out", f"{CONTAINER_OUT}/{role}/{REPORT_NAME}",
        "--code-image", image.reference, "--code-commit", image.source_commit,
    ]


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
        self.declared: Any = None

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
            if self.inputs.event == "pull_request" and role == "candidate":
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

    def check_declared(self) -> None:
        """Under a named declaration each image holds the values it states, and the two agree on the rest.

        An installed set only has to equal its own image's lock, which its read checked.
        """

        if self.declared is None:
            return
        for side, role in enumerate(("baseline", "candidate")):
            for name, value in self.record.facts[role].items():
                expected = value
                if name in self.declared.fields:
                    expected = self.declared.fields[name][side]
                elif name in RUNTIME_FACTS:
                    expected = self.record.facts["baseline"][name]
                if value is None or value != expected:
                    raise ReleaseBenchError(f"RELEASE_BENCH_DECLARED_UPDATE_MISMATCH:{role}:{name}")

    def bench(self, kind: str, image: Image, profile: str, command: Sequence[str], expect: Path,
              recorded_series: str | None = None) -> dict[str, Any]:
        out_dir = self.output / profile
        argv = container_argv(image, rails=self.rails, checkout=self.root, expectations=self.expectations_path(image),
                              out_dir=out_dir, uid=self.uid, gid=self.gid, command=command, recorded_series=recorded_series)
        code, _ = self._step(kind, argv)
        value = _load(expect)
        if code not in (0, 1) or value is None:
            raise ReleaseBenchError(f"RELEASE_BENCH_RUN_INCOMPLETE:{profile}:{kind}:{code}")
        return value

    def measure(self, profile: str, role: str, image: Image) -> None:
        (self.output / profile / role).mkdir(parents=True, exist_ok=False)
        value = self.bench(f"run:{role}", image, profile, run_command(profile, role, image),
                           self.output / profile / role / REPORT_NAME, role if self.declared is not None else None)
        comparability = value.get("comparability") or {}
        if (comparability.get("release_id") != image.release_id
                or (comparability.get("source") or {}).get("commit") != image.source_commit):
            raise ReleaseBenchError(f"RELEASE_BENCH_IDENTITY_MISMATCH:{profile}:{role}")

    def compare(self, profile: str, candidate: Image, baseline: Image | None) -> None:
        results: dict[str, str] = {}
        rep = self.bench("compare:repeatability", candidate, profile, [
            "compare", "repeatability",
            "--first", f"{CONTAINER_OUT}/candidate-1/{REPORT_NAME}",
            "--second", f"{CONTAINER_OUT}/candidate-2/{REPORT_NAME}",
            "--out", f"{CONTAINER_OUT}/repeatability.json",
        ], self.output / profile / "repeatability.json")
        results["repeatability"] = str((rep.get("comparisons") or [{}])[-1].get("result"))
        last = "repeatability.json"
        if baseline is not None:
            reg = self.bench("compare:regression", candidate, profile, [
                "compare", "regression",
                "--baseline", f"{CONTAINER_OUT}/baseline/{REPORT_NAME}",
                "--candidate", f"{CONTAINER_OUT}/repeatability.json",
                "--out", f"{CONTAINER_OUT}/regression.json",
                *(["--declared-update", self.declared.name] if self.declared is not None else []),
            ], self.output / profile / "regression.json")
            results["regression"] = str((reg.get("comparisons") or [{}])[-1].get("result"))
            last = "regression.json"
        argv = container_argv(candidate, rails=self.rails, checkout=self.root,
                              expectations=self.expectations_path(candidate), out_dir=self.output / profile,
                              uid=self.uid, gid=self.gid, command=["verify", "--report", f"{CONTAINER_OUT}/{last}"])
        code, out = self._step("verify", argv, capture=True)
        if code not in (0, 1) or not out.strip():
            raise ReleaseBenchError(f"RELEASE_BENCH_RUN_INCOMPLETE:{profile}:verify:{code}")
        (self.output / profile / "slo_verify.txt").write_text(out, encoding="utf-8")
        sys.stdout.write(out)
        results["verify"] = "PASS" if code == 0 else "FAIL"
        self.record.results[profile] = results

    def execute(self) -> None:
        self.check_head()
        self.declared = load_declaration(self.inputs, self.root)
        self.rails = job_rails(self.root)
        self.check_engine()
        candidate = self.pull("candidate", self.inputs.candidate, self.inputs.expected_candidate_commit)
        self.record.images.append(candidate)
        self.read_expectations(candidate)
        baseline = None
        if self.inputs.baseline:
            baseline = self.pull("baseline", self.inputs.baseline, None)
            self.record.images.append(baseline)
            self.read_expectations(baseline)
        for image in self.record.images:
            self.read_facts(image)
        self.check_declared()
        for profile in PROFILES:
            self.measure(profile, "candidate-1", candidate)
            self.measure(profile, "candidate-2", candidate)
            if baseline is not None:
                self.measure(profile, "baseline", baseline)
            self.compare(profile, candidate, baseline)

    def cold_start_lines(self) -> list[str]:
        """What each series of a named run recorded: starts with a time, of the planned ones.  It decides nothing."""

        lines = []
        for profile, series in product(PROFILES, SERIES) if self.declared is not None else ():
            record = _load(self.output / profile / series / COLD_START_RECORD)
            try:
                starts = record["starts"]
                state = f"{sum(start['outcome'] == 'sample' for start in starts)}/{len(starts)}"
            except (KeyError, TypeError):
                state = "NO_RECORD"
            lines.append(f"RELEASE_BENCH_COLD_STARTS:{profile}:{series}:{state}")
        return lines

    def manifest(self, failure: str | None) -> dict[str, Any]:
        outputs = []
        if self.output.exists():
            for path in sorted(p for p in self.output.rglob("*") if p.is_file() and p.name != "run_manifest.json"):
                outputs.append({"path": path.relative_to(self.output).as_posix(), "sha256": _sha256(path),
                                "size_bytes": path.stat().st_size})
        return {
            "declared_update": self.inputs.declared_update,
            "event": self.inputs.event,
            "expectations_sha256": self.record.expectations,
            "failure": failure,
            "head_commit": self.inputs.head_sha,
            "image_facts": self.record.facts,
            "images": [image.__dict__ for image in self.record.images],
            "mode": self.inputs.mode,
            "outputs": outputs,
            "rails": self.rails,
            "results": self.record.results,
            "run": {"attempt": os.environ.get("GITHUB_RUN_ATTEMPT", ""), "id": os.environ.get("GITHUB_RUN_ID", "")},
            "schema_version": SCHEMA,
            "steps": self.record.steps,
        }


def _summary(manifest: Mapping[str, Any]) -> list[str]:
    lines = []
    if manifest["declared_update"] is not None:
        lines.append(f"RELEASE_BENCH_DECLARED_UPDATE:{manifest['declared_update']}")
    for role, facts in manifest["image_facts"].items():
        lines.extend(f"RELEASE_BENCH_IMAGE:{role}:{name}:{value or 'UNREADABLE'}" for name, value in facts.items())
    for profile, results in manifest["results"].items():
        for name, result in results.items():
            lines.append(f"RELEASE_BENCH_RESULT:{profile}:{name}:{result}")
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
    lines = _summary(manifest) + driver.cold_start_lines()
    lines.append("RELEASE_BENCH_COMPLETE" if failure is None else f"RELEASE_BENCH_INCOMPLETE:{failure}")
    for line in lines:
        print(line)
    summary = env.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write("### Release bench\n\n" + "\n".join(f"- `{line}`" for line in lines) + "\n")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
