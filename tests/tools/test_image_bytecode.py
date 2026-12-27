"""Owner test of tools/ci/image_bytecode.py (HDE-CRD-0006 WU-PR-11).

The five faults and the two valid forms are real files, made with ``py_compile``,
and each verdict is compared with what this interpreter does when it imports the
file.  The six processes are the real ones, started from this checkout.  The
image itself is checked by ``.github/workflows/image-build.yml``.
"""

from __future__ import annotations

import importlib.util
import os
import py_compile
import re
import subprocess
import sys
from pathlib import Path

import pytest

from tools.bench import surfaces
from tools.ci import image_bytecode as tool

ROOT = Path(__file__).resolve().parents[2]
GOVERNED = [cls.name for cls in surfaces.UNIT_CLASSES if cls.kind == "governed_surface"]
MODE = py_compile.PycInvalidationMode
#: Imports one module and prints its value and whether Python had to compile the source.
IMPORT = """
import sys
compiled = []
sys.addaudithook(lambda event, args: event == "compile" and compiled.append(str(args[1])))
import subject
print(subject.VALUE, any(name.endswith("subject.py") for name in compiled))
"""


def _missing(source: Path, cached: Path) -> None:
    cached.unlink()


def _another_time(source: Path, cached: Path) -> None:
    os.utime(source, (1_000_000_000, 1_000_000_000))


def _another_size(source: Path, cached: Path) -> None:
    before = source.stat()
    source.write_text("VALUE = 'new source'\n", encoding="utf-8")
    os.utime(source, (before.st_atime, before.st_mtime))


def _changed_after_hashing(source: Path, cached: Path) -> None:
    py_compile.compile(str(source), invalidation_mode=MODE.CHECKED_HASH)
    source.write_text("VALUE = 'new'\n", encoding="utf-8")


def _another_interpreters_name(source: Path, cached: Path) -> None:
    cached.rename(cached.with_name("subject.cpython-312.pyc"))


def _another_interpreters_content(source: Path, cached: Path) -> None:
    magic_312 = (3531).to_bytes(2, "little") + b"\r\n"
    cached.write_bytes(magic_312 + cached.read_bytes()[4:])


def _unchecked(source: Path, cached: Path) -> None:
    py_compile.compile(str(source), invalidation_mode=MODE.UNCHECKED_HASH)
    source.write_text("VALUE = 'new'\n", encoding="utf-8")


def _by_time_and_size(source: Path, cached: Path) -> None:
    pass


def _by_hash(source: Path, cached: Path) -> None:
    py_compile.compile(str(source), invalidation_mode=MODE.CHECKED_HASH)
    os.utime(source, (1_000_000_000, 1_000_000_000))


@pytest.mark.parametrize(("change", "fault", "python"), [
    (_by_time_and_size, None, "old False"),
    (_by_hash, None, "old False"),
    (_missing, "MISSING", "old True"),
    (_another_time, "STALE", "old True"),
    (_another_size, "STALE", "new source True"),
    (_changed_after_hashing, "STALE", "new True"),
    (_another_interpreters_name, "OTHER_INTERPRETER", "old True"),
    (_another_interpreters_content, "OTHER_INTERPRETER", "old True"),
    (_unchecked, "UNCHECKED", "old False"),  # the danger of this form: the new source is never seen
], ids=lambda value: value.__name__.strip("_") if callable(value) else "")
def test_each_fault_is_named_and_agrees_with_what_python_does(tmp_path: Path, change, fault, python: str) -> None:
    source = tmp_path / "subject.py"
    source.write_text("VALUE = 'old'\n", encoding="utf-8")
    cached = Path(py_compile.compile(str(source), invalidation_mode=MODE.TIMESTAMP))
    assert cached == Path(importlib.util.cache_from_source(str(source)))
    change(source, cached)
    assert tool.fault(str(source)) == fault
    done = subprocess.run([sys.executable, "-B", "-c", IMPORT], cwd=tmp_path, capture_output=True, text=True, check=True)
    assert done.stdout.strip() == python


