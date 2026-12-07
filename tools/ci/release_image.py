#!/usr/bin/env python3
"""Release image labels, verification and metadata (HDE-EPIC044 WU-PR-02).

The image workflow (``.github/workflows/image-build.yml``) builds one container
image per commit from ``ci/image/Containerfile`` and the hashed
``requirements.lock``, verifies it, writes its release metadata record and, on
``main`` only, publishes exactly that image (HDE-COAG001.1 step one;
HDE-COAG003.10 release metadata; HDE Governance §5.2.2 step 2). This tool holds
the parts of that job that are not Docker commands.

Subcommands:

* ``labels`` prints the ``--label=`` arguments of the build, computed from the
  clean checkout: the source commit, the SHA-256 of ``catalog/manifest.json`` and
  of ``requirements.lock`` at ``HEAD``, and ``release_id`` derived as the runtime
  derives it.
* ``probe`` runs inside the image with its runtime interpreter
  (``/opt/venv/bin/python tools/ci/release_image.py probe ...``) and prints JSON:
  ``--installed`` lists the distributions installed in that interpreter's
  environment; ``--identity`` gives the packaged manifest's and the lock's
  SHA-256 and ``release_id``; ``--process`` reads process 1's identity and
  command line, tries to create a file in the application directory and loads
  the narrative pack.
* ``check-start`` checks the image configuration (``docker image inspect``)
  against the image definition: no entrypoint, the exec-form start equal to the
  definition's ``CMD``, no install step, the non-root user.
* ``check-runtime`` checks a container started from the image with a read-only
  root filesystem and a temporary directory.
* ``record`` writes the release metadata record: exactly five fields, each
  computed independently, compared with the image labels.
* ``published-state`` asks the registry whether a tag is already published, for
  build once.

The module imports only the standard library at load time, because ``probe``
runs in the image's runtime environment and ``record --published`` runs on a
runner interpreter with nothing installed.
"""
from __future__ import annotations

import argparse
import errno
import hashlib
import importlib.metadata
import json
import os
import re
import subprocess
import sys
import sysconfig
import time
import urllib.error
import urllib.request
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONTAINERFILE = "ci/image/Containerfile"
MANIFEST = "catalog/manifest.json"
LOCK = "requirements.lock"
SOURCE_URL = "https://github.com/amthorn78/glow-hdengine-v2"
RUNTIME_USER = "10001:10001"
RUNTIME_UID = "10001"
LABEL_PREFIX = "hde.release."
RECORD_FIELDS = ("image", "lock_sha256", "packaged_manifest_sha256", "release_id", "source_commit")
LABELLED_FIELDS = ("lock_sha256", "packaged_manifest_sha256", "release_id", "source_commit")
INSTALL_TOKENS = ("pip", "install", "requirements", "poetry", "pipenv", "conda", "easy_install", "setup.py")
SHELLS = {"sh", "bash", "/bin/sh", "/bin/bash", "/usr/bin/sh", "/usr/bin/bash", "-c"}
_HEX64 = re.compile(r"[0-9a-f]{64}\Z")
_HEX40 = re.compile(r"[0-9a-f]{40}\Z")
_IMAGE_REF = re.compile(r"[a-z0-9][a-z0-9.:/_-]*@sha256:[0-9a-f]{64}\Z")
_NOT_FOUND_CODES = ("MANIFEST_UNKNOWN", "NAME_UNKNOWN")
_UNREADABLE_CODES = ("DENIED", "UNAUTHORIZED")


class ReleaseImageError(Exception):
    """A named refusal; ``str()`` is the refusal line."""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _git(*args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True).stdout


def _canonical(payload: object) -> bytes:
    """Canonical JSON bytes, as the repository's governed artifacts are written."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from engine.stable.sercanon import serialize  # standard library only

    return serialize(payload, sort_keys=True)


def _release_id() -> str:
    """``release_id`` exactly as the runtime derives it from the packaged manifest."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from engine.runtime.identity import identity_admin

    return identity_admin()["release_id"]


# --- labels ---------------------------------------------------------------------------


def label_values() -> dict[str, str]:
    """The four labelled release fields, from the clean checkout at ``HEAD``."""
    if _git("status", "--porcelain", "--untracked-files=all").strip():
        raise ReleaseImageError("RELEASE_METADATA_DIRTY_TREE")
    commit = _git("rev-parse", "HEAD").decode("ascii").strip()
    return {
        "source_commit": commit,
        "packaged_manifest_sha256": _sha256(_git("show", f"HEAD:{MANIFEST}")),
        "release_id": _release_id(),
        "lock_sha256": _sha256(_git("show", f"HEAD:{LOCK}")),
    }


