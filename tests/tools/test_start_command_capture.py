"""Owner test of tools/ci/start_command_capture.py (HDE-EPIC044 WU-PR-10).

Acceptance item 1: a test finds exactly one tracked start definition for the
service, and a planted second declaration of each form is found (non-vacuity).
Records (Evidence Index rows, the classifier's historical prefixes) and documents
are not declarations. Acceptance item 2: the capture equals the image
definition's start, contains no install step, and its check passes. The four
removed declarations are absent; the classifier registers their deletion with
this test.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from engine.stable.sercanon import serialize
from tools.ci import release_image
from tools.ci import start_command_capture as tool

ROOT = Path(__file__).resolve().parents[2]
REMOVED = ("Procfile", "validation/service_cmd.txt", "adapter/gunicorn.conf.py", "scripts/start_web.sh")
CONTAINERFILE_TEXT = (ROOT / release_image.CONTAINERFILE).read_text(encoding="utf-8")
CMD_LINE = next(line for line in CONTAINERFILE_TEXT.splitlines() if line.startswith("CMD "))


def _tree(tmp_path: Path, files: dict[str, str]) -> Path:
    """A minimal tree: the Index, the hook module and the given files."""

    (tmp_path / "docs/evidence").mkdir(parents=True)
    shutil.copy(ROOT / tool.INDEX, tmp_path / tool.INDEX)
    (tmp_path / "adapter").mkdir()
    shutil.copy(ROOT / "adapter/probe_hooks.py", tmp_path / "adapter/probe_hooks.py")
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    return tmp_path


def _definition_tree(tmp_path: Path, containerfile: str = CONTAINERFILE_TEXT, **files: str) -> tuple[Path, list[str]]:
    root = _tree(tmp_path, {release_image.CONTAINERFILE: containerfile, **files})
    return root, [release_image.CONTAINERFILE, *files]


def test_exactly_one_tracked_start_definition():
    assert tool.start_definitions(ROOT, tool.tracked_paths(ROOT)) == [tool.DEFINITION]
    for removed in REMOVED:
        assert not (ROOT / removed).exists(), removed


@pytest.mark.parametrize(
    ("path", "text", "form"),
    [
        ("Procfile", "web: python -m gunicorn 'adapter.factory:create_app()' --bind 0.0.0.0:$PORT\n", "platform_start_file"),
        ("gunicorn.conf.py", "workers = 2\n", "gunicorn_configuration"),
        ("adapter/gunicorn.conf.py", 'bind = "0.0.0.0:8080"\nworkers = 1\n', "gunicorn_configuration"),
        ("scripts/start_web.sh", "#!/usr/bin/env bash\nset -euo pipefail\nexec gunicorn 'adapter.factory:create_app()'\n", "launcher"),
        ("validation/service_cmd.txt", "python -m gunicorn 'adapter.factory:create_app()' --workers 2\n", "command_file"),
        ("deploy/Dockerfile", 'FROM python:3.12\nCMD ["gunicorn", "adapter.factory:create_app()"]\n', "image_definition"),
        ("railway.json", '{"deploy": {"startCommand": "gunicorn adapter.factory:create_app()"}}\n', "platform_start_file"),
    ],
)
def test_a_planted_second_declaration_is_found(tmp_path, path, text, form):
    root, paths = _definition_tree(tmp_path, **{path: text})
    assert tool.start_definitions(root, paths) == sorted([tool.DEFINITION, (path, form)])
    assert tool.run("check", root=root, paths=paths) == (
        1, [f"{tool.PREFIX}FAIL:START_DEFINITION_COUNT:" + ",".join(sorted([release_image.CONTAINERFILE, path]))]
    )


def test_records_and_documents_are_not_declarations(tmp_path):
    capture_bytes = (ROOT / tool.CAPTURE).read_text(encoding="utf-8")
    files = {
        ".audit_src/adapter/gunicorn.conf.py": 'bind = "0.0.0.0:8080"\n',
        tool.CAPTURE: capture_bytes,
        "docs/RUN_NOTES.md": "python -m gunicorn 'adapter.factory:create_app()'\n",
    }
    root = _tree(tmp_path, files)
    assert tool.start_definitions(root, list(files)) == []
    # The same bytes at a path that is not an Index row are a command file:
    # the capture is excluded because it is indexed, not because of its content.
    copy = _tree(tmp_path / "copy", {"artifacts/proofs/other_capture.txt": capture_bytes})
    assert tool.start_definitions(copy, ["artifacts/proofs/other_capture.txt"]) == [
        ("artifacts/proofs/other_capture.txt", "command_file")
    ]


def test_capture_equals_the_definition_and_its_check_passes():
    argv = release_image.definition_cmd(CONTAINERFILE_TEXT)
    data = (ROOT / tool.CAPTURE).read_bytes()
    assert data == serialize(argv, sort_keys=True)
    assert json.loads(data) == argv
    assert data.endswith(b"]\n") and data.count(b"\n") == 1
    assert argv[argv.index("--config") + 1] == "python:adapter.probe_hooks"
    assert not any(token in part.lower() for part in argv for token in release_image.INSTALL_TOKENS)
    assert tool.run("check") == (0, [f"{tool.PREFIX}PASS"])
    assert tool.main(["--check"]) == 0


def test_the_hook_module_states_only_server_hooks():
    assert tool.config_settings(ROOT, release_image.definition_cmd(CONTAINERFILE_TEXT)) == {"adapter/probe_hooks.py": []}


@pytest.mark.parametrize(
    ("cmd_line", "files", "refusal"),
    [
        (
            'CMD ["/bin/sh", "-c", "python -m pip install -r requirements.txt && python -m gunicorn adapter.factory:create_app()"]',
            {},
            "START_NOT_EXEC_FORM",
        ),
        ("CMD python -m gunicorn 'adapter.factory:create_app()'", {}, "START_NOT_EXEC_FORM"),
        (
            'CMD ["/opt/venv/bin/python", "-m", "gunicorn", "adapter.factory:create_app()", "--bind", "0.0.0.0:$PORT"]',
            {},
            "START_CAPTURE_VALUE",
        ),
        (
            CMD_LINE,
            {"adapter/probe_hooks.py": 'bind = "0.0.0.0:8080"\n\ndef worker_exit(server, worker):\n    pass\n'},
            "START_CONFIG_STATES_SETTINGS:adapter/probe_hooks.py:bind",
        ),
    ],
)
def test_a_definition_that_is_not_a_single_clean_start_is_refused(tmp_path, cmd_line, files, refusal):
    root, paths = _definition_tree(tmp_path, CONTAINERFILE_TEXT.replace(CMD_LINE, cmd_line), **files)
    code, lines = tool.run("check", root=root, paths=paths)
    assert code == 1 and refusal in lines[0], lines


def test_an_install_step_an_entrypoint_and_a_second_cmd_are_refused(tmp_path):
    install = CMD_LINE.replace('"adapter.factory:create_app()"', '"adapter.factory:create_app()", "pip-install"')
    root, paths = _definition_tree(tmp_path / "install", CONTAINERFILE_TEXT.replace(CMD_LINE, install))
    assert "START_INSTALL_STEP:pip-install" in tool.run("check", root=root, paths=paths)[1][0]
    entry = CONTAINERFILE_TEXT.replace(CMD_LINE, 'ENTRYPOINT ["/bin/sh"]\n' + CMD_LINE)
    root, paths = _definition_tree(tmp_path / "entry", entry)
    assert "START_ENTRYPOINT_SET" in tool.run("check", root=root, paths=paths)[1][0]
    twice = CONTAINERFILE_TEXT.replace(CMD_LINE, CMD_LINE + "\n" + CMD_LINE)
    root, paths = _definition_tree(tmp_path / "twice", twice)
    assert "START_DEFINITION_COUNT" in tool.run("check", root=root, paths=paths)[1][0]


def test_write_refuses_a_symlinked_target_and_writes_the_capture(tmp_path):
    root, paths = _definition_tree(tmp_path)
    target = root / tool.CAPTURE
    target.parent.mkdir(parents=True)
    target.symlink_to(root / "elsewhere.txt")
    assert tool.run("write", root=root, paths=paths) == (1, [f"{tool.PREFIX}FAIL:CAPTURE_TARGET_NOT_REGULAR"])
    assert not (root / "elsewhere.txt").exists()
    target.unlink()
    assert tool.run("write", root=root, paths=paths) == (0, [f"{tool.PREFIX}WRITTEN"])
    assert target.read_bytes() == (ROOT / tool.CAPTURE).read_bytes()


def test_cli_requires_exactly_one_mode():
    with pytest.raises(SystemExit):
        tool.main([])
    with pytest.raises(SystemExit):
        tool.main(["--check", "--write"])
