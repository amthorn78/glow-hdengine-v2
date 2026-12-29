#!/usr/bin/env python3
"""Read-only pre-push and pre-plan check (HDE-CRD-0002 S20).

One command with four reports, each read-only with respect to the repository:

* ``lanes``: the CI lane classification for a base and head, or for given
  paths, delegated to ``ci/checks/classify_ci_changes.py``;
* ``membership``: whether given paths are members of the admitted release
  roster;
* ``build-notes``: the vendored HDE Build Notes copy that the PF tool-input
  manifest ``tools/pf_tool_inputs/manifest.json`` names (HDE-CRD-0003 S17), its
  SHA-256 and its amthorn78/glow-docs source identity, read at HEAD as data;
* ``sweep``: the tracked test files no CI lane and no full-validation target
  reaches, run in a throwaway copy of the head.  CI runs it with ``--no-run`` on
  every change and refuses such a file (HDE-CRD-0006 S06).

Every write goes under one owner-only temporary directory outside the
repository, removed at exit.  Repository code runs only in a throwaway copy,
never in the caller's checkout: ``lanes`` and ``membership`` load the
classifier in a child process inside a copy of the head, as ``sweep`` runs
there.  The tool refuses a dirty tree, acts on committed revisions only,
resolves refs locally, opens no network connection, runs children under
closed rails, and compares the repository's state before and after as a
check.  Its green is not CI's green and not QA; its output is not
governed evidence.

Children inherit only HOME, LOGNAME, PATH, SHELL, TERM and USER from the
caller's environment, so no other variable of the caller's, secrets included,
reaches them.  The first entry of a child's PATH is a private directory that
holds only entries starting the running interpreter.  They are not sandboxed: ``sweep`` executes the candidate's
own tests with the caller's file-system and network access, and SAFE_MODE
and ALLOW_NETWORK are application flags, not isolation.  Run them only on
code you trust.
"""
from __future__ import annotations

import sys

# Importing repository modules must not write __pycache__ into the checkout.
sys.dont_write_bytecode = True

import argparse  # noqa: E402
import ast  # noqa: E402
import hashlib  # noqa: E402
import importlib.util  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import shlex  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
import time  # noqa: E402
import xml.etree.ElementTree as ET  # noqa: E402
from dataclasses import dataclass, field  # noqa: E402
from pathlib import Path, PurePosixPath  # noqa: E402
from typing import Callable, Iterable, Sequence  # noqa: E402

TOOL_PATH = Path(__file__).resolve()
ROOT = TOOL_PATH.parents[2]
REPORTS = ("lanes", "membership", "build-notes", "sweep")
WORKFLOW_PATH = ".github/workflows/ci.yml"
CLASSIFIER_PATH = "ci/checks/classify_ci_changes.py"
REGISTRY_LOADER_PATH = "engine/config/registry_loader.py"
MANIFEST_PATH = "catalog/manifest.json"
PF_TOOL_INPUTS_MANIFEST = "tools/pf_tool_inputs/manifest.json"
BUILD_NOTES_COPY = "tools/pf_tool_inputs/documents/PF10.md"
DEFAULT_BASE = "origin/main"
DEFAULT_HEAD = "HEAD"

EXIT_OK = 0
EXIT_REPORT_FAILED = 1
EXIT_USAGE = 2
EXIT_REFUSED = 3
EXIT_READ_ONLY_VIOLATION = 4

# The only caller variables a child inherits, as a hosted runner also provides
# them; the tool sets the rest (closed rails, temporary directories, the
# report's own values), so no other variable of the caller's reaches a child.
CHILD_INHERITED_KEYS = ("HOME", "LOGNAME", "PATH", "SHELL", "TERM", "USER")
CLOSED_RAILS = {
    "LC_ALL": "C",
    "LANG": "C",
    "TZ": "UTC",
    "SAFE_MODE": "1",
    "ALLOW_NETWORK": "0",
    "APP_ENV": "dev",
    "PYTHONDONTWRITEBYTECODE": "1",
}
SWEEP_TOOLS = ("bash", "curl", "ruby")


class ToolingError(RuntimeError):
    """A report could not run as specified (distinct from a behavior failure)."""


class Refusal(RuntimeError):
    """The invocation is refused before any report runs."""


# --------------------------------------------------------------------------
# Git and repository state (never writes to the repository)
# --------------------------------------------------------------------------

def _git_env() -> dict[str, str]:
    env = dict(os.environ)
    # A plain ``git status`` rewrites .git/index after a timestamp change.
    env["GIT_OPTIONAL_LOCKS"] = "0"
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        env.pop(key, None)
    return env


def git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[bytes]:
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        env=_git_env(),
        capture_output=True,
        check=False,
    )
    if check and result.returncode != 0:
        message = result.stderr.decode("utf-8", errors="replace").strip()
        raise ToolingError(f"git {' '.join(args)} failed: {message}")
    return result


def git_text(repo: Path, *args: str) -> str:
    return git(repo, *args).stdout.decode("utf-8").strip()


