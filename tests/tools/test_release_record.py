"""S21 replay from ten native reports with deterministic process timings."""
from __future__ import annotations

import copy
import json
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from tools.bench import compare, corpus, harness, release_record as rr, release_speed as speed, report
from tools.ci import release_bench as driver, release_image, requirements_lock

ROOT = rr.ROOT
CHECK = "c" * 40
BASE = "a" * 40
RELEASE = release_image.probe_identity()["release_id"]


@pytest.fixture(scope="module")
def parity():
    manifest = corpus.load_manifest(ROOT)
    data = harness.run_parity(root=ROOT, env=harness.child_environment(), profile="default",
                              manifest_sha256=manifest.sha256, release_id=RELEASE, pairs=2)
    assert not data["failure"], data["failure"]
    return data


def image(role, ref, commit, folder):
    folder.mkdir(parents=True)
    for name, src in (("manifest.json", "catalog/manifest.json"), ("requirements.lock", "requirements.lock"),
                      ("expected_results.json", "tools/bench/expected_results.json")):
        shutil.copyfile(ROOT / src, folder / name)
    package = rr.read(folder / "manifest.json")
    lock = (folder / "requirements.lock").read_text()
    pins, problems = requirements_lock.parse_lock(lock)
    assert not problems
    pairs = [[name, str(pin.version)] for name, pin in pins.items()]
    inventory = dict(prefix="/opt/venv", base_prefix="/usr/local", distributions=pairs, result="PASS")
    (folder / "installed.json").write_bytes(rr.canonical(inventory))
    probe = release_image.probe_identity()
    labels = {"org.opencontainers.image.source": rr.SOURCE, "org.opencontainers.image.revision": commit,
              "hde.release.source_commit": commit, **{"hde.release." + k: v for k, v in probe.items()}}
    identity = dict(image=ref, source_commit=commit, probe=probe, requested=ref, labels=labels,
                    machine="x86_64", architecture="amd64", os="linux", workdir="/app", executable=rr.PYTHON,
                    effective=[10001, 10001], user="10001:10001", version=package["version"], members=package["files"],
                    python=dict(implementation=platform.python_implementation(), version=platform.python_version()),
                    goldens=dict(sha256=rr.fingerprint(ROOT / rr.GOLDENS)["sha256"], result="PASS", count=8,
                                 config_id="m10-relevance-centers-type-v2.0.0"),
                    proof_inputs={k: rr.fingerprint(ROOT / k)["sha256"] for k in rr.PROOF_INPUTS},
                    expectations_sha256=rr.fingerprint(folder / "expected_results.json")["sha256"])
    (folder / "identity.json").write_bytes(rr.canonical(identity))
    return identity


def pull_command(ref):
    return rr.digest(rr.canonical(["pull", ref]))


def create_series(root, run, slot, parity, slower):
    n, pos, role = slot
    identity = run["images"][role]
    target = rr.series_dir(n, role)
    folder = root / target
    folder.mkdir(parents=True)
    d, subject = rr.descriptor(run, slot), rr.subject(identity)
    facts = report.collect_comparability(ROOT, release_id=RELEASE, manifest_sha256=corpus.load_manifest(ROOT).sha256,
                                         child_environment=harness.child_environment(), code_under_test=subject)
    facts["architecture"] = "x86_64"
    entries, traces = [], []
    for unit, temperature in speed.KEYS:
        shape = speed.table.run_shape("default", temperature)
        value = 1_000_000
        if slower and unit == speed.UNITS[0] and role == "candidate" and temperature == "cold" and n <= 3:
            value += 5_000_001
        times = [value] * shape.measured_total
        rows = [dict(index=i, discarded=shape.warmup_per_process, collected=shape.measured_per_process,
                     outcome="PASS", samples_ns=times[:shape.measured_per_process]) for i in range(shape.processes)]
        traces.append(SimpleNamespace(shape=shape, unit=unit, trace=rows))
        entries.append(rr.rebuild_entry(unit, temperature, times, parity))
    command = ["python", "-m", "tools.bench", *rr.bench_args(target, subject)]
    native = report.build_report(facts, entries, parent_guard_attempts=0, command=command,
                                 parity=harness.parity_block(parity), transport=harness.transport_block(parity),
                                 counters=harness.run_counters(parity, "default"), code_under_test=subject)
    written = report.write_run_outputs(native, folder / "bench_report.json", root=ROOT, snapshots=parity["snapshots"])
    rr.write_times(folder, d, subject, RELEASE, written, traces)
    return rr.series(folder, d, identity, root / "images" / role / "expected_results.json")


