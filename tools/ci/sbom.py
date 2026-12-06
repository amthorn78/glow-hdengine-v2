#!/usr/bin/env python3
"""The runtime image's CycloneDX SBOM: generate and check (HDE-EPIC044 WU-PR-02).

Writes ``sbom/cyclonedx.json`` and ``sbom/cyclonedx.json.sha256`` (HDE Schemas
and Artifacts §8.11; HDE-COAG001.1) from:

* ``requirements.lock``, through the pinned ``cyclonedx-bom`` of
  ``tools/ci/build_tools.lock`` (``cyclonedx-py requirements``, CycloneDX 1.6,
  reproducible output: no timestamp and no serial number);
* ``pyproject.toml``, for the root component;
* the single pinned ``FROM`` line of ``ci/image/Containerfile``, appended as the
  base-image component by digest.

The document is validated against the CycloneDX 1.6 JSON schema and written as
canonical JSON (sorted keys, compact, UTF-8, one trailing LF). The hash file is
``<sha256>  sbom/cyclonedx.json`` plus LF, the repository's ``sha256sum`` form.

Run it with the build tools' interpreter:
``"$BUILD_TOOLS/bin/python" tools/ci/sbom.py --write`` regenerates both files;
``--check`` regenerates in memory and refuses ``SBOM_STALE`` or
``SBOM_HASH_MISMATCH`` without writing. A Containerfile without exactly one
``FROM <name>:<tag>@sha256:<64 hex>`` line is refused ``SBOM_BASE_IMAGE_UNPINNED``.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOCK = "requirements.lock"
PYPROJECT = "pyproject.toml"
CONTAINERFILE = "ci/image/Containerfile"
SBOM = "sbom/cyclonedx.json"
SBOM_HASH = "sbom/cyclonedx.json.sha256"
BASE_IMAGE_REF = "base-image"
SPEC_VERSION = "1.6"
_FROM = re.compile(
    r"FROM\s+(?P<name>[a-z0-9][a-z0-9._/-]*):(?P<tag>[A-Za-z0-9_][A-Za-z0-9_.-]*)"
    r"@sha256:(?P<digest>[0-9a-f]{64})\s*\Z"
)


class SbomError(Exception):
    """A named refusal; ``str()`` is the refusal line."""


@dataclass(frozen=True)
class BaseImage:
    name: str
    tag: str
    digest: str

    @property
    def repository(self) -> str:
        path = self.name if "/" in self.name else f"library/{self.name}"
        return f"index.docker.io/{path}"

    def component(self) -> dict[str, object]:
        simple_name = self.name.rsplit("/", 1)[-1]
        purl = (
            f"pkg:oci/{simple_name}@sha256%3A{self.digest}?arch=amd64"
            f"&repository_url={self.repository.replace('/', '%2F')}&tag={self.tag}"
        )
        return {
            "bom-ref": BASE_IMAGE_REF,
            "hashes": [{"alg": "SHA-256", "content": self.digest}],
            "name": simple_name,
            "purl": purl,
            "type": "container",
            "version": self.tag,
        }


def base_image(containerfile_text: str) -> BaseImage:
    lines = [
        line.strip()
        for line in containerfile_text.splitlines()
        if re.match(r"\s*FROM\s", line, re.IGNORECASE)
    ]
    match = _FROM.fullmatch(lines[0]) if len(lines) == 1 else None
    if match is None:
        raise SbomError("SBOM_BASE_IMAGE_UNPINNED")
    return BaseImage(match["name"], match["tag"], match["digest"])


def _cyclonedx_document() -> dict[str, object]:
    env = {key: value for key, value in os.environ.items() if key != "SOURCE_DATE_EPOCH"}
    env.update({"LC_ALL": "C", "LANG": "C", "TZ": "UTC"})
    completed = subprocess.run(
        [sys.executable, "-m", "cyclonedx_py", "requirements",
         "--pyproject", PYPROJECT, "--mc-type", "application", "--sv", SPEC_VERSION,
         "--of", "JSON", "--output-reproducible", "--validate", "-o", "-", LOCK],
        cwd=ROOT, env=env, capture_output=True, text=True, check=False,
    )
    if completed.returncode != 0:
        sys.stderr.write(completed.stderr)
        raise SbomError("SBOM_TOOL_FAILED")
    return json.loads(completed.stdout)


def _validate(document: dict[str, object]) -> None:
    from cyclonedx.schema import SchemaVersion
    from cyclonedx.validation.json import JsonStrictValidator

    error = JsonStrictValidator(SchemaVersion.V1_6).validate_str(json.dumps(document))
    if error is not None:
        raise SbomError(f"SBOM_INVALID:{error}")


def canonical_bytes(document: object) -> bytes:
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from engine.serializer.canon import sercanon  # standard library only

    return sercanon(document)


def hash_line(sbom_bytes: bytes) -> bytes:
    return f"{hashlib.sha256(sbom_bytes).hexdigest()}  {SBOM}\n".encode("ascii")


def generate() -> bytes:
    image = base_image((ROOT / CONTAINERFILE).read_text(encoding="utf-8"))
    document = _cyclonedx_document()
    components = document.setdefault("components", [])
    if any(isinstance(item, dict) and item.get("bom-ref") == BASE_IMAGE_REF for item in components):
        raise SbomError("SBOM_INVALID:duplicate base-image component")
    components.append(image.component())
    document.setdefault("dependencies", []).append({"ref": BASE_IMAGE_REF})
    _validate(document)
    return canonical_bytes(document)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    try:
        sbom_bytes = generate()
        if args.write:
            (ROOT / SBOM).parent.mkdir(parents=True, exist_ok=True)
            (ROOT / SBOM).write_bytes(sbom_bytes)
            (ROOT / SBOM_HASH).write_bytes(hash_line(sbom_bytes))
            print(f"SBOM_WRITTEN:{hashlib.sha256(sbom_bytes).hexdigest()}")
            return 0
        if not (ROOT / SBOM).is_file() or (ROOT / SBOM).read_bytes() != sbom_bytes:
            raise SbomError("SBOM_STALE")
        if not (ROOT / SBOM_HASH).is_file() or (ROOT / SBOM_HASH).read_bytes() != hash_line(sbom_bytes):
            raise SbomError("SBOM_HASH_MISMATCH")
    except SbomError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(f"SBOM_CHECK_OK:{hashlib.sha256(sbom_bytes).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