def label_arguments(values: dict[str, str]) -> list[str]:
    arguments = [f"--label={LABEL_PREFIX}{field}={values[field]}" for field in LABELLED_FIELDS]
    arguments.append(f"--label=org.opencontainers.image.revision={values['source_commit']}")
    arguments.append(f"--label=org.opencontainers.image.source={SOURCE_URL}")
    return arguments


# --- probe (runs inside the image) ----------------------------------------------------


def installed_distributions() -> list[list[str]]:
    """The distributions installed in this interpreter's environment only.

    The environment's ``site-packages`` directories are searched, never the
    working directory, so the application source at ``/app`` is not counted.
    """
    paths = sorted({sysconfig.get_paths()["purelib"], sysconfig.get_paths()["platlib"]})
    return sorted(
        [distribution.metadata["Name"], distribution.version]
        for distribution in importlib.metadata.distributions(path=paths)
    )


def probe_installed() -> dict[str, object]:
    return {
        "distributions": installed_distributions(),
        "prefix": sys.prefix,
        "base_prefix": sys.base_prefix,
    }


def probe_identity() -> dict[str, str]:
    return {
        "lock_sha256": _sha256((ROOT / LOCK).read_bytes()),
        "packaged_manifest_sha256": _sha256((ROOT / MANIFEST).read_bytes()),
        "release_id": _release_id(),
    }


def _status_ids(status: str, key: str) -> list[str]:
    for line in status.splitlines():
        if line.startswith(f"{key}:"):
            return line.split()[1:]
    return []


def probe_process() -> dict[str, object]:
    status = Path("/proc/1/status").read_text(encoding="ascii")
    cmdline = [part for part in Path("/proc/1/cmdline").read_bytes().decode().split("\0") if part]
    target = ROOT / ".hde-write-probe"
    try:
        descriptor = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except OSError as exc:
        write_result = errno.errorcode.get(exc.errno, str(exc.errno))
    else:
        os.close(descriptor)
        target.unlink()
        write_result = "created"
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from engine.narratives import get_pack

    get_pack()
    return {
        "pid1_uid": _status_ids(status, "Uid"),
        "pid1_gid": _status_ids(status, "Gid"),
        "pid1_cmdline": cmdline,
        "app_write": write_result,
        "narrative_pack": "loaded",
    }


# --- check-start -----------------------------------------------------------------------


def definition_cmd(containerfile_text: str) -> list[str]:
    """The exec-form ``CMD`` of the image definition (exactly one, a JSON array)."""
    commands = [line for line in containerfile_text.splitlines() if re.match(r"\s*CMD\s", line, re.I)]
    if len(commands) != 1:
        raise ReleaseImageError("START_DEFINITION_COUNT")
    try:
        argv = json.loads(commands[0].split(None, 1)[1])
    except (IndexError, json.JSONDecodeError) as exc:
        raise ReleaseImageError("START_NOT_EXEC_FORM") from exc
    if not isinstance(argv, list) or not argv or not all(isinstance(part, str) for part in argv):
        raise ReleaseImageError("START_NOT_EXEC_FORM")
    return argv


def check_start(config: dict[str, object], expected_cmd: list[str]) -> list[str]:
    refusals: list[str] = []
    if config.get("Entrypoint"):
        refusals.append("START_ENTRYPOINT_SET")
    cmd = config.get("Cmd")
    if not isinstance(cmd, list) or not cmd:
        refusals.append("START_NOT_EXEC_FORM")
        return refusals
    if cmd[0] in SHELLS or any(part in SHELLS for part in cmd):
        refusals.append("START_NOT_EXEC_FORM")
    refusals.extend(
        f"START_INSTALL_STEP:{part}"
        for part in cmd
        if any(token in part.lower() for token in INSTALL_TOKENS)
    )
    if cmd != expected_cmd:
        refusals.append("START_DEFINITION_MISMATCH")
    if config.get("User") != RUNTIME_USER:
        refusals.append(f"START_USER:{config.get('User')}")
    return refusals


def _inspect_config(path: Path) -> dict[str, object]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(payload, list):
        if len(payload) != 1:
            raise ReleaseImageError("INSPECT_INPUT_INVALID")
        payload = payload[0]
    config = payload.get("Config") if isinstance(payload, dict) else None
    if not isinstance(config, dict):
        raise ReleaseImageError("INSPECT_INPUT_INVALID")
    return config