@pytest.fixture(scope="module", params=["unchanged_control", "slow_control"])
def archive(request, tmp_path_factory, parity):
    slower = request.param == "slow_control"
    folder = tmp_path_factory.mktemp("release")
    root = folder / "run"
    root.mkdir()
    env = dict(EVENT_NAME="workflow_dispatch", HEAD_SHA=CHECK, GITHUB_RUN_ID="123", GITHUB_RUN_ATTEMPT="3",
               CANDIDATE=rr.SLOW if slower else rr.STAGE_ONE, BASELINE=rr.STAGE_ONE)
    d = driver.Driver(*driver.parse_inputs(env), root, folder)
    run = d.run
    d.begin_record()
    run["check_files"] = rr.check_files()
    for role in speed.ROLES:
        commit = BASE if role == "baseline" or not slower else "b" * 40
        run["images"][role] = image(role, d.references[role], commit, root / "images" / role)
    candidate = run["images"]["candidate"]
    proof, verdict = rr.proof_contract(candidate)
    proofs = root / "failure_codes"
    driver.install(proofs / "expected.json", rr.canonical(rr.proof_hashes(proof, candidate["proof_inputs"])))
    for i in (1, 2):
        dest = proofs / f"{i:02}"
        driver.install(dest / "record.json", rr.canonical(proof))
        for name in rr.PROOF_FILES[1:]:
            driver.install(dest / name, verdict)
    for kind, role, part, n in rr.schedule():
        step = d.begin(kind, role, part, n)
        step.update(daemon=True, command_sha256="d" * 64, verdict="PASS")
        if kind == "pull":
            step["command_sha256"] = pull_command(d.references[role])
        if kind == "bench":
            command = [rr.PYTHON, "-m", "tools.bench", *rr.bench_args(rr.series_dir(n, role), rr.subject(run["images"][role]))]
            step["command_sha256"] = rr.digest(rr.canonical(command))
        if kind != "pull":
            step.update(container=f"{len(run['steps']):064x}", create=0, start=True, attach=0, wait=0, inspect=0, cleanup=0,
                        state=dict(status="exited", started=True, started_at=driver.utc(), finished_at=driver.utc(),
                                   running=False, exit_code=0, oom=False, error=None, timeout=False, kill=None))
    d.rows = [create_series(root, run, slot, parity, slower) for slot in speed.ORDER]
    def local_replay():
        rr.draft_replay(root, d.run)
        replay = copy.deepcopy(d.run["steps"][-1])
        replay.update(kind="replay", role="check", part=None, number=0, container="e" * 64)
        d.run["steps"].append(replay)
    d.recheck = local_replay
    answer, part, _, sha = d.finish()
    assert (answer, part) == (("FAIL", "speed") if slower else ("PASS", None))
    binding = dict(ordinal=1, purpose=request.param, event=env["EVENT_NAME"], check_commit=CHECK,
                   run_id=123, run_attempt=3, interruption=None, manifest_sha256=sha,
                   **{role: rr.subject(identity) for role, identity in run["images"].items()})
    return root, binding, int(slower)


def test_complete_vote_and_all_public_readers(archive, tmp_path):
    root, row, code = archive
    requested = root / f"bench_report_{RELEASE}.json"
    binding = tmp_path / "binding"
    binding.write_bytes(rr.canonical([row]))
    before = {p: p.stat().st_mtime_ns for p in root.rglob("*")}
    for args in (["verify-release", "--run", str(root)], ["verify", "--report", str(requested)]):
        result = subprocess.run([sys.executable, "-m", "tools.bench", *args, "--binding", str(binding)],
                                cwd=ROOT, text=True, capture_output=True)
        assert result.returncode == code, result.stderr
        assert result.stdout.strip() == f"RELEASE_CHECK {row['purpose']} " + ("FAIL:speed" if code else "PASS")
        assert not result.stderr
    assert {p: p.stat().st_mtime_ns for p in root.rglob("*")} == before
    report_data = rr.read(requested)
    assert report_data["actual_counts"] == rr.EXPECTED
    assert len(report_data["votes"]) == 8 and len(report_data["comparisons"]) == 40
    assert report_data["transport"]["checks"]["a7_capture"] == "PASS"
    assert report_data["provenance"]["code_under_test"] == row["candidate"]
    assert len(rr.read(root / "run_manifest.json")["copies"]) == 6
    for name in rr.companions(RELEASE):
        assert (root / name).read_bytes() == (root / "round-01/candidate" / name).read_bytes()
    assert rr.verify(binding, run=root, requested=root / "round-01/candidate/bench_report.json") == 5


