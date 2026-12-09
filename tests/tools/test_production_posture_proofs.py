"""Owner tests of tools/ops/production_posture_proofs.py (HDE-EPIC044 WU-PR-08).

The tool writes artifacts/proofs/production_writers_errors_headers.txt and
artifacts/proofs/production_log_redaction.txt (Audit EC-17) from the production
factory under the production posture: --check compares and writes nothing; --write
writes only when every check passed.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from adapter import logging_filter
from tools.ops import production_posture_proofs as tool

ROOT = Path(__file__).resolve().parents[2]
CLOSED = {"SAFE_MODE": "1", "ALLOW_NETWORK": "0", "LC_ALL": "C", "LANG": "C", "TZ": "UTC"}
PLANTED = re.compile(r"pl[0-9a-f]{24}")


@pytest.fixture(autouse=True)
def closed_rails(monkeypatch):
    for key, value in CLOSED.items():
        monkeypatch.setenv(key, value)


def _render():
    with tool._process_environment(tool._production_posture()):
        app = tool._production_app()
        return tool.render_headers(app), tool.render_redaction(app)


def test_check_passes_on_the_tracked_proofs():
    code, lines = tool.run("check")
    assert (code, lines) == (0, ["PRODUCTION_POSTURE_PROOFS:PASS"])


def test_two_renders_are_byte_identical_and_pass():
    (headers_1, violations_1), (redaction_1, failures_1) = _render()
    (headers_2, violations_2), (redaction_2, failures_2) = _render()
    assert headers_1 == headers_2 and redaction_1 == redaction_2
    assert violations_1 == 0 and failures_1 == 0
    assert headers_1.decode().endswith("violations=0\n")
    assert redaction_1.decode().endswith("result: PASS found=0\n")


def test_no_planted_value_is_in_either_output():
    (headers, _), (redaction, _) = _render()
    assert not PLANTED.search(headers.decode()) and not PLANTED.search(redaction.decode())
    assert "REDACTED" not in redaction.decode()  # the record names classes, not captured text


def test_a_missing_no_store_step_fails_and_writes_nothing(monkeypatch, tmp_path):
    build = tool._production_app

    def _without_step():
        app = build()
        funcs = app.after_request_funcs[None]
        app.after_request_funcs[None] = [f for f in funcs if f.__name__ != "_no_store_on_errors_and_writers"]
        return app

    monkeypatch.setattr(tool, "_production_app", _without_step)
    code, lines = tool.run("write", root=tmp_path)
    assert code == 1
    assert lines[0].startswith("PRODUCTION_POSTURE_PROOFS:FAIL:writers_errors_headers:violations=")
    assert not any(tmp_path.rglob("*.txt"))


def test_a_leaking_filter_fails_and_writes_nothing(monkeypatch, tmp_path):
    monkeypatch.setattr(logging_filter, "redact_text", lambda text, keys: text)
    code, lines = tool.run("write", root=tmp_path)
    assert (code, lines) == (1, ["PRODUCTION_POSTURE_PROOFS:FAIL:log_redaction"])
    assert not any(tmp_path.rglob("*.txt"))


def test_open_rails_are_a_tooling_failure(monkeypatch, tmp_path):
    monkeypatch.setenv("SAFE_MODE", "0")
    assert tool.run("write", root=tmp_path) == (2, ["PRODUCTION_POSTURE_PROOFS:FAIL_TOOLING:closed_rails"])


def test_a_symlinked_target_is_refused(tmp_path):
    target = tmp_path / tool.HEADERS_PATH
    target.parent.mkdir(parents=True)
    (tmp_path / "elsewhere.txt").write_text("x\n", encoding="utf-8")
    target.symlink_to(tmp_path / "elsewhere.txt")
    code, lines = tool.run("write", root=tmp_path)
    assert code == 2 and lines[0].startswith("PRODUCTION_POSTURE_PROOFS:FAIL_TOOLING:symlinked_target:")
    assert (tmp_path / "elsewhere.txt").read_text(encoding="utf-8") == "x\n"


def test_write_then_check_round_trips_in_a_copy(tmp_path):
    assert tool.run("write", root=tmp_path) == (0, ["PRODUCTION_POSTURE_PROOFS:WRITTEN"])
    assert tool.run("check", root=tmp_path) == (0, ["PRODUCTION_POSTURE_PROOFS:PASS"])
    for rel in (tool.HEADERS_PATH, tool.REDACTION_PATH):
        assert (tmp_path / rel).read_bytes() == (ROOT / rel).read_bytes()


def test_cli_requires_exactly_one_mode():
    with pytest.raises(SystemExit):
        tool.main([])