def resolve_commit(repo: Path, ref: str) -> str:
    result = git(repo, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{ref}^{{commit}}", check=False)
    if result.returncode != 0:
        raise ToolingError(f"ref {ref!r} does not resolve to a local commit (refs are not fetched)")
    return result.stdout.decode("ascii").strip()


# The fields after the path in each kind of state entry, as a read-only violation names them.
_FILE_FIELDS = ("mode", "size", "mtime", "ctime")
_DIRECTORY_FIELDS = ("mode", "mtime", "ctime")
_METADATA_FIELDS = ("mode", "size", "mtime", "ctime", "sha256")


def _metadata_entries(directory: Path) -> tuple[tuple[str, int, int, int, int, str], ...]:
    """Git metadata: every file's lstat identity, its bytes' SHA-256 outside objects/, and every directory's name.

    Any write to a file changes its st_ctime_ns, which user space cannot set
    back, so a rewrite with the same bytes is seen too; an object is therefore
    not read.  An empty directory holds no file, so without its name its
    creation or removal would go unseen; a directory's entry is its name only.
    Each entry is kept by name, so a violation can name the entries that changed.
    """
    entries = []
    for path in sorted(directory.rglob("*")):
        rel = path.relative_to(directory).as_posix()
        if path.is_dir() and not path.is_symlink():
            entries.append((f"{rel}/", -1, -1, -1, -1, ""))
            continue
        if not (path.is_file() or path.is_symlink()):
            continue
        info = path.lstat()
        content = ""
        if not rel.startswith("objects/"):
            content = hashlib.sha256(os.readlink(path).encode() if path.is_symlink() else path.read_bytes()).hexdigest()
        entries.append((rel, info.st_mode, info.st_size, info.st_mtime_ns, info.st_ctime_ns, content))
    return tuple(entries)


def _ignored_entries(repo: Path) -> tuple[tuple[str, int, int, int, int], ...]:
    """Every ignored working-tree file with its lstat identity.

    git status lists no ignored file, so creating, deleting or rewriting one
    would otherwise go unseen.  Any write to a file changes its st_ctime_ns,
    which user space cannot set back, so the identity needs no content read.
    """
    return _lstat_entries(repo, git(repo, "ls-files", "-z", "--others", "--ignored", "--exclude-standard").stdout)


def _tracked_entries(repo: Path) -> tuple[tuple[str, int, int, int, int], ...]:
    """Every tracked file with its lstat identity.

    git status compares content, so a tracked file rewritten with the same
    bytes would otherwise go unseen; the write still changes its st_ctime_ns.
    """
    return _lstat_entries(repo, git(repo, "ls-files", "-z").stdout)


def _lstat_entries(repo: Path, listing: bytes) -> tuple[tuple[str, int, int, int, int], ...]:
    entries = []
    for raw in sorted(name for name in listing.split(b"\0") if name):
        name = os.fsdecode(raw)
        try:
            info = os.lstat(repo / name)
        except FileNotFoundError:
            entries.append((name, -1, -1, -1, -1))
            continue
        entries.append((name, info.st_mode, info.st_size, info.st_mtime_ns, info.st_ctime_ns))
    return tuple(entries)


def _directory_entries(repo: Path) -> tuple[tuple[str, int, int, int], ...]:
    """Every working-tree directory outside .git with its lstat identity.

    Neither git status nor the ignored-file listing names a directory, so an
    empty one, ignored or not, could otherwise be created or removed unseen;
    adding or removing any entry changes its parent's mtime and ctime.
    """
    entries = []
    for directory, dirnames, _files in os.walk(repo):
        dirnames[:] = sorted(d for d in dirnames if not (directory == str(repo) and d == ".git"))
        info = os.lstat(directory)
        entries.append((os.path.relpath(directory, repo), info.st_mode, info.st_mtime_ns, info.st_ctime_ns))
    return tuple(entries)


@dataclass(frozen=True)
class RepositoryState:
    head: str
    status: bytes
    tracked: tuple[tuple[str, int, int, int, int], ...]
    ignored: tuple[tuple[str, int, int, int, int], ...]
    directories: tuple[tuple[str, int, int, int], ...]
    metadata: tuple[tuple[str, tuple[tuple[str, int, int, int, int, str], ...]], ...]


def repository_state(repo: Path) -> RepositoryState:
    head = git_text(repo, "rev-parse", "--verify", "HEAD")
    status = git(repo, "status", "--porcelain=v1", "-z", "--untracked-files=all").stdout
    directories = {
        Path(git_text(repo, "rev-parse", "--absolute-git-dir")),
        (repo / git_text(repo, "rev-parse", "--git-common-dir")).resolve(),
    }
    metadata = tuple(sorted((str(d), _metadata_entries(d)) for d in directories))
    return RepositoryState(head=head, status=status, tracked=_tracked_entries(repo), ignored=_ignored_entries(repo),
                           directories=_directory_entries(repo), metadata=metadata)


def state_changes(before: RepositoryState, after: RepositoryState, limit: int = 20) -> list[str]:
    """Each entry that differs between two states, with the fields that moved; at most ``limit`` lines and a count.

    Paths and field names only: no file content, digest, commit or environment
    value, so the read-only violation can say what changed and nothing else.
    """
    lines = []
    if after.head != before.head:
        lines.append("HEAD")
    if after.status != before.status:
        lines.append("git status")
    lines += _entry_changes("tracked", before.tracked, after.tracked, _FILE_FIELDS)
    lines += _entry_changes("ignored", before.ignored, after.ignored, _FILE_FIELDS)
    lines += _entry_changes("directory", before.directories, after.directories, _DIRECTORY_FIELDS)
    old_metadata, new_metadata = dict(before.metadata), dict(after.metadata)
    for directory in sorted(old_metadata.keys() | new_metadata.keys()):
        lines += _entry_changes("git metadata", old_metadata.get(directory, ()), new_metadata.get(directory, ()),
                                _METADATA_FIELDS, prefix=f"{directory}/")
    if len(lines) > limit:
        lines = [*lines[:limit], f"and {len(lines) - limit} more"]
    return lines


def _entry_changes(kind: str, before: Iterable[tuple], after: Iterable[tuple], fields: tuple[str, ...],
                   prefix: str = "") -> list[str]:
    old, new = {entry[0]: entry[1:] for entry in before}, {entry[0]: entry[1:] for entry in after}
    lines = []
    for path in sorted(old.keys() | new.keys()):
        if path not in new:
            moved = "removed"
        elif path not in old:
            moved = "created"
        elif old[path] != new[path]:
            moved = ", ".join(name for name, was, now in zip(fields, old[path], new[path]) if was != now)
        else:
            continue
        lines.append(f"{kind} {prefix}{path} ({moved})")
    return lines


def make_copy(repo: Path, commit: str, destination: Path) -> Path:
    """Clone ``commit`` outside the repository; the source repository is only read.

    The copy owns its objects.  Writing in a copy an object that the source
    already holds makes git freshen (re-time) the file holding it, and a
    ``--shared`` copy, or a clone of one, reaches the source's own files that
    way (QA110-F01); a hardlinked ``--local`` copy changes their ctime at once.
    ``--no-hardlinks`` copies the objects, and ``--dissociate`` drops any
    alternates the source itself borrows from, so the copy reaches no other
    repository; one that still does is refused.
    """
    result = subprocess.run(
        ["git", "clone", "--quiet", "--no-hardlinks", "--dissociate", "--no-checkout", "--", str(repo),
         str(destination)],
        env=_git_env(),
        capture_output=True,
        check=False,
        cwd=destination.parent,
    )
    if result.returncode != 0:
        raise ToolingError("git clone into the temporary directory failed: "
                           + result.stderr.decode("utf-8", errors="replace").strip())
    if (destination / ".git" / "objects" / "info" / "alternates").exists():
        raise ToolingError("the throwaway copy still borrows objects from another repository")
    if git(destination, "cat-file", "-e", f"{commit}^{{commit}}", check=False).returncode != 0:
        raise ToolingError(f"commit {commit} is not available to the throwaway copy")
    git(destination, "-c", "advice.detachedHead=false", "checkout", "--quiet", "--detach", commit)
    if git_text(destination, "rev-parse", "HEAD") != commit:
        raise ToolingError("throwaway copy is not at the requested commit")
    return destination


def copy_status(copy: Path) -> tuple[bool, str]:
    diff = subprocess.run(["git", "-C", str(copy), "diff", "--exit-code", "--name-only"],
                          capture_output=True, text=True, check=False)
    status = subprocess.run(["git", "-C", str(copy), "status", "--short", "--untracked-files=all"],
                            capture_output=True, text=True, check=False)
    clean = diff.returncode == 0 and not status.stdout.strip()
    return clean, status.stdout.strip()


# --------------------------------------------------------------------------
# Repository modules, loaded from a given root without writing bytecode
# --------------------------------------------------------------------------

_LOADED = 0


def load_classifier(root: Path):
    global _LOADED
    _LOADED += 1
    name = f"_prepush_classifier_{_LOADED}"
    spec = importlib.util.spec_from_file_location(name, root / CLASSIFIER_PATH)
    if spec is None or spec.loader is None:
        raise ToolingError(f"cannot load {CLASSIFIER_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def admitted_release(root: Path) -> tuple[str, frozenset[str]]:
    """Read ADMITTED_RELEASE_VERSION and ADMITTED_RELEASE_ROSTER by AST; never imports."""
    tree = ast.parse((root / REGISTRY_LOADER_PATH).read_text(encoding="utf-8"))
    values: dict[str, ast.expr] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            values[node.targets[0].id] = node.value
    try:
        version = ast.literal_eval(values["ADMITTED_RELEASE_VERSION"])
        roster_node = values["ADMITTED_RELEASE_ROSTER"]
        while isinstance(roster_node, ast.Call) and isinstance(roster_node.func, ast.Name) \
                and roster_node.func.id in {"tuple", "sorted", "frozenset"} and len(roster_node.args) == 1:
            roster_node = roster_node.args[0]
        roster = ast.literal_eval(roster_node)
    except (KeyError, ValueError) as exc:
        raise ToolingError(f"ADMITTED_RELEASE_ROSTER is not a literal in {REGISTRY_LOADER_PATH}") from exc
    if not isinstance(version, str) or not all(isinstance(p, str) for p in roster):
        raise ToolingError("admitted release constants have an unexpected shape")
    return version, frozenset(roster)


# --------------------------------------------------------------------------
# Workflow text (standard library only; the subset ci.yml uses)
# --------------------------------------------------------------------------

@dataclass
class Job:
    keys: dict[str, object]
    env: dict[str, str]
    steps: list[dict[str, object]]


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _spaces_only(line: str, index: int) -> None:
    """YAML forbids tabs in indentation, so a tab in a line's leading whitespace fails closed."""
    if "\t" in line[:len(line) - len(line.lstrip(" \t"))]:
        raise ToolingError(f"a tab in the indentation of line {index + 1}, which YAML forbids")


class _Resolved(str):
    """A plain scalar that YAML 1.2's core schema reads as a null, boolean, integer or float, not a string."""

    kind = ""


# GitHub reads the workflow as YAML 1.2 (its `on:` key would be a boolean under 1.1).
_CORE_SCHEMA = (
    ("null", re.compile(r"~|null|Null|NULL")),
    ("boolean", re.compile(r"true|True|TRUE|false|False|FALSE")),
    ("integer", re.compile(r"[-+]?[0-9]+|0o[0-7]+|0x[0-9a-fA-F]+")),
    ("float", re.compile(r"[-+]?(?:\.[0-9]+|[0-9]+(?:\.[0-9]*)?)(?:[eE][-+]?[0-9]+)?|[-+]?\.(?:inf|Inf|INF)"
                         r"|\.(?:nan|NaN|NAN)")),
)


def _resolve(value: str) -> str:
    for kind, pattern in _CORE_SCHEMA:
        if pattern.fullmatch(value):
            scalar = _Resolved(value)
            scalar.kind = kind
            return scalar
    return value


def _as_string(value: object) -> bool:
    """Whether GitHub reads an env or with value as the very string the parser returns.

    A string is; GitHub writes a boolean as true or false and an integer in
    decimal, so only those spellings of them are; any other non-string is not.
    """
    if not isinstance(value, _Resolved):
        return isinstance(value, str)
    return (value.kind == "boolean" and value in {"true", "false"}) \
        or (value.kind == "integer" and re.fullmatch(r"0|-?[1-9][0-9]*", value) is not None)


_SINGLE_QUOTED_RE = re.compile(r"'((?:[^']|'')*)'(?:\s+#.*)?")
_DOUBLE_QUOTED_RE = re.compile(r'"([^"\\]*)"(?:\s+#.*)?')
_KEY_RE = re.compile(r"[A-Za-z0-9_.-]+")


def _plain(value: str) -> str:
    """A one-line scalar of the subset: plain, single-quoted, or double-quoted without escapes."""
    value = value.strip()
    if value[:1] == "'":
        match = _SINGLE_QUOTED_RE.fullmatch(value)
        if not match:
            raise ToolingError(f"unsupported YAML value {value!r} (a single-quoted scalar must close on its line)")
        return match.group(1).replace("''", "'")
    if value[:1] == '"':
        match = _DOUBLE_QUOTED_RE.fullmatch(value)
        if not match:
            raise ToolingError(f"unsupported YAML value {value!r} (a double-quoted scalar must close on its line, "
                               "and its escape sequences are not modelled)")
        return match.group(1)
    value = re.split(r"\s#", value, maxsplit=1)[0].rstrip()
    # A plain scalar cannot begin with an indicator, except "-", "?" or ":"
    # followed by a non-space (YAML 1.2.2 §7.3.3).  A flow collection, anchor,
    # alias, tag, block-scalar option, comment, sequence entry or other
    # indicator, or a mapping value inside the scalar, would be read as a
    # literal string here; GitHub's parser reads it as YAML or rejects it, so
    # it fails closed.
    if value[:1] in set(",[]{}#&*!|>%@`") or (value[:1] in set("-?:") and value[1:2] in {"", " ", "\t"}) \
            or re.search(r":[ \t]", value) or value.endswith(":"):
        raise ToolingError(f"unsupported YAML value {value!r} (flow indicators, anchors, aliases, tags, "
                           "block-scalar options, sequence entries and nested mapping values are not modelled)")
    return _resolve(value)


def _block(lines: list[str], start: int, parent_indent: int, style: str) -> tuple[str, int]:
    body: list[str] = []
    index = start
    block_indent = None
    while index < len(lines):
        line = lines[index]
        if line.strip() and _indent(line) <= parent_indent:
            break
        # A tab after the block's indentation is content; a line of whitespace with a tab ends the block in YAML.
        if not line.strip() and "\t" in line:
            raise ToolingError(f"block scalar line {index + 1} is whitespace with a tab, which is not modelled")
        if line.strip() and block_indent is None:
            block_indent = _indent(line)
        if line.strip() and block_indent is not None and _indent(line) < block_indent:
            raise ToolingError(f"block scalar line {index + 1} is less indented than the block's first line")
        content = line[block_indent:] if block_indent is not None and line.strip() else ""
        # YAML keeps the line breaks around a more-indented line of a folded
        # block; that rule is not modelled, so such a line fails closed.
        if style.startswith(">") and content[:1] in {" ", "\t"}:
            raise ToolingError(f"folded block scalar line {index + 1} is more indented, which is not modelled")
        body.append(content)
        index += 1
    while body and not body[-1]:
        body.pop()
    if style.startswith("|"):
        text = "\n".join(body)
    else:
        paragraphs: list[str] = []
        current: list[str] = []
        for item in body:
            if item:
                current.append(item)
            else:
                paragraphs.append(" ".join(current))
                current = []
        paragraphs.append(" ".join(current))
        text = "\n".join(paragraphs)
    if not style.endswith("-"):
        text += "\n"
    return text, index


def _mapping(lines: list[str], start: int, parent_indent: int) -> tuple[dict[str, object], int]:
    result: dict[str, object] = {}
    index = start
    key_indent = None
    while index < len(lines):
        line = lines[index]
        _spaces_only(line, index)
        if not line.strip() or line.lstrip().startswith("#"):
            index += 1
            continue
        indent = _indent(line)
        if indent <= parent_indent:
            break
        if key_indent is None:
            key_indent = indent
        if indent != key_indent or line.lstrip().startswith("- "):
            raise ToolingError(f"unsupported workflow structure at line {index + 1}")
        key, sep, rest = line.strip().partition(":")
        if not sep:
            raise ToolingError(f"unsupported workflow line {index + 1}")
        # Keys are plain words followed by ': ' or a line end; GitHub rejects a repeated key.
        if not _KEY_RE.fullmatch(key) or isinstance(_resolve(key), _Resolved) or rest[:1] not in {"", " ", "\t"}:
            raise ToolingError(f"unsupported workflow key at line {index + 1}: {line.strip()!r}")
        if key in result:
            raise ToolingError(f"workflow key {key!r} repeated at line {index + 1}")
        rest = rest.strip()
        index += 1
        if rest in {"|", "|-", ">", ">-"}:
            result[key], index = _block(lines, index, indent, rest)
        elif rest == "":
            if index < len(lines) and lines[index].strip().startswith("- ") and _indent(lines[index]) > indent:
                result[key], index = _sequence(lines, index, indent)
            else:
                result[key], index = _mapping(lines, index, indent)
        else:
            result[key] = _plain(rest)
    return result, index


def _sequence(lines: list[str], start: int, parent_indent: int) -> tuple[list[object], int]:
    items: list[object] = []
    index = start
    item_indent = None
    while index < len(lines):
        line = lines[index]
        _spaces_only(line, index)
        if not line.strip() or line.lstrip().startswith("#"):
            index += 1
            continue
        indent = _indent(line)
        if indent <= parent_indent or not line.lstrip().startswith("- "):
            break
        # YAML rejects a block sequence whose entries are not all at one indentation.
        if item_indent is None:
            item_indent = indent
        if indent != item_indent:
            raise ToolingError(f"sequence entry at line {index + 1} is indented differently from its sequence's "
                               "first entry")
        content = line[indent + 2:]
        if ":" in content and not content.lstrip().startswith(("'", '"')):
            # A mapping item: re-read its first line as a key at indent + 2.
            lines = lines[:index] + [" " * (indent + 2) + content] + lines[index + 1:]
            item, index = _mapping(lines, index, indent)
            items.append(item)
        else:
            items.append(_plain(content))
            index += 1
    return items, index


def parse_workflow(text: str) -> dict[str, object]:
    """The whole workflow document as one mapping, so a repeated key fails closed at every level."""
    document, _ = _mapping(text.splitlines(), 0, -1)
    return document


def parse_jobs(text: str) -> dict[str, Job]:
    mapping = parse_workflow(text).get("jobs")
    if not isinstance(mapping, dict):
        raise ToolingError(f"{WORKFLOW_PATH} has no jobs mapping")
    jobs: dict[str, Job] = {}
    for name, body in mapping.items():
        if not isinstance(body, dict):
            raise ToolingError(f"job {name!r} is not a mapping")
        steps = body.get("steps", [])
        env = body.get("env", {})
        if not isinstance(steps, list) or not isinstance(env, dict) or not all(isinstance(s, dict) for s in steps) \
                or not all(_as_string(v) for v in env.values()):
            raise ToolingError(f"job {name!r} has an unsupported shape")
        jobs[name] = Job(keys=body, env={k: str(v) for k, v in env.items()}, steps=steps)
    return jobs


# HDE-CRD-0006 S06: what counts as a job that lasts.  A step runs when it has no ``if`` or when the
# classifier selects its lane; a pytest command runs every file it names when it has no option beside
# these.  Any other step, job or command gives no file credit, and the sweep names it.
_LANE_CONDITION_RE = re.compile(r"\$\{\{ steps\.classify\.outputs\.([a-z]+) == 'true' \}\}")
_PYTEST_COMMAND = ["python", "-m", "pytest"]
_PYTEST_PLAIN_WORDS = {"-q", "-p", "no:cacheprovider", "--"}


def _lasts(job: Job, step: dict[str, object], lanes: set[str]) -> bool:
    if "if" in job.keys:
        return False
    if "if" not in step:
        return True
    lane = _LANE_CONDITION_RE.fullmatch(str(step["if"]))
    return lane is not None and lane.group(1) in lanes


def lasting_pytest_commands(text: str, lanes: Iterable[str]) -> tuple[set[str], list[str]]:
    """The ``tests/`` paths of the workflow's lasting pytest commands, and why any other one gives no credit."""
    selectable = set(lanes)
    credited: set[str] = set()
    no_credit: list[str] = []
    for job_name, job in parse_jobs(text).items():
        for step in job.steps:
            run = step.get("run")
            if not isinstance(run, str):
                continue
            for command in run.replace("\\\n", " ").splitlines():
                try:
                    words = shlex.split(command, comments=True)
                except ValueError:  # a line of another language's text, for example of a here-document
                    continue
                if words[:3] != _PYTEST_COMMAND:
                    continue
                tests = {word for word in words[3:] if word.startswith("tests/")}
                options = [word for word in words[3:] if word not in tests and word not in _PYTEST_PLAIN_WORDS]
                if not tests:
                    continue
                if not _lasts(job, step, selectable):
                    reason = "its step or job is not a lane that runs"
                elif options:
                    reason = f"it uses {options[0]}"
                else:
                    credited |= tests
                    continue
                no_credit.append(f"{job_name} / {step.get('name', 'unnamed step')}: {reason}")
    return credited, no_credit


# --------------------------------------------------------------------------
# Coverage (binding definition: WU-PR-01 instruction v1.0 section 5.1)
# --------------------------------------------------------------------------

def _reached(path: str, roots: Iterable[str]) -> bool:
    return any(path == root or path.startswith(f"{root.rstrip('/')}/") for root in roots)


def compute_coverage(root: Path) -> dict[str, object]:
    """Uncovered tracked test files of the checkout at ``root``, from its own files."""
    listed = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "--", "tests"],
                            capture_output=True, check=True).stdout.decode("utf-8").split("\0")
    tracked = sorted(p for p in listed if p and PurePosixPath(p).name.startswith("test_") and p.endswith(".py"))
    text = (root / WORKFLOW_PATH).read_text(encoding="utf-8")
    classifier = load_classifier(root)
    command_tokens, no_credit = lasting_pytest_commands(text, classifier.LANES)
    targets = tuple(classifier._full_validation_test_targets())
    # A close-stage test runs when its owners change, never as full validation.
    roots = command_tokens | set(targets) | set(getattr(classifier, "_CLOSE_STAGE_TESTS", ()))
    return {
        "tracked": len(tracked),
        "pytest_command_tokens": sorted(command_tokens),
        "no_credit": no_credit,
        "full_validation_targets": len(targets),
        "uncovered": [p for p in tracked if not _reached(p, roots)],
    }


