#!/usr/bin/env python3
"""Harden the evidence index, hash sentinel, and machine mirror.

Discovery summary (PR2 — EPIC017):
- INDEX + sentinel already existed under docs/evidence with loose schema (title/path/proof).
- The machine mirror lived at artifacts/evidence_index.jsonl with the required keys already,
  enforced partially by ci/checks/check_mirror_schema.sh.
- Path-proofs were scattered as ``*.path_proof.txt`` files with path/sha/size/mtime lines
  written by helpers such as tools/evidence/generate_rails_closed_phase1.py.
- No topology orientation demo artifact existed yet; CI only checked the sentinel hash and
  mirror schema ordering.
"""
from __future__ import annotations

import argparse
import dataclasses
import datetime as _dt
import hashlib
import json
import os
import re
import stat as _stat
import sys
import tempfile
from pathlib import Path
from typing import Callable, Iterable, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[2]
HUMAN_INDEX = ROOT / "docs/evidence/INDEX.json"
HASH_SENTINEL = ROOT / "docs/evidence/INDEX.sha256"
MIRROR_PATH = ROOT / "artifacts/evidence_index.jsonl"
MIRROR_REL = MIRROR_PATH.relative_to(ROOT).as_posix()
MIRROR_SHA_PATH = ROOT / "artifacts/evidence_index.jsonl.sha256"
ORIENTATION_PATH = ROOT / "audit/gates/topology/orientation_demo.txt"
SANITY_LOG_REL = "audit/gates/sanity_pipeline/sanity_pipeline.log"
SANITY_LOG_KEY = ("sanity.pipeline.log", SANITY_LOG_REL)
EPIC020_BUNDLE_DIR = ROOT / "artifacts" / "epic020" / "bundles"
EPIC020_ACCEPTANCE_MAP = ROOT / "docs" / "acceptance_map_epic020.json"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.runtime.determinism_env import (  # noqa: E402
    DETERMINISM_ENV_PINS,
    ensure_determinism_env,
)
from tools.qa import qa_harness  # noqa: E402

# Source-owned admission table for approved CRDs (HDE-CRD-0002 IF-5): each
# admitted ID maps to its QA root and key prefix. This is not a check roster or
# directory discovery rule; another CRD needs its own explicit row here.
# HDE-CRD-0003 is admitted by its own row before its QA (HDE-CRD-0003 S14).
ADMITTED_CRD_QA: Mapping[str, tuple[str, str]] = {
    "HDE-CRD-0001": ("audit/qa/hde-crd-0001", "audit.qa.hde_crd_0001"),
    "HDE-CRD-0002": ("audit/qa/hde-crd-0002", "audit.qa.hde_crd_0002"),
    "HDE-CRD-0003": ("audit/qa/hde-crd-0003", "audit.qa.hde_crd_0003"),
    "HDE-CRD-0004": ("audit/qa/hde-crd-0004", "audit.qa.hde_crd_0004"),
}

# Epic close admission by identity (HDE-CRD-0003 S13; HDE Build Notes 2.8 R-1, R-2),
# replacing the per-Epic table of HDE-EPIC041 CL-05: an Epic whose ID matches
# HDE-EPIC[0-9]{3} is admitted when its close candidate source, in the governed
# close-pack home audit/EPIC-NNN_close_candidate_source.json, is a regular file whose
# strict JSON has schema_version close_candidate_source.v2 and a change_id equal to
# that ID. Its QA root and key prefix derive from the ID in the forms the table used.
# Admission registers the Epic's writer close pack (absent-tolerant, as for a CRD) and
# its post-verdict close-run family under <qa-root>/close/. Candidates are named only
# by files in audit/ itself; nothing under audit/qa/ is listed to infer admission.
# The source is read in the checkout the updater runs on; the writer writes a close
# pack only from a tracked source, and CI's checkout holds only tracked files.
_EPIC_CLOSE_ID_RE = re.compile(r"HDE-EPIC(?P<number>[0-9]{3})\Z")
_EPIC_CLOSE_SOURCE_NAME_RE = re.compile(r"EPIC-(?P<number>[0-9]{3})_close_candidate_source\.json\Z")
EPIC_CLOSE_SOURCE_SCHEMA_VERSION = "close_candidate_source.v2"


def _epic_close_refusal(epic_id: object) -> str | None:
    """Return why the Epic is not admitted for close, or None when it is admitted."""
    if not isinstance(epic_id, str):
        return "malformed Epic ID"
    match = _EPIC_CLOSE_ID_RE.fullmatch(epic_id)
    if match is None:
        return "malformed Epic ID"
    source = ROOT / "audit" / f"EPIC-{match.group('number')}_close_candidate_source.json"
    try:
        metadata = os.lstat(source)
    except FileNotFoundError:
        return "no v2 close candidate source"
    if not _stat.S_ISREG(metadata.st_mode):
        return "close candidate source is not a regular file"
    try:
        document = qa_harness._loads_json_strict(_read_bytes(source).decode("utf-8"))
    except OSError:
        return "close candidate source is not a regular file"
    except ValueError:
        return "close candidate source is not strict JSON"
    if not isinstance(document, dict) or document.get("schema_version") != EPIC_CLOSE_SOURCE_SCHEMA_VERSION:
        return "no v2 close candidate source"
    if document.get("change_id") != epic_id:
        return "close candidate source names another change"
    return None


def epic_close_admission(epic_id: str) -> tuple[str, str]:
    """The admitted Epic's QA root and Index key prefix; ValueError when not admitted."""
    refusal = _epic_close_refusal(epic_id)
    if refusal is not None:
        raise ValueError(f"EPIC_CLOSE_NOT_ADMITTED:{epic_id}: {refusal}")
    number = _EPIC_CLOSE_ID_RE.fullmatch(epic_id).group("number")
    return f"audit/qa/hde-epic{number}", f"audit.qa.hde_epic{number}"


def admitted_epic_close() -> dict[str, tuple[str, str]]:
    """Every admitted Epic, read afresh at each call from the sources named in audit/."""
    admitted: dict[str, tuple[str, str]] = {}
    for name in sorted(os.listdir(ROOT / "audit")):
        match = _EPIC_CLOSE_SOURCE_NAME_RE.fullmatch(name)
        if match is None:
            continue
        epic_id = f"HDE-EPIC{match.group('number')}"
        if _epic_close_refusal(epic_id) is None:
            admitted[epic_id] = epic_close_admission(epic_id)
    return admitted

# HDE-CRD-0002 IF-7: Mirror rows for primaries whose bytes the admitted release
# determines carry a release label inside the PF12 §8.3 allowed key set (notes).
# A capture takes the label of the release in catalog/manifest.json only when
# its owner has regenerated it (its bytes differ from those the Mirror last
# recorded); a release change alone never relabels a capture. Frozen
# capture-time families are not listed and keep their labels.
CURRENT_RELEASE_CAPTURE_PATHS = frozenset({
    "artifacts/catalog/catalog_schema_validation.log",
    "artifacts/catalog/domain_closure_report.log",
    "artifacts/core/abba/ab_ba_parity.json",
    "artifacts/core/json_compare/core_result_json_compare.json",
    "artifacts/core/two_run/identity.json",
    "artifacts/proofs/reader_success_get_head_304.json",
    "artifacts/proofs/success_304.txt",
    "artifacts/proofs/success_encoding_invariance.txt",
    "artifacts/proofs/success_get.txt",
    "artifacts/proofs/success_head.txt",
    "artifacts/writer/conjunction_write_readback.log",
    "artifacts/writer/conjunction_writer_summary.json",
    "audit/gates/canonical_json/json_canon_compare.log",
    "audit/gates/canonical_json/json_canonical_check.log",
    "audit/gates/determinism/abba.bytes",
    "audit/gates/determinism/open_rails_abba.json",
    "audit/gates/determinism/tworun_identity.sha256",
    "audit/gates/json_gate/canonical/json_gate_check_log.ndjson",
    "audit/gates/json_gate/canonical/json_gate_compare_log.ndjson",
    "audit/gates/parity/reader_cli/ab.json",
    "audit/gates/parity/reader_cli/ba.json",
    "audit/gates/parity/reader_cli/summary.json",
})
_CURRENT_RELEASE_LABEL_RE = re.compile(
    r"(?:^|; )(?P<label>current-release capture: release [^\s,;]+, release_id [0-9a-f]{64})$"
)


class _WriteTransaction:
    """Restore every updater-owned write when convergence or validation fails."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.files: dict[Path, tuple[bytes, int, int, int] | None] = {}
        self.directories: dict[Path, tuple[int, int, int] | None] = {}

    def __enter__(self) -> "_WriteTransaction":
        global _ACTIVE_WRITE_TRANSACTION
        if _ACTIVE_WRITE_TRANSACTION is not None:
            raise RuntimeError("nested evidence-index write transaction")
        _ACTIVE_WRITE_TRANSACTION = self
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> bool:
        global _ACTIVE_WRITE_TRANSACTION
        _ACTIVE_WRITE_TRANSACTION = None
        if exc_value is None:
            return False
        try:
            self.rollback()
        except BaseException as rollback_error:  # noqa: BLE001
            failure = RuntimeError("EVIDENCE_INDEX_TRANSACTION_ROLLBACK_FAILED")
            failure.add_note(f"rollback error: {rollback_error}")
            raise failure from exc_value
        return False

    def _assert_scoped(self, path: Path) -> None:
        try:
            relative = path.relative_to(self.root)
        except ValueError as exc:
            raise RuntimeError(f"transaction path escapes repository: {path}") from exc
        if ".." in relative.parts:
            raise RuntimeError(f"transaction path escapes repository: {path}")

    def _capture_directory_chain(self, path: Path) -> None:
        chain: list[Path] = []
        current = path.parent
        while True:
            self._assert_scoped(current)
            chain.append(current)
            if current == self.root:
                break
            current = current.parent
        for directory in reversed(chain):
            if directory in self.directories:
                continue
            if directory.is_symlink():
                raise SystemExit(f"ALIASED_TRANSACTION_DIRECTORY:{directory}")
            if not directory.exists():
                self.directories[directory] = None
                continue
            if not directory.is_dir():
                raise SystemExit(f"NON_DIRECTORY_TRANSACTION_PARENT:{directory}")
            metadata = directory.stat()
            self.directories[directory] = (
                _stat.S_IMODE(metadata.st_mode),
                metadata.st_atime_ns,
                metadata.st_mtime_ns,
            )

    def capture(self, path: Path) -> None:
        self._assert_scoped(path)
        if path in self.files:
            return
        self._capture_directory_chain(path)
        if path.is_symlink():
            raise SystemExit(f"ALIASED_TRANSACTION_FILE:{path}")
        if not path.exists():
            self.files[path] = None
            return
        if not path.is_file():
            raise SystemExit(f"NON_FILE_TRANSACTION_TARGET:{path}")
        metadata = path.stat()
        self.files[path] = (
            path.read_bytes(),
            _stat.S_IMODE(metadata.st_mode),
            metadata.st_atime_ns,
            metadata.st_mtime_ns,
        )

    def rollback(self) -> None:
        for path, preimage in self.files.items():
            if preimage is None:
                if path.is_symlink() or path.is_file():
                    path.unlink()
                elif path.exists():
                    raise RuntimeError(f"transaction target became non-file: {path}")
                continue
            body, mode, atime_ns, mtime_ns = preimage
            if path.is_symlink() or (path.exists() and not path.is_file()):
                raise RuntimeError(f"transaction target changed type: {path}")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body)
            os.chmod(path, mode, follow_symlinks=False)
            os.utime(
                path,
                ns=(atime_ns, mtime_ns),
                follow_symlinks=False,
            )

        missing_directories = sorted(
            (
                path
                for path, preimage in self.directories.items()
                if preimage is None
            ),
            key=lambda path: len(path.parts),
            reverse=True,
        )
        for directory in missing_directories:
            if directory.exists():
                directory.rmdir()

        existing_directories = sorted(
            (
                (path, preimage)
                for path, preimage in self.directories.items()
                if preimage is not None
            ),
            key=lambda item: len(item[0].parts),
            reverse=True,
        )
        for directory, preimage in existing_directories:
            assert preimage is not None
            mode, atime_ns, mtime_ns = preimage
            os.chmod(directory, mode, follow_symlinks=False)
            os.utime(
                directory,
                ns=(atime_ns, mtime_ns),
                follow_symlinks=False,
            )


_ACTIVE_WRITE_TRANSACTION: _WriteTransaction | None = None


class _StagedDeletion:
    """Explicit final-model marker for a path that must be absent."""


_STAGED_DELETION = _StagedDeletion()


@dataclasses.dataclass
class _StagedView:
    """Coherent read/write view of the updater's final, unpublished model."""

    root: Path
    produced_default: str
    changes: dict[Path, bytes | _StagedDeletion] = dataclasses.field(
        default_factory=dict
    )

    def _assert_scoped(self, path: Path) -> None:
        try:
            path.relative_to(self.root)
        except ValueError as exc:
            raise RuntimeError(f"staged path escapes repository: {path}") from exc

    def exists(self, path: Path) -> bool:
        self._assert_scoped(path)
        staged = self.changes.get(path)
        if staged is _STAGED_DELETION:
            return False
        if isinstance(staged, bytes):
            return True
        return path.exists()

    def read_bytes(self, path: Path) -> bytes:
        self._assert_scoped(path)
        staged = self.changes.get(path)
        if staged is _STAGED_DELETION:
            raise FileNotFoundError(f"staged deletion has no bytes: {path}")
        if isinstance(staged, bytes):
            return staged
        return path.read_bytes()

    def size_bytes(self, path: Path) -> int:
        return len(self.read_bytes(path))

    def proof_mtime(self, path: Path) -> float:
        """Return stable provenance without requiring an inode for additions."""

        self._assert_scoped(path)
        if path.exists():
            return path.stat().st_mtime
        if self.exists(path):
            return _parse_utc_iso8601(self.produced_default).timestamp()
        raise FileNotFoundError(path)

    def stage_bytes(self, path: Path, content: bytes) -> None:
        self._assert_scoped(path)
        self.changes[path] = content

    def stage_deletion(self, path: Path) -> None:
        self._assert_scoped(path)
        self.changes[path] = _STAGED_DELETION


_STAGED_VIEW: _StagedView | None = None


def _read_bytes(path: Path) -> bytes:
    if _STAGED_VIEW is not None:
        return _STAGED_VIEW.read_bytes(path)
    return path.read_bytes()


def _path_exists(path: Path) -> bool:
    if _STAGED_VIEW is not None:
        return _STAGED_VIEW.exists(path)
    return path.exists()


def _size_bytes(path: Path) -> int:
    if _STAGED_VIEW is not None:
        return _STAGED_VIEW.size_bytes(path)
    return path.stat().st_size


def _proof_mtime(path: Path, *, default_produced_at: str) -> float:
    if _STAGED_VIEW is not None:
        return _STAGED_VIEW.proof_mtime(path)
    if path.exists():
        return path.stat().st_mtime
    return _parse_utc_iso8601(default_produced_at).timestamp()


def _capture_transaction_preimage(path: Path) -> None:
    if _ACTIVE_WRITE_TRANSACTION is not None:
        _ACTIVE_WRITE_TRANSACTION.capture(path)


def _record_transaction_write(
    path: Path,
    *,
    expected_content: bytes | None,
    expected_identity: tuple[int, int, int, int, int] | None = None,
) -> None:
    transaction = _ACTIVE_WRITE_TRANSACTION
    if isinstance(transaction, _ConfigWriteTransaction):
        transaction.record_writes(
            (path,), expected={path: expected_content},
            identities={path: expected_identity} if expected_identity is not None else None,
        )


def _assert_unaliased_write_path(path: Path) -> None:
    """Reject aliased updater outputs before any unchanged-byte fast path."""

    # Path's direct filesystem operations always resolve relative names from
    # CWD. Derive that actual lexical target before selecting its policy scope.
    scoped_path = path if path.is_absolute() else Path.cwd() / path
    if _STAGED_VIEW is not None:
        root = _STAGED_VIEW.root
    elif _ACTIVE_WRITE_TRANSACTION is not None:
        root = _ACTIVE_WRITE_TRANSACTION.root
    else:
        root = ROOT
        if not scoped_path.is_relative_to(root):
            # Standalone helper tests and callers may use a scratch path. Keep
            # that behavior while checking its complete lexical parent chain.
            root = Path(scoped_path.anchor)
    try:
        relative = scoped_path.relative_to(root)
    except ValueError as exc:
        raise RuntimeError(f"transaction path escapes repository: {path}") from exc
    if ".." in relative.parts:
        raise RuntimeError(f"transaction path escapes repository: {path}")
    if scoped_path == root:
        raise RuntimeError(f"transaction path names repository root: {path}")
    if scoped_path.is_symlink():
        raise SystemExit(f"ALIASED_TRANSACTION_FILE:{scoped_path}")
    current = scoped_path.parent
    while True:
        if current.is_symlink():
            raise SystemExit(f"ALIASED_TRANSACTION_DIRECTORY:{current}")
        if current == root:
            break
        current = current.parent


BASELINE_ENTRIES: list[dict[str, object]] = [
    {
        "artifact_key": "registry.registry_report",
        "discovered_physical_path": "artifacts/registry/registry_report.json",
        "record_type": "registry_report",
        "schema_version": "1.0",
    },
    {
        "artifact_key": "sanity.pipeline.log",
        "discovered_physical_path": "audit/gates/sanity_pipeline/sanity_pipeline.log",
        "record_type": "sanity_log",
        "schema_version": "1.0",
    },
]
EPIC022_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "epic022.close_report",
        "discovered_physical_path": "audit/EPIC-022_close_report.md",
        "epic_id": "HDE-EPIC022",
    },
    {
        "artifact_key": "epic022.manifest",
        "discovered_physical_path": "audit/EPIC-022_MANIFEST.json",
        "epic_id": "HDE-EPIC022",
    },
    {
        "artifact_key": "epic022.token_matrix",
        "discovered_physical_path": "audit/qa/hde-epic022/token_evidence_matrix.md",
        "epic_id": "HDE-EPIC022",
    },
    {
        "artifact_key": "epic022.acceptance_map",
        "discovered_physical_path": "docs/acceptance_map_epic022.json",
        "epic_id": "HDE-EPIC022",
    },
    {
        "artifact_key": "audit.cli.two_run_identity",
        "discovered_physical_path": "artifacts/audit/cli/two_run_identity.log",
        "record_type": "audit_cli_log",
    },
]
EPIC024_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "epic024.acceptance_map",
        "discovered_physical_path": "docs/acceptance_map_epic024.json",
        "epic_id": "HDE-EPIC024",
    },
    {
        "artifact_key": "epic024.token_matrix",
        "discovered_physical_path": "audit/qa/hde-epic024/token_evidence_matrix.md",
        "epic_id": "HDE-EPIC024",
    },
    {
        "artifact_key": "epic024.acceptance_map_viability",
        "discovered_physical_path": "audit/qa/hde-epic024/acceptance_map_viability.log",
        "epic_id": "HDE-EPIC024",
    },
    {
        "artifact_key": "epic024.qa_step_logs_manifest",
        "discovered_physical_path": "audit/qa/hde-epic024/qa_step_logs_manifest.json",
        "epic_id": "HDE-EPIC024",
    },
    {
        "artifact_key": "epic024.qa_meta_doc_deltas",
        "discovered_physical_path": "audit/qa/hde-epic024/00_meta/doc_deltas.md",
        "epic_id": "HDE-EPIC024",
    },
    {
        "artifact_key": "epic024.doc_deltas",
        "discovered_physical_path": "audit/docdeltas/hde-epic024_doc_deltas.md",
        "epic_id": "HDE-EPIC024",
    },
    {
        "artifact_key": "epic024.close_report",
        "discovered_physical_path": "audit/EPIC-024_close_report.md",
        "epic_id": "HDE-EPIC024",
    },
    {
        "artifact_key": "epic024.manifest",
        "discovered_physical_path": "audit/EPIC-024_MANIFEST.json",
        "epic_id": "HDE-EPIC024",
    },
]

EPIC021_SUPERSEDED_INDEX_KEYS = {
    (
        "audit.qa.hde_epic021.checks.d00_bootstrap.primary.log",
        "audit/qa/hde-epic021/checks/D00_bootstrap/primary.log",
    ),
}

EPIC021_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "epic021.acceptance_map",
        "discovered_physical_path": "docs/acceptance_map_epic021.json",
        "epic_id": "HDE-EPIC021",
    },
    {
        "artifact_key": "epic021.token_matrix",
        "discovered_physical_path": "audit/qa/hde-epic021/token_evidence_matrix.md",
        "epic_id": "HDE-EPIC021",
    },
    {
        "artifact_key": "epic021.acceptance_map_viability",
        "discovered_physical_path": "audit/qa/hde-epic021/acceptance_map_viability.log",
        "epic_id": "HDE-EPIC021",
        "tokens": ["QA_ACCEPTANCE_MAP_VIABILITY_OK"],
    },
    {
        "artifact_key": "epic021.qa_step_logs_manifest",
        "discovered_physical_path": "audit/qa/hde-epic021/qa_step_logs_manifest.json",
        "epic_id": "HDE-EPIC021",
        "tokens": ["QA_HARNESS_DISCIPLINE_OK"],
    },
    {
        "artifact_key": "epic021.doc_deltas",
        "discovered_physical_path": "audit/docdeltas/hde-epic021_doc_deltas.md",
        "epic_id": "HDE-EPIC021",
        "tokens": ["DOC_DELTA_PRESENT_OK"],
    },
    {
        "artifact_key": "epic021.doc_delta_capture",
        "discovered_physical_path": "audit/qa/hde-epic021/00_meta/doc_deltas.md",
        "epic_id": "HDE-EPIC021",
    },
    {
        "artifact_key": "epic021.qa_readme",
        "discovered_physical_path": "audit/qa/hde-epic021/README.md",
        "epic_id": "HDE-EPIC021",
        "tokens": ["QA_HARNESS_DISCIPLINE_OK"],
    },
    {
        "artifact_key": "epic021.close_report",
        "discovered_physical_path": "audit/EPIC-021_close_report.md",
        "epic_id": "HDE-EPIC021",
        "tokens": ["QA_POSTCOMMIT_CHECKLIST_OK"],
    },
    {
        "artifact_key": "epic021.manifest",
        "discovered_physical_path": "audit/EPIC-021_MANIFEST.json",
        "epic_id": "HDE-EPIC021",
        "tokens": ["QA_POSTCOMMIT_CHECKLIST_OK"],
    },
    {
        "artifact_key": "audit.qa.hde_epic021.checks.d00_bootstrap.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic021/checks/d00-bootstrap/primary.log",
        "epic_id": "HDE-EPIC021",
        "tokens": ["QA_BOOTSTRAP_OK"],
    },
    {
        "artifact_key": "audit.qa.hde_epic021.checks.po_epic021_live_qa.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic021/checks/po-epic021-live-qa/primary.log",
        "epic_id": "HDE-EPIC021",
        "tokens": [
            "CLI_NO_ALT_JSON_OK",
            "ERROR_JSON_CANON_OK",
            "ENV_RAILS_POLICY_OK",
            "DOC_DELTA_PRESENT_OK",
            "QA_HARNESS_DISCIPLINE_OK",
            "TESTS_PASS_OK",
        ],
    },
    {
        "artifact_key": "audit.qa.hde_epic021.checks.bootstrap_tooling_classification.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic021/checks/bootstrap-tooling-classification/primary.log",
        "epic_id": "HDE-EPIC021",
        "tokens": ["QA_BOOTSTRAP_TOOLING_FAIL"],
    },
    {
        "artifact_key": "epic021.bootstrap_tooling_failure",
        "discovered_physical_path": "audit/qa/hde-epic021/00_meta/bootstrap_tooling_failure.log",
        "epic_id": "HDE-EPIC021",
        "tokens": ["QA_BOOTSTRAP_TOOLING_FAIL"],
    },
    {
        "artifact_key": "audit.qa.hde_epic021.checks.po_precommit.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic021/checks/po-precommit/primary.log",
        "epic_id": "HDE-EPIC021",
        "tokens": [
            "DETERMINISM_ENV_PINS_OK",
            "ENV_RAILS_POLICY_OK",
            "QA_PRECOMMIT_CHECKLIST_OK",
        ],
    },
    {
        "artifact_key": "audit.qa.hde_epic021.checks.po_postcommit.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic021/checks/po-postcommit/primary.log",
        "epic_id": "HDE-EPIC021",
        "tokens": [
            "CI_CHECK_MIRROR_SCHEMA_OK",
            "EVIDENCE_INDEX_HASH_OK",
            "EVIDENCE_INDEX_MIRROR_OK",
            "EVIDENCE_INDEX_UPDATED_OK",
            "EVIDENCE_PATHS_VALIDATED_OK",
            "JSON_CANONICAL_CHECK_OK",
            "CLI_READER_PARITY_OK",
            "MACHINE_MIRROR_UPDATED_OK",
            "QA_POSTCOMMIT_CHECKLIST_OK",
            "SANITY_PIPELINE_OK",
        ],
    },
    {
        "artifact_key": "audit.qa.hde_epic021.checks.acceptance_map_viability.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic021/checks/acceptance-map-viability/primary.log",
        "epic_id": "HDE-EPIC021",
        "tokens": ["QA_ACCEPTANCE_MAP_VIABILITY_OK"],
    },
]


EPIC027_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "epic027.acceptance_map",
        "discovered_physical_path": "docs/acceptance_map_epic027.json",
        "epic_id": "HDE-EPIC027",
    },
    {
        "artifact_key": "epic027.token_matrix",
        "discovered_physical_path": "audit/qa/hde-epic027/token_evidence_matrix.md",
        "epic_id": "HDE-EPIC027",
    },
    {
        "artifact_key": "epic027.acceptance_map_viability",
        "discovered_physical_path": "audit/qa/hde-epic027/acceptance_map_viability.log",
        "epic_id": "HDE-EPIC027",
    },
    {
        "artifact_key": "epic027.qa_step_logs_manifest",
        "discovered_physical_path": "audit/qa/hde-epic027/qa_step_logs_manifest.json",
        "epic_id": "HDE-EPIC027",
    },
    {
        "artifact_key": "epic027.doc_deltas",
        "discovered_physical_path": "audit/qa/hde-epic027/00_meta/doc_deltas.md",
        "epic_id": "HDE-EPIC027",
    },
    {
        "artifact_key": "epic027.close_report",
        "discovered_physical_path": "audit/EPIC-027_close_report.md",
        "epic_id": "HDE-EPIC027",
    },
    {
        "artifact_key": "epic027.manifest",
        "discovered_physical_path": "audit/EPIC-027_MANIFEST.json",
        "epic_id": "HDE-EPIC027",
    },
    {
        "artifact_key": "audit.qa.hde_epic027.checks.gate_update_evidence_index_write.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic027/checks/gate_update_evidence_index_write/primary.log",
        "epic_id": "HDE-EPIC027",
    },
    {
        "artifact_key": "audit.qa.hde_epic027.checks.gate_orientation_demo_write.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic027/checks/gate_orientation_demo_write/primary.log",
        "epic_id": "HDE-EPIC027",
    },
    {
        "artifact_key": "audit.qa.hde_epic027.checks.gate_update_evidence_index_check.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic027/checks/gate_update_evidence_index_check/primary.log",
        "epic_id": "HDE-EPIC027",
    },
    {
        "artifact_key": "audit.qa.hde_epic027.checks.gate_orientation_demo_check.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic027/checks/gate_orientation_demo_check/primary.log",
        "epic_id": "HDE-EPIC027",
    },
    {
        "artifact_key": "audit.qa.hde_epic027.checks.gate_evidence_paths_validation.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic027/checks/gate_evidence_paths_validation/primary.log",
        "epic_id": "HDE-EPIC027",
    },
    {
        "artifact_key": "audit.qa.hde_epic027.checks.gate_lf_endings.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic027/checks/gate_lf_endings/primary.log",
        "epic_id": "HDE-EPIC027",
    },
    {
        "artifact_key": "audit.qa.hde_epic027.checks.gate_mirror_schema.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic027/checks/gate_mirror_schema/primary.log",
        "epic_id": "HDE-EPIC027",
    },
]

EPIC028_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "epic028.acceptance_map",
        "discovered_physical_path": "docs/acceptance_map_epic028.json",
        "epic_id": "HDE-EPIC028",
    },
    {
        "artifact_key": "epic028.token_matrix",
        "discovered_physical_path": "audit/qa/hde-epic028/token_evidence_matrix.md",
        "epic_id": "HDE-EPIC028",
    },
    {
        "artifact_key": "epic028.acceptance_map_viability",
        "discovered_physical_path": "audit/qa/hde-epic028/acceptance_map_viability.log",
        "epic_id": "HDE-EPIC028",
    },
    {
        "artifact_key": "epic028.qa_step_logs_manifest",
        "discovered_physical_path": "audit/qa/hde-epic028/qa_step_logs_manifest.json",
        "epic_id": "HDE-EPIC028",
    },
    {
        "artifact_key": "epic028.close_report",
        "discovered_physical_path": "audit/EPIC-028_close_report.md",
        "epic_id": "HDE-EPIC028",
    },
    {
        "artifact_key": "epic028.manifest",
        "discovered_physical_path": "audit/EPIC-028_MANIFEST.json",
        "epic_id": "HDE-EPIC028",
    },
    {
        "artifact_key": "epic028.ops01.created_files_sha256",
        "discovered_physical_path": "audit/ops/hde-epic028/ops-01/created_files_sha256.txt",
        "epic_id": "HDE-EPIC028",
    },
    {
        "artifact_key": "audit.qa.hde_epic028.checks.acceptance_map_viability.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic028/checks/acceptance-map-viability/primary.log",
        "epic_id": "HDE-EPIC028",
    },
]

EPIC029_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "epic029.acceptance_map",
        "discovered_physical_path": "docs/acceptance_map_epic029.json",
        "epic_id": "HDE-EPIC029",
    },
    {
        "artifact_key": "epic029.token_matrix",
        "discovered_physical_path": "audit/qa/hde-epic029/token_evidence_matrix.md",
        "epic_id": "HDE-EPIC029",
    },
    {
        "artifact_key": "epic029.acceptance_map_viability",
        "discovered_physical_path": "audit/qa/hde-epic029/acceptance_map_viability.log",
        "epic_id": "HDE-EPIC029",
    },
    {
        "artifact_key": "epic029.qa_step_logs_manifest",
        "discovered_physical_path": "audit/qa/hde-epic029/qa_step_logs_manifest.json",
        "epic_id": "HDE-EPIC029",
    },
    {
        "artifact_key": "epic029.doc_deltas",
        "discovered_physical_path": "audit/docdeltas/hde-epic029_doc_deltas.md",
        "epic_id": "HDE-EPIC029",
    },
    {
        "artifact_key": "epic029.drain_targets",
        "discovered_physical_path": "audit/docdeltas/hde-epic029_drain_targets.md",
        "epic_id": "HDE-EPIC029",
    },
    {
        "artifact_key": "epic029.close_report",
        "discovered_physical_path": "audit/EPIC-029_close_report.md",
        "epic_id": "HDE-EPIC029",
    },
    {
        "artifact_key": "epic029.manifest",
        "discovered_physical_path": "audit/EPIC-029_MANIFEST.json",
        "epic_id": "HDE-EPIC029",
    },
    {
        "artifact_key": "audit.qa.hde_epic029.checks.acceptance_map_viability.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic029/checks/acceptance-map-viability/primary.log",
        "epic_id": "HDE-EPIC029",
    },
    {
        "artifact_key": "audit.qa.hde_epic029.checks.po_epic_close_live_qa.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic029/checks/po-epic-close-live-qa/primary.log",
        "epic_id": "HDE-EPIC029",
    },
    {
        "artifact_key": "audit.qa.hde_epic029.checks.po_precommit.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic029/checks/po-precommit/primary.log",
        "epic_id": "HDE-EPIC029",
    },
    {
        "artifact_key": "audit.qa.hde_epic029.checks.po_postcommit.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic029/checks/po-postcommit/primary.log",
        "epic_id": "HDE-EPIC029",
    },
]


EPIC031_PR01_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "epic031.pr01.policies_pinned",
        "discovered_physical_path": "artifacts/vendor/policies_pinned.md",
        "epic_id": "HDE-EPIC031",
        "record_type": "epic031_pr01_evidence",
        "schema_version": "1.0",
        "produced_at_utc": "2026-05-10T15:38:37Z",
        "notes": "EPIC031 PR-01 pinned SAFE rails provider policy evidence",
    },
    {
        "artifact_key": "vendor.retry_after_parse",
        "discovered_physical_path": "artifacts/vendor/retry_after_parse.log",
        "epic_id": "HDE-EPIC031",
        "record_type": "epic031_pr01_evidence",
        "schema_version": "1.0",
        "produced_at_utc": "2026-05-10T15:38:37Z",
        "notes": "EPIC031 PR-01 Retry-After deterministic parse evidence",
    },
    {
        "artifact_key": "epic031.pr01.open_rails_policy_proof",
        "discovered_physical_path": "audit/qa/hde-epic031/pr-01/open_rails_policy_proof.json",
        "epic_id": "HDE-EPIC031",
        "record_type": "epic031_pr01_evidence",
        "schema_version": "1.0",
        "produced_at_utc": "2026-05-10T15:38:37Z",
        "notes": "EPIC031 PR-01 open rails policy proof",
    },
    {
        "artifact_key": "epic031.pr01.retry_backoff_429_proof",
        "discovered_physical_path": "audit/qa/hde-epic031/pr-01/retry_backoff_429_proof.json",
        "epic_id": "HDE-EPIC031",
        "record_type": "epic031_pr01_evidence",
        "schema_version": "1.0",
        "produced_at_utc": "2026-05-10T15:38:37Z",
        "notes": "EPIC031 PR-01 retry, backoff, and 429 typed proof",
    },
    {
        "artifact_key": "epic031.pr01.closed_default_open_exception_rails",
        "discovered_physical_path": "audit/qa/hde-epic031/pr-01/closed_default_open_exception_rails.json",
        "epic_id": "HDE-EPIC031",
        "record_type": "epic031_pr01_evidence",
        "schema_version": "1.0",
        "produced_at_utc": "2026-05-10T15:38:37Z",
        "notes": "EPIC031 PR-01 closed default and open exception rails proof",
    },
]

EPIC031_PR02_SUPERSEDED_INDEX_KEYS = {
    ("epic031.pr02.keys_only_sample", "artifacts/logs/keys_only.sample.jsonl"),
    ("epic031.pr02.rails_open_scope", "artifacts/ops/rails_open_scope.txt"),
}