def test_binding_attempt_order_and_terminal_answer(archive, tmp_path, capsys):
    source, row, code = archive
    parent = tmp_path / row["candidate"]["image"][-64:]
    binding = tmp_path / "retained"
    gap = dict(step="bench", reason="runner", part=None)
    prior = dict(row, run_id=122, interruption=gap, manifest_sha256=None)
    shutil.copytree(source, parent / "attempt-02")
    current = dict(row, ordinal=2)
    binding.write_bytes(rr.canonical([prior, current]))
    assert rr.verify(binding, attempts=parent) == code
    for field, wrong in (("ordinal", 3), ("check_commit", "a" * 40), ("run_attempt", 7), ("purpose", "release"),
                         ("manifest_sha256", "0" * 64), ("run_id", 122)):
        binding.write_bytes(rr.canonical([prior, {**current, field: wrong}]))
        assert rr.verify(binding, attempts=parent) == 5
    for change in (dict(reason="unattributed"), dict(part="limits")):
        binding.write_bytes(rr.canonical([dict(prior, interruption={**gap, **change}), current]))
        assert rr.verify(binding, attempts=parent) == 5
    assert "FAIL:limits" in capsys.readouterr().err
    binding.write_bytes(rr.canonical([prior, current, dict(prior, ordinal=3, run_id=124)]))
    assert rr.verify(binding, attempts=parent) == 5
    assert ("FAIL:speed" if code else "PASS") in capsys.readouterr().err


@pytest.mark.parametrize("damage", ["extra", "swapped", "dropped", "link", "times", "answer", "verdict", "slot", "order",
                                    "requested", "dispatch", "pull"])
def test_no_internal_rehash_can_hide_damage(archive, tmp_path, damage):
    source, original, _ = archive
    root = tmp_path / "run"
    shutil.copytree(source, root)
    manifest = root / "run_manifest.json"
    run = rr.read(manifest)
    times = root / "round-01/candidate/times.json"
    if damage == "extra":
        (root / "extra").write_bytes(b"")
    if damage == "swapped":
        shutil.copyfile(root / "round-01/baseline/times.json", times)
    if damage == "dropped":
        times.unlink()
    if damage == "link":
        times.unlink()
        times.symlink_to(source / "round-01/candidate/times.json")
    if damage == "times":
        raw = rr.read(times)
        raw["entries"][0]["processes"][0]["samples_ns"][0] = True
        times.write_bytes(rr.canonical(raw))
    if damage == "answer":
        run["answer"] = "FAIL" if run["answer"] == "PASS" else "PASS"
    if damage == "order":
        run["steps"][0], run["steps"][1] = run["steps"][1], run["steps"][0]
    if damage == "requested":
        run["requested"]["baseline"] = rr.PREFIX + "7" * 64
    if damage == "dispatch":
        path = root / "dispatch.json"
        path.write_bytes(rr.canonical(dict(rr.read(path), run_id=122)))
    if damage == "pull":
        run["steps"][7]["command_sha256"] = "7" * 64
    if damage == "verdict":
        (root / "failure_codes/02/run_verdict.txt").write_bytes(b"PASS\n")
    if damage == "slot":
        path = root / "failure_codes/01/record.json"
        data = rr.read(path)
        data["captures"][-1] = data["captures"][0]
        path.write_bytes(rr.canonical(data))
    for row in run["files"]:
        if (root / row["path"]).is_file():
            row.update(rr.fingerprint(root / row["path"]))
    manifest.write_bytes(rr.canonical(run))
    binding = tmp_path / "binding"
    binding.write_bytes(rr.canonical([dict(original, manifest_sha256=rr.digest(manifest.read_bytes()))]))
    assert rr.verify(binding, run=root) == 5


