"""The CLI's help and usage texts carry no colour codes in an operator's terminal (HDE-CRD-0006 WU-PR-05).

HDE CLI/API/Vendor Ref §3.4: stderr is plain text without colours. From Python 3.14,
``argparse`` colours these texts when stdout is a terminal, also a usage text whose
stderr goes to a file. A captured run without a terminal never shows it.
"""
from __future__ import annotations

import contextlib
import os
import pty
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
LAUNCHERS = {
    "module": ["-m", "engine.cli"],
    "console script": ["-c", "import sys; from engine.cli.main import cli; sys.exit(cli())"],
}


@pytest.mark.parametrize("launcher", sorted(LAUNCHERS))
@pytest.mark.parametrize("command, code", [("--help", 0), ("showcompat --help", 0), ("", 64), ("nope", 64), ("showcompat --source nope", 64)])
def test_help_and_usage_are_plain_text_on_a_terminal(launcher: str, command: str, code: int) -> None:
    env = {key: value for key, value in os.environ.items() if key not in ("NO_COLOR", "FORCE_COLOR", "PYTHON_COLORS")}
    ours, terminal = pty.openpty()
    with subprocess.Popen(
        [sys.executable, *LAUNCHERS[launcher], *command.split()], cwd=ROOT, env={**env, "TERM": "xterm-256color"},
        stdin=subprocess.DEVNULL, stdout=terminal, stderr=subprocess.STDOUT,
    ) as process:
        os.close(terminal)
        output = b""
        with contextlib.suppress(OSError):  # Linux reports the closed terminal as an error
            while chunk := os.read(ours, 65536):
                output += chunk
    os.close(ours)
    assert process.returncode == code
    assert output.startswith(b"usage: hdctl"), output
    assert b"\x1b" not in output