EPIC031_PR02_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "epic031.pr02.vendor_keys_only_sample",
        "discovered_physical_path": "audit/qa/hde-epic031/pr-02/vendor_keys_only.sample.jsonl",
        "epic_id": "HDE-EPIC031",
        "record_type": "epic031_pr02_evidence",
        "schema_version": "1.0",
        "produced_at_utc": "2026-05-10T16:20:00Z",
        "notes": "EPIC031 PR-02 SAFE rails keys-only vendor log sample",
        "tokens": ["VENDOR_NO_PAYLOAD_LOGGING_OK", "ENV_RAILS_POLICY_OK"],
    },
    {
        "artifact_key": "epic031.pr02.vendor_rails_scope",
        "discovered_physical_path": "audit/qa/hde-epic031/pr-02/vendor_rails_scope.txt",
        "epic_id": "HDE-EPIC031",
        "record_type": "epic031_pr02_evidence",
        "schema_version": "1.0",
        "produced_at_utc": "2026-05-10T16:20:00Z",
        "notes": "EPIC031 PR-02 local deterministic vendor rails scope for log posture",
        "tokens": ["ENV_RAILS_POLICY_OK"],
    },
    {
        "artifact_key": "epic031.pr02.keys_only_log_redaction",
        "discovered_physical_path": "audit/qa/hde-epic031/pr-02/keys_only_log_redaction.json",
        "epic_id": "HDE-EPIC031",
        "record_type": "epic031_pr02_evidence",
        "schema_version": "1.0",
        "produced_at_utc": "2026-05-10T16:20:00Z",
        "notes": "EPIC031 PR-02 keys-only payload and secret redaction proof",
        "tokens": ["VENDOR_NO_PAYLOAD_LOGGING_OK"],
    },
    {
        "artifact_key": "epic031.pr02.bounded_label_observability",
        "discovered_physical_path": "audit/qa/hde-epic031/pr-02/bounded_label_observability.json",
        "epic_id": "HDE-EPIC031",
        "record_type": "epic031_pr02_evidence",
        "schema_version": "1.0",
        "produced_at_utc": "2026-05-10T16:20:00Z",
        "notes": "EPIC031 PR-02 bounded label observability proof",
        "tokens": ["VENDOR_NO_PAYLOAD_LOGGING_OK", "ENV_RAILS_POLICY_OK"],
    },
    {
        "artifact_key": "epic031.pr02.secret_redaction_scan",
        "discovered_physical_path": "audit/qa/hde-epic031/pr-02/secret_redaction_scan.log",
        "epic_id": "HDE-EPIC031",
        "record_type": "epic031_pr02_evidence",
        "schema_version": "1.0",
        "produced_at_utc": "2026-05-10T16:20:00Z",
        "notes": "EPIC031 PR-02 deterministic redaction scan log",
        "tokens": ["VENDOR_NO_PAYLOAD_LOGGING_OK", "TESTS_PASS_OK"],
    },
]

EPIC031_PR03_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "epic031.pr03.evidence_family_map",
        "discovered_physical_path": "audit/qa/hde-epic031/pr-03/evidence_family_map.json",
        "epic_id": "HDE-EPIC031",
        "record_type": "epic031_pr03_evidence",
        "schema_version": "1.0",
        "produced_at_utc": "2026-05-10T17:05:00Z",
        "notes": "EPIC031 PR-03 SAFE rails evidence family map for governed index coherence",
    },
    {
        "artifact_key": "epic031.pr03.safe_rails_evidence_coherence",
        "discovered_physical_path": "audit/qa/hde-epic031/pr-03/safe_rails_evidence_coherence.json",
        "epic_id": "HDE-EPIC031",
        "record_type": "epic031_pr03_evidence",
        "schema_version": "1.0",
        "produced_at_utc": "2026-05-10T17:05:00Z",
        "notes": "EPIC031 PR-03 SAFE rails Human Index, Machine Mirror, hash, and path-proof coherence evidence",
    },
    {
        "artifact_key": "epic031.pr03.evidence_refresh_log",
        "discovered_physical_path": "audit/qa/hde-epic031/pr-03/evidence_refresh.log",
        "epic_id": "HDE-EPIC031",
        "record_type": "epic031_pr03_evidence",
        "schema_version": "1.0",
        "produced_at_utc": "2026-05-10T17:05:00Z",
        "notes": "EPIC031 PR-03 evidence refresh log with generator outcomes and validation command roster",
    },
]

EPIC030_PR02_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "epic030.pr02.dev_sampler_http_headers",
        "discovered_physical_path": "audit/qa/hde-epic030/pr-02/dev_sampler_http_headers.txt",
        "epic_id": "HDE-EPIC030",
        "record_type": "epic030_pr02_evidence",
        "schema_version": "1.0",
        "notes": "EPIC030 PR-02 dev sampler harness HTTP headers evidence",
    },
    {
        "artifact_key": "epic030.pr02.dev_sampler_http_body",
        "discovered_physical_path": "audit/qa/hde-epic030/pr-02/dev_sampler_http_body.json",
        "epic_id": "HDE-EPIC030",
        "record_type": "epic030_pr02_evidence",
        "schema_version": "1.0",
        "notes": "EPIC030 PR-02 dev sampler harness HTTP body evidence",
    },
    {
        "artifact_key": "epic030.pr02.dev_sampler_two_run_identity",
        "discovered_physical_path": "audit/qa/hde-epic030/pr-02/dev_sampler_two_run_identity.json",
        "epic_id": "HDE-EPIC030",
        "record_type": "epic030_pr02_evidence",
        "schema_version": "1.0",
        "notes": "EPIC030 PR-02 dev sampler two-run identity evidence",
    },
    {
        "artifact_key": "epic030.pr02.dev_sampler_seed_only",
        "discovered_physical_path": "audit/qa/hde-epic030/pr-02/dev_sampler_seed_only.json",
        "epic_id": "HDE-EPIC030",
        "record_type": "epic030_pr02_evidence",
        "schema_version": "1.0",
        "notes": "EPIC030 PR-02 dev sampler seed-only metadata evidence",
    },
]

EPIC030_PR03_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "epic030.pr03.compat_parity_binding",
        "discovered_physical_path": "audit/qa/hde-epic030/pr-03/compat_parity_binding.log",
        "epic_id": "HDE-EPIC030",
        "record_type": "epic030_pr03_evidence",
        "schema_version": "1.0",
        "notes": "EPIC030 PR-03 compat AB↔BA parity binding evidence for HDE-DISS002.6",
    },
    {
        "artifact_key": "epic030.pr03.compat_identity_binding",
        "discovered_physical_path": "audit/qa/hde-epic030/pr-03/compat_identity_binding.log",
        "epic_id": "HDE-EPIC030",
        "record_type": "epic030_pr03_evidence",
        "schema_version": "1.0",
        "notes": "EPIC030 PR-03 compat identity-hash binding evidence for HDE-DISS002.6",
    },
    {
        "artifact_key": "epic030.pr03.category_order_binding",
        "discovered_physical_path": "audit/qa/hde-epic030/pr-03/category_order_binding.log",
        "epic_id": "HDE-EPIC030",
        "record_type": "epic030_pr03_evidence",
        "schema_version": "1.0",
        "notes": "EPIC030 PR-03 category-order and narrative key-table binding evidence for HDE-DISS002.6",
    },
]

EPIC030_PR04_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "epic030.pr04.band_thresholds_diff",
        "discovered_physical_path": "audit/qa/hde-epic030/pr-04/band_thresholds_diff.json",
        "epic_id": "HDE-EPIC030",
        "record_type": "epic030_pr04_evidence",
        "schema_version": "1.0",
        "notes": "EPIC030 PR-04 compact threshold diffs for HDE-DISS005.3",
    },
    {
        "artifact_key": "epic030.pr04.band_thresholds_identity_hash",
        "discovered_physical_path": "audit/qa/hde-epic030/pr-04/band_thresholds_identity_hash.txt",
        "epic_id": "HDE-EPIC030",
        "record_type": "epic030_pr04_evidence",
        "schema_version": "1.0",
        "notes": "EPIC030 PR-04 LF-terminated compat identity hashes for tuning runs (HDE-DISS005.3)",
    },
    {
        "artifact_key": "epic030.pr04.band_edges_binding",
        "discovered_physical_path": "audit/qa/hde-epic030/pr-04/band_edges_binding.log",
        "epic_id": "HDE-EPIC030",
        "record_type": "epic030_pr04_evidence",
        "schema_version": "1.0",
        "notes": "EPIC030 PR-04 constants-pack band-edge binding evidence for HDE-DISS005.2",
    },
]

EPIC030_PR05_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "epic030.pr05.category_framework_binding",
        "discovered_physical_path": "audit/qa/hde-epic030/pr-05/category_framework_binding.log",
        "epic_id": "HDE-EPIC030",
        "record_type": "epic030_pr05_evidence",
        "schema_version": "1.0",
        "notes": "EPIC030 PR-05 category-framework binding evidence for HDE-DISS006.3/.4/.5",
    },
    {
        "artifact_key": "epic030.pr05.per_channel_mechanics",
        "discovered_physical_path": "audit/qa/hde-epic030/pr-05/per_channel_mechanics.json",
        "epic_id": "HDE-EPIC030",
        "record_type": "epic030_pr05_evidence",
        "schema_version": "1.0",
        "notes": "EPIC030 PR-05 per-channel mechanics evidence for canonical NN-NN and circuit scope (HDE-DISS006.3)",
    },
    {
        "artifact_key": "epic030.pr05.category_canonical_compare",
        "discovered_physical_path": "audit/qa/hde-epic030/pr-05/category_canonical_compare.log",
        "epic_id": "HDE-EPIC030",
        "record_type": "epic030_pr05_evidence",
        "schema_version": "1.0",
        "notes": "EPIC030 PR-05 canonical JSON compare evidence for category framework (HDE-DISS006.4)",
    },
]

EPIC032_PR01_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "epic032.pr01.router_key_table_10x4",
        "discovered_physical_path": "audit/gates/narratives/keys_10x4.table.json",
        "epic_id": "HDE-EPIC032",
        "record_type": "epic032_pr01_evidence",
        "schema_version": "1.0",
        "tokens": ["JSON_CANONICAL_CHECK_OK"],
        "notes": "EPIC032 PR-01 canonical narrative router 10x4 coverage table for HDE-FERM002.2",
    },
    {
        "artifact_key": "epic032.pr01.router_parity_abba",
        "discovered_physical_path": "artifacts/narratives/router/parity_abba.log",
        "epic_id": "HDE-EPIC032",
        "record_type": "epic032_pr01_evidence",
        "schema_version": "1.0",
        "tokens": ["TWO_RUN_IDENTITY_OK", "COMPOSITE_ABBA_IDENTITY_OK"],
        "notes": "EPIC032 PR-01 keys-only router two-run identity and AB↔BA coherence log for HDE-FERM002.2",
    },
    {
        "artifact_key": "epic032.pr01.router_cli_http_parity",
        "discovered_physical_path": "artifacts/narratives/router/cli_http_parity.log",
        "epic_id": "HDE-EPIC032",
        "record_type": "epic032_pr01_evidence",
        "schema_version": "1.0",
        "tokens": ["CLI_READER_PARITY_OK"],
        "notes": "EPIC032 PR-01 keys-only aux-preview CLI admin output to aux HTTP header parity log for HDE-FERM002.2",
    },
]

EPIC032_PR02_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "epic032.pr02.registry_diff",
        "discovered_physical_path": "audit/gates/narratives/registry.diff.json",
        "epic_id": "HDE-EPIC032",
        "record_type": "epic032_pr02_evidence",
        "schema_version": "1.0",
        "tokens": ["JSON_CANONICAL_CHECK_OK"],
        "notes": "EPIC032 PR-02 canonical narrative registry diff evidence for HDE-FERM003.2",
    },
    {
        "artifact_key": "epic032.pr02.pack_identity",
        "discovered_physical_path": "audit/gates/narratives/pack_identity.txt",
        "epic_id": "HDE-EPIC032",
        "record_type": "epic032_pr02_evidence",
        "schema_version": "1.0",
        "tokens": ["TWO_RUN_IDENTITY_OK"],
        "notes": "EPIC032 PR-02 pack identity evidence from canonical manifest bytes for HDE-FERM003.2",
    },
    {
        "artifact_key": "epic032.pr02.doc_deltas",
        "discovered_physical_path": "audit/docdeltas/hde-epic032_doc_deltas.md",
        "epic_id": "HDE-EPIC032",
        "record_type": "epic032_pr02_evidence",
        "schema_version": "1.0",
        "tokens": ["DOC_DELTA_PRESENT_OK"],
        "notes": "EPIC032 PR-02 Doc-Delta posture record for HDE-FERM003.2",
    },
]

EPIC032_PR03_SUPERSEDED_INDEX_KEYS = {
    ("epic032.pr03.adapter_selection", "artifacts/db_bridge/adapter_selection.snapshot.json"),
}

EPIC034_PR01_SUPERSEDED_INDEX_KEYS = {
    ("epic034.pr01.source_selection_snapshot", "artifacts/vendor/hdapi_v2/source_selection.snapshot.json"),
    ("epic034.pr01.v1_legacy_guard", "artifacts/vendor/hdapi_v2/v1_legacy_guard.log"),
    ("epic034.pr01.doc_deltas", "audit/docdeltas/hde-epic034_doc_deltas.md"),
    ("epic034.pr01.qa_meta_doc_deltas", "audit/qa/hde-epic034/00_meta/doc_deltas.md"),
}

EPIC034_PR02_SUPERSEDED_INDEX_KEYS = {
    ("hdapi_v2.request_shaping", "artifacts/vendor/hdapi_v2/request_shaping.snapshot.json"),
    ("epic034.pr02.request_shaping_check", "audit/qa/hde-epic034/pr-02/request_shaping_check.log"),
}

EPIC034_PR03_SUPERSEDED_INDEX_KEYS = {
    ("hdapi_v2.response_mapping", "artifacts/vendor/hdapi_v2/response_mapping.snapshot.json"),
    ("epic034.pr03.response_mapping_check", "audit/qa/hde-epic034/pr-03/response_mapping_check.log"),
    ("epic034.pr03.doc_deltas", "audit/docdeltas/hde-epic034_doc_deltas.md"),
    ("epic034.pr03.qa_meta_doc_deltas", "audit/qa/hde-epic034/00_meta/doc_deltas.md"),
}

EPIC034_PR04_SUPERSEDED_INDEX_KEYS = {
    ("hdapi_v2.adapter_boundary_proof", "artifacts/vendor/hdapi_v2/adapter_boundary_proof.log"),
    ("epic034.pr04.boundary_check", "audit/qa/hde-epic034/pr-04/boundary_check.log"),
    ("epic034.pr04.doc_deltas", "audit/docdeltas/hde-epic034_doc_deltas.md"),
    ("epic034.pr04.qa_meta_doc_deltas", "audit/qa/hde-epic034/00_meta/doc_deltas.md"),
    ("epic034.pr04.w005_final_validation_log", "audit/qa/hde-epic034/pr-04/w-005_final_validation.log"),
    ("epic034.pr04.w005_final_validation_report", "audit/qa/hde-epic034/pr-04/w-005_final_validation_report.md"),
}

EPIC034_PR06_SUPERSEDED_INDEX_KEYS = {
    ("epic034.pr04.doc_deltas", "audit/docdeltas/hde-epic034_doc_deltas.md"),
    ("epic034.pr04.qa_meta_doc_deltas", "audit/qa/hde-epic034/00_meta/doc_deltas.md"),
}

EPIC037_PR05_SUPERSEDED_INDEX_KEYS = {
    ("epic037.pr05.doc_deltas", "audit/docdeltas/hde-epic037_doc_deltas.md"),
    ("epic037.pr05.qa_meta_doc_deltas", "audit/qa/hde-epic037/00_meta/doc_deltas.md"),
}

EPIC032_PR03_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "db_bridge.adapter_selection.snapshot",
        "discovered_physical_path": "artifacts/db_bridge/adapter_selection.snapshot.json",
        "epic_id": "HDE-EPIC032",
        "record_type": "epic032_pr03_evidence",
        "schema_version": "1.0",
        "tokens": ["DB_CONN_ENV_OK"],
        "notes": "EPIC032 PR-03 DBAccess provider selection and guarded bridge fallback evidence for HDE-FERM004.2",
    },
]


EPIC032_PR04_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "epic032.pr04.env_connectivity_nondev_failure",
        "discovered_physical_path": "artifacts/runtime/env_connectivity.nondev_failure.json",
        "epic_id": "HDE-EPIC032",
        "record_type": "epic032_pr04_evidence",
        "schema_version": "1.0",
        "tokens": ["DB_CONN_ENV_OK", "JSON_CANONICAL_CHECK_OK"],
        "notes": "EPIC032 PR-04 non-dev total-failure typed-error and numeric-free posture evidence for HDE-FERM004.3/.4",
    },
    {
        "artifact_key": "epic032.pr04.ops01.provider_parity_closure_decision",
        "discovered_physical_path": "audit/ops/hde-epic032/db-provider-parity/provider_parity_closure_decision.json",
        "epic_id": "HDE-EPIC032",
        "record_type": "epic032_pr04_ops_evidence",
        "schema_version": "1.0",
        "notes": "EPIC032 PR-04 OPS-01 provider parity closure decision bound as OPS evidence only (non-claiming)",
    },
]


RUNTIME_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "runtime.env_connectivity",
        "discovered_physical_path": "artifacts/runtime/env_connectivity.snapshot.json",
        "epic_id": "HDE-EPIC038",
        "record_type": "runtime_env_connectivity",
        "schema_version": "2",
        "tokens": ["DEV_DB_BRIDGE_FALLBACK_OK"],
        "notes": "Canonical runtime environment connectivity snapshot carrying the PF04 dev DB bridge fallback acceptance token; duplicate PR-specific current keys are retired.",
    },
]


EPIC033_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "hdapi_v2.source_inventory_json",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/source_inventory.json",
        "epic_id": "HDE-EPIC033",
        "record_type": "hdapi_v2_contract_inventory",
        "schema_version": "1.0",
        "tokens": ["JSON_CANONICAL_CHECK_OK"],
        "notes": "EPIC033 PR-01 HDAPI v2 and legacy v1 public documentation source inventory for HDE-FERM006.1",
    },
    {
        "artifact_key": "hdapi_v2.source_inventory_md",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/source_inventory.md",
        "epic_id": "HDE-EPIC033",
        "record_type": "hdapi_v2_contract_inventory",
        "schema_version": "1.0",
        "notes": "EPIC033 PR-01 human-readable HDAPI v2 source inventory summary and AI-boundary classification",
    },
    {
        "artifact_key": "hdapi_v2.openapi_validation",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/openapi_validation.log",
        "epic_id": "HDE-EPIC033",
        "record_type": "hdapi_v2_contract_inventory",
        "schema_version": "1.0",
        "notes": "EPIC033 PR-01 validation and quarantine posture for v2-routes.yaml, v1-routes.yaml, and suspect OpenAPI artifacts",
    },
    {
        "artifact_key": "hdapi_v2.known_anomalies",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/known_anomalies.md",
        "epic_id": "HDE-EPIC033",
        "record_type": "hdapi_v2_contract_inventory",
        "schema_version": "1.0",
        "notes": "EPIC033 PR-01 quarantine ledger for suspect api-reference/openapi.json and no-claim boundaries",
    },
    {
        "artifact_key": "hdapi_v2.endpoint_reference",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/endpoint_reference.csv",
        "epic_id": "HDE-EPIC033",
        "record_type": "hdapi_v2_contract_inventory",
        "schema_version": "1.0",
        "notes": "EPIC033 PR-01 endpoint reference distinguishing recommended v2 chart routes from legacy v1 BodyGraph routes for HDE-FERM006.3",
    },
    {
        "artifact_key": "hdapi_v2.contract_map",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/contract_map.json",
        "epic_id": "HDE-EPIC033",
        "record_type": "hdapi_v2_contract_inventory",
        "schema_version": "1.0",
        "tokens": ["JSON_CANONICAL_CHECK_OK"],
        "notes": "EPIC033 PR-01 canonical contract map binding validated route specs to v2 and legacy v1 route families",
    },
    {
        "artifact_key": "epic033.acceptance_map",
        "discovered_physical_path": "docs/acceptance_map_epic033.json",
        "epic_id": "HDE-EPIC033",
        "record_type": "epic033_baseline_pointer",
        "schema_version": "1.0",
        "tokens": ["JSON_CANONICAL_CHECK_OK"],
        "notes": "EPIC033 PR-01 acceptance baseline map using existing registry-valid tokens only",
    },
    {
        "artifact_key": "epic033.token_matrix",
        "discovered_physical_path": "audit/qa/hde-epic033/token_evidence_matrix.md",
        "epic_id": "HDE-EPIC033",
        "record_type": "epic033_baseline_pointer",
        "schema_version": "1.0",
        "notes": "EPIC033 PR-01 token evidence matrix with no vendor-v2-specific token",
    },
    {
        "artifact_key": "epic033.acceptance_map_viability",
        "discovered_physical_path": "audit/qa/hde-epic033/acceptance_map_viability.log",
        "epic_id": "HDE-EPIC033",
        "record_type": "epic033_baseline_pointer",
        "schema_version": "1.0",
        "notes": "EPIC033 PR-01 acceptance-map viability baseline for existing-token posture",
    },
    {
        "artifact_key": "epic033.doc_deltas",
        "discovered_physical_path": "audit/docdeltas/hde-epic033_doc_deltas.md",
        "epic_id": "HDE-EPIC033",
        "record_type": "epic033_baseline_pointer",
        "schema_version": "1.0",
        "tokens": ["DOC_DELTA_PRESENT_OK"],
        "notes": "EPIC033 PR-01 doc-delta baseline pointer",
    },
    {
        "artifact_key": "epic033.qa_meta_doc_deltas",
        "discovered_physical_path": "audit/qa/hde-epic033/00_meta/doc_deltas.md",
        "epic_id": "HDE-EPIC033",
        "record_type": "epic033_baseline_pointer",
        "schema_version": "1.0",
        "tokens": ["DOC_DELTA_PRESENT_OK"],
        "notes": "EPIC033 PR-01 QA meta doc-delta baseline pointer",
    },
]



def _load_epic033_entries() -> list[dict[str, object]]:
    produced_at = None
    source_inventory = ROOT / "artifacts/vendor/hdapi_v2/source_inventory.json"
    if source_inventory.exists():
        try:
            payload = json.loads(source_inventory.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise SystemExit("INVALID_EPIC033_SOURCE_INVENTORY") from exc
        produced = payload.get("generated_at_utc")
        if isinstance(produced, str) and produced:
            produced_at = produced
    entries: list[dict[str, object]] = []
    for entry in EPIC033_PRIMARY_ARTIFACTS:
        normalized = dict(entry)
        if produced_at is not None:
            normalized["produced_at_utc"] = produced_at
        entries.append(normalized)
    return entries
EPIC034_PR01_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "hdapi_v2.source_selection",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/source_selection.snapshot.json",
        "epic_id": "HDE-EPIC034",
        "record_type": "epic034_pr01_source_selection",
        "schema_version": "1.0",
        "tokens": ["JSON_CANONICAL_CHECK_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC034 PR-01 canonical source-selection snapshot for HDE-FERM007.1 derived from governed HDAPI v2 contract inventory",
    },
    {
        "artifact_key": "hdapi_v2.v1_legacy_guard",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/v1_legacy_guard.log",
        "epic_id": "HDE-EPIC034",
        "record_type": "epic034_pr01_source_selection",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC034 PR-01 LF-terminated legacy v1 BodyGraph guard proving v1 routes do not silently collapse into recommended v2 chart routes",
    },
    {
        "artifact_key": "epic034.pr01.source_selection_check",
        "discovered_physical_path": "audit/qa/hde-epic034/pr-01/source_selection_check.log",
        "epic_id": "HDE-EPIC034",
        "record_type": "epic034_pr01_source_selection",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC034 PR-01 source-selection check log for route-family distinction and v1 legacy isolation",
    },
]


def _load_epic034_pr01_entries() -> list[dict[str, object]]:
    produced_at = None
    snapshot = ROOT / "artifacts/vendor/hdapi_v2/source_selection.snapshot.json"
    if snapshot.exists():
        try:
            payload = json.loads(snapshot.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise SystemExit("INVALID_EPIC034_SOURCE_SELECTION_SNAPSHOT") from exc
        produced = payload.get("generated_at_utc")
        if isinstance(produced, str) and produced:
            produced_at = produced
    entries: list[dict[str, object]] = []
    for entry in EPIC034_PR01_PRIMARY_ARTIFACTS:
        normalized = dict(entry)
        if produced_at is not None and normalized.get("record_type") != "epic034_pr01_doc_delta":
            normalized["produced_at_utc"] = produced_at
        entries.append(normalized)
    return entries

EPIC034_PR02_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "hdapi_v2.request_shaping",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/request_shaping.snapshot.json",
        "epic_id": "HDE-EPIC034",
        "record_type": "epic034_pr02_request_shaping",
        "schema_version": "1.0",
        "tokens": ["JSON_CANONICAL_CHECK_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC034 PR-02 canonical request-shaping snapshot for HDE-FERM007.2 derived from governed HDAPI v2 contract inventory and OPS-01 fact summary",
    },
    {
        "artifact_key": "epic034.pr02.request_shaping_check",
        "discovered_physical_path": "audit/qa/hde-epic034/pr-02/request_shaping_check.log",
        "epic_id": "HDE-EPIC034",
        "record_type": "epic034_pr02_request_shaping",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC034 PR-02 LF-terminated request-shaping posture check log for v2 Bearer, v1 HD-Api-Key, geocode, base URL alias, and secret-safety posture",
    },
]