def test_fully_bound_by_role(archive):
    root, _, _ = archive
    run = rr.read(root / "run_manifest.json")
    identity = run["images"]["candidate"]
    original = rr.read(root / "round-01/candidate/bench_report.json")["comparability"]
    actual = rr.comparable(original, identity, original["fixture_manifest_sha256"])
    for field in compare.comparability_fields():
        changed = dict(actual)
        del changed[field]
        a = dict(role="candidate", comparability=actual)
        b = dict(role="baseline", comparability=changed)
        assert rr.differences(a, dict(b, role="candidate")) == {field}
        changed[field] = "different"
        assert bool(rr.differences(a, b)) == (field not in rr.ROLE_FIELDS)
    for key in ("sha256", "size", "path"):
        bad = copy.deepcopy(identity)
        bad["members"][0][key] = None
        with pytest.raises(ValueError):
            rr.verify_image(root / "images/candidate", bad, None)
    for key in identity["labels"]:
        bad = copy.deepcopy(identity)
        bad["labels"][key] = "wrong"
        with pytest.raises(ValueError):
            rr.verify_image(root / "images/candidate", bad, None)


def test_exact_package_set_each_side(archive, tmp_path):
    root, _, _ = archive
    for role in speed.ROLES:
        folder = tmp_path / role
        shutil.copytree(root / "images" / role, folder)
        data = rr.read(folder / "installed.json")
        values = data["distributions"]
        for changed in (values[1:], values + [values[0]], values + [["extra", "1"]], [["bad", "!"]]):
            (folder / "installed.json").write_bytes(rr.canonical(dict(data, distributions=changed)))
            with pytest.raises(ValueError):
                rr.verify_installed(folder)


def test_hard_conditions_and_nested_counts(archive):
    root, _, _ = archive
    folder = root / "round-01/candidate"
    source = rr.read(folder / "bench_report.json")
    from tools.bench import expected
    answers = expected.load(ROOT)
    for block in ("parity", "transport"):
        for key in source[block]["checks"]:
            value = copy.deepcopy(source)
            value[block]["checks"][key] = "FAIL"
            with pytest.raises(ValueError):
                rr.validate_parity(folder, value, answers)
    first = rr.read(folder / "times.json")["entries"][0]
    for key, value in (("discarded", 99), ("index", True), ("collected", 1001), ("samples_ns", [])):
        changed = copy.deepcopy(first)
        changed["processes"][0][key] = value
        with pytest.raises(ValueError):
            rr.samples(changed, first["surface"], first["temperature"])


def test_check_refusals_cover_the_schema_and_refuse_unknown_fields():
    for field in report.REQUIRED_RUN_FIELDS:
        assert rr.check_refusal("BENCH_REPORT_FIELD_MISSING:" + field)
    for field in (*report.REQUIRED_ENTRY_FIELDS, *report._STATISTICS_FIELDS, "statistics.counters", "budget.p95.result"):
        assert rr.check_refusal("BENCH_REPORT_FIELD_MISSING:entries[7]." + field)
    assert not rr.check_refusal("BENCH_REPORT_FIELD_MISSING:arbitrary")
    assert not rr.check_refusal("BENCH_REPORT_FIELD_MISSING:entries[20].result")


def test_failure_before_measurement_is_replayable(tmp_path):
    root = tmp_path / "run"
    root.mkdir()
    env = dict(EVENT_NAME="workflow_dispatch", HEAD_SHA=CHECK, GITHUB_RUN_ID="123", GITHUB_RUN_ATTEMPT="3",
               CANDIDATE=rr.SLOW, BASELINE=rr.STAGE_ONE)
    d = driver.Driver(*driver.parse_inputs(env), root, tmp_path)
    d.run["check_files"] = rr.check_files()
    d.begin("pull", "candidate")["command_sha256"] = pull_command(rr.SLOW)
    d.conclude(external="registry", keep=True)
    answer, part, reason, sha = d.finish()
    assert (answer, part, reason) == ("NOT_JUDGED", None, "registry")
    binding = dict(ordinal=1, purpose="slow_control", event="workflow_dispatch", check_commit=CHECK,
                   run_id=123, run_attempt=3, interruption=None, manifest_sha256=sha,
                   candidate=dict(image=rr.SLOW, source_commit="b" * 40),
                   baseline=dict(image=rr.STAGE_ONE, source_commit=BASE))
    assert rr.verify_run(root, binding) == (answer, part, reason)
    run = rr.read(root / "run_manifest.json")
    assert run["missing"] and all(value == 0 for value in run["actual_counts"].values())