def coverage_in_child(copy: Path, env: dict[str, str]) -> dict[str, object]:
    """Compute coverage in a separate process against the copy's own classifier."""
    code = (
        "import importlib.util, json, sys\n"
        "sys.dont_write_bytecode = True\n"
        "spec = importlib.util.spec_from_file_location('_prepush_check_child', sys.argv[1])\n"
        "module = importlib.util.module_from_spec(spec)\n"
        "sys.modules['_prepush_check_child'] = module\n"
        "spec.loader.exec_module(module)\n"
        "from pathlib import Path\n"
        "print(json.dumps(module.compute_coverage(Path(sys.argv[2]))))\n"
    )
    result = subprocess.run([sys.executable, "-B", "-c", code, str(TOOL_PATH), str(copy)],
                            cwd=copy, env=env, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise ToolingError("coverage computation failed: " + result.stderr.strip()[-2000:])
    return json.loads(result.stdout)


def in_copy(copy: Path, temporary: Path, function: str, *args: object) -> dict[str, object]:
    """Call one of this tool's functions in a child whose working directory is the copy; it answers in JSON.

    Repository code (the classifier) is then loaded from the copy and runs
    there, never in the caller's checkout or in this process.
    """
    code = (
        "import importlib.util, json, sys\n"
        "sys.dont_write_bytecode = True\n"
        "spec = importlib.util.spec_from_file_location('_prepush_check_child', sys.argv[1])\n"
        "module = importlib.util.module_from_spec(spec)\n"
        "sys.modules['_prepush_check_child'] = module\n"
        "spec.loader.exec_module(module)\n"
        "print(json.dumps(getattr(module, sys.argv[2])(*json.loads(sys.argv[3]))))\n"
    )
    result = subprocess.run([sys.executable, "-B", "-c", code, str(TOOL_PATH), function, json.dumps(list(args))],
                            cwd=copy, env=child_environment(dict(os.environ), temporary, {"GIT_OPTIONAL_LOCKS": "0"}),
                            capture_output=True, text=True, check=False)
    if result.returncode != 0 or not result.stdout.strip():
        last = result.stderr.strip().splitlines()[-1:] or [f"exit {result.returncode} and no answer"]
        raise ToolingError(f"{function} failed in the throwaway copy: {last[0][:500]}")
    return json.loads(result.stdout.strip().splitlines()[-1])


def normalized_paths(root: str, paths: list[str]) -> dict[str, object]:
    """The classifier's normal form of each path; run by in_copy."""
    classifier = load_classifier(Path(root))
    normalized = []
    for raw in paths:
        try:
            normalized.append(classifier._normalized_path(raw))
        except ValueError as exc:
            return {"error": f"invalid path {raw!r}: {exc}"}
    return {"paths": normalized}


def classify_given_paths(root: str, paths: list[str], output: str, target_file: str) -> dict[str, object]:
    """The classifier's outputs for given paths against the root's files; run by in_copy."""
    classifier = load_classifier(Path(root))
    try:
        governed = classifier._load_governed_primary_paths(Path(root))
        result = classifier.classify_paths(paths, governed_paths=governed)
        targets = result.test_targets or classifier.changed_test_targets(Path(root), paths)
        classification = classifier.Classification(
            flags=result.flags, reason=result.reason, path_count=result.path_count, test_targets=targets)
        classifier.write_github_output(Path(output), classification)
        classifier.write_changed_test_targets(Path(target_file), classification.test_targets)
    except (OSError, RuntimeError, UnicodeError, ValueError) as exc:
        return {"error": f"CI_CHANGE_CLASSIFIER_ERROR:{exc}"}
    return {"reason": classification.reason, "path_count": classification.path_count,
            "lanes": [lane for lane in classifier.LANES if classification.flags[lane]],
            "paths": sorted({classifier._normalized_path(path) for path in paths})}


def changed_paths(root: str, base: str, head: str, event: str) -> dict[str, object]:
    """The paths the classifier compares for refs (merge base for pull_request), normalized; run by in_copy."""
    classifier = load_classifier(Path(root))
    try:
        comparison = classifier._comparison_base(Path(root), base, head, event_name=event)
        paths = classifier.git_changed_paths(Path(root), comparison, head)
        return {"paths": sorted({classifier._normalized_path(path) for path in paths})}
    except (OSError, RuntimeError, UnicodeError, ValueError) as exc:
        return {"error": f"CI_CHANGE_CLASSIFIER_ERROR:{exc}"}


# --------------------------------------------------------------------------
# The workflow's own path filter (HDE-CRD-0004 S01).  Modelled on GitHub
# Actions' "Workflow syntax" page, on.<push|pull_request>.paths and its filter
# pattern cheat sheet: patterns are read in order, the last one that matches a
# path decides, a leading "!" excludes, "**" matches any character and "*" any
# character but "/".  The PR result for HDE-CRD-0004 WU-PR-03 records the page,
# its retrieval date and the limits this model does not cover; any other form
# is refused by name rather than guessed.
# --------------------------------------------------------------------------

_PATH_FILTER_KEYS = {"pull_request": frozenset({"paths"}), "push": frozenset({"branches", "paths"})}
_UNMODELLED_PATTERN = re.compile(r"[?+\[\]\\]|\*\*\*|\*\*/")
_UNMODELLED_BRANCH = re.compile(r"[*?+\[\]!\\]")


def path_filter(workflow: dict[str, object], event: str) -> tuple[list[str], list[str]]:
    """The ordered ``on.<event>.paths`` patterns and, for push, the literal ``branches``; other forms fail closed."""
    triggers = workflow.get("on")
    rules = triggers.get(event) if isinstance(triggers, dict) else None
    allowed = _PATH_FILTER_KEYS[event]
    if not isinstance(rules, dict) or not set(rules) <= allowed or "paths" not in rules:
        raise ToolingError(f"PATH_FILTER_SHAPE_UNMODELLED:on.{event} is not a mapping of "
                           + " and ".join(sorted(allowed)) + " only")
    patterns = rules["paths"]
    if not isinstance(patterns, list) or not patterns or not all(type(p) is str and p for p in patterns):
        raise ToolingError(f"PATH_FILTER_SHAPE_UNMODELLED:on.{event}.paths is not a list of patterns")
    if all(pattern.startswith("!") for pattern in patterns):
        raise ToolingError(f"PATH_FILTER_SHAPE_UNMODELLED:on.{event}.paths has no pattern without '!'")
    for pattern in patterns:
        if pattern == "!" or _UNMODELLED_PATTERN.search(pattern):
            raise ToolingError(f"PATH_FILTER_PATTERN_UNMODELLED:{pattern}")
    branches: list[str] = []
    if event == "push":
        branches = rules.get("branches")  # type: ignore[assignment]
        if not isinstance(branches, list) or not branches \
                or not all(type(b) is str and b and not _UNMODELLED_BRANCH.search(b) for b in branches):
            raise ToolingError("PATH_FILTER_SHAPE_UNMODELLED:on.push.branches is not a list of literal branch names")
    return list(patterns), list(branches)


def _pattern_regex(pattern: str) -> re.Pattern[str]:
    parts = re.split(r"(\*\*|\*)", pattern)
    return re.compile("".join(".*" if part == "**" else "[^/]*" if part == "*" else re.escape(part)
                              for part in parts))


def path_filter_includes(patterns: list[str], path: str) -> bool:
    """Whether the ordered patterns include ``path``: the last pattern matching the whole path decides."""
    included = False
    for pattern in patterns:
        negative = pattern.startswith("!")
        if _pattern_regex(pattern[1:] if negative else pattern).fullmatch(path):
            included = not negative
    return included


def path_filter_note(copy: Path, event: str, paths: list[str]) -> list[str]:
    """The documentation_only note's lines, decided by the head's own workflow filter for these paths."""
    try:
        workflow = parse_workflow((copy / WORKFLOW_PATH).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ToolingError) as exc:
        raise ToolingError(f"PATH_FILTER_WORKFLOW_UNREADABLE:{exc}") from exc
    patterns, branches = path_filter(workflow, event)
    included = [path for path in paths if path_filter_includes(patterns, path)]
    subject = "a pull request" if event == "pull_request" else "a push to " + " or ".join(branches)
    outcome = "a hosted run, whose classification selects no lane" if included else "no hosted run"
    lines = [f"note: reason=documentation_only; on.{event}.paths in {WORKFLOW_PATH} includes {len(included)} of "
             f"{len(paths)} changed path(s), so {subject} starts {outcome}"]
    lines += [f"note: the path filter includes {path}" for path in included]
    return lines


# --------------------------------------------------------------------------
# Child environments (closed rails, no keys)
# --------------------------------------------------------------------------

# The names a child may start the running interpreter by (HDE-CRD-0004 S05).
INTERPRETER_ENTRY_NAMES = ("python", "python3", f"python3.{sys.version_info.minor}")


def interpreter_directory(temporary: Path) -> Path:
    """A new directory under ``temporary`` holding only entries that start the running interpreter.

    Each entry is a two-line /bin/sh script that execs ``sys.executable`` by
    its absolute path, so an interpreter in a virtual environment keeps that
    environment; a symbolic link placed outside the environment would start
    the base interpreter instead.  Placed first on a child's PATH, it puts no
    other executable ahead of the caller's own PATH, whatever else sits beside
    the interpreter.  Entries are created exclusively and never follow a link.
    """
    executable = sys.executable
    if not executable or not os.path.isabs(executable) or "\n" in executable or "\0" in executable:
        raise ToolingError(f"CHILD_INTERPRETER_UNKNOWN:{executable!r}")
    if os.path.islink(temporary) or not temporary.is_dir():
        raise ToolingError(f"CHILD_PATH_DIRECTORY_REFUSED:{temporary} is not a directory the tool created")
    directory = Path(tempfile.mkdtemp(prefix="interpreter-", dir=temporary))
    body = f"#!/bin/sh\nexec {shlex.quote(executable)} \"$@\"\n".encode()
    for name in INTERPRETER_ENTRY_NAMES:
        try:
            descriptor = os.open(directory / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o700)
        except FileExistsError as exc:
            raise ToolingError(f"CHILD_PATH_DIRECTORY_REFUSED:{directory / name} already exists") from exc
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(body)
    return directory


def child_environment(base: dict[str, str], temporary: Path, extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {k: base[k] for k in CHILD_INHERITED_KEYS if k in base}
    env.update(CLOSED_RAILS)
    env["PATH"] = str(interpreter_directory(temporary)) + os.pathsep + base.get("PATH", os.defpath)
    for name in ("tmp", "xdg_state"):
        (temporary / name).mkdir(exist_ok=True)
    env["TMPDIR"] = str(temporary / "tmp")
    env["XDG_STATE_HOME"] = str(temporary / "xdg_state")
    if extra:
        env.update(extra)
    return env


# --------------------------------------------------------------------------
# Report plumbing
# --------------------------------------------------------------------------

@dataclass
class Report:
    name: str
    lines: list[str] = field(default_factory=list)
    status: str = "PASS"

    def out(self, text: str) -> None:
        for line in text.splitlines() or [""]:
            self.lines.append(f"{self.name}: {line}")
            print(f"{self.name}: {line}", flush=True)

    def fail(self, text: str, *, tooling: bool = False) -> None:
        self.status = "FAIL"
        self.out(("TOOLING_FAILURE " if tooling else "FAILURE ") + text)


@dataclass
class Context:
    repo: Path
    temporary: Path
    head_ref: str
    base_ref: str
    event: str
    paths: list[str]
    full: bool
    no_run: bool


def head_copy(context: Context, name: str) -> tuple[str, Path]:
    """The head's commit and a throwaway copy of it: a report runs no repository code in the checkout."""
    head = resolve_commit(context.repo, context.head_ref)
    return head, make_copy(context.repo, head, context.temporary / f"{name}-copy")


# --------------------------------------------------------------------------
# lanes
# --------------------------------------------------------------------------

@dataclass
class LanesOutcome:
    """The classifier's outputs, and for a classified change the copy it ran in and a reader of its changed paths."""
    outputs: dict[str, str] = field(default_factory=dict)
    copy: Path | None = None
    changed: Callable[[], list[str]] | None = None


def report_lanes(context: Context, report: Report) -> None:
    outcome = _lanes_for_given_paths(context, report) if context.paths else _lanes_for_refs(context, report)
    if outcome.outputs.get("reason") != "documentation_only" or outcome.copy is None or outcome.changed is None:
        return
    try:
        for line in path_filter_note(outcome.copy, context.event, outcome.changed()):
            report.out(line)
    except ToolingError as exc:
        report.fail(str(exc), tooling=True)


def _lanes_for_given_paths(context: Context, report: Report) -> LanesOutcome:
    output = context.temporary / "lanes-paths-github-output.txt"
    target_file = context.temporary / "lanes-paths-changed-tests.txt"
    output.unlink(missing_ok=True)
    try:
        head, copy = head_copy(context, "lanes")
        report.out(f"mode=paths head={context.head_ref}->{head} paths={len(context.paths)} "
                   "(classified in a throwaway copy)")
        report.out("note: changed-test targets are computed against the head's files; "
                   "a planned file that does not exist yet selects no target of its own")
        answer = in_copy(copy, context.temporary, "classify_given_paths", str(copy), context.paths,
                         str(output), str(target_file))
    except ToolingError as exc:
        report.fail(str(exc), tooling=True)
        return LanesOutcome()
    if "error" in answer:
        report.fail(str(answer["error"]))
        return LanesOutcome()
    enabled = ",".join(answer["lanes"]) or "none"  # type: ignore[arg-type]
    report.out(f"classification reason={answer['reason']};paths={answer['path_count']};lanes={enabled}")
    return LanesOutcome(_print_outputs(report, output, target_file), copy,
                        lambda: [str(path) for path in answer["paths"]])  # type: ignore[union-attr]


def _lanes_for_refs(context: Context, report: Report) -> LanesOutcome:
    try:
        head = resolve_commit(context.repo, context.head_ref)
        base = head if context.full else resolve_commit(context.repo, context.base_ref)
    except ToolingError as exc:
        report.fail(str(exc), tooling=True)
        return LanesOutcome()
    report.out(f"mode=refs event={context.event} base={context.base_ref}->{base} head={context.head_ref}->{head}"
               + (" (full validation: base set to head)" if context.full else ""))
    if context.event == "pull_request":
        report.out("note: pull_request compares the merge base of base and head with head (classifier rule)")
    try:
        root = make_copy(context.repo, head, context.temporary / "lanes-copy")
        if git(root, "cat-file", "-e", f"{base}^{{commit}}", check=False).returncode != 0:
            raise ToolingError(f"base {base} is not available to the throwaway copy")
    except ToolingError as exc:
        report.fail(str(exc), tooling=True)
        return LanesOutcome()
    report.out(f"note: classified in a throwaway copy at {head}")
    output = context.temporary / "lanes-refs-github-output.txt"
    target_file = context.temporary / "lanes-refs-changed-tests.txt"
    output.unlink(missing_ok=True)
    result = subprocess.run(
        [sys.executable, "-B", str(root / CLASSIFIER_PATH), "--base", base, "--head", head,
         "--event-name", context.event, "--repo-root", str(root),
         "--github-output", str(output), "--changed-tests-output", str(target_file)],
        cwd=root, env=child_environment(dict(os.environ), context.temporary, {"GIT_OPTIONAL_LOCKS": "0"}),
        capture_output=True, text=True, check=False)
    for line in result.stdout.splitlines():
        report.out(line)
    if result.returncode != 0:
        report.fail(f"classifier exit {result.returncode}: {result.stderr.strip()}")
        return LanesOutcome()

    def changed() -> list[str]:
        answer = in_copy(root, context.temporary, "changed_paths", str(root), base, head, context.event)
        if "error" in answer:
            raise ToolingError(str(answer["error"]))
        return [str(path) for path in answer["paths"]]  # type: ignore[union-attr]

    return LanesOutcome(_print_outputs(report, output, target_file), root, changed)


def parse_github_output(data: bytes) -> tuple[dict[str, str], tuple[str, str] | None]:
    """A GITHUB_OUTPUT file's outputs as the Linux runner reads them, and the first record the parser does not model.

    The runner splits the file at line feeds, skips empty lines and reads
    NAME=VALUE at the first '='.  It rejects a line with neither '=' nor '<<'
    and fails the step, keeping the outputs set before it: a BEHAVIOR problem.
    The heredoc form NAME<<DELIMITER, an empty name, a carriage return and text
    that is not UTF-8 are not modelled: a TOOLING problem.
    """
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return {}, ("TOOLING", "GITHUB_OUTPUT is not UTF-8, which the replay does not model")
    outputs: dict[str, str] = {}
    for line in text.split("\n"):
        if not line:
            continue
        equals, heredoc = line.find("="), line.find("<<")
        if "\r" in line or equals == 0 or (heredoc >= 0 and (equals < 0 or heredoc < equals)):
            return outputs, ("TOOLING", f"GITHUB_OUTPUT record {line[:80]!r} is a form the replay does not model")
        if equals < 0:
            return outputs, ("BEHAVIOR", f"the runner rejects GITHUB_OUTPUT record {line[:80]!r}, "
                                         "which is neither NAME=VALUE nor NAME<<DELIMITER")
        outputs[line[:equals]] = line[equals + 1:]
    return outputs, None


def _print_outputs(report: Report, output: Path, target_file: Path) -> dict[str, str]:
    values, problem = parse_github_output(output.read_bytes())
    for line in output.read_text(encoding="utf-8", errors="replace").split("\n"):
        if line:
            report.out(f"output {line}")
    if problem:
        report.fail(f"classifier output: {problem[1]}", tooling=problem[0] == "TOOLING")
    targets = [t for t in target_file.read_text(encoding="utf-8").splitlines() if t]
    report.out(f"changed_test_targets={len(targets)}")
    for target in targets:
        report.out(f"target {target}")
    return values


# --------------------------------------------------------------------------
# membership and build-notes
# --------------------------------------------------------------------------

def report_membership(context: Context, report: Report) -> None:
    if not context.paths:
        report.fail("membership needs at least one --path")
        return
    try:
        head, copy = head_copy(context, "membership")
        answer = in_copy(copy, context.temporary, "normalized_paths", str(copy), context.paths)
        if "error" in answer:
            report.fail(str(answer["error"]))
            return
        version, roster = admitted_release(copy)
    except ToolingError as exc:
        report.fail(str(exc), tooling=True)
        return
    paths = [str(path) for path in answer["paths"]]  # type: ignore[union-attr]
    manifest = copy / MANIFEST_PATH
    release_id = hashlib.sha256(manifest.read_bytes()).hexdigest() if manifest.is_file() else "unavailable"
    report.out(f"admitted release version={version} roster={len(roster)} release_id={release_id} "
               f"head={head} (read in a throwaway copy)")
    members = 0
    for path in paths:
        member = path in roster
        members += member
        report.out(f"{'member' if member else 'not-member'} {path}")
    if members:
        report.out("note: changing a release member requires a same-version release manifest refresh "
                   "with convergence (information only; this tool runs no owner tool)")


def report_build_notes(context: Context, report: Report) -> None:
    # The PF tool-input manifest and the vendored copy are read from HEAD as data; no
    # repository code runs in the caller's checkout (tools/pf_tool_inputs/resolver.py
    # resolves the same entry, and a test holds the two in agreement).
    manifest = git(context.repo, "cat-file", "blob", f"HEAD:{PF_TOOL_INPUTS_MANIFEST}", check=False)
    try:
        payload = json.loads(manifest.stdout.decode("utf-8")) if manifest.returncode == 0 else {}
        documents = payload.get("documents", []) if isinstance(payload, dict) else []
        entries = [d for d in documents if isinstance(d, dict) and d.get("pf_id") == "PF10" and d.get("vendored") is True]
    except (UnicodeDecodeError, ValueError):
        entries = []
    # Inspect the committed manifest as data, including each physical part of PF10.
    parts = [re.fullmatch(r"PF10-HDE-Build-Notes-v([0-9]+(?:\.[0-9]+)*)([a-z]?)\.md",
                          str(entry.get("file_name"))) for entry in entries]
    if not parts or any(part is None for part in parts):
        report.fail(f"expected one Build Notes version in {PF_TOOL_INPUTS_MANIFEST}, found {len(entries)} entries")
        return
    expected = [""] if len(parts) == 1 else [chr(ord("a") + i) for i in range(len(parts))]
    if len({part[1] for part in parts}) != 1 or [part[2] for part in parts] != expected:
        report.fail(f"expected one Build Notes version in {PF_TOOL_INPUTS_MANIFEST}, found {len(entries)} entries")
        return
    for entry, suffix in zip(entries, expected, strict=True):
        path = BUILD_NOTES_COPY.removesuffix(".md") + suffix + ".md"
        copy = git(context.repo, "cat-file", "blob", f"HEAD:{path}", check=False)
        data = copy.stdout
        digest = hashlib.sha256(data).hexdigest()
        if copy.returncode != 0 or len(data) != entry.get("size_bytes") or digest != entry.get("sha256"):
            report.fail(f"vendored PF10 bytes do not match the manifest: {path}")
            return
        report.out(f"path={path} bytes={len(data)} sha256={digest}")
        report.out(f"source={payload.get('source_repository')}:{payload.get('source_path')}{entry.get('file_name')} "
                   f"commit={payload.get('source_commit')} blob={entry.get('source_blob')}")


# --------------------------------------------------------------------------
# sweep
# --------------------------------------------------------------------------

def report_sweep(context: Context, report: Report) -> None:
    try:
        head = resolve_commit(context.repo, context.head_ref)
        copy = make_copy(context.repo, head, context.temporary / "sweep-copy")
    except ToolingError as exc:
        report.fail(str(exc), tooling=True)
        return
    env = child_environment(dict(os.environ), context.temporary, {"PYTHONPATH": str(copy)})
    report.out(f"head={context.head_ref}->{head} copy={copy}")
    # The sweep environment must provide these (PF10 addendum 2.2) whether or not a file is uncovered.
    missing = [tool for tool in SWEEP_TOOLS if shutil.which(tool, path=env["PATH"]) is None]
    if missing:
        report.fail("missing on PATH: " + ", ".join(missing) + " (the sweep environment must provide them)",
                    tooling=True)
    try:
        coverage = coverage_in_child(copy, env)
    except ToolingError as exc:
        report.fail(str(exc), tooling=True)
        return
    uncovered = list(coverage["uncovered"])
    report.out(f"tracked_test_files={coverage['tracked']} pytest_command_tokens={len(coverage['pytest_command_tokens'])} "
               f"full_validation_targets={coverage['full_validation_targets']} uncovered={len(uncovered)}")
    for command in coverage["no_credit"]:
        report.out(f"no credit for {command}")
    for path in uncovered:
        report.out(f"uncovered {path}")
    if not uncovered:
        return
    report.fail(f"{len(uncovered)} tracked test file(s) reached by no CI lane and no full-validation target; "
                f"register each one: name it in a lane's pytest command in {WORKFLOW_PATH}, or in an owner table or "
                f"_FULL_VALIDATION_SUPPLEMENTAL_TESTS of {CLASSIFIER_PATH}")
    if context.no_run:
        report.out("run: not executed (--no-run)")
        return
    _run_uncovered(copy, uncovered, env, context.temporary, report)


def _run_uncovered(copy: Path, files: list[str], env: dict[str, str], temporary: Path, report: Report) -> None:
    junit = temporary / "sweep-junit.xml"
    started = time.monotonic()
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--continue-on-collection-errors",
         "-o", "junit_family=xunit1", f"--junitxml={junit}", "--", *files],
        cwd=copy, env=env, capture_output=True, text=True, check=False)
    report.out(f"run: pytest exit {result.returncode} in {time.monotonic() - started:.1f}s")
    outcomes = _junit_outcomes(junit, files) if junit.is_file() else {}
    for path in files:
        report.out(f"file {outcomes.get(path, 'TOOLING (no result recorded)')} {path}")
    clean, status = copy_status(copy)
    report.out("copy after run: " + ("clean" if clean else "CHANGED (the files rewrite tracked or untracked files)"))
    for line in status.splitlines():
        report.out(f"copy-status {line}")