def _load_epic034_pr02_entries() -> list[dict[str, object]]:
    produced_at = None
    snapshot = ROOT / "artifacts/vendor/hdapi_v2/request_shaping.snapshot.json"
    check_log = ROOT / "audit/qa/hde-epic034/pr-02/request_shaping_check.log"
    if not snapshot.exists() or not check_log.exists():
        return []
    try:
        payload = json.loads(snapshot.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit("INVALID_EPIC034_REQUEST_SHAPING_SNAPSHOT") from exc
    produced = payload.get("generated_at_utc")
    if isinstance(produced, str) and produced:
        produced_at = produced
    entries: list[dict[str, object]] = []
    for entry in EPIC034_PR02_PRIMARY_ARTIFACTS:
        normalized = dict(entry)
        if produced_at is not None:
            normalized["produced_at_utc"] = produced_at
        entries.append(normalized)
    return entries


EPIC034_PR03_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "hdapi_v2.response_mapping",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/response_mapping.snapshot.json",
        "epic_id": "HDE-EPIC034",
        "record_type": "epic034_pr03_response_mapping",
        "schema_version": "1.0",
        "tokens": ["JSON_CANONICAL_CHECK_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC034 PR-03 canonical response-envelope mapping snapshot for HDE-FERM007.3 with schema-gap posture and no live vendor conformance claim",
    },
    {
        "artifact_key": "epic034.pr03.response_mapping_check",
        "discovered_physical_path": "audit/qa/hde-epic034/pr-03/response_mapping_check.log",
        "epic_id": "HDE-EPIC034",
        "record_type": "epic034_pr03_response_mapping",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC034 PR-03 LF-terminated response-mapping posture check log for envelope field preservation, schema gaps, secret safety, and non-claims",
    },
    {
        "artifact_key": "epic034.pr03.doc_deltas",
        "discovered_physical_path": "audit/docdeltas/hde-epic034_doc_deltas.md",
        "epic_id": "HDE-EPIC034",
        "record_type": "epic034_pr03_doc_delta",
        "schema_version": "1.0",
        "tokens": ["DOC_DELTA_PRESENT_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC034 PR-03 current-epic draft/staging doc-delta surface for HDE-FERM007.3 response-mapping evidence",
    },
    {
        "artifact_key": "epic034.pr03.qa_meta_doc_deltas",
        "discovered_physical_path": "audit/qa/hde-epic034/00_meta/doc_deltas.md",
        "epic_id": "HDE-EPIC034",
        "record_type": "epic034_pr03_doc_delta",
        "schema_version": "1.0",
        "tokens": ["DOC_DELTA_PRESENT_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC034 PR-03 epic-scoped QA meta doc-delta capture for HDE-FERM007.3 response-mapping evidence",
    },
]


def _load_epic034_pr03_entries() -> list[dict[str, object]]:
    produced_at = None
    snapshot = ROOT / "artifacts/vendor/hdapi_v2/response_mapping.snapshot.json"
    check_log = ROOT / "audit/qa/hde-epic034/pr-03/response_mapping_check.log"
    if not snapshot.exists() or not check_log.exists():
        return []
    try:
        payload = json.loads(snapshot.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit("INVALID_EPIC034_RESPONSE_MAPPING_SNAPSHOT") from exc
    shared_snapshot_promoted = payload.get("epic_id") == "HDE-EPIC035" and payload.get("pf09_subtask_id") == "HDE-FERM008.4"
    produced = payload.get("generated_at_utc")
    if isinstance(produced, str) and produced:
        produced_at = produced
    pr04_doc_delta_active = (
        (ROOT / "artifacts/vendor/hdapi_v2/adapter_boundary_proof.log").exists()
        and (ROOT / "audit/qa/hde-epic034/pr-04/boundary_check.log").exists()
    )
    entries: list[dict[str, object]] = []
    for entry in EPIC034_PR03_PRIMARY_ARTIFACTS:
        if shared_snapshot_promoted and entry.get("discovered_physical_path") == snapshot.relative_to(ROOT).as_posix():
            continue
        if pr04_doc_delta_active and entry.get("record_type") == "epic034_pr03_doc_delta":
            continue
        normalized = dict(entry)
        if produced_at is not None and normalized.get("record_type") != "epic034_pr03_doc_delta":
            normalized["produced_at_utc"] = produced_at
        entries.append(normalized)
    return entries

EPIC034_PR04_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "hdapi_v2.adapter_boundary_proof",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/adapter_boundary_proof.log",
        "epic_id": "HDE-EPIC034",
        "record_type": "epic034_pr04_adapter_boundary",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC034 PR-04 LF-terminated adapter/presenter boundary proof for HDE-FERM007.4 with no live vendor, open-rails, public Reader, HDE-FERM007.5, HDE-FERM008, or AI scope claim",
    },
    {
        "artifact_key": "epic034.pr04.boundary_check",
        "discovered_physical_path": "audit/qa/hde-epic034/pr-04/boundary_check.log",
        "epic_id": "HDE-EPIC034",
        "record_type": "epic034_pr04_adapter_boundary",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC034 PR-04 boundary check log for adapter HTTP home, presenter boundary, serializer, pure-compute, and prior-family binding posture",
    },
    {
        "artifact_key": "epic034.pr04.doc_deltas",
        "discovered_physical_path": "audit/docdeltas/hde-epic034_doc_deltas.md",
        "epic_id": "HDE-EPIC034",
        "record_type": "epic034_pr04_doc_delta",
        "schema_version": "1.0",
        "tokens": ["DOC_DELTA_PRESENT_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC034 PR-04 current-epic doc-delta surface records no PF-Canon edit for HDE-FERM007.4 boundary proof",
    },
    {
        "artifact_key": "epic034.pr04.qa_meta_doc_deltas",
        "discovered_physical_path": "audit/qa/hde-epic034/00_meta/doc_deltas.md",
        "epic_id": "HDE-EPIC034",
        "record_type": "epic034_pr04_doc_delta",
        "schema_version": "1.0",
        "tokens": ["DOC_DELTA_PRESENT_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC034 PR-04 QA meta doc-delta surface records no PF-Canon edit for HDE-FERM007.4 boundary proof",
    },
    {
        "artifact_key": "epic034.pr04.w005_final_validation_log",
        "discovered_physical_path": "audit/qa/hde-epic034/pr-04/w-005_final_validation.log",
        "epic_id": "HDE-EPIC034",
        "record_type": "epic034_pr04_w005_validation",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK", "TESTS_PASS_OK", "EVIDENCE_INDEX_HASH_OK"],
        "notes": "EPIC034 PR-04 W-005 machine-readable final validation log for HDE-FERM007.4 boundary-proof remediation",
    },
    {
        "artifact_key": "epic034.pr04.w005_final_validation_report",
        "discovered_physical_path": "audit/qa/hde-epic034/pr-04/w-005_final_validation_report.md",
        "epic_id": "HDE-EPIC034",
        "record_type": "epic034_pr04_w005_validation",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK", "TESTS_PASS_OK", "EVIDENCE_INDEX_HASH_OK"],
        "notes": "EPIC034 PR-04 W-005 human-readable final validation report for HDE-FERM007.4 later PF09.5 status-action support",
    },
]


def _load_epic034_pr04_entries() -> list[dict[str, object]]:
    proof = ROOT / "artifacts/vendor/hdapi_v2/adapter_boundary_proof.log"
    check_log = ROOT / "audit/qa/hde-epic034/pr-04/boundary_check.log"
    if not proof.exists() or not check_log.exists():
        return []
    produced_at = None
    for line in proof.read_text(encoding="utf-8").splitlines():
        if line.startswith("generated_at_utc="):
            produced_at = line.split("=", 1)[1]
            break
    entries: list[dict[str, object]] = []
    for entry in EPIC034_PR04_PRIMARY_ARTIFACTS:
        artifact_path = ROOT / str(entry["discovered_physical_path"])
        if not artifact_path.exists():
            continue
        normalized = dict(entry)
        if normalized.get("record_type") == "epic034_pr04_w005_validation":
            for line in artifact_path.read_text(encoding="utf-8").splitlines():
                if line.startswith("produced_at_utc="):
                    normalized["produced_at_utc"] = line.split("=", 1)[1]
                    break
        elif produced_at is not None and normalized.get("record_type") != "epic034_pr04_doc_delta":
            normalized["produced_at_utc"] = produced_at
        entries.append(normalized)
    return entries

EPIC034_PR05_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "hdapi_v2.closed_rails_refusal",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/closed_rails_refusal.txt",
        "epic_id": "HDE-EPIC034",
        "record_type": "epic034_pr05_closed_rails_refusal",
        "schema_version": "1.0",
        "tokens": ["NO_EXTERNAL_IO_ON_REFUSAL_OK", "TWO_RUN_IDENTITY_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC034 PR-05 LF-terminated closed-rails refusal proof for HDE-FERM007.5 and HDE-FERM008.1 covering deterministic v2 route shaping, PF10 header projection, typed refusal, and no external I/O; no open-rails, live conformance, public Reader, or AI scope claim",
    },
    {
        "artifact_key": "epic034.pr05.closed_rails_check",
        "discovered_physical_path": "audit/qa/hde-epic034/pr-05/closed_rails_check.log",
        "epic_id": "HDE-EPIC034",
        "record_type": "epic034_pr05_closed_rails_refusal",
        "schema_version": "1.0",
        "tokens": ["NO_EXTERNAL_IO_ON_REFUSAL_OK", "TWO_RUN_IDENTITY_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC034 PR-05 validation log with PASS predicates for source-selection, request-shaping, response-mapping, boundary proof, closed rails, v2/v1 auth posture, base URL conflict refusal, typed refusal, two-run identity, and no-claim posture",
    },
]


def _load_epic034_pr05_entries() -> list[dict[str, object]]:
    proof = ROOT / "artifacts/vendor/hdapi_v2/closed_rails_refusal.txt"
    check_log = ROOT / "audit/qa/hde-epic034/pr-05/closed_rails_check.log"
    if not proof.exists() or not check_log.exists():
        return []
    produced_at = None
    for line in proof.read_text(encoding="utf-8").splitlines():
        if line.startswith("generated_at_utc="):
            produced_at = line.split("=", 1)[1]
            break
    entries: list[dict[str, object]] = []
    for entry in EPIC034_PR05_PRIMARY_ARTIFACTS:
        normalized = dict(entry)
        if produced_at is not None:
            normalized["produced_at_utc"] = produced_at
        entries.append(normalized)
    return entries




EPIC035_PR01_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "hdapi_v2.error_mapping",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/error_mapping.snapshot.json",
        "epic_id": "HDE-EPIC035",
        "record_type": "epic035_pr01_provider_outcome_mapping",
        "schema_version": "1.0",
        "tokens": ["JSON_CANONICAL_CHECK_OK", "EVIDENCE_PATH_PROOFS_OK", "PF04_LOG_ALLOWLIST_009_OK", "ERROR_TOKEN_MAP_OK"],
        "notes": "EPIC035 PR-01 canonical provider error, retry, malformed-response, redirect, network-error, and secret-safe observability mapping evidence for HDE-FERM008.3; no live vendor call or full v2 runtime conformance claim",
    },
    {
        "artifact_key": "hdapi_v2.rate_limit_headers",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/rate_limit_headers.snapshot.json",
        "epic_id": "HDE-EPIC035",
        "record_type": "epic035_pr01_provider_outcome_mapping",
        "schema_version": "1.0",
        "tokens": ["JSON_CANONICAL_CHECK_OK", "EVIDENCE_PATH_PROOFS_OK", "ERROR_TOKEN_MAP_OK"],
        "notes": "EPIC035 PR-01 canonical Retry-After delta-seconds, HTTP-date, invalid, and overflow omission evidence for HDE-FERM008.3; 429 remains non-retryable",
    },
]


def _load_epic035_pr01_entries() -> list[dict[str, object]]:
    produced_at = None
    snapshot = ROOT / "artifacts/vendor/hdapi_v2/error_mapping.snapshot.json"
    rate_limit = ROOT / "artifacts/vendor/hdapi_v2/rate_limit_headers.snapshot.json"
    if not snapshot.exists() or not rate_limit.exists():
        return []
    try:
        payload = json.loads(snapshot.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit("INVALID_EPIC035_ERROR_MAPPING_SNAPSHOT") from exc
    produced = payload.get("generated_at_utc")
    if isinstance(produced, str) and produced:
        produced_at = produced
    entries: list[dict[str, object]] = []
    for entry in EPIC035_PR01_PRIMARY_ARTIFACTS:
        normalized = dict(entry)
        if produced_at is not None:
            normalized["produced_at_utc"] = produced_at
        entries.append(normalized)
    return entries

EPIC035_PR02_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "hdapi_v2.response_mapping_pr02",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/response_mapping.snapshot.json",
        "epic_id": "HDE-EPIC035",
        "record_type": "epic035_pr02_response_normalization_gap",
        "schema_version": "1.0",
        "tokens": ["JSON_CANONICAL_CHECK_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC035 PR-02 canonical HDE-FERM008.4 response-normalization evidence recording exact ChartResult/ChartSimpleResult adapter/schema gap; no compatibility by inference, live vendor call, public Reader change, or full v2 runtime conformance claim",
    },
    {
        "artifact_key": "hdapi_v2.release_binding",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/release_binding.snapshot.json",
        "epic_id": "HDE-EPIC035",
        "record_type": "epic035_pr02_release_binding",
        "schema_version": "1.0",
        "tokens": ["JSON_CANONICAL_CHECK_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC035 PR-02 release binding linking already-landed HDE-FERM008.3 provider outcome evidence to HDE-FERM008.4 exact adapter/schema gap evidence without claiming HDE-FERM008.5 closure or full v2 runtime conformance",
    },
]


def _load_epic035_pr02_entries() -> list[dict[str, object]]:
    snapshot = ROOT / "artifacts/vendor/hdapi_v2/response_mapping.snapshot.json"
    release = ROOT / "artifacts/vendor/hdapi_v2/release_binding.snapshot.json"
    if not snapshot.exists() or not release.exists():
        return []
    try:
        payload = json.loads(snapshot.read_text(encoding="utf-8"))
        release_payload = json.loads(release.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit("INVALID_EPIC035_PR02_SNAPSHOT") from exc
    if (
        payload.get("artifact_kind") != "hdapi_v2_response_normalization_gap"
        or payload.get("epic_id") != "HDE-EPIC035"
        or payload.get("pf09_task_id") != "HDE-FERM008"
        or payload.get("pf09_subtask_id") != "HDE-FERM008.4"
        or payload.get("response_normalization_posture") != "EXACT_SCHEMA_ADAPTER_GAP_RECORDED"
        or payload.get("schema_gap_status") != "GAP_RECORDED"
    ):
        raise SystemExit("INVALID_EPIC035_RESPONSE_MAPPING_IDENTITY")
    binding = (
        release_payload.get("pr_evidence_bindings", {})
        .get("pr02_hde_ferm008_4_response_normalization", {})
    )
    artifacts = binding.get("artifacts")
    expected_path = snapshot.relative_to(ROOT).as_posix()
    actual_sha = hashlib.sha256(snapshot.read_bytes()).hexdigest()
    if (
        release_payload.get("artifact_kind") != "hdapi_v2_release_binding"
        or release_payload.get("epic_id") != "HDE-EPIC035"
        or release_payload.get("pf09_task_id") != "HDE-FERM008"
        or binding.get("subtask_id") != "HDE-FERM008.4"
        or not isinstance(artifacts, list)
        or {item.get("path"): item.get("sha256") for item in artifacts if isinstance(item, dict)}.get(expected_path) != actual_sha
    ):
        raise SystemExit("INVALID_EPIC035_RELEASE_BINDING_RESPONSE_REFERENCE")
    produced = payload.get("generated_at_utc")
    entries: list[dict[str, object]] = []
    for entry in EPIC035_PR02_PRIMARY_ARTIFACTS:
        normalized = dict(entry)
        if isinstance(produced, str) and produced:
            normalized["produced_at_utc"] = produced
        entries.append(normalized)
    return entries


EPIC036_PR01_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "hdapi_v2.bg_resolve_route_policy",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/bg_resolve_route_policy.snapshot.json",
        "epic_id": "HDE-EPIC036",
        "record_type": "epic036_pr01_bg_resolve_route_policy",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ["JSON_CANONICAL_CHECK_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC036 PR-01 canonical bg:resolve route-policy classification for HDE-FERM008.6 selecting unsupported-runtime nonclaim for configured v2 BodyGraph-detail resolution; no live vendor call, public Reader change, or full v2 runtime conformance claim",
    },
    {
        "artifact_key": "hdapi_v2.bg_resolve_bodygraph_detail_proof",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/bg_resolve_bodygraph_detail_proof.json",
        "epic_id": "HDE-EPIC036",
        "record_type": "epic036_pr01_bg_resolve_route_policy",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ["JSON_CANONICAL_CHECK_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC036 PR-01 BodyGraph-detail sufficiency nonclaim proof for bg:resolve configured-v2 route policy; records no v2 ChartResult/ChartSimpleResult adapter sufficiency claim",
    },
    {
        "artifact_key": "hdapi_v2.bg_resolve_runtime_nonclaims",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/bg_resolve_runtime_nonclaims.json",
        "epic_id": "HDE-EPIC036",
        "record_type": "epic036_pr01_bg_resolve_route_policy",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ["JSON_CANONICAL_CHECK_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC036 PR-01 runtime nonclaims for bg:resolve route policy, including no public route, no app-side vendor credential ownership, no raw payload persistence, no AI scope, and no full v2 runtime conformance claim",
    },
    {
        "artifact_key": "hdapi_v2.bg_resolve_request_shape",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/bg_resolve_request_shape.snapshot.json",
        "epic_id": "HDE-EPIC036",
        "record_type": "epic036_pr01_bg_resolve_route_policy",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ["JSON_CANONICAL_CHECK_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC036 PR-01 request-shape evidence proving configured-v2 bg:resolve does not build a legacy bodygraphs request and preserves explicit legacy fallback only for non-v2 configured bases",
    },
    {
        "artifact_key": "hdapi_v2.bg_resolve_policy_binding",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/bg_resolve_policy_binding.snapshot.json",
        "epic_id": "HDE-EPIC036",
        "record_type": "epic036_pr01_bg_resolve_route_policy",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ["JSON_CANONICAL_CHECK_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC036 PR-01 policy-binding snapshot for HDE-FERM008.6 route-policy classification; PR-02 ledger binding remains follow-up",
    },
    {
        "artifact_key": "epic036.pr01.route_policy_decision",
        "discovered_physical_path": "audit/qa/hde-epic036/route_policy_decision.log",
        "epic_id": "HDE-EPIC036",
        "record_type": "epic036_pr01_bg_resolve_route_policy",
        "role": "log",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC036 PR-01 LF-terminated route-policy decision log recording unsupported-runtime nonclaim, explicit legacy fallback boundary, and OPS-01 not required by PR-01",
    },
]


EPIC036_PR02_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "epic036.pr02.acceptance_map",
        "discovered_physical_path": "docs/acceptance_map_epic036.json",
        "epic_id": "HDE-EPIC036",
        "record_type": "epic036_pr02_evidence_loop_binding",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ["JSON_CANONICAL_CHECK_OK", "EVIDENCE_PATH_PROOFS_OK", "DOC_DELTA_PRESENT_OK"],
        "notes": "EPIC036 PR-02 acceptance map binding already-landed bg:resolve route-policy evidence into HDE-FERM008.6 evidence-loop surfaces; no OPS execution, PF09 status movement, epic closeout, public Reader change, or full v2 runtime conformance claim",
    },
    {
        "artifact_key": "epic036.pr02.token_matrix",
        "discovered_physical_path": "audit/qa/hde-epic036/token_evidence_matrix.md",
        "epic_id": "HDE-EPIC036",
        "record_type": "epic036_pr02_evidence_loop_binding",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK", "DOC_DELTA_PRESENT_OK"],
        "notes": "EPIC036 PR-02 token/evidence matrix mapping approved tokens to concrete PR-01 and PR-02 evidence paths without vendor-v2-specific tokens or QA PASS claim",
    },
    {
        "artifact_key": "epic036.pr02.acceptance_map_viability",
        "discovered_physical_path": "audit/qa/hde-epic036/acceptance_map_viability.log",
        "epic_id": "HDE-EPIC036",
        "record_type": "epic036_pr02_evidence_loop_binding",
        "role": "log",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC036 PR-02 viability log recording acceptance-map coherence with unsupported-runtime nonclaim route-policy evidence and no OPS execution",
    },
    {
        "artifact_key": "epic036.pr02.doc_deltas",
        "discovered_physical_path": "audit/docdeltas/hde-epic036_doc_deltas.md",
        "epic_id": "HDE-EPIC036",
        "record_type": "epic036_pr02_doc_delta_candidate",
        "role": "audit",
        "schema_version": "1.0",
        "tokens": ["DOC_DELTA_PRESENT_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC036 PR-02 doc-delta candidate surface for HDE-FERM008.6 evidence-loop supportability; PF-Canon not edited and PF09 status movement remains separate",
    },
    {
        "artifact_key": "epic036.pr02.qa_meta_doc_deltas",
        "discovered_physical_path": "audit/qa/hde-epic036/00_meta/doc_deltas.md",
        "epic_id": "HDE-EPIC036",
        "record_type": "epic036_pr02_doc_delta_candidate",
        "role": "audit",
        "schema_version": "1.0",
        "tokens": ["DOC_DELTA_PRESENT_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC036 PR-02 QA-meta doc-delta candidate mirror for HDE-FERM008.6 evidence-loop supportability; no PF-Canon edit, OPS completion, or full v2 runtime conformance claim",
    },
]


def _load_epic036_pr01_entries() -> list[dict[str, object]]:
    snapshot = ROOT / "artifacts/vendor/hdapi_v2/bg_resolve_route_policy.snapshot.json"
    if not snapshot.exists():
        return []
    try:
        payload = json.loads(snapshot.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit("INVALID_EPIC036_PR01_ROUTE_POLICY_SNAPSHOT") from exc
    if (
        payload.get("artifact_kind") != "bg_resolve_route_policy"
        or payload.get("epic_id") != "HDE-EPIC036"
        or payload.get("pf09_task_id") != "HDE-FERM008"
        or payload.get("pf09_subtask_id") != "HDE-FERM008.6"
        or payload.get("selected_posture") != "unsupported_runtime_nonclaim"
    ):
        raise SystemExit("INVALID_EPIC036_ROUTE_POLICY_IDENTITY")
    produced = payload.get("generated_at_utc")
    entries: list[dict[str, object]] = []
    for entry in EPIC036_PR01_PRIMARY_ARTIFACTS:
        rel = str(entry["discovered_physical_path"])
        if not (ROOT / rel).exists():
            raise SystemExit(f"MISSING_EPIC036_PR01_ARTIFACT:{rel}")
        normalized = dict(entry)
        if isinstance(produced, str) and produced:
            normalized["produced_at_utc"] = produced
        entries.append(normalized)
    return entries


def _load_epic036_pr02_entries() -> list[dict[str, object]]:
    acceptance = ROOT / "docs/acceptance_map_epic036.json"
    if not acceptance.exists():
        return []
    try:
        raw = acceptance.read_bytes()
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise SystemExit("INVALID_EPIC036_PR02_ACCEPTANCE_MAP") from exc
    if raw != json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8") + b"\n":
        raise SystemExit("NONCANONICAL_EPIC036_PR02_ACCEPTANCE_MAP")
    allowed = {
        "TESTS_PASS_OK",
        "DOC_DELTA_PRESENT_OK",
        "EVIDENCE_INDEX_UPDATED_OK",
        "MACHINE_MIRROR_UPDATED_OK",
        "EVIDENCE_INDEX_HASH_OK",
        "EVIDENCE_PATHS_VALIDATED_OK",
        "EVIDENCE_PATH_PROOFS_OK",
        "JSON_CANONICAL_CHECK_OK",
        "NO_EXTERNAL_IO_ON_REFUSAL_OK",
        "ENV_RAILS_POLICY_OK",
    }
    token_names = {item.get("name") for item in payload.get("tokens", []) if isinstance(item, dict)}
    if (
        payload.get("epic_id") != "HDE-EPIC036"
        or payload.get("selected_route_policy_classification") != "unsupported_runtime_nonclaim"
        or token_names != allowed
    ):
        raise SystemExit("INVALID_EPIC036_PR02_ACCEPTANCE_IDENTITY")
    required_nonclaims = {
        "QA PASS",
        "OPS completion",
        "PF09 status movement",
        "HDE-FERM008 parent Done",
        "epic closeout",
        "full HumanDesignAPI v2 runtime conformance",
        "public Reader change",
        "public route",
        "public flag",
        "public payload or transport change",
        "new HTTP home",
        "app-side HumanDesignAPI credential ownership",
        "raw payload persistence",
        "AI scope",
    }
    if not required_nonclaims <= set(payload.get("nonclaims", [])):
        raise SystemExit("INVALID_EPIC036_PR02_NONCLAIMS")
    if payload.get("ops_01", {}).get("executed_for_pr02") is not False:
        raise SystemExit("INVALID_EPIC036_PR02_OPS01_POSTURE")
    entries: list[dict[str, object]] = []
    for entry in EPIC036_PR02_PRIMARY_ARTIFACTS:
        rel = str(entry["discovered_physical_path"])
        if not (ROOT / rel).exists():
            raise SystemExit(f"MISSING_EPIC036_PR02_ARTIFACT:{rel}")
        entries.append(dict(entry))
    return entries


EPIC037_PR01_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "hdapi_v2.hde_epic037_field_sufficiency_proof",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/hde_epic037_field_sufficiency_proof.json",
        "epic_id": "HDE-EPIC037",
        "record_type": "epic037_pr01_field_sufficiency",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ["JSON_CANONICAL_CHECK_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC037 PR-01 machine-checkable v2 BodyGraph-detail field-sufficiency proof for HDE-FERM008.7; records typed insufficient classification without runtime conformance claim",
    },
    {
        "artifact_key": "hdapi_v2.hde_epic037_adapter_contract",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/hde_epic037_adapter_contract.snapshot.json",
        "epic_id": "HDE-EPIC037",
        "record_type": "epic037_pr01_field_sufficiency",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ["JSON_CANONICAL_CHECK_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC037 PR-01 internal HDE BodyGraph/person/cache/compat adapter contract snapshot for v2 ChartResult and ChartSimpleResult readiness",
    },
    {
        "artifact_key": "hdapi_v2.hde_epic037_adapter_contract_nonclaims",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/hde_epic037_adapter_contract_nonclaims.json",
        "epic_id": "HDE-EPIC037",
        "record_type": "epic037_pr01_field_sufficiency",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ["JSON_CANONICAL_CHECK_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC037 PR-01 explicit nonclaims for unsupported vendor fields and unsupported HDE paths; no public Reader, route, flag, payload, app-side call path, live vendor call, raw payload persistence, AI behavior, QA PASS, OPS, or closeout claim",
    },
    {
        "artifact_key": "epic037.pr01.doc_deltas",
        "discovered_physical_path": "audit/docdeltas/hde-epic037_doc_deltas.md",
        "epic_id": "HDE-EPIC037",
        "record_type": "epic037_pr01_doc_delta_candidate",
        "role": "audit",
        "schema_version": "1.0",
        "tokens": ["DOC_DELTA_PRESENT_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC037 PR-01 doc-delta candidate for HDE-FERM008.7 field-sufficiency evidence; PF-Canon not edited",
    },
    {
        "artifact_key": "epic037.pr01.qa_meta_doc_deltas",
        "discovered_physical_path": "audit/qa/hde-epic037/00_meta/doc_deltas.md",
        "epic_id": "HDE-EPIC037",
        "record_type": "epic037_pr01_doc_delta_candidate",
        "role": "audit",
        "schema_version": "1.0",
        "tokens": ["DOC_DELTA_PRESENT_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC037 PR-01 QA-meta doc-delta mirror for HDE-FERM008.7 evidence; no PF09 status movement or runtime conformance claim",
    },
]


def _load_epic037_pr01_entries() -> list[dict[str, object]]:
    proof = ROOT / "artifacts/vendor/hdapi_v2/hde_epic037_field_sufficiency_proof.json"
    if not proof.exists():
        return []
    try:
        payload = json.loads(proof.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit("INVALID_EPIC037_PR01_FIELD_SUFFICIENCY_PROOF") from exc
    if (
        payload.get("artifact_kind") != "hde_epic037_field_sufficiency_proof"
        or payload.get("epic_id") != "HDE-EPIC037"
        or payload.get("pf09_task_id") != "HDE-FERM008"
        or payload.get("pf09_subtask_id") != "HDE-FERM008.7"
        or payload.get("selected_payload_family") != "typed_insufficient_classification"
        or payload.get("field_sufficiency_status") != "INSUFFICIENT_FAIL_CLOSED"
        or payload.get("v2_chart_data_feeds_existing_bodygraph_person_cache_compat_contract") is not False
    ):
        raise SystemExit("INVALID_EPIC037_FIELD_SUFFICIENCY_IDENTITY")
    produced = payload.get("generated_at_utc")
    entries: list[dict[str, object]] = []
    for entry in EPIC037_PR01_PRIMARY_ARTIFACTS:
        rel = str(entry["discovered_physical_path"])
        if not (ROOT / rel).exists():
            raise SystemExit(f"MISSING_EPIC037_PR01_ARTIFACT:{rel}")
        normalized = dict(entry)
        if isinstance(produced, str) and produced:
            normalized["produced_at_utc"] = produced
        entries.append(normalized)
    return entries


EPIC037_PR02_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "hdapi_v2.hde_epic037_adapter_mapping",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/hde_epic037_adapter_mapping.snapshot.json",
        "epic_id": "HDE-EPIC037",
        "record_type": "epic037_pr02_v2_adapter",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ["JSON_CANONICAL_CHECK_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC037 PR-02 deterministic pure v2 ChartResult adapter mapping proof for HDE-FERM008.8; context-backed only and not resolver wiring",
    },
    {
        "artifact_key": "hdapi_v2.hde_epic037_adapter_negative_fixtures",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/hde_epic037_adapter_negative_fixtures.json",
        "epic_id": "HDE-EPIC037",
        "record_type": "epic037_pr02_v2_adapter",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ["JSON_CANONICAL_CHECK_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC037 PR-02 negative fixture evidence for missing context, missing detail fields, malformed data, unsupported payloads, and wrong route failures",
    },
    {
        "artifact_key": "hdapi_v2.hde_epic037_public_reader_no_change",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/hde_epic037_public_reader_no_change.json",
        "epic_id": "HDE-EPIC037",
        "record_type": "epic037_pr02_v2_adapter",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ["JSON_CANONICAL_CHECK_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC037 PR-02 public Reader no-change evidence; no public route, flag, payload, transport, or HTTP home claim",
    },
    {
        "artifact_key": "hdapi_v2.hde_epic037_no_raw_payload_persistence",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/hde_epic037_no_raw_payload_persistence.json",
        "epic_id": "HDE-EPIC037",
        "record_type": "epic037_pr02_v2_adapter",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ["JSON_CANONICAL_CHECK_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC037 PR-02 scoped adapter no-raw-payload-persistence posture; does not claim generic log/privacy tokens",
    },
]


def _load_epic037_pr02_entries() -> list[dict[str, object]]:
    proof = ROOT / "artifacts/vendor/hdapi_v2/hde_epic037_adapter_mapping.snapshot.json"
    if not proof.exists():
        return []
    try:
        payload = json.loads(proof.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit("INVALID_EPIC037_PR02_ADAPTER_MAPPING") from exc
    if (
        payload.get("artifact_kind") != "hde_epic037_adapter_mapping_snapshot"
        or payload.get("epic_id") != "HDE-EPIC037"
        or payload.get("pf09_task_id") != "HDE-FERM008"
        or payload.get("pf09_subtask_id") != "HDE-FERM008.8"
        or payload.get("mapping_result", {}).get("status") != "mapped"
        or payload.get("mapping_result", {}).get("code") != "ADAPTER_MAPPED"
    ):
        raise SystemExit("INVALID_EPIC037_PR02_ADAPTER_IDENTITY")
    produced = payload.get("generated_at_utc")
    entries: list[dict[str, object]] = []
    for entry in EPIC037_PR02_PRIMARY_ARTIFACTS:
        rel = str(entry["discovered_physical_path"])
        if not (ROOT / rel).exists():
            raise SystemExit(f"MISSING_EPIC037_PR02_ARTIFACT:{rel}")
        normalized = dict(entry)
        if isinstance(produced, str) and produced:
            normalized["produced_at_utc"] = produced
        entries.append(normalized)
    return entries


EPIC037_PR03_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "hdapi_v2.hde_epic037_bg_resolve_v2_route_policy",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/hde_epic037_bg_resolve_v2_route_policy.snapshot.json",
        "epic_id": "HDE-EPIC037",
        "record_type": "epic037_pr03_bg_resolve_v2_adapter_wiring",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ["ENV_RAILS_POLICY_OK", "JSON_CANONICAL_CHECK_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC037 PR-03 configured-v2 bg:resolve route policy selects adapter-backed version-neutral charts route for HDE-FERM008.9",
    },
    {
        "artifact_key": "hdapi_v2.hde_epic037_bg_resolve_request_shape",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/hde_epic037_bg_resolve_request_shape.snapshot.json",
        "epic_id": "HDE-EPIC037",
        "record_type": "epic037_pr03_bg_resolve_v2_adapter_wiring",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ["ENV_RAILS_POLICY_OK", "JSON_CANONICAL_CHECK_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC037 PR-03 request-shape proof for version-neutral charts construction, v2 Bearer auth posture, geocode posture, and no v2 legacy bodygraphs request",
    },
    {
        "artifact_key": "hdapi_v2.hde_epic037_bg_resolve_closed_rails_no_io",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/hde_epic037_bg_resolve_closed_rails_no_io.json",
        "epic_id": "HDE-EPIC037",
        "record_type": "epic037_pr03_bg_resolve_v2_adapter_wiring",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ["NO_EXTERNAL_IO_ON_REFUSAL_OK", "ENV_RAILS_POLICY_OK", "JSON_CANONICAL_CHECK_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC037 PR-03 closed-rails no-I/O resolver refusal proof before route policy, client construction, request construction, fetch, ingest, DB, DNS, socket, or HTTP",
    },
    {
        "artifact_key": "hdapi_v2.hde_epic037_bg_resolve_legacy_fallback",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/hde_epic037_bg_resolve_legacy_fallback.snapshot.json",
        "epic_id": "HDE-EPIC037",
        "record_type": "epic037_pr03_bg_resolve_v2_adapter_wiring",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ["ENV_RAILS_POLICY_OK", "JSON_CANONICAL_CHECK_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC037 PR-03 explicit non-v2 legacy BodyGraph fallback proof with distinct HD-Api-Key posture",
    },
]


def _load_epic037_pr03_entries() -> list[dict[str, object]]:
    proof = ROOT / "artifacts/vendor/hdapi_v2/hde_epic037_bg_resolve_v2_route_policy.snapshot.json"
    if not proof.exists():
        return []
    try:
        payload = json.loads(proof.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit("INVALID_EPIC037_PR03_BG_RESOLVE_ROUTE_POLICY") from exc
    policy = payload.get("route_policy", {})
    if (
        payload.get("artifact_kind") != "hde_epic037_bg_resolve_v2_route_policy"
        or payload.get("epic_id") != "HDE-EPIC037"
        or payload.get("pf09_task_id") != "HDE-FERM008"
        or payload.get("pf09_subtask_id") != "HDE-FERM008.9"
        or policy.get("classification") != "adapter_backed_v2_chart"
        or policy.get("route_family") != "recommended_v2_chart"
        or policy.get("resource_path") != "charts"
        or payload.get("resolver_output_proof", {}).get("adapter", {}).get("code") != "ADAPTER_MAPPED"
    ):
        raise SystemExit("INVALID_EPIC037_PR03_BG_RESOLVE_IDENTITY")
    produced = payload.get("generated_at_utc")
    entries: list[dict[str, object]] = []
    for entry in EPIC037_PR03_PRIMARY_ARTIFACTS:
        rel = str(entry["discovered_physical_path"])
        if not (ROOT / rel).exists():
            raise SystemExit(f"MISSING_EPIC037_PR03_ARTIFACT:{rel}")
        normalized = dict(entry)
        if isinstance(produced, str) and produced:
            normalized["produced_at_utc"] = produced
        entries.append(normalized)
    return entries


EPIC037_PR04_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "hdapi_v2.hde_epic037_v2_to_compat_proof",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/hde_epic037_v2_to_compat_proof.json",
        "epic_id": "HDE-EPIC037",
        "record_type": "epic037_pr04_v2_to_compat",
        "role": "proof",
        "schema_version": "1.0",
        "tokens": ["ENV_RAILS_POLICY_OK", "JSON_CANONICAL_CHECK_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC037 PR-04 proof that mapped v2 ChartResult adapter output is shape-sufficient for existing compatibility computation for HDE-FERM008.10",
    },
    {
        "artifact_key": "hdapi_v2.hde_epic037_v2_to_compat_two_run",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/hde_epic037_v2_to_compat_two_run.json",
        "epic_id": "HDE-EPIC037",
        "record_type": "epic037_pr04_v2_to_compat",
        "role": "proof",
        "schema_version": "1.0",
        "tokens": ["TWO_RUN_IDENTITY_OK", "ENV_RAILS_POLICY_OK", "JSON_CANONICAL_CHECK_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC037 PR-04 two-run canonical identity proof for the closed-rails v2 adapter-to-compat fixture path",
    },
    {
        "artifact_key": "hdapi_v2.hde_epic037_v2_to_compat_pair_order",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/hde_epic037_v2_to_compat_pair_order.json",
        "epic_id": "HDE-EPIC037",
        "record_type": "epic037_pr04_v2_to_compat",
        "role": "proof",
        "schema_version": "1.0",
        "tokens": ["COMPOSITE_ABBA_IDENTITY_OK", "ENV_RAILS_POLICY_OK", "JSON_CANONICAL_CHECK_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC037 PR-04 AB/BA normalized pair-order identity proof for mapped v2 resolved parties entering compatibility computation",
    },
    {
        "artifact_key": "hdapi_v2.hde_epic037_admin_public_boundary",
        "discovered_physical_path": "artifacts/vendor/hdapi_v2/hde_epic037_admin_public_boundary.json",
        "epic_id": "HDE-EPIC037",
        "record_type": "epic037_pr04_v2_to_compat",
        "role": "proof",
        "schema_version": "1.0",
        "tokens": ["ENV_RAILS_POLICY_OK", "JSON_CANONICAL_CHECK_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC037 PR-04 public Reader no-change and admin/public boundary preservation proof; numeric, cache, adapter, and vendor internals remain out of public Reader bytes",
    },
]


def _load_epic037_pr04_entries() -> list[dict[str, object]]:
    proof = ROOT / "artifacts/vendor/hdapi_v2/hde_epic037_v2_to_compat_proof.json"
    if not proof.exists():
        return []
    try:
        payload = json.loads(proof.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit("INVALID_EPIC037_PR04_V2_TO_COMPAT_PROOF") from exc
    if (
        payload.get("artifact_kind") != "hde_epic037_v2_to_compat_proof"
        or payload.get("epic_id") != "HDE-EPIC037"
        or payload.get("pf09_task_id") != "HDE-FERM008"
        or payload.get("pf09_subtask_id") != "HDE-FERM008.10"
        or payload.get("compat_acceptance", {}).get("accepted_mapped_resolved_parties") is not True
        or payload.get("fixture_count") != 2
    ):
        raise SystemExit("INVALID_EPIC037_PR04_V2_TO_COMPAT_IDENTITY")
    produced = payload.get("generated_at_utc")
    entries: list[dict[str, object]] = []
    for entry in EPIC037_PR04_PRIMARY_ARTIFACTS:
        rel = str(entry["discovered_physical_path"])
        path = ROOT / rel
        if not path.exists():
            raise SystemExit(f"MISSING_EPIC037_PR04_ARTIFACT:{rel}")
        normalized = dict(entry)
        if isinstance(produced, str) and produced:
            normalized["produced_at_utc"] = produced
        entries.append(normalized)
    return entries


EPIC037_OPS01_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "epic037.ops01.commands",
        "discovered_physical_path": "audit/ops/hde-epic037/ops-hde-epic037-001/commands.txt",
        "epic_id": "HDE-EPIC037",
        "record_type": "epic037_ops01_po_produced_runtime_smoke",
        "role": "log",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK", "ENV_RAILS_POLICY_OK"],
        "notes": "EPIC037 OPS-01 PO-produced open-rails v2 chart-backed bg:resolve dry-run command transcript; bound by PR-05 without rerunning OPS or making a live vendor call",
    },
    {
        "artifact_key": "epic037.ops01.stdout",
        "discovered_physical_path": "audit/ops/hde-epic037/ops-hde-epic037-001/stdout.log",
        "epic_id": "HDE-EPIC037",
        "record_type": "epic037_ops01_po_produced_runtime_smoke",
        "role": "log",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK", "JSON_CANONICAL_CHECK_OK"],
        "notes": "EPIC037 OPS-01 stdout JSON records status ok, ADAPTER_MAPPED ChartResult, vendor.hdapi.post:/charts, and redacted request posture",
    },
    {
        "artifact_key": "epic037.ops01.stderr",
        "discovered_physical_path": "audit/ops/hde-epic037/ops-hde-epic037-001/stderr.log",
        "epic_id": "HDE-EPIC037",
        "record_type": "epic037_ops01_po_produced_runtime_smoke",
        "role": "log",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC037 OPS-01 stderr log is empty for successful PO-produced smoke",
    },
    {
        "artifact_key": "epic037.ops01.exit_codes",
        "discovered_physical_path": "audit/ops/hde-epic037/ops-hde-epic037-001/exit_codes.txt",
        "epic_id": "HDE-EPIC037",
        "record_type": "epic037_ops01_po_produced_runtime_smoke",
        "role": "log",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC037 OPS-01 exit-code evidence records bg_resolve_exit_code=0",
    },
    {
        "artifact_key": "epic037.ops01.env_presence_redacted",
        "discovered_physical_path": "audit/ops/hde-epic037/ops-hde-epic037-001/env_presence_redacted.json",
        "epic_id": "HDE-EPIC037",
        "record_type": "epic037_ops01_po_produced_runtime_smoke",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK", "JSON_CANONICAL_CHECK_OK", "ENV_RAILS_POLICY_OK"],
        "notes": "EPIC037 OPS-01 presence-only environment proof; no plaintext HD_API_KEY or GEO_API_KEY value recorded",
    },
    {
        "artifact_key": "epic037.ops01.request_summary",
        "discovered_physical_path": "audit/ops/hde-epic037/ops-hde-epic037-001/request_summary.json",
        "epic_id": "HDE-EPIC037",
        "record_type": "epic037_ops01_po_produced_runtime_smoke",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK", "JSON_CANONICAL_CHECK_OK"],
        "notes": "EPIC037 OPS-01 request summary records charts resource, recommended v2 chart route family, ChartResult payload family, redacted base URL, and no raw body emission",
    },
    {
        "artifact_key": "epic037.ops01.result_summary",
        "discovered_physical_path": "audit/ops/hde-epic037/ops-hde-epic037-001/result_summary.json",
        "epic_id": "HDE-EPIC037",
        "record_type": "epic037_ops01_po_produced_runtime_smoke",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK", "JSON_CANONICAL_CHECK_OK"],
        "notes": "EPIC037 OPS-01 result summary supports bounded runtime conformance for this smoke only and records no ingest rows written",
    },
    {
        "artifact_key": "epic037.ops01.adapter_mapping_result_summary",
        "discovered_physical_path": "audit/ops/hde-epic037/ops-hde-epic037-001/adapter_mapping_result_summary.json",
        "epic_id": "HDE-EPIC037",
        "record_type": "epic037_ops01_po_produced_runtime_smoke",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK", "JSON_CANONICAL_CHECK_OK"],
        "notes": "EPIC037 OPS-01 adapter mapping summary records mapped resolved BodyGraph/person/cache shape presence without raw vendor payload recording",
    },
    {
        "artifact_key": "epic037.ops01.compat_path_result_summary",
        "discovered_physical_path": "audit/ops/hde-epic037/ops-hde-epic037-001/compat_path_result_summary.json",
        "epic_id": "HDE-EPIC037",
        "record_type": "epic037_ops01_po_produced_runtime_smoke",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK", "JSON_CANONICAL_CHECK_OK"],
        "notes": "EPIC037 OPS-01 compatibility-path summary records accepted compat path and category_count=10",
    },
    {
        "artifact_key": "epic037.ops01.failure_classification",
        "discovered_physical_path": "audit/ops/hde-epic037/ops-hde-epic037-001/failure_classification.json",
        "epic_id": "HDE-EPIC037",
        "record_type": "epic037_ops01_po_produced_runtime_smoke",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK", "JSON_CANONICAL_CHECK_OK"],
        "notes": "EPIC037 OPS-01 failure classification records not_applicable_success with stdout JSON parse ok",
    },
    {
        "artifact_key": "epic037.ops01.files_sha256",
        "discovered_physical_path": "audit/ops/hde-epic037/ops-hde-epic037-001/files_sha256.txt",
        "epic_id": "HDE-EPIC037",
        "record_type": "epic037_ops01_po_produced_runtime_smoke",
        "role": "manifest",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC037 OPS-01 checksum ledger covering OPS evidence files and QA pointer",
    },
    {
        "artifact_key": "epic037.ops01.ops_evidence_pointer",
        "discovered_physical_path": "audit/qa/hde-epic037/ops-hde-epic037-001/ops_evidence_pointer.md",
        "epic_id": "HDE-EPIC037",
        "record_type": "epic037_ops01_po_produced_runtime_smoke",
        "role": "audit",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC037 OPS-01 QA pointer to PO-produced OPS evidence root; PR-05 binds it without rerunning OPS",
    },
]

EPIC037_PR05_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "epic037.pr05.acceptance_map",
        "discovered_physical_path": "docs/acceptance_map_epic037.json",
        "epic_id": "HDE-EPIC037",
        "record_type": "epic037_pr05_parent_evidence_binding",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ["JSON_CANONICAL_CHECK_OK", "EVIDENCE_PATH_PROOFS_OK", "DOC_DELTA_PRESENT_OK"],
        "notes": "EPIC037 PR-05 parent acceptance map binds HDE-FERM008.7 through HDE-FERM008.12 and records supportable_to_done as later-drain support only",
    },
    {
        "artifact_key": "epic037.pr05.token_matrix",
        "discovered_physical_path": "audit/qa/hde-epic037/token_evidence_matrix.md",
        "epic_id": "HDE-EPIC037",
        "record_type": "epic037_pr05_parent_evidence_binding",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK", "DOC_DELTA_PRESENT_OK"],
        "notes": "EPIC037 PR-05 token/evidence matrix maps registered tokens to current concrete evidence without QA PASS or PF09 status movement claim",
    },
    {
        "artifact_key": "epic037.pr05.acceptance_map_viability",
        "discovered_physical_path": "audit/qa/hde-epic037/acceptance_map_viability.log",
        "epic_id": "HDE-EPIC037",
        "record_type": "epic037_pr05_parent_evidence_binding",
        "role": "log",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC037 PR-05 acceptance-map viability log records parseability, path/proof/index/mirror posture, supported tokens, and parent posture supportability",
    },
    {
        "artifact_key": "epic037.pr05.parent_evidence_binding",
        "discovered_physical_path": "audit/qa/hde-epic037/parent_evidence_binding.log",
        "epic_id": "HDE-EPIC037",
        "record_type": "epic037_pr05_parent_evidence_binding",
        "role": "log",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC037 PR-05 parent evidence binding log lists HDE-FERM008.7 through HDE-FERM008.12 evidence families, index/mirror/hash/path-proof posture, nonclaims, and final supportable_to_done posture",
    },
    {
        "artifact_key": "epic037.pr05.doc_deltas",
        "discovered_physical_path": "audit/docdeltas/hde-epic037_pr05_parent_binding_doc_deltas.md",
        "epic_id": "HDE-EPIC037",
        "record_type": "epic037_pr05_doc_delta_candidate",
        "role": "audit",
        "schema_version": "1.0",
        "tokens": ["DOC_DELTA_PRESENT_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC037 PR-05 doc-delta candidate surface for parent evidence binding; PF-Canon not edited",
    },
    {
        "artifact_key": "epic037.pr05.qa_meta_doc_deltas",
        "discovered_physical_path": "audit/qa/hde-epic037/00_meta/pr05_parent_binding_doc_deltas.md",
        "epic_id": "HDE-EPIC037",
        "record_type": "epic037_pr05_doc_delta_candidate",
        "role": "audit",
        "schema_version": "1.0",
        "tokens": ["DOC_DELTA_PRESENT_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC037 PR-05 QA-meta doc-delta mirror for parent evidence binding; no PF09 status movement, OPS rerun, QA PASS, or closeout claim",
    },
]


def _load_epic037_ops01_entries() -> list[dict[str, object]]:
    stdout_path = ROOT / "audit/ops/hde-epic037/ops-hde-epic037-001/stdout.log"
    if not stdout_path.exists():
        return []
    commands_text = (ROOT / "audit/ops/hde-epic037/ops-hde-epic037-001/commands.txt").read_text(encoding="utf-8")
    required_command_rails = (
        "HD_API_BASE_URL=<redacted-v2-base>",
        "SAFE_MODE=0",
        "ALLOW_NETWORK=1",
        "APP_ENV=dev",
        "LC_ALL=C",
        "LANG=C",
        "TZ=UTC",
    )
    if "https://" in commands_text or "http://" in commands_text or any(token not in commands_text for token in required_command_rails):
        raise SystemExit("INVALID_EPIC037_OPS01_COMMAND_REDACTION")
    ops_root = ROOT / "audit/ops/hde-epic037/ops-hde-epic037-001"

    def _load_canonical_ops_json(filename: str) -> object:
        path = ops_root / filename
        raw = path.read_bytes()
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise SystemExit("INVALID_EPIC037_OPS01_JSON") from exc
        canonical = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8") + b"\n"
        if raw != canonical:
            raise SystemExit(f"NONCANONICAL_EPIC037_OPS01_JSON:{path.relative_to(ROOT).as_posix()}")
        return payload

    stdout_payload = _load_canonical_ops_json("stdout.log")
    request_summary = _load_canonical_ops_json("request_summary.json")
    env_presence = _load_canonical_ops_json("env_presence_redacted.json")
    result_summary = _load_canonical_ops_json("result_summary.json")
    adapter_summary = _load_canonical_ops_json("adapter_mapping_result_summary.json")
    compat_summary = _load_canonical_ops_json("compat_path_result_summary.json")
    failure = _load_canonical_ops_json("failure_classification.json")
    request = stdout_payload.get("resolver", {}).get("request", {})
    request_summary_request = request_summary.get("request", {})
    request_summary_policy = request_summary.get("route_policy", {})
    env_rails = env_presence.get("rails", {})
    env_secret_policy = env_presence.get("secret_policy", {})
    env_base_url_posture = env_presence.get("base_url_posture", {})
    env_locale = env_presence.get("locale", {})
    adapter = stdout_payload.get("adapter", {})
    expected_header_posture = ["Authorization: Bearer <redacted>", "HD-Geocode-Key: <redacted>"]
    expected_auth_posture = "Authorization: Bearer <redacted>"
    if (
        stdout_payload.get("status") != "ok"
        or adapter.get("status") != "mapped"
        or adapter.get("code") != "ADAPTER_MAPPED"
        or adapter.get("payload_family") != "ChartResult"
        or request.get("route") != "vendor.hdapi.post:/charts"
        or request.get("configured_base_url") != "<redacted>"
        or request.get("raw_body_emitted") is not False
        or request.get("raw_response_body_emitted") is not False
        or request.get("route_auth_posture") != expected_auth_posture
        or request.get("header_posture") != expected_header_posture
        or request_summary_request.get("route") != "vendor.hdapi.post:/charts"
        or request_summary_request.get("configured_base_url") != "<redacted>"
        or request_summary_request.get("resource_path") != "charts"
        or request_summary_request.get("raw_body_emitted") is not False
        or request_summary_request.get("raw_response_body_emitted") is not False
        or request_summary_request.get("route_auth_posture") != expected_auth_posture
        or request_summary_request.get("header_posture") != expected_header_posture
        or request_summary_policy.get("route_family") != "recommended_v2_chart"
        or request_summary_policy.get("resource_path") != "charts"
        or request_summary_policy.get("payload_family") != "ChartResult"
        or request_summary_policy.get("supported") is not True
        or request_summary_policy.get("route_auth_posture") != expected_auth_posture
        or request_summary_policy.get("geocode_required") is not True
        or result_summary.get("runtime_conformance_supported_by_this_smoke") is not True
        or adapter_summary.get("mapped_shape", {}).get("resolved_bodygraph_present") is not True
        or adapter_summary.get("mapped_shape", {}).get("resolved_person_present") is not True
        or adapter_summary.get("mapped_shape", {}).get("cache_input_fingerprint_present") is not True
        or adapter_summary.get("raw_vendor_payload_recorded") is not False
        or compat_summary.get("compat_path_status") != "accepted"
        or compat_summary.get("category_count") != 10
        or failure.get("classification") != "not_applicable_success"
        or env_presence.get("artifact_kind") != "hde_epic037_ops01_env_presence_redacted"
        or env_presence.get("epic_id") != "HDE-EPIC037"
        or env_presence.get("pf09_task_id") != "HDE-FERM008"
        or env_presence.get("pf09_subtask_id") != "HDE-FERM008.11"
        or env_presence.get("missing") != []
        or env_presence.get("errors") != []
        or env_rails.get("safe_mode") != "0"
        or env_rails.get("allow_network") != "1"
        or env_rails.get("app_env") != "dev"
        or env_locale.get("lc_all") != "C"
        or env_locale.get("lang") != "C"
        or env_locale.get("tz") != "UTC"
        or env_base_url_posture.get("hd_api_base_url_present") is not True
        or env_base_url_posture.get("hd_api_base_url_expected_v2_value") is not True
        or env_base_url_posture.get("hd_api_base_url_value_recorded") is not False
        or env_base_url_posture.get("hdapi_base_url_alias_present") is not False
        or env_secret_policy.get("hd_api_key_value_recorded") is not False
        or env_secret_policy.get("geo_api_key_value_recorded") is not False
        or env_secret_policy.get("plaintext_secrets_allowed_in_evidence") is not False
    ):
        raise SystemExit("INVALID_EPIC037_OPS01_RUNTIME_OR_ENV_POSTURE")
    exit_code_lines = (
        ROOT / "audit/ops/hde-epic037/ops-hde-epic037-001/exit_codes.txt"
    ).read_text(encoding="utf-8").splitlines()
    if exit_code_lines != ["bg_resolve_exit_code=0"]:
        raise SystemExit("INVALID_EPIC037_OPS01_EXIT_CODE")
    ledger_lines = (ROOT / "audit/ops/hde-epic037/ops-hde-epic037-001/files_sha256.txt").read_text(encoding="utf-8").splitlines()
    ledger = {line.split()[1]: line.split()[0] for line in ledger_lines if line.strip()}
    entries: list[dict[str, object]] = []
    for entry in EPIC037_OPS01_PRIMARY_ARTIFACTS:
        rel = str(entry["discovered_physical_path"])
        path = ROOT / rel
        if not path.exists():
            raise SystemExit(f"MISSING_EPIC037_OPS01_ARTIFACT:{rel}")
        if rel != "audit/ops/hde-epic037/ops-hde-epic037-001/files_sha256.txt" and ledger.get(rel) != _sha256_path(path):
            raise SystemExit(f"INVALID_EPIC037_OPS01_LEDGER:{rel}")
        normalized = dict(entry)
        normalized["produced_at_utc"] = "2026-07-06T00:00:00Z"
        entries.append(normalized)
    secret_policy = request_summary.get("secret_policy", {})
    if (
        secret_policy.get("plaintext_secret_recorded") is not False
        or secret_policy.get("raw_request_body_recorded") is not False
        or secret_policy.get("raw_response_body_recorded") is not False
        or secret_policy.get("uncontrolled_raw_vendor_payload_recorded") is not False
    ):
        raise SystemExit("INVALID_EPIC037_OPS01_SECRET_OR_RAW_PAYLOAD_POSTURE")
    return entries


def _load_epic037_pr05_entries() -> list[dict[str, object]]:
    acceptance_map = ROOT / "docs/acceptance_map_epic037.json"
    if not acceptance_map.exists():
        return []
    try:
        payload = json.loads(acceptance_map.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit("INVALID_EPIC037_PR05_ACCEPTANCE_MAP") from exc
    if (
        payload.get("epic_id") != "HDE-EPIC037"
        or payload.get("pf09_task_id") != "HDE-FERM008"
        or payload.get("pf09_subtask_id") != "HDE-FERM008.12"
        or payload.get("parent_posture") != "supportable_to_done"
        or set(payload.get("pf09_subtasks_bound", [])) != {"HDE-FERM008.7", "HDE-FERM008.8", "HDE-FERM008.9", "HDE-FERM008.10", "HDE-FERM008.11", "HDE-FERM008.12"}
        or "PF09 status movement" not in payload.get("nonclaims", [])
        or "QA PASS" not in payload.get("nonclaims", [])
    ):
        raise SystemExit("INVALID_EPIC037_PR05_ACCEPTANCE_IDENTITY")
    entries: list[dict[str, object]] = []
    for entry in EPIC037_PR05_PRIMARY_ARTIFACTS:
        rel = str(entry["discovered_physical_path"])
        if not (ROOT / rel).exists():
            raise SystemExit(f"MISSING_EPIC037_PR05_ARTIFACT:{rel}")
        normalized = dict(entry)
        normalized["produced_at_utc"] = str(payload.get("generated_at_utc") or "2026-07-06T00:00:00Z")
        entries.append(normalized)
    return entries


EPIC035_PR03_OPS01_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "epic035.ops01.ops_evidence_manifest",
        "discovered_physical_path": "audit/ops/hde-epic035/ops-01/ops_evidence_manifest.txt",
        "epic_id": "HDE-EPIC035",
        "record_type": "epic035_ops01_retained_evidence",
        "role": "manifest",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC035 PR-03 retained OPS-01 evidence manifest mapping planned deliverables to repo-retained paths; bound without rerunning OPS or making live vendor calls",
    },
    {
        "artifact_key": "epic035.ops01.files_sha256",
        "discovered_physical_path": "audit/ops/hde-epic035/ops-01/files_sha256.txt",
        "epic_id": "HDE-EPIC035",
        "record_type": "epic035_ops01_retained_evidence",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC035 PR-03 retained OPS-01 checksum ledger; bound without rerunning OPS or making live vendor calls",
    },
    {
        "artifact_key": "epic035.ops01.final_classification",
        "discovered_physical_path": "audit/ops/hde-epic035/ops-01/hdapi-v2-open-rails-smoke/final_classification.txt",
        "epic_id": "HDE-EPIC035",
        "record_type": "epic035_ops01_retained_evidence",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC035 PR-03 final classification separating v2 charts/simple geokey success from bg:resolve runtime gap; bound without rerunning OPS or making live vendor calls",
    },
    {
        "artifact_key": "epic035.ops01.v2_charts_simple_commands",
        "discovered_physical_path": "audit/ops/hde-epic035/ops-01/hdapi-v2-open-rails-smoke/v2_charts_simple_commands.txt",
        "epic_id": "HDE-EPIC035",
        "record_type": "epic035_ops01_retained_evidence",
        "role": "log",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC035 PR-03 v2 charts/simple command transcript retained from OPS-01; bound without rerunning OPS or making live vendor calls",
    },
    {
        "artifact_key": "epic035.ops01.v2_charts_simple_stdout",
        "discovered_physical_path": "audit/ops/hde-epic035/ops-01/hdapi-v2-open-rails-smoke/v2_charts_simple_stdout.log",
        "epic_id": "HDE-EPIC035",
        "record_type": "epic035_ops01_retained_evidence",
        "role": "log",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC035 PR-03 v2 charts/simple stdout proving redacted Bearer and HD-Geocode-Key header posture with legacy HD-Api-Key absent; bound without rerunning OPS or making live vendor calls",
    },
    {
        "artifact_key": "epic035.ops01.v2_charts_simple_stderr",
        "discovered_physical_path": "audit/ops/hde-epic035/ops-01/hdapi-v2-open-rails-smoke/v2_charts_simple_stderr.log",
        "epic_id": "HDE-EPIC035",
        "record_type": "epic035_ops01_retained_evidence",
        "role": "log",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC035 PR-03 v2 charts/simple stderr retained from OPS-01; bound without rerunning OPS or making live vendor calls",
    },
    {
        "artifact_key": "epic035.ops01.v2_charts_simple_result_summary",
        "discovered_physical_path": "audit/ops/hde-epic035/ops-01/hdapi-v2-open-rails-smoke/v2_charts_simple_result_summary.txt",
        "epic_id": "HDE-EPIC035",
        "record_type": "epic035_ops01_retained_evidence",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC035 PR-03 v2 charts/simple result summary retained from OPS-01; bound without rerunning OPS or making live vendor calls",
    },
    {
        "artifact_key": "epic035.ops01.request_summary",
        "discovered_physical_path": "audit/ops/hde-epic035/ops-01/hdapi-v2-open-rails-smoke/request_summary.txt",
        "epic_id": "HDE-EPIC035",
        "record_type": "epic035_ops01_retained_evidence",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC035 PR-03 OPS-01 request summary; bound without rerunning OPS or making live vendor calls",
    },
    {
        "artifact_key": "epic035.ops01.result_summary",
        "discovered_physical_path": "audit/ops/hde-epic035/ops-01/hdapi-v2-open-rails-smoke/result_summary.md",
        "epic_id": "HDE-EPIC035",
        "record_type": "epic035_ops01_retained_evidence",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC035 PR-03 OPS-01 result summary; bound without rerunning OPS or making live vendor calls",
    },
    {
        "artifact_key": "epic035.ops01.stdout",
        "discovered_physical_path": "audit/ops/hde-epic035/ops-01/hdapi-v2-open-rails-smoke/stdout.log",
        "epic_id": "HDE-EPIC035",
        "record_type": "epic035_ops01_retained_evidence",
        "role": "log",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC035 PR-03 bg:resolve stdout retained as provider-error/runtime-gap evidence, not success; bound without rerunning OPS or making live vendor calls",
    },
    {
        "artifact_key": "epic035.ops01.stderr",
        "discovered_physical_path": "audit/ops/hde-epic035/ops-01/hdapi-v2-open-rails-smoke/stderr.log",
        "epic_id": "HDE-EPIC035",
        "record_type": "epic035_ops01_retained_evidence",
        "role": "log",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC035 PR-03 bg:resolve stderr retained as provider-error/runtime-gap evidence; bound without rerunning OPS or making live vendor calls",
    },
    {
        "artifact_key": "epic035.ops01.exit_codes",
        "discovered_physical_path": "audit/ops/hde-epic035/ops-01/hdapi-v2-open-rails-smoke/exit_codes.txt",
        "epic_id": "HDE-EPIC035",
        "record_type": "epic035_ops01_retained_evidence",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC035 PR-03 OPS-01 exit-code evidence; bound without rerunning OPS or making live vendor calls",
    },
    {
        "artifact_key": "epic035.ops01.vendor_bodygraph_dry_run",
        "discovered_physical_path": "audit/ops/hde-epic035/ops-01/hdapi-v2-open-rails-smoke/vendor_bodygraph_dry_run.json",
        "epic_id": "HDE-EPIC035",
        "record_type": "epic035_ops01_retained_evidence",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC035 PR-03 bg:resolve dry-run provider-error/runtime-gap evidence; bound without rerunning OPS or making live vendor calls",
    },
    {
        "artifact_key": "epic035.ops01.vendor_bodygraph_dry_run_no_version",
        "discovered_physical_path": "audit/ops/hde-epic035/ops-01/hdapi-v2-open-rails-smoke/vendor_bodygraph_dry_run_no_version.json",
        "epic_id": "HDE-EPIC035",
        "record_type": "epic035_ops01_retained_evidence",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC035 PR-03 bg:resolve dry-run no-version provider-error/runtime-gap evidence; bound without rerunning OPS or making live vendor calls",
    },
    {
        "artifact_key": "epic035.pr03.acceptance_map",
        "discovered_physical_path": "docs/acceptance_map_epic035.json",
        "epic_id": "HDE-EPIC035",
        "record_type": "epic035_pr03_acceptance_map",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ['JSON_CANONICAL_CHECK_OK', 'EVIDENCE_PATH_PROOFS_OK', 'DOC_DELTA_PRESENT_OK'],
        "notes": "EPIC035 PR-03 acceptance-boundary artifact for HDE-FERM008.5 evidence-loop closure; no QA PASS, OPS completion, PF09 status movement, parent Done, epic closeout, or full v2 runtime conformance claim",
    },
    {
        "artifact_key": "epic035.pr03.token_matrix",
        "discovered_physical_path": "audit/qa/hde-epic035/token_evidence_matrix.md",
        "epic_id": "HDE-EPIC035",
        "record_type": "epic035_pr03_acceptance_boundary",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ['EVIDENCE_PATH_PROOFS_OK', 'DOC_DELTA_PRESENT_OK'],
        "notes": "EPIC035 PR-03 acceptance-boundary artifact for HDE-FERM008.5 evidence-loop closure; no QA PASS, OPS completion, PF09 status movement, parent Done, epic closeout, or full v2 runtime conformance claim",
    },
    {
        "artifact_key": "epic035.pr03.acceptance_map_viability",
        "discovered_physical_path": "audit/qa/hde-epic035/acceptance_map_viability.log",
        "epic_id": "HDE-EPIC035",
        "record_type": "epic035_pr03_acceptance_boundary",
        "role": "log",
        "schema_version": "1.0",
        "tokens": ['EVIDENCE_PATH_PROOFS_OK'],
        "notes": "EPIC035 PR-03 acceptance-boundary artifact for HDE-FERM008.5 evidence-loop closure; no QA PASS, OPS completion, PF09 status movement, parent Done, epic closeout, or full v2 runtime conformance claim",
    },
    {
        "artifact_key": "epic035.pr03.ops_evidence_binding",
        "discovered_physical_path": "audit/qa/hde-epic035/ops-01/ops_evidence_binding.log",
        "epic_id": "HDE-EPIC035",
        "record_type": "epic035_pr03_ops01_binding",
        "role": "log",
        "schema_version": "1.0",
        "tokens": ['EVIDENCE_PATH_PROOFS_OK'],
        "notes": "EPIC035 PR-03 acceptance-boundary artifact for HDE-FERM008.5 evidence-loop closure; no QA PASS, OPS completion, PF09 status movement, parent Done, epic closeout, or full v2 runtime conformance claim",
    },
    {
        "artifact_key": "epic035.pr03.doc_deltas",
        "discovered_physical_path": "audit/docdeltas/hde-epic035_doc_deltas.md",
        "epic_id": "HDE-EPIC035",
        "record_type": "epic035_pr03_doc_delta",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ['DOC_DELTA_PRESENT_OK', 'EVIDENCE_PATH_PROOFS_OK'],
        "notes": "EPIC035 PR-03 acceptance-boundary artifact for HDE-FERM008.5 evidence-loop closure; no QA PASS, OPS completion, PF09 status movement, parent Done, epic closeout, or full v2 runtime conformance claim",
    },
    {
        "artifact_key": "epic035.pr03.qa_meta_doc_deltas",
        "discovered_physical_path": "audit/qa/hde-epic035/00_meta/doc_deltas.md",
        "epic_id": "HDE-EPIC035",
        "record_type": "epic035_pr03_doc_delta",
        "role": "snapshot",
        "schema_version": "1.0",
        "tokens": ['DOC_DELTA_PRESENT_OK', 'EVIDENCE_PATH_PROOFS_OK'],
        "notes": "EPIC035 PR-03 acceptance-boundary artifact for HDE-FERM008.5 evidence-loop closure; no QA PASS, OPS completion, PF09 status movement, parent Done, epic closeout, or full v2 runtime conformance claim",
    },
]


def _epic035_ops01_v2_stdout_is_valid(stdout_payload: Mapping[str, object]) -> bool:
    return (
        stdout_payload.get("authorization_header_shape") == "Authorization: Bearer <redacted>"
        and stdout_payload.get("hd_geocode_key_header_shape") == "HD-Geocode-Key: <redacted>"
        and stdout_payload.get("has_authorization") is True
        and stdout_payload.get("has_hd_geocode_key") is True
        and stdout_payload.get("legacy_hd_api_key_on_v2_path") is False
        and stdout_payload.get("has_hd_api_key") is False
    )


def _load_epic035_ops01_checksum_ledger(ledger_path: Path) -> dict[str, str]:
    ledger: dict[str, str] = {}
    for line_number, raw_line in enumerate(ledger_path.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw_line.strip():
            continue
        parts = raw_line.split(maxsplit=1)
        if len(parts) != 2 or len(parts[0]) != 64:
            raise SystemExit(f"INVALID_EPIC035_OPS01_CHECKSUM_LEDGER_LINE:{line_number}")
        sha, rel = parts
        if any(char not in "0123456789abcdef" for char in sha):
            raise SystemExit(f"INVALID_EPIC035_OPS01_CHECKSUM_LEDGER_SHA:{line_number}")
        ledger[rel.strip()] = sha
    return ledger


def _validate_epic035_ops01_checksums() -> None:
    ledger_path = ROOT / "audit/ops/hde-epic035/ops-01/files_sha256.txt"
    if not ledger_path.exists():
        raise SystemExit("MISSING_EPIC035_OPS01_CHECKSUM_LEDGER")
    ledger = _load_epic035_ops01_checksum_ledger(ledger_path)
    for entry in EPIC035_PR03_OPS01_ARTIFACTS:
        rel = str(entry["discovered_physical_path"])
        if not rel.startswith("audit/ops/hde-epic035/ops-01/hdapi-v2-open-rails-smoke/"):
            continue
        expected_sha = ledger.get(rel)
        if expected_sha is None:
            raise SystemExit(f"MISSING_EPIC035_OPS01_LEDGER_ENTRY:{rel}")
        actual_sha = _sha256_path(ROOT / rel)
        if actual_sha != expected_sha:
            raise SystemExit(f"MISMATCH_EPIC035_OPS01_LEDGER_SHA:{rel}")

def _load_epic035_pr03_entries() -> list[dict[str, object]]:
    acceptance = ROOT / "docs/acceptance_map_epic035.json"
    binding = ROOT / "audit/qa/hde-epic035/ops-01/ops_evidence_binding.log"
    final_classification = ROOT / "audit/ops/hde-epic035/ops-01/hdapi-v2-open-rails-smoke/final_classification.txt"
    stdout = ROOT / "audit/ops/hde-epic035/ops-01/hdapi-v2-open-rails-smoke/v2_charts_simple_stdout.log"
    if not acceptance.exists() or not binding.exists():
        return []
    try:
        payload = json.loads(acceptance.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit("INVALID_EPIC035_PR03_ACCEPTANCE_MAP") from exc
    token_names = {item.get("name") for item in payload.get("tokens", []) if isinstance(item, dict)}
    allowed = {"DOC_DELTA_PRESENT_OK", "EVIDENCE_INDEX_UPDATED_OK", "MACHINE_MIRROR_UPDATED_OK", "EVIDENCE_INDEX_HASH_OK", "EVIDENCE_PATHS_VALIDATED_OK", "EVIDENCE_PATH_PROOFS_OK", "JSON_CANONICAL_CHECK_OK", "TESTS_PASS_OK"}
    if payload.get("epic_id") != "HDE-EPIC035" or not token_names <= allowed:
        raise SystemExit("INVALID_EPIC035_PR03_ACCEPTANCE_TOKENS")
    nonclaims = set(payload.get("nonclaims", []))
    required_nonclaims = {"QA PASS", "OPS completion", "PF09 status movement", "HDE-FERM008 parent Done", "epic closeout", "full HumanDesignAPI v2 runtime conformance"}
    if not required_nonclaims <= nonclaims:
        raise SystemExit("INVALID_EPIC035_PR03_NONCLAIMS")
    if final_classification.exists():
        text = final_classification.read_text(encoding="utf-8")
        if "v2_charts_simple=success" not in text or "bg_resolve_http_status=404" not in text or "runtime_gap=" not in text:
            raise SystemExit("INVALID_EPIC035_OPS01_FINAL_CLASSIFICATION")
    if stdout.exists():
        text = stdout.read_text(encoding="utf-8")
        try:
            stdout_payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise SystemExit("INVALID_EPIC035_OPS01_V2_STDOUT_JSON") from exc
        if not _epic035_ops01_v2_stdout_is_valid(stdout_payload):
            raise SystemExit("INVALID_EPIC035_OPS01_V2_STDOUT")
    _validate_epic035_ops01_checksums()
    entries = []
    for entry in EPIC035_PR03_OPS01_ARTIFACTS:
        if not (ROOT / str(entry["discovered_physical_path"])).exists():
            raise SystemExit(f"MISSING_EPIC035_PR03_ARTIFACT:{entry['discovered_physical_path']}")
        normalized = dict(entry)
        entries.append(normalized)
    return entries

EPIC034_PR06_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "epic034.ops02.commands",
        "discovered_physical_path": "audit/ops/hde-epic034/ops-02/commands.txt",
        "epic_id": "HDE-EPIC034",
        "record_type": "epic034_ops02_smoke_evidence",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC034 OPS-02 retained command transcript for HDE-FERM008.2 open-rails smoke evidence; PR-06 binds without rerunning the smoke",
    },
    {
        "artifact_key": "epic034.ops02.env_presence_redacted",
        "discovered_physical_path": "audit/ops/hde-epic034/ops-02/env_presence_redacted.json",
        "epic_id": "HDE-EPIC034",
        "record_type": "epic034_ops02_smoke_evidence",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC034 OPS-02 redacted environment-presence evidence for HDE-FERM008.2",
    },
    {
        "artifact_key": "epic034.ops02.exit_codes",
        "discovered_physical_path": "audit/ops/hde-epic034/ops-02/exit_codes.txt",
        "epic_id": "HDE-EPIC034",
        "record_type": "epic034_ops02_smoke_evidence",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC034 OPS-02 wrapper exit-code evidence for HDE-FERM008.2",
    },
    {
        "artifact_key": "epic034.ops02.files_sha256",
        "discovered_physical_path": "audit/ops/hde-epic034/ops-02/files_sha256.txt",
        "epic_id": "HDE-EPIC034",
        "record_type": "epic034_ops02_smoke_evidence",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC034 OPS-02 retained-file checksum manifest for HDE-FERM008.2",
    },
    {
        "artifact_key": "epic034.ops02.moon_loop_rerun_transcript",
        "discovered_physical_path": "audit/ops/hde-epic034/ops-02/moon_loop_rerun_transcript.txt",
        "epic_id": "HDE-EPIC034",
        "record_type": "epic034_ops02_smoke_evidence",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC034 OPS-02 Moon Loop rerun transcript preserving command-to-output provenance for HDE-FERM008.2",
    },
    {
        "artifact_key": "epic034.ops02.full_action_log",
        "discovered_physical_path": "audit/ops/hde-epic034/ops-02/ops02_full_action_log_and_evidence_output.md",
        "epic_id": "HDE-EPIC034",
        "record_type": "epic034_ops02_smoke_evidence",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC034 OPS-02 full action log and evidence output for HDE-FERM008.2",
    },
    {
        "artifact_key": "epic034.ops02.smoke_procedure",
        "discovered_physical_path": "audit/ops/hde-epic034/ops-02/ops02_open_rails_smoke_procedure.py",
        "epic_id": "HDE-EPIC034",
        "record_type": "epic034_ops02_smoke_evidence",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC034 OPS-02 repo-retained smoke procedure; PR-06 governs the file without executing it",
    },
    {
        "artifact_key": "epic034.ops02.request_summary",
        "discovered_physical_path": "audit/ops/hde-epic034/ops-02/request_summary.json",
        "epic_id": "HDE-EPIC034",
        "record_type": "epic034_ops02_smoke_evidence",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC034 OPS-02 request summary proving version-neutral charts/coordinates and redacted Bearer auth posture for HDE-FERM008.2",
    },
    {
        "artifact_key": "epic034.ops02.result_summary",
        "discovered_physical_path": "audit/ops/hde-epic034/ops-02/result_summary.json",
        "epic_id": "HDE-EPIC034",
        "record_type": "epic034_ops02_smoke_evidence",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC034 OPS-02 result summary supporting HDE-FERM008.2 only with no parent-completion or full-v2-conformance claim",
    },
    {
        "artifact_key": "epic034.ops02.stderr",
        "discovered_physical_path": "audit/ops/hde-epic034/ops-02/stderr.log",
        "epic_id": "HDE-EPIC034",
        "record_type": "epic034_ops02_smoke_evidence",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC034 OPS-02 stderr capture for HDE-FERM008.2",
    },
    {
        "artifact_key": "epic034.ops02.stdout",
        "discovered_physical_path": "audit/ops/hde-epic034/ops-02/stdout.log",
        "epic_id": "HDE-EPIC034",
        "record_type": "epic034_ops02_smoke_evidence",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC034 OPS-02 stdout capture recording PASS and vendor_attempted=true for HDE-FERM008.2",
    },
    {
        "artifact_key": "epic034.pr06.ops_smoke_evidence_binding",
        "discovered_physical_path": "audit/qa/hde-epic034/pr-06/ops_smoke_evidence_binding.log",
        "epic_id": "HDE-EPIC034",
        "record_type": "epic034_pr06_ops02_binding",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC034 PR-06 LF-terminated binding log for already-produced OPS-02 open-rails smoke evidence supporting HDE-FERM008.2 only; no full v2 runtime conformance, HDE-FERM008 parent completion, public Reader, or AI scope claim",
    },
    {
        "artifact_key": "epic034.pr06.acceptance_map",
        "discovered_physical_path": "docs/acceptance_map_epic034.json",
        "epic_id": "HDE-EPIC034",
        "record_type": "epic034_pr06_acceptance_map",
        "schema_version": "1.0",
        "tokens": ["EVIDENCE_PATH_PROOFS_OK", "DOC_DELTA_PRESENT_OK"],
        "notes": "EPIC034 PR-06 acceptance map using existing baseline tokens only and binding PR-06 to HDE-FERM008.2 only",
    },
    {
        "artifact_key": "epic034.pr06.doc_deltas",
        "discovered_physical_path": "audit/docdeltas/hde-epic034_doc_deltas.md",
        "epic_id": "HDE-EPIC034",
        "record_type": "epic034_pr06_doc_delta",
        "schema_version": "1.0",
        "tokens": ["DOC_DELTA_PRESENT_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC034 PR-06 current-epic doc-delta surface records OPS-02 support for HDE-FERM008.2 only and no PF-Canon edit",
    },
    {
        "artifact_key": "epic034.pr06.qa_meta_doc_deltas",
        "discovered_physical_path": "audit/qa/hde-epic034/00_meta/doc_deltas.md",
        "epic_id": "HDE-EPIC034",
        "record_type": "epic034_pr06_doc_delta",
        "schema_version": "1.0",
        "tokens": ["DOC_DELTA_PRESENT_OK", "EVIDENCE_PATH_PROOFS_OK"],
        "notes": "EPIC034 PR-06 QA meta doc-delta surface records OPS-02 support for HDE-FERM008.2 only and no PF-Canon edit",
    },
]


def _load_epic034_pr06_entries() -> list[dict[str, object]]:
    binding_log = ROOT / "audit/qa/hde-epic034/pr-06/ops_smoke_evidence_binding.log"
    acceptance_map = ROOT / "docs/acceptance_map_epic034.json"
    if not binding_log.exists() or not acceptance_map.exists():
        return []
    produced_at = None
    for line in binding_log.read_text(encoding="utf-8").splitlines():
        if line.startswith("ops02_result_hde_ferm008_2_evidence_ready=true"):
            produced_at = "2026-06-24T06:28:13Z"
            break
    entries: list[dict[str, object]] = []
    for entry in EPIC034_PR06_PRIMARY_ARTIFACTS:
        artifact_path = ROOT / str(entry["discovered_physical_path"])
        if not artifact_path.exists():
            continue
        normalized = dict(entry)
        if produced_at is not None and normalized.get("record_type") in {
            "epic034_ops02_smoke_evidence",
            "epic034_pr06_ops02_binding",
        }:
            normalized["produced_at_utc"] = produced_at
        entries.append(normalized)
    return entries


MUTABLE_RELEASE_SOURCE_INDEX_KEYS = {
    ("catalog_manifest", "catalog/manifest.json"),
    ("epic038.release.catalog_manifest", "catalog/manifest.json"),
}

EPIC038_PR01_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {"artifact_key": "epic038.pr01.identity_release_id", "discovered_physical_path": "artifacts/identity/release_id.json", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr01_evidence", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr01.identity_release_id_recompute", "discovered_physical_path": "artifacts/identity/release_id_recompute.log", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr01_evidence", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr01.two_run_identity", "discovered_physical_path": "artifacts/parity/two_run_identity.log", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr01_evidence", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr01.service_identity", "discovered_physical_path": "artifacts/identity/service_identity.json", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr01_evidence", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr01.emitter_sha256", "discovered_physical_path": "artifacts/identity/emitter_sha256.json", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr01_evidence", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr01.invocation_sha256", "discovered_physical_path": "artifacts/identity/invocation_sha256.json", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr01_evidence", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr01.bodygraph_release_bindings", "discovered_physical_path": "artifacts/bodygraph/release_bindings.json", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr01_evidence", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr01.env_matrix_snapshot_v3", "discovered_physical_path": "artifacts/runtime/env_matrix.snapshot.json", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr01_evidence", "schema_version": "3"},
]

EPIC038_PR02_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {"artifact_key": "epic038.pr02.reader_cli_ab", "discovered_physical_path": "audit/gates/parity/reader_cli/ab.json", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr02_predicate_evidence", "schema_version": "1.0", "notes": "Reader-to-CLI AB deterministic byte proof; predicate evidence only, no acceptance token satisfaction claim"},
    {"artifact_key": "epic038.pr02.reader_cli_ba", "discovered_physical_path": "audit/gates/parity/reader_cli/ba.json", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr02_predicate_evidence", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr02.reader_cli_summary", "discovered_physical_path": "audit/gates/parity/reader_cli/summary.json", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr02_predicate_evidence", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr02.abba_bytes", "discovered_physical_path": "audit/gates/determinism/abba.bytes", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr02_predicate_evidence", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr02.tworun_identity", "discovered_physical_path": "audit/gates/determinism/tworun_identity.sha256", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr02_predicate_evidence", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr02.a3_identity_ok", "discovered_physical_path": "artifacts/cards/a3/IDENTITY_OK.txt", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr02_predicate_evidence", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr02.endpoint_catalog", "discovered_physical_path": "docs/ENDPOINTS_CATALOG.json", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr02_catalog_evidence", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr02.endpoint_catalog_sha256", "discovered_physical_path": "docs/ENDPOINTS_CATALOG.json.sha256", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr02_catalog_evidence", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr02.endpoint_catalog_audit", "discovered_physical_path": "artifacts/audit/ENDPOINTS_CATALOG.json", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr02_catalog_evidence", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr02.endpoint_catalog_audit_sha256", "discovered_physical_path": "artifacts/audit/ENDPOINTS_CATALOG.json.sha256", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr02_catalog_evidence", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr02.endpoints_snapshot", "discovered_physical_path": "artifacts/reader/endpoints_snapshot.json", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr02_catalog_evidence", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr02.a7_env_gate", "discovered_physical_path": "artifacts/proofs/endpoints_env_gate_proof.log", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr02_a7_predicate_evidence", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr02.a7_success_get", "discovered_physical_path": "artifacts/proofs/success_get.txt", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr02_a7_predicate_evidence", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr02.a7_success_head", "discovered_physical_path": "artifacts/proofs/success_head.txt", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr02_a7_predicate_evidence", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr02.a7_success_304", "discovered_physical_path": "artifacts/proofs/success_304.txt", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr02_a7_predicate_evidence", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr02.a7_success_writers_errors", "discovered_physical_path": "artifacts/proofs/success_writers_errors.txt", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr02_a7_predicate_evidence", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr02.a7_reader_success_composite", "discovered_physical_path": "artifacts/proofs/reader_success_get_head_304.json", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr02_a7_predicate_evidence", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr02.reader_success_schema", "discovered_physical_path": "schemas/proofs.reader_success.v1.json", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr02_schema", "schema_version": "1.0"},
]

EPIC038_PR02_SUPERSEDED_INDEX_KEYS: set[tuple[str, str]] = set()

EPIC038_PR06_SUPERSEDED_INDEX_KEYS = {
    ("sanity.pipeline.log", "artifacts/sanity/sanity.log"),
}

EPIC038_PR04_SUPERSEDED_INDEX_KEYS = {
    ("epic038.pr04.db_ddl_fingerprint", "artifacts/db/ddl_fingerprint.json"),
    ("epic038.pr04.db_grants", "artifacts/db/grants.txt"),
    ("epic038.pr04.db_check_schema", "artifacts/db/check_schema.txt"),
    ("epic038.pr04.db_boundary_view_readonly", "artifacts/db/boundary_view.readonly.proof.txt"),
    ("epic038.pr04.env_connectivity", "artifacts/runtime/env_connectivity.snapshot.json"),
    ("epic032.pr03.env_connectivity", "artifacts/runtime/env_connectivity.snapshot.json"),
    ("epic038.pr04.env_nondev_failure", "artifacts/runtime/env_connectivity.nondev_failure.json"),
    ("epic038.pr04.db_bridge_adapter_selection", "artifacts/db_bridge/adapter_selection.snapshot.json"),
    ("epic038.pr04.db_bridge_provider_parity", "artifacts/db_bridge/provider_parity.proof.json"),
    ("epic032.pr03.provider_parity", "artifacts/db_bridge/provider_parity.proof.json"),
    ("epic038.pr04.bodygraph_source_selection", "artifacts/bodygraph/source_selection.snapshot.json"),
    ("epic038.pr04.bodygraph_source_invariance_ab", "artifacts/bodygraph/source_invariance/ab.json"),
    ("epic038.pr04.bodygraph_source_invariance_ba", "artifacts/bodygraph/source_invariance/ba.json"),
    ("epic038.pr04.bodygraph_source_invariance_summary", "artifacts/bodygraph/source_invariance/summary.json"),
    ("epic038.pr04.bodygraph_refresh_policy", "artifacts/bodygraph/refresh_policy.snapshot.json"),
    ("epic038.pr04.bodygraph_metrics", "artifacts/bodygraph/metrics.snapshot.json"),
    ("epic038.pr04.bodygraph_keys_only_logs", "artifacts/bodygraph/keys_only.logs.sample"),
    ("epic038.pr04.presenter_json_canon_compare", "artifacts/presenter/json_canon_compare.log"),
    ("ops.refusal_proof", "artifacts/proofs/ops_refusal_proof.txt"),
}

EPIC038_PR03_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "rails_gate.keys_only_logs",
        "discovered_physical_path": "artifacts/vendor/rails_gate_keys_only.logs.sample",
        "epic_id": "HDE-EPIC038",
        "record_type": "rails_gate_evidence",
        "schema_version": "1.0",
        "produced_at_utc": "2026-07-13T00:00:00Z",
        "notes": "Reusable HDE rails-gate fixture-backed keys-only vendor log sample",
    },
    {
        "artifact_key": "epic038.pr03.open_rails_abba",
        "discovered_physical_path": "audit/gates/determinism/open_rails_abba.json",
        "epic_id": "HDE-EPIC038",
        "record_type": "epic038_pr03_open_rails_abba_proof",
        "schema_version": "1.0",
        "produced_at_utc": "2026-07-14T00:00:00Z",
        "notes": "Fixture-backed open-rails ABBA determinism proof; live vendor calls forbidden and acceptance_token_satisfied=false",
    },
    {
        "artifact_key": "epic038.pr03.open_rails_vendor_abba",
        "discovered_physical_path": "audit/gates/determinism/open_rails_vendor_abba.json",
        "epic_id": "HDE-EPIC038",
        "record_type": "epic038_pr03_open_rails_vendor_abba_proof",
        "schema_version": "1.0",
        "notes": "Event-bound PO-authorized live vendor ABBA proof for the exact canonical target with at most two requests; acceptance_token_satisfied=false and no recurring authority",
    },
]


def _load_epic038_pr03_entries() -> list[dict[str, object]]:
    entries: list[dict[str, object]] = []
    for entry in EPIC038_PR03_PRIMARY_ARTIFACTS:
        normalized = dict(entry)
        if normalized["artifact_key"] == "epic038.pr03.open_rails_vendor_abba":
            rel = str(normalized["discovered_physical_path"])
            path = ROOT / rel
            if not path.exists():
                # The live proof is conditional on a fresh PO-authorized event.
                # Repositories and isolated test roots without that event must
                # not acquire a synthetic or dangling index entry.
                continue
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                produced_at = payload["generated_at_utc"]
                if not isinstance(produced_at, str):
                    raise TypeError("generated_at_utc must be a string")
                parsed = _parse_utc_iso8601(produced_at)
            except (
                OSError,
                UnicodeError,
                json.JSONDecodeError,
                KeyError,
                TypeError,
                ValueError,
            ) as exc:
                raise SystemExit("INVALID_EPIC038_PR03_LIVE_PROOF_TIMESTAMP") from exc
            if (
                _isoformat(parsed) != produced_at
                or payload.get("artifact_kind")
                != "hde_epic038_pr03_open_rails_vendor_abba_proof"
                or payload.get("top_level_pass") is not True
                or payload.get("result") != "pass"
                or payload.get("acceptance_token_satisfied") is not False
            ):
                raise SystemExit("INVALID_EPIC038_PR03_LIVE_PROOF_POSTURE")
            normalized["produced_at_utc"] = produced_at
        entries.append(normalized)
    return entries


EPIC038_PR04_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {"artifact_key": "epic038.pr04.db_check_constraints", "discovered_physical_path": "artifacts/db/check_constraints.txt", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr04_db_runtime_posture", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr04.bodygraph_vendor_upsert_synthetic", "discovered_physical_path": "artifacts/bodygraph/vendor_upsert.epic038_synthetic.json", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr04_synthetic_pair", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr04.bodygraph_db_resolve_synthetic", "discovered_physical_path": "artifacts/bodygraph/db_resolve.epic038_synthetic.json", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr04_synthetic_pair", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr04.presenter_db_bridge_compare", "discovered_physical_path": "artifacts/presenter/hde_epic038_pr04_db_bridge_compare.json", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr04_presenter_compare", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr04.presenter_db_bridge_compare_schema", "discovered_physical_path": "schemas/presenter_db_bridge_compare.v1.json", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr04_schema", "schema_version": "1.0"},
    {"artifact_key": "bodygraph.source_invariance.schema.run.v2", "discovered_physical_path": "schemas/bodygraph_source_invariance.run.v2.json", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr04_schema", "schema_version": "2.0"},
    {"artifact_key": "bodygraph.source_invariance.schema.summary.v2", "discovered_physical_path": "schemas/bodygraph_source_invariance.summary.v2.json", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr04_schema", "schema_version": "2.0"},
    {"artifact_key": "epic038.pr04.architecture_snapshot", "discovered_physical_path": "artifacts/architecture/architecture_snapshot.keys_only.json", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr04_architecture_snapshot", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr04.architecture_schema", "discovered_physical_path": "schemas/architecture_snapshot.keys_only.v1.json", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr04_schema", "schema_version": "1.0"},
]

EPIC038_PR05_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {"artifact_key": "epic038.pr05.v2_mapped_cache.write_transcript", "discovered_physical_path": "artifacts/bodygraph/v2_mapped_cache/write_transcript.json", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr05_mapped_cache_evidence", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr05.v2_mapped_cache.read_back_transcript", "discovered_physical_path": "artifacts/bodygraph/v2_mapped_cache/read_back_transcript.json", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr05_mapped_cache_evidence", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr05.v2_mapped_cache.canonical_parity", "discovered_physical_path": "artifacts/bodygraph/v2_mapped_cache/canonical_parity.log", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr05_mapped_cache_evidence", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr05.v2_mapped_cache.no_raw_vendor_payload", "discovered_physical_path": "artifacts/bodygraph/v2_mapped_cache/no_raw_vendor_payload_persistence.log", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr05_mapped_cache_evidence", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr05.v2_mapped_cache.idempotence", "discovered_physical_path": "artifacts/bodygraph/v2_mapped_cache/idempotence.log", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr05_mapped_cache_evidence", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr05.v2_mapped_cache.closed_rails_refusal", "discovered_physical_path": "artifacts/bodygraph/v2_mapped_cache/closed_rails_refusal.log", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr05_mapped_cache_evidence", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr05.v2_mapped_cache.legacy_fallback", "discovered_physical_path": "artifacts/bodygraph/v2_mapped_cache/legacy_fallback_preservation.log", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr05_mapped_cache_evidence", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr05.v2_mapped_cache.manifest", "discovered_physical_path": "artifacts/bodygraph/v2_mapped_cache/manifest.json", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr05_mapped_cache_evidence", "schema_version": "1.0", "notes": "Predicate-derived PR evidence manifest; no acceptance-token satisfaction claim"},
    {"artifact_key": "epic038.pr05.v2_mapped_cache.transcript_schema", "discovered_physical_path": "schemas/bodygraph_v2_mapped_cache_transcript.v1.json", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr05_schema", "schema_version": "1.0"},
    {"artifact_key": "epic038.pr05.v2_mapped_cache.manifest_schema", "discovered_physical_path": "schemas/bodygraph_v2_mapped_cache_manifest.v1.json", "epic_id": "HDE-EPIC038", "record_type": "epic038_pr05_schema", "schema_version": "1.0"},
]

HISTORICAL_BRIDGE_NOTES = (
    "Historical bridge/OPS-01 evidence retained for integrity, provenance, readability, "
    "secret safety, and historical nonclaims only; does not prove current service "
    "availability, runtime support, provider parity, fallback, consistency, a current "
    "OPS PASS, or token satisfaction."
)
HISTORICAL_BRIDGE_PRIMARY_PATHS = frozenset(
    {
        "artifacts/db_bridge/adapter_selection.snapshot.json",
        "artifacts/db_bridge/caps.snapshot.json",
        "artifacts/db_bridge/health.json",
        "artifacts/db_bridge/provider_parity.proof.json",
        "artifacts/db_bridge/query_select_1.json",
        "artifacts/db_bridge/root.json",
        "artifacts/db/provider_parity/bridge.json",
        "artifacts/db/provider_parity/direct.json",
        "artifacts/db/provider_parity/summary.json",
        "artifacts/presenter/hde_epic038_pr04_db_bridge_compare.json",
        "artifacts/runtime/env_connectivity.nondev_failure.json",
        "artifacts/runtime/env_connectivity.snapshot.json",
        "schemas/presenter_db_bridge_compare.v1.json",
    }
)
EPIC038_OPS03_PRIMARY_BINDINGS = {
    "commands.txt": ("epic038.ops03.commands", "epic038_ops03_text"),
    "stdout.log": ("epic038.ops03.stdout", "epic038_ops03_log"),
    "stderr.log": ("epic038.ops03.stderr", "epic038_ops03_log"),
    "exit_code.txt": ("epic038.ops03.exit_code", "epic038_ops03_text"),
    "env_presence.json": ("epic038.ops03.env_presence", "epic038_ops03_env_presence"),
    "db_posture_summary.json": ("epic038.ops03.db_posture_summary", "epic038_ops03_db_posture"),
    "nonclaims.json": ("epic038.ops03.nonclaims", "epic038_ops03_nonclaims"),
    "result_summary.json": ("epic038.ops03.result_summary", "epic038_ops03_result"),
    "validation_receipt.json": ("epic038.ops03.validation_receipt", "epic038_ops03_validation"),
    "checksums.sha256": ("epic038.ops03.checksums", "epic038_ops03_checksum"),
}
EPIC038_OPS03_SCHEMA_FILES = (
    "hde_epic038_ops03_authorization.v1.json",
    "hde_epic038_ops03_env_presence.v1.json",
    "hde_epic038_ops03_db_posture_summary.v1.json",
    "hde_epic038_ops03_nonclaims.v1.json",
    "hde_epic038_ops03_result_summary.v1.json",
    "hde_epic038_ops03_validation_receipt.v1.json",
    "hde_epic038_ops03_failure_receipt.v1.json",
)
EPIC038_PR06_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "epic038.pr06r.direct_db_selection",
        "discovered_physical_path": "artifacts/runtime/direct_db_selection.snapshot.json",
        "epic_id": "HDE-EPIC038",
        "record_type": "epic038_pr06r_direct_db_selection",
        "schema_version": "1.0",
        "notes": "Deterministic local direct-selection primary; no external I/O, OPS, QA, acceptance-token, PF09, deployment, or closeout claim",
    },
    {
        "artifact_key": "epic038.pr06r.direct_db_selection_schema",
        "discovered_physical_path": "schemas/hde_epic038_direct_db_selection.v1.json",
        "epic_id": "HDE-EPIC038",
        "record_type": "epic038_pr06r_schema",
        "schema_version": "1.0",
    },
    *[
        {
            "artifact_key": f"epic038.pr06.{package.replace('-', '')}.{name.replace('.', '_')}",
            "discovered_physical_path": f"audit/ops/hde-epic038/{package}/{name}",
            "epic_id": "HDE-EPIC038",
            "record_type": "historical_bridge_evidence" if package == "ops-01" else "epic038_pr06_ops_evidence",
            "schema_version": "1.0",
            "notes": HISTORICAL_BRIDGE_NOTES if package == "ops-01" else "Retained OPS-02 mapped-cache evidence bound read-only; no QA, acceptance-token, PF09, deployment, or closeout claim",
        }
        for package, names in {
            "ops-01": ("commands.txt", "stdout.log", "stderr.log", "exit_code.txt", "env_presence.json", "db_posture_summary.json", "provider_parity.proof.json", "bridge_consistency.result.json", "nonclaims.json", "result_summary.json", "checksums.sha256"),
            "ops-02": ("commands.txt", "stdout.log", "stderr.log", "exit_code.txt", "env_presence.json", "request_summary.json", "mapped_output_summary.json", "read_back_summary.json", "canonical_parity.log", "idempotence.log", "no_raw_vendor_payload_persistence.log", "legacy_fallback_preservation.log", "nonclaims.json", "result_summary.json", "checksums.sha256"),
        }.items() for name in names
    ],
    *[
        {
            "artifact_key": key,
            "discovered_physical_path": f"audit/ops/hde-epic038/ops-03/{name}",
            "epic_id": "HDE-EPIC038",
            "record_type": record_type,
            "schema_version": "1.0",
            "notes": "Accepted OPS-03 direct DB posture packet primary admitted read-only; no OPS rerun, QA, acceptance-token, PF09, deployment, or closeout claim",
        }
        for name, (key, record_type) in EPIC038_OPS03_PRIMARY_BINDINGS.items()
    ],
    *[
        {
            "artifact_key": f"epic038.ops03.schema.{name[:-5]}",
            "discovered_physical_path": f"schemas/{name}",
            "epic_id": "HDE-EPIC038",
            "record_type": "epic038_ops03_schema",
            "schema_version": "1.0",
        }
        for name in EPIC038_OPS03_SCHEMA_FILES
    ],
]
A7_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "a7.success_encoding_invariance",
        "discovered_physical_path": "artifacts/proofs/success_encoding_invariance.txt",
    },
]

EPIC039_PR01_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": f"epic039.pr01.{key}",
        "discovered_physical_path": path,
        "epic_id": "HDE-EPIC039",
        "record_type": "epic039_pr01_canonical_json_evidence",
        "role": role,
        "schema_version": "1.0",
        "tokens": tokens,
        "notes": "Bounded Calcination PR-01 implementation evidence; no QA, acceptance-token, PF09, OPS, or closeout claim",
    }
    for key, path, role, tokens in (
        ("arrays_as_sets_report", "artifacts/canonical/arrays_as_sets_report.log", "report", ["CANONICAL_JSON_GATE_UPDATED_OK"]),
        ("canonical_check", "audit/gates/json_gate/canonical/json_gate_check_log.ndjson", "log", ["JSON_CANONICAL_CHECK_OK"]),
        ("canonical_compare", "audit/gates/json_gate/canonical/json_gate_compare_log.ndjson", "log", ["CANONICAL_JSON_GATE_PASSED_OK"]),
        ("canonical_record", "audit/gates/json_gate/canonical/json_gate_structured_record.json", "summary", ["CANONICAL_JSON_GATE_UPDATED_OK", "CANONICAL_JSON_GATE_PASSED_OK"]),
        ("doc_delta", "audit/docdeltas/hde-epic039_doc_deltas.md", "doc_delta", []),
        ("doc_delta_mirror", "audit/qa/hde-epic039/00_meta/doc_deltas.md", "doc_delta", []),
    )
]
for _epic039_entry in EPIC039_PR01_PRIMARY_ARTIFACTS:
    if not _epic039_entry["tokens"]:
        del _epic039_entry["tokens"]

EPIC039_QA_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "epic039.qa_step_logs_manifest",
        "discovered_physical_path": "audit/qa/hde-epic039/qa_step_logs_manifest.json",
        "epic_id": "HDE-EPIC039",
    },
    {
        "artifact_key": "epic039.qa_rca",
        "discovered_physical_path": "audit/qa/hde-epic039/00_meta/qa_rca_doc_delta_summary.md",
        "epic_id": "HDE-EPIC039",
    },
]

EPIC040_QA_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "epic040.qa_step_logs_manifest",
        "discovered_physical_path": "audit/qa/hde-epic040/qa_step_logs_manifest.json",
        "epic_id": "HDE-EPIC040",
    },
    {
        "artifact_key": "epic040.doc_deltas",
        "discovered_physical_path": "audit/docdeltas/hde-epic040_doc_deltas.md",
        "epic_id": "HDE-EPIC040",
    },
    {
        "artifact_key": "audit.qa.hde_epic040.checks.ac040_02_03_catalog_config.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic040/checks/ac040-02-03-catalog-config/primary.log",
        "epic_id": "HDE-EPIC040",
    },
    {
        "artifact_key": "audit.qa.hde_epic040.checks.ac040_04_05_admission_identity.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic040/checks/ac040-04-05-admission-identity/primary.log",
        "epic_id": "HDE-EPIC040",
    },
    {
        "artifact_key": "audit.qa.hde_epic040.checks.ac040_04_09_compat_cli_offline.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic040/checks/ac040-04-09-compat-cli-offline/primary.log",
        "epic_id": "HDE-EPIC040",
    },
    {
        "artifact_key": "audit.qa.hde_epic040.checks.ac040_06_golden_comparison.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic040/checks/ac040-06-golden-comparison/primary.log",
        "epic_id": "HDE-EPIC040",
    },
    {
        "artifact_key": "audit.qa.hde_epic040.checks.ac040_07_gate_ingress_offline.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic040/checks/ac040-07-gate-ingress-offline/primary.log",
        "epic_id": "HDE-EPIC040",
    },
    {
        "artifact_key": "audit.qa.hde_epic040.checks.ac040_08_evidence_validators.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic040/checks/ac040-08-evidence-validators/primary.log",
        "epic_id": "HDE-EPIC040",
    },
    {
        "artifact_key": "audit.qa.hde_epic040.checks.ac040_09_reader_http_in_process.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic040/checks/ac040-09-reader-http-in-process/primary.log",
        "epic_id": "HDE-EPIC040",
    },
    {
        "artifact_key": "audit.qa.hde_epic040.checks.d0_discovery.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic040/checks/d0-discovery/primary.log",
        "epic_id": "HDE-EPIC040",
    },
    {
        "artifact_key": "audit.qa.hde_epic040.checks.open_rails_showcompat_vendor.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic040/checks/open-rails-showcompat-vendor/primary.log",
        "epic_id": "HDE-EPIC040",
    },
    {
        "artifact_key": "audit.qa.hde_epic040.checks.qa_closeout_deliverables.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic040/checks/qa-closeout-deliverables/primary.log",
        "epic_id": "HDE-EPIC040",
    },
    {
        "artifact_key": "audit.qa.hde_epic040.checks.sec_reader_http_live.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic040/checks/sec-reader-http-live/primary.log",
        "epic_id": "HDE-EPIC040",
    },
    {
        "artifact_key": "audit.qa.hde_epic040.checks.step_0b_doc_delta_capture.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic040/checks/step-0b-doc-delta-capture/primary.log",
        "epic_id": "HDE-EPIC040",
    },
]

EPIC041_QA_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "epic041.qa_step_logs_manifest",
        "discovered_physical_path": "audit/qa/hde-epic041/qa_step_logs_manifest.json",
        "epic_id": "HDE-EPIC041",
    },
    {
        "artifact_key": "epic041.doc_deltas",
        "discovered_physical_path": "audit/docdeltas/hde-epic041_doc_deltas.md",
        "epic_id": "HDE-EPIC041",
    },
    {
        "artifact_key": "audit.qa.hde_epic041.00_meta.doc_deltas.md",
        "discovered_physical_path": "audit/qa/hde-epic041/00_meta/doc_deltas.md",
        "epic_id": "HDE-EPIC041",
    },
    {
        "artifact_key": "audit.qa.hde_epic041.checks.d0_discovery.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic041/checks/d0-discovery/primary.log",
        "epic_id": "HDE-EPIC041",
    },
    {
        "artifact_key": "audit.qa.hde_epic041.checks.d0_discovery.d0_env_rails.txt",
        "discovered_physical_path": "audit/qa/hde-epic041/checks/d0-discovery/d0-env-rails.txt",
        "epic_id": "HDE-EPIC041",
    },
    {
        "artifact_key": "audit.qa.hde_epic041.checks.d0_discovery.d0_entrypoint_preflight.txt",
        "discovered_physical_path": "audit/qa/hde-epic041/checks/d0-discovery/d0-entrypoint-preflight.txt",
        "epic_id": "HDE-EPIC041",
    },
    {
        "artifact_key": "audit.qa.hde_epic041.checks.d0_discovery.d0_gitignore_audit_qa.txt",
        "discovered_physical_path": "audit/qa/hde-epic041/checks/d0-discovery/d0-gitignore-audit-qa.txt",
        "epic_id": "HDE-EPIC041",
    },
    {
        "artifact_key": "audit.qa.hde_epic041.checks.d0_discovery.d0_caller_set.txt",
        "discovered_physical_path": "audit/qa/hde-epic041/checks/d0-discovery/d0-caller-set.txt",
        "epic_id": "HDE-EPIC041",
    },
    {
        "artifact_key": "audit.qa.hde_epic041.checks.step_0b_doc_delta_capture.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic041/checks/step-0b-doc-delta-capture/primary.log",
        "epic_id": "HDE-EPIC041",
    },
    {
        "artifact_key": "audit.qa.hde_epic041.checks.ac01_orchestration_entry.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic041/checks/ac01-orchestration-entry/primary.log",
        "epic_id": "HDE-EPIC041",
    },
    {
        "artifact_key": "audit.qa.hde_epic041.checks.ac02_pure_module.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic041/checks/ac02-pure-module/primary.log",
        "epic_id": "HDE-EPIC041",
    },
    {
        "artifact_key": "audit.qa.hde_epic041.checks.ac03_caller_migration.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic041/checks/ac03-caller-migration/primary.log",
        "epic_id": "HDE-EPIC041",
    },
    {
        "artifact_key": "audit.qa.hde_epic041.checks.ac05_tracked_files_unchanged.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic041/checks/ac05-tracked-files-unchanged/primary.log",
        "epic_id": "HDE-EPIC041",
    },
    {
        "artifact_key": "audit.qa.hde_epic041.checks.qa_closeout_deliverables.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic041/checks/qa-closeout-deliverables/primary.log",
        "epic_id": "HDE-EPIC041",
    },
]

EPIC042_PR01_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "epic042.pr01.tuning_identity_hash",
        "discovered_physical_path": "audit/qa/hde-epic042/pr-01/tuning_identity_hash.txt",
        "epic_id": "HDE-EPIC042",
        "record_type": "epic042_pr01_evidence",
        "schema_version": "1.0",
        "notes": "HDE-EPIC042 WU-PR-01 real-path compat-body identity hash per tuning run (HDE-DISS005.3)",
    },
]

EPIC042_PR04_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "epic042.pr04.v2_contract_evidence",
        "discovered_physical_path": "audit/qa/hde-epic042/pr-04/v2_contract_evidence.txt",
        "epic_id": "HDE-EPIC042",
        "record_type": "epic042_pr04_evidence",
        "schema_version": "1.0",
        "notes": "HDE-EPIC042 WU-PR-04 Separation v2 contract tests and governed evidence (HDE-SEPA007.5)",
    },
]

EPIC043_PR10_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "epic043.pr10.v2_cut_record",
        "discovered_physical_path": "audit/qa/hde-epic043/pr-10/v2_cut_record.txt",
        "epic_id": "HDE-EPIC043",
        "record_type": "epic043_pr10_evidence",
        "schema_version": "1.0",
        "notes": "HDE-EPIC043 WU-PR-10 Magic-10 v2 cut record (HDE-DIST008.2)",
    },
]

EPIC043_PR11_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "epic043.pr11.v2_bundle_evidence",
        "discovered_physical_path": "audit/qa/hde-epic043/pr-11/v2_bundle_evidence.txt",
        "epic_id": "HDE-EPIC043",
        "record_type": "epic043_pr11_evidence",
        "schema_version": "1.0",
        "notes": "HDE-EPIC043 WU-PR-11 Magic-10 v2 typed-bundle evidence (HDE-SEPA008.1 to HDE-SEPA008.3)",
    },
]

EPIC043_PR12_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "epic043.pr12.v2_integration_evidence",
        "discovered_physical_path": "audit/qa/hde-epic043/pr-12/v2_integration_evidence.txt",
        "epic_id": "HDE-EPIC043",
        "record_type": "epic043_pr12_evidence",
        "schema_version": "1.0",
        "notes": "HDE-EPIC043 WU-PR-12 Magic-10 v2 integration goldens and parity evidence (HDE-CONJ010.6)",
    },
]

