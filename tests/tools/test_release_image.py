"""Owner test for tools/ci/release_image.py (HDE-EPIC044 WU-PR-02; HDE-COAG003.10).

Uses the repository's real image definition, manifest, lock and checkout. The
in-image probe is run in this process from the repository root, which is what
the image runs at ``/app``. Docker and the registry are not required: the
image workflow runs the Docker-facing checks on the built image. The
publication-state classification uses error lines crane 0.22.1 printed against
real registries.
"""
from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

import pytest

_BYTECODE = sys.dont_write_bytecode
sys.dont_write_bytecode = True
from tools.ci import release_image as tool  # noqa: E402
from tools.ci import requirements_lock as lock_tool  # noqa: E402

sys.dont_write_bytecode = _BYTECODE

ROOT = Path(__file__).resolve().parents[2]
CONTAINERFILE_TEXT = (ROOT / tool.CONTAINERFILE).read_text(encoding="utf-8")
DIGEST = "sha256:" + "0123456789abcdef" * 4


def _commit() -> str:
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True, capture_output=True,
                          text=True).stdout.strip()


def _labels(values: dict[str, str]) -> dict[str, str]:
    labels = {}
    for argument in tool.label_arguments(values):
        key, value = argument.removeprefix("--label=").split("=", 1)
        labels[key] = value
    return labels


def test_definition_cmd_is_the_exec_form_gunicorn_start() -> None:
    cmd = tool.definition_cmd(CONTAINERFILE_TEXT)
    assert cmd[:4] == ["/opt/venv/bin/python", "-m", "gunicorn", "adapter.factory:create_app()"]
    assert "--bind" not in cmd


def test_check_start_accepts_the_image_definition() -> None:
    cmd = tool.definition_cmd(CONTAINERFILE_TEXT)
    config = {"Entrypoint": None, "Cmd": list(cmd), "User": tool.RUNTIME_USER}
    assert tool.check_start(config, cmd) == []


def test_check_start_refuses_an_install_step_and_a_shell() -> None:
    cmd = tool.definition_cmd(CONTAINERFILE_TEXT)
    edited = ["/bin/sh", "-c", "python -m pip install -r requirements.txt && " + " ".join(cmd)]
    refusals = tool.check_start({"Entrypoint": None, "Cmd": edited, "User": tool.RUNTIME_USER}, cmd)
    assert "START_NOT_EXEC_FORM" in refusals
    assert any(refusal.startswith("START_INSTALL_STEP:") for refusal in refusals)
    assert "START_DEFINITION_MISMATCH" in refusals
    shell_form = CONTAINERFILE_TEXT.replace(
        next(line for line in CONTAINERFILE_TEXT.splitlines() if line.startswith("CMD ")),
        "CMD python -m gunicorn 'adapter.factory:create_app()'",
    )
    with pytest.raises(tool.ReleaseImageError, match="START_NOT_EXEC_FORM"):
        tool.definition_cmd(shell_form)


def test_check_start_refuses_a_root_user_and_an_entrypoint() -> None:
    cmd = tool.definition_cmd(CONTAINERFILE_TEXT)
    refusals = tool.check_start({"Entrypoint": ["/bin/sh"], "Cmd": list(cmd), "User": ""}, cmd)
    assert refusals == ["START_ENTRYPOINT_SET", "START_USER:"]


def test_release_id_equals_the_packaged_manifest_sha256() -> None:
    identity = tool.probe_identity()
    manifest = (ROOT / tool.MANIFEST).read_bytes()
    assert identity["packaged_manifest_sha256"] == hashlib.sha256(manifest).hexdigest()
    assert identity["release_id"] == identity["packaged_manifest_sha256"]
    assert identity["lock_sha256"] == hashlib.sha256((ROOT / tool.LOCK).read_bytes()).hexdigest()


def test_record_has_five_fields_and_equals_the_labels() -> None:
    identity = tool.probe_identity()
    commit = _commit()
    values = {**{field: identity[field] for field in ("lock_sha256", "packaged_manifest_sha256", "release_id")},
              "source_commit": commit}
    labels = _labels(values)
    assert labels["org.opencontainers.image.source"] == tool.SOURCE_URL
    checkout = {field: identity[field] for field in ("lock_sha256", "packaged_manifest_sha256")}
    record = tool.build_record(f"localhost:5000/glow-hdengine-v2@{DIGEST}", identity, labels, commit, checkout)
    assert tuple(sorted(record)) == tool.RECORD_FIELDS
    assert record["source_commit"] == commit
    payload = tool._canonical(record)
    assert payload.endswith(b"}\n") and payload.count(b"\n") == 1


def test_record_refuses_a_label_that_differs_from_the_image() -> None:
    identity = tool.probe_identity()
    commit = _commit()
    values = {**{field: identity[field] for field in ("lock_sha256", "packaged_manifest_sha256", "release_id")},
              "source_commit": commit}
    labels = _labels({**values, "release_id": "f" * 64})
    checkout = {field: identity[field] for field in ("lock_sha256", "packaged_manifest_sha256")}
    with pytest.raises(tool.ReleaseImageError, match="RELEASE_METADATA_LABEL_MISMATCH:release_id"):
        tool.build_record(f"localhost:5000/glow-hdengine-v2@{DIGEST}", identity, labels, commit, checkout)


def test_published_record_keeps_the_built_digest() -> None:
    identity = tool.probe_identity()
    record = {
        "image": f"localhost:5000/glow-hdengine-v2@{DIGEST}",
        "lock_sha256": identity["lock_sha256"],
        "packaged_manifest_sha256": identity["packaged_manifest_sha256"],
        "release_id": identity["release_id"],
        "source_commit": _commit(),
    }
    published = tool.published_record(record, f"ghcr.io/amthorn78/glow-hdengine-v2@{DIGEST}")
    assert published == {**record, "image": f"ghcr.io/amthorn78/glow-hdengine-v2@{DIGEST}"}
    with pytest.raises(tool.ReleaseImageError, match="PUBLISHED_DIGEST_MISMATCH"):
        tool.published_record(record, "ghcr.io/amthorn78/glow-hdengine-v2@sha256:" + "a" * 64)


def test_probe_installed_lists_the_environment_not_the_working_directory() -> None:
    listed = [tuple(pair) for pair in tool.probe_installed()["distributions"]]
    assert listed == lock_tool.current_distributions()


def test_published_state_classifies_cranes_registry_answers() -> None:
    digest = "sha256:" + "4a68d316" * 8
    assert tool.classify_digest_result(0, digest + "\n", "") == ("published", digest)
    manifest_unknown = (
        "Error: GET https://registry-1.docker.io/v2/library/python/manifests/does-not-exist-tag-zz: "
        "MANIFEST_UNKNOWN: manifest unknown; unknown tag=does-not-exist-tag-zz\n"
    )
    assert tool.classify_digest_result(1, "", manifest_unknown) == ("absent", "")
    denied = (
        "Error: GET https://ghcr.io/token?scope=repository%3Aamthorn78%2Fdoes-not-exist-hde-probe%3Apull"
        "&service=ghcr.io: DENIED: requested access to the resource is denied\n"
    )
    assert tool.classify_digest_result(1, "", denied) == ("absent-or-unreadable", "")
    refused = 'Error: Get "https://ghcr.io/v2/": dial tcp 140.82.112.33:443: connect: connection refused\n'
    with pytest.raises(tool.ReleaseImageError, match="PUBLICATION_STATE_UNKNOWN"):
        tool.classify_digest_result(1, "", refused)