def test_invalid_publication_or_duplicate_keys_rejected(tmp_path):
    path = tmp_path / "record"
    for data in (b'{"a":1,"a":2}\n', b'{"a":NaN}\n', b'{"a":1}', b'{"a":1}\n\n'):
        path.write_bytes(data)
        with pytest.raises(ValueError):
            rr.read(path)
    assert not rr.positive(True)


def test_computed_limits_do_not_vote_with_tails():
    for unit, temp in speed.KEYS:
        if temp != "warm":
            continue
        budget = speed.table.release_budget(unit)
        for name in ("p95", "p99"):
            maximum = int(getattr(budget, f"{name}_ms")) * 1_000_000
            for n in range(1, 6):
                for excess in (0, 1):
                    tail = 251 if name == "p95" else 51
                    times = [n] * (5000 - tail) + [maximum + excess] * tail
                    from tools.bench import stats
                    pct = stats.percentiles(times)
                    assert speed.limits(unit, pct)[name]["failed"] is bool(excess)
                    assert speed.slow(pct["p50"]["ns"], n, "warm")["slow"] is False

def test_installed_replay_uses_the_subject_header(archive, tmp_path):
    root, _, _ = archive
    folder = tmp_path / "subject"
    shutil.copytree(root / "images/candidate", folder)
    identity = rr.read(folder / "identity.json")
    other = "3.13"
    identity["python"]["version"] = other + ".1"
    (folder / "identity.json").write_bytes(rr.canonical(identity))
    with pytest.raises(ValueError, match="interpreter"):
        rr.verify_installed(folder)
    path = folder / "requirements.lock"
    header = requirements_lock.INTERPRETER_HEADER
    original = path.read_text().replace(header, header.rsplit(" ", 1)[0] + " " + other)
    path.write_text(original)
    rr.verify_installed(folder)
    assert path.read_text() == original


def replayed(monkeypatch, capsys, source, target, folders=None, fail_at=None, tail=None, **env):
    """Run the real driver over the payloads of a finished run, up to a write that fails."""
    full = rr.read(source / "run_manifest.json")
    release = full["images"]["candidate"]["probe"]["release_id"]
    steps = [step for step in full["steps"] if step["kind"] != "replay"]

    def execute(self):
        self.run.update(check_files=rr.check_files(), images=copy.deepcopy(full["images"]), steps=copy.deepcopy(steps))
        for item in full["files"]:
            if item["step"] not in ("answer", "dispatch") and (folders is None or item["path"].startswith(folders)):
                driver.install(self.output / item["path"], (source / item["path"]).read_bytes())
        self.rows = rr.read(source / f"bench_report_{release}.json")["series"]
        self.step = self.run["steps"][-1]
        if tail:
            tail(self)

    install = driver.install

    def full_disk(path, data, *staging):
        if fail_at and path == target / fail_at.format(release=release):
            raise OSError(28, "No space left on device")
        return install(path, data, *staging)

    values = dict(EVENT_NAME=full["event"], HEAD_SHA=full["check_commit"], GITHUB_RUN_ID=str(full["run_id"]),
                  GITHUB_RUN_ATTEMPT=str(full["run_attempt"]),
                  **{role.upper(): full["images"][role]["image"] for role in speed.ROLES})
    values.update(env)
    capsys.readouterr()
    with monkeypatch.context() as patch:
        patch.setattr(driver.Driver, "execute", execute)
        patch.setattr(driver.Driver, "recheck", lambda self: None)
        patch.setattr(driver, "install", full_disk)
        code = driver.main(["--output", str(target)], env=values)
    return code, capsys.readouterr().out


