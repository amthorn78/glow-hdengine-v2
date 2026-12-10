"""Owner test of tools/ops/image_shutdown_proof.py (HDE-EPIC044 WU-PR-10).

The SIGTERM proof itself runs on the image built at the exact head, in the image
workflow (.github/workflows/image-build.yml, step "Verify SIGTERM on the image
started by its own definition"); it needs a container engine. These tests need
none: they pin the rendering (acceptance items 3 and 6: the tracked log is the
PASS rendering, keys and fixed words only, and indexed), the FAIL path of every
assertion, the refusals that run before any container starts, and the absence of
a container engine.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from tools.ops import image_shutdown_proof as tool

ROOT = Path(__file__).resolve().parents[2]
TRACKED = ROOT / tool.LOG


def test_the_tracked_log_is_the_pass_rendering():
    data = TRACKED.read_bytes()
    assert data == tool.render(tool.expected_result())
    assert data.endswith(b"\nresult:PASS\n") and data.count(b"\n") == 19
    text = data.decode("ascii")
    assert re.search(r"\d{4,}", text) is None
    assert re.search(r"\d{1,2}:\d{2}", text) is None
    assert "sha256:" not in text
    assert f"stopping_line:{tool.stopping_line()}\n" in text
    assert "workers_booted:2\n" in text and "stopping_lines:2 expected=2\n" in text


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("exit_status", "1"),
        ("stopping_lines", 1),
        ("new_connection_served", True),
        ("worker_class", "other"),
        ("planted_values_in_log", 1),
        ("in_flight_completed", False),
        ("probe_in_flight_stopping", False),
        ("start_is_definition", False),
    ],
)
def test_any_failed_assertion_renders_fail(field, value):
    data = tool.render({**tool.expected_result(), field: value})
    assert data.endswith(b"\nresult:FAIL\n")
    assert data != TRACKED.read_bytes()


def test_expected_prints_the_rendering_and_writes_nothing(capsys):
    before = TRACKED.read_bytes()
    assert tool.main(["--expected"]) == 0
    assert capsys.readouterr().out.encode("utf-8") == tool.render(tool.expected_result())
    assert TRACKED.read_bytes() == before


def test_refusals_run_before_any_container(tmp_path):
    def no_container(image):
        raise AssertionError("no container may start")

    assert tool.run("check", "x", ROOT / "artifacts/ops/probes/run.log", proof=no_container) == (
        2, [f"{tool.PREFIX}FAIL_TOOLING:log_path_in_repository"]
    )
    assert tool.run("check", "--rm", tmp_path / "run.log", proof=no_container) == (
        2, [f"{tool.PREFIX}FAIL_TOOLING:image_argument"]
    )
    assert tool.run("write", None, proof=no_container) == (2, [f"{tool.PREFIX}FAIL_TOOLING:image_argument"])


def test_write_refuses_a_symlinked_target(tmp_path):
    target = tmp_path / tool.LOG
    target.parent.mkdir(parents=True)
    target.symlink_to(tmp_path / "elsewhere.log")
    code, lines = tool.run("write", "image", root=tmp_path, proof=lambda image: tool.expected_result())
    assert code == 1 and "non_regular_target" in lines[0]
    assert not (tmp_path / "elsewhere.log").exists()


def test_write_refuses_a_failed_run(tmp_path):
    failed = {**tool.expected_result(), "stopping_lines": 0}
    assert tool.run("write", "image", root=tmp_path, proof=lambda image: failed) == (
        1, [f"{tool.PREFIX}FAIL result=FAIL write_refused"]
    )
    assert not (tmp_path / tool.LOG).exists()


def test_no_container_engine_is_tooling_blocked(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    assert tool.main(["--image", "image", "--check", "--log-path", str(tmp_path / "run.log")]) == 2
    assert not (tmp_path / "run.log").exists()


def test_the_log_is_indexed_with_its_path_proof():
    rows = [json.loads(line) for line in (ROOT / "artifacts/evidence_index.jsonl").read_text(encoding="utf-8").splitlines()]
    paths = {row["artifact_key"]: row["discovered_physical_path"] for row in rows if "artifact_key" in row}
    assert paths["ops.probes.shutdown_sigterm_log"] == tool.LOG
    proof = (ROOT / f"{tool.LOG}.path_proof.txt").read_text(encoding="utf-8")
    assert proof.splitlines()[0] == f"path: {tool.LOG}"


def test_cli_requires_exactly_one_mode():
    with pytest.raises(SystemExit):
        tool.main([])
    with pytest.raises(SystemExit):
        tool.main(["--check", "--expected"])
