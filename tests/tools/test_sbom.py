"""Owner test for tools/ci/sbom.py (HDE-EPIC044 WU-PR-02; HDE Schemas and Artifacts §8.11).

Checks the committed ``sbom/cyclonedx.json`` and ``sbom/cyclonedx.json.sha256``
against the repository's real lock, Containerfile and pyproject: canonical
bytes, the hash file, the base image by digest, and the component set equal to
the lock's pins. It does not run cyclonedx: the byte-for-byte regeneration with
the pinned tool runs in the image workflow (``sbom.py --check``).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest
from packaging.utils import canonicalize_name

_BYTECODE = sys.dont_write_bytecode
sys.dont_write_bytecode = True
from tools.ci import requirements_lock as lock_tool  # noqa: E402
from tools.ci import sbom as tool  # noqa: E402

sys.dont_write_bytecode = _BYTECODE

ROOT = Path(__file__).resolve().parents[2]
SBOM_BYTES = (ROOT / tool.SBOM).read_bytes()
DOCUMENT = json.loads(SBOM_BYTES)
CONTAINERFILE_TEXT = (ROOT / tool.CONTAINERFILE).read_text(encoding="utf-8")


def test_committed_sbom_is_canonical_json_with_one_trailing_lf() -> None:
    assert tool.canonical_bytes(DOCUMENT) == SBOM_BYTES
    assert SBOM_BYTES.endswith(b"\n") and not SBOM_BYTES.endswith(b"\n\n")
    assert not SBOM_BYTES.startswith(b"\xef\xbb\xbf")


def test_hash_file_matches_the_sbom() -> None:
    assert (ROOT / tool.SBOM_HASH).read_bytes() == tool.hash_line(SBOM_BYTES)


def test_sbom_is_cyclonedx_16_and_reproducible() -> None:
    assert DOCUMENT["bomFormat"] == "CycloneDX"
    assert DOCUMENT["specVersion"] == tool.SPEC_VERSION
    assert "serialNumber" not in DOCUMENT
    assert "timestamp" not in DOCUMENT["metadata"]
    root = DOCUMENT["metadata"]["component"]
    assert (root["name"], root["type"]) == ("glow-hdengine", "application")


def test_base_image_component_equals_the_containerfile_from_line() -> None:
    image = tool.base_image(CONTAINERFILE_TEXT)
    components = [item for item in DOCUMENT["components"] if item["bom-ref"] == tool.BASE_IMAGE_REF]
    assert components == [image.component()]
    assert {"ref": tool.BASE_IMAGE_REF} in DOCUMENT["dependencies"]
    assert re.fullmatch(r"[0-9a-f]{64}", image.digest)


def test_pypi_components_equal_the_lock_pins() -> None:
    pins, refusals = lock_tool.parse_lock((ROOT / "requirements.lock").read_text(encoding="utf-8"))
    assert refusals == []
    pypi = [item for item in DOCUMENT["components"] if item.get("purl", "").startswith("pkg:pypi/")]
    assert {(canonicalize_name(item["name"]), item["version"]) for item in pypi} == {
        (name, str(pin.version)) for name, pin in pins.items()
    }
    assert len(DOCUMENT["components"]) == len(pins) + 1


def test_a_containerfile_without_a_pinned_base_is_refused() -> None:
    image = tool.base_image(CONTAINERFILE_TEXT)
    unpinned = CONTAINERFILE_TEXT.replace(f"@sha256:{image.digest}", "")
    with pytest.raises(tool.SbomError, match="SBOM_BASE_IMAGE_UNPINNED"):
        tool.base_image(unpinned)