# --- check-runtime ---------------------------------------------------------------------


def _docker(*args: str) -> str:
    return subprocess.run(["docker", *args], check=True, capture_output=True, text=True).stdout


def check_runtime(container: str, url: str, port: str, expected_release_id: str, wait: float) -> dict[str, object]:
    deadline = time.monotonic() + wait
    body: dict[str, object] | None = None
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as response:  # noqa: S310 (local verification URL)
                if response.status == 200:
                    body = json.loads(response.read())
                    break
        except (urllib.error.URLError, OSError, ValueError):
            pass
        time.sleep(1)
    refusals: list[str] = []
    if body is None:
        refusals.append("RUNTIME_NOT_SERVING")
    elif body.get("release_id") != expected_release_id:
        refusals.append("RUNTIME_RELEASE_ID")
    inspected = json.loads(_docker("container", "inspect", container))[0]
    host = inspected.get("HostConfig", {})
    if host.get("ReadonlyRootfs") is not True:
        refusals.append("RUNTIME_ROOTFS_WRITABLE")
    if "/tmp" not in (host.get("Tmpfs") or {}):
        refusals.append("RUNTIME_TMPFS_MISSING")
    process = json.loads(
        _docker("exec", container, "/opt/venv/bin/python", "tools/ci/release_image.py", "probe", "--process")
    )
    if any(value != RUNTIME_UID for value in process["pid1_uid"] + process["pid1_gid"]) or not process["pid1_uid"]:
        refusals.append("RUNTIME_PROCESS_ROOT")
    if process["pid1_cmdline"] != inspected.get("Config", {}).get("Cmd"):
        refusals.append("RUNTIME_PROCESS_NOT_START_DEFINITION")
    if process["app_write"] != "EROFS":
        refusals.append(f"RUNTIME_APP_WRITE:{process['app_write']}")
    logs = subprocess.run(["docker", "logs", container], check=True, capture_output=True, text=True)
    listening = f"Listening at: http://0.0.0.0:{port}"
    if listening not in logs.stdout + logs.stderr:
        refusals.append("RUNTIME_BIND")
    if refusals:
        raise ReleaseImageError(",".join(refusals))
    return {
        "internal_version_status": 200,
        "release_id": body["release_id"] if body else None,
        "readonly_rootfs": True,
        "tmpfs": sorted((host.get("Tmpfs") or {}).keys()),
        "pid1_uid": process["pid1_uid"],
        "pid1_gid": process["pid1_gid"],
        "pid1_cmdline": process["pid1_cmdline"],
        "app_write": process["app_write"],
        "narrative_pack": process["narrative_pack"],
        "bind": listening,
    }


# --- record ----------------------------------------------------------------------------


def _validate_record(record: dict[str, str]) -> None:
    if tuple(sorted(record)) != RECORD_FIELDS:
        raise ReleaseImageError("RELEASE_METADATA_FIELDS")
    if not _IMAGE_REF.fullmatch(record["image"]):
        raise ReleaseImageError("RELEASE_METADATA_FORM:image")
    for field in ("lock_sha256", "packaged_manifest_sha256", "release_id"):
        if not _HEX64.fullmatch(record[field]):
            raise ReleaseImageError(f"RELEASE_METADATA_FORM:{field}")
    if not _HEX40.fullmatch(record["source_commit"]):
        raise ReleaseImageError("RELEASE_METADATA_FORM:source_commit")


def build_record(image: str, identity: dict[str, str], labels: dict[str, str], commit: str,
                 checkout: dict[str, str]) -> dict[str, str]:
    """The five-field record, each value computed independently, checked against the labels."""
    record = {
        "image": image,
        "lock_sha256": identity["lock_sha256"],
        "packaged_manifest_sha256": identity["packaged_manifest_sha256"],
        "release_id": identity["release_id"],
        "source_commit": commit,
    }
    _validate_record(record)
    for field in LABELLED_FIELDS:
        if labels.get(f"{LABEL_PREFIX}{field}") != record[field]:
            raise ReleaseImageError(f"RELEASE_METADATA_LABEL_MISMATCH:{field}")
    if labels.get("org.opencontainers.image.revision") != commit:
        raise ReleaseImageError("RELEASE_METADATA_LABEL_MISMATCH:org.opencontainers.image.revision")
    for field in ("lock_sha256", "packaged_manifest_sha256"):
        if checkout[field] != record[field]:
            raise ReleaseImageError(f"RELEASE_METADATA_CHECKOUT_MISMATCH:{field}")
    return record


