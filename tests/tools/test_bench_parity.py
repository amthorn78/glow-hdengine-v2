"""HDE-EPIC044 WU-PR-04 criterion 6: a run writes the parity log and the five
transport snapshots, and the A7 spot checks pass in the dev harness; parity
under load is asserted on the bytes the run produced; every process the run
starts, the CLI's included, makes no network connection attempt; a run never
replaces an existing path inside the repository.

The injected byte strings and header sets below are the means of showing that
each check fails when its predicate does not hold (as WU-PR-03's injected
defects were for its criterion 3); they justify no other requirement.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tools.bench import harness, parity, report
from tools.bench.corpus import BenchRefusal

ROOT = Path(__file__).resolve().parents[2]
READER_RECORDS = ROOT / "audit/gates/parity/reader_cli"


def _recorded_reader(directory: Path) -> str:
    """HDE-CRD-0006 S09: the Reader digest from the governed AB and BA records, never from a run."""
    digests = {hashlib.sha256((directory / name).read_bytes()).hexdigest() for name in ("ab.json", "ba.json")}
    digests |= set(json.loads((directory / "summary.json").read_bytes())["hashes"].values())
    assert len(digests) == 1, f"the Reader records disagree: {sorted(digests)}"
    return digests.pop()


PINNED_READER = _recorded_reader(READER_RECORDS)


def _env() -> dict[str, str]:
    env = dict(os.environ)
    env.update({"LC_ALL": "C", "LANG": "C", "TZ": "UTC", "SAFE_MODE": "1", "ALLOW_NETWORK": "0", "APP_ENV": "dev"})
    return env


def _git_status() -> str:
    return subprocess.run(
        ["git", "-C", str(ROOT), "status", "--porcelain", "--untracked-files=all"], capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, dict]:
    before = _git_status()
    directory = tmp_path_factory.mktemp("bench")
    out = directory / "bench_report.json"
    completed = subprocess.run(
        [sys.executable, "-m", "tools.bench", "run", "--profile", "small", "--temperature", "warm",
         "--unit", "presenter_emission", "--unit", "reader_dev_harness", "--out", str(out)],
        cwd=ROOT, env=_env(), capture_output=True, text=True,
    )
    assert completed.returncode == 0, completed.stderr
    assert _git_status() == before  # a run changes no tracked file
    return directory, json.loads(out.read_bytes())


@pytest.mark.parametrize("name", ("ab.json", "ba.json", "summary.json"))
def test_reader_records_that_disagree_give_no_expectation(tmp_path: Path, name: str) -> None:
    records = Path(shutil.copytree(READER_RECORDS, tmp_path / "records"))
    data = (records / name).read_bytes()
    (records / name).write_bytes(data.replace(PINNED_READER.encode(), b"0" * 64, 1) if name == "summary.json" else data + b" ")
    with pytest.raises(AssertionError, match="the Reader records disagree"):
        _recorded_reader(records)


def test_the_reader_records_pass_their_own_validator() -> None:
    completed = subprocess.run(
        [sys.executable, "tools/evidence/generate_determinism_gate_proofs.py", "--check"],
        cwd=ROOT, env=_env(), capture_output=True, text=True,
    )
    assert completed.returncode == 0, completed.stderr


def test_parity_and_a7_pass_on_the_bytes_the_run_produced(run: tuple[Path, dict]) -> None:
    _, value = run
    assert value["parity"]["result"] == "PASS"
    assert value["parity"]["checks"] == {name: "PASS" for name in parity.RUN_CHECKS}
    assert value["transport"]["result"] == "PASS"
    assert value["transport"]["checks"] == {name: "PASS" for name in parity.TRANSPORT_CHECKS}
    assert value["parity"]["network_guard"] == {"attempts": 0, "processes": 3}  # the parity process and two CLI processes
    for digests in value["parity"]["digests"].values():
        assert digests["reader_v1_sha256"] == digests["cli_reader_v1_sha256"] == digests["reader_v1_second_run_sha256"] == PINNED_READER
        assert digests["idempotence_hash_stored"] == digests["idempotence_hash_recomputed"]
    by_surface = {entry["surface"]: entry for entry in value["entries"]}
    assert by_surface["reader_dev_harness"]["parity"]["checks"] == {"parity_bytes_identity": "PASS"}
    assert by_surface["reader_dev_harness"]["parity"]["observed"] == {pair: [PINNED_READER] for pair in value["parity"]["digests"]}
    assert by_surface["presenter_emission"]["parity"]["checks"] == {"presenter_canonical_bytes": "PASS"}
    names = {row["name"]: row["value"] for row in value["counters"]}
    assert names["cli.stdout_ok"] == 2 and names["cli.stderr_typed"] == 0
    assert names["transport.etag_ok"] >= 1 and names["transport.cond_304"] == 1
    assert names["transport.head_parity_ok"] >= 1 and names["transport.no_store_ok"] >= 2
    assert "PYTHONPATH" in value["parity"]["cli_environment_keys"] and parity.RECORD_KEY in value["parity"]["cli_environment_keys"]


def test_the_run_writes_the_parity_log_and_the_five_snapshots(run: tuple[Path, dict]) -> None:
    directory, value = run
    release_id = value["comparability"]["release_id"]
    log = directory / f"parity_identity_{release_id}.log"
    snapshots = directory / f"transport_headers_{release_id}"
    assert value["outputs"] == {"parity_log": log.name, "transport_headers": f"{snapshots.name}/"}
    lines = log.read_text(encoding="ascii").splitlines()
    assert lines[0] == "schema=hde_bench_parity_log.v1" and lines[-1] == "result=PASS"
    assert all(line.count("=") >= 1 and "{" not in line and "nar." not in line for line in lines)
    assert not any(line.startswith(("cache-control", "etag", "vary", "content-")) for line in lines)
    assert sorted(p.name for p in snapshots.iterdir()) == sorted(f"{name}.headers.txt" for name in parity.SNAPSHOTS)
    quoted = f'"{PINNED_READER}"'
    for path in snapshots.iterdir():
        data = path.read_bytes()
        assert data.endswith(b"\n") and b"\r" not in data
        for line in data.decode("utf-8").splitlines():
            name, sep, _value = line.partition(": ")
            assert sep and name == name.lower() and name in parity.ADMITTED_HEADERS
            assert not line.startswith("HTTP/")
    headers = {
        path.name: dict(line.split(": ", 1) for line in path.read_text(encoding="utf-8").splitlines())
        for path in snapshots.iterdir()
    }
    assert headers["reader_get_200.headers.txt"]["etag"] == quoted == headers["reader_head_200.headers.txt"]["etag"]
    assert headers["reader_get_200.headers.txt"]["cache-control"] == "private, max-age=0, must-revalidate"
    assert "content-type" not in headers["reader_cond_304.headers.txt"] and "content-length" not in headers["reader_cond_304.headers.txt"]
    for name in ("writer_no_store.headers.txt", "error_no_store.headers.txt"):
        assert headers[name]["cache-control"] == "no-store" and "etag" not in headers[name]


def test_the_cli_bootstrap_refuses_and_records_a_connection(tmp_path: Path) -> None:
    record = tmp_path / "records.jsonl"
    env = _env()
    env.update({"PYTHONPATH": str(parity.BOOTSTRAP_DIR), parity.RECORD_KEY: str(record)})
    probe = "import socket\ntry:\n    socket.create_connection(('127.0.0.1', 9), timeout=1)\nexcept PermissionError as exc:\n    print(exc)\n"
    completed = subprocess.run([sys.executable, "-c", probe], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.startswith("BENCH_NETWORK_REFUSED:")
    records = parity.read_guard_records(record)
    assert len(records) == 1 and records[0]["attempts"] == 1
    assert parity.check_guard_records(records, 1) is False


def test_cli_no_network_fails_closed() -> None:
    assert parity.check_guard_records([{"attempts": 0}, {"attempts": 0}], 2) is True
    assert parity.check_guard_records([], 2) is False  # no record: fail closed
    assert parity.check_guard_records([{"attempts": 0}], 2) is False  # fewer records than CLI captures
    assert parity.check_guard_records([{"attempts": 0}, {"attempts": 2}], 2) is False


def test_each_parity_predicate_fails_when_it_does_not_hold() -> None:
    from engine.presenter.emitter import emit_public
    from tools.evidence import generate_determinism_gate_proofs as det

    a, b = ("x", "y"), ("y", "x")
    good = b'{"k":1}\n'
    assert parity.check_ab_ba({a: good, b: good}) is True
    assert parity.check_ab_ba({a: good, b: b'{"k":2}\n'}) is False
    assert parity.check_two_run({a: good}, {a: good}) is True
    assert parity.check_two_run({a: good}, {a: b'{"k":2}\n'}) is False
    assert parity.check_reader_cli({a: good}, {a: good}) is True
    assert parity.check_reader_cli({a: good}, {a: good + b" "}) is False
    assert parity.check_canonical([good], det.canonical_ok) is True
    assert parity.check_canonical([good + b"\n"], det.canonical_ok) is False
    envelope = {"categories": [], "eligible": True, "meta": {}, "reader_version": "v1", "release_id": "a" * 64}
    stored = det.sha(emit_public(envelope))
    body = emit_public({**envelope, "idempotence_hash": stored})
    assert parity.preimage(body, emit_public)[0] is True
    wrong = emit_public({**envelope, "idempotence_hash": "b" * 64})
    assert parity.preimage(wrong, emit_public)[0] is False


def test_a_typed_cli_failure_is_counted() -> None:
    assert parity.cli_stderr_typed(RuntimeError("cli failed rc=2 stderr=b'CLI_USAGE\\n'")) is True
    assert parity.cli_stderr_typed(RuntimeError("cli failed rc=0 stderr=b'CLI_USAGE\\n'")) is False
    assert parity.cli_stderr_typed(RuntimeError("cli failed rc=1 stderr=b'a\\nb\\n'")) is False
    assert parity.cli_stderr_typed(OSError("other")) is False


def test_a_snapshot_with_a_header_outside_the_admitted_set_is_not_written(run: tuple[Path, dict], tmp_path: Path) -> None:
    _, value = run
    assert parity.snapshot_lines([("cache-control", "no-store"), ("set-cookie", "s=1")]) is None
    assert parity.snapshot_lines([("cache-control", "no-store")]) == ["cache-control: no-store"]
    snapshots = {name: ["cache-control: no-store"] for name in parity.SNAPSHOTS if name != "writer_no_store"}
    out = tmp_path / "bench_report.json"
    report.write_run_outputs(value, out, root=ROOT, snapshots=snapshots)
    written = sorted(p.name for p in (tmp_path / value["outputs"]["transport_headers"].rstrip("/")).iterdir())
    assert "writer_no_store.headers.txt" not in written and len(written) == 4
    block = harness.transport_block({"snapshots": snapshots, "transport_checks": {}})
    assert block["snapshots"]["writer_no_store.headers.txt"] == "not_written" and block["result"] == "FAIL"


def test_output_locations(run: tuple[Path, dict], tmp_path: Path) -> None:
    _, value = run
    release_id = value["comparability"]["release_id"]
    out = tmp_path / "bench_report.json"
    report.check_run_outputs(out, ROOT, release_id)  # outside the repository: admitted
    (tmp_path / f"transport_headers_{release_id}").write_bytes(b"x")
    with pytest.raises(BenchRefusal) as refused:
        report.check_run_outputs(out, ROOT, release_id)
    assert refused.value.code == "BENCH_OUTPUT_PATH_INVALID"


def test_a_failed_parity_process_fails_every_bound_entry() -> None:
    from tools.bench import governance_table

    shape = governance_table.run_shape("small", "warm")
    entry = harness.EntryResult("reader_dev_harness", "governed_surface", "x", shape, extra_checks=("parity_bytes_identity",))
    entry.collected, entry.processes, entry.completed = shape.measured_total, shape.processes, True
    entry.observations = {"a|b": {PINNED_READER}}
    harness.apply_entry_checks(entry, {"failure": {"code": "BENCH_PARITY_FAILED:1"}})
    assert entry.result == "FAIL" and entry.correctness == "FAIL"
    assert entry.failure["code"] == "BENCH_PARITY_FAIL:parity_bytes_identity"
    assert "statistics" not in harness.entry_report(entry)
    block = harness.parity_block({"failure": {"code": "BENCH_PARITY_FAILED:1"}})
    assert block["result"] == "FAIL" and set(block["checks"].values()) == {"FAIL"}
    assert block["network_guard"]["attempts"] == "not_reported"