def test_bytecode_the_user_may_not_read_is_a_fault(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = tmp_path / "subject.py"
    source.write_text("VALUE = 1\n", encoding="utf-8")
    py_compile.compile(str(source))

    def refuse(self: Path) -> bytes:
        raise PermissionError(13, "Permission denied", str(self))

    monkeypatch.setattr(Path, "read_bytes", refuse)  # the test may run as root, which reads everything
    assert tool.fault(str(source)) == "UNREADABLE"


def test_a_module_loaded_only_in_a_forked_worker_or_dropped_again_is_recorded(tmp_path: Path) -> None:
    (tmp_path / "parent_only.py").write_text("", encoding="utf-8")
    (tmp_path / "worker_only.py").write_text("", encoding="utf-8")
    (tmp_path / "forking.py").write_text(
        "import os, sys\n"
        "import parent_only\n"
        "del sys.modules['parent_only']\n"
        "if os.fork() == 0:\n"
        "    import worker_only\n"
        "    os._exit(0)\n"  # as abruptly as a killed worker: nothing is left to run at exit
        "os.wait()\n",
        encoding="utf-8",
    )
    record = tmp_path / "record"
    command = tool._command(record, "forking", [])
    subprocess.run(command, cwd=ROOT, env={**tool.RAILS, "PYTHONPATH": str(tmp_path)}, check=True)
    parent, worker = sorted(tool._read(record).values(), key=len, reverse=True)
    assert str(tmp_path / "worker_only.py") in worker and str(tmp_path / "worker_only.py") not in parent
    assert {str(tmp_path / "parent_only.py"), str(tmp_path / "forking.py")} <= parent


@pytest.fixture(scope="module")
def processes(tmp_path_factory: pytest.TempPathFactory) -> dict[str, dict[int, set[str]]]:
    scratch = tmp_path_factory.mktemp("records")
    starts = {"service": tool.service, "command_line": tool.command_line,
              **{unit: (lambda record, unit=unit: tool.bench_surface(record, unit)) for unit in GOVERNED}}
    found = {}
    for name, start in starts.items():
        count = start(scratch / name)
        found[name] = tool._read(scratch / name)
        assert len(found[name]) == count == (3 if name == "service" else 1), name
    return found


def test_it_looks_inside_the_workers_the_command_line_and_every_bench_child(processes: dict) -> None:
    files = {name: {os.path.relpath(path, ROOT) for path in set().union(*by.values())} for name, by in processes.items()}
    in_workers = {"adapter/factory.py", "adapter/http_reader.py", "engine/compat/compute.py"}
    workers = [{os.path.relpath(path, ROOT) for path in paths} for paths in processes["service"].values()]
    assert sum(in_workers <= paths for paths in workers) == 2 and sum(not in_workers & paths for paths in workers) == 1
    assert any(path.endswith("site-packages/psycopg/__init__.py") for path in files["service"])
    assert {"engine/cli/__main__.py", "engine/cli/main.py", "engine/compat/compute.py"} <= files["command_line"]
    needs = {"compat_engine_core": "engine/compat/compute.py", "presenter_emission": "engine/presenter/emitter.py",
             "reader_dev_harness": "adapter/http_reader.py", "narrative_selection_router": "engine/narratives/router.py"}
    assert set(needs) == set(GOVERNED)
    for unit, path in needs.items():
        assert {path, "tools/bench/child.py", "tools/bench/surfaces.py"} <= files[unit], unit
    # No exemption: the check's own file is judged like any other.
    assert all("tools/ci/image_bytecode.py" in found for found in files.values())


def test_the_image_definition_compiles_every_code_directory_that_is_loaded(processes: dict) -> None:
    text = (ROOT / "ci/image/Containerfile").read_text(encoding="utf-8")
    compiled = set(re.findall(r" /app/([a-z_]+)", re.search(r"^RUN .*compileall(?:.*\\\n)*.*$", text, re.M)[0]))
    loaded = {Path(path).relative_to(ROOT).parts[0] for by in processes.values() for path in set().union(*by.values())
              if Path(path).is_relative_to(ROOT) and "site-packages" not in path}
    assert loaded and loaded <= compiled
    assert all((ROOT / name).is_dir() for name in compiled)  # compileall accepts a missing directory


def test_check_refuses_exactly_the_faults_it_found(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    good, bad = tmp_path / "good.py", tmp_path / "bad.py"
    for path in (good, bad):
        path.write_text("", encoding="utf-8")
    py_compile.compile(str(good))

    def start(record: Path, *_unit: str) -> int:
        record.write_text("".join(f"7 {path}\n" for path in loads), encoding="utf-8")
        return 1

    for name in ("service", "command_line", "bench_surface"):
        monkeypatch.setattr(tool, name, start)
    names = ["service", "command_line", *GOVERNED]
    loads = [good]
    assert tool.check() == (
        [*(f"IMAGE_BYTECODE:LOADED:{name}:processes=1:modules=1" for name in names), "IMAGE_BYTECODE:PASS:1"], 0)
    loads = [good, bad]
    assert tool.check() == (
        [*(f"IMAGE_BYTECODE:LOADED:{name}:processes=1:modules=2" for name in names),
         f"IMAGE_BYTECODE:MISSING:{bad}", "IMAGE_BYTECODE:FAIL:1"], 1)


def test_a_process_that_does_not_do_its_work_is_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(tool, "CHARTS", (tool.CHARTS[0], "fixtures/charts/absent.json"))
    with pytest.raises(tool.Refused, match="^command_line:exit_"):
        tool.command_line(tmp_path / "record")
    monkeypatch.setattr(tool, "check", lambda: (_ for _ in ()).throw(tool.Refused("service:not_started")))
    assert tool.main([]) == 2 and capsys.readouterr().out == "IMAGE_BYTECODE:REFUSED:service:not_started\n"
