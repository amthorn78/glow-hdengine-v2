"""Owner tests of tools/ops/internal_version_artifacts.py (HDE-EPIC044 WU-PR-07).

The tool captures /internal/version from the production factory in one process,
verifies every invariant on the rendered bytes, couples the six served fields to
their governing sources, and writes (--write) or compares (--check) the
eight-file bundle. A failing run writes nothing and prints no passed check.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ci.checks import classify_ci_changes as classifier  # noqa: E402
from tools.evidence import regenerate_identity_closure as closure  # noqa: E402
from tools.ops import internal_version_artifacts as tool  # noqa: E402

TOOL_PATH = "tools/ops/internal_version_artifacts.py"
OWNER_TEST = "tests/tools/test_internal_version_artifacts.py"
INTEGRITY_TEST = "tests/evidence/test_internal_version_manifest_captures.py"
CLOSED_RAILS = {"LC_ALL": "C", "LANG": "C", "TZ": "UTC", "SAFE_MODE": "1", "ALLOW_NETWORK": "0"}

# The bytes the repository tracked under artifacts/ops/internal_version/ until this
# unit (main 9438d1e5): the frozen capture with build_commit 9479d28, the superseded
# release_id and the forbidden "ETag: <absent>" placeholder line.
STALE_BODY = (
    b'{"engine_tag":"hdengine@prod","build_commit":"9479d28",'
    b'"invocation_tag":"INV-f2ac55d77ce9aacc",'
    b'"invocation_sha256":"3f119e727a2a1f8a5332fe8f159321ea5274988e6a05633103fe0a5ae42c6e69",'
    b'"emitter_sha256":"c828effe645deae150593adbc90589f67141ab20fab1e719171cd8effad9bc19",'
    b'"release_id":"12523fec11d4f0ff375bbc7e0d88352a6f3beb07f3a74cecfae901307bbb6e5c"}\n'
)
STALE_GET_CAPTURE = (
    b"HTTP/1.0 200 OK\n"
    b"Cache-Control: no-store\n"
    b"Content-Length: 347\n"
    b"Content-Type: application/json; charset=utf-8\n"
    b"ETag: <absent>\n"
    b"Body-Length: 347 bytes\n"
)
STALE_HEAD_CAPTURE = (
    b"HTTP/1.0 200 OK\n"
    b"Cache-Control: no-store\n"
    b"Content-Length: 347\n"
    b"Content-Type: application/json; charset=utf-8\n"
    b"ETag: <absent>\n"
    b"Body-Length: 0 bytes\n"
)
# The build_commit production served before HDE-CRD-0004 (Specification E-11), in
# its full form, and the stale bundle's emitter digest and release_id.
E11_BUILD_COMMIT = "9479d284b6096836f3387beaeb10d5c4245bf63a"
MUTATIONS = {
    "engine_tag": "hdengine@dev",
    "build_commit": E11_BUILD_COMMIT,
    "invocation_tag": "INV-0000000000000000",
    "invocation_sha256": hashlib.sha256(b"INV-0000000000000000").hexdigest(),
    "emitter_sha256": "c828effe645deae150593adbc90589f67141ab20fab1e719171cd8effad9bc19",
    "release_id": "12523fec11d4f0ff375bbc7e0d88352a6f3beb07f3a74cecfae901307bbb6e5c",
}


@pytest.fixture(autouse=True)
def _closed_rails(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in CLOSED_RAILS.items():
        monkeypatch.setenv(key, value)


def _snapshot(directory: Path) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in sorted(directory.iterdir())}


def _run(capsys: pytest.CaptureFixture[str], argv: list[str], **kwargs: object) -> tuple[int, str, str]:
    code = tool.main(argv, **kwargs)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def _replace_get_run2(capture: tool.Capture, record: tool.Record) -> tool.Capture:
    return tool.Capture(records=capture.records[:-1] + (record,))


def _independent_manifest_identity() -> tuple[dict, bytes]:
    raw = (ROOT / "catalog/manifest.json").read_bytes()
    manifest = json.loads(raw)
    canonical = json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return manifest, (canonical + "\n").encode("utf-8")


# 1. The posture on the production factory (criterion 1).
def test_production_factory_posture_and_header_grammar() -> None:
    captured = tool.capture(tool.build_app())
    result = tool.verify(captured, ROOT)
    assert result.passed, result.failures()
    files = tool.render(captured, result)
    assert tuple(files) == tool.OUTPUT_NAMES
    body = files["body_get.json"]
    expected = (
        "HTTP/1.1 200 OK\n"
        "Cache-Control: no-store\n"
        f"Content-Length: {len(body)}\n"
        "Content-Type: application/json; charset=utf-8\n"
    ).encode("ascii")
    for name in tool.HEADER_NAMES.values():
        assert files[name] == expected, name
    for name, data in files.items():
        assert b"ETag" not in data, name
        assert b"<absent>" not in data, name
        assert b"Body-Length" not in data, name
        assert b"Last-Modified" not in data, name
    assert files["body_get.sha256"] == (hashlib.sha256(body).hexdigest() + "\n").encode("ascii")
    log = files["two_run_identity.log"].decode("ascii").splitlines()
    assert len(log) == 41
    assert [line for line in log if line.startswith("check ")] == [
        f"check {name}:PASS" for name in tool.CHECK_NAMES
    ]
    assert log[-2:] == ["coupling:PASS", "summary:PASS"]
    assert "determinism_pins_ref:audit/gates/determinism/env_pins.log" in log
    manifest = json.loads(files["request_chain_manifest.json"])
    assert manifest["manifest_version"] == 2
    assert manifest["target"] == {
        "factory": "adapter.factory:create_app",
        "instances": 1,
        "transport": "in-process-wsgi-test-client",
        "url": "http://localhost/internal/version",
    }
    assert [step["name"] for step in manifest["steps"]] == list(tool.STEP_NAMES)
    assert all(step["response"] == {"redirects": 0, "status": 200} for step in manifest["steps"])


# 2. Two runs from two application instances render the same bytes (criterion 4).
def test_two_runs_render_byte_identical_bundles() -> None:
    first = tool.capture(tool.build_app())
    second = tool.capture(tool.build_app())
    first_result = tool.verify(first, ROOT)
    second_result = tool.verify(second, ROOT)
    assert first_result.passed and second_result.passed
    assert first_result.run_digests[0] == first_result.run_digests[1]
    assert tool.render(first, first_result) == tool.render(second, second_result)


# 3. Coupling compares with the governing sources, never with a stored copy (criterion 2).
def test_coupling_sources_are_the_governing_sources() -> None:
    from engine.runtime import identity

    captured = tool.capture(tool.build_app())
    result = tool.verify(captured, ROOT)
    manifest, canonical = _independent_manifest_identity()
    assert (ROOT / "catalog/manifest.json").read_bytes() == canonical
    invocation = json.loads((ROOT / "artifacts/invocation.json").read_bytes())["invocation"]
    expected = {
        "engine_tag": identity._STATIC_IDENTITY["engine_tag"],
        "build_commit": manifest["build_commit"],
        "invocation_tag": invocation["tag"],
        "invocation_sha256": hashlib.sha256(invocation["tag"].encode("utf-8")).hexdigest(),
        "emitter_sha256": manifest["emitter_sha256"],
        "release_id": hashlib.sha256(canonical).hexdigest(),
    }
    assert [coupling.field_name for coupling in result.couplings] == list(tool.FIELDS)
    for coupling in result.couplings:
        assert coupling.passed, coupling
        assert coupling.source == tool.COUPLING_SOURCES[coupling.field_name]
        assert coupling.expected == expected[coupling.field_name]
        assert "artifacts/identity/" not in coupling.source
        assert "artifacts/math/" not in coupling.source


def test_the_stale_tracked_body_fails_coupling() -> None:
    captured = tool.capture(tool.build_app())
    stale = tool.Capture(
        records=tuple(
            dataclasses.replace(record, body=STALE_BODY) if record.step.method == "GET" else record
            for record in captured.records
        )
    )
    result = tool.verify(stale, ROOT)
    failed = {coupling.field_name for coupling in result.couplings if not coupling.passed}
    assert failed == {"build_commit", "emitter_sha256", "release_id"}
    assert not result.passed


# 4. A mutated served field fails coupling and yields no passed line (criterion 3; AC-07).
@pytest.mark.parametrize("field_name", tool.FIELDS)
def test_a_mutated_served_field_fails_and_writes_nothing(
    field_name: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    from engine.runtime import identity

    mutated = dataclasses.replace(identity._IDENTITY, **{field_name: MUTATIONS[field_name]})
    monkeypatch.setattr(identity, "_IDENTITY", mutated)
    code, out, err = _run(capsys, ["--write"], artifact_dir=tmp_path)
    assert code == 1
    assert out == f"INTERNAL_VERSION_EVIDENCE:FAIL:coupling {field_name}\n"
    assert f"failed coupling {field_name}: " in err
    assert "PASS" not in out + err
    assert list(tmp_path.iterdir()) == []


# 5. A second target, a redirect and an unbound tree each fail (criterion 3; R-2).
def test_a_second_target_fails_target_single(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    captured = tool.capture(tool.build_app())
    other = tool.capture_step(tool.build_app(), tool.STEPS[-1])
    composed = _replace_get_run2(captured, other)
    result = tool.verify(composed, ROOT)
    assert not result.checks["target_single"]
    monkeypatch.setattr(tool, "capture", lambda app: composed)
    code, out, err = _run(capsys, ["--write"], artifact_dir=tmp_path)
    assert (code, out) == (1, "INTERNAL_VERSION_EVIDENCE:FAIL:check target_single\n")
    assert "PASS" not in out + err
    assert list(tmp_path.iterdir()) == []


def test_a_redirected_capture_fails(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    app = tool.build_app()
    captured = tool.capture(app)
    # A doubled slash, as a base URL with a trailing slash joined to the path gives;
    # the production factory answers it with a 308 redirect.
    redirected = tool.capture_step(app, tool.Step("get_run2", "GET", "/internal//version"))
    assert redirected.status_code == 308
    composed = _replace_get_run2(captured, redirected)
    result = tool.verify(composed, ROOT)
    for name in ("target_single", "no_redirect", "get_run2_status_200"):
        assert not result.checks[name], name
    monkeypatch.setattr(tool, "capture", lambda app_: composed)
    code, out, err = _run(capsys, ["--check"], artifact_dir=tmp_path)
    assert (code, out) == (1, "INTERNAL_VERSION_EVIDENCE:FAIL:check target_single\n")
    assert "PASS" not in out + err


def test_modules_outside_the_tree_fail_root_binding(tmp_path: Path) -> None:
    captured = tool.capture(tool.build_app())
    result = tool.verify(captured, tmp_path)
    assert not result.checks["target_root_bound"]
    assert result.failures()[0][0] == "check target_root_bound"
    assert not result.passed


# 6. A tooling failure writes nothing and prints no passed line (criterion 3).
def test_missing_closed_rails_is_a_tooling_failure(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.delenv("TZ")
    code, out, err = _run(capsys, ["--write"], artifact_dir=tmp_path)
    assert (code, out) == (2, "INTERNAL_VERSION_EVIDENCE:FAIL_TOOLING:env_pins\n")
    assert "PASS" not in out + err
    assert list(tmp_path.iterdir()) == []


def test_a_factory_failure_is_a_tooling_failure(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    import adapter.factory

    def _refuse() -> None:
        raise RuntimeError("factory unavailable")

    monkeypatch.setattr(adapter.factory, "create_app", _refuse)
    code, out, err = _run(capsys, ["--write"], artifact_dir=tmp_path)
    assert (code, out) == (2, "INTERNAL_VERSION_EVIDENCE:FAIL_TOOLING:capture\n")
    assert "PASS" not in out + err
    assert list(tmp_path.iterdir()) == []


# 7. Two consecutive GETs that differ fail the two-run identity (criterion 4).
def test_differing_runs_fail_two_run_identity(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    from engine.runtime import identity

    app = tool.build_app()
    captured = tool.capture(app)
    monkeypatch.setattr(
        identity, "_IDENTITY", dataclasses.replace(identity._IDENTITY, build_commit=E11_BUILD_COMMIT)
    )
    composed = _replace_get_run2(captured, tool.capture_step(app, tool.STEPS[-1]))
    result = tool.verify(composed, ROOT)
    assert all(result.checks.values())
    assert not result.two_run_passed
    monkeypatch.setattr(tool, "capture", lambda app_: composed)
    code, out, err = _run(capsys, ["--write"], artifact_dir=tmp_path)
    assert (code, out) == (1, "INTERNAL_VERSION_EVIDENCE:FAIL:two_run_identity\n")
    assert "PASS" not in out + err
    assert list(tmp_path.iterdir()) == []


# 8. The check mode compares byte for byte and writes nothing.
def test_check_mode_compares_bytes_and_writes_nothing(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    assert _run(capsys, ["--write"], artifact_dir=tmp_path)[:2] == (0, "INTERNAL_VERSION_EVIDENCE:WRITTEN\n")
    assert sorted(path.name for path in tmp_path.iterdir()) == sorted(tool.OUTPUT_NAMES)
    assert _run(capsys, ["--check"], artifact_dir=tmp_path)[:2] == (0, "INTERNAL_VERSION_EVIDENCE:CURRENT\n")
    head = tmp_path / "headers_head.txt"
    flipped = bytearray(head.read_bytes())
    flipped[0] ^= 0x01
    head.write_bytes(bytes(flipped))
    before = _snapshot(tmp_path)
    code, out, _ = _run(capsys, ["--check"], artifact_dir=tmp_path)
    assert (code, out) == (1, "INTERNAL_VERSION_EVIDENCE:STALE:headers_head.txt\n")
    assert _snapshot(tmp_path) == before
    (tmp_path / "two_run_identity.log").unlink()
    code, out, _ = _run(capsys, ["--check"], artifact_dir=tmp_path)
    assert (code, out) == (1, "INTERNAL_VERSION_EVIDENCE:STALE:headers_head.txt,two_run_identity.log\n")


# 9. The placeholder the repository carried until this unit is rejected.
def test_the_stale_absent_placeholder_capture_is_rejected() -> None:
    get_status, get_headers = tool.parse_header_capture(STALE_GET_CAPTURE)
    head_status, head_headers = tool.parse_header_capture(STALE_HEAD_CAPTURE)
    assert not tool.HEADER_RULES["etag_absent"](get_headers)
    assert not tool.HEADER_RULES["etag_absent"](head_headers)
    # Its Body-Length line is not a served header: HEAD and GET differ on it.
    assert head_headers != get_headers
    assert get_status == head_status == "HTTP/1.0 200 OK"
    captured = tool.capture(tool.build_app())
    rendered = tool.render_header_capture(captured.record("get"))
    assert tool.parse_header_capture(rendered)[0] == "HTTP/1.1 200 OK"


# 10. A symlinked target is refused before anything is written.
def test_a_symlinked_target_is_refused(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    outside = tmp_path / "outside.txt"
    outside.write_bytes(b"x\n")
    target = tmp_path / "bundle"
    target.mkdir()
    (target / "headers_head.txt").symlink_to(outside)
    code, out, _ = _run(capsys, ["--write"], artifact_dir=target)
    assert (code, out) == (2, "INTERNAL_VERSION_WRITE_REFUSED:headers_head.txt\n")
    assert [path.name for path in target.iterdir()] == ["headers_head.txt"]
    assert outside.read_bytes() == b"x\n"


# 11. No secret reaches an artifact or an output stream (C-08).
def test_no_secret_reaches_the_bundle(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    sentinel = "intver-secret-sentinel-7f3a"
    monkeypatch.setenv("ENGINE_SERVICE_TOKEN", sentinel)
    code, out, err = _run(capsys, ["--write"], artifact_dir=tmp_path)
    assert code == 0
    assert sentinel not in out + err
    for name, data in _snapshot(tmp_path).items():
        assert sentinel.encode("ascii") not in data, name
        assert b"Authorization" not in data, name


# 12. The identity closure's internal_version step runs this tool.
def test_the_identity_closure_step_runs_the_tool() -> None:
    step = next(item for item in closure.CLOSURE_STEPS if item.name == "internal_version")
    assert step.write == (TOOL_PATH, "--write")
    assert step.check == (TOOL_PATH, "--check")
    assert step.outputs == tool.OUTPUT_PATHS == closure.INTERNAL_VERSION_OUTPUTS
    assert step.write_env == ()


# 13. Importing the tool imports no application.
def test_import_has_no_side_effect() -> None:
    program = (
        "import sys\n"
        f"sys.path.insert(0, {str(ROOT)!r})\n"
        "import tools.ops.internal_version_artifacts\n"
        "assert not [name for name in sys.modules if name == 'adapter' or name.startswith('adapter.')]\n"
        "assert 'engine.runtime.identity' not in sys.modules\n"
    )
    subprocess.run([sys.executable, "-c", program], cwd=ROOT, check=True, timeout=60)


# 14. The classifier owns the tool and fails closed under tools/ops/.
def test_the_classifier_owns_the_ops_tool() -> None:
    tracked = sorted(
        path.relative_to(ROOT).as_posix()
        for path in (ROOT / "tools/ops").rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    )
    assert tracked == sorted(classifier._OPS_TOOL_TEST_OWNERS)
    assert classifier._OPS_TOOL_TEST_OWNERS[TOOL_PATH] == (OWNER_TEST, INTEGRITY_TEST)
    flags = classifier.classify_paths([TOOL_PATH]).flags
    assert {lane for lane in classifier.LANES if flags[lane]} == {"evidence", "release"}
    assert classifier.changed_test_targets(ROOT, (TOOL_PATH,)) == (INTEGRITY_TEST, OWNER_TEST)
    with pytest.raises(ValueError, match="CI_OPS_TOOL_OWNER_TEST_MISSING:tools/ops/notes.txt"):
        classifier._ops_tool_owner_targets(ROOT, "tools/ops/notes.txt")
    for source in ("engine/runtime/identity.py", "tools/evidence/regenerate_identity_closure.py"):
        assert OWNER_TEST in classifier.changed_test_targets(ROOT, (source,)), source
    assert OWNER_TEST in classifier._registered_owner_test_paths()