EPIC043_PR13_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "epic043.pr13.v2_proof_family_record",
        "discovered_physical_path": "audit/qa/hde-epic043/pr-13/v2_proof_family_record.txt",
        "epic_id": "HDE-EPIC043",
        "record_type": "epic043_pr13_evidence",
        "schema_version": "1.0",
        "notes": "HDE-EPIC043 WU-PR-13 Magic-10 v2 proof family record on the candidate (HDE-DIST008.1)",
    },
]

EPIC043_PR14_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "epic043.pr14.ferm009_observation_report",
        "discovered_physical_path": "audit/qa/hde-epic043/pr-14/ferm009_observation_report.txt",
        "epic_id": "HDE-EPIC043",
        "record_type": "epic043_pr14_evidence",
        "schema_version": "1.0",
        "notes": "HDE-EPIC043 WU-PR-14 FERM009 observation report (HDE-FERM009)",
    },
]

EPIC042_QA_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "epic042.qa_step_logs_manifest",
        "discovered_physical_path": "audit/qa/hde-epic042/qa_step_logs_manifest.json",
        "epic_id": "HDE-EPIC042",
    },
    {
        "artifact_key": "audit.qa.hde_epic042.00_meta.doc_deltas.md",
        "discovered_physical_path": "audit/qa/hde-epic042/00_meta/doc_deltas.md",
        "epic_id": "HDE-EPIC042",
    },
    {
        "artifact_key": "audit.qa.hde_epic042.checks.qa_01_d0_discovery.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic042/checks/qa-01-d0-discovery/primary.log",
        "epic_id": "HDE-EPIC042",
    },
    {
        "artifact_key": "audit.qa.hde_epic042.checks.qa_02_step_0b_doc_delta_capture.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic042/checks/qa-02-step-0b-doc-delta-capture/primary.log",
        "epic_id": "HDE-EPIC042",
    },
    {
        "artifact_key": "audit.qa.hde_epic042.checks.qa_03_bound_ci_coverage.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic042/checks/qa-03-bound-ci-coverage/primary.log",
        "epic_id": "HDE-EPIC042",
    },
    {
        "artifact_key": "audit.qa.hde_epic042.checks.qa_04_contract_record_attribution.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic042/checks/qa-04-contract-record-attribution/primary.log",
        "epic_id": "HDE-EPIC042",
    },
    {
        "artifact_key": "audit.qa.hde_epic042.checks.qa_05_ac08_v1_identity.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic042/checks/qa-05-ac08-v1-identity/primary.log",
        "epic_id": "HDE-EPIC042",
    },
    {
        "artifact_key": "audit.qa.hde_epic042.checks.qa_06_deployed_identity.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic042/checks/qa-06-deployed-identity/primary.log",
        "epic_id": "HDE-EPIC042",
    },
    {
        "artifact_key": "audit.qa.hde_epic042.checks.qa_07_deployed_reader_syn.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic042/checks/qa-07-deployed-reader-syn/primary.log",
        "epic_id": "HDE-EPIC042",
    },
    {
        "artifact_key": "audit.qa.hde_epic042.checks.qa_08_live_compat_cli.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic042/checks/qa-08-live-compat-cli/primary.log",
        "epic_id": "HDE-EPIC042",
    },
    {
        "artifact_key": "audit.qa.hde_epic042.checks.qa_09_live_vendor_functional.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic042/checks/qa-09-live-vendor-functional/primary.log",
        "epic_id": "HDE-EPIC042",
    },
]