def published_record(record: dict[str, str], published_image: str) -> dict[str, str]:
    _validate_record(record)
    built_digest = record["image"].rsplit("@", 1)[1]
    if not _IMAGE_REF.fullmatch(published_image) or published_image.rsplit("@", 1)[1] != built_digest:
        raise ReleaseImageError("PUBLISHED_DIGEST_MISMATCH")
    successor = {**record, "image": published_image}
    _validate_record(successor)
    return successor


# --- published-state -------------------------------------------------------------------


def classify_digest_result(returncode: int, stdout: str, stderr: str) -> tuple[str, str]:
    """Classify ``crane digest`` for build once: (state, digest)."""
    if returncode == 0:
        digest = stdout.strip()
        if re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
            return "published", digest
        raise ReleaseImageError("PUBLICATION_STATE_UNKNOWN")
    if any(code in stderr for code in _NOT_FOUND_CODES):
        return "absent", ""
    if any(code in stderr for code in _UNREADABLE_CODES):
        # A token that can write the package can read it: a denied read followed by a
        # successful push means the package did not exist; a denied push is P-3's refusal.
        return "absent-or-unreadable", ""
    raise ReleaseImageError("PUBLICATION_STATE_UNKNOWN")


# --- command line ----------------------------------------------------------------------


def _write(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("labels")
    probe = sub.add_parser("probe")
    kind = probe.add_mutually_exclusive_group(required=True)
    kind.add_argument("--installed", action="store_true")
    kind.add_argument("--identity", action="store_true")
    kind.add_argument("--process", action="store_true")
    start = sub.add_parser("check-start")
    start.add_argument("--inspect", type=Path, required=True)
    runtime = sub.add_parser("check-runtime")
    runtime.add_argument("--container", required=True)
    runtime.add_argument("--url", required=True)
    runtime.add_argument("--port", required=True)
    runtime.add_argument("--expect-release-id", required=True)
    runtime.add_argument("--wait", type=float, default=60.0)
    record = sub.add_parser("record")
    record.add_argument("--output", type=Path, required=True)
    record.add_argument("--image")
    record.add_argument("--inspect", type=Path)
    record.add_argument("--probe", type=Path)
    record.add_argument("--published")
    record.add_argument("--from", dest="source", type=Path)
    state = sub.add_parser("published-state")
    state.add_argument("reference")
    args = parser.parse_args(argv)

    try:
        if args.command == "labels":
            print("\n".join(label_arguments(label_values())))
        elif args.command == "probe":
            payload = probe_installed() if args.installed else probe_identity() if args.identity else probe_process()
            print(json.dumps(payload, sort_keys=True))
        elif args.command == "check-start":
            config = _inspect_config(args.inspect)
            refusals = check_start(config, definition_cmd((ROOT / CONTAINERFILE).read_text(encoding="utf-8")))
            if refusals:
                raise ReleaseImageError(",".join(refusals))
            print(json.dumps({"cmd": config["Cmd"], "entrypoint": config.get("Entrypoint"),
                              "user": config["User"]}, sort_keys=True))
        elif args.command == "check-runtime":
            print(json.dumps(check_runtime(args.container, args.url, args.port,
                                           args.expect_release_id, args.wait), sort_keys=True))
        elif args.command == "record":
            if args.published:
                if args.source is None:
                    raise ReleaseImageError("RELEASE_METADATA_ARGUMENTS")
                result = published_record(json.loads(args.source.read_text(encoding="utf-8")), args.published)
            else:
                if not (args.image and args.inspect and args.probe):
                    raise ReleaseImageError("RELEASE_METADATA_ARGUMENTS")
                labels = _inspect_config(args.inspect).get("Labels") or {}
                commit = _git("rev-parse", "HEAD").decode("ascii").strip()
                checkout = {
                    "lock_sha256": _sha256(_git("show", f"HEAD:{LOCK}")),
                    "packaged_manifest_sha256": _sha256(_git("show", f"HEAD:{MANIFEST}")),
                }
                identity = json.loads(args.probe.read_text(encoding="utf-8"))
                result = build_record(args.image, identity, labels, commit, checkout)
            payload = _canonical(result)
            _write(args.output, payload)
            sys.stdout.write(payload.decode("utf-8"))
        elif args.command == "published-state":
            completed = subprocess.run(["crane", "digest", args.reference], capture_output=True, text=True)
            state, digest = classify_digest_result(completed.returncode, completed.stdout, completed.stderr)
            print(f"{state} {digest}".rstrip())
    except ReleaseImageError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
