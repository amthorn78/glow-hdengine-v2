#!/usr/bin/env python3
"""The service's single start definition and its capture (HDE-EPIC044 WU-PR-10).

HDE Build Checklist Subtask HDE-COAG001.1: the artifact carries one authoritative
start definition, every other tracked start declaration is removed, and the
start-command capture ``artifacts/proofs/start_command_capture.txt`` is refreshed
to the remaining source. The definition is the one exec-form ``CMD`` of
``ci/image/Containerfile``.

**What counts as a start definition.** ``start_definitions`` returns every
tracked file whose content states how the service's server starts, in one of the
forms a start takes in this repository and on its platform:

* ``image_definition``: a file named ``Dockerfile`` or ``Containerfile``, alone or
  with a ``.``-separated prefix or suffix, with a ``CMD`` or ``ENTRYPOINT``;
* ``platform_start_file``: a file named ``Procfile``, ``railway.json``,
  ``railway.toml``, ``nixpacks.toml`` or ``railpack.json``;
* ``gunicorn_configuration``: a file named ``gunicorn.conf.py``, which every
  Gunicorn start reads from its working directory when no ``--config`` is given;
* ``launcher``: a shell script (suffix ``.sh``, or a ``#!`` line naming ``sh``,
  ``bash``, ``dash`` or ``zsh``) with a non-comment line that runs Gunicorn;
* ``command_file``: a file other than Python with exactly one non-blank,
  non-comment line, and that line runs Gunicorn.

Documents (``.md``, ``.rst``, ``.adoc``) describe a start and state none. A
record is not a declaration: a path that is a Human Evidence Index row (governed
evidence, the capture itself included) or that lies under the CI classifier's
historical prefixes or paths. Both lists are read from their owners.

A module the definition names with ``--config`` or ``-c`` is part of that
definition (Implementation Plan review note N-4). The capture is refused when such
a module binds any Gunicorn setting outside the "Server Hooks" section, so the
definition stays wholly in the ``CMD`` the capture records.

**The capture** is the canonical JSON array of the ``CMD`` argument list (UTF-8,
compact, exactly one trailing LF): an exec-form start has no shell string. It
records the artifact's start definition, not a platform's start-command override.

Usage:

  python tools/ci/start_command_capture.py --check   # compare, write nothing
  python tools/ci/start_command_capture.py --write   # write, only when every check passes

Refusals: ``START_DEFINITION_COUNT:<paths>``, ``START_NOT_EXEC_FORM``,
``START_INSTALL_STEP:<argument>``, ``START_ENTRYPOINT_SET``, ``START_USER:<user>``,
``START_DEFINITION_MISMATCH``, ``START_CONFIG_UNRESOLVED:<value>``,
``START_CONFIG_STATES_SETTINGS:<path>:<settings>``, ``START_CAPTURE_VALUE``,
``CAPTURE_TARGET_NOT_REGULAR``.

Exit status: 0 pass or written; 1 a refusal, or bytes differing from the tracked
capture under --check; 2 a tooling failure. The tool writes no path proof; index
the capture with tools/evidence/update_evidence_index.py, whose declared family
``start_command_capture`` admits it. A newly written capture is tracked but not
yet an Index row, so it counts as a command file until the updater has run.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.ci import release_image  # noqa: E402

CAPTURE = "artifacts/proofs/start_command_capture.txt"
INDEX = "docs/evidence/INDEX.json"
PREFIX = "START_COMMAND_CAPTURE:"
DEFINITION = (release_image.CONTAINERFILE, "image_definition")
DOCUMENT_SUFFIXES = (".md", ".rst", ".adoc")
PLATFORM_START_FILES = frozenset({"Procfile", "railway.json", "railway.toml", "nixpacks.toml", "railpack.json"})
_IMAGE_DEFINITION_NAME = re.compile(r"(?:^|/)(?:[^/]*\.)?(?:Dockerfile|Containerfile)(?:\.[^/]*)?$", re.I)
_IMAGE_START_INSTRUCTION = re.compile(r"\s*(?:CMD|ENTRYPOINT)\s", re.I)
_SHELL_LINE = re.compile(r"#!\S*(?:/|\s)(?:ba|da|z)?sh\b")
_RUNS_GUNICORN = re.compile(r"(?:^|[\s/;&|'\"(=])gunicorn(?:[\s'\"]|$)")


class ToolingFailure(Exception):
    """The tool could not read its inputs; ``str()`` names what."""


class CaptureRefused(Exception):
    """The definition is refused; ``str()`` is the comma-joined refusals."""


def tracked_paths(root: Path) -> list[str]:
    """The repository's tracked paths that exist in the working tree."""

    try:
        out = subprocess.run(["git", "ls-files", "-z"], cwd=root, check=True, capture_output=True).stdout
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ToolingFailure("git_ls_files") from exc
    return sorted(path for path in out.decode("utf-8").split("\0") if path and (root / path).exists())