EPIC043_QA_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "epic043.qa_step_logs_manifest",
        "discovered_physical_path": "audit/qa/hde-epic043/qa_step_logs_manifest.json",
        "epic_id": "HDE-EPIC043",
    },
    {
        "artifact_key": "audit.qa.hde_epic043.00_meta.doc_deltas.md",
        "discovered_physical_path": "audit/qa/hde-epic043/00_meta/doc_deltas.md",
        "epic_id": "HDE-EPIC043",
    },
    {
        "artifact_key": "audit.qa.hde_epic043.checks.qa_01_d0_discovery.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic043/checks/qa-01-d0-discovery/primary.log",
        "epic_id": "HDE-EPIC043",
    },
    {
        "artifact_key": "audit.qa.hde_epic043.checks.qa_02_step_0b_doc_delta_capture.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic043/checks/qa-02-step-0b-doc-delta-capture/primary.log",
        "epic_id": "HDE-EPIC043",
    },
    {
        "artifact_key": "audit.qa.hde_epic043.checks.qa_03_owner_tests_at_t.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic043/checks/qa-03-owner-tests-at-t/primary.log",
        "epic_id": "HDE-EPIC043",
    },
    {
        "artifact_key": "audit.qa.hde_epic043.checks.qa_04_cut_record_and_index.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic043/checks/qa-04-cut-record-and-index/primary.log",
        "epic_id": "HDE-EPIC043",
    },
    {
        "artifact_key": "audit.qa.hde_epic043.checks.qa_05_release_identity_and_guard.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic043/checks/qa-05-release-identity-and-guard/primary.log",
        "epic_id": "HDE-EPIC043",
    },
    {
        "artifact_key": "audit.qa.hde_epic043.checks.qa_06_score_distribution.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic043/checks/qa-06-score-distribution/primary.log",
        "epic_id": "HDE-EPIC043",
    },
    {
        "artifact_key": "audit.qa.hde_epic043.checks.qa_07_deployed_identity.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic043/checks/qa-07-deployed-identity/primary.log",
        "epic_id": "HDE-EPIC043",
    },
    {
        "artifact_key": "audit.qa.hde_epic043.checks.qa_08_deployed_commit.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic043/checks/qa-08-deployed-commit/primary.log",
        "epic_id": "HDE-EPIC043",
    },
    {
        "artifact_key": "audit.qa.hde_epic043.checks.qa_09_deployed_reader_syn.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic043/checks/qa-09-deployed-reader-syn/primary.log",
        "epic_id": "HDE-EPIC043",
    },
    {
        "artifact_key": "audit.qa.hde_epic043.checks.qa_10_live_compat_cli.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic043/checks/qa-10-live-compat-cli/primary.log",
        "epic_id": "HDE-EPIC043",
    },
    {
        "artifact_key": "audit.qa.hde_epic043.checks.qa_11_live_vendor_functional.primary.log",
        "discovered_physical_path": "audit/qa/hde-epic043/checks/qa-11-live-vendor-functional/primary.log",
        "epic_id": "HDE-EPIC043",
    },
    {
        "artifact_key": "audit.qa.hde_epic043.checks.qa_10_live_compat_cli.vendor_request.txt",
        "discovered_physical_path": "audit/qa/hde-epic043/checks/qa-10-live-compat-cli/vendor_request.txt",
        "epic_id": "HDE-EPIC043",
    },
    {
        "artifact_key": "audit.qa.hde_epic043.checks.qa_10_live_compat_cli.vendor_run1.json",
        "discovered_physical_path": "audit/qa/hde-epic043/checks/qa-10-live-compat-cli/vendor_run1.json",
        "epic_id": "HDE-EPIC043",
    },
    {
        "artifact_key": "audit.qa.hde_epic043.checks.qa_10_live_compat_cli.vendor_run2.json",
        "discovered_physical_path": "audit/qa/hde-epic043/checks/qa-10-live-compat-cli/vendor_run2.json",
        "epic_id": "HDE-EPIC043",
    },
    {
        "artifact_key": "audit.qa.hde_epic043.checks.qa_10_live_compat_cli.vendor_run3.json",
        "discovered_physical_path": "audit/qa/hde-epic043/checks/qa-10-live-compat-cli/vendor_run3.json",
        "epic_id": "HDE-EPIC043",
    },
    {
        "artifact_key": "audit.qa.hde_epic043.checks.qa_10_live_compat_cli.vendor_run4.json",
        "discovered_physical_path": "audit/qa/hde-epic043/checks/qa-10-live-compat-cli/vendor_run4.json",
        "epic_id": "HDE-EPIC043",
    },
    {
        "artifact_key": "audit.qa.hde_epic043.checks.qa_10_live_compat_cli.vendor_run5.json",
        "discovered_physical_path": "audit/qa/hde-epic043/checks/qa-10-live-compat-cli/vendor_run5.json",
        "epic_id": "HDE-EPIC043",
    },
    {
        "artifact_key": "audit.qa.hde_epic043.checks.qa_10_live_compat_cli.vendor_run1.reader.json",
        "discovered_physical_path": "audit/qa/hde-epic043/checks/qa-10-live-compat-cli/vendor_run1.reader.json",
        "epic_id": "HDE-EPIC043",
    },
    {
        "artifact_key": "audit.qa.hde_epic043.checks.qa_10_live_compat_cli.vendor_run2.reader.json",
        "discovered_physical_path": "audit/qa/hde-epic043/checks/qa-10-live-compat-cli/vendor_run2.reader.json",
        "epic_id": "HDE-EPIC043",
    },
    {
        "artifact_key": "audit.qa.hde_epic043.checks.qa_10_live_compat_cli.vendor_run3.reader.json",
        "discovered_physical_path": "audit/qa/hde-epic043/checks/qa-10-live-compat-cli/vendor_run3.reader.json",
        "epic_id": "HDE-EPIC043",
    },
    {
        "artifact_key": "audit.qa.hde_epic043.checks.qa_10_live_compat_cli.vendor_run4.reader.json",
        "discovered_physical_path": "audit/qa/hde-epic043/checks/qa-10-live-compat-cli/vendor_run4.reader.json",
        "epic_id": "HDE-EPIC043",
    },
    {
        "artifact_key": "audit.qa.hde_epic043.checks.qa_10_live_compat_cli.vendor_run5.reader.json",
        "discovered_physical_path": "audit/qa/hde-epic043/checks/qa-10-live-compat-cli/vendor_run5.reader.json",
        "epic_id": "HDE-EPIC043",
    },
    {
        "artifact_key": "audit.qa.hde_epic043.checks.qa_10_live_compat_cli.vendor_run1_vs_run2.diff",
        "discovered_physical_path": "audit/qa/hde-epic043/checks/qa-10-live-compat-cli/vendor_run1-vs-run2.diff",
        "epic_id": "HDE-EPIC043",
    },
    {
        "artifact_key": "audit.qa.hde_epic043.checks.qa_10_live_compat_cli.vendor_run1_vs_run3.diff",
        "discovered_physical_path": "audit/qa/hde-epic043/checks/qa-10-live-compat-cli/vendor_run1-vs-run3.diff",
        "epic_id": "HDE-EPIC043",
    },
    {
        "artifact_key": "audit.qa.hde_epic043.checks.qa_10_live_compat_cli.vendor_run4_vs_run5.diff",
        "discovered_physical_path": "audit/qa/hde-epic043/checks/qa-10-live-compat-cli/vendor_run4-vs-run5.diff",
        "epic_id": "HDE-EPIC043",
    },
    {
        "artifact_key": "audit.qa.hde_epic043.checks.qa_11_live_vendor_functional.vendor_request.txt",
        "discovered_physical_path": "audit/qa/hde-epic043/checks/qa-11-live-vendor-functional/vendor_request.txt",
        "epic_id": "HDE-EPIC043",
    },
    {
        "artifact_key": "audit.qa.hde_epic043.checks.qa_11_live_vendor_functional.vendor_run1.json",
        "discovered_physical_path": "audit/qa/hde-epic043/checks/qa-11-live-vendor-functional/vendor_run1.json",
        "epic_id": "HDE-EPIC043",
    },
    {
        "artifact_key": "audit.qa.hde_epic043.checks.qa_11_live_vendor_functional.vendor_run1.reader.json",
        "discovered_physical_path": "audit/qa/hde-epic043/checks/qa-11-live-vendor-functional/vendor_run1.reader.json",
        "epic_id": "HDE-EPIC043",
    },
]