def offline(tmp_path, capsys, folders, rows):
    """Both read-only commands on the same bytes. One run has both forms."""
    base = tmp_path / "offline"
    shutil.rmtree(base, ignore_errors=True)
    parent = base / rows[0]["candidate"]["image"][-64:]
    for i, folder in enumerate(folders, 1):
        shutil.copytree(folder, parent / f"attempt-{i:02}", symlinks=True)
    binding = base / "binding"
    binding.write_bytes(rr.canonical([dict(row, ordinal=i) for i, row in enumerate(rows, 1)]))
    capsys.readouterr()
    results = [(rr.verify(binding, attempts=parent), *capsys.readouterr())]
    if len(rows) == 1:
        results.append((rr.verify(binding, run=folders[0]), *capsys.readouterr()))
        assert results[0] == results[1]
    return results[0]


def interrupted(row, part, reason="write", step="answer"):
    return dict(row, manifest_sha256=None, interruption=dict(step=step, reason=reason, part=part))


def gap_line(row):
    gap = row["interruption"]
    return (f"RELEASE_CHECK_GAP run={row['run_id']} attempt={row['run_attempt']} step={gap['step']} "
            f"reason={gap['reason']} part={gap['part'] or 'none'}\n")


def test_denied_second_pull_is_bound_to_the_unpulled_image(archive, tmp_path, monkeypatch, capsys):
    source, row, _ = archive
    baseline, other = (rr.PREFIX + digit * 64 for digit in "67")
    record = tmp_path / "record"

    def denied(self):
        self.run["images"].pop("baseline")
        self.run["steps"] = self.run["steps"][:7]
        self.runner, self.rows = lambda argv, timeout: subprocess.CompletedProcess(argv, 125, b"", b""), []
        self.pull("baseline")

    code, log = replayed(monkeypatch, capsys, source, record, ("images/candidate/",), tail=denied, BASELINE=baseline)
    assert code == 2 and "RELEASE_CHECK release NOT_JUDGED:registry" in log
    right = dict(row, purpose="release", baseline=dict(image=baseline, source_commit="6" * 40),
                 manifest_sha256=rr.digest((record / "run_manifest.json").read_bytes()))
    assert offline(tmp_path, capsys, [record], [right]) == (2, "RELEASE_CHECK release NOT_JUDGED:registry\n", "")
    wrong = dict(right, baseline=dict(image=other, source_commit="7" * 40))
    assert offline(tmp_path, capsys, [record], [wrong])[:2] == (5, "")


@pytest.mark.parametrize("fail_at", ["parity_identity_{release}.log", "bench_report_{release}.json", "run_manifest.json"])
def test_interrupted_write_keeps_the_logged_answer(archive, tmp_path, monkeypatch, capsys, fail_at):
    source, row, slow = archive
    record = tmp_path / "record"
    code, log = replayed(monkeypatch, capsys, source, record, fail_at=fail_at)
    answer = "FAIL:speed" if slow else "NOT_JUDGED:write"
    assert code == (1 if slow else 2) and "RELEASE_RECORD OSError" in log
    assert log.splitlines()[-1].endswith(f"{answer} run=123 attempt=3 manifest_sha256=missing")
    assert ("RELEASE_FAILURE step=answer role=candidate part=speed" in log) == bool(slow)
    assert not (record / "run_manifest.json").exists() and len(list(record.rglob("times.json"))) == 10
    # A complete PASS or FAIL report can be among the retained files. Only
    # the log decides, in both directions.
    assert any(record.glob("bench_report_*")) == (fail_at == "run_manifest.json")
    before = {p: p.stat().st_mtime_ns for p in record.rglob("*")}
    for part in ("speed", "failure_codes", None):
        gap = interrupted(row, part)
        expected = f"FAIL:{part}" if part else "NOT_JUDGED:write"
        assert offline(tmp_path, capsys, [record], [gap]) == (
            1 if part else 2, f"RELEASE_CHECK {row['purpose']} {expected}\n", gap_line(gap))
    assert {p: p.stat().st_mtime_ns for p in record.rglob("*")} == before
    failed = interrupted(row, "speed")
    code, out, err = offline(tmp_path, capsys, [record, source], [failed, dict(row, run_id=124)])
    assert (code, out) == (5, "")
    assert err == gap_line(failed) + f"PRIOR RELEASE_CHECK {row['purpose']} FAIL:speed\nRELEASE_CHECK_INVALID:terminal\n"