def _records(root: Path) -> tuple[frozenset[str], tuple[str, ...]]:
    from ci.checks import classify_ci_changes as classifier

    try:
        rows = json.loads((root / INDEX).read_text(encoding="utf-8"))
        indexed = {row["discovered_physical_path"] for row in rows}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ToolingFailure("evidence_index") from exc
    return frozenset(indexed | set(classifier._HISTORICAL_PATHS)), tuple(classifier._HISTORICAL_PREFIXES)


def start_form(path: str, text: str) -> str | None:
    """The start form ``text`` states at ``path``, or None."""

    if path.lower().endswith(DOCUMENT_SUFFIXES):
        return None
    name = path.rsplit("/", 1)[-1]
    lines = [line for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    if _IMAGE_DEFINITION_NAME.search(path) and any(_IMAGE_START_INSTRUCTION.match(line) for line in lines):
        return "image_definition"
    if name in PLATFORM_START_FILES:
        return "platform_start_file"
    if name == "gunicorn.conf.py":
        return "gunicorn_configuration"
    if path.endswith(".py"):
        return None
    shell = path.endswith(".sh") or bool(_SHELL_LINE.match(text.split("\n", 1)[0]))
    runs = any(_RUNS_GUNICORN.search(line) for line in lines)
    if shell and runs:
        return "launcher"
    if len(lines) == 1 and runs:
        return "command_file"
    return None


def start_definitions(root: Path, paths: Sequence[str]) -> list[tuple[str, str]]:
    """``(path, form)`` for every start definition among ``paths``, sorted by path."""

    record_paths, record_prefixes = _records(root)
    found = []
    for path in paths:
        if path in record_paths or path.startswith(record_prefixes):
            continue
        target = root / path
        if target.is_symlink() or not target.is_file():
            continue
        try:
            text = target.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        form = start_form(path, text)
        if form is not None:
            found.append((path, form))
    return sorted(found)


def _instructions(containerfile_text: str) -> list[str]:
    return [line for line in containerfile_text.splitlines() if line and not line.startswith(("#", " ", "\t"))]


def _image_config(containerfile_text: str, argv: list[str]) -> dict[str, object]:
    """The parts of the image configuration the definition states, as ``check_start`` reads them."""

    instructions = _instructions(containerfile_text)
    users = [line.split(None, 1)[1].strip() for line in instructions if re.match(r"USER\s", line, re.I)]
    entrypoint = [line for line in instructions if re.match(r"ENTRYPOINT\s", line, re.I)]
    return {"Entrypoint": entrypoint or None, "Cmd": argv, "User": users[-1] if users else ""}


def _config_locations(argv: list[str]) -> list[str]:
    """The ``--config``/``-c`` values among Gunicorn's own arguments (those after ``gunicorn``)."""

    starts = [index for index, part in enumerate(argv) if part == "gunicorn" or part.endswith("/gunicorn")]
    if not starts:
        return []
    locations = []
    for index, part in enumerate(argv):
        if index <= starts[0]:
            continue
        if part in ("--config", "-c") and index + 1 < len(argv):
            locations.append(argv[index + 1])
        elif part.startswith("--config="):
            locations.append(part.split("=", 1)[1])
    return locations


def _module_bound_names(source: str) -> set[str]:
    names: set[str] = set()
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign):
            names.update(target.id for target in node.targets if isinstance(target, ast.Name))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            names.update((alias.asname or alias.name).split(".")[0] for alias in node.names)
    return names