CLI_CONFORMANCE_ARTIFACTS: list[dict[str, object]] = [
    {"artifact_key": "cli.help.hdctl", "discovered_physical_path": "artifacts/cli/help/hdctl_help.txt"},
    {"artifact_key": "cli.help.showcompat", "discovered_physical_path": "artifacts/cli/help/showcompat_help.txt"},
    {"artifact_key": "cli.help.reject_nonjson", "discovered_physical_path": "artifacts/cli/help/reject_nonjson.txt"},
    {"artifact_key": "cli.install.entrypoints", "discovered_physical_path": "artifacts/cli/install/entrypoints.txt"},
    {"artifact_key": "cli.install.installability_summary", "discovered_physical_path": "artifacts/cli/install/installability_summary.json"},
    {"artifact_key": "cli.showcompat.ab", "discovered_physical_path": "artifacts/cli/ab.json"},
    {"artifact_key": "cli.showcompat.ba", "discovered_physical_path": "artifacts/cli/ba.json"},
    {"artifact_key": "cli.showcompat.summary", "discovered_physical_path": "artifacts/cli/summary.json"},
]

COMPAT_PRIMARY_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "compat.conjunction.ab",
        "discovered_physical_path": "artifacts/compat/AB.json",
        "record_type": "compat_parity_payload",
        "schema_version": "1.0",
    },
    {
        "artifact_key": "compat.conjunction.ba",
        "discovered_physical_path": "artifacts/compat/BA.json",
        "record_type": "compat_parity_payload",
        "schema_version": "1.0",
    },
    {
        "artifact_key": "compat.conjunction.identity_hash",
        "discovered_physical_path": "artifacts/compat/identity_hash.txt",
        "record_type": "compat_identity_hash",
        "schema_version": "1.0",
    },
    {
        "artifact_key": "compat.narratives.key_table_10x2",
        "discovered_physical_path": "artifacts/narratives/key_table_10x2.snapshot.json",
        "record_type": "compat_narrative_key_table",
        "schema_version": "1.0",
    }
]

CONJUNCTION_WRITER_ARTIFACTS: list[dict[str, object]] = [
    {
        "artifact_key": "conjunction.writer.write_readback",
        "discovered_physical_path": "artifacts/writer/conjunction_write_readback.log",
        "record_type": "writer_log",
        "schema_version": "1.0",
    },
    {
        "artifact_key": "conjunction.writer.summary",
        "discovered_physical_path": "artifacts/writer/conjunction_writer_summary.json",
        "record_type": "writer_summary",
        "schema_version": "1.0",
    },
]

LEGACY_NON_BACKDATED_ARTIFACT_RELS: set[str] = {
    "artifacts/evidence_index.jsonl",
    "artifacts/evidence_index.jsonl.sha256",
    "docs/evidence/INDEX.json",
    "docs/evidence/INDEX.sha256",
    "audit/gates/topology/orientation_demo.txt",
    "docs/ENDPOINTS_CATALOG.json",
    "docs/ENDPOINTS_CATALOG.json.sha256",
    "artifacts/audit/ENDPOINTS_CATALOG.json",
    "artifacts/audit/ENDPOINTS_CATALOG.json.sha256",
    "artifacts/reader/endpoints_snapshot.json",
    "artifacts/proofs/endpoints_env_gate_proof.log",
    "artifacts/proofs/success_get.txt",
    "artifacts/proofs/success_head.txt",
    "artifacts/proofs/success_304.txt",
    "artifacts/proofs/success_writers_errors.txt",
    "artifacts/proofs/success_encoding_invariance.txt",
    "artifacts/proofs/reader_success_get_head_304.json",
}
EPIC035_PR01_ARTIFACT_RELS: set[str] = {
    "artifacts/vendor/hdapi_v2/error_mapping.snapshot.json",
    "artifacts/vendor/hdapi_v2/rate_limit_headers.snapshot.json",
}
EPIC035_PR02_ARTIFACT_RELS: set[str] = {
    "artifacts/vendor/hdapi_v2/response_mapping.snapshot.json",
    "artifacts/vendor/hdapi_v2/release_binding.snapshot.json",
}
EPIC036_PR01_ARTIFACT_RELS: set[str] = {
    "artifacts/vendor/hdapi_v2/bg_resolve_route_policy.snapshot.json",
    "artifacts/vendor/hdapi_v2/bg_resolve_bodygraph_detail_proof.json",
    "artifacts/vendor/hdapi_v2/bg_resolve_runtime_nonclaims.json",
    "artifacts/vendor/hdapi_v2/bg_resolve_request_shape.snapshot.json",
    "artifacts/vendor/hdapi_v2/bg_resolve_policy_binding.snapshot.json",
    "audit/qa/hde-epic036/route_policy_decision.log",
}
EPIC021_CURRENT_ARTIFACT_RELS: set[str] = {
    str(entry["discovered_physical_path"])
    for entry in EPIC021_PRIMARY_ARTIFACTS
}
NON_BACKDATED_PROOF_RELS: set[str] = {
    *EPIC021_CURRENT_ARTIFACT_RELS,
    *EPIC035_PR01_ARTIFACT_RELS,
    *EPIC035_PR02_ARTIFACT_RELS,
    *EPIC036_PR01_ARTIFACT_RELS,
    "audit/docdeltas/hde-epic039_doc_deltas.md",
    "audit/qa/hde-epic039/00_meta/doc_deltas.md",
    "artifacts/evidence_index.jsonl",
    "artifacts/evidence_index.jsonl.sha256",
    *LEGACY_NON_BACKDATED_ARTIFACT_RELS,
}


def _validate_epic038_pr02_semantics() -> None:
    from tools.evidence import generate_a7_transport_proofs as a7

    summary_path = ROOT / "audit/gates/parity/reader_cli/summary.json"
    if summary_path.exists():
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        gate = summary.get("canonical_gate")
        if summary.get("top_level_pass") is not True or not isinstance(gate, dict) or gate.get("passed") is not True or "command" not in gate:
            raise SystemExit("EPIC038_PR02_DETERMINISM_CANON_GATE_INVALID")

    cat = json.loads((ROOT / "docs/ENDPOINTS_CATALOG.json").read_text(encoding="utf-8"))
    a7.validate_catalog(cat)
    snap = json.loads((ROOT / "artifacts/reader/endpoints_snapshot.json").read_text(encoding="utf-8"))
    if set(snap) != {"generated_at_utc", "endpoints", "envelope_keys"}:
        raise SystemExit("EPIC038_PR02_ENDPOINT_SNAPSHOT_SHAPE")
    if snap["endpoints"] != ["GET /reader"]:
        raise SystemExit("EPIC038_PR02_ENDPOINT_SNAPSHOT_TARGETS")
    comp = json.loads((ROOT / "artifacts/proofs/reader_success_get_head_304.json").read_text(encoding="utf-8"))
    a7.validate_composite(comp)
    enc = (ROOT / "artifacts/proofs/success_encoding_invariance.txt").read_text(encoding="utf-8")
    for token in ("identity_etag=", "gzip_etag=", "br_etag=", "identity_head_identity_length=", "gzip_head_identity_length=", "br_head_identity_length=", "pass=true"):
        if token not in enc:
            raise SystemExit("EPIC038_PR02_ENCODING_PROOF_INSUFFICIENT")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_path(path: Path) -> str:
    return _sha256_bytes(_read_bytes(path))


def _render_env_pins() -> str:
    ordered = [f"{key}={DETERMINISM_ENV_PINS[key]}" for key in sorted(DETERMINISM_ENV_PINS)]
    return ",".join(ordered)


def _isoformat(dt: _dt.datetime) -> str:
    return dt.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _isoformat_from_timestamp(ts: float) -> str:
    return _isoformat(_dt.datetime.fromtimestamp(ts, tz=_dt.timezone.utc))


def _parse_utc_iso8601(raw: str) -> _dt.datetime:
    dt = _dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
    if dt.tzinfo != _dt.timezone.utc:
        raise ValueError("expected UTC tzinfo")
    if dt.microsecond:
        raise ValueError("expected zero microseconds")
    return dt