def _junit_outcomes(junit: Path, files: list[str]) -> dict[str, str]:
    counts: dict[str, dict[str, int]] = {path: {"passed": 0, "failed": 0, "error": 0, "skipped": 0} for path in files}
    collection_errors: set[str] = set()
    for case in ET.parse(junit).getroot().iter("testcase"):
        path = case.get("file") or ""
        if path not in counts:
            classname = (case.get("classname") or "").replace(".", "/")
            path = next((p for p in files if p.removesuffix(".py") == classname or classname.startswith(p.removesuffix(".py"))), "")
        if path not in counts:
            continue
        if case.find("failure") is not None:
            counts[path]["failed"] += 1
        elif case.find("error") is not None:
            message = (case.find("error").get("message") or "")
            if "collection failure" in message or not case.get("name"):
                collection_errors.add(path)
            counts[path]["error"] += 1
        elif case.find("skipped") is not None:
            counts[path]["skipped"] += 1
        else:
            counts[path]["passed"] += 1
    outcomes = {}
    for path, c in counts.items():
        summary = f"(passed {c['passed']}, failed {c['failed']}, errors {c['error']}, skipped {c['skipped']})"
        if path in collection_errors:
            outcomes[path] = f"TOOLING collection or import error {summary}"
        elif c["failed"] or c["error"]:
            outcomes[path] = f"BEHAVIOR {summary}"
        elif not any(c.values()):
            outcomes[path] = "TOOLING (no test collected)"
        else:
            outcomes[path] = f"PASS {summary}"
    return outcomes


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

