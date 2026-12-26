"""Owner test for tools/ci/requirements_lock.py (HDE-EPIC044 WU-PR-02; HDE-COAG001.1).

Criterion 2 of the work unit: the lock satisfies every requirement that
``requirements.txt`` states, and every pin carries a hash. The test reads the
repository's real ``requirements.txt`` and ``requirements.lock``. Each refusal is
exercised on a copy of the real lock with one edit a contributor could commit.
The installed-set comparison runs on this interpreter's real environment, which
CI installs from the lock (the pytest readiness rule).
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from packaging.utils import canonicalize_name

_BYTECODE = sys.dont_write_bytecode
sys.dont_write_bytecode = True
from tools.ci import requirements_lock as tool  # noqa: E402

sys.dont_write_bytecode = _BYTECODE

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools/ci/requirements_lock.py"
LOCK_TEXT = (ROOT / "requirements.lock").read_text(encoding="utf-8")
REQUIREMENTS_TEXT = (ROOT / "requirements.txt").read_text(encoding="utf-8")


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(TOOL), *args], cwd=ROOT, capture_output=True, text=True)


def _pin_block(name: str) -> str:
    """The real lock's block for one pin: its requirement line and hash lines."""
    lines = LOCK_TEXT.splitlines(keepends=True)
    start = next(index for index, line in enumerate(lines) if line.startswith(f"{name}=="))
    end = start + 1
    while lines[end - 1].rstrip().endswith("\\"):
        end += 1
    return "".join(lines[start:end])


def test_committed_lock_satisfies_requirements_and_every_pin_is_hashed() -> None:
    assert tool.check(LOCK_TEXT, REQUIREMENTS_TEXT) == []
    pins, refusals = tool.parse_lock(LOCK_TEXT)
    assert refusals == []
    assert pins and all(pin.hashes for pin in pins.values())
    assert all(len(digest) == 64 for pin in pins.values() for digest in pin.hashes)
    assert pins["psycopg"].extras == frozenset({"binary"})
    assert "psycopg-binary" in pins


def test_check_command_reports_ok_on_the_repository() -> None:
    completed = _run("check")
    assert completed.returncode == 0, completed.stderr
    pins, _ = tool.parse_lock(LOCK_TEXT)
    assert completed.stdout.strip() == f"LOCK_CHECK_OK:{len(pins)}"


def test_the_lock_names_its_python_minor_and_its_tracked_compile_command() -> None:
    lines = LOCK_TEXT.splitlines()
    assert tool.INTERPRETER_HEADER.endswith(" with Python 3.14")
    assert tool.INTERPRETER_HEADER in lines
    assert f"#    {tool.COMPILE_COMMAND}" in lines


def test_a_pin_without_hashes_is_refused() -> None:
    block = _pin_block("attrs")
    edited = LOCK_TEXT.replace(block, "attrs==26.1.0\n")
    assert "LOCK_HASH_MISSING:attrs" in tool.check(edited, REQUIREMENTS_TEXT)


def test_a_pin_outside_a_requirement_range_is_refused() -> None:
    edited = LOCK_TEXT.replace("flask==3.1.3 \\", "flask==3.0.0 \\")
    assert "LOCK_REQUIREMENT_UNSATISFIED:Flask>=3.1.3,<3.2" in tool.check(edited, REQUIREMENTS_TEXT)


def test_a_dropped_extra_is_refused() -> None:
    edited = LOCK_TEXT.replace("psycopg[binary]==", "psycopg==")
    assert "LOCK_REQUIREMENT_UNSATISFIED:psycopg[binary]>=3.1,<3.3" in tool.check(edited, REQUIREMENTS_TEXT)


def test_an_unpinned_line_is_refused() -> None:
    edited = LOCK_TEXT.replace("gunicorn==23.0.0 \\", "gunicorn>=21 \\")
    assert any(refusal.startswith("LOCK_PIN_INVALID:gunicorn>=21") for refusal in tool.check(edited, REQUIREMENTS_TEXT))


def test_a_forbidden_option_is_refused() -> None:
    edited = "--index-url https://example.invalid/simple\n" + LOCK_TEXT
    assert "LOCK_OPTION_FORBIDDEN:--index-url https://example.invalid/simple" in tool.check(edited, REQUIREMENTS_TEXT)


def test_a_duplicate_pin_is_refused() -> None:
    edited = LOCK_TEXT + _pin_block("blinker")
    assert "LOCK_DUPLICATE:blinker" in tool.check(edited, REQUIREMENTS_TEXT)


def test_a_lock_compiled_with_another_interpreter_is_refused() -> None:
    edited = LOCK_TEXT.replace("with Python 3.14", "with Python 3.13")
    assert "LOCK_INTERPRETER_HEADER" in tool.check(edited, REQUIREMENTS_TEXT)


@pytest.mark.parametrize("command", ["compile", "compile-tools"])
@pytest.mark.parametrize("other", ["3.14.10", "3.14.12", "3.12.16"])
def test_compiling_on_another_patch_is_refused(command: str, other: str, monkeypatch, capsys) -> None:
    monkeypatch.setattr(tool.platform, "python_version", lambda: other)
    monkeypatch.setattr(tool.subprocess, "run", lambda *a, **k: pytest.fail("pip-compile must not start"))
    assert tool.main([command]) == 2
    assert capsys.readouterr().err == f"LOCK_COMPILE_INTERPRETER:cpython-{other}\n"


def test_this_environment_holds_every_pin_at_its_version() -> None:
    completed = _run("installed", "--mode", "subset")
    assert completed.returncode == 0, completed.stderr
    pins, _ = tool.parse_lock(LOCK_TEXT)
    assert completed.stdout.strip() == f"INSTALLED_SET_OK:subset:{len(pins)}"


def test_exact_mode_refuses_extra_missing_and_different_distributions() -> None:
    pins, _ = tool.parse_lock(LOCK_TEXT)
    installed = tool.current_distributions()
    runtime = [pair for pair in installed if canonicalize_name(pair[0]) in pins]
    assert tool.compare_installed(LOCK_TEXT, runtime, mode="exact") == []
    extras = sorted({canonicalize_name(name) for name, _ in installed} - set(pins))
    assert extras, "a test environment holds pytest at least"
    assert tool.compare_installed(LOCK_TEXT, installed, mode="exact") == [f"INSTALLED_EXTRA:{name}" for name in extras]
    missing = [pair for pair in runtime if canonicalize_name(pair[0]) != "werkzeug"]
    assert tool.compare_installed(LOCK_TEXT, missing, mode="exact") == ["INSTALLED_MISSING:werkzeug"]
    changed = [(name, "0.0.1") if canonicalize_name(name) == "click" else (name, version) for name, version in runtime]
    assert tool.compare_installed(LOCK_TEXT, changed, mode="exact") == [
        f"INSTALLED_VERSION:click:{pins['click'].version}:0.0.1"
    ]


def test_exact_mode_reads_the_probe_output(tmp_path: Path) -> None:
    pins, _ = tool.parse_lock(LOCK_TEXT)
    runtime = [list(pair) for pair in tool.current_distributions() if canonicalize_name(pair[0]) in pins]
    probe = tmp_path / "installed.json"
    probe.write_text(json.dumps({"distributions": runtime, "prefix": "/opt/venv"}), encoding="utf-8")
    completed = _run("installed", "--mode", "exact", "--from-json", str(probe))
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.strip() == f"INSTALLED_SET_OK:exact:{len(pins)}"