def _isolated_release_timestamp() -> str | None:
    """Return the immutable cut timestamp for isolated release generation."""

    if os.environ.get("HDE_ISOLATED_RELEASE_BUILD") != "1":
        return None
    try:
        payload = json.loads(
            (ROOT / "catalog/manifest.json").read_text(encoding="utf-8")
        )
        value = payload["built_at_utc"]
        if not isinstance(value, str):
            raise TypeError
        _parse_utc_iso8601(value)
    except (OSError, UnicodeError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise SystemExit("ISOLATED_RELEASE_TIMESTAMP_INVALID") from exc
    return value


def _load_mirror_roles() -> dict[tuple[str, str], str]:
    roles: dict[tuple[str, str], str] = {}
    if not _path_exists(MIRROR_PATH):
        return roles
    for raw in _read_bytes(MIRROR_PATH).decode("utf-8").splitlines():
        if not raw.strip():
            continue
        obj = json.loads(raw)
        roles[(obj["artifact_key"], obj["discovered_physical_path"])] = obj.get("role", "snapshot")
    return roles


def _load_existing_proof(proof_path: Path) -> dict[str, str]:
    _assert_unaliased_write_path(proof_path)
    if not _path_exists(proof_path):
        return {}
    data: dict[str, str] = {}
    for line in _read_bytes(proof_path).decode("utf-8").splitlines():
        if not line:
            continue
        if ": " not in line:
            raise SystemExit(f"PROOF_FORMAT:{proof_path}")
        key, value = line.split(": ", 1)
        if not key or not value:
            raise SystemExit(f"PROOF_FIELD_EMPTY:{proof_path}:{key}")
        if key in data:
            raise SystemExit(f"PROOF_DUPLICATE_FIELD:{proof_path}:{key}")
        data[key] = value
    return data


def _write_path_proof(
    rel: str,
    *,
    sha256: str,
    size_bytes: int,
    mtime_utc: str | None,
    produced_at: str | None,
    default_produced_at: str,
    check: bool,
    stat_mtime: float,
    extra_fields: Mapping[str, str] | None = None,
) -> tuple[str, str]:
    """Write or validate a path-proof for the given relative path.

    mtime_utc captures provenance at evidence refresh time. Git does not
    preserve that metadata, so later checks validate its UTC shape while
    integrity remains bound by path, sha256, size, and declared extra fields.
    Clone-local stat() values are never evidence inputs.
    """

    proof_rel = f"{rel}.path_proof.txt"
    proof_path = ROOT / proof_rel

    def _normalize_utc(raw: str | None) -> str | None:
        if not raw:
            return None
        try:
            _parse_utc_iso8601(raw)
        except Exception:  # noqa: BLE001
            return None
        return raw

    stat_mtime_iso = _isoformat_from_timestamp(stat_mtime)
    extra_fields = dict(extra_fields or {})
    expected_field_names = {
        "path",
        "size_bytes",
        "sha256",
        "mtime_utc",
        "produced_at_utc",
        *extra_fields,
    }
    existing = _load_existing_proof(proof_path)
    existing_produced = _normalize_utc(existing.get("produced_at_utc"))
    existing_mtime = _normalize_utc(existing.get("mtime_utc"))
    existing_sha_matches = existing.get("sha256") == sha256
    try:
        existing_size_matches = int(existing.get("size_bytes", "")) == size_bytes
    except ValueError:
        existing_size_matches = False
    existing_integrity_matches = existing_sha_matches and existing_size_matches
    requested_produced = _normalize_utc(produced_at)
    requested_mtime = _normalize_utc(mtime_utc)
    isolated_timestamp = _isolated_release_timestamp()
    if isolated_timestamp is not None:
        requested_produced = isolated_timestamp
        requested_mtime = isolated_timestamp
    if not check and existing:
        existing_fields_match = (
            set(existing) == expected_field_names
            and all(existing.get(key) == value for key, value in extra_fields.items())
        )
        explicit_produced_matches = (
            isolated_timestamp is not None
            or requested_produced is None
            or existing_produced == requested_produced
        )
        chronology_matches = True
        if rel in NON_BACKDATED_PROOF_RELS:
            try:
                chronology_matches = _parse_utc_iso8601(
                    existing_produced or ""
                ) >= _parse_utc_iso8601(existing_mtime or "")
            except Exception:  # noqa: BLE001
                chronology_matches = False
        if (
            existing.get("path") == rel
            and existing.get("sha256") == sha256
            and existing_size_matches
            and existing_fields_match
            and explicit_produced_matches
            and existing_mtime is not None
            and existing_produced is not None
            and chronology_matches
        ):
            return proof_rel, existing_produced
    if (
        not check
        and existing
        and rel in NON_BACKDATED_PROOF_RELS
        and not existing_integrity_matches
    ):
        # A proof for different bytes cannot supply chronology for this capture.
        # Explicit caller timestamps and isolated-release timestamps remain valid
        # inputs; otherwise the staged/capture defaults below own the new proof.
        existing_mtime = None
        existing_produced = None
    if requested_produced and existing_mtime:
        try:
            if _parse_utc_iso8601(existing_mtime) < _parse_utc_iso8601(requested_produced):
                existing_mtime = None
        except Exception:  # noqa: BLE001
            existing_mtime = None
    produced = requested_produced or existing_produced or default_produced_at
    mtime_floor = requested_mtime or existing_mtime or stat_mtime_iso
    if rel in NON_BACKDATED_PROOF_RELS:
        try:
            if _parse_utc_iso8601(produced) < _parse_utc_iso8601(mtime_floor):
                produced = mtime_floor
        except Exception:  # noqa: BLE001
            produced = default_produced_at
    if check:
        if not _path_exists(proof_path):
            raise SystemExit(f"MISSING_PROOF:{proof_rel}")
        proof = existing
        if set(proof) != expected_field_names:
            raise SystemExit(f"PROOF_FIELDS:{proof_rel}")
        if proof.get("path") != rel:
            raise SystemExit(f"PROOF_PATH:{proof_rel}")
        if proof.get("sha256") != sha256:
            raise SystemExit(f"PROOF_SHA:{proof_rel}")
        try:
            recorded_size = int(proof.get("size_bytes", ""))
        except ValueError as exc:  # pragma: no cover - defensive
            raise SystemExit(f"PROOF_SIZE:{proof_rel}") from exc
        if recorded_size != size_bytes:
            raise SystemExit(f"PROOF_SIZE:{proof_rel}")
        for key, value in extra_fields.items():
            if proof.get(key) != value:
                raise SystemExit(f"PROOF_FIELD:{proof_rel}:{key}")

        mtime_raw = proof.get("mtime_utc")
        produced_raw = proof.get("produced_at_utc")
        if not mtime_raw or not produced_raw:
            raise SystemExit(f"PROOF_FIELDS:{proof_rel}")
        try:
            mtime_parsed = _parse_utc_iso8601(mtime_raw)
            produced_parsed = _parse_utc_iso8601(produced_raw)
        except Exception as exc:  # noqa: BLE001
            raise SystemExit(f"PROOF_MTIME:{proof_rel}") from exc
        if rel in NON_BACKDATED_PROOF_RELS and produced_parsed < mtime_parsed:
            raise SystemExit(f"PROOF_PRODUCED_BACKDATED:{proof_rel}")

        return proof_rel, produced_raw

    mtime = mtime_floor
    proof_lines = [
        f"path: {rel}",
        f"size_bytes: {size_bytes}",
        f"sha256: {sha256}",
    ]
    for key, value in extra_fields.items():
        proof_lines.append(f"{key}: {value}")
    proof_lines.extend(
        [
        f"mtime_utc: {mtime}",
        f"produced_at_utc: {produced}",
        "",
        ]
    )
    proof_text = "\n".join(proof_lines)
    if _path_exists(proof_path):
        existing_text = _read_bytes(proof_path).decode("utf-8")
        if existing_text == proof_text:
            return proof_rel, produced
    _write_if_changed(proof_path, proof_text.encode("utf-8"), check=False)
    return proof_rel, produced


_ALLOWED_INDEX_FIELDS = {
    "artifact_key",
    "crd_id",
    "discovered_physical_path",
    "epic_id",
    "record_type",
    "role",
    "schema_version",
    "tokens",
    "notes",
    "produced_at_utc",
    "sha256",
    "size_bytes",
}


def _normalize_index_entry(entry: Mapping[str, object]) -> dict[str, object]:
    key = entry.get("artifact_key") or entry.get("title")
    path = entry.get("discovered_physical_path") or entry.get("path")
    if not isinstance(key, str) or not isinstance(path, str):
        raise ValueError(f"Invalid entry: {entry!r}")
    candidate_path = Path(path)
    if candidate_path.is_absolute() or ".." in candidate_path.parts:
        raise ValueError(f"Invalid discovered_physical_path for {key}: {path!r}")

    if "audit/qa/hde-epic024/checks/" in path:
        parts = path.split("/")
        normalized_parts = []
        for part in parts:
            if part.startswith("D") and len(part) > 1 and part[1].isdigit():
                normalized_parts.append(part.lower())
            else:
                normalized_parts.append(part)
        path = "/".join(normalized_parts)

    if "epic_id" in entry and "crd_id" in entry:
        # PF12 §8.3: a record may carry epic_id or crd_id, never both.
        raise ValueError(f"Index entry carries both epic_id and crd_id: {key}")
    normalized: dict[str, object] = {
        "artifact_key": key,
        "discovered_physical_path": path,
    }

    for field in _ALLOWED_INDEX_FIELDS:
        if field in {"artifact_key", "discovered_physical_path"}:
            continue
        if field in entry:
            value = entry[field]
            if field == "tokens":
                if not isinstance(value, (list, tuple)):
                    raise ValueError(f"Invalid tokens for {key}: {value!r}")
                if not all(isinstance(token, str) and token for token in value):
                    raise ValueError(f"Invalid tokens for {key}: {value!r}")
                value = sorted(set(value))
            normalized[field] = value
    if path in HISTORICAL_BRIDGE_PRIMARY_PATHS:
        normalized["record_type"] = "historical_bridge_evidence"
        normalized["notes"] = HISTORICAL_BRIDGE_NOTES
        normalized.pop("tokens", None)
    return normalized


def _dedupe_entries(entries: Iterable[Mapping[str, object]]) -> list[dict[str, object]]:
    deduped: dict[tuple[str, str], dict[str, object]] = {}
    for entry in entries:
        normalized = _normalize_index_entry(entry)
        deduped[(normalized["artifact_key"], normalized["discovered_physical_path"])] = normalized
    return sorted(deduped.values(), key=lambda item: (item["artifact_key"], item["discovered_physical_path"]))


def _current_release_label() -> str:
    from engine.serializer import canon
    from scripts.release_id_recompute import manifest_only_problems

    manifest_path = ROOT / "catalog/manifest.json"
    # The repository's full manifest validation (canonical bytes, schema and
    # every member's bytes and size): no label names an invalid release.
    if manifest_only_problems(manifest_path):
        raise SystemExit("CURRENT_RELEASE_LABEL_MANIFEST_INVALID")
    raw = _read_bytes(manifest_path)
    try:
        manifest = json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise SystemExit("CURRENT_RELEASE_LABEL_MANIFEST_INVALID") from exc
    version = manifest.get("version") if isinstance(manifest, dict) else None
    if (
        not isinstance(version, str)
        or not re.fullmatch(r"[^\s,;]+", version)
        or canon.sercanon(manifest, sort_keys=True) != raw
    ):
        raise SystemExit("CURRENT_RELEASE_LABEL_MANIFEST_INVALID")
    return f"current-release capture: release {version}, release_id {_sha256_bytes(raw)}"


def _strip_current_release_label(entry: object) -> object:
    if not isinstance(entry, dict) or not isinstance(entry.get("notes"), str):
        return entry
    notes = _CURRENT_RELEASE_LABEL_RE.sub("", entry["notes"])
    if notes == entry["notes"]:
        return entry
    stripped = dict(entry)
    if notes:
        stripped["notes"] = notes
    else:
        del stripped["notes"]
    return stripped


def _retained_release_labels(entries: Iterable[object]) -> dict[str, set[str]]:
    labels: dict[str, set[str]] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        path, notes = entry.get("discovered_physical_path"), entry.get("notes")
        if path in CURRENT_RELEASE_CAPTURE_PATHS and isinstance(notes, str):
            match = _CURRENT_RELEASE_LABEL_RE.search(notes)
            if match:
                labels.setdefault(path, set()).add(match["label"])
    return labels


def _recorded_capture_digests() -> dict[str, set[str]]:
    """Return the sha256 the Mirror recorded per capture at the last updater run."""
    if not _path_exists(MIRROR_PATH):
        return {}
    try:
        rows = [json.loads(line) for line in _read_bytes(MIRROR_PATH).decode("utf-8").splitlines() if line]
    except (UnicodeError, json.JSONDecodeError):
        # No readable record means no regeneration evidence: labels are kept.
        return {}
    digests: dict[str, set[str]] = {}
    for row in rows:
        if (
            isinstance(row, dict)
            and row.get("discovered_physical_path") in CURRENT_RELEASE_CAPTURE_PATHS
            and isinstance(row.get("sha256"), str)
        ):
            digests.setdefault(row["discovered_physical_path"], set()).add(row["sha256"])
    return digests


def _current_release_labels(retained: Mapping[str, set[str]]) -> dict[str, str]:
    """Label each capture with the release that produced it (HDE-CRD-0002 IF-7).

    A capture takes the admitted release's label when it has no label yet
    (initial adoption) or when its bytes differ from those the Mirror last
    recorded, i.e. its owner regenerated it. Otherwise it keeps its label, so
    a manifest cut before the owners rerun publishes no new-release claim.
    """
    current = _current_release_label()
    recorded: dict[str, set[str]] | None = None
    labels: dict[str, str] = {}
    for path in sorted(CURRENT_RELEASE_CAPTURE_PATHS):
        prior = retained.get(path, set())
        if len(prior) > 1:
            raise ValueError(f"CURRENT_RELEASE_LABEL_INCOHERENT:{path}")
        if not prior or prior == {current}:
            labels[path] = current
            continue
        if recorded is None:
            recorded = _recorded_capture_digests()
        capture = ROOT / path
        regenerated = (
            path in recorded
            and _path_exists(capture)
            and _sha256_bytes(_read_bytes(capture)) not in recorded[path]
        )
        labels[path] = current if regenerated else next(iter(prior))
    return labels


def _apply_current_release_label(
    entries: Sequence[dict[str, object]],
    labels: Mapping[str, str],
) -> list[dict[str, object]]:
    labeled = []
    for entry in entries:
        entry = dict(entry)
        label = labels.get(entry["discovered_physical_path"])
        if label is not None:
            notes = entry.get("notes")
            entry["notes"] = f"{notes}; {label}" if notes else label
        labeled.append(entry)
    return labeled


def _crd_qa_entry(crd_id: str, check_id: str | None = None) -> dict[str, object]:
    root_rel, key_prefix = ADMITTED_CRD_QA[crd_id]
    if check_id is None:
        suffix, path, role = "qa_step_logs_manifest", "qa_step_logs_manifest.json", "snapshot"
    else:
        qa_harness.validate_check_id(check_id)
        suffix, path, role = f"checks.{check_id}.primary.log", f"checks/{check_id}/primary.log", "log"
    return {
        "artifact_key": f"{key_prefix}.{suffix}",
        "discovered_physical_path": f"{root_rel}/{path}",
        "role": role,
    }


def _load_crd_qa_entries(
    retained: Sequence[Mapping[str, object]],
) -> tuple[list[Mapping[str, object]], list[dict[str, object]]]:
    """Reconcile only selected current CRD rows, before generic deduplication."""
    unrelated: list[Mapping[str, object]] = []
    selected: dict[str, list[Mapping[str, object]]] = {crd_id: [] for crd_id in ADMITTED_CRD_QA}
    seen_keys: set[str] = set()
    seen_paths: set[str] = set()
    for entry in retained:
        # Recognize the generic normalizer's legacy aliases too, so they cannot
        # bypass this boundary and collide with the generated current rows.
        key = entry.get("artifact_key") or entry.get("title")
        path = entry.get("discovered_physical_path") or entry.get("path")
        normalized_path = os.path.normpath(path) if isinstance(path, str) else ""
        claims = {
            crd_id
            for crd_id, (root_rel, key_prefix) in ADMITTED_CRD_QA.items()
            if (isinstance(key, str) and (key == key_prefix or key.startswith(key_prefix + ".")))
            or normalized_path == root_rel
            or normalized_path.startswith(root_rel + "/")
        }
        if not claims:
            unrelated.append(entry)
            continue
        if len(claims) != 1:
            raise ValueError("CRD index row has foreign or contradictory key/path/metadata")
        crd_id, = claims
        root_rel = ADMITTED_CRD_QA[crd_id][0]
        expected = _crd_qa_entry(crd_id)
        if path != expected["discovered_physical_path"]:
            parts = path.split("/") if isinstance(path, str) else []
            family = "/".join(parts[:4])
            if (
                len(parts) != 6
                or family not in {f"{root_rel}/checks", f"{root_rel}/close"}
                or parts[-1] != "primary.log"
            ):
                raise ValueError("CRD index key/path relationship is malformed")
            if family == f"{root_rel}/close":
                expected = _crd_close_run_entry(crd_id, parts[-2])
            else:
                expected = _crd_qa_entry(crd_id, parts[-2])
        if dict(entry) != expected:
            raise ValueError("CRD index row has foreign or contradictory key/path/metadata")
        if key in seen_keys or path in seen_paths:
            raise ValueError("duplicate CRD index identity or path")
        seen_keys.add(key)
        seen_paths.add(path)
        selected[crd_id].append(entry)

    current: list[dict[str, object]] = []
    for crd_id in sorted(ADMITTED_CRD_QA):
        config = qa_harness.HarnessConfig(crd_id=crd_id, repo_root=ROOT)
        if not config.qa_root.exists() and not selected[crd_id]:
            continue
        checks = qa_harness.validate_crd_check_family(config)
        current.extend([_crd_qa_entry(crd_id), *(_crd_qa_entry(crd_id, check_id) for check_id in sorted(checks))])
        current.extend(_crd_close_run_entry(crd_id, check_id) for check_id in _crd_close_run_check_ids(config))
    return unrelated, current


# HDE-CRD-0002 IF-4: the post-verdict close-run family of an admitted CRD,
# audit/qa/<crd-id>/close/<check_id>/primary.log, admitted by the S21 ADR. Its
# members are the primaries on disk; it never enters qa_step_logs_manifest.json.
def _crd_close_run_entry(crd_id: str, check_id: str) -> dict[str, object]:
    root_rel, key_prefix = ADMITTED_CRD_QA[crd_id]
    qa_harness.validate_check_id(check_id)
    return {
        "artifact_key": f"{key_prefix}.close.{check_id}.primary.log",
        "discovered_physical_path": f"{root_rel}/close/{check_id}/primary.log",
        "role": "log",
    }


def _crd_close_run_check_ids(config: qa_harness.HarnessConfig) -> list[str]:
    """Validate and list the close-run family; any other member is refused."""
    close_root = config.qa_root / "close"
    qa_harness._validate_crd_path(config, close_root, directory=True)
    if close_root.is_symlink():
        raise ValueError("CRD close-run root is aliased")
    if not close_root.exists():
        return []
    check_ids: list[str] = []
    for name in sorted(os.listdir(close_root)):
        member = close_root / name
        if member.is_symlink() or not member.is_dir():
            raise ValueError(f"CRD close-run family has an unexpected member: {name}")
        check_id = qa_harness.validate_check_id(name)
        if set(os.listdir(member)) - {"primary.log", "primary.log.path_proof.txt"}:
            raise ValueError(f"CRD close-run family has an unexpected member: {name}")
        primary = member / "primary.log"
        snapshot = qa_harness._crd_file_snapshot(config, primary)
        qa_harness._parse_crd_primary(config, check_id, snapshot.payload, family="close")
        check_ids.append(check_id)
    if not check_ids:
        raise ValueError("CRD close-run root exists without a primary")
    return check_ids


def _crd_close_pack_entries(
    retained: Sequence[Mapping[str, object]],
) -> tuple[list[Mapping[str, object]], list[dict[str, object]]]:
    """Absent-tolerant CRD close-pack rows (review v1.1 note M1).

    Neither file present: no rows. Both present: one row each. One present,
    or a row whose file is absent: refused.
    """
    expected: dict[str, dict[str, object]] = {}
    pairs: list[tuple[str, tuple[str, str]]] = []
    for crd_id in sorted(ADMITTED_CRD_QA):
        key = crd_id.lower().replace("-", "_")
        report = f"audit/{crd_id}_close_report.md"
        manifest = f"audit/{crd_id}_MANIFEST.json"
        for suffix, rel in (("close_report", report), ("manifest", manifest)):
            expected[rel] = {
                "artifact_key": f"{key}.{suffix}",
                "crd_id": crd_id,
                "discovered_physical_path": rel,
            }
        pairs.append((crd_id, (report, manifest)))
    keys = {str(row["artifact_key"]) for row in expected.values()}
    unrelated: list[Mapping[str, object]] = []
    indexed: set[str] = set()
    for entry in retained:
        key = entry.get("artifact_key") or entry.get("title")
        path = entry.get("discovered_physical_path") or entry.get("path")
        normalized_path = os.path.normpath(path) if isinstance(path, str) else ""
        if key not in keys and normalized_path not in expected:
            unrelated.append(entry)
            continue
        if normalized_path not in expected or dict(entry) != expected[normalized_path]:
            raise ValueError("CRD_CLOSE_PACK_REGISTRATION_COLLISION")
        indexed.add(normalized_path)
    current: list[dict[str, object]] = []
    for crd_id, pair in pairs:
        present = {rel for rel in pair if _path_exists(ROOT / rel)}
        if present and present != set(pair):
            raise ValueError(f"CRD_CLOSE_PACK_INCOMPLETE:{crd_id}")
        if indexed & set(pair) - present:
            raise ValueError(f"CRD_CLOSE_PACK_INDEXED_BUT_ABSENT:{crd_id}")
        current.extend(expected[rel] for rel in pair if rel in present)
    return unrelated, current


# HDE-EPIC043 WU-PR-06 (HDE-COAG003.5; Specification delta 01, D14): the WU-OPS-01
# post-deploy smoke capture, registered before it exists. The names are those that
# scripts/ops/post_deploy_smoke.py writes; the subpath is the one the Ops Task Record
# assigns (PR Instruction section 5). The three A7 success-route proofs are not
# captured under C-16, so they are not in the family.
HDE_EPIC043_SMOKE_ROOT = "audit/ops/hde-epic043/wu-ops-01/smoke"
HDE_EPIC043_SMOKE_FILES = (
    "body_get.json",
    "body_get.sha256",
    "cond_if_modified_since_headers.txt",
    "cond_if_none_match_headers.txt",
    "db_posture_spot_check.json",
    "env_pins.txt",
    "headers_get.txt",
    "headers_head.txt",
    "provenance_note.md",
    "reader_refusal_get.txt",
    "retained_path_manifest.json",
    "success_writers_errors.txt",
)
HDE_EPIC043_SMOKE_NOTES = (
    "WU-OPS-01 post-deploy smoke capture (HDE-COAG003.5), indexed read-only; the three A7 "
    "success-route proofs are not captured under C-16; no QA, acceptance-token, PF09, "
    "deployment or closeout claim"
)


def _hde_epic043_smoke_row(name: str) -> dict[str, object]:
    return {
        "artifact_key": "hde_epic043.wu_ops_01.smoke." + name.replace(".", "_"),
        "discovered_physical_path": f"{HDE_EPIC043_SMOKE_ROOT}/{name}",
        "epic_id": "HDE-EPIC043",
        "notes": HDE_EPIC043_SMOKE_NOTES,
        "record_type": "hde_epic043_post_deploy_smoke_capture",
        "schema_version": "1.0",
    }


def _hde_epic043_smoke_entries(
    retained: Sequence[Mapping[str, object]],
) -> tuple[list[Mapping[str, object]], list[dict[str, object]]]:
    """Absent-tolerant HDE-EPIC043 smoke-capture rows (WU-PR-06).

    No capture directory: no rows. All twelve files: one row each. A partial set,
    a row whose file is absent, an unexpected or aliased member, or a row that
    differs from its registration: refused.
    """
    expected = {
        f"{HDE_EPIC043_SMOKE_ROOT}/{name}": _hde_epic043_smoke_row(name)
        for name in HDE_EPIC043_SMOKE_FILES
    }
    keys = {str(row["artifact_key"]) for row in expected.values()}
    unrelated: list[Mapping[str, object]] = []
    indexed: set[str] = set()
    for entry in retained:
        key = entry.get("artifact_key") or entry.get("title")
        path = entry.get("discovered_physical_path") or entry.get("path")
        normalized_path = os.path.normpath(path) if isinstance(path, str) else ""
        if key not in keys and normalized_path not in expected:
            unrelated.append(entry)
            continue
        if normalized_path not in expected or dict(entry) != expected[normalized_path]:
            raise ValueError("HDE_EPIC043_SMOKE_REGISTRATION_COLLISION")
        indexed.add(normalized_path)

    root = ROOT / HDE_EPIC043_SMOKE_ROOT
    parts = Path(HDE_EPIC043_SMOKE_ROOT).parts
    for depth in range(2, len(parts) + 1):
        directory = ROOT.joinpath(*parts[:depth])
        if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
            raise ValueError("HDE_EPIC043_SMOKE_ALIASED")
    if root.is_dir():
        allowed = set(HDE_EPIC043_SMOKE_FILES) | {
            f"{name}.path_proof.txt" for name in HDE_EPIC043_SMOKE_FILES
        }
        for member in sorted(os.listdir(root)):
            path = root / member
            if path.is_symlink():
                raise ValueError("HDE_EPIC043_SMOKE_ALIASED")
            if member not in allowed or not path.is_file():
                raise ValueError(f"HDE_EPIC043_SMOKE_UNEXPECTED_MEMBER:{member}")
    present = {rel for rel in expected if _path_exists(ROOT / rel)}
    if present and present != set(expected):
        raise ValueError("HDE_EPIC043_SMOKE_INCOMPLETE")
    if indexed - present:
        raise ValueError("HDE_EPIC043_SMOKE_INDEXED_BUT_ABSENT")
    return unrelated, [expected[rel] for rel in sorted(present)]


def _epic_close_pack_pair(epic_id: str) -> tuple[str, str]:
    number = epic_id.removeprefix("HDE-EPIC")
    return f"audit/EPIC-{number}_close_report.md", f"audit/EPIC-{number}_MANIFEST.json"


def _epic_acceptance_map_pair(epic_id: str) -> tuple[str, str]:
    """The writer's epic acceptance map and viability log (HDE-EPIC042 CL-05, B-1)."""
    number = epic_id.removeprefix("HDE-EPIC")
    return (
        f"docs/acceptance_map_epic{number}.json",
        f"audit/qa/hde-epic{number}/acceptance_map_viability.log",
    )


def _epic_close_run_entry(epic_id: str, check_id: str) -> dict[str, object]:
    root_rel, key_prefix = epic_close_admission(epic_id)
    qa_harness.validate_check_id(check_id)
    return {
        "artifact_key": f"{key_prefix}.close.{check_id}.primary.log",
        "discovered_physical_path": f"{root_rel}/close/{check_id}/primary.log",
        "epic_id": epic_id,
        "role": "log",
    }


def _parse_epic_close_primary(epic_id: str, check_id: str, payload: bytes) -> dict[str, object]:
    """Hold an Epic close-run primary to the CRD close-run primary's contract."""
    text = qa_harness._crd_text(payload)
    header = qa_harness._parse_primary_header(text, allow_legacy_check_id=False)
    if text.split("\n", 1)[0] != json.dumps(header, sort_keys=True, separators=(",", ":")):
        raise ValueError("Epic close-run primary header must be compact sorted JSON")
    if header["check_id"] != check_id:
        raise ValueError("Epic close-run primary identity disagrees with its path")
    if header.get("schema_version") != "pf27.step_log_header.v2":
        raise ValueError("Epic close-run primary must use the PF27 v2 step-log header")
    own = _epic_close_run_entry(epic_id, check_id)["discovered_physical_path"]
    evidence = header.get("evidence_artifacts")
    if not isinstance(evidence, list) or own not in evidence:
        raise ValueError("PF27 v2 evidence_artifacts omit the canonical own primary log")
    if header["status"] == qa_harness.Status.PARKED.value and header["command"]:
        raise ValueError("Epic close-run PARKED cannot describe executed commands")
    if header["status"] == qa_harness.Status.FAIL_BEHAVIOR.value and not header["command"]:
        raise ValueError("Epic close-run FAIL_BEHAVIOR requires exercised behavior")
    return header


def _epic_close_run_check_ids(epic_id: str) -> list[str]:
    """Validate and list an admitted Epic's close-run family; any other member is refused."""
    root_rel = epic_close_admission(epic_id)[0]
    qa_root = ROOT / root_rel
    close_root = qa_root / "close"
    for directory in (qa_root, close_root):
        if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
            raise ValueError("Epic close-run root is aliased or not a directory")
    if not close_root.exists():
        return []
    check_ids: list[str] = []
    for name in sorted(os.listdir(close_root)):
        member = close_root / name
        if member.is_symlink() or not member.is_dir():
            raise ValueError(f"Epic close-run family has an unexpected member: {name}")
        check_id = qa_harness.validate_check_id(name)
        if set(os.listdir(member)) - {"primary.log", "primary.log.path_proof.txt"}:
            raise ValueError(f"Epic close-run family has an unexpected member: {name}")
        primary = member / "primary.log"
        if primary.is_symlink() or not primary.is_file():
            raise ValueError(f"Epic close-run family has an unexpected member: {name}")
        _parse_epic_close_primary(epic_id, check_id, _read_bytes(primary))
        check_ids.append(check_id)
    if not check_ids:
        raise ValueError("Epic close-run root exists without a primary")
    return check_ids


def _epic_close_entries(
    retained: Sequence[Mapping[str, object]],
) -> tuple[list[Mapping[str, object]], list[dict[str, object]]]:
    """Admitted Epics' close-pack rows (absent-tolerant) and close-run rows.

    Close pack: neither file present, no rows; both present, one row each; one
    present, or a row whose file is absent, refused. The writer's acceptance map
    and viability log are a second pair with the same absent-tolerant rule
    (HDE-EPIC042 CL-05, B-1). Close run: the rows are the validated primaries on
    disk; a retained row of another shape is refused.
    """
    pack: dict[str, dict[str, object]] = {}
    pairs: list[tuple[str, tuple[str, str], str]] = []
    admitted = admitted_epic_close()
    for epic_id in sorted(admitted):
        key = "epic" + epic_id.removeprefix("HDE-EPIC")
        report, manifest = _epic_close_pack_pair(epic_id)
        for suffix, rel in (("close_report", report), ("manifest", manifest)):
            pack[rel] = {
                "artifact_key": f"{key}.{suffix}",
                "discovered_physical_path": rel,
                "epic_id": epic_id,
            }
        pairs.append((epic_id, (report, manifest), "PACK"))
        acceptance_map, viability = _epic_acceptance_map_pair(epic_id)
        for suffix, rel in (("acceptance_map", acceptance_map), ("acceptance_map_viability", viability)):
            pack[rel] = {
                "artifact_key": f"{key}.{suffix}",
                "discovered_physical_path": rel,
                "epic_id": epic_id,
            }
        pairs.append((epic_id, (acceptance_map, viability), "ACCEPTANCE_MAP"))
    pack_keys = {str(row["artifact_key"]) for row in pack.values()}
    unrelated: list[Mapping[str, object]] = []
    indexed: set[str] = set()
    for entry in retained:
        key = entry.get("artifact_key") or entry.get("title")
        path = entry.get("discovered_physical_path") or entry.get("path")
        normalized_path = os.path.normpath(path) if isinstance(path, str) else ""
        run_claims = {
            epic_id
            for epic_id, (root_rel, key_prefix) in admitted.items()
            if (isinstance(key, str) and key.startswith(f"{key_prefix}.close."))
            or normalized_path.startswith(f"{root_rel}/close/")
        }
        if run_claims:
            parts = path.split("/") if isinstance(path, str) else []
            epic_id, = run_claims
            root_rel = admitted[epic_id][0]
            if (
                len(parts) != 6
                or "/".join(parts[:4]) != f"{root_rel}/close"
                or parts[-1] != "primary.log"
                or dict(entry) != _epic_close_run_entry(epic_id, parts[-2])
            ):
                raise ValueError("EPIC_CLOSE_RUN_REGISTRATION_COLLISION")
            continue
        if key not in pack_keys and normalized_path not in pack:
            unrelated.append(entry)
            continue
        if normalized_path not in pack or dict(entry) != pack[normalized_path]:
            raise ValueError("EPIC_CLOSE_PACK_REGISTRATION_COLLISION")
        indexed.add(normalized_path)
    current: list[dict[str, object]] = []
    for epic_id, pair, kind in pairs:
        present = {rel for rel in pair if _path_exists(ROOT / rel)}
        if present and present != set(pair):
            raise ValueError(f"EPIC_CLOSE_{kind}_INCOMPLETE:{epic_id}")
        if indexed & set(pair) - present:
            raise ValueError(f"EPIC_CLOSE_{kind}_INDEXED_BUT_ABSENT:{epic_id}")
        current.extend(pack[rel] for rel in pair if rel in present)
        if kind == "PACK":
            current.extend(
                _epic_close_run_entry(epic_id, check_id)
                for check_id in _epic_close_run_check_ids(epic_id)
            )
    return unrelated, current


# The two catalog reports are already required by PF12 §8.1. Their presence
# admits this exact pair; no directory discovery or new evidence family exists.
CATALOG_VALIDATION_ENTRIES: tuple[dict[str, object], ...] = tuple(
    {
        "artifact_key": f"catalog.{name}",
        "discovered_physical_path": f"artifacts/catalog/{filename}.log",
        "record_type": "catalog_validation",
        "role": "report",
        "schema_version": "1.0",
        "epic_id": "HDE-EPIC040",
    }
    for name, filename in (
        ("catalog_schema_validation", "catalog_schema_validation"),
        ("domain_closure_report", "domain_closure_report"),
    )
)


def _catalog_validation_entries(
    retained: Sequence[Mapping[str, object]],
) -> list[dict[str, object]]:
    """Refuse catalog-log identity collisions before the generic deduplicator."""
    expected = {str(row["artifact_key"]): row for row in CATALOG_VALIDATION_ENTRIES}
    paths = {str(row["discovered_physical_path"]) for row in CATALOG_VALIDATION_ENTRIES}
    selected: set[str] = set()
    for row in retained:
        key = row.get("artifact_key") or row.get("title")
        path = row.get("discovered_physical_path") or row.get("path")
        normalized_path = os.path.normpath(path) if isinstance(path, str) else ""
        if key not in expected and normalized_path not in paths:
            continue
        if key not in expected or _strip_current_release_label(dict(row)) != expected[key]:
            raise ValueError("CONFIG_CATALOG_REGISTRATION_COLLISION")
        if key in selected:
            raise ValueError("CONFIG_CATALOG_DUPLICATE_REGISTRATION")
        selected.add(key)
    present = {path for path in paths if _path_exists(ROOT / path)}
    if not present and not selected:
        # A complete historical graph has no newly produced catalog reports.
        # First generation creates both reports before companion convergence.
        return []
    if present != paths or (selected and selected != set(expected)):
        raise ValueError("CONFIG_CATALOG_INCOMPLETE_FAMILY")
    for path in paths:
        _assert_unaliased_write_path(ROOT / path)
        if not _read_bytes(ROOT / path):
            raise ValueError(f"CONFIG_CATALOG_EMPTY_REPORT:{path}")
    return [dict(row) for row in CATALOG_VALIDATION_ENTRIES]


def _load_human_index() -> list[dict[str, object]]:
    payload = qa_harness._loads_json_strict(_read_bytes(HUMAN_INDEX).decode("utf-8"))
    release_labels = _retained_release_labels(payload)
    payload = [_strip_current_release_label(entry) for entry in payload]
    catalog_entries = _catalog_validation_entries(payload)
    payload, crd_entries = _load_crd_qa_entries(payload)
    payload, crd_close_pack_entries = _crd_close_pack_entries(payload)
    payload, epic_close_entries = _epic_close_entries(payload)
    payload, hde_epic043_smoke_entries = _hde_epic043_smoke_entries(payload)
    payload = [
        entry
        for entry in payload
        if (
            entry.get("artifact_key"),
            entry.get("discovered_physical_path"),
        )
        not in MUTABLE_RELEASE_SOURCE_INDEX_KEYS
        and (entry.get("artifact_key"), entry.get("discovered_physical_path"))
        not in EPIC021_SUPERSEDED_INDEX_KEYS
        and (entry.get("artifact_key"), entry.get("discovered_physical_path"))
        not in EPIC031_PR02_SUPERSEDED_INDEX_KEYS
        and (entry.get("artifact_key"), entry.get("discovered_physical_path"))
        not in EPIC032_PR03_SUPERSEDED_INDEX_KEYS
        and (entry.get("artifact_key"), entry.get("discovered_physical_path"))
        not in EPIC034_PR01_SUPERSEDED_INDEX_KEYS
        and (entry.get("artifact_key"), entry.get("discovered_physical_path"))
        not in EPIC034_PR02_SUPERSEDED_INDEX_KEYS
        and (entry.get("artifact_key"), entry.get("discovered_physical_path"))
        not in EPIC034_PR03_SUPERSEDED_INDEX_KEYS
        and (entry.get("artifact_key"), entry.get("discovered_physical_path"))
        not in EPIC034_PR04_SUPERSEDED_INDEX_KEYS
        and (entry.get("artifact_key"), entry.get("discovered_physical_path"))
        not in EPIC034_PR06_SUPERSEDED_INDEX_KEYS
        and (entry.get("artifact_key"), entry.get("discovered_physical_path"))
        not in EPIC037_PR05_SUPERSEDED_INDEX_KEYS
        and (entry.get("artifact_key"), entry.get("discovered_physical_path"))
        not in EPIC038_PR02_SUPERSEDED_INDEX_KEYS
        and (entry.get("artifact_key"), entry.get("discovered_physical_path"))
        not in EPIC038_PR04_SUPERSEDED_INDEX_KEYS
        and (entry.get("artifact_key"), entry.get("discovered_physical_path"))
        not in EPIC038_PR06_SUPERSEDED_INDEX_KEYS
    ]
    return _apply_current_release_label(_dedupe_entries(
        [
            *payload,
            *crd_entries,
            *crd_close_pack_entries,
            *epic_close_entries,
            *hde_epic043_smoke_entries,
            *catalog_entries,
            *BASELINE_ENTRIES,
            *EPIC021_PRIMARY_ARTIFACTS,
            *EPIC022_PRIMARY_ARTIFACTS,
            *EPIC024_PRIMARY_ARTIFACTS,
            *EPIC027_PRIMARY_ARTIFACTS,
            *EPIC028_PRIMARY_ARTIFACTS,
            *EPIC029_PRIMARY_ARTIFACTS,
            *EPIC030_PR02_PRIMARY_ARTIFACTS,
            *EPIC031_PR01_PRIMARY_ARTIFACTS,
            *EPIC031_PR02_PRIMARY_ARTIFACTS,
            *EPIC031_PR03_PRIMARY_ARTIFACTS,
            *EPIC030_PR03_PRIMARY_ARTIFACTS,
            *EPIC030_PR04_PRIMARY_ARTIFACTS,
            *EPIC030_PR05_PRIMARY_ARTIFACTS,
            *EPIC032_PR01_PRIMARY_ARTIFACTS,
            *EPIC032_PR02_PRIMARY_ARTIFACTS,
            *EPIC032_PR03_PRIMARY_ARTIFACTS,
            *EPIC032_PR04_PRIMARY_ARTIFACTS,
            *RUNTIME_PRIMARY_ARTIFACTS,
            *_load_epic033_entries(),
            *_load_epic034_pr01_entries(),
            *_load_epic034_pr02_entries(),
            *_load_epic034_pr03_entries(),
            *_load_epic034_pr04_entries(),
            *_load_epic034_pr05_entries(),
            *_load_epic034_pr06_entries(),
            *_load_epic035_pr01_entries(),
            *_load_epic035_pr02_entries(),
            *_load_epic035_pr03_entries(),
            *_load_epic036_pr01_entries(),
            *_load_epic036_pr02_entries(),
            *_load_epic037_pr01_entries(),
            *_load_epic037_pr02_entries(),
            *_load_epic037_pr03_entries(),
            *_load_epic037_pr04_entries(),
            *_load_epic037_ops01_entries(),
            *_load_epic037_pr05_entries(),
            *EPIC038_PR01_PRIMARY_ARTIFACTS,
            *EPIC038_PR02_PRIMARY_ARTIFACTS,
            *_load_epic038_pr03_entries(),
            *EPIC038_PR04_PRIMARY_ARTIFACTS,
            *EPIC038_PR05_PRIMARY_ARTIFACTS,
            *EPIC038_PR06_PRIMARY_ARTIFACTS,
            *EPIC039_PR01_PRIMARY_ARTIFACTS,
            *EPIC039_QA_PRIMARY_ARTIFACTS,
            *EPIC040_QA_PRIMARY_ARTIFACTS,
            *EPIC041_QA_PRIMARY_ARTIFACTS,
            *EPIC042_PR01_PRIMARY_ARTIFACTS,
            *EPIC042_PR04_PRIMARY_ARTIFACTS,
            *EPIC042_QA_PRIMARY_ARTIFACTS,
            *EPIC043_PR10_PRIMARY_ARTIFACTS,
            *EPIC043_PR11_PRIMARY_ARTIFACTS,
            *EPIC043_PR12_PRIMARY_ARTIFACTS,
            *EPIC043_PR13_PRIMARY_ARTIFACTS,
            *EPIC043_PR14_PRIMARY_ARTIFACTS,
            *EPIC043_QA_PRIMARY_ARTIFACTS,
            *A7_PRIMARY_ARTIFACTS,
            *COMPAT_PRIMARY_ARTIFACTS,
            *CLI_CONFORMANCE_ARTIFACTS,
            *CONJUNCTION_WRITER_ARTIFACTS,
        ]
    ), _current_release_labels(release_labels))


def _render_human_index(entries: Iterable[Mapping[str, object]]) -> bytes:
    normalized = _dedupe_entries(entries)
    return (json.dumps(normalized, separators=(",", ":"), sort_keys=True) + "\n").encode("utf-8")


def _role_for(entry: Mapping[str, str], roles: Mapping[tuple[str, str], str]) -> str:
    declared_role = entry.get("role")
    if isinstance(declared_role, str) and declared_role:
        return declared_role
    key = (entry["artifact_key"], entry["discovered_physical_path"])
    if key in roles:
        return roles[key]
    path = entry["discovered_physical_path"]
    if "/proofs/" in path or path.endswith(".proof.txt"):
        return "proof"
    if path.endswith(".log"):
        return "log"
    if "/audit/" in path:
        return "audit"
    return "snapshot"


def _load_epic020_tokens(epic_id: str) -> set[str]:
    if epic_id != "HDE-EPIC020":
        return set()
    if not EPIC020_ACCEPTANCE_MAP.exists():
        raise SystemExit("MISSING:docs/acceptance_map_epic020.json")
    data = json.loads(EPIC020_ACCEPTANCE_MAP.read_text(encoding="utf-8"))
    if data.get("epic_id") != epic_id:
        raise SystemExit(f"EPIC_MISMATCH:{EPIC020_ACCEPTANCE_MAP}")
    tokens = set(data.get("token_status", {}))
    if not tokens:
        raise SystemExit("CANON_GAP:EPIC020_TOKENS")
    return tokens


def _load_epic020_bundle_entries(epic_id: str, allowed_tokens: Sequence[str]) -> list[dict[str, object]]:
    manifests = sorted(EPIC020_BUNDLE_DIR.glob("*.manifest.json"))
    if not manifests:
        raise SystemExit("MISSING_EPIC020_BUNDLES")

    allowed = set(allowed_tokens)
    if not allowed:
        raise SystemExit("CANON_GAP:EPIC020_TOKENS")

    entries: list[dict[str, object]] = []
    for manifest_path in manifests:
        manifest_rel = manifest_path.relative_to(ROOT).as_posix()
        manifest_payload = json.loads(manifest_path.read_text(encoding="utf-8"))
        bundle_key = manifest_payload.get("artifact_key")
        bundle_path_rel = manifest_payload.get("bundle_path")
        produced_at = manifest_payload.get("produced_at_utc")
        schema_version = manifest_payload.get("schema_version", "1.0")

        if not bundle_key or not bundle_path_rel:
            raise SystemExit(f"INVALID_MANIFEST:{manifest_rel}")
        if produced_at is None:
            raise SystemExit(f"MISSING_PRODUCED_AT:{manifest_rel}")
        if bundle_key not in allowed:
            raise SystemExit(f"CANON_GAP:{bundle_key}")

        bundle_path = ROOT / bundle_path_rel
        if not bundle_path.exists():
            raise SystemExit(f"MISSING_BUNDLE:{bundle_path_rel}")

        bundle_sha = _sha256_path(bundle_path)
        bundle_size = bundle_path.stat().st_size
        manifest_sha = _sha256_path(manifest_path)
        manifest_size = manifest_path.stat().st_size

        notes = f"EPIC020 Candidate 1 bundle for {bundle_key}"
        tokens = [bundle_key]

        entries.append(
            {
                "artifact_key": bundle_key,
                "discovered_physical_path": bundle_path_rel,
                "epic_id": epic_id,
                "record_type": "epic020_bundle",
                "schema_version": schema_version,
                "produced_at_utc": produced_at,
                "sha256": bundle_sha,
                "size_bytes": bundle_size,
                "tokens": tokens,
                "notes": notes,
            }
        )

        entries.append(
            {
                "artifact_key": bundle_key,
                "discovered_physical_path": manifest_rel,
                "epic_id": epic_id,
                "record_type": "epic020_bundle_manifest",
                "schema_version": schema_version,
                "produced_at_utc": produced_at,
                "sha256": manifest_sha,
                "size_bytes": manifest_size,
                "tokens": tokens,
                "notes": f"EPIC020 Candidate 1 manifest for {bundle_key}",
            }
        )

    return _dedupe_entries(entries)


def _render_mirror(
    entries: Iterable[Mapping[str, str]], *, produced_default: str, check: bool
) -> tuple[bytes, dict[str, object]]:
    """Render the machine mirror with a deterministic self-record.

    The self-record is derived only from the rendered body; it does not depend on
    any on-disk mirror or path-proof state so that a write pass followed by
    `--check` is idempotent when artifacts are unchanged.
    """

    raise_on_duplicate: set[tuple[str, str]] = set()
    records: list[dict[str, object]] = []
    roles = _load_mirror_roles()

    for entry in entries:
        path = entry["discovered_physical_path"]
        rel_path = ROOT / path
        key = (entry["artifact_key"], path)
        if key in raise_on_duplicate:
            raise SystemExit(f"DUPLICATE_MIRROR_KEY:{key}")
        raise_on_duplicate.add(key)

        record: dict[str, object] = dict(entry)
        record.setdefault("artifact_key", entry["artifact_key"])
        record.setdefault("discovered_physical_path", path)
        record.setdefault("produced_at_utc", None)
        record.setdefault("proof_anchor", f"{path}.path_proof.txt")
        record.setdefault("role", _role_for(entry, roles))
        record.setdefault("sha256", None)
        record.setdefault("size_bytes", None)

        if rel_path == MIRROR_PATH:
            record["role"] = "self_record"
            records.append(record)
            continue

        sha = _sha256_bytes(_read_bytes(rel_path))
        proof_anchor, produced_at = _write_path_proof(
            path,
            sha256=sha,
            size_bytes=_size_bytes(rel_path),
            mtime_utc=None,
            produced_at=str(entry.get("produced_at_utc")) if entry.get("produced_at_utc") else None,
            default_produced_at=produced_default,
            check=check,
            stat_mtime=_proof_mtime(
                rel_path, default_produced_at=produced_default
            ),
        )
        record.update({
            "sha256": sha,
            "size_bytes": _size_bytes(rel_path),
            "produced_at_utc": produced_at,
            "proof_anchor": proof_anchor,
        })
        records.append(record)

    records.sort(key=lambda rec: (rec["artifact_key"], rec["discovered_physical_path"]))

    try:
        mirror_key = next(
            i
            for i, rec in enumerate(records)
            if rec["artifact_key"] == "index.machine_mirror"
            and rec["discovered_physical_path"] == MIRROR_REL
        )
    except StopIteration as exc:  # pragma: no cover - defensive
        raise SystemExit("MISSING_SELF_RECORD") from exc

    rendered_lines = [json.dumps(rec, separators=(",", ":"), sort_keys=True) for rec in records]
    body_lines = [line for i, line in enumerate(rendered_lines) if i != mirror_key]
    body_text = "\n".join(body_lines) + ("\n" if body_lines else "")

    mirror_rec = records[mirror_key]
    mirror_rec["produced_at_utc"] = produced_default
    mirror_rec["sha256"] = _sha256_bytes(body_text.encode("utf-8"))

    while True:
        rendered_lines = [json.dumps(rec, separators=(",", ":"), sort_keys=True) for rec in records]
        text = "\n".join(rendered_lines) + "\n"
        size = len(text.encode("utf-8"))
        if size == mirror_rec.get("size_bytes"):
            break
        mirror_rec["size_bytes"] = size

    return ("\n".join(rendered_lines) + "\n").encode("utf-8"), mirror_rec


def _render_orientation(
    entries: Iterable[Mapping[str, object]],
) -> bytes:
    """Render the orientation summary from the final ordered ledger model."""

    human_keys = [
        (str(entry["artifact_key"]), str(entry["discovered_physical_path"]))
        for entry in _dedupe_entries(entries)
    ]
    return (
        "orientation demo (evidence skeleton)\n"
        f"total_artifacts: {len(human_keys)}\n"
        "status: ok\n"
        "sample: INDEX and mirror entries are coherent\n"
    ).encode("utf-8")


def _publish_staged(staged: Mapping[Path, bytes | _StagedDeletion]) -> None:
    """Replace the complete staged model under the active rollback boundary."""

    for path in sorted(staged, key=lambda item: item.as_posix()):
        _assert_unaliased_write_path(path)
        content = staged[path]
        if content is _STAGED_DELETION:
            if path.exists():
                _capture_transaction_preimage(path)
                path.unlink()
                _record_transaction_write(path, expected_content=None)
            continue
        if path.exists() and path.read_bytes() == content:
            continue
        _capture_transaction_preimage(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
        temporary = Path(temporary_name)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            if path.exists():
                os.chmod(temporary, _stat.S_IMODE(path.stat().st_mode))
            else:
                os.chmod(temporary, 0o644)
            metadata = temporary.stat()
            identity = (metadata.st_dev, metadata.st_ino, _stat.S_IMODE(metadata.st_mode), metadata.st_size, metadata.st_mtime_ns)
            os.replace(temporary, path)
            _record_transaction_write(path, expected_content=content, expected_identity=identity)
        finally:
            if temporary.exists():
                temporary.unlink()


def _write_if_changed(path: Path, content: bytes, *, check: bool) -> None:
    _assert_unaliased_write_path(path)
    if _path_exists(path):
        existing = _read_bytes(path)
        if existing == content:
            return
        if check:
            raise SystemExit(f"STALE:{path}")
    elif check:
        raise SystemExit(f"STALE:{path}")
    if _STAGED_VIEW is not None:
        _STAGED_VIEW.stage_bytes(path, content)
        return
    if isinstance(_ACTIVE_WRITE_TRANSACTION, _ConfigWriteTransaction):
        _publish_staged({path: content})
        return
    _capture_transaction_preimage(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    _record_transaction_write(path, expected_content=content)


def _refresh_path_proof(path: Path, *, default_produced_at: str, check: bool) -> None:
    rel = path.relative_to(ROOT).as_posix()
    proof_existing = _load_existing_proof(ROOT / f"{rel}.path_proof.txt")
    _write_path_proof(
        rel,
        sha256=_sha256_path(path),
        size_bytes=_size_bytes(path),
        mtime_utc=proof_existing.get("mtime_utc"),
        produced_at=proof_existing.get("produced_at_utc"),
        default_produced_at=default_produced_at,
        check=check,
        stat_mtime=_proof_mtime(path, default_produced_at=default_produced_at),
    )


def _rebind_sanity_log_model(*, produced_default: str, check: bool) -> None:
    """Render or validate the targeted sanity-log rebind model."""
    for updater_input in (HUMAN_INDEX, HASH_SENTINEL, MIRROR_PATH):
        _assert_unaliased_write_path(updater_input)
    try:
        human_payload = json.loads(_read_bytes(HUMAN_INDEX).decode("utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise SystemExit("SANITY_REBIND_HUMAN_INDEX_INVALID") from exc
    if not isinstance(human_payload, list):
        raise SystemExit("SANITY_REBIND_HUMAN_INDEX_INVALID")

    human_keys: list[tuple[str, str]] = []
    for entry in human_payload:
        if not isinstance(entry, dict):
            raise SystemExit("SANITY_REBIND_HUMAN_INDEX_INVALID")
        normalized = _normalize_index_entry(entry)
        human_keys.append(
            (
                str(normalized["artifact_key"]),
                str(normalized["discovered_physical_path"]),
            )
        )
    if human_keys != sorted(human_keys) or len(human_keys) != len(set(human_keys)):
        raise SystemExit("SANITY_REBIND_HUMAN_INDEX_TOPOLOGY_INVALID")

    expected_sentinel = (
        f"{_sha256_path(HUMAN_INDEX)}  docs/evidence/INDEX.json\n"
    ).encode("utf-8")
    try:
        current_sentinel = _read_bytes(HASH_SENTINEL)
    except OSError as exc:
        raise SystemExit("SANITY_REBIND_HUMAN_INDEX_SENTINEL_INVALID") from exc
    if current_sentinel != expected_sentinel:
        raise SystemExit("SANITY_REBIND_HUMAN_INDEX_SENTINEL_INVALID")

    records: list[dict[str, object]] = []
    try:
        mirror_lines = _read_bytes(MIRROR_PATH).decode("utf-8").splitlines()
    except (OSError, UnicodeError) as exc:
        raise SystemExit("SANITY_REBIND_MIRROR_INVALID") from exc
    for raw in mirror_lines:
        if not raw.strip():
            continue
        try:
            record = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise SystemExit("SANITY_REBIND_MIRROR_INVALID") from exc
        if not isinstance(record, dict):
            raise SystemExit("SANITY_REBIND_MIRROR_INVALID")
        records.append(record)
    try:
        mirror_keys = [
            (str(record["artifact_key"]), str(record["discovered_physical_path"]))
            for record in records
        ]
    except KeyError as exc:
        raise SystemExit("SANITY_REBIND_MIRROR_INVALID") from exc
    if mirror_keys != human_keys:
        raise SystemExit("SANITY_REBIND_TOPOLOGY_DRIFT")

    by_key = {
        (str(record["artifact_key"]), str(record["discovered_physical_path"])): record
        for record in records
    }
    mirror_key = ("index.machine_mirror", MIRROR_REL)
    if SANITY_LOG_KEY not in by_key or mirror_key not in by_key:
        raise SystemExit("SANITY_REBIND_REQUIRED_ROW_MISSING")

    sanity_path = ROOT / SANITY_LOG_REL
    _assert_unaliased_write_path(sanity_path)
    try:
        sanity_bytes = _read_bytes(sanity_path)
    except OSError as exc:
        raise SystemExit("SANITY_REBIND_LOG_MISSING") from exc
    if not sanity_bytes:
        raise SystemExit("SANITY_REBIND_LOG_EMPTY")
    if not sanity_bytes.endswith(b"summary:FAIL\n"):
        # HDE-EPIC043 WU-PR-11: the one other bindable content is the exact
        # generic PASS model the release-sanity gate accepts, which the
        # canonical run binds at its sealing stage after a committed FAIL.
        from tools.evidence.run_sanity_pipeline_gate import _expected_log as _sanity_pass_model

        if sanity_bytes != _sanity_pass_model():
            raise SystemExit("SANITY_REBIND_LOG_NOT_FAIL")

    sanity_mtime = _proof_mtime(
        sanity_path, default_produced_at=produced_default
    )
    sanity_proof = _load_existing_proof(ROOT / f"{SANITY_LOG_REL}.path_proof.txt")
    proof_anchor, sanity_produced = _write_path_proof(
        SANITY_LOG_REL,
        sha256=_sha256_bytes(sanity_bytes),
        size_bytes=len(sanity_bytes),
        mtime_utc=sanity_proof.get("mtime_utc"),
        produced_at=produced_default,
        default_produced_at=produced_default,
        check=check,
        stat_mtime=sanity_mtime,
    )
    by_key[SANITY_LOG_KEY].update(
        {
            "produced_at_utc": sanity_produced,
            "proof_anchor": proof_anchor,
            "sha256": _sha256_bytes(sanity_bytes),
            "size_bytes": len(sanity_bytes),
        }
    )

    mirror_record = by_key[mirror_key]
    mirror_record["produced_at_utc"] = produced_default
    mirror_record["proof_anchor"] = f"{MIRROR_REL}.path_proof.txt"
    mirror_record["role"] = "self_record"

    self_index = mirror_keys.index(mirror_key)
    rendered = [json.dumps(record, separators=(",", ":"), sort_keys=True) for record in records]
    body_lines = [line for index, line in enumerate(rendered) if index != self_index]
    body_text = "\n".join(body_lines) + ("\n" if body_lines else "")
    mirror_record["sha256"] = _sha256_bytes(body_text.encode("utf-8"))
    while True:
        rendered = [json.dumps(record, separators=(",", ":"), sort_keys=True) for record in records]
        mirror_bytes = ("\n".join(rendered) + "\n").encode("utf-8")
        if mirror_record.get("size_bytes") == len(mirror_bytes):
            break
        mirror_record["size_bytes"] = len(mirror_bytes)
    _write_if_changed(MIRROR_PATH, mirror_bytes, check=check)

    mirror_size = _size_bytes(MIRROR_PATH)
    mirror_mtime = _proof_mtime(
        MIRROR_PATH, default_produced_at=produced_default
    )
    mirror_file_sha = _sha256_path(MIRROR_PATH)
    mirror_sha_bytes = f"{mirror_file_sha}  {MIRROR_REL}\n".encode("utf-8")
    _write_if_changed(MIRROR_SHA_PATH, mirror_sha_bytes, check=check)
    _refresh_path_proof(
        MIRROR_SHA_PATH, default_produced_at=produced_default, check=check
    )
    mirror_proof = _load_existing_proof(ROOT / f"{MIRROR_REL}.path_proof.txt")
    _write_path_proof(
        MIRROR_REL,
        sha256=mirror_file_sha,
        size_bytes=mirror_size,
        mtime_utc=mirror_proof.get("mtime_utc"),
        produced_at=produced_default,
        default_produced_at=produced_default,
        check=check,
        stat_mtime=mirror_mtime,
        extra_fields={"mirror_body_sha256": str(mirror_record["sha256"])},
    )

    _write_path_proof(
        SANITY_LOG_REL,
        sha256=_sha256_bytes(sanity_bytes),
        size_bytes=len(sanity_bytes),
        mtime_utc=None,
        produced_at=None,
        default_produced_at=produced_default,
        check=True,
        stat_mtime=sanity_mtime,
    )
    _refresh_path_proof(
        MIRROR_SHA_PATH, default_produced_at=produced_default, check=True
    )
    _write_path_proof(
        MIRROR_REL,
        sha256=mirror_file_sha,
        size_bytes=mirror_size,
        mtime_utc=None,
        produced_at=None,
        default_produced_at=produced_default,
        check=True,
        stat_mtime=mirror_mtime,
        extra_fields={"mirror_body_sha256": str(mirror_record["sha256"])},
    )


def _run_sanity_log_rebind_transaction() -> None:
    """Publish the failure-log rebind through the atomic ledger boundary."""

    global _STAGED_VIEW
    produced_default = _isoformat(_dt.datetime.now(tz=_dt.timezone.utc))
    try:
        with _WriteTransaction(ROOT):
            _STAGED_VIEW = _StagedView(ROOT, produced_default)
            _rebind_sanity_log_model(
                produced_default=produced_default, check=False
            )
            _rebind_sanity_log_model(
                produced_default=produced_default, check=True
            )
            staged = dict(_STAGED_VIEW.changes)
            _STAGED_VIEW = None
            _publish_staged(staged)
            _rebind_sanity_log_model(
                produced_default=produced_default, check=True
            )
    finally:
        _STAGED_VIEW = None


def _rebind_sanity_log_only() -> None:
    """Atomically rebind the canonical sanity log without topology changes."""

    _run_sanity_log_rebind_transaction()


def _run_once(*, check: bool, epic_ids: frozenset[str] = frozenset()) -> None:
    _validate_epic038_pr02_semantics()
    isolated_timestamp = _isolated_release_timestamp()
    produced_default = isolated_timestamp or _isoformat(
        _dt.datetime.now(tz=_dt.timezone.utc)
    )
    mirror_proof_path = MIRROR_PATH.with_suffix(".jsonl.path_proof.txt")
    mirror_proof_existing = _load_existing_proof(mirror_proof_path)
    mirror_produced = mirror_proof_existing.get("produced_at_utc")
    if mirror_produced:
        try:
            _parse_utc_iso8601(mirror_produced)
        except Exception:  # noqa: BLE001
            mirror_produced = None
    if mirror_produced and isolated_timestamp is None:
        produced_default = mirror_produced
    entries = _load_human_index()
    if "HDE-EPIC020" in epic_ids:
        epic020_tokens = _load_epic020_tokens("HDE-EPIC020")
        entries = _dedupe_entries(entries + _load_epic020_bundle_entries("HDE-EPIC020", epic020_tokens))

    index_bytes = _render_human_index(entries)
    _write_if_changed(HUMAN_INDEX, index_bytes, check=check)
    hash_line = f"{_sha256_bytes(index_bytes)}  docs/evidence/INDEX.json\n".encode("utf-8")
    _write_if_changed(HASH_SENTINEL, hash_line, check=check)
    _refresh_path_proof(HUMAN_INDEX, default_produced_at=produced_default, check=check)
    _refresh_path_proof(HASH_SENTINEL, default_produced_at=produced_default, check=check)

    orientation_bytes = _render_orientation(entries)
    _write_if_changed(ORIENTATION_PATH, orientation_bytes, check=check)

    mirror_bytes, mirror_rec = _render_mirror(entries, produced_default=produced_default, check=check)
    mirror_size = len(mirror_bytes)
    mirror_rec["size_bytes"] = mirror_size
    _write_if_changed(MIRROR_PATH, mirror_bytes, check=check)

    mirror_file_sha = _sha256_path(MIRROR_PATH)
    mirror_sha_line = f"{mirror_file_sha}  {MIRROR_REL}\n".encode("utf-8")
    _write_if_changed(MIRROR_SHA_PATH, mirror_sha_line, check=check)
    _refresh_path_proof(MIRROR_SHA_PATH, default_produced_at=produced_default, check=check)

    mirror_body_sha = str(mirror_rec["sha256"])
    proof_anchor, produced_at = _write_path_proof(
        MIRROR_REL,
        sha256=mirror_file_sha,
        size_bytes=_size_bytes(MIRROR_PATH),
        mtime_utc=mirror_proof_existing.get("mtime_utc"),
        produced_at=str(mirror_rec.get("produced_at_utc")),
        default_produced_at=produced_default,
        check=check,
        stat_mtime=_proof_mtime(
            MIRROR_PATH, default_produced_at=produced_default
        ),
        extra_fields={"mirror_body_sha256": mirror_body_sha},
    )
    if proof_anchor != mirror_rec["proof_anchor"]:
        mirror_rec["proof_anchor"] = proof_anchor
        if check:
            raise SystemExit(f"STALE_PROOF:{proof_anchor}")
    if produced_at != mirror_rec["produced_at_utc"]:
        mirror_rec["produced_at_utc"] = produced_at
        if check:
            raise SystemExit(f"STALE_PRODUCED_AT:{MIRROR_REL}")
    if _size_bytes(MIRROR_PATH) != int(mirror_rec["size_bytes"]):
        if check:
            raise SystemExit(f"STALE_SIZE:{MIRROR_REL}")
        mirror_rec["size_bytes"] = _size_bytes(MIRROR_PATH)


def _converge_and_publish(
    *,
    epic_ids: frozenset[str] = frozenset(),
    before_publish: Callable[[Mapping[Path, bytes | _StagedDeletion]], None] | None = None,
) -> None:
    """Use the existing six-pass staged writer inside its caller's transaction."""
    global _STAGED_VIEW
    if _ACTIVE_WRITE_TRANSACTION is None or _STAGED_VIEW is not None:
        raise RuntimeError("evidence convergence requires one active write transaction")
    try:
        initial_produced = _isoformat(_dt.datetime.now(tz=_dt.timezone.utc))
        existing_mirror_proof = _load_existing_proof(
            MIRROR_PATH.with_suffix(".jsonl.path_proof.txt")
        )
        staged_produced = existing_mirror_proof.get(
            "produced_at_utc", initial_produced
        )
        try:
            _parse_utc_iso8601(staged_produced)
        except (TypeError, ValueError):
            staged_produced = initial_produced
        _STAGED_VIEW = _StagedView(ROOT, staged_produced)
        max_passes = 6
        last_error: SystemExit | None = None
        for _ in range(max_passes):
            _run_once(check=False, epic_ids=epic_ids)
            try:
                _run_once(check=True, epic_ids=epic_ids)
                last_error = None
                break
            except SystemExit as exc:
                last_error = exc

        if last_error is not None:
            raise SystemExit(f"MIRROR_CONVERGENCE_FAILED:{last_error}")
        staged = dict(_STAGED_VIEW.changes)
        _STAGED_VIEW = None
        if before_publish is not None:
            before_publish(staged)
        _publish_staged(staged)
        _run_once(check=True, epic_ids=epic_ids)
    finally:
        _STAGED_VIEW = None


CONFIG_PRIMARY_PATHS = frozenset({
    "catalog/manifest.json",
    "artifacts/registry/registry_report.json",
    "artifacts/thresholds/magic10_config.json",
    "artifacts/thresholds/band_edges.json",
    "artifacts/config_bundles/be_bundle.json",
    "artifacts/config_bundles/fe_bundle.json",
    "artifacts/catalog/catalog_schema_validation.log",
    "artifacts/catalog/domain_closure_report.log",
    "artifacts/canonical/arrays_as_sets_report.log",
    "audit/gates/canonical_json/json_canonical_check.log",
    "audit/gates/canonical_json/json_canon_compare.log",
    "audit/gates/canonical_json/canonical_json.gate.json",
    "audit/gates/json_gate/canonical/json_gate_check_log.ndjson",
    "audit/gates/json_gate/canonical/json_gate_compare_log.ndjson",
    "audit/gates/json_gate/canonical/json_gate_structured_record.json",
})
_CONFIG_SKELETON_PATHS = frozenset({
    "docs/evidence/INDEX.json",
    "docs/evidence/INDEX.sha256",
    "artifacts/evidence_index.jsonl",
    "artifacts/evidence_index.jsonl.sha256",
    "audit/gates/topology/orientation_demo.txt",
})
_CONFIG_BOUND_PRIMARY_PATHS = CONFIG_PRIMARY_PATHS - {"catalog/manifest.json"}
_CONFIG_COMPANION_PATHS = (
    _CONFIG_SKELETON_PATHS
    | {path + ".path_proof.txt" for path in _CONFIG_SKELETON_PATHS}
    | {path + ".path_proof.txt" for path in _CONFIG_BOUND_PRIMARY_PATHS}
)
_CONFIG_WRITE_PATHS = CONFIG_PRIMARY_PATHS | _CONFIG_COMPANION_PATHS


class _ConfigWriteTransaction(_WriteTransaction):
    """Recover attributed owner writes without overwriting concurrent edits.

    ``prepare`` captures a bounded preimage without claiming a write. Actual
    owner replacements call ``capture`` immediately before writing and
    ``record_writes`` afterward. A changed destination is preserved on refusal;
    unaffected owner writes are restored, and the family remains untrustworthy
    until its conflict is resolved. This is not a cross-process locking scheme.
    """

    def __init__(self, root: Path, *, allowed_paths: Iterable[Path] | None = None) -> None:
        super().__init__(root)
        self.allowed_paths = set(allowed_paths) if allowed_paths is not None else {
            root / relative for relative in _CONFIG_WRITE_PATHS
        }
        if not self.allowed_paths:
            raise ValueError("CONFIG_PUBLICATION_EMPTY_CLOSURE")
        for path in self.allowed_paths:
            self._assert_scoped(path)
            if path.relative_to(root).as_posix() not in _CONFIG_WRITE_PATHS:
                raise ValueError(f"CONFIG_PUBLICATION_OUTSIDE_CLOSURE:{path}")
        self.expected: dict[Path, tuple | None] = {}
        self.owned_writes: set[Path] = set()

    def _state(self, path: Path) -> tuple | None:
        # Inspect from the root down: a concurrent ancestor symlink must never
        # make rollback inspect or restore a descendant in another location.
        ancestors = [parent for parent in path.parents if parent == self.root or parent.is_relative_to(self.root)]
        for parent in reversed(ancestors):
            if parent.is_symlink():
                metadata = parent.lstat()
                return ("symlink-parent", str(parent), os.readlink(parent), metadata.st_mtime_ns)
            if not parent.exists():
                return None
            if not parent.is_dir():
                metadata = parent.lstat()
                return ("non-directory-parent", str(parent), metadata.st_mtime_ns)
        if path.is_symlink():
            metadata = path.lstat()
            return ("symlink", os.readlink(path), _stat.S_IMODE(metadata.st_mode), metadata.st_mtime_ns)
        if not path.exists():
            return None
        metadata = path.stat()
        if not path.is_file():
            return ("non-file", _stat.S_IMODE(metadata.st_mode), metadata.st_mtime_ns)
        content = path.read_bytes()
        after = path.lstat()
        identity = lambda info: (
            info.st_dev, info.st_ino, info.st_mode, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns,
        )
        if identity(metadata) != identity(after):
            raise ValueError(f"CONFIG_PUBLICATION_DESTINATION_CHANGED:{path}")
        return (
            "file", content, _stat.S_IMODE(metadata.st_mode), metadata.st_mtime_ns,
            metadata.st_dev, metadata.st_ino, metadata.st_ctime_ns,
        )

    def prepare(self, paths: Iterable[Path]) -> None:
        for path in paths:
            if path not in self.allowed_paths:
                raise ValueError(f"CONFIG_PUBLICATION_OUTSIDE_CLOSURE:{path}")
            if path not in self.expected:
                before = self._state(path)
                self.expected[path] = before
                super().capture(path)
                if self._state(path) != before:
                    raise ValueError(f"CONFIG_PUBLICATION_DESTINATION_CHANGED:{path}")

    def assert_unchanged(self, paths: Iterable[Path] | None = None) -> None:
        selected = tuple(self.expected if paths is None else paths)
        self.prepare(selected)
        for path in selected:
            _assert_unaliased_write_path(path)
            if self._state(path) != self.expected[path]:
                raise ValueError(f"CONFIG_PUBLICATION_DESTINATION_CHANGED:{path}")

    def capture(self, path: Path) -> None:
        self.prepare((path,))
        self.assert_unchanged((path,))

    def record_writes(
        self,
        paths: Iterable[Path],
        *,
        expected: Mapping[Path, bytes | None],
        identities: Mapping[Path, tuple[int, int, int, int, int]] | None = None,
    ) -> None:
        for path in paths:
            if path not in self.expected or path not in expected:
                raise RuntimeError(f"CONFIG_PUBLICATION_UNPREPARED_WRITE:{path}")
            current = self._state(path)
            body = expected[path]
            matches = current is None if body is None else (
                current is not None and current[0] == "file" and current[1] == body
            )
            if not matches:
                raise ValueError(f"CONFIG_PUBLICATION_POSTIMAGE_CHANGED:{path}")
            if identities is not None and path in identities:
                metadata = path.lstat()
                identity = (metadata.st_dev, metadata.st_ino, _stat.S_IMODE(metadata.st_mode), metadata.st_size, metadata.st_mtime_ns)
                if identity != identities[path]:
                    raise ValueError(f"CONFIG_PUBLICATION_POSTIMAGE_IDENTITY_CHANGED:{path}")
            if current != self.expected[path]:
                self.owned_writes.add(path)
            self.expected[path] = current

    def rollback(self) -> None:
        conflicts = {path for path in self.expected if self._state(path) != self.expected[path]}
        protected_directories = {
            directory for path in conflicts for directory in path.parents
            if directory == self.root or directory.is_relative_to(self.root)
        }
        files, directories = self.files, self.directories
        self.files = {path: files[path] for path in self.owned_writes - conflicts}
        self.directories = {
            path: prior for path, prior in directories.items()
            if path not in protected_directories
        }
        try:
            super().rollback()
        finally:
            self.files, self.directories = files, directories
        if conflicts:
            paths = ",".join(sorted(path.relative_to(self.root).as_posix() for path in conflicts))
            raise RuntimeError(f"CONFIG_PUBLICATION_ROLLBACK_CONFLICT_PRESERVED:{paths}")

    def __exit__(self, exc_type, exc_value, traceback) -> bool:
        if exc_value is None:
            try:
                self.assert_unchanged()
            except BaseException as error:  # noqa: BLE001
                super().__exit__(type(error), error, error.__traceback__)
                raise
        return super().__exit__(exc_type, exc_value, traceback)


def _config_ledger_records(raw: bytes, *, mirror: bool) -> dict[tuple[str, str], dict[str, object]]:
    decode = qa_harness._loads_json_strict
    text = raw.decode("utf-8")
    rows = [decode(line) for line in text.splitlines()] if mirror else decode(text)
    if not isinstance(rows, list):
        raise ValueError("CONFIG_PUBLICATION_INVALID_LEDGER")
    records: dict[tuple[str, str], dict[str, object]] = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("CONFIG_PUBLICATION_INVALID_LEDGER_ROW")
        key, path = row.get("artifact_key"), row.get("discovered_physical_path")
        if (
            not isinstance(key, str) or not key or not isinstance(path, str) or not path
            or Path(path).is_absolute() or ".." in Path(path).parts
            or Path(path).as_posix() != path
        ):
            raise ValueError("CONFIG_PUBLICATION_INVALID_LEDGER_IDENTITY")
        identity = (key, path)
        if identity in records:
            raise ValueError("CONFIG_PUBLICATION_DUPLICATE_LEDGER_IDENTITY")
        records[identity] = row
    if list(records) != sorted(records):
        raise ValueError("CONFIG_PUBLICATION_UNORDERED_LEDGER")
    return records


def _config_logical_delta(
    before: Mapping[tuple[str, str], Mapping[str, object]],
    after: Mapping[tuple[str, str], Mapping[str, object]],
    *,
    changed_primaries: frozenset[str],
    mirror: bool,
) -> None:
    additions = {
        (str(row["artifact_key"]), str(row["discovered_physical_path"])): row
        for row in CATALOG_VALIDATION_ENTRIES
    }
    if set(before) - set(after) or (set(after) - set(before)) - set(additions):
        raise ValueError("CONFIG_PUBLICATION_LEDGER_TOPOLOGY_DRIFT")
    for identity, row in after.items():
        if identity not in before:
            expected = additions[identity]
            if mirror:
                metadata = {
                    key: value for key, value in _strip_current_release_label(dict(row)).items()
                    if key not in {"sha256", "size_bytes", "proof_anchor", "produced_at_utc"}
                }
                if metadata != expected or row.get("proof_anchor") != identity[1] + ".path_proof.txt":
                    raise ValueError("CONFIG_PUBLICATION_NEW_RECORD_METADATA_DRIFT")
            elif _strip_current_release_label(dict(row)) != expected:
                raise ValueError("CONFIG_PUBLICATION_NEW_RECORD_METADATA_DRIFT")
            continue
        mutable = {"sha256", "size_bytes"} if (
            identity[1] in changed_primaries or identity[1] in _CONFIG_SKELETON_PATHS
        ) else set()
        if mirror and identity[1] in _CONFIG_SKELETON_PATHS and before[identity].get("sha256") != row.get("sha256"):
            # The existing skeleton writer refreshes capture provenance when
            # its content changes (notably orientation after new registrations).
            mutable.add("produced_at_utc")
        prior = {key: value for key, value in before[identity].items() if key not in mutable}
        current = {key: value for key, value in row.items() if key not in mutable}
        if identity[1] in changed_primaries:
            # A regenerated current-release capture's label follows its new bytes.
            prior, current = _strip_current_release_label(prior), _strip_current_release_label(current)
        if prior != current:
            raise ValueError(f"CONFIG_PUBLICATION_UNRELATED_RECORD_DRIFT:{identity}")


def publish_config_family(
    *,
    root: Path,
    primary_paths: Sequence[Path],
    produce: Callable[[], None],
    verify: Callable[[], None],
    source_verify: Callable[[], None],
) -> None:
    """Coordinate the declared configuration owners and updater with recovery.

    Callers prepare/validate their own inputs, recheck destination preimages,
    and reject nonzero producer outcomes in ``produce``. All functions execute
    in this process using this updater module and root. ``verify`` and
    ``source_verify`` are mandatory read-only predicates and must raise on
    refusal. This catches failures; it is not crash-atomic publication and
    concurrent readers can observe intermediate primary replacements.
    """
    if not isinstance(root, Path) or not root.is_absolute() or root != root.resolve() or root != ROOT:
        raise ValueError("CONFIG_PUBLICATION_ROOT_MISMATCH")
    if _ACTIVE_WRITE_TRANSACTION is not None or _STAGED_VIEW is not None:
        raise RuntimeError("config publication requires its own outer transaction")
    if any(not callable(check) for check in (produce, verify, source_verify)):
        raise TypeError("config publication requires producer and read-only verifiers")
    selected = tuple(primary_paths)
    expected = {ROOT / path for path in CONFIG_PRIMARY_PATHS}
    if len(selected) != len(expected) or set(selected) != expected:
        raise ValueError("CONFIG_PUBLICATION_PRIMARY_SET_MISMATCH")
    if os.environ.get("HDE_ISOLATED_RELEASE_BUILD"):
        raise ValueError("CONFIG_PUBLICATION_ISOLATED_RELEASE_FORBIDDEN")
    ensure_determinism_env()
    for relative in sorted(_CONFIG_WRITE_PATHS):
        _assert_unaliased_write_path(ROOT / relative)
    # Read the exact retained rows, before generic normalizers can discard or
    # silently reconcile duplicate/colliding history. Do not require unproduced
    # catalog logs or their companions during first-generation preflight.
    index_before = _config_ledger_records(HUMAN_INDEX.read_bytes(), mirror=False)
    mirror_before = _config_ledger_records(MIRROR_PATH.read_bytes(), mirror=True)
    if list(index_before) != list(mirror_before):
        raise ValueError("CONFIG_PUBLICATION_PRIOR_TOPOLOGY_DRIFT")
    _catalog_validation_entries(list(index_before.values()))
    source_verify()
    with _ConfigWriteTransaction(ROOT) as transaction:
        transaction.prepare(ROOT / relative for relative in sorted(_CONFIG_WRITE_PATHS))
        source_verify()
        produce()
        for path in selected:
            _assert_unaliased_write_path(path)
            if not path.is_file() or not path.read_bytes():
                raise ValueError(f"CONFIG_PUBLICATION_PRIMARY_MISSING:{path}")
        _catalog_validation_entries(list(index_before.values()))
        source_verify()
        changed_primaries = frozenset(
            relative for relative in _CONFIG_BOUND_PRIMARY_PATHS
            if transaction.files[ROOT / relative] is None
            or transaction.files[ROOT / relative][0] != (ROOT / relative).read_bytes()
        )

        def guard(staged: Mapping[Path, bytes | _StagedDeletion]) -> None:
            source_verify()
            transaction.assert_unchanged()
            for path, content in staged.items():
                _assert_unaliased_write_path(path)
                if content is _STAGED_DELETION:
                    raise ValueError(f"CONFIG_PUBLICATION_DELETION_FORBIDDEN:{path}")
                if path.exists() and path.read_bytes() == content:
                    continue
                if path.relative_to(ROOT).as_posix() not in _CONFIG_COMPANION_PATHS:
                    raise ValueError(f"CONFIG_PUBLICATION_OUTSIDE_CLOSURE:{path}")
            index_after = _config_ledger_records(
                staged.get(HUMAN_INDEX, HUMAN_INDEX.read_bytes()), mirror=False
            )
            mirror_after = _config_ledger_records(
                staged.get(MIRROR_PATH, MIRROR_PATH.read_bytes()), mirror=True
            )
            if list(index_after) != list(mirror_after):
                raise ValueError("CONFIG_PUBLICATION_FINAL_TOPOLOGY_DRIFT")
            _config_logical_delta(index_before, index_after, changed_primaries=changed_primaries, mirror=False)
            _config_logical_delta(mirror_before, mirror_after, changed_primaries=changed_primaries, mirror=True)
            # No direct primary owner may also publish the shared ledgers.
            for ledger in (HUMAN_INDEX, MIRROR_PATH):
                preimage = transaction.files[ledger]
                if preimage is None or ledger.read_bytes() != preimage[0]:
                    raise ValueError(f"CONFIG_PUBLICATION_DESTINATION_CHANGED:{ledger}")

        _converge_and_publish(before_publish=guard)
        source_verify()
        verify()
        source_verify()


def publish_crd_check_family(
    config: qa_harness.HarnessConfig,
    results: Sequence[qa_harness.CheckResult],
    *,
    captured_at_utc: str | None = None,
    coherence_verifier: Callable[[], None] | None = None,
) -> tuple[tuple[Path, ...], Path]:
    """Publish admitted CRD records and their integrity graph with recovery.

    This module must belong to config.repo_root (including in fixture copies).
    The optional final verifier is read-only and runs after actual writes, still
    inside the recovery boundary. Recovery covers exceptions, not process death
    or atomic visibility to concurrent readers. No acceptance claim is inferred.
    """
    if not isinstance(config, qa_harness.HarnessConfig) or config.crd_id not in ADMITTED_CRD_QA:
        refused = getattr(config, "crd_id", None)
        raise ValueError(
            "governed CRD publication admits only "
            + ", ".join(sorted(ADMITTED_CRD_QA))
            + f"; refused {refused}"
        )
    if config.repo_root != ROOT:
        raise ValueError("CRD config must select this updater's repository root")
    if config.qa_root != ROOT / ADMITTED_CRD_QA[config.crd_id][0]:
        raise ValueError("CRD config QA root differs from its admitted root")
    if _ACTIVE_WRITE_TRANSACTION is not None or _STAGED_VIEW is not None:
        raise RuntimeError("CRD publication requires its own outer transaction")
    ensure_determinism_env()
    staged_results = tuple(results)
    if not staged_results or not all(isinstance(result, qa_harness.CheckResult) for result in staged_results):
        raise ValueError("CRD publication requires a nonempty CheckResult family")
    result_ids = [qa_harness.validate_check_id(result.check_id) for result in staged_results]
    if len(result_ids) != len(set(result_ids)):
        raise ValueError("CRD publication contains duplicate check IDs")
    planned_logs = [
        qa_harness._primary_log_content(config, result, captured_at_utc=captured_at_utc)[0]
        for result in staged_results
    ]
    manifest = config.qa_root / "qa_step_logs_manifest.json"
    qa_harness._validate_crd_path(config, manifest)
    # Refuse existing incoherence before touching QA bytes. This entrypoint
    # cannot silently repair another evidence family's broken prior state.
    _run_once(check=True)
    with _WriteTransaction(ROOT) as transaction:
        for path in (*planned_logs, manifest):
            transaction.capture(path)
        published = qa_harness.record_check_family(
            config, staged_results, captured_at_utc=captured_at_utc
        )
        _converge_and_publish()
        qa_harness.validate_crd_check_family(config)
        if coherence_verifier is not None:
            coherence_verifier()
        return published


def publish_crd_close_run_family(
    config: qa_harness.HarnessConfig,
    results: Sequence[qa_harness.CheckResult],
    *,
    captured_at_utc: str | None = None,
    coherence_verifier: Callable[[], None] | None = None,
) -> tuple[Path, ...]:
    """Publish an admitted CRD's post-verdict close-run family with recovery.

    Each primary is rendered only from its captured command, exit code and
    output, under audit/qa/<crd-id>/close/<check_id>/ (HDE-CRD-0002 IF-4). The
    given results replace the whole family. This entrypoint writes neither
    qa_step_logs_manifest.json nor any checks/ primary; the shared convergence
    reads them read-only, as every updater run does. Recovery has the same
    bounds as publish_crd_check_family. No acceptance claim is inferred.
    """
    if not isinstance(config, qa_harness.HarnessConfig) or config.crd_id not in ADMITTED_CRD_QA:
        refused = getattr(config, "crd_id", None)
        raise ValueError(
            "governed CRD close-run publication admits only "
            + ", ".join(sorted(ADMITTED_CRD_QA))
            + f"; refused {refused}"
        )
    if config.repo_root != ROOT:
        raise ValueError("CRD config must select this updater's repository root")
    if config.qa_root != ROOT / ADMITTED_CRD_QA[config.crd_id][0]:
        raise ValueError("CRD config QA root differs from its admitted root")
    if _ACTIVE_WRITE_TRANSACTION is not None or _STAGED_VIEW is not None:
        raise RuntimeError("CRD close-run publication requires its own outer transaction")
    ensure_determinism_env()
    staged_results = tuple(results)
    if not staged_results or not all(isinstance(result, qa_harness.CheckResult) for result in staged_results):
        raise ValueError("CRD close-run publication requires a nonempty CheckResult family")
    result_ids = [qa_harness.validate_check_id(result.check_id) for result in staged_results]
    if len(result_ids) != len(set(result_ids)):
        raise ValueError("CRD close-run publication contains duplicate check IDs")
    planned = [
        qa_harness._primary_log_content(
            config, result, captured_at_utc=captured_at_utc, family="close"
        )
        for result in staged_results
    ]
    # T0: the close-run family follows a recorded QA family. Refuse its
    # absence, and any existing incoherence, before touching any byte.
    qa_harness.validate_crd_check_family(config)
    stale = [
        config.qa_root / "close" / check_id
        for check_id in _crd_close_run_check_ids(config)
        if check_id not in result_ids
    ]
    _run_once(check=True)
    with _WriteTransaction(ROOT) as transaction:
        for path, _ in planned:
            transaction.capture(path)
        for directory in stale:
            for name in ("primary.log", "primary.log.path_proof.txt"):
                transaction.capture(directory / name)
                (directory / name).unlink(missing_ok=True)
            directory.rmdir()
        for path, content in planned:
            qa_harness._atomic_write(path, content)
        _converge_and_publish()
        if _crd_close_run_check_ids(config) != sorted(result_ids):
            raise RuntimeError("CRD close-run family differs from the published results")
        for path, content in planned:
            if path.read_text(encoding="utf-8") != content:
                raise RuntimeError(f"CRD close-run primary changed during publication: {path}")
        if coherence_verifier is not None:
            coherence_verifier()
        return tuple(path for path, _ in planned)


def _epic_qa_family_snapshot(config: qa_harness.HarnessConfig) -> dict[str, bytes]:
    """The recorded QA family of an admitted Epic: its manifest and every checks/ file."""
    manifest = config.qa_root / "qa_step_logs_manifest.json"
    if manifest.is_symlink() or not manifest.is_file():
        raise ValueError("Epic close-run publication requires a recorded QA step-logs manifest")
    checks = qa_harness._loads_json_strict(_read_bytes(manifest).decode("utf-8"))
    if not isinstance(checks, dict) or not checks:
        raise ValueError("Epic QA step-logs manifest must be a nonempty flat mapping")
    for check_id, entry in checks.items():
        primary = config.qa_root / "checks" / qa_harness.validate_check_id(check_id) / "primary.log"
        if (
            not isinstance(entry, dict)
            or entry.get("check_id") != check_id
            or entry.get("log_path") != primary.relative_to(ROOT).as_posix()
            or primary.is_symlink()
            or not primary.is_file()
        ):
            raise ValueError(f"Epic QA step-logs manifest entry is not recorded: {check_id}")
    family = {manifest.relative_to(ROOT).as_posix(): _read_bytes(manifest)}
    for directory, _, names in os.walk(config.qa_root / "checks"):
        for name in names:
            path = Path(directory) / name
            family[path.relative_to(ROOT).as_posix()] = _read_bytes(path)
    return family


def _epic_close_primary_content(
    config: qa_harness.HarnessConfig,
    result: qa_harness.CheckResult,
    *,
    captured_at_utc: str | None,
) -> tuple[Path, str]:
    """Render one Epic close-run primary through the QA harness's own renderer.

    The harness renders the PF27 v2 header and body for the checks/ family; the
    only difference is the family directory, so the own-primary evidence path is
    moved from checks/ to close/ and the header re-serialized. Nothing else in
    the harness's rendering or validation is bypassed.
    """
    checks_path, content = qa_harness._primary_log_content(
        config, result, captured_at_utc=captured_at_utc
    )
    checks_rel = checks_path.relative_to(ROOT).as_posix()
    close_entry = _epic_close_run_entry(str(config.epic_id), result.check_id)
    close_rel = str(close_entry["discovered_physical_path"])
    if checks_rel in result.evidence_artifacts or close_rel in result.evidence_artifacts:
        raise ValueError("Epic close-run evidence must not name its own checks/ or close/ primary")
    header_line, _, body = content.partition("\n")
    header = json.loads(header_line)
    if header["evidence_artifacts"][0] != checks_rel:
        raise ValueError("Epic close-run primary rendering is inconsistent")
    header["evidence_artifacts"][0] = close_rel
    rendered = json.dumps(header, sort_keys=True, separators=(",", ":")) + "\n" + body
    _parse_epic_close_primary(str(config.epic_id), result.check_id, rendered.encode("utf-8"))
    return ROOT / close_rel, rendered


def publish_epic_close_run_family(
    config: qa_harness.HarnessConfig,
    results: Sequence[qa_harness.CheckResult],
    *,
    captured_at_utc: str | None = None,
    coherence_verifier: Callable[[], None] | None = None,
) -> tuple[Path, ...]:
    """Publish an admitted Epic's post-verdict close-run family with recovery.

    The Epic counterpart of publish_crd_close_run_family (HDE-EPIC041 CL-05,
    close-tooling repair B-4). Each primary is rendered only from its captured
    command, exit code and output, under audit/qa/<epic-dir>/close/<check_id>/.
    The given results replace the whole family. It requires the Epic's recorded
    QA family, writes neither qa_step_logs_manifest.json nor any checks/ file,
    and refuses if either changes during publication. Recovery has the same
    bounds as publish_crd_close_run_family. No acceptance claim is inferred.
    """
    # Admission is the identity rule (HDE-CRD-0003 S13); the refusal names the Epic and why.
    refused = getattr(config, "epic_id", None)
    if not isinstance(config, qa_harness.HarnessConfig) or refused is None:
        refusal: str | None = "not an Epic configuration"
    else:
        refusal = _epic_close_refusal(refused)
    if refusal is not None:
        raise ValueError(f"governed Epic close-run publication refused {refused}: {refusal}")
    if config.repo_root != ROOT:
        raise ValueError("Epic config must select this updater's repository root")
    if config.qa_root != ROOT / epic_close_admission(config.epic_id)[0]:
        raise ValueError("Epic config QA root differs from its admitted root")
    if _ACTIVE_WRITE_TRANSACTION is not None or _STAGED_VIEW is not None:
        raise RuntimeError("Epic close-run publication requires its own outer transaction")
    ensure_determinism_env()
    staged_results = tuple(results)
    if not staged_results or not all(isinstance(result, qa_harness.CheckResult) for result in staged_results):
        raise ValueError("Epic close-run publication requires a nonempty CheckResult family")
    result_ids = [qa_harness.validate_check_id(result.check_id) for result in staged_results]
    if len(result_ids) != len(set(result_ids)):
        raise ValueError("Epic close-run publication contains duplicate check IDs")
    planned = [
        _epic_close_primary_content(config, result, captured_at_utc=captured_at_utc)
        for result in staged_results
    ]
    # T0: the close-run family follows a recorded QA family. Refuse its
    # absence, and any existing incoherence, before touching any byte.
    qa_family = _epic_qa_family_snapshot(config)
    stale = [
        config.qa_root / "close" / check_id
        for check_id in _epic_close_run_check_ids(config.epic_id)
        if check_id not in result_ids
    ]
    _run_once(check=True)
    with _WriteTransaction(ROOT) as transaction:
        for path, _ in planned:
            _assert_unaliased_write_path(path)
            transaction.capture(path)
        for directory in stale:
            for name in ("primary.log", "primary.log.path_proof.txt"):
                transaction.capture(directory / name)
                (directory / name).unlink(missing_ok=True)
            directory.rmdir()
        for path, content in planned:
            qa_harness._atomic_write(path, content)
        _converge_and_publish()
        if _epic_close_run_check_ids(config.epic_id) != sorted(result_ids):
            raise RuntimeError("Epic close-run family differs from the published results")
        for path, content in planned:
            if path.read_text(encoding="utf-8") != content:
                raise RuntimeError(f"Epic close-run primary changed during publication: {path}")
        if _epic_qa_family_snapshot(config) != qa_family:
            raise RuntimeError("Epic QA family changed during close-run publication")
        if coherence_verifier is not None:
            coherence_verifier()
        return tuple(path for path, _ in planned)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Maintain the evidence index and mirror")
    parser.add_argument("--check", action="store_true", help="Fail if files would change")
    parser.add_argument(
        "--rebind-sanity-log",
        action="store_true",
        help=(
            "Rebind only the canonical sanity log: after a failed pipeline run, or to the exact "
            "generic PASS model at the canonical run's sealing stage"
        ),
    )
    parser.add_argument(
        "--epic-id",
        action="append",
        default=[],
        help="Integrate epic-specific governed artifacts (e.g. HDE-EPIC020)",
    )
    args = parser.parse_args(argv)

    ensure_determinism_env()
    print(f"[evidence-index] env pins: {_render_env_pins()}")

    if args.rebind_sanity_log:
        if args.check or args.epic_id:
            parser.error("--rebind-sanity-log cannot be combined with --check or --epic-id")
        _rebind_sanity_log_only()
        return

    epic_ids = frozenset(args.epic_id)

    if args.check:
        _run_once(check=True, epic_ids=epic_ids)
        return
    with _WriteTransaction(ROOT):
        _converge_and_publish(epic_ids=epic_ids)


if __name__ == "__main__":
    main()