RUNNERS = {
    "lanes": report_lanes,
    "membership": report_membership,
    "build-notes": report_build_notes,
    "sweep": report_sweep,
}


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python tools/ci/prepush_check.py",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("reports", nargs="+", choices=(*REPORTS, "all"),
                        help="reports to run, always in the order lanes, membership, build-notes, sweep")
    parser.add_argument("--base", default=DEFAULT_BASE, help="base ref for lanes (local; default origin/main)")
    parser.add_argument("--head", default=DEFAULT_HEAD,
                        help="head ref for lanes, membership and sweep (default HEAD)")
    parser.add_argument("--event", choices=("pull_request", "push"), default="pull_request",
                        help="CI event the classification assumes (default pull_request)")
    parser.add_argument("--path", dest="paths", action="append", default=[],
                        help="repository-relative path for lanes (given-paths mode) and membership; repeatable")
    parser.add_argument("--full", action="store_true",
                        help="lanes with base equal to head: the classifier's full validation")
    parser.add_argument("--no-run", action="store_true", help="sweep: list the uncovered set without running it")
    parser.add_argument("--repo-root", type=Path, default=ROOT, help=argparse.SUPPRESS)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    requested = REPORTS if "all" in args.reports else tuple(r for r in REPORTS if r in args.reports)
    repo = args.repo_root.resolve()
    try:
        top = git_text(repo, "rev-parse", "--show-toplevel")
    except ToolingError:
        print(f"PREPUSH_CHECK_REFUSED: {repo} is not a git working tree", file=sys.stderr)
        return EXIT_REFUSED
    if Path(top).resolve() != repo:
        print(f"PREPUSH_CHECK_REFUSED: {repo} is not the working tree's top level", file=sys.stderr)
        return EXIT_REFUSED
    before = repository_state(repo)
    if before.status:
        print("PREPUSH_CHECK_REFUSED: the working tree is not clean (untracked files included); "
              "commit or stash before running", file=sys.stderr)
        return EXIT_REFUSED
    # Chosen before anything is created: tempfile's own search would write a
    # probe file into a TMPDIR inside the repository.
    parent = next((Path(c).resolve() for c in (os.environ.get("TMPDIR"), os.environ.get("TEMP"), os.environ.get("TMP"),
                                               "/tmp", "/var/tmp", "/usr/tmp") if c and os.path.isdir(c)), None)
    if parent is None or parent.is_relative_to(repo):
        print("PREPUSH_CHECK_REFUSED: the temporary directory would be inside the repository or there is none",
              file=sys.stderr)
        return EXIT_REFUSED
    temporary = Path(tempfile.mkdtemp(prefix="prepush-check-", dir=parent)).resolve()
    if temporary.is_relative_to(repo):
        shutil.rmtree(temporary, ignore_errors=True)
        print("PREPUSH_CHECK_REFUSED: the temporary directory would be inside the repository", file=sys.stderr)
        return EXIT_READ_ONLY_VIOLATION if repository_state(repo) != before else EXIT_REFUSED
    print(f"PREPUSH_CHECK: repo={repo} head={before.head} python={sys.version.split()[0]} "
          f"reports={','.join(requested)}", flush=True)
    results: list[tuple[str, str, float]] = []
    context = Context(repo=repo, temporary=temporary, head_ref=args.head, base_ref=args.base,
                      event=args.event, paths=list(args.paths), full=args.full, no_run=args.no_run)
    try:
        for name in requested:
            report = Report(name)
            started = time.monotonic()
            try:
                RUNNERS[name](context, report)
            except ToolingError as exc:
                report.fail(str(exc), tooling=True)
            except Exception as exc:  # noqa: BLE001
                # Keep the post-run read-only check reachable whatever a report raised.
                report.fail(f"{type(exc).__name__}: {exc}", tooling=True)
            duration = time.monotonic() - started
            report.out(f"status={report.status} duration={duration:.1f}s")
            results.append((name, report.status, duration))
    finally:
        shutil.rmtree(temporary, ignore_errors=True)
    after = repository_state(repo)
    if after != before:
        print("PREPUSH_CHECK_READ_ONLY_VIOLATION: the repository's tree, ignored files, directories, HEAD or git "
              "metadata changed", file=sys.stderr)
        for line in state_changes(before, after):
            print(f"PREPUSH_CHECK_READ_ONLY_VIOLATION: changed: {line}", file=sys.stderr)
        return EXIT_READ_ONLY_VIOLATION
    overall = "PASS" if all(status == "PASS" for _n, status, _d in results) else "FAIL"
    print("PREPUSH_CHECK_RESULT: " + overall + " "
          + " ".join(f"{name}={status}" for name, status, _d in results)
          + "; repository unchanged (tree, ignored files, directories, HEAD and git metadata)", flush=True)
    print("PREPUSH_CHECK_NONCLAIM: this result is not CI's result, not QA and not governed evidence", flush=True)
    return EXIT_OK if overall == "PASS" else EXIT_REPORT_FAILED


if __name__ == "__main__":
    raise SystemExit(main())
