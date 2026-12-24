#!/usr/bin/env python3
"""Generate or check one feedback-free epic closeout candidate pair.

The candidate source, schema, plan, and evidence inputs are exact tracked files
at the current Git HEAD, except that a v2 source's two governance documents, the
close-pack writer decision record and the v2 source schema, are read at the
governance commit its manifest records (HDE-CRD-0003 S15).  Write mode is the
sole publication path for the two derived candidate files.  Check mode never publishes or repairs candidate
state.  Both modes verify every tracked mode-120000 symlink target against its
candidate-HEAD blob; only the inspected symlink inode's unavoidable,
kernel-managed atime may advance, and this tool never sets or restores it.
"""
from __future__ import annotations

import argparse
import ctypes
import errno
import hashlib
import json
import os
import re
import secrets
import stat
import struct
import sys
import zlib
from collections import deque
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any

sys.dont_write_bytecode = True

try:
    from jsonschema import Draft202012Validator
    from jsonschema.exceptions import SchemaError
except ModuleNotFoundError:  # pragma: no cover - exercised by dependency readiness
    Draft202012Validator = None  # type: ignore[assignment]
    SchemaError = ValueError  # type: ignore[assignment,misc]


SCHEMA_REL = "schemas/epic_close_candidate_source.v1.json"
SOURCE_SCHEMA_VERSION = "epic_close_candidate_source.v1"
MANIFEST_SCHEMA_VERSION = "epic_close_candidate_manifest.v1"
EPIC_RE = re.compile(r"HDE-EPIC(?P<number>[0-9]{3})\Z")
RELATIVE_PATH_RE = re.compile(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*\Z")
SHA_RE = re.compile(r"[0-9a-f]{40,64}\Z")
FEEDBACK_DEPENDENCY_PATTERN = (
    r"(?:^|[^A-Za-z0-9])(?:"
    r"[Rr][Uu][Nn][^A-Za-z0-9\r\n]*(?:[Ii][Dd][Ss]?|[Ii][Dd][Ee][Nn][Tt][Ii][Ff][Ii][Ee][Rr][Ss]?|(?<![Tt][Ww][Oo][^A-Za-z0-9\r\n][Rr][Uu][Nn][^A-Za-z0-9\r\n])[Ii][Dd][Ee][Nn][Tt][Ii][Tt](?:[Yy]|[Ii][Ee][Ss])|[Nn][Uu][Mm][Bb][Ee][Rr][Ss]?|[Rr][Ee][Ss][Uu][Ll][Tt][Ss]?|[Oo][Uu][Tt][Cc][Oo][Mm][Ee][Ss]?|[Ss][Tt][Aa][Tt][Uu][Ss](?:[Ee][Ss])?|[Cc][Oo][Nn][Cc][Ll][Uu][Ss][Ii][Oo][Nn][Ss]?|[Aa][Tt][Tt][Ee][Mm][Pp][Tt][Ss]?|[Uu][Rr][Ll][Ss]?)|"
    r"[Rr][Ee][Cc][Ee][Ii][Pp][Tt][Ss]?|"
    r"[Aa][Tt][Tt][Ee][Ss][Tt][Aa][Tt][Ii][Oo][Nn][Ss]?|"
    r"(?:[Hh][Oo][Ss][Tt][Ee][Dd]|[Ww][Oo][Rr][Kk][Ff][Ll][Oo][Ww]|[Cc][Ii]|[Bb][Uu][Ii][Ll][Dd]|[Pp][Ii][Pp][Ee][Ll][Ii][Nn][Ee]|[Jj][Oo][Bb]|[Cc][Oo][Nn][Tt][Ii][Nn][Uu][Oo][Uu][Ss][^A-Za-z0-9\r\n]*[Ii][Nn][Tt][Ee][Gg][Rr][Aa][Tt][Ii][Oo][Nn])[^A-Za-z0-9\r\n]*(?:(?:[Rr][Uu][Nn]|[Jj][Oo][Bb]|[Ee][Xx][Ee][Cc][Uu][Tt][Ii][Oo][Nn]|[Cc][Hh][Ee][Cc][Kk]|[Aa][Tt][Tt][Ee][Mm][Pp][Tt]|[Vv][Aa][Ll][Ii][Dd][Aa][Tt][Ii][Oo][Nn])[^A-Za-z0-9\r\n]*)?(?:[Rr][Ee][Ss][Uu][Ll][Tt][Ss]?|[Oo][Uu][Tt][Cc][Oo][Mm][Ee][Ss]?|[Ss][Tt][Aa][Tt][Uu][Ss](?:[Ee][Ss])?|[Cc][Oo][Nn][Cc][Ll][Uu][Ss][Ii][Oo][Nn][Ss]?|[Ii][Dd][Ss]?|[Ii][Dd][Ee][Nn][Tt][Ii][Ff][Ii][Ee][Rr][Ss]?|[Ii][Dd][Ee][Nn][Tt][Ii][Tt](?:[Yy]|[Ii][Ee][Ss])|[Nn][Uu][Mm][Bb][Ee][Rr][Ss]?|[Aa][Tt][Tt][Ee][Mm][Pp][Tt][Ss]?|[Uu][Rr][Ll][Ss]?)|"
    r"[Ll][Aa][Tt][Ee][Rr][^A-Za-z0-9\r\n]*[Cc][Oo][Mm][Mm][Ii][Tt][Ss]?|"
    r"[Ss][Oo][Uu][Rr][Cc][Ee][^A-Za-z0-9\r\n]*[Cc][Oo][Mm][Mm][Ii][Tt][Ss]?|"
    r"[Cc][Oo][Mm][Mm][Ii][Tt][^A-Za-z0-9\r\n]*(?:[Ii][Dd][Ss]?|[Ii][Dd][Ee][Nn][Tt][Ii][Ff][Ii][Ee][Rr][Ss]?|[Ii][Dd][Ee][Nn][Tt][Ii][Tt](?:[Yy]|[Ii][Ee][Ss])|[Nn][Uu][Mm][Bb][Ee][Rr][Ss]?|[Ss][Hh][Aa]|[Hh][Aa][Ss][Hh](?:[Ee][Ss])?)|"
    r"(?:[Gg][Ii][Tt][Hh][Uu][Bb]|[Gg][Ii][Tt]|[Hh][Ee][Aa][Dd]|[Ss][Oo][Uu][Rr][Cc][Ee])[^A-Za-z0-9\r\n]*(?:[Cc][Oo][Mm][Mm][Ii][Tt][^A-Za-z0-9\r\n]*)?(?:[Ii][Dd][Ss]?|[Ii][Dd][Ee][Nn][Tt][Ii][Ff][Ii][Ee][Rr][Ss]?|[Ii][Dd][Ee][Nn][Tt][Ii][Tt](?:[Yy]|[Ii][Ee][Ss])|[Nn][Uu][Mm][Bb][Ee][Rr][Ss]?|[Ss][Hh][Aa]|[Hh][Aa][Ss][Hh](?:[Ee][Ss])?)|"
    r"[Rr][Ee][Ll][Ee][Aa][Ss][Ee][Ss]?[^A-Za-z0-9\r\n]*(?:[Ii][Dd][Ss]?|[Ii][Dd][Ee][Nn][Tt][Ii][Ff][Ii][Ee][Rr][Ss]?|[Ii][Dd][Ee][Nn][Tt][Ii][Tt](?:[Yy]|[Ii][Ee][Ss])|[Nn][Uu][Mm][Bb][Ee][Rr][Ss]?)"
    r")(?:[^A-Za-z0-9]|$)"
)
FEEDBACK_DEPENDENCY_RE = re.compile(FEEDBACK_DEPENDENCY_PATTERN)
REPORT_SECTION_HEADINGS = (
    "Candidate boundaries",
    "Delivered scope",
    "Evidence posture",
    "Validation posture",
)
REPORT_BODY_LINES = (
    "Concurrent readers fail closed while publication is unstable.",
    "Candidate publication uses the manifest as its commit point.",
    "Existing candidate outputs are not causal inputs.",
    "Recovery requires a fresh derivation from tracked inputs.",
    "Publication residue is not a candidate input.",
    "The checker does not repair candidate outputs.",
    "Candidate validation compares exact committed bytes.",
    "The report and manifest are accepted only as one committed pair.",
    "Candidate scope is bounded by the declared tracked inputs.",
    "Tracked résumé evidence remains deterministic.",
)
REGULAR_GIT_MODES = frozenset({"100644", "100755"})
OUTPUT_MODE = 0o644
RENAME_NOREPLACE = 1
RENAME_EXCHANGE = 2
MAX_GIT_OBJECT_BYTES = 128 * 1024 * 1024
MAX_GIT_PACK_BYTES = 512 * 1024 * 1024
MAX_GIT_PACK_COUNT = 64
MAX_GIT_PACK_OBJECTS = 2_000_000
MAX_GIT_REFERENCE_DEPTH = 16
MAX_GIT_TREE_DEPTH = 128
MAX_GIT_TREE_ENTRIES = 2_000_000
MAX_WORKTREE_FILE_BYTES = 128 * 1024 * 1024
MAX_CAUSAL_INPUT_BYTES = 128 * 1024 * 1024
MAX_OUTPUT_BYTES = 16 * 1024 * 1024
MAX_RECOVERY_RESIDUE = 4
RESERVED_HEADINGS = frozenset(
    {"source bindings", "output bindings", "explicit nonclaims"}
)
REPORT_HEADING_RE = re.compile(
    r"(?!.*(?:^|[^A-Za-z0-9])_)(?!.*_(?:[^A-Za-z0-9]|$))"
    r"[A-Za-z0-9](?:[A-Za-z0-9 _.,:;()/+'-]*[A-Za-z0-9)])?\Z"
)
# Body lines are intentionally not a general CommonMark surface.  H1/H2,
# containers, fences, reference definitions, and raw HTML belong outside the
# closed custom-section body grammar so the generated section topology is unique.
REPORT_BODY_PROHIBITED_RE = re.compile(
    r"(?:"
    r"[\x00-\x1f\x7f-\x9f\u00ad\u061c\u180e\u200b-\u200f"
    r"\u2028-\u202e\u2060-\u206f\ud800-\udfff\ufeff\ufff9-\ufffb]|"
    r"^[ \t]*#{1,2}(?:[ \t]+|$)|"
    r"^[ \t]*(?:`{3,}|~{3,})|"
    r"^[ \t]*(?:=+|-+)[ \t]*$|"
    r"^[ \t]*(?:>|[-+*][ \t]+|[0-9]{1,9}[.)][ \t]+)|"
    r"^[ \t]*\[[^\]\r\n]+\]:|"
    r"[<>]"
    r")",
    re.IGNORECASE,
)
CLOSED_RAILS = {
    "ALLOW_NETWORK": "0",
    "APP_ENV": "dev",
    "LANG": "C",
    "LC_ALL": "C",
    "SAFE_MODE": "1",
    "TZ": "UTC",
}
NONCLAIM_TEXT = {
    "no_epic_closeout_or_pf09_movement": (
        "No PF09 movement, Product Owner closeout, or epic closeout is claimed."
    ),
    "no_hosted_feedback_or_external_attestation": (
        "No run ID, hosted result, receipt, later-commit result, release ID, "
        "or current external attestation is claimed or used as candidate feedback."
    ),
    "no_ops_live_qa_deployment_or_release": (
        "No OPS, Live QA, deployment, release, or migration is claimed."
    ),
    "no_public_contract_runtime_or_data_change": (
        "No public contract, runtime behavior, database, or persistent-data change "
        "is claimed."
    ),
    "no_qa_acceptance_or_token_satisfaction": (
        "No QA PASS, acceptance, or token satisfaction is claimed."
    ),
}


class ClosePackError(RuntimeError):
    """One deterministic fail-closed lifecycle refusal."""


@dataclass(frozen=True)
class GitTreeEntry:
    mode: str
    object_type: str
    object_id: str


@dataclass(frozen=True)
class GitIndexEntry:
    mode: str
    object_id: str
    ctime_seconds: int
    ctime_nanoseconds: int
    mtime_seconds: int
    mtime_nanoseconds: int
    device: int
    inode: int
    uid: int
    gid: int
    size: int


@dataclass(frozen=True)
class FileSnapshot:
    rel: str
    object_id: str
    payload: bytes
    fingerprint: tuple[int, int, int, int, int, int]


@dataclass(frozen=True)
class GitMarkerSnapshot:
    kind: str
    fingerprint: tuple[int, int, int, int, int, int]
    payload: bytes | None


@dataclass(frozen=True)
class GitContext:
    root: Path
    git_dir: Path
    common_dir: Path
    root_identity: tuple[int, int]
    git_dir_identity: tuple[int, int]
    common_dir_identity: tuple[int, int]
    marker: GitMarkerSnapshot
    commondir_marker: GitMarkerSnapshot | None
    gitdir_marker: GitMarkerSnapshot | None


@dataclass(frozen=True)
class GitObject:
    object_type: str
    payload: bytes


@dataclass(frozen=True)
class GitPack:
    name: str
    payload: bytes
    object_offsets: Mapping[str, int]
    offset_objects: Mapping[int, str]
    entry_crcs: Mapping[int, int]
    entry_ends: Mapping[int, int]


@dataclass(frozen=True)
class CandidateModel:
    source: Mapping[str, Any]
    source_path: str
    source_input: FileSnapshot
    schema_input: FileSnapshot
    plan_input: FileSnapshot
    evidence_inputs: tuple[tuple[str, FileSnapshot], ...]
    report_path: str
    manifest_path: str


@dataclass(frozen=True)
class OutputPreimage:
    existed: bool
    payload: bytes
    mode: int
    atime_ns: int
    mtime_ns: int
    fingerprint: tuple[int, int, int, int, int, int] | None


@dataclass(frozen=True)
class OutputAnchor:
    rel: str
    parent_path: Path
    parent_fd: int
    parent_device: int
    parent_inode: int
    name: str
    preimage: OutputPreimage


@dataclass(frozen=True)
class InstalledOutput:
    anchor: OutputAnchor
    payload: bytes
    fingerprint: tuple[int, int, int, int, int, int]
    atime_ns: int
    backup_name: str | None


@dataclass(frozen=True)
class RecoveryResidue:
    rel: str
    output_rel: str
    payload: bytes
    fingerprint: tuple[int, int, int, int, int, int]
    atime_ns: int


@dataclass(frozen=True)
class WritePosture:
    needs_publication: bool
    preimages: Mapping[str, OutputPreimage]
    index_state: Mapping[
        str, tuple[int, int, int, int, int, int, int, str] | None
    ]
    recovery_residue_paths: frozenset[str]


def _fail(code: str) -> ClosePackError:
    return ClosePackError(code)


def _normalized_absolute_path(base: Path, raw: str) -> Path:
    if not raw or "\x00" in raw or "\\" in raw or not base.is_absolute():
        raise _fail("GIT_CONTEXT_CHANGED")
    absolute = raw.startswith(os.path.sep)
    components = [] if absolute else list(base.parts[1:])
    saw_raw_component = False
    for component in raw.split(os.path.sep):
        if not component or component == ".":
            continue
        if component == "..":
            # Git's linked-worktree ``commondir`` convention uses a leading
            # ``../..``.  A parent segment after another raw component would
            # require resolving that component first; reject that ambiguous
            # form rather than lexically erasing a possible symlink.
            if saw_raw_component or not components:
                raise _fail("GIT_CONTEXT_CHANGED")
            components.pop()
            continue
        saw_raw_component = True
        components.append(component)
    if not components:
        raise _fail("GIT_CONTEXT_CHANGED")
    return Path(os.path.sep, *components)


def _path_without_symlink_components(
    path: Path, *, final_directory: bool, code: str
) -> tuple[Path, tuple[int, int]]:
    """Validate an absolute path without following or reading any symlink."""

    nofollow = getattr(os, "O_NOFOLLOW", 0)
    directory = getattr(os, "O_DIRECTORY", 0)
    path_only = getattr(os, "O_PATH", 0)
    cloexec = getattr(os, "O_CLOEXEC", 0)
    if not path.is_absolute() or not nofollow or not directory or not path_only:
        raise _fail(code)
    parts = path.parts[1:]
    descriptors: list[int] = []
    try:
        current_fd = os.open(
            os.path.sep, path_only | directory | nofollow | cloexec
        )
        descriptors.append(current_fd)
        final_metadata = os.fstat(current_fd)
        for index, part in enumerate(parts):
            if part in {"", ".", ".."}:
                raise _fail(code)
            final = index == len(parts) - 1
            if final and not final_directory:
                metadata = os.stat(part, dir_fd=current_fd, follow_symlinks=False)
                if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(
                    metadata.st_mode
                ):
                    raise _fail(code)
                final_metadata = metadata
                break
            child_fd = os.open(
                part,
                path_only | directory | nofollow | cloexec,
                dir_fd=current_fd,
            )
            descriptors.append(child_fd)
            metadata = os.fstat(child_fd)
            if not stat.S_ISDIR(metadata.st_mode):
                raise _fail(code)
            final_metadata = metadata
            current_fd = child_fd
        if not parts and not final_directory:
            raise _fail(code)
        return path, (final_metadata.st_dev, final_metadata.st_ino)
    except ClosePackError:
        raise
    except OSError as exc:
        raise _fail(code) from exc
    finally:
        for descriptor in reversed(descriptors):
            os.close(descriptor)


def _resolved_marker_target(base: Path, raw: str) -> tuple[Path, tuple[int, int]]:
    return _path_without_symlink_components(
        _normalized_absolute_path(base, raw),
        final_directory=True,
        code="GIT_CONTEXT_CHANGED",
    )


def _resolved_backlink_target(raw: str) -> tuple[Path, tuple[int, int]]:
    return _path_without_symlink_components(
        _normalized_absolute_path(Path(os.path.sep), raw),
        final_directory=False,
        code="GIT_CONTEXT_CHANGED",
    )


def _verify_git_context(context: GitContext) -> None:
    try:
        root_metadata = context.root.lstat()
        git_dir_metadata = context.git_dir.lstat()
        common_dir_metadata = context.common_dir.lstat()
        marker_metadata = (context.root / ".git").lstat()
    except OSError as exc:
        raise _fail("GIT_CONTEXT_CHANGED") from exc
    if (
        not stat.S_ISDIR(root_metadata.st_mode)
        or stat.S_ISLNK(root_metadata.st_mode)
        or (root_metadata.st_dev, root_metadata.st_ino) != context.root_identity
        or not stat.S_ISDIR(git_dir_metadata.st_mode)
        or stat.S_ISLNK(git_dir_metadata.st_mode)
        or (git_dir_metadata.st_dev, git_dir_metadata.st_ino)
        != context.git_dir_identity
        or not stat.S_ISDIR(common_dir_metadata.st_mode)
        or stat.S_ISLNK(common_dir_metadata.st_mode)
        or (common_dir_metadata.st_dev, common_dir_metadata.st_ino)
        != context.common_dir_identity
        or _fingerprint(marker_metadata) != context.marker.fingerprint
    ):
        raise _fail("GIT_CONTEXT_CHANGED")
    if context.marker.kind == "directory":
        if not stat.S_ISDIR(marker_metadata.st_mode) or stat.S_ISLNK(
            marker_metadata.st_mode
        ):
            raise _fail("GIT_CONTEXT_CHANGED")
        if context.marker.payload is not None:
            raise _fail("GIT_CONTEXT_CHANGED")
        resolved_git_dir, resolved_git_dir_identity = (
            _path_without_symlink_components(
                context.root / ".git",
                final_directory=True,
                code="GIT_CONTEXT_CHANGED",
            )
        )
        if (
            resolved_git_dir != context.git_dir
            or resolved_git_dir_identity != context.git_dir_identity
        ):
            raise _fail("GIT_CONTEXT_CHANGED")
    else:
        if (
            context.marker.kind != "file"
            or not stat.S_ISREG(marker_metadata.st_mode)
            or stat.S_ISLNK(marker_metadata.st_mode)
        ):
            raise _fail("GIT_CONTEXT_CHANGED")
        payload, stable = _stable_absolute_read(context.root / ".git")
        if (
            payload != context.marker.payload
            or _fingerprint(stable) != context.marker.fingerprint
        ):
            raise _fail("GIT_CONTEXT_CHANGED")
        try:
            lines = payload.decode("utf-8").splitlines()
        except UnicodeDecodeError as exc:
            raise _fail("GIT_CONTEXT_CHANGED") from exc
        if len(lines) != 1 or not lines[0].startswith("gitdir: "):
            raise _fail("GIT_CONTEXT_CHANGED")
        resolved_git_dir, resolved_git_dir_identity = _resolved_marker_target(
            context.root, lines[0][8:]
        )
        if (
            resolved_git_dir != context.git_dir
            or resolved_git_dir_identity != context.git_dir_identity
        ):
            raise _fail("GIT_CONTEXT_CHANGED")

    commondir_path = context.git_dir / "commondir"
    try:
        commondir_metadata = commondir_path.lstat()
    except FileNotFoundError:
        if context.commondir_marker is not None:
            raise _fail("GIT_CONTEXT_CHANGED")
    except OSError as exc:
        raise _fail("GIT_CONTEXT_CHANGED") from exc
    else:
        marker = context.commondir_marker
        if (
            marker is None
            or marker.kind != "file"
            or not stat.S_ISREG(commondir_metadata.st_mode)
            or stat.S_ISLNK(commondir_metadata.st_mode)
            or _fingerprint(commondir_metadata) != marker.fingerprint
        ):
            raise _fail("GIT_CONTEXT_CHANGED")
        payload, stable = _stable_absolute_read(commondir_path)
        if payload != marker.payload or _fingerprint(stable) != marker.fingerprint:
            raise _fail("GIT_CONTEXT_CHANGED")
        try:
            lines = payload.decode("utf-8").splitlines()
        except UnicodeDecodeError as exc:
            raise _fail("GIT_CONTEXT_CHANGED") from exc
        if len(lines) != 1 or not lines[0]:
            raise _fail("GIT_CONTEXT_CHANGED")
        resolved_common_dir, resolved_common_dir_identity = _resolved_marker_target(
            context.git_dir, lines[0]
        )
        if (
            resolved_common_dir != context.common_dir
            or resolved_common_dir_identity != context.common_dir_identity
        ):
            raise _fail("GIT_CONTEXT_CHANGED")

    gitdir_path = context.git_dir / "gitdir"
    try:
        gitdir_metadata = gitdir_path.lstat()
    except FileNotFoundError:
        if context.gitdir_marker is not None:
            raise _fail("GIT_CONTEXT_CHANGED")
    except OSError as exc:
        raise _fail("GIT_CONTEXT_CHANGED") from exc
    else:
        marker = context.gitdir_marker
        if (
            marker is None
            or marker.kind != "file"
            or not stat.S_ISREG(gitdir_metadata.st_mode)
            or stat.S_ISLNK(gitdir_metadata.st_mode)
            or _fingerprint(gitdir_metadata) != marker.fingerprint
        ):
            raise _fail("GIT_CONTEXT_CHANGED")
        payload, stable = _stable_absolute_read(gitdir_path)
        if payload != marker.payload or _fingerprint(stable) != marker.fingerprint:
            raise _fail("GIT_CONTEXT_CHANGED")
        try:
            lines = payload.decode("utf-8").splitlines()
        except (UnicodeDecodeError, IndexError) as exc:
            raise _fail("GIT_CONTEXT_CHANGED") from exc
        if len(lines) != 1 or not Path(lines[0]).is_absolute():
            raise _fail("GIT_CONTEXT_CHANGED")
        resolved_backlink, resolved_backlink_identity = _resolved_backlink_target(
            lines[0]
        )
        if (
            resolved_backlink != context.root / ".git"
            or resolved_backlink_identity
            != (context.marker.fingerprint[0], context.marker.fingerprint[1])
        ):
            raise _fail("GIT_CONTEXT_CHANGED")


def _repository_root() -> Path:
    try:
        cwd = Path.cwd().resolve(strict=True)
    except OSError as exc:
        raise _fail("GIT_ROOT_INVALID") from exc
    for candidate in (cwd, *cwd.parents):
        marker = candidate / ".git"
        try:
            metadata = marker.lstat()
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise _fail("GIT_ROOT_INVALID") from exc
        if stat.S_ISLNK(metadata.st_mode) or not (
            stat.S_ISDIR(metadata.st_mode) or stat.S_ISREG(metadata.st_mode)
        ):
            raise _fail("GIT_ROOT_INVALID")
        return candidate
    raise _fail("GIT_WORKTREE_UNAVAILABLE")


def _establish_git_context(root: Path) -> GitContext:
    try:
        root_metadata = root.lstat()
        marker_path = root / ".git"
        marker_metadata = marker_path.lstat()
    except OSError as exc:
        raise _fail("GIT_CONTEXT_INVALID") from exc
    if not stat.S_ISDIR(root_metadata.st_mode) or stat.S_ISLNK(root_metadata.st_mode):
        raise _fail("GIT_CONTEXT_INVALID")

    marker_payload: bytes | None
    if stat.S_ISDIR(marker_metadata.st_mode) and not stat.S_ISLNK(
        marker_metadata.st_mode
    ):
        git_dir, opened_git_dir_identity = _path_without_symlink_components(
            marker_path, final_directory=True, code="GIT_CONTEXT_INVALID"
        )
        marker_kind = "directory"
        marker_payload = None
    elif stat.S_ISREG(marker_metadata.st_mode) and not stat.S_ISLNK(
        marker_metadata.st_mode
    ):
        marker_payload, stable = _stable_absolute_read(marker_path)
        if _fingerprint(stable) != _fingerprint(marker_metadata):
            raise _fail("GIT_CONTEXT_CHANGED")
        try:
            marker_text = marker_payload.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise _fail("GIT_CONTEXT_INVALID") from exc
        marker_lines = marker_text.splitlines()
        if len(marker_lines) != 1 or not marker_lines[0].startswith("gitdir: "):
            raise _fail("GIT_CONTEXT_INVALID")
        try:
            git_dir, opened_git_dir_identity = _path_without_symlink_components(
                _normalized_absolute_path(root, marker_lines[0][8:]),
                final_directory=True,
                code="GIT_CONTEXT_INVALID",
            )
        except ClosePackError as exc:
            raise _fail("GIT_CONTEXT_INVALID") from exc
        marker_kind = "file"
    else:
        raise _fail("GIT_CONTEXT_INVALID")

    commondir_path = git_dir / "commondir"
    try:
        commondir_metadata = commondir_path.lstat()
    except FileNotFoundError:
        common_dir = git_dir
        commondir_marker = None
    except OSError as exc:
        raise _fail("GIT_CONTEXT_INVALID") from exc
    else:
        if not stat.S_ISREG(commondir_metadata.st_mode) or stat.S_ISLNK(
            commondir_metadata.st_mode
        ):
            raise _fail("GIT_CONTEXT_INVALID")
        commondir_payload, stable = _stable_absolute_read(commondir_path)
        if _fingerprint(stable) != _fingerprint(commondir_metadata):
            raise _fail("GIT_CONTEXT_CHANGED")
        try:
            commondir_text = commondir_payload.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise _fail("GIT_CONTEXT_INVALID") from exc
        commondir_lines = commondir_text.splitlines()
        if len(commondir_lines) != 1 or not commondir_lines[0]:
            raise _fail("GIT_CONTEXT_INVALID")
        try:
            common_dir, opened_common_dir_identity = _path_without_symlink_components(
                _normalized_absolute_path(git_dir, commondir_lines[0]),
                final_directory=True,
                code="GIT_CONTEXT_INVALID",
            )
        except ClosePackError as exc:
            raise _fail("GIT_CONTEXT_INVALID") from exc
        commondir_marker = GitMarkerSnapshot(
            "file",
            _fingerprint(commondir_metadata),
            commondir_payload,
        )
    if commondir_marker is None:
        opened_common_dir_identity = opened_git_dir_identity

    try:
        git_dir_metadata = git_dir.lstat()
        common_dir_metadata = common_dir.lstat()
    except OSError as exc:
        raise _fail("GIT_CONTEXT_INVALID") from exc
    if (
        not stat.S_ISDIR(git_dir_metadata.st_mode)
        or stat.S_ISLNK(git_dir_metadata.st_mode)
        or not stat.S_ISDIR(common_dir_metadata.st_mode)
        or stat.S_ISLNK(common_dir_metadata.st_mode)
        or (git_dir_metadata.st_dev, git_dir_metadata.st_ino)
        != opened_git_dir_identity
        or (common_dir_metadata.st_dev, common_dir_metadata.st_ino)
        != opened_common_dir_identity
    ):
        raise _fail("GIT_CONTEXT_INVALID")

    gitdir_backlink = git_dir / "gitdir"
    try:
        gitdir_backlink_metadata = gitdir_backlink.lstat()
    except FileNotFoundError:
        if marker_kind == "file":
            raise _fail("GIT_CONTEXT_INVALID")
        gitdir_marker = None
    except OSError as exc:
        raise _fail("GIT_CONTEXT_INVALID") from exc
    else:
        if (
            marker_kind != "file"
            or not stat.S_ISREG(gitdir_backlink_metadata.st_mode)
            or stat.S_ISLNK(gitdir_backlink_metadata.st_mode)
        ):
            raise _fail("GIT_CONTEXT_INVALID")
        gitdir_backlink_payload, stable = _stable_absolute_read(gitdir_backlink)
        if _fingerprint(stable) != _fingerprint(gitdir_backlink_metadata):
            raise _fail("GIT_CONTEXT_CHANGED")
        try:
            backlink_lines = gitdir_backlink_payload.decode("utf-8").splitlines()
            backlink_path = Path(backlink_lines[0])
        except (UnicodeDecodeError, IndexError) as exc:
            raise _fail("GIT_CONTEXT_INVALID") from exc
        resolved_backlink, resolved_backlink_identity = _resolved_backlink_target(
            backlink_lines[0]
        )
        if (
            len(backlink_lines) != 1
            or not backlink_path.is_absolute()
            or resolved_backlink != marker_path
            or resolved_backlink_identity
            != (marker_metadata.st_dev, marker_metadata.st_ino)
        ):
            raise _fail("GIT_CONTEXT_INVALID")
        gitdir_marker = GitMarkerSnapshot(
            "file",
            _fingerprint(gitdir_backlink_metadata),
            gitdir_backlink_payload,
        )

    context = GitContext(
        root=root,
        git_dir=git_dir,
        common_dir=common_dir,
        root_identity=(root_metadata.st_dev, root_metadata.st_ino),
        git_dir_identity=(git_dir_metadata.st_dev, git_dir_metadata.st_ino),
        common_dir_identity=(common_dir_metadata.st_dev, common_dir_metadata.st_ino),
        marker=GitMarkerSnapshot(
            marker_kind,
            _fingerprint(marker_metadata),
            marker_payload,
        ),
        commondir_marker=commondir_marker,
        gitdir_marker=gitdir_marker,
    )
    _verify_git_context(context)
    return context


def _head(context: GitContext, store: _GitObjectStore | None = None) -> str:
    object_id = _resolve_head_oid(context)
    _validate_repository_config(context, _object_algorithm(object_id))
    reader = store or _GitObjectStore(context)
    return _peel_head_commit(reader, object_id)


def _require_clean(root: Path, context: GitContext) -> None:
    if _worktree_changes(root, context):
        raise _fail("DIRTY_TREE")


def _canonical_relative_path(raw: object, *, code: str = "PATH_INVALID") -> str:
    if (
        not isinstance(raw, str)
        or not raw
        or "\\" in raw
        or "\x00" in raw
        or RELATIVE_PATH_RE.fullmatch(raw) is None
    ):
        raise _fail(code)
    pure = PurePosixPath(raw)
    if (
        pure.is_absolute()
        or any(part in {"", ".", ".."} for part in pure.parts)
        or pure.as_posix() != raw
    ):
        raise _fail(code)
    return raw


def _tree_entries(
    context: GitContext, store: _GitObjectStore | None = None
) -> dict[str, GitTreeEntry]:
    return _tree_entries_from_store(context, store or _GitObjectStore(context))


def _require_tracked_regular(
    tree: Mapping[str, GitTreeEntry], rel: str
) -> GitTreeEntry:
    entry = tree.get(rel)
    if entry is None:
        raise _fail("INPUT_UNTRACKED")
    aliases = [path for path in tree if path.casefold() == rel.casefold()]
    if aliases != [rel]:
        raise _fail("INPUT_CASE_AMBIGUOUS")
    if entry.object_type != "blob" or entry.mode not in REGULAR_GIT_MODES:
        raise _fail("INPUT_NOT_REGULAR")
    return entry


def _fingerprint(metadata: os.stat_result) -> tuple[int, int, int, int, int, int]:
    return (
        metadata.st_dev,
        metadata.st_ino,
        metadata.st_mode,
        metadata.st_size,
        metadata.st_mtime_ns,
        metadata.st_ctime_ns,
    )


def _stable_read(
    root: Path, rel: str, *, max_bytes: int | None = None
) -> tuple[bytes, tuple[int, int, int, int, int, int]]:
    parts = PurePosixPath(rel).parts
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    directory = getattr(os, "O_DIRECTORY", 0)
    noatime = getattr(os, "O_NOATIME", 0)
    if (
        not nofollow
        or not directory
        or not noatime
        or os.open not in os.supports_dir_fd
    ):
        raise _fail("NOFOLLOW_UNAVAILABLE")
    descriptors: list[int] = []
    edges: list[tuple[int, str, int]] = []
    try:
        root_fd = os.open(root, os.O_RDONLY | directory | nofollow | noatime)
        descriptors.append(root_fd)
        parent_fd = root_fd
        for part in parts[:-1]:
            child_fd = os.open(
                part,
                os.O_RDONLY | directory | nofollow | noatime,
                dir_fd=parent_fd,
            )
            descriptors.append(child_fd)
            child_stat = os.fstat(child_fd)
            if not stat.S_ISDIR(child_stat.st_mode):
                raise _fail("INPUT_NOT_REGULAR")
            edges.append((parent_fd, part, child_fd))
            parent_fd = child_fd
        file_fd = os.open(
            parts[-1],
            os.O_RDONLY | nofollow | noatime | getattr(os, "O_NONBLOCK", 0),
            dir_fd=parent_fd,
        )
        descriptors.append(file_fd)
        before = os.fstat(file_fd)
        if not stat.S_ISREG(before.st_mode):
            raise _fail("INPUT_NOT_REGULAR")
        if max_bytes is not None and before.st_size > max_bytes:
            raise _fail("INPUT_TOO_LARGE")
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = os.read(file_fd, 1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if max_bytes is not None and total > max_bytes:
                raise _fail("INPUT_TOO_LARGE")
            chunks.append(chunk)
        payload = b"".join(chunks)
        after = os.fstat(file_fd)
        linked = os.stat(parts[-1], dir_fd=parent_fd, follow_symlinks=False)
        if (
            not stat.S_ISREG(linked.st_mode)
            or _fingerprint(before) != _fingerprint(after)
            or _fingerprint(after) != _fingerprint(linked)
            or len(payload) != after.st_size
        ):
            raise _fail("INPUT_CHANGED")
        for ancestor_fd, part, child_fd in reversed(edges):
            opened = os.fstat(child_fd)
            current = os.stat(part, dir_fd=ancestor_fd, follow_symlinks=False)
            if (
                not stat.S_ISDIR(current.st_mode)
                or (opened.st_dev, opened.st_ino)
                != (current.st_dev, current.st_ino)
            ):
                raise _fail("INPUT_CHANGED")
        current_root = root.stat()
        opened_root = os.fstat(root_fd)
        if (opened_root.st_dev, opened_root.st_ino) != (
            current_root.st_dev,
            current_root.st_ino,
        ):
            raise _fail("INPUT_CHANGED")
        return payload, _fingerprint(after)
    except ClosePackError:
        raise
    except (FileNotFoundError, NotADirectoryError) as exc:
        raise _fail("INPUT_MISSING") from exc
    except OSError as exc:
        raise _fail("INPUT_ALIAS_OR_UNAVAILABLE") from exc
    finally:
        for descriptor in reversed(descriptors):
            os.close(descriptor)


def _stable_symlink_read(root: Path, rel: str) -> bytes:
    """Read exact symlink bytes under the sole approved atime exemption.

    ``readlink`` has no no-atime flag.  The kernel may therefore advance only
    the tracked symlink inode's atime.  This function never attempts to restore
    that timestamp and rejects every content, identity, mtime, or ctime change.
    """

    parts = PurePosixPath(rel).parts
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    directory = getattr(os, "O_DIRECTORY", 0)
    noatime = getattr(os, "O_NOATIME", 0)
    if (
        not nofollow
        or not directory
        or not noatime
        or os.readlink not in os.supports_dir_fd
    ):
        raise _fail("NOFOLLOW_UNAVAILABLE")
    descriptors: list[int] = []
    edges: list[tuple[int, str, int]] = []
    try:
        root_fd = os.open(root, os.O_RDONLY | directory | nofollow | noatime)
        descriptors.append(root_fd)
        parent_fd = root_fd
        for part in parts[:-1]:
            child_fd = os.open(
                part,
                os.O_RDONLY | directory | nofollow | noatime,
                dir_fd=parent_fd,
            )
            descriptors.append(child_fd)
            child_stat = os.fstat(child_fd)
            if not stat.S_ISDIR(child_stat.st_mode):
                raise _fail("SYMLINK_PATH_INVALID")
            edges.append((parent_fd, part, child_fd))
            parent_fd = child_fd
        before = os.stat(parts[-1], dir_fd=parent_fd, follow_symlinks=False)
        if not stat.S_ISLNK(before.st_mode):
            raise _fail("SYMLINK_PATH_INVALID")
        target = os.readlink(parts[-1], dir_fd=parent_fd)
        after = os.stat(parts[-1], dir_fd=parent_fd, follow_symlinks=False)
        if (
            not stat.S_ISLNK(after.st_mode)
            or _fingerprint(before) != _fingerprint(after)
        ):
            raise _fail("SYMLINK_CHANGED")
        for ancestor_fd, part, child_fd in reversed(edges):
            opened = os.fstat(child_fd)
            current = os.stat(part, dir_fd=ancestor_fd, follow_symlinks=False)
            if (
                not stat.S_ISDIR(current.st_mode)
                or (opened.st_dev, opened.st_ino)
                != (current.st_dev, current.st_ino)
            ):
                raise _fail("SYMLINK_CHANGED")
        current_root = root.stat()
        opened_root = os.fstat(root_fd)
        if (opened_root.st_dev, opened_root.st_ino) != (
            current_root.st_dev,
            current_root.st_ino,
        ):
            raise _fail("SYMLINK_CHANGED")
        return os.fsencode(target)
    except ClosePackError:
        raise
    except (FileNotFoundError, NotADirectoryError) as exc:
        raise _fail("SYMLINK_MISSING") from exc
    except OSError as exc:
        raise _fail("SYMLINK_READ_UNAVAILABLE") from exc
    finally:
        for descriptor in reversed(descriptors):
            os.close(descriptor)


def _stable_directory_names(
    root: Path, rel: str, *, missing_ok: bool = False
) -> tuple[str, ...]:
    parts = PurePosixPath(rel).parts
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    directory = getattr(os, "O_DIRECTORY", 0)
    noatime = getattr(os, "O_NOATIME", 0)
    if not nofollow or not directory or not noatime:
        raise _fail("NOFOLLOW_UNAVAILABLE")
    descriptors: list[int] = []
    edges: list[tuple[int, str, int]] = []
    try:
        root_fd = os.open(root, os.O_RDONLY | directory | nofollow | noatime)
        descriptors.append(root_fd)
        parent_fd = root_fd
        for part in parts:
            child_fd = os.open(
                part,
                os.O_RDONLY | directory | nofollow | noatime,
                dir_fd=parent_fd,
            )
            descriptors.append(child_fd)
            child_stat = os.fstat(child_fd)
            if not stat.S_ISDIR(child_stat.st_mode):
                raise _fail("GIT_OBJECT_STORE_INVALID")
            edges.append((parent_fd, part, child_fd))
            parent_fd = child_fd
        names = tuple(sorted(os.listdir(parent_fd)))
        for ancestor_fd, part, child_fd in reversed(edges):
            opened = os.fstat(child_fd)
            current = os.stat(part, dir_fd=ancestor_fd, follow_symlinks=False)
            if (
                not stat.S_ISDIR(current.st_mode)
                or (opened.st_dev, opened.st_ino)
                != (current.st_dev, current.st_ino)
            ):
                raise _fail("GIT_OBJECT_STORE_CHANGED")
        current_root = root.stat()
        opened_root = os.fstat(root_fd)
        if (opened_root.st_dev, opened_root.st_ino) != (
            current_root.st_dev,
            current_root.st_ino,
        ):
            raise _fail("GIT_OBJECT_STORE_CHANGED")
        return names
    except FileNotFoundError as exc:
        if missing_ok:
            return ()
        raise _fail("GIT_OBJECT_STORE_UNAVAILABLE") from exc
    except ClosePackError:
        raise
    except OSError as exc:
        raise _fail("GIT_OBJECT_STORE_UNAVAILABLE") from exc
    finally:
        for descriptor in reversed(descriptors):
            os.close(descriptor)


def _object_algorithm(object_id: str) -> str:
    if len(object_id) == 40 and SHA_RE.fullmatch(object_id) is not None:
        return "sha1"
    if len(object_id) == 64 and SHA_RE.fullmatch(object_id) is not None:
        return "sha256"
    raise _fail("GIT_OBJECT_ID_INVALID")


def _hash_git_object(object_type: str, payload: bytes, algorithm: str) -> str:
    try:
        digest = hashlib.new(algorithm)
    except ValueError as exc:
        raise _fail("GIT_OBJECT_FORMAT_UNSUPPORTED") from exc
    digest.update(f"{object_type} {len(payload)}\0".encode("ascii"))
    digest.update(payload)
    return digest.hexdigest()


def _parse_git_object(raw: bytes, object_id: str) -> GitObject:
    algorithm = _object_algorithm(object_id)
    if hashlib.new(algorithm, raw).hexdigest() != object_id:
        raise _fail("GIT_OBJECT_INVALID")
    try:
        header, payload = raw.split(b"\0", 1)
        object_type_bytes, size_bytes = header.split(b" ", 1)
        object_type = object_type_bytes.decode("ascii")
        size = int(size_bytes.decode("ascii"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise _fail("GIT_OBJECT_INVALID") from exc
    if (
        object_type not in {"blob", "commit", "tag", "tree"}
        or size != len(payload)
        or header != f"{object_type} {len(payload)}".encode("ascii")
    ):
        raise _fail("GIT_OBJECT_INVALID")
    return GitObject(object_type, payload)


def _decode_delta_integer(payload: bytes, offset: int) -> tuple[int, int]:
    value = 0
    shift = 0
    while True:
        if offset >= len(payload) or shift > 63:
            raise _fail("GIT_PACK_INVALID")
        byte = payload[offset]
        offset += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, offset
        shift += 7


def _apply_git_delta(base: bytes, delta: bytes) -> bytes:
    base_size, offset = _decode_delta_integer(delta, 0)
    result_size, offset = _decode_delta_integer(delta, offset)
    if (
        base_size != len(base)
        or base_size > MAX_GIT_OBJECT_BYTES
        or result_size > MAX_GIT_OBJECT_BYTES
    ):
        raise _fail("GIT_PACK_INVALID")
    result = bytearray()
    while offset < len(delta):
        opcode = delta[offset]
        offset += 1
        if opcode & 0x80:
            copy_offset = 0
            copy_size = 0
            for bit, shift in ((0x01, 0), (0x02, 8), (0x04, 16), (0x08, 24)):
                if opcode & bit:
                    if offset >= len(delta):
                        raise _fail("GIT_PACK_INVALID")
                    copy_offset |= delta[offset] << shift
                    offset += 1
            for bit, shift in ((0x10, 0), (0x20, 8), (0x40, 16)):
                if opcode & bit:
                    if offset >= len(delta):
                        raise _fail("GIT_PACK_INVALID")
                    copy_size |= delta[offset] << shift
                    offset += 1
            if copy_size == 0:
                copy_size = 0x10000
            end = copy_offset + copy_size
            if end > len(base):
                raise _fail("GIT_PACK_INVALID")
            result.extend(base[copy_offset:end])
        elif opcode:
            end = offset + opcode
            if end > len(delta):
                raise _fail("GIT_PACK_INVALID")
            result.extend(delta[offset:end])
            offset = end
        else:
            raise _fail("GIT_PACK_INVALID")
        if len(result) > result_size:
            raise _fail("GIT_PACK_INVALID")
    if len(result) != result_size:
        raise _fail("GIT_PACK_INVALID")
    return bytes(result)


class _GitObjectStore:
    def __init__(self, context: GitContext) -> None:
        self.context = context
        self.algorithm: str | None = None
        self.objects: dict[str, GitObject] = {}
        self.pack_objects: dict[tuple[str, int], GitObject] = {}
        self.packs: tuple[GitPack, ...] | None = None
        _verify_git_context(context)
        for rel in ("objects/info/alternates", "objects/info/http-alternates"):
            try:
                metadata = (context.common_dir / rel).lstat()
            except FileNotFoundError:
                continue
            except OSError as exc:
                raise _fail("GIT_OBJECT_STORE_UNAVAILABLE") from exc
            if stat.S_ISREG(metadata.st_mode) or stat.S_ISLNK(metadata.st_mode):
                raise _fail("GIT_OBJECT_STORE_EXTERNAL")
            raise _fail("GIT_OBJECT_STORE_INVALID")

    def read(self, object_id: str, stack: tuple[str, ...] = ()) -> GitObject:
        object_id = object_id.lower()
        algorithm = _object_algorithm(object_id)
        if self.algorithm is None:
            self.algorithm = algorithm
        elif algorithm != self.algorithm:
            raise _fail("GIT_OBJECT_FORMAT_MISMATCH")
        if object_id in stack or len(stack) >= 64:
            raise _fail("GIT_OBJECT_CYCLE")
        cached = self.objects.get(object_id)
        if cached is not None:
            return cached
        loose = self._read_loose(object_id)
        if loose is not None:
            self.objects[object_id] = loose
            return loose
        for pack in self._load_packs(algorithm):
            offset = pack.object_offsets.get(object_id)
            if offset is None:
                continue
            value = self._read_pack_entry(pack, offset, (*stack, object_id))
            if _hash_git_object(
                value.object_type,
                value.payload,
                algorithm,
            ) != object_id:
                raise _fail("GIT_OBJECT_INVALID")
            self.objects[object_id] = value
            return value
        raise _fail("GIT_OBJECT_MISSING")

    def _read_loose(self, object_id: str) -> GitObject | None:
        rel = f"objects/{object_id[:2]}/{object_id[2:]}"
        try:
            compressed, _ = _stable_read(
                self.context.common_dir,
                rel,
                max_bytes=MAX_GIT_OBJECT_BYTES,
            )
        except ClosePackError as exc:
            if str(exc) == "INPUT_MISSING":
                return None
            raise _fail("GIT_OBJECT_STORE_UNAVAILABLE") from exc
        try:
            inflater = zlib.decompressobj()
            raw = inflater.decompress(compressed, MAX_GIT_OBJECT_BYTES + 1)
        except zlib.error as exc:
            raise _fail("GIT_OBJECT_INVALID") from exc
        if (
            len(raw) > MAX_GIT_OBJECT_BYTES
            or not inflater.eof
            or inflater.unused_data
            or inflater.unconsumed_tail
        ):
            raise _fail("GIT_OBJECT_INVALID")
        raw += inflater.flush()
        return _parse_git_object(raw, object_id)

    def _load_packs(self, algorithm: str) -> tuple[GitPack, ...]:
        if self.packs is not None:
            return self.packs
        names = _stable_directory_names(
            self.context.common_dir, "objects/pack", missing_ok=True
        )
        digest_size = hashlib.new(algorithm).digest_size
        packs: list[GitPack] = []
        cumulative_bytes = 0
        cumulative_objects = 0
        for name in names:
            match = re.fullmatch(r"pack-([0-9a-f]{40}|[0-9a-f]{64})\.idx", name)
            if match is None or len(match.group(1)) != digest_size * 2:
                continue
            pack_name = name[:-4] + ".pack"
            if pack_name not in names:
                raise _fail("GIT_PACK_INVALID")
            if len(packs) >= MAX_GIT_PACK_COUNT:
                raise _fail("GIT_PACK_STORE_TOO_LARGE")
            try:
                index_size = (self.context.common_dir / "objects/pack" / name).lstat()
                pack_size = (
                    self.context.common_dir / "objects/pack" / pack_name
                ).lstat()
            except OSError as exc:
                raise _fail("GIT_PACK_UNAVAILABLE") from exc
            if (
                not stat.S_ISREG(index_size.st_mode)
                or stat.S_ISLNK(index_size.st_mode)
                or not stat.S_ISREG(pack_size.st_mode)
                or stat.S_ISLNK(pack_size.st_mode)
                or cumulative_bytes + index_size.st_size + pack_size.st_size
                > MAX_GIT_PACK_BYTES
            ):
                raise _fail("GIT_PACK_STORE_TOO_LARGE")
            try:
                index_payload, _ = _stable_read(
                    self.context.common_dir,
                    f"objects/pack/{name}",
                    max_bytes=MAX_GIT_PACK_BYTES,
                )
                pack_payload, _ = _stable_read(
                    self.context.common_dir,
                    f"objects/pack/{pack_name}",
                    max_bytes=MAX_GIT_PACK_BYTES,
                )
            except ClosePackError as exc:
                raise _fail("GIT_PACK_UNAVAILABLE") from exc
            offsets, entry_crcs = self._parse_pack_index(index_payload, algorithm)
            cumulative_bytes += len(index_payload) + len(pack_payload)
            cumulative_objects += len(offsets)
            if (
                len(pack_payload) < 12 + digest_size
                or pack_payload[:4] != b"PACK"
                or int.from_bytes(pack_payload[4:8], "big") not in {2, 3}
                or int.from_bytes(pack_payload[8:12], "big") != len(offsets)
                or len(offsets) > MAX_GIT_PACK_OBJECTS
                or cumulative_bytes > MAX_GIT_PACK_BYTES
                or cumulative_objects > MAX_GIT_PACK_OBJECTS
                or (offsets and min(offsets.values()) != 12)
                or any(
                    offset >= len(pack_payload) - digest_size
                    for offset in offsets.values()
                )
            ):
                raise _fail("GIT_PACK_INVALID")
            ordered_offsets = sorted(offsets.values())
            entry_ends = {
                offset: (
                    ordered_offsets[index + 1]
                    if index + 1 < len(ordered_offsets)
                    else len(pack_payload) - digest_size
                )
                for index, offset in enumerate(ordered_offsets)
            }
            pack_checksum = index_payload[-2 * digest_size : -digest_size]
            if (
                pack_payload[-digest_size:] != pack_checksum
                or hashlib.new(algorithm, pack_payload[:-digest_size]).digest()
                != pack_checksum
            ):
                raise _fail("GIT_PACK_INVALID")
            packs.append(
                GitPack(
                    pack_name,
                    pack_payload,
                    offsets,
                    {offset: oid for oid, offset in offsets.items()},
                    entry_crcs,
                    entry_ends,
                )
            )
        self.packs = tuple(packs)
        return self.packs

    @staticmethod
    def _parse_pack_index(
        payload: bytes, algorithm: str
    ) -> tuple[dict[str, int], dict[int, int]]:
        digest_size = hashlib.new(algorithm).digest_size
        fanout_end = 8 + 256 * 4
        if (
            len(payload) < fanout_end + 2 * digest_size
            or payload[:4] != b"\xfftOc"
            or int.from_bytes(payload[4:8], "big") != 2
            or hashlib.new(algorithm, payload[:-digest_size]).digest()
            != payload[-digest_size:]
        ):
            raise _fail("GIT_PACK_INDEX_INVALID")
        fanout = [
            int.from_bytes(payload[offset : offset + 4], "big")
            for offset in range(8, fanout_end, 4)
        ]
        if any(left > right for left, right in zip(fanout, fanout[1:])):
            raise _fail("GIT_PACK_INDEX_INVALID")
        count = fanout[-1]
        if count > MAX_GIT_PACK_OBJECTS:
            raise _fail("GIT_PACK_INDEX_INVALID")
        object_ids_start = fanout_end
        crc_start = object_ids_start + count * digest_size
        offsets_start = crc_start + count * 4
        large_start = offsets_start + count * 4
        if large_start + 2 * digest_size > len(payload):
            raise _fail("GIT_PACK_INDEX_INVALID")
        offset_words = [
            int.from_bytes(payload[position : position + 4], "big")
            for position in range(offsets_start, large_start, 4)
        ]
        large_count = sum(bool(word & 0x80000000) for word in offset_words)
        if large_start + large_count * 8 + 2 * digest_size != len(payload):
            raise _fail("GIT_PACK_INDEX_INVALID")
        large_offsets = [
            int.from_bytes(payload[position : position + 8], "big")
            for position in range(large_start, large_start + large_count * 8, 8)
        ]
        result: dict[str, int] = {}
        crc_values = [
            int.from_bytes(payload[position : position + 4], "big")
            for position in range(crc_start, offsets_start, 4)
        ]
        large_indices = [
            word & 0x7FFFFFFF for word in offset_words if word & 0x80000000
        ]
        if sorted(large_indices) != list(range(large_count)):
            raise _fail("GIT_PACK_INDEX_INVALID")
        previous = ""
        bucket_counts = [0] * 256
        offset_crcs: dict[int, int] = {}
        for index, word in enumerate(offset_words):
            oid_start = object_ids_start + index * digest_size
            object_id = payload[oid_start : oid_start + digest_size].hex()
            if object_id <= previous:
                raise _fail("GIT_PACK_INDEX_INVALID")
            previous = object_id
            bucket_counts[int(object_id[:2], 16)] += 1
            if word & 0x80000000:
                large_index = word & 0x7FFFFFFF
                if large_index >= len(large_offsets):
                    raise _fail("GIT_PACK_INDEX_INVALID")
                offset = large_offsets[large_index]
            else:
                offset = word
            if offset < 12 or object_id in result or offset in offset_crcs:
                raise _fail("GIT_PACK_INDEX_INVALID")
            result[object_id] = offset
            offset_crcs[offset] = crc_values[index]
        running = 0
        expected_fanout: list[int] = []
        for value in bucket_counts:
            running += value
            expected_fanout.append(running)
        if fanout != expected_fanout:
            raise _fail("GIT_PACK_INDEX_INVALID")
        return result, offset_crcs

    def _read_pack_entry(
        self, pack: GitPack, entry_offset: int, stack: tuple[str, ...]
    ) -> GitObject:
        cache_key = (pack.name, entry_offset)
        cached = self.pack_objects.get(cache_key)
        if cached is not None:
            return cached
        if len(stack) >= 64:
            raise _fail("GIT_OBJECT_CYCLE")
        algorithm = _object_algorithm(next(iter(pack.object_offsets)))
        digest_size = hashlib.new(algorithm).digest_size
        limit = len(pack.payload) - digest_size
        if entry_offset < 12 or entry_offset >= limit:
            raise _fail("GIT_PACK_INVALID")
        position = entry_offset
        first = pack.payload[position]
        position += 1
        object_type_id = (first >> 4) & 0x07
        declared_size = first & 0x0F
        shift = 4
        current = first
        while current & 0x80:
            if position >= limit or shift > 63:
                raise _fail("GIT_PACK_INVALID")
            current = pack.payload[position]
            position += 1
            declared_size |= (current & 0x7F) << shift
            shift += 7
        if declared_size > MAX_GIT_OBJECT_BYTES:
            raise _fail("GIT_PACK_INVALID")

        base_offset: int | None = None
        base_object_id: str | None = None
        if object_type_id == 6:
            if position >= limit:
                raise _fail("GIT_PACK_INVALID")
            current = pack.payload[position]
            position += 1
            distance = current & 0x7F
            distance_bytes = 1
            while current & 0x80:
                if position >= limit or distance_bytes >= 10:
                    raise _fail("GIT_PACK_INVALID")
                current = pack.payload[position]
                position += 1
                distance_bytes += 1
                distance = ((distance + 1) << 7) | (current & 0x7F)
                if distance > entry_offset - 12:
                    raise _fail("GIT_PACK_INVALID")
            base_offset = entry_offset - distance
            if base_offset < 12 or base_offset not in pack.offset_objects:
                raise _fail("GIT_PACK_INVALID")
        elif object_type_id == 7:
            if position + digest_size > limit:
                raise _fail("GIT_PACK_INVALID")
            base_object_id = pack.payload[position : position + digest_size].hex()
            position += digest_size

        expected_end = pack.entry_ends.get(entry_offset)
        if expected_end is None or not position < expected_end <= limit:
            raise _fail("GIT_PACK_INVALID")
        try:
            inflater = zlib.decompressobj()
            compressed = memoryview(pack.payload)[position:expected_end]
            inflated = inflater.decompress(compressed, MAX_GIT_OBJECT_BYTES + 1)
        except zlib.error as exc:
            raise _fail("GIT_PACK_INVALID") from exc
        if (
            len(inflated) > MAX_GIT_OBJECT_BYTES
            or not inflater.eof
            or inflater.unconsumed_tail
            or inflater.unused_data
            or len(inflated) != declared_size
        ):
            raise _fail("GIT_PACK_INVALID")
        inflated += inflater.flush()
        if (
            zlib.crc32(memoryview(pack.payload)[entry_offset:expected_end])
            != pack.entry_crcs.get(entry_offset)
        ):
            raise _fail("GIT_PACK_INVALID")

        object_types = {1: "commit", 2: "tree", 3: "blob", 4: "tag"}
        if object_type_id in object_types:
            value = GitObject(object_types[object_type_id], inflated)
        elif base_offset is not None:
            base = self._read_pack_entry(pack, base_offset, (*stack, str(entry_offset)))
            value = GitObject(base.object_type, _apply_git_delta(base.payload, inflated))
        elif base_object_id is not None:
            base_entry_offset = pack.object_offsets.get(base_object_id)
            if base_entry_offset is None:
                raise _fail("GIT_PACK_THIN")
            base = self._read_pack_entry(
                pack, base_entry_offset, (*stack, str(entry_offset))
            )
            value = GitObject(base.object_type, _apply_git_delta(base.payload, inflated))
        else:
            raise _fail("GIT_PACK_INVALID")

        expected = pack.offset_objects.get(entry_offset)
        if expected is not None and _hash_git_object(
            value.object_type, value.payload, algorithm
        ) != expected:
            raise _fail("GIT_OBJECT_INVALID")
        self.pack_objects[cache_key] = value
        return value


def _read_optional_repository_file(root: Path, rel: str) -> bytes | None:
    try:
        payload, _ = _stable_read(root, rel, max_bytes=16 * 1024 * 1024)
        return payload
    except ClosePackError as exc:
        if str(exc) == "INPUT_MISSING":
            return None
        raise _fail("GIT_CONTROL_STATE_UNAVAILABLE") from exc


def _is_per_worktree_ref(ref: str) -> bool:
    return ref.startswith(("refs/bisect/", "refs/rewritten/", "refs/worktree/"))


def _canonical_git_ref(raw: str) -> str:
    try:
        encoded = raw.encode("ascii")
    except UnicodeEncodeError as exc:
        raise _fail("GIT_HEAD_UNAVAILABLE") from exc
    forbidden = b" ~^:?*[\\"
    components = raw.split("/")
    if (
        not raw.startswith("refs/")
        or raw == "@"
        or raw.endswith(("/", "."))
        or b"@{" in encoded
        or b".." in encoded
        or any(byte < 0x20 or byte == 0x7F or byte in forbidden for byte in encoded)
        or any(
            not component
            or component.startswith(".")
            or component.endswith(".lock")
            for component in components
        )
    ):
        raise _fail("GIT_HEAD_UNAVAILABLE")
    return raw


def _packed_ref_oid(context: GitContext, ref: str) -> str:
    packed = _read_optional_repository_file(context.common_dir, "packed-refs")
    if packed is None:
        raise _fail("GIT_HEAD_UNAVAILABLE")
    matches: list[str] = []
    seen_refs: set[str] = set()
    expected_algorithm: str | None = None
    previous_ref: str | None = None
    previous_entry_ref: str | None = None
    previous_was_peeled = False
    advertised_sorted = False
    try:
        for line_number, line in enumerate(packed.decode("ascii").splitlines()):
            if not line:
                continue
            if line.startswith("#"):
                if line_number == 0 and line.startswith("# pack-refs with:"):
                    features = set(line.partition(":")[2].split())
                    if features - {"peeled", "fully-peeled", "sorted"}:
                        raise _fail("GIT_HEAD_UNAVAILABLE")
                    advertised_sorted = "sorted" in features
                continue
            if line.startswith("^"):
                peeled = line[1:].lower()
                algorithm = _object_algorithm(peeled)
                if (
                    previous_entry_ref is None
                    or previous_was_peeled
                    or (expected_algorithm is not None and algorithm != expected_algorithm)
                ):
                    raise _fail("GIT_HEAD_UNAVAILABLE")
                expected_algorithm = algorithm
                previous_was_peeled = True
                continue
            object_id, packed_ref = line.split(" ", 1)
            packed_ref = _canonical_git_ref(packed_ref)
            object_id = object_id.lower()
            algorithm = _object_algorithm(object_id)
            if (
                packed_ref in seen_refs
                or _is_per_worktree_ref(packed_ref)
                or (expected_algorithm is not None and algorithm != expected_algorithm)
                or (
                    advertised_sorted
                    and previous_ref is not None
                    and packed_ref.encode("ascii") <= previous_ref.encode("ascii")
                )
            ):
                raise _fail("GIT_HEAD_UNAVAILABLE")
            expected_algorithm = algorithm
            seen_refs.add(packed_ref)
            previous_ref = packed_ref
            previous_entry_ref = packed_ref
            previous_was_peeled = False
            if packed_ref == ref:
                matches.append(object_id)
    except (ClosePackError, UnicodeDecodeError, ValueError) as exc:
        raise _fail("GIT_HEAD_UNAVAILABLE") from exc
    if len(matches) != 1:
        raise _fail("GIT_HEAD_UNAVAILABLE")
    return matches[0]


def _resolve_head_oid(
    context: GitContext, observed_paths: set[Path] | None = None
) -> str:
    try:
        payload, _ = _stable_absolute_read(
            context.git_dir / "HEAD", max_bytes=1024 * 1024
        )
        lines = payload.decode("ascii").splitlines()
    except (ClosePackError, UnicodeDecodeError) as exc:
        raise _fail("GIT_HEAD_UNAVAILABLE") from exc
    if len(lines) != 1 or not lines[0]:
        raise _fail("GIT_HEAD_UNAVAILABLE")
    value = lines[0]
    seen: set[str] = set()
    for _ in range(MAX_GIT_REFERENCE_DEPTH):
        if not value.startswith("ref: "):
            break
        ref = _canonical_git_ref(value[5:])
        if ref in seen:
            raise _fail("GIT_HEAD_UNAVAILABLE")
        seen.add(ref)
        per_worktree = _is_per_worktree_ref(ref)
        ref_root = context.git_dir if per_worktree else context.common_dir
        if observed_paths is not None:
            observed_paths.add(ref_root / ref)
        loose = _read_optional_repository_file(ref_root, ref)
        if loose is not None:
            try:
                ref_lines = loose.decode("ascii").splitlines()
            except UnicodeDecodeError as exc:
                raise _fail("GIT_HEAD_UNAVAILABLE") from exc
            if len(ref_lines) != 1:
                raise _fail("GIT_HEAD_UNAVAILABLE")
            value = ref_lines[0]
        else:
            if per_worktree:
                raise _fail("GIT_HEAD_UNAVAILABLE")
            if observed_paths is not None:
                observed_paths.add(context.common_dir / "packed-refs")
            value = _packed_ref_oid(context, ref)
    else:
        raise _fail("GIT_HEAD_UNAVAILABLE")
    value = value.lower()
    _object_algorithm(value)
    return value


def _validate_repository_config(context: GitContext, algorithm: str) -> None:
    try:
        payload, _ = _stable_absolute_read(
            context.common_dir / "config", max_bytes=16 * 1024 * 1024
        )
        if any(byte < 0x20 and byte not in {0x09, 0x0A} for byte in payload) or any(
            byte == 0x7F for byte in payload
        ):
            raise _fail("GIT_CONFIG_UNSUPPORTED")
        text = payload.decode("utf-8")
    except (ClosePackError, UnicodeDecodeError) as exc:
        raise _fail("GIT_CONFIG_INVALID") from exc
    section = ""
    repository_format: str | None = None
    extensions: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(("#", ";")):
            continue
        if line.endswith("\\"):
            raise _fail("GIT_CONFIG_UNSUPPORTED")
        if line.startswith("["):
            if not line.endswith("]"):
                raise _fail("GIT_CONFIG_INVALID")
            declaration = line[1:-1].strip()
            if "\\" in declaration:
                raise _fail("GIT_CONFIG_UNSUPPORTED")
            match = re.fullmatch(
                r'([A-Za-z0-9.-]+)(?:\s+"([^"\\]*)")?', declaration
            )
            if match is None:
                raise _fail("GIT_CONFIG_UNSUPPORTED")
            section = match.group(1).casefold()
            subsection = match.group(2)
            if section in {"include", "includeif"}:
                raise _fail("GIT_CONFIG_EXTERNAL_INCLUDE")
            if section.startswith(("extensions.", "core.")) or (
                section in {"extensions", "core"} and subsection is not None
            ):
                raise _fail("GIT_CONFIG_UNSUPPORTED")
            continue
        match = re.fullmatch(r"([A-Za-z][A-Za-z0-9-]*)(?:\s*=\s*(.*))?", line)
        if match is None or not section:
            raise _fail("GIT_CONFIG_INVALID")
        key = match.group(1).casefold()
        value = (match.group(2) if match.group(2) is not None else "true").strip()
        if any(character in value for character in ('"', "'", "\\", "#", ";")):
            raise _fail("GIT_CONFIG_UNSUPPORTED")
        if section == "core" and key == "repositoryformatversion":
            if repository_format is not None:
                raise _fail("GIT_CONFIG_INVALID")
            repository_format = value
        elif section == "core" and key == "bare" and value.casefold() not in {
            "false",
            "no",
            "off",
            "0",
        }:
            raise _fail("GIT_CONFIG_INVALID")
        elif section == "core" and key == "worktree":
            raise _fail("GIT_CONFIG_EXTERNAL_WORKTREE")
        elif section == "extensions":
            if key in extensions:
                raise _fail("GIT_CONFIG_INVALID")
            extensions[key] = value.casefold()
    if repository_format not in {"0", "1"}:
        raise _fail("GIT_CONFIG_UNSUPPORTED")
    if set(extensions) - {"objectformat"}:
        raise _fail("GIT_CONFIG_UNSUPPORTED")
    configured_algorithm = extensions.get("objectformat", "sha1")
    if configured_algorithm not in {"sha1", "sha256"}:
        raise _fail("GIT_CONFIG_UNSUPPORTED")
    if repository_format == "0" and extensions:
        raise _fail("GIT_CONFIG_UNSUPPORTED")
    if configured_algorithm != algorithm:
        raise _fail("GIT_OBJECT_FORMAT_MISMATCH")


def _peel_head_commit(store: _GitObjectStore, object_id: str) -> str:
    seen: set[str] = set()
    expected_type: str | None = None
    for _ in range(MAX_GIT_REFERENCE_DEPTH):
        if object_id in seen:
            raise _fail("GIT_HEAD_UNAVAILABLE")
        seen.add(object_id)
        value = store.read(object_id)
        if expected_type is not None and value.object_type != expected_type:
            raise _fail("GIT_HEAD_UNAVAILABLE")
        if value.object_type == "commit":
            return object_id
        if value.object_type != "tag":
            raise _fail("GIT_HEAD_UNAVAILABLE")
        header, separator, _message = value.payload.partition(b"\n\n")
        header_lines = header.split(b"\n")
        try:
            object_prefix, target = header_lines[0].split(b" ", 1)
            type_prefix, tagged_type = header_lines[1].split(b" ", 1)
            tag_prefix, tag_name = header_lines[2].split(b" ", 1)
            object_id = target.decode("ascii").lower()
            expected_type = tagged_type.decode("ascii")
        except (IndexError, UnicodeDecodeError, ValueError) as exc:
            raise _fail("GIT_HEAD_UNAVAILABLE") from exc
        if (
            not separator
            or object_prefix != b"object"
            or type_prefix != b"type"
            or tag_prefix != b"tag"
            or expected_type not in {"commit", "tag"}
            or not tag_name
            or any(not line for line in header_lines[:3])
        ):
            raise _fail("GIT_HEAD_UNAVAILABLE")
        if (
            store.algorithm is not None
            and _object_algorithm(object_id) != store.algorithm
        ):
            raise _fail("GIT_OBJECT_FORMAT_MISMATCH")
    raise _fail("GIT_HEAD_UNAVAILABLE")


def _git_blob_payload(
    context: GitContext, object_id: str, store: _GitObjectStore | None = None
) -> bytes:
    reader = store or _GitObjectStore(context)
    value = reader.read(object_id)
    if value.object_type != "blob":
        raise _fail("GIT_OBJECT_TYPE_INVALID")
    return value.payload


def _tree_entries_from_store(
    context: GitContext, store: _GitObjectStore
) -> dict[str, GitTreeEntry]:
    return _tree_entries_at(store, _head(context, store))


def _commit_tree_id(store: _GitObjectStore, commit_id: str) -> str:
    commit = store.read(commit_id)
    if commit.object_type != "commit":
        raise _fail("GIT_HEAD_UNAVAILABLE")
    first_line = commit.payload.split(b"\n", 1)[0]
    try:
        prefix, tree_id_bytes = first_line.split(b" ", 1)
        tree_id = tree_id_bytes.decode("ascii")
    except (UnicodeDecodeError, ValueError) as exc:
        raise _fail("GIT_TREE_INVALID") from exc
    if prefix != b"tree" or len(tree_id) != len(commit_id):
        raise _fail("GIT_TREE_INVALID")
    return tree_id


def _tree_object_entries(
    store: _GitObjectStore, object_id: str, parsed_entries: list[int]
) -> Iterator[tuple[str, str, str]]:
    """Yield one tree object's entries as (name, mode, child id), validating each in order.

    `parsed_entries` is the caller's running entry count, shared across every tree it reads.
    """
    value = store.read(object_id)
    if value.object_type != "tree":
        raise _fail("GIT_TREE_INVALID")
    offset = 0
    digest_size = hashlib.new(_object_algorithm(object_id)).digest_size
    names: set[bytes] = set()
    previous_sort_key: bytes | None = None
    while offset < len(value.payload):
        parsed_entries[0] += 1
        if parsed_entries[0] > MAX_GIT_TREE_ENTRIES:
            raise _fail("GIT_TREE_INVALID")
        separator = value.payload.find(b" ", offset)
        terminator = value.payload.find(b"\0", separator + 1)
        if separator < 0 or terminator < 0 or terminator + 1 + digest_size > len(
            value.payload
        ):
            raise _fail("GIT_TREE_INVALID")
        try:
            mode = value.payload[offset:separator].decode("ascii")
            name_bytes = value.payload[separator + 1 : terminator]
            name = os.fsdecode(name_bytes)
        except UnicodeDecodeError as exc:
            raise _fail("GIT_TREE_INVALID") from exc
        child_id = value.payload[
            terminator + 1 : terminator + 1 + digest_size
        ].hex()
        offset = terminator + 1 + digest_size
        if (
            not name
            or "/" in name
            or name in {".", ".."}
            or name_bytes in names
        ):
            raise _fail("GIT_TREE_INVALID")
        names.add(name_bytes)
        is_tree = mode == "40000"
        sort_key = name_bytes + (b"/" if is_tree else b"\0")
        if previous_sort_key is not None and sort_key <= previous_sort_key:
            raise _fail("GIT_TREE_INVALID")
        previous_sort_key = sort_key
        yield name, mode, child_id


def _leaf_object_type(mode: str) -> str:
    if mode in {"100644", "100755", "120000"}:
        return "blob"
    if mode == "160000":
        return "commit"
    raise _fail("GIT_TREE_INVALID")


def _tree_entries_at(store: _GitObjectStore, head: str) -> dict[str, GitTreeEntry]:
    tree_id = _commit_tree_id(store, head)
    entries: dict[str, GitTreeEntry] = {}
    visiting: set[str] = set()
    parsed_entries = [0]

    def visit(object_id: str, parent: PurePosixPath, depth: int) -> None:
        if object_id in visiting or depth > MAX_GIT_TREE_DEPTH:
            raise _fail("GIT_TREE_INVALID")
        visiting.add(object_id)
        for name, mode, child_id in _tree_object_entries(store, object_id, parsed_entries):
            path = (parent / name).as_posix()
            if len(os.fsencode(path)) > 4096:
                raise _fail("GIT_TREE_INVALID")
            if mode == "40000":
                visit(child_id, PurePosixPath(path), depth + 1)
            else:
                object_type = _leaf_object_type(mode)
                if path in entries:
                    raise _fail("GIT_TREE_AMBIGUOUS")
                entries[path] = GitTreeEntry(mode, object_type, child_id)
        visiting.remove(object_id)

    visit(tree_id, PurePosixPath(), 0)
    return entries


def _tree_path_entry(store: _GitObjectStore, commit_id: str, rel: str) -> GitTreeEntry | None:
    """The entry at one repository-relative path in a commit, reading only the trees on that path.

    Each tree object on the path is read and validated in full, as `_tree_entries_at` reads it.
    """
    if len(os.fsencode(rel)) > 4096:
        raise _fail("GIT_TREE_INVALID")
    components = PurePosixPath(rel).parts
    if len(components) > MAX_GIT_TREE_DEPTH + 1:
        raise _fail("GIT_TREE_INVALID")
    object_id = _commit_tree_id(store, commit_id)
    parsed_entries = [0]
    for index, component in enumerate(components):
        found: tuple[str, str] | None = None
        for name, mode, child_id in _tree_object_entries(store, object_id, parsed_entries):
            if name == component:
                found = (mode, child_id)
        if found is None:
            return None
        mode, child_id = found
        if index == len(components) - 1:
            if mode == "40000":
                return None
            return GitTreeEntry(mode, _leaf_object_type(mode), child_id)
        if mode != "40000":
            return None
        object_id = child_id
    return None


def _capture_input(
    root: Path,
    context: GitContext,
    store: _GitObjectStore,
    tree: Mapping[str, GitTreeEntry],
    rel: str,
    *,
    max_bytes: int = MAX_WORKTREE_FILE_BYTES,
) -> FileSnapshot:
    entry = _require_tracked_regular(tree, rel)
    payload, fingerprint = _stable_read(root, rel, max_bytes=max_bytes)
    if not payload:
        raise _fail("INPUT_EMPTY")
    head_payload = _git_blob_payload(context, entry.object_id, store)
    if payload != head_payload:
        raise _fail("INPUT_HEAD_MISMATCH")
    return FileSnapshot(rel, entry.object_id, payload, fingerprint)


def _strict_json(payload: bytes, *, code: str) -> Any:
    def reject_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise _fail(code)
            result[key] = value
        return result

    try:
        text = payload.decode("utf-8")
        if text.startswith("\ufeff"):
            raise _fail(code)
        return json.loads(text, object_pairs_hook=reject_duplicates)
    except ClosePackError:
        raise
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise _fail(code) from exc


def _validate_schema(schema: Any, *, schema_rel: str = SCHEMA_REL) -> Mapping[str, Any]:
    if Draft202012Validator is None:
        raise _fail("JSONSCHEMA_DEPENDENCY_UNAVAILABLE")
    if not isinstance(schema, dict):
        raise _fail("SCHEMA_INVALID")
    if schema.get("$schema") != "https://json-schema.org/draft/2020-12/schema":
        raise _fail("SCHEMA_INVALID")
    if schema.get("$id") != schema_rel:
        raise _fail("SCHEMA_INVALID")
    references: list[str] = []
    pending: list[tuple[Any, bool]] = [(schema, True)]
    while pending:
        node, is_root = pending.pop()
        if isinstance(node, dict):
            if not is_root and "$id" in node:
                raise _fail("SCHEMA_INVALID")
            for keyword in ("$ref", "$dynamicRef", "$recursiveRef"):
                if keyword not in node:
                    continue
                reference = node[keyword]
                if (
                    not isinstance(reference, str)
                    or not reference.startswith("#/$defs/")
                ):
                    raise _fail("SCHEMA_INVALID")
                references.append(reference)
            pending.extend((value, False) for value in node.values())
        elif isinstance(node, list):
            pending.extend((value, False) for value in node)
    for reference in references:
        target: Any = schema
        try:
            for encoded in reference[2:].split("/"):
                token = encoded.replace("~1", "/").replace("~0", "~")
                if not isinstance(target, dict) or token not in target:
                    raise KeyError(token)
                target = target[token]
        except (KeyError, TypeError) as exc:
            raise _fail("SCHEMA_INVALID") from exc
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError as exc:
        raise _fail("SCHEMA_INVALID") from exc
    return schema


def _validate_source(source: Any, schema: Mapping[str, Any]) -> Mapping[str, Any]:
    if not isinstance(source, dict):
        raise _fail("SOURCE_SCHEMA_INVALID")
    try:
        errors = sorted(
            Draft202012Validator(schema).iter_errors(source),
            key=lambda error: tuple(str(part) for part in error.absolute_path),
        )
    except Exception as exc:
        raise _fail("SOURCE_SCHEMA_INVALID") from exc
    if errors:
        raise _fail("SOURCE_SCHEMA_INVALID")
    return source


def _require_feedback_free_source(
    source: Mapping[str, Any], source_rel: str, head: str
) -> None:
    causal_values = [source_rel, str(source["plan_path"])]
    for item in source["evidence_inputs"]:
        causal_values.extend((str(item["binding"]), str(item["path"])))
    for section in source["report_sections"]:
        causal_values.append(str(section["heading"]))
        causal_values.extend(str(line) for line in section["body_lines"])
    for value in causal_values:
        if (
            value.casefold().startswith("catalog/manifest.json")
            or head.casefold() in value.casefold()
            or FEEDBACK_DEPENDENCY_RE.search(value) is not None
        ):
            raise _fail("FEEDBACK_DEPENDENCY_PROHIBITED")


def _require_report_nonclaim_posture(source: Mapping[str, Any]) -> None:
    for section in source["report_sections"]:
        if str(section["heading"]) not in REPORT_SECTION_HEADINGS or any(
            str(line) not in REPORT_BODY_LINES for line in section["body_lines"]
        ):
            raise _fail("REPORT_NONCLAIM_CONTRADICTION")


def _normalized_report_heading(value: str) -> str:
    return re.sub(r"[ \t]+", " ", value.strip(" \t")).casefold()


def _report_body_structure_is_ambiguous(lines: Sequence[str]) -> bool:
    return any(REPORT_BODY_PROHIBITED_RE.search(line) is not None for line in lines)


def _require_report_topology(source: Mapping[str, Any]) -> None:
    raw_headings = [str(section["heading"]) for section in source["report_sections"]]
    headings = [
        _normalized_report_heading(heading) for heading in raw_headings
    ]
    ambiguous_body_structure = any(
        _report_body_structure_is_ambiguous(
            [str(line) for line in section["body_lines"]]
        )
        for section in source["report_sections"]
    )
    if (
        len(headings) != len(set(headings))
        or any(heading in RESERVED_HEADINGS for heading in headings)
        or any(REPORT_HEADING_RE.fullmatch(heading) is None for heading in raw_headings)
        or ambiguous_body_structure
    ):
        raise _fail("REPORT_SECTION_AMBIGUOUS")


def _require_report_structure(source: Mapping[str, Any]) -> None:
    _require_report_topology(source)
    if any(
        str(section["heading"]) not in REPORT_SECTION_HEADINGS
        or any(str(line) not in REPORT_BODY_LINES for line in section["body_lines"])
        for section in source["report_sections"]
    ):
        raise _fail("REPORT_SECTION_AMBIGUOUS")


def _derived_paths(epic_id: str) -> tuple[str, str]:
    match = EPIC_RE.fullmatch(epic_id)
    if match is None:
        raise _fail("EPIC_ID_INVALID")
    number = match.group("number")
    return (
        f"audit/EPIC-{number}_close_report.md",
        f"audit/EPIC-{number}_MANIFEST.json",
    )


def _load_model(
    root: Path,
    context: GitContext,
    head: str,
    source_rel: str,
    *,
    verify_canon: bool = False,
    governance_commit: str | None = None,
    check: bool = False,
    pending_map_pair: bool = False,
    current_tree: bool = False,
) -> tuple[CandidateModel, tuple[FileSnapshot, ...]]:
    store = _GitObjectStore(context)
    tree = _tree_entries(context, store)
    if _source_selects_v2(root, context, store, tree, source_rel):
        # A v2 write names its governance commit; check mode takes it from the
        # committed manifest and requires the recorded bytes to match (2.9 R-1, R-2).
        recorded = None
        if check:
            governance_commit, recorded = _committed_governance(
                root, context, store, tree, source_rel
            )
        elif governance_commit is None:
            raise _fail("GOVERNANCE_COMMIT_REQUIRED")
        governance = _governance_binding(context, store, head, governance_commit)
        if recorded is not None and recorded != _governance_manifest_block(governance):
            raise _fail("GOVERNANCE_BINDING_MISMATCH")
        # A committed pack is checked against its inputs at its write commit; the pack
        # being written (--current-tree) against the current tree (HDE-CRD-0004 S08).
        committed_tree = None
        if check and not current_tree:
            change_id = _strict_json(
                _capture_input(root, context, store, tree, source_rel).payload,
                code="SOURCE_JSON_INVALID",
            )["change_id"]
            _, manifest_rel = _derived_paths_v2(str(change_id))
            write_commit = _write_commit(context, store, head, manifest_rel, governance.commit)
            committed_tree = _tree_entries_at(store, write_commit)
        return _load_model_v2(
            root,
            context,
            head,
            source_rel,
            store,
            tree,
            verify_canon=verify_canon,
            governance=governance,
            pending_map_pair=pending_map_pair,
            committed_tree=committed_tree,
        )
    if pending_map_pair:
        raise _fail("ACCEPTANCE_MAP_V2_ONLY")
    if governance_commit is not None:
        raise _fail("GOVERNANCE_COMMIT_UNEXPECTED")
    remaining_input_bytes = MAX_CAUSAL_INPUT_BYTES
    schema_input = _capture_input(
        root, context, store, tree, SCHEMA_REL, max_bytes=remaining_input_bytes
    )
    remaining_input_bytes -= len(schema_input.payload)
    source_input = _capture_input(
        root, context, store, tree, source_rel, max_bytes=remaining_input_bytes
    )
    remaining_input_bytes -= len(source_input.payload)
    schema = _validate_schema(_strict_json(schema_input.payload, code="SCHEMA_JSON_INVALID"))
    source = _validate_source(
        _strict_json(source_input.payload, code="SOURCE_JSON_INVALID"), schema
    )
    if source.get("schema_version") != SOURCE_SCHEMA_VERSION:
        raise _fail("SOURCE_SCHEMA_INVALID")
    _require_feedback_free_source(source, source_rel, head)
    _require_report_topology(source)
    _require_report_nonclaim_posture(source)
    _require_report_structure(source)
    if set(source["nonclaims"]) != set(NONCLAIM_TEXT):
        raise _fail("SOURCE_SCHEMA_INVALID")

    report_path, manifest_path = _derived_paths(str(source["epic_id"]))
    outputs = source["key_outputs"]
    if outputs != {
        "close_manifest": manifest_path,
        "close_report": report_path,
    }:
        raise _fail("OUTPUT_BINDING_MISMATCH")

    plan_rel = _canonical_relative_path(source["plan_path"])
    _require_not_planning_or_canon(plan_rel)
    plan_input = _capture_input(
        root, context, store, tree, plan_rel, max_bytes=remaining_input_bytes
    )
    remaining_input_bytes -= len(plan_input.payload)
    evidence: list[tuple[str, FileSnapshot]] = []
    bindings: set[str] = set()
    evidence_paths: set[str] = set()
    for item in source["evidence_inputs"]:
        binding = item["binding"]
        rel = _canonical_relative_path(item["path"])
        if binding in bindings or rel in evidence_paths:
            raise _fail("EVIDENCE_BINDING_AMBIGUOUS")
        _require_not_planning_or_canon(rel)
        bindings.add(binding)
        evidence_paths.add(rel)
        snapshot = _capture_input(
            root, context, store, tree, rel, max_bytes=remaining_input_bytes
        )
        remaining_input_bytes -= len(snapshot.payload)
        evidence.append((binding, snapshot))

    causal_paths = {
        SCHEMA_REL,
        source_rel,
        plan_rel,
        *(snapshot.rel for _, snapshot in evidence),
    }
    if len(causal_paths) != 3 + len(evidence):
        raise _fail("INPUT_COLLISION")
    if report_path in causal_paths or manifest_path in causal_paths:
        raise _fail("OUTPUT_COLLISION")
    if report_path == manifest_path:
        raise _fail("OUTPUT_COLLISION")

    if _head(context, store) != head:
        raise _fail("GIT_HEAD_CHANGED")
    model = CandidateModel(
        source=source,
        source_path=source_rel,
        source_input=source_input,
        schema_input=schema_input,
        plan_input=plan_input,
        evidence_inputs=tuple(sorted(evidence, key=lambda item: (item[0], item[1].rel))),
        report_path=report_path,
        manifest_path=manifest_path,
    )
    snapshots = (
        schema_input,
        source_input,
        plan_input,
        *(snapshot for _, snapshot in model.evidence_inputs),
    )
    return model, snapshots


def _sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _binding(snapshot: FileSnapshot) -> dict[str, object]:
    return {
        "path": snapshot.rel,
        "sha256": _sha256(snapshot.payload),
        "size_bytes": len(snapshot.payload),
    }


def _canonical_json(payload: object) -> bytes:
    return (
        json.dumps(payload, ensure_ascii=True, separators=(",", ":"), sort_keys=True)
        + "\n"
    ).encode("utf-8")


def _render_candidate(model: CandidateModel | CandidateModelV2) -> dict[str, bytes]:
    if isinstance(model, CandidateModelV2):
        return _render_candidate_v2(model)
    source = model.source
    lines = [
        f"# {source['epic_id']} Close Candidate",
        "",
        "This deterministic candidate is derived only from exact tracked repository inputs.",
        "",
        "## Source bindings",
        "",
    ]
    named_inputs = [
        ("Candidate source", model.source_input),
        ("Candidate-source schema", model.schema_input),
        ("Plan", model.plan_input),
    ]
    for label, snapshot in named_inputs:
        lines.append(
            f"- {label}: `{snapshot.rel}` "
            f"(`sha256={_sha256(snapshot.payload)}`, `size_bytes={len(snapshot.payload)}`)"
        )
    for binding, snapshot in model.evidence_inputs:
        lines.append(
            f"- Evidence `{binding}`: `{snapshot.rel}` "
            f"(`sha256={_sha256(snapshot.payload)}`, `size_bytes={len(snapshot.payload)}`)"
        )

    for section in source["report_sections"]:
        lines.extend(("", f"## {section['heading']}", ""))
        lines.extend(section["body_lines"])

    lines.extend(
        (
            "",
            "## Output bindings",
            "",
            f"- Close report: `{model.report_path}`",
            f"- Close manifest: `{model.manifest_path}`",
            "",
            "## Explicit nonclaims",
            "",
        )
    )
    nonclaim_codes = sorted(source["nonclaims"])
    lines.extend(f"- {NONCLAIM_TEXT[code]}" for code in nonclaim_codes)
    report = ("\n".join(lines) + "\n").encode("utf-8")

    manifest = {
        "candidate_posture": "candidate_only",
        "epic_id": source["epic_id"],
        "inputs": {
            "candidate_source": _binding(model.source_input),
            "evidence": [
                {"binding": binding, **_binding(snapshot)}
                for binding, snapshot in model.evidence_inputs
            ],
            "plan": _binding(model.plan_input),
            "schema": _binding(model.schema_input),
        },
        "nonclaims": [
            {"code": code, "statement": NONCLAIM_TEXT[code]}
            for code in nonclaim_codes
        ],
        "outputs": {
            "close_manifest": {"path": model.manifest_path},
            "close_report": {
                "path": model.report_path,
                "sha256": _sha256(report),
                "size_bytes": len(report),
            },
        },
        "schema_version": MANIFEST_SCHEMA_VERSION,
    }
    return {
        model.manifest_path: _canonical_json(manifest),
        model.report_path: report,
    }


# --- close_candidate_source.v2 (HDE-CRD-0002 S21; IF-3) ---------------------
# v2 is selected only by a source whose schema_version names it; every v1
# source keeps the v1 model, refusals and output bytes above unchanged.
# Requirement and acceptance text is bound by reference to a tracked
# requirements document (its path and digest) and never copied into a causal
# field, so the feedback-dependency refusal applies unchanged to every v2 value.
SCHEMA_V2_REL = "schemas/close_candidate_source.v2.json"
# HDE-CRD-0003 S15 (HDE Build Notes 2.9): a v2 close pack binds its two governance
# documents, this writer's decision record and the v2 source schema, at the commit
# its manifest records, not at HEAD. Check mode verifies that the commit is HEAD
# or an ancestor of HEAD, that the bytes there match the recorded SHA-256, and that
# the source validates against the schema there; every pack artifact is still
# re-rendered from HEAD. The commit is read from this writer's own object store, so
# the imports stay the standard library and jsonschema.
GOVERNANCE_DECISION_RECORD_REL = "docs/adr/hde/close_pack_writer_adr.md"
GOVERNANCE_BLOCK_KEYS = frozenset({"commit", "decision_record", "source_schema"})
MAX_GIT_ANCESTRY_COMMITS = 1_000_000
SOURCE_SCHEMA_VERSION_V2 = "close_candidate_source.v2"
MANIFEST_SCHEMA_VERSION_V2 = "close_candidate_manifest.v2"
CHANGE_RE = re.compile(r"HDE-(?:EPIC(?P<epic>[0-9]{3})|CRD-(?P<crd>[0-9]{4,}))\Z")
QA_RAILS_HEADING = "QA Rails — Open/Close (Final PR)"
# PO closeout is the Product Owner's own action, which a close pack supports but never performs
# (Change Process Guide; PO-35-14). Nor can a close pack prove its own formal completion before
# its close PR merges, so its decision is review-trace-only (PO-35-20).
DECISION_POSTURE_TEXT = {
    "review_trace_only": "review-trace-only",
}
# HDE Governance's "No over-claim rule": a close pack implies none of these (A9, PO-35-15).
NONCLAIM_FIXED_V2 = (
    "This close pack establishes no formal close-pack completion, merge provenance, board state, "
    "PO closeout, Isis terminal closure decision or formal Ops action."
)
NONCLAIM_TEXT_V2 = {
    "no_canon_drainage_or_register_movement": (
        "No PF-Canon drainage and no PF09 or PF30 status movement is performed by "
        "this close pack."
    ),
    "no_execution_by_writer": (
        "The writer executes no check, QA step, deployment or merge; it derives "
        "this pack from tracked inputs only."
    ),
    "no_hosted_feedback_inputs": (
        "No hosted result, receipt, later-commit result or external attestation is "
        "a causal input of this close pack."
    ),
    "no_unbound_claim": (
        "This report claims nothing that its bound tracked inputs do not record."
    ),
}
# Updater-owned outputs and the close-run family are never causal inputs, so no
# byte the Index binds depends on the Index (Plan v1.1 WU-PR-07 (d)).
PROHIBITED_CAUSAL_INPUTS = frozenset(
    {
        "artifacts/evidence_index.jsonl",
        "artifacts/evidence_index.jsonl.sha256",
        "audit/gates/topology/orientation_demo.txt",
        "catalog/manifest.json",
        "docs/evidence/index.json",
        "docs/evidence/index.sha256",
    }
)
CLOSE_RUN_INPUT_RE = re.compile(r"audit/qa/[^/]+/close(?:/|\Z)", re.IGNORECASE)
# A check's QA primary under its change's QA root, as the canonical QA harness names it.
QA_PRIMARY_INPUT_RE = re.compile(
    r"audit/qa/(?P<directory>hde-(?:epic[0-9]{3}|crd-[0-9]{4,}))/checks/[a-z0-9][a-z0-9._-]*/primary\.log\Z"
)
# Planning documents live under docs/ephemeral/ only while a change is planned, and PF-Canon
# under docs/pfcanon/ changes version at any time, so neither is ever a causal input, pointer or
# output (HDE Build Notes). The v2 source records the facts the writer needs instead. The PF
# tool inputs under tools/pf_tool_inputs/ are copies of PF documents refreshed at any time, so
# no pack binds them either (HDE-CRD-0003 S17).
PLANNING_OR_CANON_PATH_RE = re.compile(
    r"(?:docs/(?:ephemeral|pfcanon)|tools/pf_tool_inputs)(?:/|\Z)", re.IGNORECASE
)
PRIMARY_HEADER_SCHEMA = "pf27.step_log_header.v2"
# The PF27 v2 header contract of tools/qa/qa_harness.py (_parse_primary_header, with
# _parse_crd_primary's rules for a CRD), restated here because the writer imports only the
# standard library and jsonschema (ID-10); tests pin the two to agree (CX7-12).
PRIMARY_HEADER_FIELDS = frozenset(
    {
        "schema_version",
        "timestamp_utc",
        "check_id",
        "check_name",
        "status",
        "status_reason",
        "command",
        "command_provenance",
        "exit_code",
        "evidence_artifacts",
        "captured_env",
        "pf_refs",
        "intended_tokens",
        "claimed_tokens",
    }
)
PRIMARY_STATUSES = frozenset({"PASS", "FAIL_BEHAVIOR", "FAIL_TOOLING", "TOOLING_BLOCKED", "PARKED"})
PRIMARY_CHECK_ID_RE = re.compile(r"[a-z0-9][a-z0-9._-]*\Z")
PRIMARY_PF_TITLE_RE = re.compile(r"PF[0-9]{2}(?:\.[0-9]+)?-(?:Canon|Reference)-[A-Za-z0-9][A-Za-z0-9-]*\Z")
PRIMARY_TIMESTAMP_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z\Z")
PRIMARY_ENV_KEYS = frozenset({"LC_ALL", "LANG", "TZ", "SAFE_MODE", "ALLOW_NETWORK", "APP_ENV"})
PRIMARY_NONCLAIM = "token_claim_posture: intended tokens are recorded but not claimed by this PR-03 receipt"
# HDE Governance's coverage statuses, from the QA ledger's PF27 statuses.
COVERAGE_STATUS = {
    "PASS": "PASS",
    "FAIL_BEHAVIOR": "FAIL",
    "FAIL_TOOLING": "FAIL",
    "TOOLING_BLOCKED": "BLOCKED",
    "PARKED": "BLOCKED",
}
# A deferral's drain target names a heading in the change kind's register (PO-35-17), by the
# register's stable PF title, never by a versioned file name (HDE Build Notes).
CRD_REGISTER_TITLE = "HDE CRD Records"
EPIC_REGISTER_TITLE_PREFIX = "HDE Build Checklist "
# A PF title is a PF-Canon file's name, after its PF number and kind and before its version,
# hyphens read as spaces and "&" as "and" (PO-35-16). The names separate those parts with
# hyphens, spaces or both, and some carry no number or no version (CX7-19). The names are those
# of docs/hde/pfcanon/ in amthorn78/glow-docs, as the PF tool-input manifest tracked at HEAD
# records them, and a register is read from its vendored copy there (HDE-CRD-0003 S17). The
# writer reads that manifest as data, because its imports stay the standard library and
# jsonschema; tests hold it in agreement with tools/pf_tool_inputs/resolver.py.
PF_TOOL_INPUTS_MANIFEST_REL = "tools/pf_tool_inputs/manifest.json"
PF_TOOL_INPUTS_DOCUMENTS_REL = "tools/pf_tool_inputs/documents"
PF_DOCUMENT_RE = re.compile(
    r"PF(?:[0-9]{2}(?:\.[0-9]+)?)?[- ]+(?:(?:Canon|Reference)[- ]+)?"
    r"(?P<name>[A-Za-z0-9&'](?:[A-Za-z0-9&' -]*?[A-Za-z0-9&'])?)"
    r"(?:[- ]?v[0-9]+(?:\.[0-9]+)*)?\.md\Z"
)


@dataclass(frozen=True)
class GovernanceBinding:
    commit: str
    decision_record: FileSnapshot
    source_schema: FileSnapshot


@dataclass(frozen=True)
class CandidateModelV2:
    source: Mapping[str, Any]
    source_path: str
    source_input: FileSnapshot
    schema_input: FileSnapshot
    evidence_inputs: tuple[tuple[str, FileSnapshot], ...]
    report_path: str
    manifest_path: str
    qa_primaries: tuple[FileSnapshot, ...] = ()
    governance: GovernanceBinding | None = None
    # The rendered acceptance-map pair, path -> bytes, when the source names it (B-1).
    acceptance_map: tuple[tuple[str, bytes], ...] = ()


def _require_full_history(context: GitContext) -> None:
    """A shallow checkout cannot prove ancestry, so it fails closed (2.9 R-2)."""
    try:
        (context.common_dir / "shallow").lstat()
    except FileNotFoundError:
        return
    except OSError as exc:
        raise _fail("GIT_OBJECT_STORE_UNAVAILABLE") from exc
    raise _fail("GOVERNANCE_HISTORY_SHALLOW")


def _commit_parents(store: _GitObjectStore, commit_id: str) -> list[str]:
    value = store.read(commit_id)
    if value.object_type != "commit":
        raise _fail("GOVERNANCE_COMMIT_INVALID")
    header = value.payload.split(b"\n\n", 1)[0].split(b"\n")
    if not header[0].startswith(b"tree "):
        raise _fail("GIT_OBJECT_INVALID")
    parents: list[str] = []
    for line in header[1:]:
        if not line.startswith(b"parent "):
            break
        try:
            parent = line[7:].decode("ascii")
        except UnicodeDecodeError as exc:
            raise _fail("GIT_OBJECT_INVALID") from exc
        if len(parent) != len(commit_id) or re.fullmatch(r"[0-9a-f]+", parent) is None:
            raise _fail("GIT_OBJECT_INVALID")
        parents.append(parent)
    return parents


def _require_governance_ancestor(
    context: GitContext, store: _GitObjectStore, head: str, commit: str
) -> None:
    """Require the commit to be HEAD or an ancestor of HEAD, from local objects only."""
    _require_full_history(context)
    try:
        value = store.read(commit)
    except ClosePackError as exc:
        if str(exc) == "GIT_OBJECT_MISSING":
            raise _fail("GOVERNANCE_COMMIT_ABSENT") from exc
        raise
    if value.object_type != "commit":
        raise _fail("GOVERNANCE_COMMIT_INVALID")
    queue = deque([head])
    seen = {head}
    while queue:
        current = queue.popleft()
        if current == commit:
            return
        try:
            parents = _commit_parents(store, current)
        except ClosePackError as exc:
            if str(exc) == "GIT_OBJECT_MISSING":
                raise _fail("GOVERNANCE_HISTORY_INCOMPLETE") from exc
            raise
        for parent in parents:
            if parent in seen:
                continue
            if len(seen) >= MAX_GIT_ANCESTRY_COMMITS:
                raise _fail("GOVERNANCE_HISTORY_INCOMPLETE")
            seen.add(parent)
            queue.append(parent)
    raise _fail("GOVERNANCE_COMMIT_NOT_ANCESTOR")


def _governance_binding(
    context: GitContext, store: _GitObjectStore, head: str, commit: object
) -> GovernanceBinding:
    """Read both governance documents at the commit (2.9 R-1)."""
    if (
        not isinstance(commit, str)
        or len(commit) != len(head)
        or re.fullmatch(r"[0-9a-f]+", commit) is None
    ):
        raise _fail("GOVERNANCE_COMMIT_INVALID")
    _require_governance_ancestor(context, store, head, commit)
    tree = _tree_entries_at(store, commit)
    snapshots: list[FileSnapshot] = []
    for rel in (GOVERNANCE_DECISION_RECORD_REL, SCHEMA_V2_REL):
        entry = tree.get(rel)
        if entry is None or entry.object_type != "blob" or entry.mode not in REGULAR_GIT_MODES:
            raise _fail("GOVERNANCE_DOCUMENT_MISSING")
        payload = _git_blob_payload(context, entry.object_id, store)
        if not payload:
            raise _fail("GOVERNANCE_DOCUMENT_MISSING")
        # Read from the commit's tree, never the working tree: no fingerprint applies.
        snapshots.append(FileSnapshot(rel, entry.object_id, payload, (0, 0, 0, 0, 0, 0)))
    return GovernanceBinding(commit, snapshots[0], snapshots[1])


def _governance_manifest_block(governance: GovernanceBinding) -> dict[str, object]:
    return {
        "commit": governance.commit,
        "decision_record": _binding(governance.decision_record),
        "source_schema": _binding(governance.source_schema),
    }


def _committed_governance(
    root: Path,
    context: GitContext,
    store: _GitObjectStore,
    tree: Mapping[str, GitTreeEntry],
    source_rel: str,
) -> tuple[object, object]:
    """Read the governance block of the committed manifest the source derives."""
    source = _capture_input(root, context, store, tree, source_rel)
    document = _strict_json(source.payload, code="SOURCE_JSON_INVALID")
    change_id = document.get("change_id") if isinstance(document, dict) else None
    if not isinstance(change_id, str) or CHANGE_RE.fullmatch(change_id) is None:
        raise _fail("SOURCE_SCHEMA_INVALID")
    _, manifest_rel = _derived_paths_v2(change_id)
    entry = tree.get(manifest_rel)
    if entry is None:
        raise _fail("OUTPUT_MISSING")
    if entry.object_type != "blob" or entry.mode != "100644":
        raise _fail("OUTPUT_MODE_MISMATCH")
    manifest = _strict_json(
        _git_blob_payload(context, entry.object_id, store), code="MANIFEST_JSON_INVALID"
    )
    block = manifest.get("governance") if isinstance(manifest, dict) else None
    if (
        not isinstance(block, dict)
        or set(block) != GOVERNANCE_BLOCK_KEYS
        or not isinstance(block["commit"], str)
    ):
        raise _fail("GOVERNANCE_BINDING_ABSENT")
    return block["commit"], block


def _write_commit(
    context: GitContext,
    store: _GitObjectStore,
    head: str,
    manifest_rel: str,
    governance_commit: str,
) -> str:
    """The commit at which a committed close pack was written (HDE-CRD-0004 S08).

    It is the most recent commit on HEAD's first-parent chain whose manifest entry differs
    from its first parent's. The recorded governance commit must be an ancestor of it: the
    base of the close pull request on `main`, usually its first parent, though not when
    `main` moved while the close was open. Local objects only.
    """
    _require_full_history(context)
    target = _tree_path_entry(store, head, manifest_rel)
    if target is None:
        raise _fail("OUTPUT_MISSING")
    current = head
    for _ in range(MAX_GIT_ANCESTRY_COMMITS):
        try:
            parents = _commit_parents(store, current)
            if not parents:
                raise _fail("WRITE_COMMIT_UNRESOLVED")
            if _tree_path_entry(store, parents[0], manifest_rel) != target:
                break
        except ClosePackError as exc:
            if str(exc) == "GIT_OBJECT_MISSING":
                raise _fail("WRITE_COMMIT_UNRESOLVED") from exc
            raise
        current = parents[0]
    else:
        raise _fail("WRITE_COMMIT_UNRESOLVED")
    try:
        _require_governance_ancestor(context, store, current, governance_commit)
    except ClosePackError as exc:
        if str(exc) == "GOVERNANCE_COMMIT_NOT_ANCESTOR":
            raise _fail("WRITE_COMMIT_UNRESOLVED") from exc
        raise
    return current


def _capture_committed(
    context: GitContext,
    store: _GitObjectStore,
    tree: Mapping[str, GitTreeEntry],
    rel: str,
    *,
    max_bytes: int = MAX_WORKTREE_FILE_BYTES,
) -> FileSnapshot:
    """A tracked input read from a commit's tree through the object store, never the working tree."""
    entry = _require_tracked_regular(tree, rel)
    payload = _git_blob_payload(context, entry.object_id, store)
    if not payload:
        raise _fail("INPUT_EMPTY")
    if len(payload) > max_bytes:
        raise _fail("INPUT_TOO_LARGE")
    return FileSnapshot(rel, entry.object_id, payload, (0, 0, 0, 0, 0, 0))


def _derived_paths_v2(change_id: str) -> tuple[str, str]:
    match = CHANGE_RE.fullmatch(change_id)
    if match is None:
        raise _fail("CHANGE_ID_INVALID")
    prefix = f"EPIC-{match.group('epic')}" if match.group("epic") else change_id
    return (f"audit/{prefix}_close_report.md", f"audit/{prefix}_MANIFEST.json")


def _supporting_paths_v2(change_id: str) -> dict[str, str]:
    if CHANGE_RE.fullmatch(change_id) is None:
        raise _fail("CHANGE_ID_INVALID")
    directory = change_id.lower()
    return {
        "doc_deltas": f"audit/docdeltas/{directory}_doc_deltas.md",
        "drain_targets": f"audit/docdeltas/{directory}_drain_targets.md",
        "qa_step_logs_manifest": f"audit/qa/{directory}/qa_step_logs_manifest.json",
    }


# The epic acceptance map and its viability log (HDE-EPIC042 CL-05, close-tooling repair B-1).
# An Epic whose approved Specification lists them among its close-pack artifacts names both in
# its v2 source's key_outputs, at their canonical paths (Plan Templates, Specification Preflight
# B). The writer renders both from the source and the bound QA ledger and evidence, with no
# token roster, in its --acceptance-map write; they are then tracked evidence inputs of the close
# pack, and every v2 write or check re-renders them and refuses stale bytes.
ACCEPTANCE_MAP_KEYS = ("acceptance_map", "acceptance_map_viability")
ACCEPTANCE_MAP_SCHEMA_VERSION = "epic_acceptance_map.v1"
ACCEPTANCE_MAP_VIABILITY_SCHEMA_VERSION = "epic_acceptance_map_viability.v1"
ACCEPTANCE_MAP_CLAIMS_MODE = "exact_source_requirement_rows_no_token_roster"
ACCEPTANCE_MAP_NONCLAIMS = (
    "epic_closeout_claimed",
    "ops_completion_claimed",
    "pf09_status_movement_claimed",
    "pf_canon_drainage_claimed",
    "public_reader_scope_claimed",
    "public_route_or_flag_expansion_claimed",
    "qa_pass_claimed",
    "runtime_conformance_claimed",
)


def _acceptance_map_paths_v2(change_id: str) -> dict[str, str]:
    match = CHANGE_RE.fullmatch(change_id)
    if match is None:
        raise _fail("CHANGE_ID_INVALID")
    number = match.group("epic")
    if number is None:
        raise _fail("ACCEPTANCE_MAP_EPIC_ONLY")
    return {
        "acceptance_map": f"docs/acceptance_map_epic{number}.json",
        "acceptance_map_viability": f"audit/qa/hde-epic{number}/acceptance_map_viability.log",
    }


def _acceptance_map_request(source: Mapping[str, Any]) -> dict[str, tuple[str, str]] | None:
    """The source's acceptance-map pair as key -> (binding, path), or None when not named."""
    key_outputs = source["key_outputs"]
    named = [key for key in ACCEPTANCE_MAP_KEYS if key in key_outputs]
    if not named:
        return None
    if len(named) != len(ACCEPTANCE_MAP_KEYS):
        raise _fail("ACCEPTANCE_MAP_INCOMPLETE")
    expected = _acceptance_map_paths_v2(str(source["change_id"]))
    if any(key_outputs[key] != expected[key] for key in ACCEPTANCE_MAP_KEYS):
        raise _fail("ACCEPTANCE_MAP_PATH_INVALID")
    request: dict[str, tuple[str, str]] = {}
    for item in source["evidence_inputs"]:
        for key in ACCEPTANCE_MAP_KEYS:
            if item["path"] == expected[key]:
                request[key] = (str(item["binding"]), expected[key])
    if set(request) != set(ACCEPTANCE_MAP_KEYS):
        raise _fail("OUTPUT_BINDING_MISMATCH")
    # The pair is rendered from the other inputs; no claim may bind it (no self-reference).
    referenced: set[str] = set()
    for item in source["acceptance"]:
        referenced.update(item["evidence_bindings"])
    for item in source["later_drain_statements"]:
        referenced.update(item["evidence_bindings"])
    referenced.update(item["binding"] for item in source["superseded"] if "binding" in item)
    for gap in source["adr_block"].get("closure_override", {}).get("accepted_gaps", []):
        referenced.update(gap["evidence_bindings"])
    if "binding" in source["qa_rca"]:
        referenced.add(source["qa_rca"]["binding"])
    if referenced & {binding for binding, _ in request.values()}:
        raise _fail("ACCEPTANCE_MAP_SELF_BINDING")
    return request


def _without_acceptance_map(
    source: Mapping[str, Any], request: Mapping[str, tuple[str, str]]
) -> dict[str, Any]:
    """The source as the close pack reads it before the acceptance-map pair exists."""
    bindings = {binding for binding, _ in request.values()}
    paths = {rel for _, rel in request.values()}
    reduced = json.loads(json.dumps(source))
    reduced["evidence_inputs"] = [
        item for item in reduced["evidence_inputs"] if item["binding"] not in bindings
    ]
    reduced["key_outputs"] = {
        key: value for key, value in reduced["key_outputs"].items() if key not in request
    }
    reduced["pointers"] = [pointer for pointer in reduced["pointers"] if pointer not in paths]
    return reduced


def _render_acceptance_map_v2(
    source: Mapping[str, Any],
    source_rel: str,
    source_input: FileSnapshot,
    evidence: Sequence[tuple[str, FileSnapshot]],
    ledger: Mapping[str, Mapping[str, str]],
    request: Mapping[str, tuple[str, str]],
) -> dict[str, bytes]:
    """Render the tokenless acceptance map and its viability log; refuse a non-viable map."""
    change_id = str(source["change_id"])
    pair = {binding for binding, _ in request.values()}
    snapshots = {binding: snapshot for binding, snapshot in evidence if binding not in pair}
    ledger_rel = _supporting_paths_v2(change_id)["qa_step_logs_manifest"]
    ledger_snapshot = next(
        (snapshot for snapshot in snapshots.values() if snapshot.rel == ledger_rel), None
    )
    if ledger_snapshot is None:
        raise _fail("ACCEPTANCE_MAP_NOT_VIABLE")
    recorded = {entry["log_path"]: (check_id, entry["status"]) for check_id, entry in ledger.items()}
    mapping = _qa_plan_mapping(source)
    plan_order = _qa_plan_checks(source)
    map_rel = request["acceptance_map"][1]
    log_rel = request["acceptance_map_viability"][1]

    def digest(snapshot: FileSnapshot) -> str:
        return hashlib.sha256(snapshot.payload).hexdigest()

    criteria: list[dict[str, object]] = []
    criterion_lines: list[str] = []
    for item in source["acceptance"]:
        criterion = str(item["criterion_id"])
        rows: list[dict[str, str]] = []
        passing: list[str] = []
        for binding in item["evidence_bindings"]:
            snapshot = snapshots.get(str(binding))
            if snapshot is None:
                raise _fail("ACCEPTANCE_MAP_NOT_VIABLE")
            row = {"binding": str(binding), "path": snapshot.rel, "sha256": digest(snapshot)}
            if snapshot.rel in recorded:
                check_id, status = recorded[snapshot.rel]
                row["check_id"] = check_id
                row["status"] = status
                if status == "PASS" and criterion in mapping.get(check_id, frozenset()):
                    passing.append(check_id)
            rows.append(row)
        # A MET row binds the PASS primary of a check whose recorded QA plan mapping names it.
        if item["result"] == "MET" and not passing:
            raise _fail("ACCEPTANCE_MAP_NOT_VIABLE")
        passing = [check_id for check_id in plan_order if check_id in passing]
        checks = [check_id for check_id in plan_order if criterion in mapping.get(check_id, frozenset())]
        criteria.append(
            {
                "criterion_id": criterion,
                "evidence": rows,
                "passing_checks": passing,
                "qa_checks": checks,
                "result": str(item["result"]),
            }
        )
        criterion_lines.append(
            f"criterion:{criterion} viability=PASS result={item['result']}"
            f" evidence_bindings={len(rows)} passing_checks={','.join(passing) or 'none'}"
        )
    requirement_ids = [str(identifier) for identifier in source["requirement_ids"]]
    if sorted(requirement_ids) != sorted(str(row["criterion_id"]) for row in criteria):
        raise _fail("ACCEPTANCE_MAP_NOT_VIABLE")
    document = {
        "acceptance_claims_mode": ACCEPTANCE_MAP_CLAIMS_MODE,
        "candidate_source": {"path": source_rel, "sha256": digest(source_input)},
        "criteria": criteria,
        "epic_id": change_id,
        "nonclaims": {name: False for name in ACCEPTANCE_MAP_NONCLAIMS},
        "qa_step_logs_manifest": {"path": ledger_rel, "sha256": digest(ledger_snapshot)},
        "qa_verdict_recorded": str(source["qa_verdict"]),
        "requirement_ids": requirement_ids,
        "schema_version": ACCEPTANCE_MAP_SCHEMA_VERSION,
        "slices": [
            {"deliverable": str(item["deliverable"]), "slice": str(item["slice"])}
            for item in source["allocation"]
        ],
        "tokens": [],
        "viability_log": log_rel,
    }
    map_bytes = (
        json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode("utf-8")
    log_lines = [
        f"{change_id} acceptance-map viability",
        f"schema_version={ACCEPTANCE_MAP_VIABILITY_SCHEMA_VERSION}",
        f"epic_id={change_id}",
        f"acceptance_map={map_rel}",
        f"acceptance_map_sha256={hashlib.sha256(map_bytes).hexdigest()}",
        f"candidate_source={source_rel}",
        f"candidate_source_sha256={digest(source_input)}",
        f"qa_step_logs_manifest={ledger_rel}",
        f"qa_step_logs_manifest_sha256={digest(ledger_snapshot)}",
        f"acceptance_claims_mode={ACCEPTANCE_MAP_CLAIMS_MODE}",
        "token_roster=none",
        f"requirement_ids={','.join(requirement_ids)}",
        *criterion_lines,
        f"requirement_coverage={len(criteria)}/{len(requirement_ids)}",
        "summary:PASS",
        *(f"nonclaim:{name}=false" for name in ACCEPTANCE_MAP_NONCLAIMS),
    ]
    return {map_rel: map_bytes, log_rel: ("\n".join(log_lines) + "\n").encode("utf-8")}


def _source_selects_v2(
    root: Path,
    context: GitContext,
    store: _GitObjectStore,
    tree: Mapping[str, GitTreeEntry],
    source_rel: str,
) -> bool:
    # A source that cannot be read here falls through to the v1 path, which
    # reports its own refusal exactly as before.
    try:
        snapshot = _capture_input(root, context, store, tree, source_rel)
        document = _strict_json(snapshot.payload, code="SOURCE_JSON_INVALID")
    except ClosePackError:
        return False
    return (
        isinstance(document, dict)
        and document.get("schema_version") == SOURCE_SCHEMA_VERSION_V2
    )


def _require_not_planning_or_canon(rel: str) -> None:
    if PLANNING_OR_CANON_PATH_RE.match(rel) is not None:
        raise _fail("PLANNING_OR_CANON_INPUT_PROHIBITED")


def _require_admitted_causal_input(rel: str) -> None:
    _require_not_planning_or_canon(rel)
    folded = rel.casefold()
    if (
        folded in PROHIBITED_CAUSAL_INPUTS
        or folded.endswith(".path_proof.txt")
        or CLOSE_RUN_INPUT_RE.match(rel) is not None
    ):
        raise _fail("CAUSAL_INPUT_PROHIBITED")


def _causal_strings_v2(source: Mapping[str, Any]) -> list[str]:
    values: list[str] = []
    pending: list[Any] = [
        value for key, value in source.items() if key not in {"nonclaims", "schema_version"}
    ]
    while pending:
        node = pending.pop()
        if isinstance(node, str):
            values.append(node)
        elif isinstance(node, dict):
            pending.extend(node.keys())
            pending.extend(node.values())
        elif isinstance(node, list):
            pending.extend(node)
    return values


def _qa_primary_inputs_v2(source: Mapping[str, Any]) -> frozenset[str]:
    # Evidence paths in the QA-primary form of the source's own change.
    directory = str(source["change_id"]).lower()
    return frozenset(
        str(item["path"])
        for item in source["evidence_inputs"]
        if (match := QA_PRIMARY_INPUT_RE.fullmatch(str(item["path"])))
        and match["directory"] == directory
    )


def _require_feedback_free_values_v2(
    values: Sequence[str],
    source_rel: str,
    head: str,
    qa_primaries: frozenset[str] = frozenset(),
    plan_checks: frozenset[str] = frozenset(),
) -> None:
    # A QA primary path names a check of the approved QA plan, not a hosted result, so the
    # pattern does not read it; its ledger record is required once the ledger is read
    # (HDE Build Notes 2.31, B-4). The same holds for a value that is exactly one of the QA
    # plan's check IDs the source records (HDE Build Notes). Every other value keeps the
    # refusal unchanged.
    for value in (source_rel, *values):
        if (
            value.casefold().startswith("catalog/manifest.json")
            or head.casefold() in value.casefold()
            or (
                FEEDBACK_DEPENDENCY_RE.search(value) is not None
                and not (value in qa_primaries and QA_PRIMARY_INPUT_RE.fullmatch(value))
                and not (value in plan_checks and PRIMARY_CHECK_ID_RE.fullmatch(value))
            )
        ):
            raise _fail("FEEDBACK_DEPENDENCY_PROHIBITED")


def _token_occurs(identifier: str, payload: bytes) -> bool:
    # A dot between alphanumerics continues an ID (HDE-FERM008.5); a trailing dot is punctuation.
    pattern = (
        rb"(?<![A-Za-z0-9-])(?<![A-Za-z0-9]\.)"
        + re.escape(identifier.encode("ascii"))
        + rb"(?![A-Za-z0-9-])(?!\.[A-Za-z0-9])"
    )
    return re.search(pattern, payload) is not None


def _heading_occurs(heading: str, payload: bytes) -> bool:
    pattern = rb"^#{1,6} " + re.escape(heading.encode("utf-8")) + rb"[ \t]*$"
    return re.search(pattern, payload, re.MULTILINE) is not None


def _pf_title_key(title: str) -> str:
    return " ".join(title.replace("-", " ").split()).replace(" & ", " and ")


def _pf_titles(file_names: Iterable[str]) -> frozenset[str]:
    return frozenset(
        _pf_title_key(match["name"])
        for name in file_names
        if (match := PF_DOCUMENT_RE.fullmatch(
            re.sub(r"^(PF10-HDE-Build-Notes-v[0-9]+(?:\.[0-9]+)*)[a-z]\.md$", r"\1.md", name)
        ))
    )


def _pf_tool_input_documents(
    context: GitContext,
    store: _GitObjectStore,
    tree: Mapping[str, GitTreeEntry],
) -> list[Mapping[str, Any]]:
    # Write time only: the PF tool-input manifest tracked at HEAD, read as data. An absent or
    # malformed manifest names no document, so every title is unknown (PF_TITLE_UNKNOWN) and
    # every register pointer unbound (DEFERRAL_POINTER_UNBOUND).
    entry = tree.get(PF_TOOL_INPUTS_MANIFEST_REL)
    if entry is None or entry.object_type != "blob" or entry.mode not in REGULAR_GIT_MODES:
        return []
    try:
        payload = json.loads(_git_blob_payload(context, entry.object_id, store).decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return []
    documents = payload.get("documents") if isinstance(payload, dict) else None
    if not isinstance(documents, list):
        return []
    return [
        document
        for document in documents
        if isinstance(document, dict) and isinstance(document.get("file_name"), str)
    ]


def _qa_plan_checks(source: Mapping[str, Any]) -> list[str]:
    # The change's QA plan checks in plan order, as the source records them; each check ID
    # appears once (PO-35-18). The plan document itself is never read (HDE Build Notes).
    checks = [str(item["check_id"]) for item in source["qa_checks"]]
    if len(checks) != len(set(checks)):
        raise _fail("QA_PLAN_STEPS_ABSENT")
    return checks


def _qa_plan_mapping(source: Mapping[str, Any]) -> dict[str, frozenset[str]]:
    # Each planned check's criteria, as the source records the QA plan's mapping (PO-35-21).
    return {
        str(item["check_id"]): frozenset(str(criterion) for criterion in item["criteria"])
        for item in source["qa_checks"]
    }


def _qa_coverage_v2(
    source: Mapping[str, Any], bindings: Mapping[str, FileSnapshot]
) -> list[tuple[str, str, str]]:
    # HDE Governance's coverage ledger: every planned check in plan order, its coverage status
    # and its closeout impact (PO-35-18). A TOOLING_BLOCKED check is an accepted gap only when
    # exactly one closure-override gap names it (PO-35-13).
    change_id = str(source["change_id"])
    supporting = _supporting_paths_v2(change_id)
    ledger = _qa_ledger(
        next(s.payload for s in bindings.values() if s.rel == supporting["qa_step_logs_manifest"]),
        change_id.lower(),
    )
    planned = _qa_plan_checks(source)
    if not set(ledger) <= set(planned):
        raise _fail("QA_COVERAGE_INVALID")
    gaps = [
        str(gap["check_id"])
        for gap in source["adr_block"].get("closure_override", {}).get("accepted_gaps", [])
    ]
    if len(gaps) != len(set(gaps)) or any(
        ledger.get(check, {}).get("status") != "TOOLING_BLOCKED" for check in gaps
    ):
        raise _fail("CLOSURE_OVERRIDE_INVALID")
    coverage = []
    for check in planned:
        status = ledger[check]["status"] if check in ledger else None
        if status == "PASS":
            impact = "closure gate met"
        elif check in gaps:
            impact = "accepted gap under the closure override"
        else:
            impact = "blocks a SATISFIED decision"
        coverage.append((check, COVERAGE_STATUS.get(str(status), "NOT_RUN"), impact))
    return coverage


def _states_line(payload: bytes, line: bytes) -> bool:
    return any(raw.strip() == line for raw in payload.splitlines())


def _lists_items(payload: bytes) -> bool:
    return re.search(rb"^[ \t]*[-*+][ \t]+\S", payload, re.MULTILINE) is not None


def _qa_ledger(payload: bytes, directory: str) -> dict[str, dict[str, str]]:
    # The pinned ledger format, as the canonical QA harness writes it for every Epic and CRD on
    # main: a nonempty mapping of check_id to exactly {check_id, log_path, status}, in the
    # harness's own bytes (_manifest_content: sorted, compact, one final LF), so a duplicate or
    # reordered key cannot stand (PO-35-10).
    ledger = _strict_json(payload, code="QA_LEDGER_INVALID")
    if (
        not isinstance(ledger, dict)
        or not ledger
        or payload != (json.dumps(ledger, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
    ):
        raise _fail("QA_LEDGER_INVALID")
    for check_id, entry in ledger.items():
        if (
            not PRIMARY_CHECK_ID_RE.fullmatch(check_id)
            or check_id in {".", ".."}
            or not isinstance(entry, dict)
            or set(entry) != {"check_id", "log_path", "status"}
            or entry["check_id"] != check_id
            or entry["log_path"] != f"audit/qa/{directory}/checks/{check_id}/primary.log"
            or not isinstance(entry["status"], str)
        ):
            raise _fail("QA_LEDGER_INVALID")
    return ledger


def _qa_ledger_statuses(payload: bytes, directory: str) -> list[str]:
    return [entry["status"] for entry in _qa_ledger(payload, directory).values()]


def _primary_command_valid(command: object) -> bool:
    if not isinstance(command, list):
        return False
    if command and all(isinstance(argv, list) for argv in command):
        return all(argv and all(isinstance(part, str) and part for part in argv) for argv in command)
    return all(isinstance(part, str) and part for part in command)


def _primary_timestamp_valid(value: object) -> bool:
    if not isinstance(value, str) or not PRIMARY_TIMESTAMP_RE.fullmatch(value):
        return False
    try:
        datetime.fromisoformat(value.removesuffix("Z") + "+00:00")
    except ValueError:
        return False
    return True


def _primary_identity(payload: bytes, primary_rel: str, *, crd: bool) -> tuple[object, object] | None:
    # The whole PF27 v2 header, not only its identity, so a PASS stands only with its causality.
    if crd and (payload.startswith(b"\xef\xbb\xbf") or b"\r" in payload or not payload.endswith(b"\n")):
        return None
    try:
        lines = payload.decode("utf-8").splitlines()
        header = _strict_json(lines[0].encode("utf-8"), code="QA_LEDGER_INVALID") if lines else None
    except (UnicodeDecodeError, ClosePackError):
        return None
    if (
        not isinstance(header, dict)
        or set(header) != PRIMARY_HEADER_FIELDS
        or header["schema_version"] != PRIMARY_HEADER_SCHEMA
    ):
        return None
    command = header["command"]
    exit_code = header["exit_code"]
    status = header["status"]
    lists = [header[field] for field in ("evidence_artifacts", "pf_refs", "intended_tokens", "claimed_tokens")]
    if (
        not isinstance(header["check_id"], str)
        or not PRIMARY_CHECK_ID_RE.fullmatch(header["check_id"])
        or header["check_id"] in {".", ".."}
        or not isinstance(header["check_name"], str)
        or not header["check_name"]
        or status not in PRIMARY_STATUSES
        or not isinstance(header["status_reason"], str)
        or not _primary_command_valid(command)
        or not isinstance(header["command_provenance"], str)
        or not header["command_provenance"]
        or bool(command) == (header["command_provenance"] == "Not executed")
        or (exit_code is not None and (not isinstance(exit_code, int) or isinstance(exit_code, bool)))
        or bool(command) != (exit_code is not None)
        or any(not isinstance(items, list) or any(not isinstance(item, str) or not item for item in items) for items in lists)
        or any(not PRIMARY_PF_TITLE_RE.fullmatch(reference) for reference in header["pf_refs"])
        or not header["evidence_artifacts"]
        or primary_rel not in header["evidence_artifacts"]
        or not isinstance(header["captured_env"], dict)
        or any(key not in PRIMARY_ENV_KEYS or not isinstance(value, str) for key, value in header["captured_env"].items())
        or not _primary_timestamp_valid(header["timestamp_utc"])
        or (status == "PASS" and (exit_code != 0 or header["status_reason"]))
        or (status != "PASS" and not header["status_reason"])
        or header["claimed_tokens"] != []
        or (status == "PASS" and header["intended_tokens"] and PRIMARY_NONCLAIM not in lines[1:])
    ):
        return None
    if crd and (
        lines[0] != json.dumps(header, sort_keys=True, separators=(",", ":"))
        or (status == "PARKED" and command)
        or (status == "FAIL_BEHAVIOR" and not command)
    ):
        return None
    return header["check_id"], status


def _require_v2_semantics(
    source: Mapping[str, Any],
    bindings: Mapping[str, FileSnapshot],
    report_path: str,
    manifest_path: str,
    tracked_paths: Mapping[str, GitTreeEntry],
) -> None:
    change_id = str(source["change_id"])
    supporting = _supporting_paths_v2(change_id)
    required_outputs = {
        "close_manifest": manifest_path,
        "close_report": report_path,
        **supporting,
    }
    key_outputs = source["key_outputs"]
    if any(key_outputs.get(key) != value for key, value in required_outputs.items()):
        raise _fail("OUTPUT_BINDING_MISMATCH")
    evidence_paths = {snapshot.rel for snapshot in bindings.values()}
    if any(
        value not in evidence_paths
        for key, value in key_outputs.items()
        if key not in {"close_manifest", "close_report"}
    ):
        raise _fail("OUTPUT_BINDING_MISMATCH")
    tracked = frozenset(tracked_paths)
    crd = CHANGE_RE.fullmatch(change_id).group("crd") is not None  # type: ignore[union-attr]
    close_run = f"audit/qa/{change_id.lower()}/close/"
    pointers = set(source["pointers"])
    required_pointers = set(supporting.values())
    if crd:
        required_pointers.add(close_run)
    if not required_pointers <= pointers:
        raise _fail("POINTER_MISSING")
    # Every pointer names a tracked file or a directory holding one; the change's own
    # close-run directory is written after the close pack, so it may not exist yet. A CRD
    # must point to it; an Epic may, once the updater admits its close run (HDE-EPIC041
    # CL-05, close-tooling repair B-2).
    if any(
        pointer != close_run
        and not (
            any(rel.startswith(pointer) for rel in tracked)
            if pointer.endswith("/")
            else pointer in tracked
        )
        for pointer in pointers
    ):
        raise _fail("POINTER_UNRESOLVED")

    referenced: list[str] = []
    for item in source["acceptance"]:
        referenced.extend(item["evidence_bindings"])
    for item in source["later_drain_statements"]:
        referenced.extend(item["evidence_bindings"])
    referenced.extend(item["binding"] for item in source["superseded"] if "binding" in item)
    for gap in source["adr_block"].get("closure_override", {}).get("accepted_gaps", []):
        referenced.extend(gap["evidence_bindings"])
    if "binding" in source["qa_rca"]:
        referenced.append(source["qa_rca"]["binding"])
    if any(binding not in bindings for binding in referenced):
        raise _fail("BINDING_UNRESOLVED")

    # The authorized decision is the verdict of the change's QA report (Change Process Guide
    # 3.5.2.1; PO-35-20), as the source records it.
    verdict = str(source["qa_verdict"])
    # A separate QA RCA uses the canonical audit/<prefix>_QA_RCA.md (Change Process Guide 0.4.1.2).
    if "binding" in source["qa_rca"] and bindings[str(source["qa_rca"]["binding"])].rel != (
        report_path.removesuffix("_close_report.md") + "_QA_RCA.md"
    ):
        raise _fail("QA_RCA_UNBOUND")
    # Every deliverable is allocated to the slice that closed it (HDE Governance; PO-35-19).
    if set(source["deliverables"]) != {str(item["deliverable"]) for item in source["allocation"]}:
        raise _fail("ALLOCATION_INCOMPLETE")
    # The approved Specification's requirement IDs, as the source records them; every acceptance
    # criterion and every QA plan mapping names one of them.
    requirement_ids = frozenset(str(identifier) for identifier in source["requirement_ids"])
    criteria = [str(item["criterion_id"]) for item in source["acceptance"]]
    if len(criteria) != len(set(criteria)):
        raise _fail("ACCEPTANCE_AMBIGUOUS")
    if any(criterion not in requirement_ids for criterion in criteria):
        raise _fail("REQUIREMENT_ID_UNBOUND")
    mapping = _qa_plan_mapping(source)
    if any(not named <= requirement_ids for named in mapping.values()):
        raise _fail("REQUIREMENT_ID_UNBOUND")
    drain_targets = next(
        snapshot.payload
        for snapshot in bindings.values()
        if snapshot.rel == supporting["drain_targets"]
    )
    for field, key in (("deferrals", "id"), ("tracked_issues", "id")):
        identifiers = [str(item[key]) for item in source[field]]
        if len(identifiers) != len(set(identifiers)):
            raise _fail("DEFERRAL_AMBIGUOUS")
    # The ledger names every deferral's ID, in both forms (PO-35-7).
    if any(not _token_occurs(str(item["id"]), drain_targets) for item in source["deferrals"]):
        raise _fail("DEFERRAL_UNBOUND")
    # A drain-target pointer names the change kind's register by its PF title (PO-35-17).
    if any(
        "drain_target" in item
        and not (
            _pf_title_key(str(item["drain_target"]["register"])) == CRD_REGISTER_TITLE
            if crd
            else _pf_title_key(str(item["drain_target"]["register"])).startswith(
                EPIC_REGISTER_TITLE_PREFIX
            )
        )
        for item in source["deferrals"]
    ):
        raise _fail("DEFERRAL_POINTER_UNBOUND")
    # A TI item maps only through an ADR status whose ID the ledger names (PO-35-11). An
    # Epic-scoped ID (ISSUE-EPIC<NNN>-TI-<nn>, Plan Templates "Tracked Issues") names the
    # source's own Epic (HDE-EPIC041 CL-05, close-tooling repair B-1).
    if any(not _token_occurs(str(item["id"]), drain_targets) for item in source["tracked_issues"]):
        raise _fail("TRACKED_ISSUE_UNBOUND")
    if any(
        str(item["id"]).startswith("ISSUE-")
        and not str(item["id"]).startswith(f"ISSUE-{change_id.removeprefix('HDE-')}-TI-")
        for item in source["tracked_issues"]
    ):
        raise _fail("TRACKED_ISSUE_UNBOUND")
    # The supporting ledgers' minimum content (PO-35-12). The doc-deltas ledger states exactly
    # "Doc Deltas: None" or enumerates its deltas as list items, never both; the drain-targets
    # ledger states "Drain Targets: None" exactly when nothing drains; a tracked QA-root copy of
    # the doc deltas is byte-identical (HDE Schemas & Artifacts 1.2).
    doc_deltas = next(
        snapshot.payload for snapshot in bindings.values() if snapshot.rel == supporting["doc_deltas"]
    )
    if _states_line(doc_deltas, b"Doc Deltas: None") == _lists_items(doc_deltas):
        raise _fail("DOC_DELTAS_INVALID")
    qa_copy = f"audit/qa/{change_id.lower()}/00_meta/doc_deltas.md"
    if qa_copy in tracked_paths and tracked_paths[qa_copy] != tracked_paths[supporting["doc_deltas"]]:
        raise _fail("DOC_DELTAS_INVALID")
    nothing_drains = not source["deferrals"] and not source["tracked_issues"]
    if _states_line(drain_targets, b"Drain Targets: None") != nothing_drains:
        raise _fail("DRAIN_TARGETS_INVALID")
    coverage = _qa_coverage_v2(source, bindings)

    decision = source["closure_decision"]["decision"]
    if decision == "SATISFIED" and (
        source["follow_ups"]
        or verdict != "PASS"
        or any(item["result"] != "MET" for item in source["acceptance"])
        or any(impact == "blocks a SATISFIED decision" for _, _, impact in coverage)
    ):
        raise _fail("DECISION_CONTRADICTION")
    if decision == "SATISFIED" and not requirement_ids <= set(criteria):
        raise _fail("REQUIREMENT_COVERAGE_INCOMPLETE")
    if decision == "NOT SATISFIED" and not source["follow_ups"]:
        raise _fail("DECISION_CONTRADICTION")
    # A MET criterion binds the primary of a check that the QA ledger records as PASS and whose
    # plan mapping names the criterion (Change Process Guide 3.5.2.1; PO-35-21). An accepted gap
    # is not PASS evidence (Change Process Guide 3.5.4, "No posture-only PASS"). A criterion that
    # the QA plan maps to no check may instead rest on the accepted delivery records its row
    # names (HDE-CRD-0005 CL-05, close-tooling repair B-1).
    passing = {
        entry["log_path"]: check
        for check, entry in _qa_ledger(
            next(s.payload for s in bindings.values() if s.rel == supporting["qa_step_logs_manifest"]),
            change_id.lower(),
        ).items()
        if entry["status"] == "PASS"
    }
    if any(
        item["result"] == "MET"
        and not any(
            bindings[binding].rel in passing
            and str(item["criterion_id"]) in mapping.get(passing[bindings[binding].rel], frozenset())
            for binding in item["evidence_bindings"]
        )
        and not _rests_on_delivery_records(item, source, bindings, mapping, report_path)
        for item in source["acceptance"]
    ):
        raise _fail("ACCEPTANCE_EVIDENCE_UNBOUND")


def _rests_on_delivery_records(
    item: Mapping[str, Any],
    source: Mapping[str, Any],
    bindings: Mapping[str, FileSnapshot],
    mapping: Mapping[str, frozenset[str]],
    report_path: str,
) -> bool:
    # The approved QA plan binds the criterion to accepted delivery records instead of a check,
    # and the PASS QA report accepts it on them. A criterion that any planned check maps never
    # qualifies, so a check that failed, was blocked or is not bound cannot be stepped around.
    # The row also binds tracked delivery evidence: an input that is not the change's own QA
    # evidence, supporting ledger or QA RCA.
    own_qa_root = f"audit/qa/{str(source['change_id']).lower()}/"
    qa_rca = report_path.removesuffix("_close_report.md") + "_QA_RCA.md"
    return (
        bool(item.get("delivery_records"))
        and source["qa_verdict"] == "PASS"
        and not any(str(item["criterion_id"]) in named for named in mapping.values())
        and any(
            not bindings[binding].rel.startswith((own_qa_root, "audit/docdeltas/"))
            and bindings[binding].rel != qa_rca
            for binding in item["evidence_bindings"]
        )
    )


def _require_canon_names_v2(
    source: Mapping[str, Any],
    context: GitContext,
    store: _GitObjectStore,
    tree: Mapping[str, GitTreeEntry],
) -> None:
    # Write time only. Every PF title names a PF-Canon document (Change Process Guide 3.5.4;
    # PO-35-16), and every drain-target heading occurs in the register its title names, each
    # resolved by title to the version the PF tool-input manifest at HEAD records (HDE-CRD-0003
    # S17). PF-Canon is never a causal input, so a later canon version never invalidates a
    # committed close pack (HDE Build Notes).
    titles = [
        *(home for item in source["later_drain_statements"] for home in item["canon_homes"]),
        *(
            title
            for decision in source["adr_block"]["decisions"]
            for title in (*decision["bounding_canon"], *decision["doc_delta_targets"])
        ),
        *(
            title
            for gap in source["adr_block"].get("closure_override", {}).get("accepted_gaps", [])
            for title in gap["drain_targets"]
        ),
    ]
    documents = _pf_tool_input_documents(context, store, tree)
    known_titles = _pf_titles(str(document["file_name"]) for document in documents)
    if any(_pf_title_key(str(title)) not in known_titles for title in titles):
        raise _fail("PF_TITLE_UNKNOWN")
    for item in source["deferrals"]:
        if "drain_target" not in item:
            continue
        title = _pf_title_key(str(item["drain_target"]["register"]))
        registers = [
            document
            for document in documents
            if (match := PF_DOCUMENT_RE.fullmatch(str(document["file_name"])))
            and _pf_title_key(match["name"]) == title
        ]
        if len(registers) != 1 or not _heading_occurs(
            str(item["drain_target"]["heading"]),
            _pf_register_payload(context, store, tree, registers[0]),
        ):
            raise _fail("DEFERRAL_POINTER_UNBOUND")


def _pf_register_payload(
    context: GitContext,
    store: _GitObjectStore,
    tree: Mapping[str, GitTreeEntry],
    document: Mapping[str, Any],
) -> bytes:
    # A register's vendored copy at HEAD, which must match the manifest's digest.
    pf_id = document.get("pf_id")
    if document.get("vendored") is not True or not isinstance(pf_id, str):
        raise _fail("DEFERRAL_POINTER_UNBOUND")
    entry = tree.get(f"{PF_TOOL_INPUTS_DOCUMENTS_REL}/{pf_id}.md")
    if entry is None or entry.object_type != "blob" or entry.mode not in REGULAR_GIT_MODES:
        raise _fail("DEFERRAL_POINTER_UNBOUND")
    payload = _git_blob_payload(context, entry.object_id, store)
    if hashlib.sha256(payload).hexdigest() != document.get("sha256"):
        raise _fail("DEFERRAL_POINTER_UNBOUND")
    return payload


def _load_model_v2(
    root: Path,
    context: GitContext,
    head: str,
    source_rel: str,
    store: _GitObjectStore,
    tree: Mapping[str, GitTreeEntry],
    *,
    verify_canon: bool,
    governance: GovernanceBinding,
    pending_map_pair: bool = False,
    committed_tree: Mapping[str, GitTreeEntry] | None = None,
) -> tuple[CandidateModelV2, tuple[FileSnapshot, ...]]:
    # With committed_tree, a committed pack's bound inputs are read from its write commit's
    # tree through the object store, never the working tree (HDE-CRD-0004 S08).
    if committed_tree is not None:
        tree = committed_tree

    def capture(rel: str, max_bytes: int) -> FileSnapshot:
        if committed_tree is not None:
            return _capture_committed(context, store, committed_tree, rel, max_bytes=max_bytes)
        return _capture_input(root, context, store, tree, rel, max_bytes=max_bytes)

    remaining_input_bytes = MAX_CAUSAL_INPUT_BYTES
    _require_admitted_causal_input(source_rel)
    # The v2 schema is bound at the governance commit, never at HEAD (HDE-CRD-0003 S15).
    schema_input = governance.source_schema
    remaining_input_bytes -= len(schema_input.payload)
    source_input = capture(source_rel, remaining_input_bytes)
    remaining_input_bytes -= len(source_input.payload)
    schema = _validate_schema(
        _strict_json(schema_input.payload, code="SCHEMA_JSON_INVALID"),
        schema_rel=SCHEMA_V2_REL,
    )
    source = _validate_source(
        _strict_json(source_input.payload, code="SOURCE_JSON_INVALID"), schema
    )
    if source.get("schema_version") != SOURCE_SCHEMA_VERSION_V2:
        raise _fail("SOURCE_SCHEMA_INVALID")
    causal_values = _causal_strings_v2(source)
    qa_primary_inputs = _qa_primary_inputs_v2(source)
    plan_checks = frozenset(str(item["check_id"]) for item in source["qa_checks"])
    _require_feedback_free_values_v2(
        causal_values, source_rel, head, qa_primary_inputs, plan_checks
    )
    if _report_body_structure_is_ambiguous(causal_values):
        raise _fail("REPORT_SECTION_AMBIGUOUS")
    if set(source["nonclaims"]) != set(NONCLAIM_TEXT_V2):
        raise _fail("SOURCE_SCHEMA_INVALID")
    # The acceptance-map pair (B-1). Before it exists, its --acceptance-map write reads the
    # source without it; every other rule applies unchanged.
    acceptance_map_request = _acceptance_map_request(source)
    if pending_map_pair:
        if acceptance_map_request is None:
            raise _fail("ACCEPTANCE_MAP_NOT_REQUESTED")
        source = _without_acceptance_map(source, acceptance_map_request)
    report_path, manifest_path = _derived_paths_v2(str(source["change_id"]))

    evidence: list[tuple[str, FileSnapshot]] = []
    bindings: dict[str, FileSnapshot] = {}
    evidence_paths: set[str] = set()
    for item in source["evidence_inputs"]:
        binding = item["binding"]
        rel = _canonical_relative_path(item["path"])
        if binding in bindings or rel in evidence_paths:
            raise _fail("EVIDENCE_BINDING_AMBIGUOUS")
        _require_admitted_causal_input(rel)
        snapshot = (
            governance.decision_record
            if rel == GOVERNANCE_DECISION_RECORD_REL
            else capture(rel, remaining_input_bytes)
        )
        remaining_input_bytes -= len(snapshot.payload)
        bindings[binding] = snapshot
        evidence_paths.add(rel)
        evidence.append((binding, snapshot))

    causal_paths = {SCHEMA_V2_REL, source_rel, *evidence_paths}
    if len(causal_paths) != 2 + len(evidence):
        raise _fail("INPUT_COLLISION")
    if report_path in causal_paths or manifest_path in causal_paths:
        raise _fail("OUTPUT_COLLISION")
    _require_v2_semantics(source, bindings, report_path, manifest_path, tree)
    if verify_canon:
        _require_canon_names_v2(source, context, store, tree)

    # Each QA ledger entry's primary must be tracked and agree with the ledger (PO-35-5).
    ledger_rel = _supporting_paths_v2(str(source["change_id"]))["qa_step_logs_manifest"]
    ledger = _qa_ledger(
        next(s for s in bindings.values() if s.rel == ledger_rel).payload, str(source["change_id"]).lower()
    )
    # A QA primary path the refusal would otherwise reject stands only as a primary the ledger
    # records (HDE Build Notes 2.31, B-4).
    recorded = {entry["log_path"] for entry in ledger.values()}
    if any(
        FEEDBACK_DEPENDENCY_RE.search(path) is not None and path not in recorded
        for path in qa_primary_inputs
    ):
        raise _fail("FEEDBACK_DEPENDENCY_PROHIBITED")
    crd = CHANGE_RE.fullmatch(str(source["change_id"])).group("crd") is not None  # type: ignore[union-attr]
    qa_primaries: list[FileSnapshot] = []
    for check_id, entry in sorted(ledger.items()):
        primary_rel = entry["log_path"]
        if primary_rel not in tree:
            raise _fail("QA_LEDGER_INVALID")
        _require_admitted_causal_input(primary_rel)
        primary = capture(primary_rel, remaining_input_bytes)
        remaining_input_bytes -= len(primary.payload)
        if _primary_identity(primary.payload, primary_rel, crd=crd) != (check_id, entry["status"]):
            raise _fail("QA_LEDGER_INVALID")
        qa_primaries.append(primary)

    acceptance_map: tuple[tuple[str, bytes], ...] = ()
    if acceptance_map_request is not None:
        rendered = _render_acceptance_map_v2(
            _strict_json(source_input.payload, code="SOURCE_JSON_INVALID"),
            source_rel,
            source_input,
            evidence,
            ledger,
            acceptance_map_request,
        )
        if not pending_map_pair and any(
            bindings[binding].payload != rendered[rel]
            for binding, rel in acceptance_map_request.values()
        ):
            raise _fail("ACCEPTANCE_MAP_STALE")
        acceptance_map = tuple(sorted(rendered.items()))
    if _head(context, store) != head:
        raise _fail("GIT_HEAD_CHANGED")
    model = CandidateModelV2(
        source=source,
        source_path=source_rel,
        source_input=source_input,
        schema_input=schema_input,
        evidence_inputs=tuple(sorted(evidence, key=lambda item: (item[0], item[1].rel))),
        report_path=report_path,
        manifest_path=manifest_path,
        qa_primaries=tuple(qa_primaries),
        governance=governance,
        acceptance_map=acceptance_map,
    )
    if committed_tree is not None:
        # Nothing was read from the working tree, so there is nothing to re-verify there.
        return model, ()
    snapshots = (
        source_input,
        # Governance documents come from the governance commit, not the working tree.
        *(
            snapshot
            for _, snapshot in model.evidence_inputs
            if snapshot.rel != GOVERNANCE_DECISION_RECORD_REL
        ),
        *model.qa_primaries,
    )
    return model, snapshots


def _render_candidate_v2(model: CandidateModelV2) -> dict[str, bytes]:
    source = model.source
    bindings = dict(model.evidence_inputs)

    # Each binding's digest is listed once under "Source bindings".
    def bound(binding: str) -> str:
        return f"`{binding}` (`{bindings[binding].rel}`)"

    def section(heading: str, body: Sequence[str], empty: str) -> list[str]:
        return ["", f"## {heading}", "", *(body or [f"- {empty}"])]

    def basis(item: Mapping[str, Any]) -> str:
        return ", ".join(
            [bound(binding) for binding in item["evidence_bindings"]]
            + [f"record {record}" for record in item.get("evidence_records", [])]
        )

    criteria = {str(item["check_id"]): list(item["criteria"]) for item in source["qa_checks"]}

    decision = source["closure_decision"]
    planning = source["planning_records"]
    lines = [
        f"# {source['change_id']} Close Report",
        "",
        "This close report is derived only from exact tracked repository inputs.",
        "",
        f"## {QA_RAILS_HEADING}",
        "",
        "- Close mutation set rails: closed (`ALLOW_NETWORK=0`, `APP_ENV=dev`, "
        "`LANG=C`, `LC_ALL=C`, `SAFE_MODE=1`, `TZ=UTC`); the writer refuses any "
        "other posture.",
        f"- Closure decision: {decision['decision']}",
        f"- Decision posture: {DECISION_POSTURE_TEXT[decision['posture']]}",
        "",
        "## Acceptance and evidence pointers",
        "",
        *(f"- `{pointer}`" for pointer in source["pointers"]),
        "",
        "## Exact-source acceptance",
        "",
        f"Requirement source: {planning['specification']}. Each criterion is one of "
        "its requirement IDs, as the candidate source records them: "
        + ", ".join(f"`{identifier}`" for identifier in source["requirement_ids"])
        + "; criterion text is not copied.",
        "",
        f"Implementation plan: {planning['implementation_plan']}.",
        "",
        f"Authorized decision: the QA report {planning['qa_report']}, verdict "
        f"`{source['qa_verdict']}`. Each MET criterion binds the primary of a PASS check "
        "whose QA plan mapping names it"
        # Said only by a pack that uses it, so every other pack keeps its bytes (B-1).
        + (
            "; one that the QA plan maps to no check was not tested by QA and rests on the "
            "accepted delivery records its line names"
            if any("delivery_records" in item for item in source["acceptance"])
            else ""
        )
        + ".",
        "",
    ]
    for item in source["acceptance"]:
        evidence = ", ".join(bound(binding) for binding in item["evidence_bindings"])
        records = "; ".join(item.get("delivery_records", ()))
        lines.append(
            f"- `{item['criterion_id']}`: {item['result']}; evidence {evidence}; "
            + (f"accepted delivery records: {records}; " if records else "")
            + f"limitation: {item['limitation']}"
        )
    lines.extend(
        section(
            "Coverage versus the QA plan",
            [
                f"QA plan: {planning['qa_plan']}. Each planned check, in plan order, with "
                "the criteria its mapping names, its QA ledger status as a coverage status "
                "and its closeout impact.",
                "",
                *(
                    f"- {number}. `{check}` ("
                    + (", ".join(f"`{c}`" for c in criteria[check]) or "no criteria")
                    + f"): {status}; closeout impact: {impact}"
                    for number, (check, status, impact) in enumerate(
                        _qa_coverage_v2(source, bindings), start=1
                    )
                ),
            ],
            "None.",
        )
    )
    lines.extend(
        section(
            "Delivered scope",
            [f"- {item}" for item in source["deliverables"]],
            "None.",
        )
    )
    lines.extend(
        section(
            "PR-to-deliverable allocation",
            [f"- `{item['slice']}`: {item['deliverable']}" for item in source["allocation"]],
            "None.",
        )
    )
    lines.extend(
        section(
            "Reuse boundary",
            [f"- {item}" for item in source["reuse_boundary"]],
            "None recorded.",
        )
    )
    deferrals = []
    for item in source["deferrals"]:
        if "drain_target" in item:
            deferrals.append(
                f"- `{item['id']}`: drain target register {item['drain_target']['register']}, "
                f"section {item['drain_target']['heading']}"
            )
        else:
            deferrals.append(
                f"- `{item['id']}`: ADR status {item['adr_status']}; rationale: "
                f"{item['rationale']}"
            )
    lines.extend(section("Deferrals", deferrals, "None."))
    statements = [
        f"- Affected PF canon homes: {'; '.join(item['canon_homes'])}. Locators: "
        f"{'; '.join(item['locators'])}. Current canon posture: "
        f"{item['current_posture']}. Supported later-drain action: `{item['action']}`. "
        f"Drain readiness: `{item['readiness']}`. Evidence basis: "
        f"{basis(item)}. "
        f"Close expectation: {item['close_expectation']}"
        for item in source["later_drain_statements"]
    ]
    lines.extend(section("Later-drain PF-canon update statements", statements, "None."))
    lines.append(
        "- Later-drain statements are support records for future canon maintenance; "
        "they are not prerequisites, required checks, acceptance conditions or "
        "blockers of this close."
    )
    # HDE Governance's literal `ADR status line:` field for a TI item (PO-35-11).
    issues = [f"- {item['id']} ADR status line: {item['adr_status']}" for item in source["tracked_issues"]]
    lines.extend(
        section("Tracked-issue closeout mapping", issues, "No TI item is cited by this change.")
    )
    adr_lines: list[str] = []
    for item in source["adr_block"]["decisions"]:
        adr_lines.extend(
            (
                f"- ADR — {item['label']}: {item['statement']}",
                f"  - Decision point: {item['decision_point']}",
                *(
                    [f"  - Options considered: {'; '.join(item['options_considered'])}"]
                    if item["options_considered"]
                    else []
                ),
                f"  - Bounding PF canon: {'; '.join(item['bounding_canon'])}",
                f"  - Final decision: {item['final_decision']}",
                "  - Future work: "
                + ("canonical" if item["scope"] == "canonical" else "change-specific only"),
                "  - Doc Delta targets: "
                + ("; ".join(item["doc_delta_targets"]) or "None"),
            )
        )
    override = source["adr_block"].get("closure_override")
    if override is not None:
        adr_lines.append(f"- ADR — Closure override: {override['label']}")
        adr_lines.extend(
            f"  - Accepted gap `{gap['check_id']}`: {gap['gap']}; evidence basis "
            f"{', '.join(bound(binding) for binding in gap['evidence_bindings'])}; "
            f"drain targets {'; '.join(gap['drain_targets'])}"
            for gap in override["accepted_gaps"]
        )
    lines.extend(section("ADR block", adr_lines, "None."))
    lines.extend(
        section(
            "Follow-ups",
            [f"- {item}" for item in source["follow_ups"]],
            "None; the decision is SATISFIED.",
        )
    )
    lines.extend(
        section(
            "Superseded artifacts",
            [
                f"- {bound(item['binding']) if 'binding' in item else item['record']}: "
                f"{item['evidence_change']}"
                for item in source["superseded"]
            ],
            "None.",
        )
    )
    qa_rca = source["qa_rca"]
    rca = (
        [f"- External QA RCA: {bound(qa_rca['binding'])}"]
        if "binding" in qa_rca
        else [f"- {line}" for line in qa_rca["summary_lines"]]
    )
    lines.extend(section("QA RCA and Doc Delta summary", rca, "None."))
    lines.extend(
        (
            "",
            "## Key outputs",
            "",
            f"The close-pack manifest `{model.manifest_path}` `key_outputs` map is the "
            "binding authority for primary artifacts and their canonical paths-of-record.",
            "",
            *(f"- `{key}`: `{value}`" for key, value in sorted(source["key_outputs"].items())),
            "",
            "## Close-pack verification",
            "",
            f"- The close report `{model.report_path}` and close manifest "
            f"`{model.manifest_path}` are written at their canonical filenames; check "
            "mode accepts them only as one committed pair equal to a fresh derivation "
            "from the bound inputs.",
            "",
            "## Source bindings",
            "",
        )
    )
    for label, snapshot in (
        ("Candidate source", model.source_input),
        ("Candidate-source schema", model.schema_input),
    ):
        lines.append(
            f"- {label}: `{snapshot.rel}` "
            f"(`sha256={_sha256(snapshot.payload)}`, `size_bytes={len(snapshot.payload)}`)"
        )
    for binding, snapshot in model.evidence_inputs:
        lines.append(
            f"- Evidence `{binding}`: `{snapshot.rel}` "
            f"(`sha256={_sha256(snapshot.payload)}`, `size_bytes={len(snapshot.payload)}`)"
        )
    for snapshot in model.qa_primaries:
        lines.append(
            f"- QA primary: `{snapshot.rel}` "
            f"(`sha256={_sha256(snapshot.payload)}`, `size_bytes={len(snapshot.payload)}`)"
        )
    nonclaim_codes = sorted(source["nonclaims"])
    lines.extend(("", "## Explicit nonclaims", ""))
    lines.extend(f"- {NONCLAIM_TEXT_V2[code]}" for code in nonclaim_codes)
    lines.append(f"- {NONCLAIM_FIXED_V2}")
    report = ("\n".join(lines) + "\n").encode("utf-8")

    manifest = {
        "change_id": source["change_id"],
        "closure_decision": dict(decision),
        "governance": _governance_manifest_block(model.governance),
        "inputs": {
            "candidate_source": _binding(model.source_input),
            "evidence": [
                {"binding": binding, **_binding(snapshot)}
                for binding, snapshot in model.evidence_inputs
            ],
            "qa_primaries": [_binding(snapshot) for snapshot in model.qa_primaries],
            "schema": _binding(model.schema_input),
        },
        "key_outputs": dict(source["key_outputs"]),
        "nonclaims": [
            {"code": code, "statement": NONCLAIM_TEXT_V2[code]} for code in nonclaim_codes
        ],
        "outputs": {
            "close_manifest": {"path": model.manifest_path},
            "close_report": {
                "path": model.report_path,
                "sha256": _sha256(report),
                "size_bytes": len(report),
            },
        },
        "schema_version": MANIFEST_SCHEMA_VERSION_V2,
    }
    return {
        model.manifest_path: _canonical_json(manifest),
        model.report_path: report,
    }


def _verify_snapshots(
    root: Path,
    context: GitContext,
    head: str,
    snapshots: Sequence[FileSnapshot],
) -> None:
    store = _GitObjectStore(context)
    if _head(context, store) != head:
        raise _fail("GIT_HEAD_CHANGED")
    tree = _tree_entries(context, store)
    for snapshot in snapshots:
        entry = _require_tracked_regular(tree, snapshot.rel)
        payload, fingerprint = _stable_read(
            root, snapshot.rel, max_bytes=MAX_WORKTREE_FILE_BYTES
        )
        if (
            entry.object_id != snapshot.object_id
            or payload != snapshot.payload
            or fingerprint != snapshot.fingerprint
        ):
            raise _fail("INPUT_CHANGED")
        if payload != _git_blob_payload(context, entry.object_id, store):
            raise _fail("INPUT_HEAD_MISMATCH")
    if _head(context, store) != head:
        raise _fail("GIT_HEAD_CHANGED")


def _repository_metadata(
    root: Path,
) -> dict[str, tuple[int, int, int, int, int, int, int]]:
    result: dict[str, tuple[int, int, int, int, int, int, int]] = {}

    def record(rel: str, metadata: os.stat_result) -> None:
        result[rel] = (
            metadata.st_mode,
            metadata.st_size,
            metadata.st_atime_ns,
            metadata.st_mtime_ns,
            metadata.st_ctime_ns,
            metadata.st_dev,
            metadata.st_ino,
        )

    def walk(directory: Path, prefix: PurePosixPath) -> None:
        nofollow = getattr(os, "O_NOFOLLOW", 0)
        directory_flag = getattr(os, "O_DIRECTORY", 0)
        noatime = getattr(os, "O_NOATIME", 0)
        if not nofollow or not directory_flag or not noatime:
            raise _fail("NOFOLLOW_UNAVAILABLE")
        try:
            directory_fd = os.open(
                directory,
                os.O_RDONLY | directory_flag | nofollow | noatime,
            )
        except OSError as exc:
            raise _fail("REPOSITORY_METADATA_UNAVAILABLE") from exc
        try:
            entries = sorted(
                (
                    (
                        name,
                        os.stat(name, dir_fd=directory_fd, follow_symlinks=False),
                    )
                    for name in os.listdir(directory_fd)
                ),
                key=lambda item: item[0],
            )
        except OSError as exc:
            raise _fail("REPOSITORY_METADATA_UNAVAILABLE") from exc
        finally:
            os.close(directory_fd)
        for name, metadata in entries:
            if not prefix.parts and name == ".git":
                continue
            rel = prefix / name
            record(rel.as_posix(), metadata)
            if stat.S_ISDIR(metadata.st_mode):
                walk(directory / name, rel)

    record(".", root.stat())
    walk(root, PurePosixPath())
    return result


def _metadata_matches_with_symlink_atime_exemption(
    before: Mapping[str, tuple[int, int, int, int, int, int, int]],
    after: Mapping[str, tuple[int, int, int, int, int, int, int]],
    tree: Mapping[str, GitTreeEntry],
) -> bool:
    if set(before) != set(after):
        return False
    for rel, prior in before.items():
        current = after[rel]
        if current == prior:
            continue
        entry = tree.get(rel)
        if (
            entry is None
            or entry.mode != "120000"
            or current[2] < prior[2]
            or prior[:2] + prior[3:] != current[:2] + current[3:]
        ):
            return False
    return True


def _metadata_matches_with_authorized_write_changes(
    before: Mapping[str, tuple[int, int, int, int, int, int, int]],
    after: Mapping[str, tuple[int, int, int, int, int, int, int]],
    tree: Mapping[str, GitTreeEntry],
    mutable_paths: set[str],
    parent_paths: set[str],
) -> bool:
    for rel in parent_paths:
        prior = before.get(rel)
        current = after.get(rel)
        if prior is None or current is None:
            return False
        # Publication may change the containing directory's entry-allocation
        # size, mtime, and ctime.  Its mode, atime, device, inode, and path
        # identity remain protected; this is not a general timestamp exemption.
        if (prior[0], prior[2], *prior[5:]) != (
            current[0],
            current[2],
            *current[5:],
        ):
            return False
    excluded = mutable_paths | parent_paths
    filtered_before = {
        rel: values for rel, values in before.items() if rel not in excluded
    }
    filtered_after = {
        rel: values for rel, values in after.items() if rel not in excluded
    }
    return _metadata_matches_with_symlink_atime_exemption(
        filtered_before,
        filtered_after,
        tree,
    )


def _git_blob_id(payload: bytes, algorithm: str) -> str:
    try:
        digest = hashlib.new(algorithm)
    except ValueError as exc:
        raise _fail("GIT_OBJECT_FORMAT_UNSUPPORTED") from exc
    digest.update(f"blob {len(payload)}\0".encode("ascii"))
    digest.update(payload)
    return digest.hexdigest()


def _index_entries(context: GitContext, algorithm: str) -> dict[str, GitIndexEntry]:
    index_path = context.git_dir / "index"
    payload, _ = _stable_absolute_read(index_path, max_bytes=MAX_GIT_PACK_BYTES)
    digest_size = hashlib.new(algorithm).digest_size
    if len(payload) < 12 + digest_size or payload[:4] != b"DIRC":
        raise _fail("GIT_INDEX_INVALID")
    content, checksum = payload[:-digest_size], payload[-digest_size:]
    if hashlib.new(algorithm, content).digest() != checksum:
        raise _fail("GIT_INDEX_INVALID")
    version, count = struct.unpack(">II", content[4:12])
    if version not in {2, 3}:
        raise _fail("GIT_INDEX_UNSUPPORTED")

    entries: dict[str, GitIndexEntry] = {}
    offset = 12
    previous_path_bytes: bytes | None = None
    try:
        for _ in range(count):
            start = offset
            fixed_size = 40 + digest_size + 2
            if offset + fixed_size > len(content):
                raise _fail("GIT_INDEX_INVALID")
            cached = struct.unpack(">10I", content[offset : offset + 40])
            offset += 40
            object_id = content[offset : offset + digest_size].hex()
            offset += digest_size
            flags = struct.unpack(">H", content[offset : offset + 2])[0]
            offset += 2
            if flags & 0x3000 or flags & 0x8000:
                raise _fail("GIT_INDEX_DIRTY")
            if flags & 0x4000:
                if version < 3 or offset + 2 > len(content):
                    raise _fail("GIT_INDEX_INVALID")
                extended_flags = struct.unpack(">H", content[offset : offset + 2])[0]
                offset += 2
                if extended_flags:
                    raise _fail("GIT_INDEX_DIRTY")
            declared_length = flags & 0x0FFF
            terminator = content.find(b"\0", offset)
            if terminator < 0:
                raise _fail("GIT_INDEX_INVALID")
            path_bytes = content[offset:terminator]
            if declared_length != min(len(path_bytes), 0x0FFF):
                raise _fail("GIT_INDEX_INVALID")
            if previous_path_bytes is not None and path_bytes <= previous_path_bytes:
                raise _fail("GIT_INDEX_INVALID")
            previous_path_bytes = path_bytes
            path = os.fsdecode(path_bytes)
            entry_end = terminator + 1
            padding = (8 - ((entry_end - start) % 8)) % 8
            if any(content[entry_end : entry_end + padding]):
                raise _fail("GIT_INDEX_INVALID")
            offset = entry_end + padding
            if path in entries or not path:
                raise _fail("GIT_INDEX_INVALID")
            mode = f"{cached[6]:o}"
            entries[path] = GitIndexEntry(
                mode=mode,
                object_id=object_id,
                ctime_seconds=cached[0],
                ctime_nanoseconds=cached[1],
                mtime_seconds=cached[2],
                mtime_nanoseconds=cached[3],
                device=cached[4],
                inode=cached[5],
                uid=cached[7],
                gid=cached[8],
                size=cached[9],
            )
    except (UnicodeDecodeError, struct.error, ValueError) as exc:
        raise _fail("GIT_INDEX_INVALID") from exc
    while offset < len(content):
        if offset + 8 > len(content):
            raise _fail("GIT_INDEX_INVALID")
        signature = content[offset : offset + 4]
        extension_size = int.from_bytes(content[offset + 4 : offset + 8], "big")
        offset += 8
        extension_end = offset + extension_size
        if (
            extension_end > len(content)
            or len(signature) != 4
            or not 65 <= signature[0] <= 90
        ):
            raise _fail("GIT_INDEX_UNSUPPORTED")
        offset = extension_end
    if offset != len(content):
        raise _fail("GIT_INDEX_INVALID")
    return entries


# HDE-CRD-0005 S10: an untracked path that the `.gitignore` files tracked at the checked commit
# ignore is not a change.  The rules are read from the object store, never from the working tree
# or from any git configuration (`.git/info/exclude`, `core.excludesFile`, global or system
# excludes), so no local setting can hide a change.  Only the pattern forms the repository uses
# are implemented: comments, blank lines, `*` globs, trailing-slash directory patterns, and
# leading-slash and inner-slash anchors.  Any other form, or an ignore file that is not a regular
# ASCII blob, turns every exclusion off, so every untracked path counts (fail closed).
_IGNORE_FILE_NAME = ".gitignore"
_IGNORE_BODY_RE = re.compile(r"[A-Za-z0-9._*-]+(?:/[A-Za-z0-9._*-]+)*")


@dataclass(frozen=True)
class _IgnoreRule:
    base: str
    expression: re.Pattern[str]
    anchored: bool
    directory_only: bool


def _ignore_rule(base: str, line: str) -> _IgnoreRule | None:
    """One supported rule line, or None when the line uses a form this matcher does not implement."""
    directory_only = line.endswith("/")
    body = line[:-1] if directory_only else line
    leading_slash = body.startswith("/")
    if leading_slash:
        body = body[1:]
    if (
        "**" in body
        or _IGNORE_BODY_RE.fullmatch(body) is None
        or any(part in {".", ".."} for part in body.split("/"))
    ):
        return None
    expression = re.compile(
        "".join("[^/]*" if character == "*" else re.escape(character) for character in body)
    )
    return _IgnoreRule(base, expression, leading_slash or "/" in body, directory_only)


def _ignore_rules(
    context: GitContext, store: _GitObjectStore, tree: Mapping[str, GitTreeEntry]
) -> tuple[_IgnoreRule, ...] | None:
    """The rules of every `.gitignore` tracked at the checked commit, or None if any is unsupported."""
    rules: list[_IgnoreRule] = []
    for rel, entry in sorted(tree.items()):
        path = PurePosixPath(rel)
        if path.name != _IGNORE_FILE_NAME:
            continue
        if entry.object_type != "blob" or entry.mode not in REGULAR_GIT_MODES:
            return None
        try:
            text = _git_blob_payload(context, entry.object_id, store).decode("ascii")
        except UnicodeDecodeError:
            return None
        base = "" if path.parent == PurePosixPath(".") else path.parent.as_posix()
        for line in text.split("\n"):
            if not line or line.startswith("#"):
                continue
            rule = _ignore_rule(base, line)
            if rule is None:
                return None
            rules.append(rule)
    return tuple(rules)


def _ignored(rules: Sequence[_IgnoreRule], rel: str, is_directory: bool) -> bool:
    """Whether the rules ignore `rel` or one of its ancestor directories, as git decides it."""
    parts = rel.split("/")
    for depth in range(1, len(parts) + 1):
        prefix = "/".join(parts[:depth])
        prefix_is_directory = depth < len(parts) or is_directory
        for rule in rules:
            if rule.directory_only and not prefix_is_directory:
                continue
            if rule.base:
                if not prefix.startswith(rule.base + "/"):
                    continue
                relative = prefix[len(rule.base) + 1 :]
            else:
                relative = prefix
            subject = relative if rule.anchored else relative.rsplit("/", 1)[-1]
            if rule.expression.fullmatch(subject):
                return True
    return False


def _worktree_changes(root: Path, context: GitContext) -> set[str]:
    store = _GitObjectStore(context)
    head = _head(context, store)
    tree = _tree_entries(context, store)
    try:
        algorithm = _object_algorithm(head)
        index = _index_entries(context, algorithm)
    except ClosePackError as exc:
        raise _fail("GIT_CLEAN_STATE_UNAVAILABLE") from exc
    if algorithm not in {"sha1", "sha256"}:
        raise _fail("GIT_OBJECT_FORMAT_UNSUPPORTED")

    metadata = _repository_metadata(root)
    file_paths = {
        rel
        for rel, values in metadata.items()
        if rel != "." and not stat.S_ISDIR(values[0])
    }
    directory_paths = {
        rel
        for rel, values in metadata.items()
        if rel != "." and stat.S_ISDIR(values[0])
    }
    tracked_directories = {
        PurePosixPath(path).parents[index].as_posix()
        for path in tree
        for index in range(len(PurePosixPath(path).parents) - 1)
    }
    tree_paths = set(tree)
    index_paths = set(index)
    changes = tree_paths ^ index_paths
    for rel in tree_paths & index_paths:
        entry = tree[rel]
        if (index[rel].mode, index[rel].object_id) != (entry.mode, entry.object_id):
            changes.add(rel)
    untracked = (file_paths - set(tree)) | (directory_paths - tracked_directories)
    rules = _ignore_rules(context, store, tree)
    if rules:
        # An ignored path that is a case alias of a tracked path stays a change, as before.
        tracked_folded = {path.casefold() for path in tree_paths | tracked_directories}
        untracked = {
            rel
            for rel in untracked
            if rel.casefold() in tracked_folded
            or not _ignored(rules, rel, stat.S_ISDIR(metadata[rel][0]))
        }
    changes.update(untracked)
    for rel, entry in tree.items():
        values = metadata.get(rel)
        if values is None:
            changes.add(rel)
            continue
        mode = values[0]
        try:
            if entry.object_type != "blob":
                changes.add(rel)
            elif entry.mode in REGULAR_GIT_MODES and stat.S_ISREG(mode):
                payload, _ = _stable_read(
                    root, rel, max_bytes=MAX_WORKTREE_FILE_BYTES
                )
                worktree_mode = "100755" if stat.S_IMODE(mode) & 0o111 else "100644"
                if (
                    worktree_mode != entry.mode
                    or _git_blob_id(payload, algorithm) != entry.object_id
                ):
                    changes.add(rel)
            elif entry.mode == "120000" and stat.S_ISLNK(mode):
                target = _stable_symlink_read(root, rel)
                expected_target = _git_blob_payload(
                    context,
                    entry.object_id,
                    store,
                )
                if target != expected_target:
                    changes.add(rel)
            else:
                changes.add(rel)
        except (ClosePackError, OSError):
            raise
    return changes


def _require_index_matches_head(
    context: GitContext,
    tree: Mapping[str, GitTreeEntry],
    store: _GitObjectStore,
) -> None:
    try:
        algorithm = _object_algorithm(_head(context, store))
        index = _index_entries(context, algorithm)
    except ClosePackError as exc:
        raise _fail("GIT_CLEAN_STATE_UNAVAILABLE") from exc
    if set(index) != set(tree):
        raise _fail("GIT_INDEX_DIRTY")
    for rel, entry in tree.items():
        if (index[rel].mode, index[rel].object_id) != (
            entry.mode,
            entry.object_id,
        ):
            raise _fail("GIT_INDEX_DIRTY")


def _git_control_paths(context: GitContext) -> tuple[Path, ...]:
    _verify_git_context(context)
    git_dir = context.git_dir
    common_dir = context.common_dir
    paths = {
        git_dir / "HEAD",
        git_dir / "commondir",
        git_dir / "gitdir",
        git_dir / "index",
        git_dir / "logs/HEAD",
        common_dir / "config",
        common_dir / "packed-refs",
    }
    try:
        _resolve_head_oid(context, paths)
    except ClosePackError as exc:
        raise _fail("GIT_CONTROL_STATE_UNAVAILABLE") from exc
    return tuple(sorted(paths))


def _stable_absolute_read(
    path: Path, *, max_bytes: int | None = None
) -> tuple[bytes, os.stat_result]:
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    noatime = getattr(os, "O_NOATIME", 0)
    if not nofollow or not noatime:
        raise _fail("NONWRITING_READ_UNAVAILABLE")
    try:
        descriptor = os.open(path, os.O_RDONLY | nofollow | noatime)
    except OSError as exc:
        raise _fail("GIT_CONTROL_STATE_UNAVAILABLE") from exc
    try:
        before = os.fstat(descriptor)
        if not stat.S_ISREG(before.st_mode):
            raise _fail("GIT_CONTROL_STATE_UNAVAILABLE")
        if max_bytes is not None and before.st_size > max_bytes:
            raise _fail("GIT_CONTROL_STATE_UNAVAILABLE")
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = os.read(descriptor, 1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if max_bytes is not None and total > max_bytes:
                raise _fail("GIT_CONTROL_STATE_UNAVAILABLE")
            chunks.append(chunk)
        payload = b"".join(chunks)
        after = os.fstat(descriptor)
    finally:
        os.close(descriptor)
    try:
        linked = path.lstat()
    except OSError as exc:
        raise _fail("GIT_CONTROL_STATE_UNAVAILABLE") from exc
    if (
        not stat.S_ISREG(linked.st_mode)
        or _fingerprint(before) != _fingerprint(after)
        or _fingerprint(after) != _fingerprint(linked)
        or len(payload) != after.st_size
    ):
        raise _fail("GIT_CONTROL_STATE_CHANGED")
    return payload, after


def _git_control_state(
    paths: Sequence[Path],
) -> dict[str, tuple[int, int, int, int, int, int, int, str] | None]:
    result: dict[str, tuple[int, int, int, int, int, int, int, str] | None] = {}
    for path in paths:
        try:
            metadata = path.lstat()
        except FileNotFoundError:
            result[str(path)] = None
            continue
        except OSError as exc:
            raise _fail("GIT_CONTROL_STATE_UNAVAILABLE") from exc
        if not stat.S_ISREG(metadata.st_mode) or stat.S_ISLNK(metadata.st_mode):
            raise _fail("GIT_CONTROL_STATE_UNAVAILABLE")
        payload, stable = _stable_absolute_read(path)
        result[str(path)] = (
            stable.st_mode,
            stable.st_size,
            stable.st_atime_ns,
            stable.st_mtime_ns,
            stable.st_ctime_ns,
            stable.st_dev,
            stable.st_ino,
            _sha256(payload),
        )
    return result


def _require_output_case_unambiguous(
    tree: Mapping[str, GitTreeEntry], rel: str
) -> None:
    aliases = [path for path in tree if path.casefold() == rel.casefold()]
    if any(path != rel for path in aliases):
        raise _fail("OUTPUT_CASE_AMBIGUOUS")


def _validate_output_target(root: Path, rel: str) -> OutputPreimage:
    _canonical_relative_path(rel, code="OUTPUT_PATH_INVALID")
    target = root / rel
    current = target.parent
    while current != root:
        try:
            metadata = current.lstat()
        except OSError as exc:
            raise _fail("OUTPUT_PARENT_UNAVAILABLE") from exc
        if not stat.S_ISDIR(metadata.st_mode) or stat.S_ISLNK(metadata.st_mode):
            raise _fail("OUTPUT_PARENT_ALIASED")
        current = current.parent
    try:
        metadata = target.lstat()
    except FileNotFoundError:
        return OutputPreimage(False, b"", OUTPUT_MODE, 0, 0, None)
    except OSError as exc:
        raise _fail("OUTPUT_TARGET_UNAVAILABLE") from exc
    if not stat.S_ISREG(metadata.st_mode) or stat.S_ISLNK(metadata.st_mode):
        raise _fail("OUTPUT_TARGET_NOT_REGULAR")
    payload, fingerprint = _stable_read(root, rel, max_bytes=MAX_OUTPUT_BYTES)
    return OutputPreimage(
        True,
        payload,
        stat.S_IMODE(metadata.st_mode),
        metadata.st_atime_ns,
        metadata.st_mtime_ns,
        fingerprint,
    )


def _directory_case_matches(parent_fd: int, expected: str) -> list[str]:
    try:
        return sorted(
            name for name in os.listdir(parent_fd) if name.casefold() == expected.casefold()
        )
    except OSError as exc:
        raise _fail("OUTPUT_PARENT_UNAVAILABLE") from exc


def _stable_anchored_read(
    parent_fd: int, name: str, *, max_bytes: int = MAX_OUTPUT_BYTES
) -> tuple[bytes, os.stat_result]:
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    noatime = getattr(os, "O_NOATIME", 0)
    if not nofollow or not noatime or os.open not in os.supports_dir_fd:
        raise _fail("NONWRITING_READ_UNAVAILABLE")
    try:
        descriptor = os.open(
            name,
            os.O_RDONLY | nofollow | noatime | getattr(os, "O_NONBLOCK", 0),
            dir_fd=parent_fd,
        )
    except OSError as exc:
        raise _fail("OUTPUT_TARGET_UNAVAILABLE") from exc
    try:
        before = os.fstat(descriptor)
        if not stat.S_ISREG(before.st_mode):
            raise _fail("OUTPUT_TARGET_NOT_REGULAR")
        if before.st_size > max_bytes:
            raise _fail("OUTPUT_TOO_LARGE")
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = os.read(descriptor, 1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise _fail("OUTPUT_TOO_LARGE")
            chunks.append(chunk)
        payload = b"".join(chunks)
        after = os.fstat(descriptor)
    finally:
        os.close(descriptor)
    try:
        linked = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
    except OSError as exc:
        raise _fail("OUTPUT_TARGET_UNAVAILABLE") from exc
    if (
        not stat.S_ISREG(linked.st_mode)
        or _fingerprint(before) != _fingerprint(after)
        or _fingerprint(after) != _fingerprint(linked)
        or len(payload) != after.st_size
    ):
        raise _fail("OUTPUT_TARGET_CHANGED")
    return payload, after


def _open_output_anchor(root: Path, rel: str) -> OutputAnchor:
    _canonical_relative_path(rel, code="OUTPUT_PATH_INVALID")
    parts = PurePosixPath(rel).parts
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    directory = getattr(os, "O_DIRECTORY", 0)
    noatime = getattr(os, "O_NOATIME", 0)
    if (
        not nofollow
        or not directory
        or not noatime
        or os.open not in os.supports_dir_fd
    ):
        raise _fail("NONWRITING_READ_UNAVAILABLE")
    descriptors: list[int] = []
    try:
        root_fd = os.open(root, os.O_RDONLY | directory | nofollow | noatime)
        descriptors.append(root_fd)
        parent_fd = root_fd
        for part in parts[:-1]:
            matches = _directory_case_matches(parent_fd, part)
            if matches != [part]:
                code = "OUTPUT_PARENT_UNAVAILABLE" if not matches else "OUTPUT_CASE_AMBIGUOUS"
                raise _fail(code)
            child_fd = os.open(
                part,
                os.O_RDONLY | directory | nofollow | noatime,
                dir_fd=parent_fd,
            )
            descriptors.append(child_fd)
            metadata = os.fstat(child_fd)
            if not stat.S_ISDIR(metadata.st_mode):
                raise _fail("OUTPUT_PARENT_ALIASED")
            parent_fd = child_fd

        name = parts[-1]
        target_matches = _directory_case_matches(parent_fd, name)
        if target_matches not in ([], [name]):
            raise _fail("OUTPUT_CASE_AMBIGUOUS")
        if target_matches:
            metadata = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
            if not stat.S_ISREG(metadata.st_mode) or stat.S_ISLNK(metadata.st_mode):
                raise _fail("OUTPUT_TARGET_NOT_REGULAR")
            payload, stable = _stable_anchored_read(parent_fd, name)
            preimage = OutputPreimage(
                True,
                payload,
                stat.S_IMODE(stable.st_mode),
                stable.st_atime_ns,
                stable.st_mtime_ns,
                _fingerprint(stable),
            )
        else:
            preimage = OutputPreimage(False, b"", OUTPUT_MODE, 0, 0, None)

        parent_metadata = os.fstat(parent_fd)
        retained_fd = os.dup(parent_fd)
        anchor = OutputAnchor(
            rel=rel,
            parent_path=root.joinpath(*parts[:-1]),
            parent_fd=retained_fd,
            parent_device=parent_metadata.st_dev,
            parent_inode=parent_metadata.st_ino,
            name=name,
            preimage=preimage,
        )
    except ClosePackError:
        raise
    except OSError as exc:
        raise _fail("OUTPUT_PARENT_UNAVAILABLE") from exc
    finally:
        for descriptor in reversed(descriptors):
            os.close(descriptor)
    return anchor


def _verify_anchor_parent(anchor: OutputAnchor) -> None:
    try:
        opened = os.fstat(anchor.parent_fd)
        current = anchor.parent_path.lstat()
    except OSError as exc:
        raise _fail("OUTPUT_PARENT_CHANGED") from exc
    if (
        not stat.S_ISDIR(opened.st_mode)
        or not stat.S_ISDIR(current.st_mode)
        or stat.S_ISLNK(current.st_mode)
        or (opened.st_dev, opened.st_ino)
        != (anchor.parent_device, anchor.parent_inode)
        or (current.st_dev, current.st_ino)
        != (anchor.parent_device, anchor.parent_inode)
    ):
        raise _fail("OUTPUT_PARENT_CHANGED")


def _require_anchor_preimage(anchor: OutputAnchor) -> None:
    _verify_anchor_parent(anchor)
    matches = _directory_case_matches(anchor.parent_fd, anchor.name)
    if not anchor.preimage.existed:
        if matches:
            raise _fail("OUTPUT_TARGET_CHANGED")
        return
    if matches != [anchor.name]:
        raise _fail("OUTPUT_TARGET_CHANGED")
    payload, metadata = _stable_anchored_read(anchor.parent_fd, anchor.name)
    if (
        payload != anchor.preimage.payload
        or _fingerprint(metadata) != anchor.preimage.fingerprint
        or metadata.st_atime_ns != anchor.preimage.atime_ns
    ):
        raise _fail("OUTPUT_TARGET_CHANGED")


def _write_temp(anchor: OutputAnchor, payload: bytes, mode: int) -> str:
    _verify_anchor_parent(anchor)
    descriptor: int | None = None
    temp_name = ""
    for _ in range(128):
        temp_name = f".{anchor.name}.epic-close-pack.{secrets.token_hex(16)}"
        try:
            descriptor = os.open(
                temp_name,
                os.O_WRONLY
                | os.O_CREAT
                | os.O_EXCL
                | getattr(os, "O_NOFOLLOW", 0),
                mode,
                dir_fd=anchor.parent_fd,
            )
            break
        except FileExistsError:
            continue
        except OSError as exc:
            raise _fail("OUTPUT_TEMP_UNAVAILABLE") from exc
    if descriptor is None:
        raise _fail("OUTPUT_TEMP_UNAVAILABLE")
    try:
        with os.fdopen(descriptor, "wb") as stream:
            descriptor = None
            stream.write(payload)
            stream.flush()
            os.fchmod(stream.fileno(), mode)
            os.fsync(stream.fileno())
    except BaseException:
        try:
            os.unlink(temp_name, dir_fd=anchor.parent_fd)
        except FileNotFoundError:
            pass
        raise
    finally:
        if descriptor is not None:
            os.close(descriptor)
    return temp_name


def _rename_with_flags(
    source: str,
    target: str,
    parent_fd: int,
    flags: int,
) -> None:
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        renameat2 = libc.renameat2
    except (OSError, AttributeError) as exc:
        raise _fail("ATOMIC_RENAME_UNAVAILABLE") from exc
    renameat2.argtypes = (
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_uint,
    )
    renameat2.restype = ctypes.c_int
    result = renameat2(
        parent_fd,
        os.fsencode(source),
        parent_fd,
        os.fsencode(target),
        flags,
    )
    if result != 0:
        error_number = ctypes.get_errno()
        if error_number in {errno.ENOSYS, errno.EINVAL, errno.ENOTSUP}:
            raise _fail("ATOMIC_RENAME_UNAVAILABLE")
        raise OSError(error_number, os.strerror(error_number), target)


def _unlink_anchored(anchor: OutputAnchor, name: str) -> None:
    try:
        os.unlink(name, dir_fd=anchor.parent_fd)
    except FileNotFoundError:
        pass


def _capture_staged_output(
    anchor: OutputAnchor,
    staged_name: str,
    expected: bytes,
    backup_name: str | None,
) -> InstalledOutput:
    _verify_anchor_parent(anchor)
    if _directory_case_matches(anchor.parent_fd, staged_name) != [staged_name]:
        raise _fail("OUTPUT_TARGET_CHANGED")
    payload, metadata = _stable_anchored_read(anchor.parent_fd, staged_name)
    if payload != expected or stat.S_IMODE(metadata.st_mode) != OUTPUT_MODE:
        raise _fail("OUTPUT_TARGET_CHANGED")
    return InstalledOutput(
        anchor=anchor,
        payload=payload,
        fingerprint=_fingerprint(metadata),
        atime_ns=metadata.st_atime_ns,
        backup_name=backup_name,
    )


def _require_named_state(
    anchor: OutputAnchor,
    name: str,
    payload_expected: bytes,
    fingerprint_expected: tuple[int, int, int, int, int, int],
    atime_ns_expected: int,
) -> None:
    payload, metadata = _stable_anchored_read(anchor.parent_fd, name)
    if (
        payload != payload_expected
        or _fingerprint(metadata)[:-1] != fingerprint_expected[:-1]
        or metadata.st_atime_ns != atime_ns_expected
    ):
        raise _fail("OUTPUT_TARGET_CHANGED")


def _install_staged_output(
    anchor: OutputAnchor,
    staged_name: str,
    expected: bytes,
    installed: list[InstalledOutput],
    install_attempts: set[str],
) -> None:
    _verify_anchor_parent(anchor)
    staged_output = _capture_staged_output(
        anchor,
        staged_name,
        expected,
        staged_name if anchor.preimage.existed else None,
    )
    install_attempts.add(anchor.rel)
    if anchor.preimage.existed:
        _rename_with_flags(staged_name, anchor.name, anchor.parent_fd, RENAME_EXCHANGE)
        installed.append(staged_output)
        if anchor.preimage.fingerprint is None:
            raise _fail("OUTPUT_TARGET_CHANGED")
        _require_named_state(
            anchor,
            staged_name,
            anchor.preimage.payload,
            anchor.preimage.fingerprint,
            anchor.preimage.atime_ns,
        )
        return

    _rename_with_flags(staged_name, anchor.name, anchor.parent_fd, RENAME_NOREPLACE)
    installed.append(staged_output)


def _rollback_installed_output(installed: InstalledOutput, staged_name: str) -> None:
    anchor = installed.anchor
    _verify_anchor_parent(anchor)
    if installed.backup_name is not None:
        if anchor.preimage.fingerprint is None:
            raise _fail("OUTPUT_TARGET_CHANGED")
        _require_named_state(
            anchor,
            installed.backup_name,
            anchor.preimage.payload,
            anchor.preimage.fingerprint,
            anchor.preimage.atime_ns,
        )
        _require_named_state(
            anchor,
            anchor.name,
            installed.payload,
            installed.fingerprint,
            installed.atime_ns,
        )
        _rename_with_flags(
            installed.backup_name,
            anchor.name,
            anchor.parent_fd,
            RENAME_EXCHANGE,
        )
        try:
            _require_named_state(
                anchor,
                installed.backup_name,
                installed.payload,
                installed.fingerprint,
                installed.atime_ns,
            )
            _require_named_state(
                anchor,
                anchor.name,
                anchor.preimage.payload,
                anchor.preimage.fingerprint,
                anchor.preimage.atime_ns,
            )
        except BaseException:
            _rename_with_flags(
                installed.backup_name,
                anchor.name,
                anchor.parent_fd,
                RENAME_EXCHANGE,
            )
            raise
        return

    _require_named_state(
        anchor,
        anchor.name,
        installed.payload,
        installed.fingerprint,
        installed.atime_ns,
    )
    if _directory_case_matches(anchor.parent_fd, staged_name):
        raise _fail("OUTPUT_TARGET_CHANGED")
    _rename_with_flags(
        anchor.name,
        staged_name,
        anchor.parent_fd,
        RENAME_NOREPLACE,
    )
    try:
        _require_named_state(
            anchor,
            staged_name,
            installed.payload,
            installed.fingerprint,
            installed.atime_ns,
        )
        if _directory_case_matches(anchor.parent_fd, anchor.name):
            raise _fail("OUTPUT_TARGET_CHANGED")
    except BaseException:
        _rename_with_flags(
            staged_name,
            anchor.name,
            anchor.parent_fd,
            RENAME_NOREPLACE,
        )
        raise


def _publication_boundary(_name: str) -> None:
    """Named no-op used by tests to stop at completed durability boundaries."""


def _sync_output_directory(anchor: OutputAnchor) -> None:
    _verify_anchor_parent(anchor)
    try:
        os.fsync(anchor.parent_fd)
    except OSError as exc:
        raise _fail("PUBLICATION_SYNC_FAILED") from exc


def _read_manifest_committed_pair(
    root: Path,
    outputs: Mapping[str, bytes],
    report_rel: str,
    manifest_rel: str,
) -> dict[str, bytes]:
    """Accept a pair only through stable manifest -> report -> manifest reads."""

    if set(outputs) != {report_rel, manifest_rel}:
        raise _fail("OUTPUT_SET_INCOMPLETE")
    manifest_anchor: OutputAnchor | None = None
    report_anchor: OutputAnchor | None = None
    try:
        manifest_anchor = _open_output_anchor(root, manifest_rel)
        manifest_a = manifest_anchor.preimage.payload
        if not manifest_anchor.preimage.existed:
            raise _fail("OUTPUT_MISSING")
        if manifest_anchor.preimage.mode != OUTPUT_MODE:
            raise _fail("OUTPUT_MODE_MISMATCH")
        document = _strict_json(manifest_a, code="MANIFEST_JSON_INVALID")
        if (
            not isinstance(document, dict)
            or _canonical_json(document) != manifest_a
            or manifest_a != outputs[manifest_rel]
        ):
            raise _fail("MANIFEST_BINDING_MISMATCH")
        try:
            report_binding = document["outputs"]["close_report"]
            manifest_binding = document["outputs"]["close_manifest"]
            schema_version = document.get("schema_version")
            identity = document[
                "change_id" if schema_version == MANIFEST_SCHEMA_VERSION_V2 else "epic_id"
            ]
        except (KeyError, TypeError) as exc:
            raise _fail("MANIFEST_BINDING_MISMATCH") from exc
        expected_report, expected_manifest = (
            _derived_paths_v2(str(identity))
            if schema_version == MANIFEST_SCHEMA_VERSION_V2
            else _derived_paths(str(identity))
        )
        if (
            schema_version not in {MANIFEST_SCHEMA_VERSION, MANIFEST_SCHEMA_VERSION_V2}
            or expected_report != report_rel
            or expected_manifest != manifest_rel
            or report_binding
            != {
                "path": report_rel,
                "sha256": _sha256(outputs[report_rel]),
                "size_bytes": len(outputs[report_rel]),
            }
            or manifest_binding != {"path": manifest_rel}
        ):
            raise _fail("MANIFEST_BINDING_MISMATCH")

        report_anchor = _open_output_anchor(root, report_rel)
        if (
            not report_anchor.preimage.existed
            or report_anchor.preimage.mode != OUTPUT_MODE
            or (report_anchor.parent_device, report_anchor.parent_inode)
            != (manifest_anchor.parent_device, manifest_anchor.parent_inode)
        ):
            raise _fail("MANIFEST_BINDING_MISMATCH")
        report = report_anchor.preimage.payload

        manifest_b, manifest_b_metadata = _stable_anchored_read(
            manifest_anchor.parent_fd,
            manifest_anchor.name,
        )
        if (
            manifest_a != manifest_b
            or manifest_anchor.preimage.fingerprint
            != _fingerprint(manifest_b_metadata)
        ):
            raise _fail("MANIFEST_UNSTABLE")
        if (
            report != outputs[report_rel]
            or len(report) != report_binding["size_bytes"]
            or _sha256(report) != report_binding["sha256"]
        ):
            raise _fail("REPORT_HASH_MISMATCH")
        return {manifest_rel: manifest_a, report_rel: report}
    finally:
        if report_anchor is not None:
            os.close(report_anchor.parent_fd)
        if manifest_anchor is not None:
            os.close(manifest_anchor.parent_fd)


def _publish_pair(
    root: Path,
    outputs: Mapping[str, bytes],
    report_rel: str,
    manifest_rel: str,
    expected_preimages: Mapping[str, OutputPreimage],
    verifier: Callable[[], None],
) -> None:
    if set(outputs) != {report_rel, manifest_rel}:
        raise _fail("OUTPUT_SET_INCOMPLETE")
    if report_rel == manifest_rel:
        raise _fail("OUTPUT_COLLISION")
    rels = (report_rel, manifest_rel)
    anchors: dict[str, OutputAnchor] = {}
    staged: dict[str, str] = {}
    installed: list[InstalledOutput] = []
    install_attempts: set[str] = set()
    manifest_committed = False
    try:
        for rel in rels:
            anchors[rel] = _open_output_anchor(root, rel)
            if anchors[rel].preimage != expected_preimages.get(rel):
                raise _fail("OUTPUT_TARGET_CHANGED")
        if (anchors[report_rel].parent_device, anchors[report_rel].parent_inode) != (
            anchors[manifest_rel].parent_device,
            anchors[manifest_rel].parent_inode,
        ):
            raise _fail("OUTPUT_PARENT_CHANGED")
        verifier()

        staged[report_rel] = _write_temp(
            anchors[report_rel], outputs[report_rel], OUTPUT_MODE
        )
        _publication_boundary("report_staged")
        verifier()
        staged[manifest_rel] = _write_temp(
            anchors[manifest_rel], outputs[manifest_rel], OUTPUT_MODE
        )
        _publication_boundary("manifest_staged")
        verifier()
        for rel in rels:
            _capture_staged_output(
                anchors[rel],
                staged[rel],
                outputs[rel],
                staged[rel] if anchors[rel].preimage.existed else None,
            )
        _publication_boundary("staged_pair_verified")
        verifier()
        for rel in rels:
            _require_anchor_preimage(anchors[rel])

        _require_anchor_preimage(anchors[report_rel])
        verifier()
        _install_staged_output(
            anchors[report_rel],
            staged[report_rel],
            outputs[report_rel],
            installed,
            install_attempts,
        )
        _publication_boundary("report_installed")
        verifier()
        _sync_output_directory(anchors[report_rel])
        _publication_boundary("report_directory_synced")
        verifier()

        _require_anchor_preimage(anchors[manifest_rel])
        verifier()
        _install_staged_output(
            anchors[manifest_rel],
            staged[manifest_rel],
            outputs[manifest_rel],
            installed,
            install_attempts,
        )
        _publication_boundary("manifest_installed")
        verifier()
        _sync_output_directory(anchors[manifest_rel])
        manifest_committed = True
        _publication_boundary("manifest_directory_synced")
        verifier()

        _read_manifest_committed_pair(
            root, outputs, report_rel, manifest_rel
        )
        verifier()
        _publication_boundary("pair_verified")
        verifier()
        _unlink_anchored(anchors[report_rel], staged[report_rel])
        _publication_boundary("report_residue_removed")
        verifier()
        _unlink_anchored(anchors[manifest_rel], staged[manifest_rel])
        _publication_boundary("manifest_residue_removed")
        verifier()
        _sync_output_directory(anchors[manifest_rel])
        _publication_boundary("cleanup_directory_synced")
        verifier()
    except BaseException as publish_error:
        rollback_errors: list[BaseException] = []
        recorded_installs = {output.anchor.rel for output in installed}
        uncertain_install = any(
            rel in install_attempts and rel not in recorded_installs for rel in rels
        )
        if (
            not manifest_committed
            and manifest_rel not in install_attempts
            and not uncertain_install
        ):
            for installed_output in reversed(installed):
                try:
                    _rollback_installed_output(
                        installed_output,
                        staged[installed_output.anchor.rel],
                    )
                except BaseException as exc:  # pragma: no cover - catastrophic filesystem failure
                    rollback_errors.append(exc)
            if not rollback_errors:
                # Remove the manifest stage first.  If cleanup is interrupted,
                # the remaining report stage is a state-consistent precommit
                # residue that a fresh authorized write can classify safely.
                for rel in (manifest_rel, report_rel):
                    temp_name = staged.get(rel)
                    if temp_name is None:
                        continue
                    try:
                        _unlink_anchored(anchors[rel], temp_name)
                    except BaseException as exc:
                        rollback_errors.append(exc)
                        break
            if anchors:
                try:
                    _sync_output_directory(next(iter(anchors.values())))
                except BaseException as exc:
                    rollback_errors.append(exc)
            if rollback_errors:
                raise _fail("PUBLICATION_ROLLBACK_INCOMPLETE") from publish_error
        raise
    finally:
        for anchor in anchors.values():
            os.close(anchor.parent_fd)


def _allowed_write_status(
    root: Path, context: GitContext, outputs: set[str]
) -> None:
    if not _worktree_changes(root, context).issubset(outputs):
        raise _fail("UNEXPECTED_WRITE_RESIDUE")


def _previous_output_payload(
    context: GitContext,
    store: _GitObjectStore,
    tree: Mapping[str, GitTreeEntry],
    rel: str,
) -> bytes | None:
    entry = tree.get(rel)
    if entry is None:
        return None
    if entry.object_type != "blob" or entry.mode != "100644":
        raise _fail("RECOVERY_STATE_AMBIGUOUS")
    return _git_blob_payload(context, entry.object_id, store)


def _classify_recovery_output(
    root: Path,
    rel: str,
    expected: bytes,
    previous: bytes | None,
) -> tuple[str, OutputPreimage]:
    preimage = _validate_output_target(root, rel)
    if not preimage.existed:
        return "absent", preimage
    if preimage.mode != OUTPUT_MODE:
        raise _fail("RECOVERY_STATE_AMBIGUOUS")
    if preimage.payload == expected:
        return "new", preimage
    if previous is not None and preimage.payload == previous:
        return "old", preimage
    raise _fail("RECOVERY_STATE_AMBIGUOUS")


def _recovery_residue(
    root: Path,
    context: GitContext,
    tree: Mapping[str, GitTreeEntry],
    outputs: Mapping[str, bytes],
    report_rel: str,
    manifest_rel: str,
    previous: Mapping[str, bytes | None],
    states: Mapping[str, str],
) -> tuple[RecoveryResidue, ...]:
    report_parent = PurePosixPath(report_rel).parent
    if report_parent != PurePosixPath(manifest_rel).parent:
        raise _fail("OUTPUT_PARENT_CHANGED")
    parent_anchor: OutputAnchor | None = None
    try:
        parent_anchor = _open_output_anchor(root, report_rel)
        names = os.listdir(parent_anchor.parent_fd)
        _verify_anchor_parent(parent_anchor)
    except OSError as exc:
        raise _fail("OUTPUT_PARENT_UNAVAILABLE") from exc
    finally:
        if parent_anchor is not None:
            os.close(parent_anchor.parent_fd)
    by_name = {
        PurePosixPath(rel).name: rel for rel in (report_rel, manifest_rel)
    }
    residues: list[RecoveryResidue] = []
    for name in names:
        output_rel = next(
            (
                rel
                for canonical, rel in by_name.items()
                if re.fullmatch(
                    rf"\.{re.escape(canonical)}\.epic-close-pack\.[0-9a-f]{{32}}",
                    name,
                )
            ),
            None,
        )
        if output_rel is None:
            continue
        rel = (report_parent / name).as_posix()
        if rel in tree or len(residues) >= MAX_RECOVERY_RESIDUE:
            raise _fail("RECOVERY_RESIDUE_AMBIGUOUS")
        try:
            metadata = (root / rel).lstat()
        except OSError as exc:
            raise _fail("RECOVERY_RESIDUE_AMBIGUOUS") from exc
        if (
            not stat.S_ISREG(metadata.st_mode)
            or stat.S_ISLNK(metadata.st_mode)
            or metadata.st_nlink != 1
            or metadata.st_uid != os.geteuid()
        ):
            raise _fail("RECOVERY_RESIDUE_AMBIGUOUS")
        payload, fingerprint = _stable_read(
            root, rel, max_bytes=MAX_OUTPUT_BYTES
        )
        allowed = {outputs[output_rel]}
        if previous[output_rel] is not None:
            allowed.add(previous[output_rel])
        if stat.S_IMODE(metadata.st_mode) != OUTPUT_MODE or payload not in allowed:
            raise _fail("RECOVERY_RESIDUE_AMBIGUOUS")
        residues.append(
            RecoveryResidue(
                rel=rel,
                output_rel=output_rel,
                payload=payload,
                fingerprint=fingerprint,
                atime_ns=metadata.st_atime_ns,
            )
        )
    ordered = tuple(sorted(residues, key=lambda item: item.rel))
    if len({item.output_rel for item in ordered}) != len(ordered):
        raise _fail("RECOVERY_RESIDUE_AMBIGUOUS")
    previous_present = {
        rel: previous[rel] is not None for rel in (report_rel, manifest_rel)
    }
    if previous_present[report_rel] != previous_present[manifest_rel]:
        raise _fail("RECOVERY_STATE_AMBIGUOUS")

    signature_items: set[tuple[str, str]] = set()
    for item in ordered:
        expected = outputs[item.output_rel]
        prior = previous[item.output_rel]
        if prior is not None and item.payload == expected == prior:
            generation = "same"
        elif item.payload == expected:
            generation = "new"
        elif prior is not None and item.payload == prior:
            generation = "old"
        else:
            raise _fail("RECOVERY_RESIDUE_AMBIGUOUS")
        signature_items.add((item.output_rel, generation))
    signature = frozenset(signature_items)
    empty: frozenset[tuple[str, str]] = frozenset()
    report_new = frozenset({(report_rel, "new")})
    manifest_new = frozenset({(manifest_rel, "new")})
    report_old = frozenset({(report_rel, "old")})
    manifest_old = frozenset({(manifest_rel, "old")})
    report_same = frozenset({(report_rel, "same")})
    manifest_same = frozenset({(manifest_rel, "same")})
    state_pair = (states[report_rel], states[manifest_rel])
    if previous_present[report_rel]:
        allowed_signatures = {
            ("old", "old"): {
                empty,
                report_new,
                report_new | manifest_new,
            },
            ("new", "old"): {
                empty,
                report_old,
                report_old | manifest_new,
                report_same,
                report_same | manifest_new,
            },
            ("new", "new"): {
                empty,
                report_old,
                manifest_old,
                report_old | manifest_old,
                report_same,
                manifest_same,
                report_same | manifest_same,
                report_same | manifest_old,
            },
        }
    else:
        allowed_signatures = {
            ("absent", "absent"): {
                empty,
                report_new,
                report_new | manifest_new,
            },
            ("new", "absent"): {empty, manifest_new},
            ("new", "new"): {empty},
        }
    if signature not in allowed_signatures.get(state_pair, set()):
        raise _fail("RECOVERY_RESIDUE_AMBIGUOUS")
    return ordered


def _cleanup_recovery_residue(
    root: Path,
    residues: Sequence[RecoveryResidue],
    verifier: Callable[[], None],
) -> None:
    if not residues:
        return
    verifier()
    anchors: dict[str, OutputAnchor] = {}
    try:
        for output_rel in {item.output_rel for item in residues}:
            anchors[output_rel] = _open_output_anchor(root, output_rel)
        for item in residues:
            anchor = anchors[item.output_rel]
            name = PurePosixPath(item.rel).name
            payload, metadata = _stable_anchored_read(anchor.parent_fd, name)
            if (
                payload != item.payload
                or _fingerprint(metadata) != item.fingerprint
                or metadata.st_atime_ns != item.atime_ns
                or stat.S_IMODE(metadata.st_mode) != OUTPUT_MODE
                or metadata.st_nlink != 1
                or metadata.st_uid != os.geteuid()
            ):
                raise _fail("RECOVERY_RESIDUE_AMBIGUOUS")
            quarantine = ""
            for _ in range(128):
                candidate = (
                    f".{anchor.name}.epic-close-pack.{secrets.token_hex(16)}"
                )
                if candidate not in os.listdir(anchor.parent_fd):
                    quarantine = candidate
                    break
            if not quarantine:
                raise _fail("RECOVERY_RESIDUE_AMBIGUOUS")
            verifier()
            _rename_with_flags(name, quarantine, anchor.parent_fd, RENAME_NOREPLACE)
            try:
                _publication_boundary("recovery_residue_quarantined")
                verifier()
                moved, moved_metadata = _stable_anchored_read(
                    anchor.parent_fd, quarantine
                )
                if (
                    moved != item.payload
                    or _fingerprint(moved_metadata)[:-1]
                    != item.fingerprint[:-1]
                    or stat.S_IMODE(moved_metadata.st_mode) != OUTPUT_MODE
                    or moved_metadata.st_nlink != 1
                    or moved_metadata.st_uid != os.geteuid()
                ):
                    raise _fail("RECOVERY_RESIDUE_AMBIGUOUS")
            except BaseException:
                try:
                    verifier()
                    _rename_with_flags(
                        quarantine, name, anchor.parent_fd, RENAME_NOREPLACE
                    )
                except BaseException as restore_error:
                    raise _fail("RECOVERY_RESIDUE_AMBIGUOUS") from restore_error
                raise
            verifier()
            _unlink_anchored(anchor, quarantine)
            _publication_boundary("recovery_residue_removed")
        verifier()
        _sync_output_directory(next(iter(anchors.values())))
        _publication_boundary("recovery_directory_synced")
    finally:
        for anchor in anchors.values():
            os.close(anchor.parent_fd)


def _prepare_write_posture(
    root: Path,
    context: GitContext,
    head: str,
    outputs: Mapping[str, bytes],
    report_rel: str,
    manifest_rel: str,
    index_state: Mapping[
        str, tuple[int, int, int, int, int, int, int, str] | None
    ],
) -> WritePosture:
    store = _GitObjectStore(context)
    index_path = context.git_dir / "index"
    if _git_control_state((index_path,)) != index_state:
        raise _fail("GIT_CONTROL_STATE_CHANGED")
    if _head(context, store) != head:
        raise _fail("GIT_HEAD_CHANGED")
    tree = _tree_entries(context, store)

    def verify_recovery_context() -> None:
        _verify_git_context(context)
        if _head(context, store) != head:
            raise _fail("GIT_HEAD_CHANGED")
        if _git_control_state((index_path,)) != index_state:
            raise _fail("GIT_CONTROL_STATE_CHANGED")
        _require_index_matches_head(context, tree, store)

    _require_index_matches_head(context, tree, store)
    previous = {
        rel: _previous_output_payload(context, store, tree, rel)
        for rel in (report_rel, manifest_rel)
    }
    classified = {
        rel: _classify_recovery_output(
            root, rel, outputs[rel], previous[rel]
        )
        for rel in (report_rel, manifest_rel)
    }
    states = {rel: value[0] for rel, value in classified.items()}
    preimages = {rel: value[1] for rel, value in classified.items()}
    allowed_states = {
        ("absent", "absent"),
        ("new", "absent"),
        ("old", "old"),
        ("new", "old"),
        ("new", "new"),
    }
    if (states[report_rel], states[manifest_rel]) not in allowed_states:
        raise _fail("RECOVERY_STATE_AMBIGUOUS")
    residues = _recovery_residue(
        root,
        context,
        tree,
        outputs,
        report_rel,
        manifest_rel,
        previous,
        states,
    )
    changes = _worktree_changes(root, context)
    allowed_changes = {report_rel, manifest_rel, *(item.rel for item in residues)}
    if not changes.issubset(allowed_changes):
        raise _fail("DIRTY_TREE")
    needs_publication = bool(changes or residues) or any(
        states[rel] != "new" for rel in (report_rel, manifest_rel)
    )
    verify_recovery_context()
    _cleanup_recovery_residue(root, residues, verify_recovery_context)
    verify_recovery_context()
    if not _worktree_changes(root, context).issubset({report_rel, manifest_rel}):
        raise _fail("UNEXPECTED_WRITE_RESIDUE")
    return WritePosture(
        needs_publication,
        preimages,
        index_state,
        frozenset(item.rel for item in residues),
    )


def _require_output_bytes(root: Path, rel: str, expected: bytes) -> None:
    try:
        metadata = (root / rel).lstat()
    except FileNotFoundError as exc:
        raise _fail("OUTPUT_MISSING") from exc
    if not stat.S_ISREG(metadata.st_mode) or stat.S_ISLNK(metadata.st_mode):
        raise _fail("OUTPUT_NOT_REGULAR")
    actual, _ = _stable_read(root, rel, max_bytes=MAX_OUTPUT_BYTES)
    if actual != expected:
        raise _fail("OUTPUT_BYTES_MISMATCH")
    if stat.S_IMODE(metadata.st_mode) != OUTPUT_MODE:
        raise _fail("OUTPUT_MODE_MISMATCH")


def _render_twice(model: CandidateModel) -> dict[str, bytes]:
    first = _render_candidate(model)
    second = _render_candidate(model)
    if first != second or set(first) != {model.report_path, model.manifest_path}:
        raise _fail("NONDETERMINISTIC_RENDER")
    if any(not payload or not payload.endswith(b"\n") for payload in first.values()):
        raise _fail("OUTPUT_BYTES_INVALID")
    if any(len(payload) > MAX_OUTPUT_BYTES for payload in first.values()):
        raise _fail("OUTPUT_TOO_LARGE")
    return first


def _run_write(
    root: Path,
    context: GitContext,
    head: str,
    source_rel: str,
    index_state: Mapping[
        str, tuple[int, int, int, int, int, int, int, str] | None
    ],
    governance_commit: str | None = None,
) -> tuple[str, str]:
    metadata_before = _repository_metadata(root)
    if _git_control_state((context.git_dir / "index",)) != index_state:
        raise _fail("GIT_CONTROL_STATE_CHANGED")
    if _head(context) != head:
        raise _fail("GIT_HEAD_CHANGED")
    model, snapshots = _load_model(
        root,
        context,
        head,
        source_rel,
        verify_canon=True,
        governance_commit=governance_commit,
    )
    outputs = _render_twice(model)
    _verify_snapshots(root, context, head, snapshots)
    tree = _tree_entries(context)
    for rel in outputs:
        _require_output_case_unambiguous(tree, rel)
        _validate_output_target(root, rel)
    posture = _prepare_write_posture(
        root,
        context,
        head,
        outputs,
        model.report_path,
        model.manifest_path,
        index_state,
    )

    def verify_write_context() -> None:
        _verify_snapshots(root, context, head, snapshots)
        _verify_git_context(context)
        if _head(context) != head:
            raise _fail("GIT_HEAD_CHANGED")
        if _git_control_state((context.git_dir / "index",)) != index_state:
            raise _fail("GIT_CONTROL_STATE_CHANGED")

    verify_write_context()
    if posture.needs_publication:
        _publish_pair(
            root,
            outputs,
            model.report_path,
            model.manifest_path,
            posture.preimages,
            verify_write_context,
        )

    verify_write_context()
    _allowed_write_status(root, context, set(outputs))
    verify_write_context()
    accepted_before_final_guard = _read_manifest_committed_pair(
        root, outputs, model.report_path, model.manifest_path
    )
    mutable_paths: set[str] = set()
    parent_paths: set[str] = set()
    if posture.needs_publication:
        mutable_paths.update({model.report_path, model.manifest_path})
        mutable_paths.update(posture.recovery_residue_paths)
        parent_paths.update(
            PurePosixPath(rel).parent.as_posix() for rel in mutable_paths
        )
    if not _metadata_matches_with_authorized_write_changes(
        metadata_before,
        _repository_metadata(root),
        tree,
        mutable_paths,
        parent_paths,
    ):
        raise _fail("WRITE_MODE_MUTATION")
    verify_write_context()
    _allowed_write_status(root, context, set(outputs))
    verify_write_context()
    accepted_after_final_guard = _read_manifest_committed_pair(
        root, outputs, model.report_path, model.manifest_path
    )
    if accepted_after_final_guard != accepted_before_final_guard:
        raise _fail("OUTPUT_TARGET_CHANGED")
    _allowed_write_status(root, context, set(outputs))
    verify_write_context()
    return model.report_path, model.manifest_path


def _run_write_acceptance_map(
    root: Path,
    context: GitContext,
    head: str,
    source_rel: str,
    index_state: Mapping[
        str, tuple[int, int, int, int, int, int, int, str] | None
    ],
    governance_commit: str | None,
) -> tuple[str, str]:
    """Write the acceptance-map pair from a clean HEAD (HDE-EPIC042 CL-05, B-1).

    Both files must be absent from HEAD and the working tree; each is staged and
    installed without replacing anything. A run interrupted between the two
    leaves one untracked file, which the next run refuses as a dirty tree until
    it is removed. Nothing else is written.
    """
    _require_clean(root, context)
    if _git_control_state((context.git_dir / "index",)) != index_state:
        raise _fail("GIT_CONTROL_STATE_CHANGED")
    if _head(context) != head:
        raise _fail("GIT_HEAD_CHANGED")
    model, snapshots = _load_model(
        root,
        context,
        head,
        source_rel,
        verify_canon=False,
        governance_commit=governance_commit,
        pending_map_pair=True,
    )
    if not isinstance(model, CandidateModelV2) or len(model.acceptance_map) != 2:
        raise _fail("ACCEPTANCE_MAP_NOT_REQUESTED")
    again, _ = _load_model(
        root,
        context,
        head,
        source_rel,
        verify_canon=False,
        governance_commit=governance_commit,
        pending_map_pair=True,
    )
    if not isinstance(again, CandidateModelV2) or again.acceptance_map != model.acceptance_map:
        raise _fail("NONDETERMINISTIC_RENDER")
    outputs = dict(model.acceptance_map)
    if any(not payload.endswith(b"\n") or len(payload) > MAX_OUTPUT_BYTES for payload in outputs.values()):
        raise _fail("OUTPUT_BYTES_INVALID")
    _verify_snapshots(root, context, head, snapshots)
    tree = _tree_entries(context)
    for rel in outputs:
        _require_output_case_unambiguous(tree, rel)
        if rel in tree or _validate_output_target(root, rel).existed:
            raise _fail("ACCEPTANCE_MAP_PRESENT")
    for rel, payload in sorted(outputs.items()):
        anchor = _open_output_anchor(root, rel)
        try:
            if anchor.preimage.existed:
                raise _fail("ACCEPTANCE_MAP_PRESENT")
            staged = _write_temp(anchor, payload, OUTPUT_MODE)
            try:
                _install_staged_output(anchor, staged, payload, [], set())
            except BaseException:
                _unlink_anchored(anchor, staged)
                raise
            _sync_output_directory(anchor)
        finally:
            os.close(anchor.parent_fd)
    for rel, payload in outputs.items():
        _require_output_bytes(root, rel, payload)
    _verify_snapshots(root, context, head, snapshots)
    if _head(context) != head:
        raise _fail("GIT_HEAD_CHANGED")
    if _git_control_state((context.git_dir / "index",)) != index_state:
        raise _fail("GIT_CONTROL_STATE_CHANGED")
    if _worktree_changes(root, context) != set(outputs):
        raise _fail("UNEXPECTED_WRITE_RESIDUE")
    paths = _acceptance_map_paths_v2(str(model.source["change_id"]))
    return paths["acceptance_map"], paths["acceptance_map_viability"]


def _run_check(
    root: Path,
    context: GitContext,
    head: str,
    source_rel: str,
    metadata_before: Mapping[str, tuple[int, int, int, int, int, int, int]],
    git_control_paths: Sequence[Path],
    git_control_before: Mapping[
        str, tuple[int, int, int, int, int, int, int, str] | None
    ],
    current_tree: bool = False,
) -> tuple[str, str]:
    _require_clean(root, context)
    primary_error: BaseException | None = None
    try:
        model, snapshots = _load_model(
            root, context, head, source_rel, check=True, current_tree=current_tree
        )
        outputs = _render_twice(model)
        _verify_snapshots(root, context, head, snapshots)
        store = _GitObjectStore(context)
        tree = _tree_entries(context, store)
        accepted = _read_manifest_committed_pair(
            root, outputs, model.report_path, model.manifest_path
        )
        for rel in (model.report_path, model.manifest_path):
            entry = _require_tracked_regular(tree, rel)
            if entry.mode != "100644":
                raise _fail("OUTPUT_MODE_MISMATCH")
            if _git_blob_payload(context, entry.object_id, store) != accepted[rel]:
                raise _fail("OUTPUT_HEAD_MISMATCH")
        # The acceptance-map pair is the pack's own output: HEAD must hold the rendered bytes,
        # also when the pack's inputs were read at its write commit (HDE-CRD-0004 S08).
        for rel, payload in getattr(model, "acceptance_map", ()):
            entry = _require_tracked_regular(tree, rel)
            on_disk, _ = _stable_read(root, rel, max_bytes=MAX_WORKTREE_FILE_BYTES)
            if on_disk != payload or _git_blob_payload(context, entry.object_id, store) != payload:
                raise _fail("ACCEPTANCE_MAP_STALE")
        _verify_snapshots(root, context, head, snapshots)
        _require_clean(root, context)
        if _head(context) != head:
            raise _fail("GIT_HEAD_CHANGED")
        return model.report_path, model.manifest_path
    except BaseException as exc:
        primary_error = exc
        raise
    finally:
        try:
            metadata_after = _repository_metadata(root)
            changes_after = _worktree_changes(root, context)
            head_after = _head(context)
            tree_after = _tree_entries(context)
            git_control_after = _git_control_state(git_control_paths)
            if (
                not _metadata_matches_with_symlink_atime_exemption(
                    metadata_before, metadata_after, tree_after
                )
                or git_control_after != git_control_before
                or changes_after
                or head_after != head
            ):
                raise _fail("CHECK_MODE_MUTATION")
        except BaseException as final_error:
            if primary_error is None:
                raise
            raise final_error from primary_error


def _require_closed_rails() -> None:
    if any(os.environ.get(key) != value for key, value in CLOSED_RAILS.items()):
        raise _fail("CLOSED_RAILS_REQUIRED")


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    arguments = list(argv) if argv is not None else sys.argv[1:]
    parser = argparse.ArgumentParser(
        description="Generate or check one tracked-input epic closeout candidate pair"
    )
    parser.add_argument(
        "--source",
        required=True,
        help="tracked repository-relative candidate source",
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--write",
        action="store_true",
        help="publish the manifest-committed candidate pair",
    )
    mode.add_argument(
        "--check",
        action="store_true",
        help="validate the exact committed pair without writing",
    )
    parser.add_argument(
        "--governance-commit",
        default=None,
        help="v2 --write only: the commit on main at which the pack binds its governance documents",
    )
    parser.add_argument(
        "--current-tree",
        action="store_true",
        help="--check only: verify the pack being written against the current tree",
    )
    parser.add_argument(
        "--acceptance-map",
        action="store_true",
        help="v2 Epic --write only: write the acceptance map and its viability log the source names, not the pair",
    )
    governance_arguments = sum(
        argument == "--governance-commit" or argument.startswith("--governance-commit=")
        for argument in arguments
    )
    if governance_arguments > 1:
        parser.error("at most one --governance-commit is allowed")
    if governance_arguments and "--check" in arguments:
        parser.error("--governance-commit applies to --write only")
    if "--acceptance-map" in arguments and "--check" in arguments:
        parser.error("--acceptance-map applies to --write only")
    if "--current-tree" in arguments and "--write" in arguments:
        parser.error("--current-tree applies to --check only")
    if arguments.count("--current-tree") > 1:
        parser.error("at most one --current-tree is allowed")
    if arguments.count("--acceptance-map") > 1:
        parser.error("at most one --acceptance-map is allowed")
    if sum(
        argument == "--source" or argument.startswith("--source=")
        for argument in arguments
    ) != 1:
        parser.error("exactly one --source is required")
    if sum(argument in {"--write", "--check"} for argument in arguments) != 1:
        parser.error("exactly one mode is required")
    return parser.parse_args(arguments)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        _require_closed_rails()
        source_rel = _canonical_relative_path(args.source, code="SOURCE_PATH_INVALID")
        root = _repository_root()
        context = _establish_git_context(root)
        if args.write:
            index_state = _git_control_state((context.git_dir / "index",))
            head = _head(context)
            if _git_control_state((context.git_dir / "index",)) != index_state:
                raise _fail("GIT_CONTROL_STATE_CHANGED")
            if _head(context) != head:
                raise _fail("GIT_HEAD_CHANGED")
            paths = (_run_write_acceptance_map if args.acceptance_map else _run_write)(
                root,
                context,
                head,
                source_rel,
                index_state,
                args.governance_commit,
            )
        else:
            git_control_paths = _git_control_paths(context)
            git_control_before = _git_control_state(git_control_paths)
            metadata_before = _repository_metadata(root)
            _verify_git_context(context)
            head = _head(context)
            paths = _run_check(
                root,
                context,
                head,
                source_rel,
                metadata_before,
                git_control_paths,
                git_control_before,
                current_tree=args.current_tree,
            )
    except (ClosePackError, OSError, ValueError) as exc:
        code = str(exc) if isinstance(exc, ClosePackError) else "UNSAFE_STATE"
        print(f"EPIC_CLOSE_PACK_ERROR:{code}", file=sys.stderr)
        return 1
    mode = ("ACCEPTANCE_MAP_WRITE" if args.acceptance_map else "WRITE") if args.write else "CHECK"
    print(f"EPIC_CLOSE_PACK_{mode}_OK:{paths[0]}:{paths[1]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