def config_settings(root: Path, argv: list[str]) -> dict[str, list[str]]:
    """For each module named by ``--config``: the Gunicorn settings it binds outside the server hooks."""

    import gunicorn.config

    hooks = {setting.name for setting in gunicorn.config.KNOWN_SETTINGS if setting.section == "Server Hooks"}
    settings = {setting.name for setting in gunicorn.config.KNOWN_SETTINGS}
    stated: dict[str, list[str]] = {}
    for location in _config_locations(argv):
        if location.startswith("python:"):
            module = location[len("python:"):]
            candidates = [f"{module.replace('.', '/')}.py", f"{module.replace('.', '/')}/__init__.py"]
        else:
            candidates = [location[len("file:"):] if location.startswith("file:") else location]
        rel = next((candidate for candidate in candidates if (root / candidate).is_file()), None)
        if rel is None:
            raise CaptureRefused(f"START_CONFIG_UNRESOLVED:{location}")
        names = _module_bound_names((root / rel).read_text(encoding="utf-8"))
        stated[rel] = sorted((names & settings) - hooks)
    return stated


def render(root: Path = ROOT, paths: Sequence[str] | None = None) -> bytes:
    """The capture's bytes; raises ``CaptureRefused`` with every refusal found."""

    definitions = start_definitions(root, tracked_paths(root) if paths is None else paths)
    if definitions != [DEFINITION]:
        raise CaptureRefused("START_DEFINITION_COUNT:" + ",".join(path for path, _ in definitions))
    text = (root / release_image.CONTAINERFILE).read_text(encoding="utf-8")
    try:
        argv = release_image.definition_cmd(text)
    except release_image.ReleaseImageError as exc:
        raise CaptureRefused(str(exc)) from exc
    refusals = release_image.check_start(_image_config(text, argv), argv)
    try:
        for rel, stated in config_settings(root, argv).items():
            if stated:
                refusals.append(f"START_CONFIG_STATES_SETTINGS:{rel}:{','.join(stated)}")
    except CaptureRefused as exc:
        refusals.append(str(exc))
    if any("$" in part or "=" in part for part in argv):
        refusals.append("START_CAPTURE_VALUE")
    if refusals:
        raise CaptureRefused(",".join(refusals))
    from engine.stable.sercanon import serialize

    return serialize(argv, sort_keys=True)


def run(mode: str, root: Path = ROOT, paths: Sequence[str] | None = None) -> tuple[int, list[str]]:
    try:
        payload = render(root, paths)
    except CaptureRefused as exc:
        return 1, [f"{PREFIX}FAIL:{exc}"]
    except ToolingFailure as exc:
        return 2, [f"{PREFIX}FAIL_TOOLING:{exc}"]
    except Exception as exc:  # any other tooling error writes nothing
        return 2, [f"{PREFIX}FAIL_TOOLING:{type(exc).__name__}"]
    target = root / CAPTURE
    if target.is_symlink() or (target.exists() and not target.is_file()):
        return 1, [f"{PREFIX}FAIL:CAPTURE_TARGET_NOT_REGULAR"]
    if mode == "check":
        if not target.is_file() or target.read_bytes() != payload:
            return 1, [f"{PREFIX}STALE:{CAPTURE}"]
        return 0, [f"{PREFIX}PASS"]
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(payload)
    return 0, [f"{PREFIX}WRITTEN"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--write", action="store_true")
    args = parser.parse_args(argv)
    code, lines = run("check" if args.check else "write")
    for line in lines:
        print(line)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