def test_whole_new_attempt_after_an_interruption_with_retained_files(archive, tmp_path, monkeypatch, capsys):
    source, row, slow = archive
    record = tmp_path / "record"
    replayed(monkeypatch, capsys, source, record, ("images/", "failure_codes/"), fail_at="run_manifest.json",
             tail=lambda self: self.rows.clear(), GITHUB_RUN_ID="122")
    assert (record / "failure_codes/02/record.json").is_file()
    lost = interrupted(dict(row, run_id=122), None, reason="runner", step="bench")
    answer = "FAIL:speed" if slow else "PASS"
    assert offline(tmp_path, capsys, [record, source], [lost, row]) == (
        slow, f"RELEASE_CHECK {row['purpose']} {answer}\n", gap_line(lost))
    unclear = interrupted(lost, None, reason="unattributed", step="bench")
    code, out, err = offline(tmp_path, capsys, [record, source], [unclear, row])
    assert (code, out) == (5, "") and "PRIOR" in err and err.endswith("INVALID:terminal\n")


@pytest.fixture(scope="module")
def retained(archive, tmp_path_factory):
    source, row, _ = archive
    record = tmp_path_factory.mktemp("retained") / "record"
    with pytest.MonkeyPatch.context() as patch:
        capture = SimpleNamespace(readouterr=lambda: SimpleNamespace(out=""))
        replayed(patch, capture, source, record, fail_at="run_manifest.json")
    return record, row


FIRST = "round-01/candidate/"
RETAINED_DAMAGE = ["torn", "extra", "directory", "link", "other_run", "no_dispatch", "role", "round", "report",
                   "identity", "proof", "answer", "companion", "manifest"]


@pytest.mark.parametrize("damage", RETAINED_DAMAGE)
def test_damaged_retained_files_are_refused_without_hiding_the_failure(retained, tmp_path, capsys, damage):
    source, row = retained
    root = tmp_path / "record"
    shutil.copytree(source, root)
    times = root / FIRST / "times.json"

    def edit(name, change):
        value = rr.read(root / name)
        change(value)
        (root / name).write_bytes(rr.canonical(value))

    if damage == "torn":
        times.write_bytes(times.read_bytes()[:-40])
    if damage == "extra":
        (root / "notes").write_bytes(b"")
    if damage == "directory":
        (root / "round-06").mkdir()
    if damage == "link":
        times.unlink()
        times.symlink_to(source / FIRST / "times.json")
    if damage == "other_run":
        edit("dispatch.json", lambda value: value.update(run_id=122))
    if damage == "no_dispatch":
        (root / "dispatch.json").unlink()
    if damage == "role":
        shutil.copyfile(root / "round-01/baseline/times.json", times)
    if damage == "round":
        shutil.copyfile(root / "round-02/candidate/times.json", times)
    if damage == "report":
        edit(FIRST + "bench_report.json", lambda value: value["provenance"].update(generated_at_utc="2026-12-29T00:00:00Z"))
    if damage == "identity":
        edit("images/candidate/identity.json", lambda value: value.update(source_commit="7" * 40))
    if damage == "proof":
        edit("failure_codes/01/record.json", lambda value: value["subject"].update(image=rr.PREFIX + "7" * 64))
    if damage == "answer":
        edit(f"bench_report_{RELEASE}.json", lambda value: value.update(run_attempt=4))
    if damage == "companion":
        (root / f"parity_identity_{RELEASE}.log").write_bytes(b"other\n")
    if damage == "manifest":
        (root / "run_manifest.json").write_bytes(b"{}\n")
    for part in ("speed", None):
        gap = interrupted(row, part)
        code, out, err = offline(tmp_path, capsys, [root], [gap])
        assert (code, out) == (5, "")
        assert err.startswith(gap_line(gap)) and re.fullmatch("RELEASE_CHECK_INVALID:[a-z_]+", err.splitlines()[-1])


def test_gap_in_the_binding_is_a_short_plain_statement(archive, tmp_path):
    _, row, _ = archive
    rr.validate_binding(interrupted(row, "limits"), 1)
    for bad in (dict(step=""), dict(step="answer\nRELEASE_CHECK release PASS"), dict(step="a" * 41), dict(reason="registry"),
                dict(part="other")):
        gap = interrupted(row, "limits")
        gap["interruption"].update(bad)
        with pytest.raises(ValueError):
            rr.validate_binding(gap, 1)
    with pytest.raises(ValueError):
        rr.validate_binding(dict(interrupted(row, None), manifest_sha256="0" * 64), 1)
