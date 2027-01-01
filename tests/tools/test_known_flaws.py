"""Owner test for tools/ci/known_flaws.py, its two workflows and tools/ci/served_releases.json
(HDE-CRD-0006 S05, WU-PR-09).

The answers of the database and the CVE service are recorded ones of 2026-12-31, shortened to the
fields that the tool reads. GitHub is a small stand-in that keeps issues in memory. It tests what
the tool decides, never that a notification arrives: WU-OPS-05 shows that on the real services.
"""
from __future__ import annotations

import contextlib
import functools
import http.client
import io
import json
import re
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

_BYTECODE = sys.dont_write_bytecode
sys.dont_write_bytecode = True
from ci.checks import classify_ci_changes as classifier  # noqa: E402
from tools.ci import known_flaws as tool  # noqa: E402

sys.dont_write_bytecode = _BYTECODE

ROOT = Path(__file__).resolve().parents[2]
#: The commit whose inventories the instruction lists. It stays in the history, whatever is promoted later.
MAIN = "79ef3564e1f2d77827302c4d130da2c0e5f8a246"
NOW = datetime(2027, 1, 2, 5, 20, tzinfo=timezone.utc)
OPS = "audit/ops/hde-crd-0006/wu-ops-02"
RECORDS = {
    ("cpython", "3.14.11"): [
        {"id": "CVE-2026-159501", "aliases": ["PSF-2026-57"]},
        {"id": "PSF-2026-54", "aliases": ["BIT-libpython-2026-147483", "CVE-2026-147483"]},
        {"id": "PSF-2026-56", "aliases": ["CVE-2026-19552"]},
        {"id": "PSF-2026-57", "aliases": ["CVE-2026-159501"]},
    ],
    ("cpython", "3.12.16"): [{"id": f"PSF-2026-{n}", "aliases": [cve]} for n, cve in (
        (47, "CVE-2026-103995"), (48, "CVE-2026-116566"), (49, "CVE-2026-107784"), (50, "CVE-2026-115559"),
        (51, "CVE-2026-115791"), (53, "CVE-2026-124249"), (55, "CVE-2026-16052"))],
    ("flask", "2.3.3"): [
        {"id": "GHSA-68rp-wp8r-4726", "aliases": ["CVE-2026-27205", "PYSEC-2026-2151"], "database_specific": {"severity": "LOW"}},
        {"id": "PYSEC-2026-2151", "aliases": ["CVE-2026-27205", "GHSA-68rp-wp8r-4726"]},
    ],
    ("gunicorn", "21.2.0"): [{"id": "GHSA-w3h3-4rj7-4ph4", "aliases": ["CVE-2024-1135"], "database_specific": {"severity": "HIGH"}}],
    ("cpython", "3.11.0"): [{"id": "PSF-2023-1", "aliases": ["CVE-2023-24329"]}],
}
WORDS = {"CVE-2026-147483": "MEDIUM", "CVE-2026-19552": "NONE", "CVE-2026-159501": "MEDIUM", "CVE-2026-103995": "LOW"}
TAGS = {"3.11.0", "3.12.16", "3.14.9", "3.14.10", "3.14.11"}
APP = {"KNOWN_FLAWS_APP_ID": "Iv1.test", "GITHUB_RUN_ID": "77"}


@pytest.fixture(scope="module")
def key() -> str:
    return subprocess.run(["openssl", "genrsa", "2048"], capture_output=True, text=True, check=True).stdout


_git_show = functools.lru_cache(maxsize=None)(tool.git_show)


class World:
    """The services, as the tool sees them, and the files at the recorded commit."""

    def __init__(self) -> None:
        self.records = {version: list(records) for version, records in RECORDS.items()}
        self.words: dict[str, object] = dict(WORDS)
        self.tags = set(TAGS)
        self.issues: list[dict] = []
        self.comments: list[tuple[int, str]] = []
        self.files: dict[str, str] = {}
        self.broken: dict[str, tuple[int, bytes]] = {}
        self.runs: list[dict] = []
        self.asked: list[tuple[str, str]] = []
        self.rated: list[str] = []
        self.tokens: set[str] = set()
        self.left_out: set[tuple[str, str]] = set()  # (method, field): what GitHub drops from a write without an error
        self.newest_first = True  # as GitHub lists issues
        self.lose: tuple[int, str] | None = None  # the write that fails, "before" or "after" it takes effect, or after which the run "stops"
        self.writes: list[str] = []
        self.closed: set[int] = set()  # by the job, not by a person

    def read(self, ref: str, path: str) -> str:
        if path in self.files and ref in ("HEAD", MAIN, "origin/main"):
            return self.files[path]
        if path == tool.SERVED:
            return json.dumps({e: {"release_metadata": f"{OPS}/release-metadata-candidate.json", "serving": f"{OPS}/{d}/attempt-1/serving-last.json"}
                               for e, d in (("production", "p1"), ("staging", "s1"))})
        return _git_show(MAIN if ref in ("HEAD", "origin/main") else ref, path)

    def http(self, url: str, body: object = None, token: str = "", method: str = "", tries: int = 2) -> tuple[int, bytes]:
        for part, answer in self.broken.items():
            if part in f"{method or ('POST' if body is not None else 'GET')} {url}":
                return answer
        if url == tool.OSV + "-drill":
            return 404, b"{}"
        if url == tool.OSV:
            package = body["package"]
            version = ("cpython", body["version"][1:]) if package["ecosystem"] == "GIT" else (package["name"], body["version"])
            self.asked.append(version)
            return 200, json.dumps({"vulns": self.records[version]} if self.records.get(version) else {}).encode()
        if url.startswith(tool.CVE):
            self.rated.append(url.removeprefix(tool.CVE))
            word = self.words.get(url.removeprefix(tool.CVE), "MEDIUM")
            return 200, json.dumps({"containers": {"cna": {"metrics": [{"format": "CVSS", "cvssV4_0": {"baseSeverity": word}}] if word else []}}}).encode()
        if "/actions/workflows/" in url:
            return 200, json.dumps({"workflow_runs": self.runs}).encode()
        assert url.startswith(tool.GITHUB)
        assert tries == (2 if body is None else 1)  # a repeated write could open a second alert
        self.tokens.add(token)
        path = url.removeprefix(tool.GITHUB)
        if path == "/app":
            return 200, b'{"slug": "glow-alerts"}'
        if path.endswith("/installation"):
            return 200, b'{"id": 5}'
        if path.endswith("/access_tokens"):
            assert body == {"repositories": ["glow-docs"], "permissions": {"issues": "write"}}
            return 201, b'{"token": "short-lived"}'
        if path == "/repos/amthorn78/glow-docs/labels":
            assert body == {"name": "security-alert"}
            return 422, b"{}"
        assert token == "short-lived" and path.startswith("/repos/amthorn78/glow-docs/issues")
        if method == "":
            if "/comments?" in path:
                number = int(path.split("/")[-2])
                entries = [{"user": {"login": "glow-alerts[bot]"}, "body": text} for at, text in self.comments if at == number]
            else:
                entries = [issue for issue in self.issues if {"name": tool.LABEL} in issue["labels"]][::-1 if self.newest_first else 1]
            page = int(re.search(r"&page=(\d+)", path)[1])
            return 200, json.dumps(entries[(page - 1) * 100: page * 100]).encode()
        self.writes.append(f"{method} {path} {sorted(body)}")
        lost = self.lose[1] if self.lose and self.lose[0] == len(self.writes) - 1 else ""
        if lost == "before":
            return 503, b""
        status, answer = self._write(path, body, method)
        if lost == "stops":
            raise KeyboardInterrupt
        return (0, b"") if lost == "after" else (status, json.dumps(answer).encode())

    def _write(self, path: str, body: dict, method: str) -> tuple[int, dict]:
        if path.endswith("/comments"):
            self.comments.append((int(path.split("/")[-2]), body["body"]))
            return 201, {}
        fields = {name: value for name, value in body.items() if (method, name) not in self.left_out}
        for name, key in (("assignees", "login"), ("labels", "name")):
            if name in fields:
                fields[name] = [{key: one} for one in fields[name]]
        if method == "POST":
            self.issues.append({"number": len(self.issues) + 1, "state": "open", "user": {"login": "glow-alerts[bot]"}, "assignees": [], "labels": [], **fields})
            return 201, self.issues[-1]
        issue = self.issues[int(path.split("/")[-1]) - 1]
        issue.update(fields)
        if "state" in fields:
            (self.closed.add if fields["state"] == "closed" else self.closed.discard)(issue["number"])
        return 200, issue

    def titles(self, state: str = "open") -> list[str]:
        return [issue["title"] for issue in self.issues if issue["state"] == state]


@pytest.fixture
def world() -> World:
    return World()


def _alerts(world: World, key: str, now: datetime = NOW, drill: str = "none") -> int:
    """One run. Whatever it met: closed without the job's mark means decided, so the job never leaves that behind."""
    try:
        return tool.alerts(drill, world.read, world.http, lambda: world.tags, now, {**APP, "KNOWN_FLAWS_APP_KEY": key})
    finally:
        left = [_facts(issue) for issue in world.issues if issue["number"] in world.closed and issue["state"] == "closed" and "Security alert" in issue["title"]]
        assert all(facts.get("gone") for facts in left), "the job closed an alert, and it reads as his decision"


def _check(world: World, against: str = "") -> int:
    return tool.check(against, world.read, world.http, lambda: world.tags)


# --- the versions -------------------------------------------------------------------------


def test_every_shipped_version_is_asked_for_once(world: World, capsys: pytest.CaptureFixture[str]) -> None:
    assert _check(world) == 0
    live = [version for version in world.asked if version not in tool.CONTROLS]
    assert len(live) == len(set(live)) == 20
    assert {("cpython", "3.14.11"), ("cpython", "3.12.16"), ("flask", "3.1.3"), ("flask", "2.3.3"), ("typing-extensions", "4.16.0"),
            ("psycopg", "3.2.13"), ("psycopg-binary", "3.2.13")} <= set(live)
    assert [version for version in world.asked if version in tool.CONTROLS] == list(tool.CONTROLS)
    out = capsys.readouterr().out
    assert "versions asked: 20 of 20, and 2 controls\nknown flaws: 11\nresult: flaws found\n" == out


def test_the_tracked_record_of_today_fits(world: World) -> None:
    """The real file, as it lies here. A promotion changes it, so no version is named."""
    def read(ref: str, path: str) -> str:
        return (ROOT / path).read_text(encoding="utf-8") if ref == "HEAD" else tool.git_show(ref, path)

    for environment in ("production", "staging"):
        assert len(tool.of_service(read, "HEAD", environment)) > 1
    assert set(json.loads((ROOT / tool.SERVED).read_text(encoding="utf-8"))) == {"production", "staging"}


def test_no_flaw_at_all_is_clean_and_the_same_version_in_two_places_is_asked_once(world: World, capsys: pytest.CaptureFixture[str]) -> None:
    for version in (("cpython", "3.14.11"), ("cpython", "3.12.16"), ("flask", "2.3.3")):
        world.records[version] = []
    assert _check(world) == 0
    assert capsys.readouterr().out.endswith("known flaws: 0\nresult: clean\n")
    assert world.asked.count(("click", "8.5.1")) == 1


# --- N-1 to N-10: red, named, never clean ---------------------------------------------------


def _lock(world: World) -> str:
    return world.read(MAIN, tool.LOCK)


def _change(world: World, path: str, **fields: object) -> None:
    world.files[path] = json.dumps({**json.loads(world.read(MAIN, path)), **fields})


def _answer(world: World, version: str, payload: dict) -> None:
    """The database gives this HTTP 200 answer about one version."""
    plain = world.http
    world.http = lambda url, body=None, *rest, **more: (  # type: ignore[method-assign]
        (200, json.dumps(payload).encode()) if url == tool.OSV and body["version"] == version else plain(url, body, *rest, **more))


def _break(case: str, world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    production = f"{OPS}/p1/attempt-1/serving-last.json"
    if case == "N-1 empty lock":
        world.files[tool.LOCK] = _lock(world).split("attrs==")[0]
    elif case == "N-1 lock of another Python":
        world.files[tool.LOCK] = _lock(world).replace("pip-compile with Python 3.14", "pip-compile with Python 3.13")
    elif case == "N-1 refused by the parser":
        world.files[tool.LOCK] = _lock(world).replace("flask==3.1.3", "flask>=3.1.3")
    elif case == "N-1 a name with an extra":
        from tools.ci import requirements_lock
        real = requirements_lock.parse_lock
        monkeypatch.setattr(requirements_lock, "parse_lock", lambda text: ({f"{n}[binary]" if n == "psycopg" else n: p for n, p in real(text)[0].items()}, real(text)[1]))
    elif case == "N-2 a version isn't asked":
        monkeypatch.setattr(tool, "questions", lambda shipped: sorted(shipped)[1:])
    elif case == "N-2 a version is asked twice":
        monkeypatch.setattr(tool, "questions", lambda shipped: sorted(shipped)[:-1] + sorted(shipped)[:1])
    elif case == "N-3 no record":
        world.files[tool.SERVED] = json.dumps({"staging": {}})
    elif case == "N-3 not PASS":
        _change(world, production, result="FAIL")
    elif case == "N-3 another digest":
        _change(world, production, deployed_digest="sha256:" + "0" * 64)
    elif case == "N-3 another environment":
        _change(world, production, environment="staging")
    elif case == "N-3 another commit":
        _change(world, f"{OPS}/release-metadata-candidate.json", source_commit=MAIN)
    elif case == "N-3 another count":
        _change(world, production, installed_set="INSTALLED_SET_OK:exact:16")
    elif case == "N-4 pins disagree":
        path = "tools/ci/requirements_lock.py"
        world.files[path] = world.read(MAIN, path).replace('PYTHON = "3.14.11"', 'PYTHON = "3.14.10"')
    elif case == "N-4 no such tag":
        world.tags.remove("3.12.16")
    elif case == "N-5 no answer":
        world.broken[tool.OSV] = (0, b"")
    elif case == "N-5 HTTP 503":
        world.broken[tool.OSV] = (503, b"")
    elif case == "N-6 no JSON":
        world.broken[tool.OSV] = (200, b"<html>")
    elif case == "N-6 another form":
        world.broken[tool.OSV] = (200, b'{"code": 3, "message": "invalid"}')
    elif case == "N-6 a record without a number":
        world.records["click", "8.5.1"] = [{"aliases": ["CVE-2026-1"]}]
    elif case.startswith("N-6 aliases "):
        world.records["click", "8.5.1"] = [{"id": "CVE-2026-1", "aliases": json.loads(case.rpartition(" ")[2])}]
    elif case == "N-6 a severity of another form":
        world.broken["/CVE-2023-24329"] = (200, b'{"containers": {"cna": "a text"}}')
    elif case.startswith("N-6 a continuation "):
        _answer(world, "8.5.1", {"next_page_token": json.loads(case.rpartition(" ")[2])})
    elif case == "N-7 a page repeats":
        world.broken[tool.OSV] = (200, json.dumps({"vulns": [], "next_page_token": "a"}).encode())
    elif case == "N-7 a page is missing":
        plain = world.http
        world.http = lambda url, body=None, *rest, **more: (  # type: ignore[method-assign]
            plain(url, body, *rest, **more) if url != tool.OSV or body["version"] != "8.5.1"
            else (500, b"") if "page_token" in body else (200, json.dumps({"next_page_token": "a"}).encode()))
    elif case == "N-8 a control without its flaw":
        world.records["gunicorn", "21.2.0"] = []
    elif case == "N-8 a control without its severity":
        world.words["CVE-2023-24329"] = None
    else:
        raise AssertionError(case)


CASES = ("N-1 empty lock", "N-1 lock of another Python", "N-1 refused by the parser", "N-1 a name with an extra", "N-2 a version isn't asked", "N-2 a version is asked twice",
         "N-3 no record", "N-3 not PASS", "N-3 another digest", "N-3 another environment", "N-3 another commit", "N-3 another count",
         "N-4 pins disagree", "N-4 no such tag", "N-5 no answer", "N-5 HTTP 503", "N-6 no JSON", "N-6 another form",
         "N-6 a record without a number", "N-6 aliases 7", "N-6 aliases {}", "N-6 a severity of another form",
         'N-6 a continuation ["page"]', "N-6 a continuation []", "N-6 a continuation {}", "N-6 a continuation 7", "N-6 a continuation false", "N-6 a continuation null", "N-7 a page repeats", "N-7 a page is missing", "N-8 a control without its flaw",
         "N-8 a control without its severity")


@pytest.mark.parametrize("case", CASES)
def test_an_incomplete_check_is_red_named_and_never_clean(case: str, world: World, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    _break(case, world, monkeypatch)
    assert _check(world) == 1
    out = capsys.readouterr().out
    assert f"NOT COVERED {case[:3]}: " in out and out.endswith("result: not covered\n")
    assert {line[12:15] for line in out.splitlines() if line.startswith("NOT COVERED")} == {case[:3]}


def test_a_service_is_asked_twice_and_a_write_only_once(monkeypatch: pytest.MonkeyPatch) -> None:
    answers: list[object] = []
    sent: list[tuple[str, str, bytes | None, str | None]] = []

    class Answer(io.BytesIO):
        status = 200

    class Cut(Answer):
        def read(self, *_: object) -> bytes:
            raise http.client.IncompleteRead(b"{")

    def urlopen(request: urllib.request.Request, timeout: float) -> Answer:
        assert timeout == 10
        sent.append((request.get_method(), request.full_url, request.data, request.get_header("Authorization")))
        answer = answers.pop(0)
        if isinstance(answer, int):
            raise urllib.error.HTTPError(request.full_url, answer, "", None, io.BytesIO(b"{}"))  # type: ignore[arg-type]
        if isinstance(answer, OSError):
            raise answer
        return answer  # type: ignore[return-value]

    monkeypatch.setattr(tool.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(tool.time, "sleep", lambda seconds: None)
    for first, second, expected in ((503, Answer(b"{}"), (200, b"{}")), (Cut(), 503, (503, b"{}")), (TimeoutError(), Cut(), (0, b"")),
                                    (429, Answer(b"[]"), (200, b"[]"))):
        answers[:] = [first, second]
        assert tool.fetch("https://api.osv.dev/v1/query", {"a": 1}) == expected and answers == []
    answers[:] = [404, 200]
    assert tool.fetch("https://api.osv.dev/v1/query") == (404, b"{}") and answers == [200]
    answers[:], sent[:] = [503, 200], []
    assert tool.fetch("https://api.github.com/x", {}, "secret", "PATCH", tries=1) == (503, b"{}")
    assert sent == [("PATCH", "https://api.github.com/x", b"{}", "Bearer secret")]


def test_only_released_python_versions_count_and_a_missing_tag_list_is_red(monkeypatch: pytest.MonkeyPatch, world: World, capsys: pytest.CaptureFixture[str]) -> None:
    lines = "".join(f"{'0' * 40}\trefs/tags/{tag}\n" for tag in ("v3.14.10", "v3.14.11", "v3.15.0rc2", "v3.15.0a1"))
    results = [subprocess.CompletedProcess([], 128, "", ""), subprocess.CompletedProcess([], 0, lines, "")]
    monkeypatch.setattr(tool.time, "sleep", lambda seconds: None)
    with monkeypatch.context() as patch:
        patch.setattr(tool.subprocess, "run", lambda *a, **k: results.pop(0))
        assert tool.python_tags() == {"3.14.10", "3.14.11"}
    def silent(*_: object, **__: object) -> None:
        raise subprocess.TimeoutExpired("git", 30)
    with monkeypatch.context() as patch:
        patch.setattr(tool.subprocess, "run", silent)
        with pytest.raises(tool.NotCovered, match="^N-5: "):
            tool.python_tags()


def test_the_flaws_that_were_found_get_their_alerts_even_if_the_check_is_incomplete(world: World, key: str) -> None:
    world.broken["/CVE-2026-19552"] = (503, b"")
    world.records["gunicorn", "21.2.0"] = []
    assert _alerts(world, key) == 1
    assert len(world.titles()) == 12 and world.titles()[-1] == "Security check failed"
    unknown = next(issue["body"] for issue in world.issues if "PSF-2026-56" in issue["title"])
    assert "Severity | not published, so the strict rule applies (could not be read)" in unknown and "Decide by | 2027-01-09T05:20Z" in unknown
    # The next complete run reads the severity, and closes the failed check. First seen stays.
    world.broken.clear()
    world.records["gunicorn", "21.2.0"] = RECORDS["gunicorn", "21.2.0"]
    assert _alerts(world, key, NOW + timedelta(days=1)) == 0
    known = next(issue["body"] for issue in world.issues if "PSF-2026-56" in issue["title"])
    assert "None, scored 0 (CVE record)" in known and "No date" in known and "First seen | 2027-01-02T05:20Z" in known
    assert world.titles("closed") == ["Security check failed"]
    # A later failure to read it doesn't change what is known.
    world.broken["/CVE-2026-19552"] = (503, b"")
    assert _alerts(world, key, NOW + timedelta(days=2)) == 1
    assert next(issue["body"] for issue in world.issues if "PSF-2026-56" in issue["title"]) == known


@pytest.mark.parametrize("missing", ["KNOWN_FLAWS_APP_ID", "KNOWN_FLAWS_APP_KEY"])
def test_a_missing_credential_is_red_and_says_what_is_missing(missing: str, world: World, key: str, capsys: pytest.CaptureFixture[str]) -> None:
    environ = {**APP, "KNOWN_FLAWS_APP_KEY": key, missing: ""}
    assert tool.alerts("none", world.read, world.http, lambda: world.tags, NOW, environ) == 1
    assert "NOT COVERED N-9: " in (out := capsys.readouterr().out) and missing in out


@pytest.mark.parametrize("broken", ["GET https://api.github.com/app", "/installation", "/access_tokens", "/labels", "issues?state=all", "POST https://api.github.com/repos/amthorn78/glow-docs/issues"])
def test_an_alert_that_cannot_be_written_is_red(broken: str, world: World, key: str, capsys: pytest.CaptureFixture[str]) -> None:
    world.broken[broken] = (403, b"{}")
    assert _alerts(world, key) == 1
    out = capsys.readouterr().out
    assert "NOT COVERED N-9: " in out and "result: clean" not in out


def test_a_wrong_key_and_an_alert_without_its_owner_are_red(world: World, key: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert _alerts(world, "no key") == 1
    real = world.http
    world.http = lambda url, body=None, *a, **k: real(url, {**body, "assignees": []} if isinstance(body, dict) and "assignees" in body else body, *a, **k)  # type: ignore[method-assign]
    assert _alerts(world, key) == 1
    out = capsys.readouterr().out
    assert "isn't a usable private key" in out and "without its label or its owner" in out


def test_the_signature_is_the_apps_and_the_key_reaches_no_request(world: World, key: str, tmp_path: Path) -> None:
    login, token = tool.sign_in("Iv1.test", key, NOW, world.http)
    assert (login, token) == ("glow-alerts[bot]", "short-lived")
    signed = next(iter(world.tokens))
    message, _, signature = signed.rpartition(".")
    claims = json.loads(tool.base64.urlsafe_b64decode(message.split(".")[1] + "=="))
    assert claims["iss"] == "Iv1.test" and claims["exp"] - claims["iat"] <= 600
    (tmp_path / "key").write_text(key, encoding="ascii")
    (tmp_path / "message").write_text(message, encoding="ascii")
    (tmp_path / "signature").write_bytes(tool.base64.urlsafe_b64decode(signature + "=="))
    subprocess.run(["openssl", "rsa", "-in", tmp_path / "key", "-pubout", "-out", tmp_path / "public"], check=True, capture_output=True)
    subprocess.run(["openssl", "dgst", "-sha256", "-verify", tmp_path / "public", "-signature", tmp_path / "signature", tmp_path / "message"], check=True, capture_output=True)
    assert not any("PRIVATE" in used for used in world.tokens)


@pytest.mark.parametrize(("hours", "ran", "red"), [(35.9, True, False), (36.1, True, True), (10, False, False), (40, False, True)])
def test_a_missed_daily_run_is_reported_by_the_other_workflow(hours: float, ran: bool, red: bool, world: World, key: str, capsys: pytest.CaptureFixture[str]) -> None:
    last = NOW - timedelta(hours=hours)
    world.runs = [{"run_started_at": last.strftime("%Y-%m-%dT%H:%M:%SZ")}] if ran else []
    environ = {**APP, "KNOWN_FLAWS_APP_KEY": key}
    assert tool.watch(world.http, NOW, environ, lambda: last) == (1 if red else 0)
    assert ("NOT COVERED N-10: " in capsys.readouterr().out) is red
    assert world.titles() == (["Security check hasn't run"] if red else [])
    world.runs = [{"run_started_at": "2027-01-03T05:20:00Z"}]
    assert tool.watch(world.http, NOW + timedelta(days=1), environ, lambda: last) == 0
    assert world.titles() == []


def test_the_watch_without_a_credential_or_an_answer_is_red_and_the_landing_is_read_from_git(world: World, capsys: pytest.CaptureFixture[str]) -> None:
    world.runs = [{"run_started_at": "2027-01-02T05:00:00Z"}]
    assert tool.watch(world.http, NOW, {}, lambda: NOW) == 1 and "N-9" in capsys.readouterr().out
    world.broken["/actions/workflows/"] = (500, b"")
    assert tool.watch(world.http, NOW, {}, lambda: NOW) == 1 and "N-5" in capsys.readouterr().out
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(tool, "DAILY", "release-bench.yml")
        assert tool.workflow_landed() == datetime(2026, 12, 7, 17, 41, 7, tzinfo=timezone.utc)


# --- one flaw, its severity and its date ----------------------------------------------------


def test_records_that_share_a_number_are_one_flaw() -> None:
    version = ("cpython", "3.14.11")
    flaws = tool.flaws_of(version, RECORDS[version])
    assert len(flaws) == 3 and [set(f.numbers) for f in flaws if "PSF-2026-57" in f.numbers] == [{"PSF-2026-57", "CVE-2026-159501"}]
    chain = [{"id": "A-1", "aliases": ["B-1"]}, {"id": "C-1", "aliases": ["D-1"]}, {"id": "D-1", "aliases": ["B-1"]}]
    assert len(tool.flaws_of(version, chain)) == 1
    assert tool.flaws_of(version, [{"id": "A-1", "withdrawn": "2026-12-30T00:00:00Z"}]) == []
    assert tool._title_number(next(f for f in flaws if "PSF-2026-57" in f.numbers)) == "PSF-2026-57"


@pytest.mark.parametrize(("words", "cve", "expected"), [
    ((None, "MODERATE"), None, ("MEDIUM", "GitHub advisory")),
    (("LOW", "HIGH"), "LOW", ("HIGH", "GitHub advisory")),
    ((None,), "CRITICAL", ("CRITICAL", "CVE record")),
    ((None,), "NONE", ("NONE", "CVE record")),
    ((None,), None, (None, "")),
    ((None,), "<b>HIGH</b>", (None, "")),
])
def test_severity_comes_from_the_records_then_from_the_cve_record(words: tuple, cve: str | None, expected: tuple, world: World) -> None:
    world.words["CVE-2026-1"] = cve
    records = [{"id": f"GHSA-{i}", "aliases": ["CVE-2026-1"], "database_specific": {"severity": word}} for i, word in enumerate(words)]
    assert tool.severity(tool.flaws_of(("click", "1"), records)[0], world.http) == expected


@pytest.mark.parametrize(("word", "dated"), [("CRITICAL", True), ("HIGH", True), (None, True), ("MEDIUM", False), ("LOW", False), ("NONE", False)])
def test_only_high_critical_or_unknown_has_a_date(word: str | None, dated: bool) -> None:
    date = tool.due({"severity": word, "first_seen": "2027-01-02T05:20Z"})
    assert date == (NOW + timedelta(days=7) if dated else None)


# --- the alerts -----------------------------------------------------------------------------


def test_the_first_run_writes_one_alert_per_flaw_and_the_next_one_none(world: World, key: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert _alerts(world, key) == 0
    assert len(world.titles()) == 11 and "Security alert: PSF-2026-57 in Python 3.14.11" in world.titles()
    body = next(issue["body"] for issue in world.issues if "flask" in issue["title"])
    assert body.startswith("@amthorn78 ") and "| Where | staging, production |" in body and "Low (GitHub advisory)" in body
    before = json.dumps(world.issues)
    assert _alerts(world, key, NOW + timedelta(days=30)) == 0
    assert json.dumps(world.issues) == before and world.comments == []
    out = capsys.readouterr().out
    assert "alerts opened 11, reminded 0, closed 0" in out and "alerts opened 0, reminded 0, closed 0" in out
    # The log is public: counts, never a flaw.
    assert not re.search(r"PSF-|CVE-|GHSA-|PYSEC-", out)


def test_a_flaw_that_gets_another_number_keeps_its_alert_and_its_first_seen_time(world: World, key: str) -> None:
    world.records["cpython", "3.14.11"] = [{"id": "PSF-2026-57"}]
    assert _alerts(world, key) == 0
    world.records["cpython", "3.14.11"] = [{"id": "CVE-2026-159501", "aliases": ["PSF-2026-57"]}]
    assert _alerts(world, key, NOW + timedelta(days=3)) == 0
    mine = [issue for issue in world.issues if "Python 3.14.11" in issue["title"]]
    assert len(mine) == 1 and mine[0]["title"] == "Security alert: PSF-2026-57 in Python 3.14.11" and "CVE-2026-159501" in mine[0]["body"] and "First seen | 2027-01-02T05:20Z" in mine[0]["body"]


def test_a_decided_flaw_needs_no_severity_and_no_newer_number_opens_it(world: World, key: str) -> None:
    assert _alerts(world, key) == 0
    for issue in world.issues:
        issue["state"] = "closed"
    world.rated.clear()
    world.records["flask", "2.3.3"][0]["aliases"].append("CVE-2027-1")
    assert _alerts(world, key, NOW + timedelta(days=1)) == 0
    assert world.titles() == [] and world.comments == [] and world.rated == ["CVE-2023-24329"]  # the control's


def test_an_overdue_alert_is_reminded_once_and_then_weekly_and_a_decided_one_never(world: World, key: str) -> None:
    world.words["CVE-2026-159501"] = "HIGH"
    for day, comments in ((0, 0), (6, 0), (7, 1), (8, 1), (13, 1), (14, 2), (20, 2), (21, 3)):
        assert _alerts(world, key, NOW + timedelta(days=day)) == 0
        assert len(world.comments) == comments, day
    number = world.comments[0][0]
    assert "PSF-2026-57" in world.issues[number - 1]["title"] and "@amthorn78 Your decision was due on 2027-01-09T05:20Z" in world.comments[0][1]
    world.issues[number - 1]["state"] = "closed"
    assert _alerts(world, key, NOW + timedelta(days=60)) == 0
    assert len(world.comments) == 3 and len(world.issues) == 11


def test_an_alert_of_a_version_that_is_no_longer_shipped_is_closed_and_comes_back_with_it(world: World, key: str) -> None:
    assert _alerts(world, key) == 0
    decided = next(issue for issue in world.issues if "PSF-2026-47" in issue["title"])
    decided["state"] = "closed"
    main = tool.shipped_places(world.read)["main"]
    only_main = {place: main for place in ("main", "staging", "production")}
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(tool, "shipped_places", lambda read, ref: only_main)
        assert _alerts(world, key, NOW + timedelta(days=1)) == 0
    assert len(world.titles()) == 3 and all("3.14.11" in title for title in world.titles())
    gone = [issue for issue in world.issues if "is no longer shipped" in issue["body"]]
    assert len(gone) == 7 and all(issue["state"] == "closed" and "Decide by | Nothing to decide" in issue["body"] for issue in gone) and world.comments == []
    assert _alerts(world, key, NOW + timedelta(days=2)) == 0  # a rollback ships it again
    assert len(world.titles()) == 10 and decided["state"] == "closed" and len(world.issues) == 11
    assert len(world.comments) == 7 and all("is shipped again" in text for _, text in world.comments)
    # A second time: each turn is said once more. While a record can't be read, nothing comes back that may not be shipped.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(tool, "shipped_places", lambda read, ref: only_main)
        assert _alerts(world, key, NOW + timedelta(days=2.2)) == 0
        patch.setattr(tool, "shipped_places", lambda read, ref: only_main | {"production": lambda: tool.of_service(read, ref, "nowhere")})
        assert _alerts(world, key, NOW + timedelta(days=2.4)) == 1
    assert len(world.comments) == 7 and len([title for title in world.titles() if title.startswith("Security alert")]) == 3
    assert _alerts(world, key, NOW + timedelta(days=2.6)) == 0 and len([text for _, text in world.comments if "is shipped again" in text]) == 14
    # With an incomplete inventory nothing is closed.
    _change(world, f"{OPS}/p1/attempt-1/serving-last.json", result="FAIL")
    _change(world, f"{OPS}/s1/attempt-1/serving-last.json", result="FAIL")
    assert _alerts(world, key, NOW + timedelta(days=3)) == 1
    assert len(world.titles()) == 11 and len(world.issues) == 13


def test_a_version_that_comes_back_brings_no_alert_for_a_flaw_that_is_no_longer_listed(world: World, key: str) -> None:
    assert _alerts(world, key) == 0
    flask = next(issue for issue in world.issues if "flask" in issue["title"])
    main = tool.shipped_places(world.read)["main"]
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(tool, "shipped_places", lambda read, ref: {place: main for place in tool.PLACES})
        assert _alerts(world, key, NOW + timedelta(days=1)) == 0 and flask["state"] == "closed"
    world.records["flask", "2.3.3"] = []
    world.broken["PATCH "] = (503, b"")
    assert _alerts(world, key, NOW + timedelta(days=1.5)) == 1 and flask["state"] == "closed"
    world.broken.clear()
    assert _alerts(world, key, NOW + timedelta(days=2)) == 0 and flask["state"] == "closed"
    plain, before, written = world.http, json.dumps(flask), len(world.writes)
    assert _alerts(world, key, NOW + timedelta(days=2.2)) == 0 and len(world.writes) == written
    _answer(world, "2.3.3", {"code": 3})  # what the last answer took back stays so while nobody answers
    assert _alerts(world, key, NOW + timedelta(days=2.5)) == 1 and json.dumps(flask) == before and flask["number"] not in _mentions(world, "")
    world.http = plain  # type: ignore[method-assign]
    world.records["flask", "2.3.3"] = RECORDS["flask", "2.3.3"]
    assert _alerts(world, key, NOW + timedelta(days=3)) == 0 and flask["state"] == "open"


def test_a_copied_alert_does_not_count_and_a_damaged_one_is_red(world: World, key: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert _alerts(world, key) == 0
    copy = {**world.issues[0], "user": {"login": "somebody"}, "state": "closed", "number": 1}
    world.issues = [copy]
    assert _alerts(world, key) == 0
    assert len(world.issues) == 12
    # GitHub's own editor may change the line ends and add one. The alert is still found.
    good = world.issues[3]["body"]
    world.issues[3]["body"] = "Decided: accept.\r\n\r\n" + good.replace("\n", "\r\n") + "\r\n"
    assert _alerts(world, key) == 0 and len(world.issues) == 12
    for damaged in ("edited", good.replace('"kind"', "kind"), good.replace('"first_seen"', '"seen"'), good + "\nDecided: accept."):
        world.issues[3]["body"] = damaged
        assert _alerts(world, key) == 1
        assert "N-9: the last line of one alert was changed" in capsys.readouterr().out and len(world.issues) == 12


def test_more_than_one_page_of_alerts_is_read(world: World, key: str) -> None:
    assert _alerts(world, key) == 0
    filler = [{**world.issues[0], "user": {"login": "somebody"}}] * 100
    world.issues += filler
    for world.newest_first in (True, False):
        assert _alerts(world, key) == 0 and len(world.issues) == 111


@pytest.mark.parametrize("foreign", ["CVE-1](http://x) @everyone", "CVE-1\n@everyone", "<img src=x>", "CVE-1 -->"])
def test_foreign_text_reaches_no_alert(foreign: str, world: World, key: str) -> None:
    world.records["cpython", "3.14.11"] = [{"id": foreign, "summary": "x"}]
    assert _alerts(world, key) == 1
    assert not any(foreign in issue["title"] + issue["body"] for issue in world.issues)
    world.records["cpython", "3.14.11"] = [{"id": "PSF-1-1", "summary": "@everyone <b>", "details": "@everyone", "database_specific": {"severity": "@everyone"}}]
    assert _alerts(world, key) == 0
    assert not any("@everyone" in issue["title"] + issue["body"] for issue in world.issues)


def test_a_newer_python_patch_is_one_alert_with_the_strictest_date(world: World, key: str) -> None:
    world.tags |= {"3.14.12", "3.15.0"}
    assert _alerts(world, key) == 0 == _alerts(world, key, NOW + timedelta(days=1))
    alert = [issue for issue in world.issues if "newer version" in issue["title"]]
    assert [issue["title"] for issue in alert] == ["Security alert: Python 3.14.11 has a newer version, 3.14.12"]
    assert "No date" in alert[0]["body"] and "Please decide again" in alert[0]["body"]
    alert[0]["state"] = "closed"
    world.tags.add("3.14.13")
    world.words["CVE-2026-147483"] = "HIGH"
    assert _alerts(world, key, NOW + timedelta(days=2)) == 0
    assert "3.14.13" in world.issues[-1]["title"] and "Decide by | 2027-01-11T05:20Z" in world.issues[-1]["body"]
    # A severity that can't be read for a day changes nothing.
    world.words["CVE-2026-147483"] = "MEDIUM"
    assert _alerts(world, key, NOW + timedelta(days=3)) == 0
    before = world.issues[-1]["body"]
    assert "No date" in before
    world.broken["/CVE-2026-147483"] = (503, b"")
    assert _alerts(world, key, NOW + timedelta(days=30)) == 1
    assert world.issues[-2]["body"] == before and world.titles()[-1] == "Security check failed" and world.comments == []


@pytest.mark.parametrize("existing", [True, False])
def test_patch_alert_keeps_its_deadline_when_the_python_query_fails(world: World, key: str, existing: bool) -> None:
    world.tags.add("3.14.12")
    if existing:
        world.words["CVE-2026-147483"] = "HIGH"
        assert _alerts(world, key) == 0

    # Only main's Python lookup fails. The tags, other versions and both controls still answer.
    real = world.http
    world.http = lambda url, body=None, *a, **k: (  # type: ignore[method-assign]
        (503, b"") if url == tool.OSV and body["version"] == "v3.14.11" else real(url, body, *a, **k))
    if not existing:
        assert _alerts(world, key) == 1
    assert _alerts(world, key, NOW + timedelta(days=7)) == 1
    patch, = [issue for issue in world.issues if "newer version" in issue["title"]]
    assert "First seen | 2027-01-02T05:20Z" in patch["body"]
    assert "Decide by | 2027-01-09T05:20Z" in patch["body"]
    assert ("High (the strictest flaw of this version)" if existing else "strict rule applies (could not be read)") in patch["body"]
    assert patch["number"] in [number for number, _ in world.comments]
    assert world.titles().count("Security check failed") == 1

    # A successful empty answer really does lift the deadline.
    world.http = real  # type: ignore[method-assign]
    world.records["cpython", "3.14.11"] = []
    assert _alerts(world, key, NOW + timedelta(days=8)) == 0
    assert "No date" in patch["body"] and "First seen | 2027-01-02T05:20Z" in patch["body"]
    assert world.titles("closed") == ["Security check failed"]


def test_patches_are_compared_as_numbers() -> None:
    coverage = tool.Coverage(shipped={("cpython", "3.15.9"): {"main"}}, tags={"3.15.8", "3.15.9", "3.15.10", "3.16.0"})
    assert tool._newer_patch(coverage, NOW, "1")["title"] == "3.15.10"
    coverage.tags.remove("3.15.10")
    assert tool._newer_patch(coverage, NOW, "1") is None


def test_one_alert_that_cannot_be_written_stops_no_other_and_a_failed_check_has_one_issue(world: World, key: str) -> None:
    real = world.http
    world.http = lambda url, body=None, *a, **k: (500, b"") if isinstance(body, dict) and "PSF-2026-47" in body.get("title", "") else real(url, body, *a, **k)  # type: ignore[method-assign]
    assert _alerts(world, key) == 1 == _alerts(world, key, NOW + timedelta(days=1))
    assert len(world.titles()) == 11 and world.titles().count("Security check failed") == 1
    world.http = real  # type: ignore[method-assign]
    assert _alerts(world, key, NOW + timedelta(days=2)) == 0
    assert len(world.titles()) == 11 and "Security check failed" not in world.titles()


# --- what one run leaves undone, the next one has to repair (PR-40 review, F-1 to F-5) --------


def _facts(issue: dict) -> dict:
    return json.loads(tool._MARKER.search(issue["body"])[1])


def _owners(world: World, state: str = "open") -> list[set[str]]:
    return [{one["login"] for one in issue["assignees"]} for issue in world.issues if issue["state"] == state]


def _mentions(world: World, words: str = "Your decision was due") -> list[int]:
    return sorted(number for number, text in world.comments if words in text)


def _silent() -> set[str]:
    raise tool.NotCovered("N-5", "the tags of CPython's repository can't be read")


def _python(world: World, *records: dict) -> None:
    world.records["cpython", "3.14.11"] = list(records)


PSF, CVE = {"id": "PSF-2026-57"}, {"id": "CVE-2026-159501"}
LINKED = ({**CVE, "aliases": ["PSF-2026-57"]}, {**PSF, "aliases": ["CVE-2026-159501"]})


def test_an_alert_that_github_writes_without_its_owner_is_red_until_he_is_there(world: World, key: str, capsys: pytest.CaptureFixture[str]) -> None:
    world.left_out = {("POST", "assignees"), ("PATCH", "assignees")}
    for day in (0, 1):
        assert _alerts(world, key, NOW + timedelta(days=day)) == 1
        assert "N-9: an alert is without its label or its owner" in capsys.readouterr().out
        assert len(world.issues) == 12 and _owners(world) == [set()] * 12 and "Security check failed" in world.titles()
    world.left_out = set()
    assert _alerts(world, key, NOW + timedelta(days=2)) == 0
    assert len(world.issues) == 12 and _owners(world) == [{"amthorn78"}] * 11 and world.titles("closed") == ["Security check failed"]


def test_the_issue_of_a_failed_check_has_its_owner_too(world: World, key: str) -> None:
    world.records["gunicorn", "21.2.0"] = []
    world.left_out = {("POST", "assignees")}
    assert _alerts(world, key) == 1 and _owners(world) == [{"amthorn78"}] * 12
    world.issues[-1]["assignees"] = []
    assert _alerts(world, key, NOW + timedelta(days=1)) == 1 and _owners(world) == [{"amthorn78"}] * 12 and len(world.issues) == 12


@pytest.mark.parametrize("field", ["assignees", "labels"])
def test_what_github_leaves_out_of_a_new_alert_is_added_in_the_same_run(field: str, world: World, key: str) -> None:
    world.left_out = {("POST", field)}
    assert _alerts(world, key) == 0 == _alerts(world, key, NOW + timedelta(days=1))
    assert _owners(world) == [{"amthorn78"}] * 11 and all(issue["labels"] == [{"name": "security-alert"}] for issue in world.issues)


def test_an_owner_who_was_removed_comes_back_beside_others_and_a_decided_alert_stays_as_it_is(world: World, key: str) -> None:
    assert _alerts(world, key) == 0
    world.issues[0].update(assignees=[{"login": "somebody"}], labels=[{"name": "later"}, {"name": "security-alert"}])
    world.issues[1].update(assignees=[], state="closed")
    # Today's answer doesn't matter: the flaw of the third is no longer listed, and Python 3.14.11 isn't answered.
    world.records["cpython", "3.12.16"] = [record for record in world.records["cpython", "3.12.16"] if record["id"] not in world.issues[2]["title"]]
    world.issues[2]["assignees"] = world.issues[9]["assignees"] = []
    _answer(world, "v3.14.11", {"code": 3})
    assert _alerts(world, key, NOW + timedelta(days=1)) == 1
    assert _owners(world) == [{"amthorn78", "somebody"}, *[{"amthorn78"}] * 10] and _owners(world, "closed") == [set()]
    assert world.issues[0]["labels"] == [{"name": "later"}, {"name": "security-alert"}]


@pytest.mark.parametrize("silent", ["the database on main's Python", "the whole database", "the tags", "main's lock", "one severity"])
def test_a_date_counts_on_while_a_service_is_silent(silent: str, world: World, key: str, monkeypatch: pytest.MonkeyPatch) -> None:
    world.tags.add("3.14.12")
    world.words["CVE-2026-147483"] = "HIGH"
    assert _alerts(world, key) == 0
    flaw, patch = (next(issue["number"] for issue in world.issues if word in issue["title"]) for word in ("PSF-2026-54", "newer version"))
    plain = world.http

    def tags() -> set[str]:
        return _silent() if silent == "the tags" else world.tags

    def run(day: float) -> int:
        return tool.alerts("none", world.read, world.http, tags, NOW + timedelta(days=day), {**APP, "KNOWN_FLAWS_APP_KEY": key})

    if silent == "main's lock":
        world.files[tool.LOCK] = ""
    world.http = lambda url, body=None, *a, **k: (503, b"") if (  # type: ignore[method-assign]
        silent == "the whole database" and url == tool.OSV or silent == "the database on main's Python" and url == tool.OSV and body["version"] == "v3.14.11"
        or silent == "one severity" and url.endswith("CVE-2026-147483")) else plain(url, body, *a, **k)
    assert [run(6), run(7), run(8), run(13.9)] == [1] * 4 and _mentions(world) == [flaw, patch]
    assert run(14) == 1 and _mentions(world) == [flaw, flaw, patch, patch]
    world.http, silent = plain, ""  # type: ignore[method-assign]
    world.files.clear()
    world.issues[flaw - 1]["state"] = "closed"
    world.words["CVE-2026-147483"] = "MEDIUM"  # what is published now lifts the date of the other one
    assert run(21) == 0 and len(_mentions(world)) == 4 and "No date" in world.issues[patch - 1]["body"]


def test_a_severity_is_not_lost_when_an_answer_lacks_the_number_that_has_it(world: World, key: str) -> None:
    world.tags.add("3.14.12")
    assert _alerts(world, key) == 0
    before = [issue["body"] for issue in world.issues]
    _python(world, PSF, *RECORDS["cpython", "3.14.11"][1:3])  # Medium by its CVE number, which today's record doesn't name
    assert _alerts(world, key, NOW + timedelta(days=7)) == 0
    assert [issue["body"] for issue in world.issues] == before and world.comments == []
    # The record that had the word is there and has none any more: then none is published, and the strict rule applies.
    _python(world, CVE, *RECORDS["cpython", "3.14.11"][1:3])
    world.words["CVE-2026-159501"] = None
    assert _alerts(world, key, NOW + timedelta(days=8)) == 0
    alert = next(issue for issue in world.issues if "PSF-2026-57" in issue["title"])
    assert "not published, so the strict rule applies" in alert["body"] and alert["number"] in _mentions(world)


def test_a_severity_is_not_lost_when_only_the_link_to_the_number_that_has_it_is_missing(world: World, key: str) -> None:
    """A PSF record alone has no word and names no place to look one up. The CVE record still answers."""
    assert _alerts(world, key) == 0
    before = [issue["body"] for issue in world.issues]
    _python(world, PSF, CVE, *RECORDS["cpython", "3.14.11"][1:3])
    assert _alerts(world, key, NOW + timedelta(days=7)) == 0
    assert [issue["body"] for issue in world.issues] == before and world.comments == []


def test_a_word_that_was_lowered_stays_lowered_while_it_cannot_be_read(world: World, key: str) -> None:
    """The alert that only points still holds the High of the day when it began to point."""
    world.words["CVE-2026-159501"] = "HIGH"
    for day, records in enumerate(((PSF,), (PSF, CVE), LINKED)):
        _python(world, *records)
        assert _alerts(world, key, NOW + timedelta(days=day)) == 0
    world.words["CVE-2026-159501"] = "LOW"
    assert _alerts(world, key, NOW + timedelta(days=3)) == 0
    first, second = world.issues[7], world.issues[9]
    before = first["body"]
    assert "Low (CVE record)" in before and "No date" in before and _facts(second)["severity"] == "HIGH"
    world.broken["/CVE-2026-159501"] = (503, b"")
    assert _alerts(world, key, NOW + timedelta(days=9)) == 1 and first["body"] == before and _mentions(world) == []


@pytest.mark.parametrize("decided", [False, True])
def test_two_alerts_that_become_one_while_no_severity_can_be_read_keep_the_strictest_undecided_word(decided: bool, world: World, key: str) -> None:
    one, other = {"id": "CVE-2027-1"}, {"id": "CVE-2027-2"}
    world.words |= {"CVE-2027-1": "HIGH", "CVE-2027-2": "LOW"}
    world.records["flask", "2.3.3"] = [one, other]
    assert _alerts(world, key) == 0
    high, low = (next(issue for issue in world.issues if number in issue["title"]) for number in ("CVE-2027-1", "CVE-2027-2"))
    if decided:
        high["state"] = "closed"
    world.records["flask", "2.3.3"] = [{**one, "aliases": ["CVE-2027-2"]}, {**other, "aliases": ["CVE-2027-1"]}]
    world.broken["/CVE-2027-"] = (503, b"")
    assert _alerts(world, key, NOW + timedelta(days=7)) == 1
    active = low if decided else high
    assert _facts(active)["severity"] == ("LOW" if decided else "HIGH") and _mentions(world) == ([] if decided else [active["number"]])


@pytest.mark.parametrize("newest_first", [True, False])
@pytest.mark.parametrize("silent", ["the database", "the severity of a decided flaw"])
def test_the_alert_of_a_newer_patch_keeps_its_date_beside_others_that_do_not_count(silent: str, newest_first: bool, world: World, key: str) -> None:
    """He decided the first patch alert, a still newer patch came, he opened the first again. Then a High appears."""
    world.newest_first = newest_first
    _python(world, CVE)
    world.words["CVE-2026-159501"] = "LOW"
    world.tags.add("3.14.12")
    assert _alerts(world, key) == 0
    flaw, first = (next(issue for issue in world.issues if word in issue["title"]) for word in ("CVE-2026-159501", "newer version"))
    first["state"] = flaw["state"] = "closed"
    world.tags.add("3.14.13")
    assert _alerts(world, key, NOW + timedelta(days=1)) == 0
    first["state"] = "open"
    assert _alerts(world, key, NOW + timedelta(days=2)) == 0 and _facts(world.issues[-1])["same_as"] == first["number"]
    world.words["CVE-2026-159501"] = "HIGH"
    assert _alerts(world, key, NOW + timedelta(days=3)) == 0
    before = first["body"]
    assert "High (the strictest flaw of this version)" in before and "Decide by | 2027-01-09T05:20Z" in before
    if silent == "the database":
        _answer(world, "v3.14.11", {"code": 3})
    else:
        world.broken["/CVE-2026-159501"] = (503, b"")
    assert _alerts(world, key, NOW + timedelta(days=7)) == 1 and first["body"] == before and _mentions(world) == [first["number"]]


@pytest.mark.parametrize("word", ["LOW", "HIGH"])
def test_a_word_that_came_after_the_decision_stays_in_the_alert_of_a_newer_patch(word: str, world: World, key: str) -> None:
    """He decided a flaw that had no published word. That says nothing about the word that was published since."""
    world.words["CVE-2026-159501"] = None
    _python(world, CVE)
    world.tags.add("3.14.12")
    assert _alerts(world, key) == 0
    flaw, patch = (next(issue for issue in world.issues if part in issue["title"]) for part in ("CVE-2026-159501", "newer version"))
    flaw["state"] = "closed"
    world.words["CVE-2026-159501"] = word
    assert _alerts(world, key, NOW + timedelta(days=1)) == 0
    before = patch["body"]
    assert f"{word.capitalize()} (the strictest flaw of this version)" in before
    world.broken["/CVE-2026-159501"] = (503, b"")
    assert _alerts(world, key, NOW + timedelta(days=7)) == 1 and patch["body"] == before
    assert _mentions(world) == ([patch["number"]] if word == "HIGH" else [])


def test_the_strict_date_of_an_unread_severity_holds_until_it_is_read(world: World, key: str) -> None:
    world.broken["/CVE-2026-159501"] = (503, b"")
    assert _alerts(world, key) == 1
    alert = next(issue for issue in world.issues if "2026-57" in issue["title"])
    world.broken.clear()
    plain = world.http
    _answer(world, "v3.14.11", {"code": 3})
    assert _alerts(world, key, NOW + timedelta(days=7)) == 1 and _mentions(world) == [alert["number"]]
    world.http = plain  # type: ignore[method-assign]
    assert _alerts(world, key, NOW + timedelta(days=8)) == 0 and "No date" in alert["body"] and len(_mentions(world)) == 1


def test_an_overdue_alert_that_nothing_backs_any_more_waits_without_a_reminder(world: World, key: str) -> None:
    world.tags.add("3.14.12")
    world.words["CVE-2026-147483"] = "HIGH"
    assert _alerts(world, key) == 0
    # The database lists the flaw no longer, and main moves on while staging and production still serve its old Python.
    _python(world, PSF)
    main = tool.shipped_places(world.read)["main"]
    old, new = ("cpython", "3.14.11"), ("cpython", "3.14.12")
    places = {"main": lambda: main() - {old} | {new}, "staging": main, "production": main}
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(tool, "shipped_places", lambda read, ref: places)
        assert _alerts(world, key, NOW + timedelta(days=7)) == 0
        flaw, patched = (next(issue for issue in world.issues if word in issue["title"]) for word in ("PSF-2026-54", "newer version"))
        assert _mentions(world) == [] and flaw["state"] == patched["state"] == "open" and "Decide by | No date. The flaw database doesn't list it any more" in flaw["body"]
        # What an answer took back stays so while nobody answers. When the flaw is listed again, its old date counts.
        world.broken[tool.OSV] = (503, b"")
        assert tool.alerts("none", world.read, world.http, _silent, NOW + timedelta(days=8), {**APP, "KNOWN_FLAWS_APP_KEY": key}) == 1 and _mentions(world) == []
        assert "Decide by | No date. `main` has another version now" in patched["body"]
        usual, places["main"] = places["main"], lambda: tool.of_commit(lambda ref, path: "", "HEAD", "main")  # today nobody knows what main has
        assert _alerts(world, key, NOW + timedelta(days=8.5)) == 1 and _mentions(world) == []
        places["main"] = usual
        world.broken.clear()
        _python(world, *RECORDS["cpython", "3.14.11"])
        assert _alerts(world, key, NOW + timedelta(days=9)) == 0 and _mentions(world) == [flaw["number"]] and "Decide by | 2027-01-09T05:20Z" in flaw["body"]


def test_a_patch_that_main_has_is_over_even_if_the_tags_cannot_be_read_that_day(world: World, key: str) -> None:
    world.tags.add("3.14.12")
    world.words["CVE-2026-147483"] = "HIGH"
    assert _alerts(world, key) == 0
    main = tool.shipped_places(world.read)["main"]
    places = {"main": lambda: main() - {("cpython", "3.14.11")} | {("cpython", "3.14.12")}, "staging": main, "production": main}
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(tool, "shipped_places", lambda read, ref: places)
        assert tool.alerts("none", world.read, world.http, _silent, NOW + timedelta(days=7), {**APP, "KNOWN_FLAWS_APP_KEY": key}) == 1
    assert _mentions(world) == [next(issue["number"] for issue in world.issues if "PSF-2026-54" in issue["title"])]


def test_an_alert_names_its_places_while_one_record_cannot_be_read(world: World, key: str) -> None:
    assert _alerts(world, key) == 0
    before = [issue["body"] for issue in world.issues]
    _change(world, f"{OPS}/p1/attempt-1/serving-last.json", result="FAIL")
    assert _alerts(world, key, NOW + timedelta(days=1)) == 1
    assert [issue["body"] for issue in world.issues][:11] == before


@pytest.mark.parametrize("newest_first", [True, False])
def test_two_alerts_that_turn_out_to_be_one_flaw_leave_one_active(newest_first: bool, world: World, key: str) -> None:
    world.newest_first = newest_first
    world.words["CVE-2026-159501"] = "HIGH"
    named = {**CVE, "aliases": ["BIT-libpython-2026-1"]}
    for day, records in enumerate(((PSF,), (PSF, named), LINKED, LINKED, (PSF, CVE))):  # at the end the link is missing again
        _python(world, *records)
        assert _alerts(world, key, NOW + timedelta(days=day)) == 0
    first, second = (issue for issue in world.issues if "Python 3.14.11" in issue["title"])
    assert (first["number"], first["state"], second["number"], second["state"]) == (8, "open", 10, "open") and len(world.issues) == 10
    assert _facts(first)["numbers"] == ["BIT-libpython-2026-1", "CVE-2026-159501", "PSF-2026-57"] and _facts(first)["first_seen"] == "2027-01-02T05:20Z"
    assert "same as #8. Please decide there" in second["body"] and "Decide by | See #8" in second["body"]
    assert _mentions(world, "@amthorn78 This turned out to be the same as #8") == [10] and len(world.comments) == 1
    # The date of the first counts for both. Only the active one reminds.
    for day in (7, 8.5):  # the second one was first seen a day later
        assert _alerts(world, key, NOW + timedelta(days=day)) == 0 and _mentions(world) == [8]
    # Closing the one that only points decides nothing. Closing the active one decides the flaw under all its numbers.
    second["state"] = "closed"
    assert _alerts(world, key, NOW + timedelta(days=14)) == 0 and _mentions(world) == [8, 8]
    first["state"], second["state"] = "closed", "open"
    for records in (LINKED, (CVE,), (PSF, CVE)):
        _python(world, *records)
        assert _alerts(world, key, NOW + timedelta(days=30)) == 0
    assert len(world.issues) == 10 and len(world.comments) == 3


@pytest.mark.parametrize("change", ["refused", "he closes it meanwhile"])
def test_an_alert_points_to_the_first_one_only_when_that_is_open_with_its_numbers(change: str, world: World, key: str) -> None:
    """Else he decides the first one with its own number, and the other flaw has neither a decision nor an active alert."""
    world.words["CVE-2026-159501"] = "HIGH"
    for day, records in enumerate(((PSF,), (PSF, CVE))):
        _python(world, *records)
        assert _alerts(world, key, NOW + timedelta(days=day)) == 0
    first, second = world.issues[7], world.issues[9]
    _python(world, *LINKED)
    plain = world.http

    def http(url: str, body: object = None, token: str = "", method: str = "", tries: int = 2) -> tuple[int, bytes]:
        if method == "PATCH" and url.endswith("/issues/8"):
            if change == "refused":
                return 503, b""
            first["state"] = "closed"
        return plain(url, body, token, method, tries)

    world.http = http  # type: ignore[method-assign]
    assert _alerts(world, key, NOW + timedelta(days=2)) == (1 if change == "refused" else 0)
    assert "same_as" not in _facts(second) and world.comments == []
    world.http = plain  # type: ignore[method-assign]
    first["state"] = "closed"
    _python(world, PSF, CVE)
    for day in (3, 9):
        assert _alerts(world, key, NOW + timedelta(days=day)) == 0
    assert second["state"] == "open" and "same_as" not in _facts(second) and _mentions(world) == [10] and first["state"] == "closed"


def test_an_alert_that_only_points_keeps_pointing_while_nobody_answers(world: World, key: str) -> None:
    for day, records in enumerate(((PSF,), (PSF, CVE))):
        _python(world, *records)
        assert _alerts(world, key, NOW + timedelta(days=day)) == 0
    _python(world, *LINKED)
    world.broken["PATCH https://api.github.com/repos/amthorn78/glow-docs/issues/8"] = (503, b"")
    assert _alerts(world, key, NOW + timedelta(days=2)) == 1
    world.broken.clear()
    assert _alerts(world, key, NOW + timedelta(days=3)) == 0 and _facts(world.issues[9])["same_as"] == 8
    assert _facts(world.issues[7])["numbers"] == ["CVE-2026-159501", "PSF-2026-57"]
    before = [issue["body"] for issue in world.issues[7:10]]
    _answer(world, "v3.14.11", {"code": 3})  # today nobody says that the two are one
    assert _alerts(world, key, NOW + timedelta(days=4)) == 1 and [issue["body"] for issue in world.issues[7:10]] == before
    assert _mentions(world, "same as #8") == [10] and len([issue for issue in world.issues if "Python 3.14.11" in issue["title"]]) == 2


def test_a_closed_alert_that_only_pointed_hides_no_flaw_when_the_first_one_is_gone(world: World, key: str) -> None:
    for day, records in enumerate(((PSF,), (PSF, CVE), LINKED)):
        _python(world, *records)
        assert _alerts(world, key, NOW + timedelta(days=day)) == 0
    world.issues[9]["state"] = "closed"
    world.issues[7]["labels"] = []  # so the job doesn't find it, as after a deletion
    assert _alerts(world, key, NOW + timedelta(days=3)) == 0
    assert len(world.issues) == 11 and world.issues[10]["state"] == "open" and _facts(world.issues[10])["numbers"] == ["CVE-2026-159501", "PSF-2026-57"]


def test_an_alert_that_only_pointed_opens_with_its_version_when_the_first_one_is_gone(world: World, key: str) -> None:
    first, second = {"id": "GHSA-1"}, {"id": "CVE-1-1"}
    linked = [{**first, "aliases": ["CVE-1-1"]}, {**second, "aliases": ["GHSA-1"]}]
    main = tool.shipped_places(world.read)["main"]
    for day, records in enumerate(([first], [first, second], linked)):
        world.records["flask", "2.3.3"] = records
        assert _alerts(world, key, NOW + timedelta(days=day)) == 0
    pair = [issue for issue in world.issues if "flask" in issue["title"]]
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(tool, "shipped_places", lambda read, ref: {place: main for place in tool.PLACES})
        assert _alerts(world, key, NOW + timedelta(days=3)) == 0
    pair[0]["labels"] = []
    assert _alerts(world, key, NOW + timedelta(days=4)) == 0
    assert pair[1]["state"] == "open" and "same_as" not in _facts(pair[1]) and _facts(pair[1])["first_seen"] == "2027-01-03T05:20Z"
    assert len([issue for issue in world.issues if "flask" in issue["title"]]) == 2


@pytest.mark.parametrize(("ids", "advisory", "word", "expected"), [
    (("GHSA-1", "CVE-2027-2"), "LOW", "HIGH", "High (CVE record)"),
    (("CVE-2027-1", "CVE-2027-2"), None, None, "not published, so the strict rule applies"),
])
def test_an_alert_of_two_flaws_that_are_separate_again_is_as_strict_as_the_strictest(ids: tuple[str, str], advisory: str | None, word: str | None, expected: str, world: World, key: str) -> None:
    world.words |= {"CVE-2027-1": "LOW", "CVE-2027-2": word}
    one, other = ({"id": ids[0], "database_specific": {"severity": advisory}}, {"id": ids[1]})
    linked = ({**one, "aliases": [ids[1]]}, {**other, "aliases": [ids[0]]})
    for day, records in enumerate(((one, other), linked, (one, other))):
        world.records["flask", "2.3.3"] = list(records)
        assert _alerts(world, key, NOW + timedelta(days=day)) == 0
    alert = next(issue for issue in world.issues if "flask" in issue["title"])
    assert expected in alert["body"] and "Decide by | 2027-01-09T05:20Z" in alert["body"]
    assert _alerts(world, key, NOW + timedelta(days=7)) == 0 and _mentions(world) == [alert["number"]]


def test_the_alert_of_a_newer_patch_has_the_date_of_the_strictest_flaw(world: World, key: str) -> None:
    """Its date is as strict as that of any flaw of our version, on whatever day it was opened."""
    world.tags.add("3.14.12")
    others = RECORDS["cpython", "3.14.11"][1:3]
    _python(world, *others)
    assert _alerts(world, key) == 0
    alert = next(issue for issue in world.issues if "newer version" in issue["title"])
    assert "Medium (the strictest flaw of this version)" in alert["body"] and "No date" in alert["body"]
    assert sorted(world.rated) == sorted(set(world.rated))  # each is looked up once, for both alerts
    world.words |= {"CVE-2027-1": "HIGH", "CVE-2027-2": None}
    world.broken["/CVE-2027-3"] = (404, b"{}")
    seen = "Decide by | 2027-01-09T05:20Z"
    for day, records, shown in ((1, [{"id": "CVE-2027-1"}], "High (the strictest flaw of this version)"), (2, [], "Medium (the strictest"),
                                (3, [{"id": "CVE-2027-1"}, {"id": "CVE-2027-2"}], "strict rule applies (the strictest"), (4, [], "Medium (the strictest"),
                                (5, [{"id": "CVE-2027-3"}], "strict rule applies (could not be read)")):
        _python(world, *others, *records)
        assert _alerts(world, key, NOW + timedelta(days=day)) == (1 if day == 5 else 0)
        assert shown in alert["body"] and (seen in alert["body"]) is bool(records), day


def test_a_number_that_is_gone_is_not_asked_any_more(world: World, key: str) -> None:
    world.broken["/CVE-2027-1"] = (404, b"{}")
    world.words["CVE-2027-2"] = "LOW"
    _python(world, {**PSF, "aliases": ["CVE-2027-1"]})
    assert _alerts(world, key) == 1
    _python(world, {**PSF, "aliases": ["CVE-2027-2"]})
    assert _alerts(world, key, NOW + timedelta(days=1)) == 0
    assert "Low (CVE record)" in next(issue["body"] for issue in world.issues if "PSF-2026-57" in issue["title"])


@pytest.mark.parametrize("newest_first", [True, False])
@pytest.mark.parametrize("decided", [0, 1])
def test_a_decision_on_one_of_two_alerts_is_kept_and_named_in_the_other(decided: int, newest_first: bool, world: World, key: str) -> None:
    world.newest_first = newest_first
    _python(world, PSF)
    assert _alerts(world, key) == 0
    _python(world, PSF, CVE)
    assert _alerts(world, key, NOW + timedelta(days=1)) == 0
    pair = [issue for issue in world.issues if "Python 3.14.11" in issue["title"]]
    pair[decided]["state"] = "closed"
    before = pair[decided]["body"]
    _python(world, *LINKED)
    for day in (2, 3):
        assert _alerts(world, key, NOW + timedelta(days=day)) == 0
    other = pair[1 - decided]
    assert pair[decided]["state"] == "closed" and pair[decided]["body"] == before and other["state"] == "open" and len(world.issues) == 10
    assert _facts(other)["first_seen"] == ("2027-01-02T05:20Z" if decided else "2027-01-03T05:20Z")  # the decided one's date is over
    assert world.comments[0][0] == other["number"] and f"same as #{pair[decided]['number']}, which is decided" in world.comments[0][1] and len(world.comments) == 1
    other["state"] = "closed"
    assert _alerts(world, key, NOW + timedelta(days=30)) == 0 and len(world.issues) == 10 and len(world.comments) == 1


def test_a_still_newer_patch_joins_the_open_alert_and_keeps_its_date(world: World, key: str) -> None:
    world.words["CVE-2026-147483"] = "HIGH"
    world.tags.add("3.14.12")
    assert _alerts(world, key) == 0
    world.tags.add("3.14.13")
    assert _alerts(world, key, NOW + timedelta(days=5)) == 0 == _alerts(world, key, NOW + timedelta(days=6))
    alert, = [issue for issue in world.issues if "newer version" in issue["title"]]
    assert alert["title"].endswith("newer version, 3.14.13") and "Python 3.14.13 is out, and" in alert["body"] and "Decide by | 2027-01-09T05:20Z" in alert["body"]
    assert _mentions(world, "@amthorn78 Python 3.14.13 is out as well") == [alert["number"]] and len(world.comments) == 1
    alert["state"] = "closed"
    assert _alerts(world, key, NOW + timedelta(days=9)) == 0 and len(world.issues) == 12


@pytest.mark.parametrize("change", ["no longer shipped", "the same as another one", "a still newer patch"])
def test_a_state_that_could_not_be_stored_is_not_announced(change: str, world: World, key: str) -> None:
    """He may do what a notice says at once. So it may only say what is stored: else his click would count as a decision."""
    world.words |= {"CVE-2026-159501": "HIGH", "CVE-2026-147483": "HIGH"}
    main = tool.shipped_places(world.read)["main"]
    other = RECORDS["cpython", "3.14.11"][1]
    _python(world, PSF, CVE, other)
    world.tags.add("3.14.12")
    assert _alerts(world, key) == 0
    word = {"no longer shipped": "3.12.16", "the same as another one": "CVE-2026-159501", "a still newer patch": "newer version"}[change]
    issue = next(issue for issue in world.issues if word in issue["title"])
    world.broken[f"PATCH https://api.github.com/repos/amthorn78/glow-docs/issues/{issue['number']}"] = (503, b"")
    before = json.dumps(issue)
    with pytest.MonkeyPatch.context() as patch:
        if change == "no longer shipped":
            patch.setattr(tool, "shipped_places", lambda read, ref: {place: main for place in tool.PLACES})
        elif change == "the same as another one":
            _python(world, *LINKED, other)
        else:
            world.tags.add("3.14.13")
        assert _alerts(world, key, NOW + timedelta(days=1)) == 1
        assert json.dumps(issue) == before and issue["number"] not in [number for number, _ in world.comments]
        world.broken.clear()
        assert _alerts(world, key, NOW + timedelta(days=2)) == 0 and json.dumps(issue) != before
    assert [number for number, _ in world.comments].count(issue["number"]) == (0 if change == "no longer shipped" else 1)


def test_a_decision_covers_the_numbers_that_stood_in_the_alert(world: World, key: str) -> None:
    """A later link covers another number while the database has it. A wrong one must not hide another flaw for good."""
    _python(world, CVE)
    assert _alerts(world, key) == 0
    alert = next(issue for issue in world.issues if "Python 3.14.11" in issue["title"])
    alert["state"] = "closed"
    before = json.dumps(alert)
    _python(world, *LINKED)
    assert _alerts(world, key, NOW + timedelta(days=1)) == 0 and len(world.issues) == 9
    _python(world, PSF)
    assert _alerts(world, key, NOW + timedelta(days=2)) == 0 and len(world.issues) == 10 and world.issues[9]["title"] == "Security alert: PSF-2026-57 in Python 3.14.11"
    assert json.dumps(alert) == before and world.comments == []


@pytest.mark.parametrize("linked", ["before", "while"])
def test_an_undecided_alert_beside_a_decided_one_comes_back_with_its_version(linked: str, world: World, key: str) -> None:
    first, second = {"id": "GHSA-1"}, {"id": "CVE-1-1"}
    both = [{**first, "aliases": ["CVE-1-1"]}, {**second, "aliases": ["GHSA-1"]}]
    main = tool.shipped_places(world.read)["main"]
    world.records["flask", "2.3.3"] = [first, second]
    assert _alerts(world, key) == 0
    one, other = (next(issue for issue in world.issues if number + " in flask" in issue["title"]) for number in ("GHSA-1", "CVE-1-1"))
    one["state"] = "closed"
    if linked == "before":
        world.records["flask", "2.3.3"] = both
        assert _alerts(world, key, NOW + timedelta(days=1)) == 0
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(tool, "shipped_places", lambda read, ref: {place: main for place in tool.PLACES})
        assert _alerts(world, key, NOW + timedelta(days=2)) == 0 and other["state"] == "closed"
    world.records["flask", "2.3.3"] = both
    assert _alerts(world, key, NOW + timedelta(days=3)) == 0 and other["state"] == "open" and one["state"] == "closed"
    assert _mentions(world, f"same as #{one['number']}, which is decided") == [other["number"]]


def test_what_he_decided_after_the_version_came_back_stays_decided(world: World, key: str) -> None:
    """Two alerts were closed by the job. One of them came back with the numbers of both, and he decided it."""
    first, second = {"id": "GHSA-1"}, {"id": "CVE-1-1"}
    main = tool.shipped_places(world.read)["main"]
    world.records["flask", "2.3.3"] = [first, second]
    assert _alerts(world, key) == 0
    pair = [issue for issue in world.issues if "flask" in issue["title"]]
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(tool, "shipped_places", lambda read, ref: {place: main for place in tool.PLACES})
        assert _alerts(world, key, NOW + timedelta(days=1)) == 0
    world.records["flask", "2.3.3"] = [{**first, "aliases": ["CVE-1-1"]}, {**second, "aliases": ["GHSA-1"]}]
    assert _alerts(world, key, NOW + timedelta(days=2)) == 0
    back, = [issue for issue in pair if issue["state"] == "open"]
    assert _facts(back)["numbers"] == ["CVE-1-1", "GHSA-1"]
    back["state"] = "closed"
    before = json.dumps([world.issues, world.comments])
    for day in (3, 30):
        assert _alerts(world, key, NOW + timedelta(days=day)) == 0 and json.dumps([world.issues, world.comments]) == before


# --- one rule for what is written twice, and one for which alerts count (PR-40 review v2.0, F-6 to F-8) ---


def _places(world: World, **changed: object) -> pytest.MonkeyPatch:
    """What main, staging and production ship from now on."""
    now = {**tool.shipped_places(world.read), **changed}
    patch = pytest.MonkeyPatch()
    patch.setattr(tool, "shipped_places", lambda read, ref: now)
    return patch


@pytest.fixture
def ship(world: World) -> object:
    patches: list[pytest.MonkeyPatch] = []

    def change(**changed: object) -> None:
        while patches:
            patches.pop().undo()
        patches.append(_places(world, **changed))

    yield change
    while patches:
        patches.pop().undo()


@pytest.mark.parametrize("answer", ["before", "after", "another form"])
def test_a_closing_without_a_sure_answer_is_no_decision(answer: str, world: World, key: str, ship: object) -> None:
    """F-6. Main leaves a Python version that has the alert of a newer patch, and comes back to it."""
    main = tool.shipped_places(world.read)["main"]
    world.tags.add("3.14.12")
    assert _alerts(world, key) == 0
    patch = world.issues[-1]
    ship(main=lambda: main() - {("cpython", "3.14.11")} | {("cpython", "3.14.12")})
    plain, hit = world.http, []

    def http(url: str, body: object = None, token: str = "", method: str = "", tries: int = 2) -> tuple[int, bytes]:
        if not hit and method == "PATCH" and url.endswith(f"/{patch['number']}"):
            hit.append(body if answer == "before" else plain(url, body, token, method, tries))
            return (200, b"{}") if answer == "another form" else (0, b"")
        return plain(url, body, token, method, tries)

    world.http = http  # type: ignore[method-assign]
    assert _alerts(world, key, NOW + timedelta(days=1)) == 1 and hit
    assert _alerts(world, key, NOW + timedelta(days=2)) == 0 and patch["state"] == "closed"
    ship()
    assert _alerts(world, key, NOW + timedelta(days=3)) == 0 and patch["state"] == "open"


def test_no_reminder_of_a_date_that_was_lifted_while_the_answer_was_lost(world: World, key: str) -> None:
    world.words["CVE-2026-159501"] = "HIGH"
    _python(world, CVE)
    assert _alerts(world, key) == 0
    world.words["CVE-2026-159501"] = "LOW"
    world.lose = (len(world.writes), "after")
    assert _alerts(world, key, NOW + timedelta(days=7)) == 1 and "No date" in world.issues[7]["body"] and _mentions(world) == []


ONE, TWO = {"id": "CVE-2027-1"}, {"id": "CVE-2027-2"}
BOTH = [{**ONE, "aliases": ["CVE-2027-2"]}, {**TWO, "aliases": ["CVE-2027-1"]}]


def _flask(world: World, *records: dict, **words: str | None) -> list[dict]:
    world.records["flask", "2.3.3"] = list(records)
    world.words |= {f"CVE-2027-{name[-1]}": word for name, word in words.items()}
    return [issue for issue in world.issues if "flask" in issue["title"]]


@pytest.mark.parametrize("times", [1, 2])
def test_a_lowered_word_does_not_come_back_from_an_alert_that_the_job_closed(times: int, world: World, key: str, ship: object) -> None:
    """F-7. Only one of two alerts came back with the version. The other one still says High."""
    main = tool.shipped_places(world.read)["main"]
    _flask(world, ONE, TWO, _1="HIGH", _2="HIGH")
    assert _alerts(world, key) == 0
    ship(staging=main, production=main)
    assert _alerts(world, key, NOW + timedelta(days=1)) == 0
    ship()
    _flask(world, *BOTH)
    assert _alerts(world, key, NOW + timedelta(days=2)) == 0
    first, second = _flask(world, *BOTH, _1="LOW", _2="LOW")
    assert _alerts(world, key, NOW + timedelta(days=3)) == 0
    assert (first["state"], second["state"], _facts(first)["severity"], _facts(second)["severity"]) == ("open", "closed", "LOW", "HIGH")
    if times == 2:  # both are closed by the job now, and the first one holds the numbers of both
        ship(staging=main, production=main)
        assert _alerts(world, key, NOW + timedelta(days=4)) == 0
        ship()
    world.broken["/CVE-2027-"] = (503, b"")
    assert _alerts(world, key, NOW + timedelta(days=9)) == 1
    assert first["state"] == "open" and _facts(first)["severity"] == "LOW" and _mentions(world) == []


def test_a_high_word_is_not_lost_when_he_opens_a_decided_alert_while_nobody_answers(world: World, key: str) -> None:
    _flask(world, ONE, _1="LOW", _2="HIGH")
    assert _alerts(world, key) == 0
    first, = _flask(world, TWO)
    first["state"] = "closed"
    assert _alerts(world, key, NOW + timedelta(days=1)) == 0
    _, second = _flask(world, *BOTH)
    assert _alerts(world, key, NOW + timedelta(days=2)) == 0 and _facts(second)["numbers"] == ["CVE-2027-1", "CVE-2027-2"]
    first["state"] = "open"
    _answer(world, "2.3.3", {"code": 3})
    assert _alerts(world, key, NOW + timedelta(days=3)) == 1 == _alerts(world, key, NOW + timedelta(days=8))
    assert _facts(second)["same_as"] == first["number"] and _facts(first)["severity"] == "HIGH" and _mentions(world) == [first["number"]]


@pytest.mark.parametrize("other", ["points", "decided"])
def test_an_alert_takes_no_place_from_an_outdated_one(other: str, world: World, key: str, ship: object) -> None:
    """F-8. Staging leaves the version, and then its record can't be read."""
    main = tool.shipped_places(world.read)["main"]
    _python(world, PSF, CVE)
    ship(staging=main, production=main)
    assert _alerts(world, key) == 0
    first, second = (issue for issue in world.issues if "3.14.11" in issue["title"])
    if other == "decided":
        second["state"] = "closed"
    _python(world, *LINKED)
    assert _alerts(world, key, NOW + timedelta(days=1)) == 0
    ship(staging=lambda: {("click", "8.5.1")}, production=main)
    assert _alerts(world, key, NOW + timedelta(days=2)) == 0 and _facts(first)["places"] == ["main", "production"]
    ship(staging=lambda: tool.of_service(world.read, "HEAD", "nowhere"), production=main)
    assert _alerts(world, key, NOW + timedelta(days=3)) == 1 and _facts(first)["places"] == ["main", "production"]


def test_only_a_place_that_cannot_be_read_stays_as_it_was(world: World, key: str, ship: object) -> None:
    """Staging leaves the version on a day when production's record can't be read."""
    main = tool.shipped_places(world.read)["main"]
    _python(world, CVE)
    ship(staging=main, production=main)
    assert _alerts(world, key) == 0
    ship(staging=lambda: {("click", "8.5.1")}, production=lambda: tool.of_service(world.read, "HEAD", "nowhere"))
    assert _alerts(world, key, NOW + timedelta(days=1)) == 1
    alert, = [issue for issue in world.issues if "3.14.11" in issue["title"]]
    assert _facts(alert)["places"] == ["main", "production"]


@pytest.mark.parametrize("marked", [True, False])
def test_an_alert_that_the_job_closed_hides_no_later_patch(marked: bool, world: World, key: str, ship: object) -> None:
    """He opens a decided patch alert just before main leaves the version, so the job closes two. He decides the one that comes back."""
    main = tool.shipped_places(world.read)["main"]
    world.tags.add("3.14.12")
    assert _alerts(world, key) == 0
    first = world.issues[-1]
    first["state"] = "closed"
    world.tags.add("3.14.13")
    assert _alerts(world, key, NOW + timedelta(days=1)) == 0
    first["state"] = "open"
    ship(main=lambda: main() - {("cpython", "3.14.11")} | {("cpython", "3.14.13")})
    assert _alerts(world, key, NOW + timedelta(days=2)) == 0
    ship()
    if not marked:  # the mark "the same as" in the other one fails
        world.broken[f"PATCH https://api.github.com/repos/amthorn78/glow-docs/issues/{first['number'] + 1}"] = (503, b"")
    assert _alerts(world, key, NOW + timedelta(days=3)) == (0 if marked else 1) and first["state"] == "open"
    world.broken.clear()
    first["state"] = "closed"
    world.tags.add("3.14.14")
    assert _alerts(world, key, NOW + timedelta(days=4)) == 0
    assert "Security alert: Python 3.14.11 has a newer version, 3.14.14" in world.titles()


def test_a_stricter_word_counts_at_once_and_a_weaker_one_when_all_can_be_read(world: World, key: str) -> None:
    _flask(world, *BOTH, _1="LOW", _2="LOW")
    assert _alerts(world, key) == 0
    alert, = _flask(world, *BOTH, _2="CRITICAL")
    world.broken["/CVE-2027-1"] = (404, b"{}")
    assert _alerts(world, key, NOW + timedelta(days=1)) == 1
    assert "Critical (CVE record)" in alert["body"] and "Decide by | 2027-01-09T05:20Z" in alert["body"]
    _flask(world, *BOTH, _2="LOW")
    assert _alerts(world, key, NOW + timedelta(days=2)) == 1 and _facts(alert)["severity"] == "CRITICAL"
    world.broken.clear()
    assert _alerts(world, key, NOW + timedelta(days=3)) == 0 and _facts(alert)["severity"] == "LOW"


    # A new alert is strict while one of its records can't be read, whatever the others say.
    world.issues.clear()
    world.broken["/CVE-2027-1"] = (404, b"{}")
    assert _alerts(world, key, NOW + timedelta(days=4)) == 1 and _facts(_flask(world, *BOTH)[0])["severity"] is None


def test_a_high_word_of_an_alert_that_the_job_closed_counts_when_its_flaw_is_listed_again(world: World, key: str, ship: object) -> None:
    """The version came back without that flaw. Now it is listed again, as the same as one with an open alert, and no word can be read."""
    main = tool.shipped_places(world.read)["main"]
    _flask(world, ONE, TWO, _1="LOW", _2="HIGH")
    assert _alerts(world, key) == 0
    ship(staging=main, production=main)
    assert _alerts(world, key, NOW + timedelta(days=1)) == 0
    ship()
    low, high = _flask(world, ONE)
    assert _alerts(world, key, NOW + timedelta(days=2)) == 0 and (low["state"], high["state"]) == ("open", "closed")
    _flask(world, *BOTH)
    world.broken["/CVE-2027-"] = (503, b"")
    assert _alerts(world, key, NOW + timedelta(days=3)) == 1
    assert _facts(low)["severity"] == "HIGH" and "Decide by | 2027-01-09T05:20Z" in low["body"]


def test_the_open_alert_goes_on_beside_an_earlier_one_that_the_job_closed(world: World, key: str, ship: object) -> None:
    """The version came back with the flaw of the later alert only. Now the database says that the two are one."""
    main = tool.shipped_places(world.read)["main"]
    _flask(world, ONE)
    assert _alerts(world, key) == 0
    _flask(world, ONE, TWO)
    assert _alerts(world, key, NOW + timedelta(days=1)) == 0
    ship(staging=main, production=main)
    assert _alerts(world, key, NOW + timedelta(days=2)) == 0
    ship()
    earlier, later = _flask(world, TWO)
    assert _alerts(world, key, NOW + timedelta(days=3)) == 0 and (earlier["state"], later["state"]) == ("closed", "open")
    _flask(world, *BOTH)
    assert _alerts(world, key, NOW + timedelta(days=4)) == 0 and (earlier["state"], later["state"]) == ("closed", "open")
    assert _facts(earlier)["same_as"] == later["number"] and _facts(later)["numbers"] == ["CVE-2027-1", "CVE-2027-2"] and _facts(later)["first_seen"] == "2027-01-02T05:20Z"


def test_what_he_decided_stays_decided_when_the_other_alert_could_not_be_marked(world: World, key: str, ship: object) -> None:
    main = tool.shipped_places(world.read)["main"]
    _flask(world, ONE, TWO)
    assert _alerts(world, key) == 0
    ship(staging=main, production=main)
    assert _alerts(world, key, NOW + timedelta(days=1)) == 0
    ship()
    first, second = _flask(world, *BOTH)
    world.broken[f"PATCH https://api.github.com/repos/amthorn78/glow-docs/issues/{second['number']}"] = (503, b"")
    assert _alerts(world, key, NOW + timedelta(days=2)) == 1 and first["state"] == "open"
    world.broken.clear()
    first["state"] = "closed"
    assert _alerts(world, key, NOW + timedelta(days=3)) == 0 and second["state"] == "closed"


def test_an_alert_that_the_job_closed_says_to_which_one_it_belongs(world: World, key: str, ship: object) -> None:
    main = tool.shipped_places(world.read)["main"]
    _flask(world, ONE, TWO)
    assert _alerts(world, key) == 0
    ship(staging=main, production=main)
    assert _alerts(world, key, NOW + timedelta(days=1)) == 0
    first, second = _flask(world, *BOTH)
    assert "| Where | nowhere any more |" in first["body"] and "no longer shipped" in second["body"]
    assert "It opens again if that version comes back with this flaw." in second["body"]
    ship()
    assert _alerts(world, key, NOW + timedelta(days=2)) == 0 and second["state"] == "closed"
    assert f"the same as #{first['number']}. The job closed this alert" in second["body"] and "no longer shipped" not in second["body"]
    assert second["number"] not in [number for number, _ in world.comments]


@pytest.mark.parametrize("staging_keeps_it", [True, False])
def test_the_alert_of_a_newer_patch_comes_back_with_main_while_the_tags_cannot_be_read(staging_keeps_it: bool, world: World, key: str, ship: object) -> None:
    """A rollback of main. A patch that came out stays out, also on a day when nobody can list them."""
    main = tool.shipped_places(world.read)["main"]
    world.tags.add("3.14.12")
    world.words["CVE-2026-147483"] = "HIGH"
    served = {"staging": main} if staging_keeps_it else {}
    ship(**served)
    assert _alerts(world, key) == 0
    patch = world.issues[-1]
    before = _facts(patch)
    ship(main=lambda: main() - {("cpython", "3.14.11")} | {("cpython", "3.14.12")}, **served)
    assert _alerts(world, key, NOW + timedelta(days=1)) == 0 and patch["state"] == ("open" if staging_keeps_it else "closed")
    ship(**served)
    for day in (2, 7):
        assert tool.alerts("none", world.read, world.http, _silent, NOW + timedelta(days=day), {**APP, "KNOWN_FLAWS_APP_KEY": key}) == 1
        assert patch["state"] == "open" and {name: value for name, value in _facts(patch).items() if name != "returns"} == before
    assert patch["number"] in _mentions(world)


def test_the_alert_of_a_newer_patch_stays_closed_while_nobody_knows_what_main_has(world: World, key: str, ship: object) -> None:
    main = tool.shipped_places(world.read)["main"]
    world.tags.add("3.14.12")
    assert _alerts(world, key) == 0
    patch = world.issues[-1]
    ship(main=lambda: main() - {("cpython", "3.14.11")} | {("cpython", "3.14.12")})
    written = len(world.writes)
    assert _alerts(world, key, NOW + timedelta(days=1)) == 0 and patch["state"] == "closed"
    assert len(world.writes) - written == len(world.titles("closed")) == 4  # one request closes an alert, and no other follows
    before = json.dumps(patch)
    ship(main=lambda: tool.of_commit(lambda ref, path: "", "HEAD", "main"))
    assert _alerts(world, key, NOW + timedelta(days=2)) == 1 and json.dumps(patch) == before


def test_the_alert_of_a_newer_patch_says_only_what_is_true_after_main_left(world: World, key: str, ship: object) -> None:
    """Main takes the newer patch, and staging and production follow weeks later. So the alert stays open, but it isn't about main any more."""
    main = tool.shipped_places(world.read)["main"]
    moved = {"main": lambda: main() - {("cpython", "3.14.11")} | {("cpython", "3.14.12")}, "staging": main, "production": main}
    world.tags.add("3.14.12")
    assert _alerts(world, key) == 0
    patch = world.issues[-1]
    before = patch["body"]
    assert "| Where | main |" in before and "`main` has 3.14.11." in before
    ship(**moved)
    assert _alerts(world, key, NOW + timedelta(days=1)) == 0 and patch["state"] == "open"
    after = patch["body"]
    assert _facts(patch)["places"] == [] and "| Where | not in `main` any more |" in after and "`main` has another version now" in after
    assert "`main` doesn't have 3.14.11 any more" in after and "`main` has 3.14.11" not in after and "Please decide" not in after and "You choose" not in after
    assert "Severity" not in after  # it follows main's flaws, and main has others now
    ship(**moved | {"main": lambda: tool.of_commit(lambda ref, path: "", "HEAD", "main")})  # today nobody knows what main has
    assert _alerts(world, key, NOW + timedelta(days=2)) == 1 and patch["body"] == after
    ship(staging=main, production=main)
    assert _alerts(world, key, NOW + timedelta(days=3)) == 0 and patch["body"] == before


@pytest.mark.parametrize("staging", ["read", "not read"])
def test_an_opened_alert_of_a_newer_patch_is_not_called_unshipped_after_a_rollback(staging: str, world: World, key: str, ship: object) -> None:
    """Main has left the version and production goes back to it. He opens the alert that the job closed."""
    main = tool.shipped_places(world.read)["main"]
    world.tags.add("3.14.12")
    assert _alerts(world, key) == 0
    patch = world.issues[-1]
    left = {"main": lambda: main() - {("cpython", "3.14.11")} | {("cpython", "3.14.12")}}
    ship(**left)
    assert _alerts(world, key, NOW + timedelta(days=1)) == 0 and patch["state"] == "closed"
    assert "is no longer shipped" in patch["body"] and "It opens again if `main` comes back to that version." in patch["body"]
    ship(**left, production=main, **({} if staging == "read" else {"staging": lambda: tool.of_service(world.read, "HEAD", "nowhere")}))
    assert _alerts(world, key, NOW + timedelta(days=2)) == (staging != "read") and patch["state"] == "closed"
    patch["state"] = "open"
    assert _alerts(world, key, NOW + timedelta(days=3)) == (staging != "read") and patch["state"] == "open"
    assert "no longer shipped" not in patch["body"].partition("The job closes")[0] and "| Where | not in `main` any more |" in patch["body"]
    assert "gone" not in _facts(patch) and patch["number"] not in _mentions(world, "is shipped again")


def test_a_late_notice_does_not_say_shipped_again_after_the_version_left_again(world: World, key: str, ship: object) -> None:
    """The version comes back, and that notice is lost. Before the next run main leaves it again."""
    main = tool.shipped_places(world.read)["main"]
    world.tags.add("3.14.12")
    assert _alerts(world, key) == 0
    left = {"main": lambda: main() - {("cpython", "3.14.11")} | {("cpython", "3.14.12")}}
    ship(**left)
    assert _alerts(world, key, NOW + timedelta(days=1)) == 0
    ship()
    world.broken["/comments"] = (503, b"")
    assert _alerts(world, key, NOW + timedelta(days=2)) == 1 and len(world.titles()) == 13  # all are open again, and the failed check
    world.broken.clear()
    ship(**left, staging=lambda: tool.of_service(world.read, "HEAD", "nowhere"))
    assert _alerts(world, key, NOW + timedelta(days=3)) == 1 and _mentions(world, "is shipped again") == []
    ship()
    for day in (4, 5):
        assert _alerts(world, key, NOW + timedelta(days=day)) == 0 and len(_mentions(world, "3.14.11 is shipped again")) == 4


def test_two_patch_alerts_become_one_also_while_the_tags_cannot_be_read(world: World, key: str) -> None:
    world.tags.add("3.14.12")
    assert _alerts(world, key) == 0
    first = world.issues[-1]
    first["state"] = "closed"
    world.tags.add("3.14.13")
    assert _alerts(world, key, NOW + timedelta(days=1)) == 0
    first["state"] = "open"
    assert tool.alerts("none", world.read, world.http, _silent, NOW + timedelta(days=2), {**APP, "KNOWN_FLAWS_APP_KEY": key}) == 1
    assert _facts(first)["numbers"] == ["3.14.12", "3.14.13"] and "3.14.13" in first["title"]
    assert [_facts(issue)["same_as"] for issue in world.issues if issue["title"].endswith("3.14.13") and issue is not first] == [first["number"]]


def test_a_decided_flaw_whose_number_is_missing_for_a_day_brings_no_date(world: World, key: str) -> None:
    _python(world, {**PSF, "aliases": ["CVE-2026-159501"]})
    world.words["CVE-2026-159501"] = "LOW"
    world.tags.add("3.14.12")
    assert _alerts(world, key) == 0
    flaw, patch = (next(issue for issue in world.issues if word in issue["title"]) for word in ("PSF-2026-57", "newer version"))
    flaw["state"] = "closed"
    before = patch["body"]
    _python(world, PSF)
    assert _alerts(world, key, NOW + timedelta(days=8)) == 0 and patch["body"] == before and _mentions(world) == []


@pytest.mark.parametrize("silent", ["a record", "the database"])
def test_a_version_that_comes_back_names_only_where_it_is_now(silent: str, world: World, key: str, ship: object) -> None:
    main = tool.shipped_places(world.read)["main"]
    _python(world, CVE)
    ship(staging=main)
    assert _alerts(world, key) == 0
    alert = world.issues[7]
    leaves = lambda: {("click", "8.5.1")}  # noqa: E731
    ship(main=leaves, staging=leaves)
    assert _alerts(world, key, NOW + timedelta(days=1)) == 0 and alert["state"] == "closed" and _facts(alert)["places"] == []
    if silent == "a record":
        ship(staging=lambda: tool.of_service(world.read, "HEAD", "nowhere"))
    else:
        ship(main=leaves, staging=main)
        world.broken[tool.OSV] = (503, b"")
    assert _alerts(world, key, NOW + timedelta(days=2)) == 1 and alert["state"] == "open"
    assert _facts(alert)["places"] == (["main"] if silent == "a record" else ["staging"])


def test_an_alert_does_not_name_main_after_main_left_while_a_record_cannot_be_read(world: World, key: str, ship: object) -> None:
    """Staging never had the version as far as anybody knows, but today nobody can say so. The alert stays open, with its date."""
    main = tool.shipped_places(world.read)["main"]
    _python(world, CVE)
    world.words["CVE-2026-159501"] = "HIGH"
    assert _alerts(world, key) == 0
    ship(main=lambda: {("click", "8.5.1")}, staging=lambda: tool.of_service(world.read, "HEAD", "nowhere"))
    assert _alerts(world, key, NOW + timedelta(days=1)) == 1
    alert = world.issues[7]
    assert alert["state"] == "open" and "| Where | not known while a record can't be read |" in alert["body"] and "Decide by | 2027-01-09T05:20Z" in alert["body"]
    ship(main=main, staging=lambda: tool.of_service(world.read, "HEAD", "nowhere"))
    assert _alerts(world, key, NOW + timedelta(days=2)) == 1 and _facts(alert)["places"] == ["main"]
    ship(main=lambda: {("click", "8.5.1")})
    assert _alerts(world, key, NOW + timedelta(days=3)) == 0 and alert["state"] == "closed"


def test_an_alert_that_he_opens_is_not_said_to_be_shipped_again_while_nobody_knows(world: World, key: str, ship: object) -> None:
    main = tool.shipped_places(world.read)["main"]
    _flask(world, ONE, _1="HIGH")
    assert _alerts(world, key) == 0
    ship(staging=main, production=main)
    assert _alerts(world, key, NOW + timedelta(days=1)) == 0
    alert, = _flask(world, ONE)
    alert["state"] = "open"
    before = alert["body"]
    ship(staging=main, production=lambda: tool.of_service(world.read, "HEAD", "nowhere"))
    for day in (2, 8):  # also when its old date has passed: nothing to decide, as far as anybody knows
        assert _alerts(world, key, NOW + timedelta(days=day)) == 1 and alert["body"] == before and _mentions(world) == _mentions(world, "is shipped again") == []
    ship(staging=main, production=main)
    assert _alerts(world, key, NOW + timedelta(days=9)) == 0 and alert["state"] == "closed"


def test_a_silent_service_changes_no_fact_of_any_alert(key: str) -> None:
    """Closed list: each state that the alerts of one flaw or one patch can be in, and each service that can be silent."""
    usual = tool.shipped_places(World().read)["main"]
    everywhere, nowhere = (usual, usual), (lambda: {("click", "8.5.1")},) * 2

    def prepared(state: str) -> World:
        world = World()
        world.words["CVE-2026-159501"] = "HIGH"
        first, later = ((CVE,), (CVE,)) if state in ("one", "unlisted") else ((PSF, CVE), LINKED)
        world.tags.add("3.14.12")
        steps = [(first, everywhere), (later, everywhere)]
        if state == "closed by the job":
            steps[1:] = [(first, nowhere), (later, everywhere)]
        if state == "unlisted":
            steps.append(((), everywhere))
        for day, (records, served) in enumerate(steps):
            _python(world, *records)
            if day == 1 and state == "decided":
                next(issue for issue in world.issues if "CVE-2026-159501 in" in issue["title"])["state"] = "closed"
            left = {"main": lambda: {("cpython", "3.14.12")}} if served is nowhere else {}
            patch = _places(world, staging=served[0], production=served[1], **left)
            assert _alerts(world, key, NOW + timedelta(days=day / 2)) == 0, (state, day)
            patch.undo()
        world.words["CVE-2026-159501"] = "LOW"
        world.tags.add("3.14.13")
        patch = _places(world, staging=usual, production=nowhere[0])
        assert _alerts(world, key, NOW + timedelta(days=2)) == 0, state
        patch.undo()
        return world

    for state in ("one", "two, one points", "decided", "closed by the job", "unlisted"):
        for silent in ("the database", "the severities", "the tags", "main", "staging", "production"):
            world = prepared(state)
            before = [_facts(issue) for issue in world.issues]
            if silent in ("the database", "the severities"):
                world.broken[tool.OSV if silent == "the database" else "/CVE-2026-159501"] = (503, b"")
            unread = {silent: lambda: tool.of_service(world.read, "HEAD", "nowhere")} if silent in tool.PLACES else {}
            patch = _places(world, **{"staging": usual, "production": nowhere[0], **unread})
            tags = _silent if silent == "the tags" else lambda: world.tags
            assert tool.alerts("none", world.read, world.http, tags, NOW + timedelta(days=9), {**APP, "KNOWN_FLAWS_APP_KEY": key}) == (0 if (state, silent) == ("unlisted", "the severities") else 1), (state, silent)
            patch.undo()
            after = [_facts(issue) for issue in world.issues if issue["title"] != "Security check failed"]
            assert after == before and _mentions(world) == [], (state, silent)


def test_a_newer_patch_after_a_way_back_and_after_a_decision(world: World, key: str) -> None:
    world.words["CVE-2026-147483"] = "HIGH"
    world.tags.add("3.14.12")
    assert _alerts(world, key) == 0
    first = world.issues[-1]
    # Main leaves this version and comes back to it, and a still newer patch came out in between: the first date counts.
    served = tool.shipped_places(world.read)["staging"]
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(tool, "shipped_places", lambda read, ref: {place: served for place in tool.PLACES})
        assert _alerts(world, key, NOW + timedelta(days=1)) == 0 and first["state"] == "closed"
    world.tags.add("3.14.13")
    assert _alerts(world, key, NOW + timedelta(days=2)) == 0
    assert first["state"] == "open" and "3.14.13" in first["title"] and _facts(first)["first_seen"] == "2027-01-02T05:20Z" and len(world.issues) == 12
    # After his decision the next one is new. He opens the old one again, so the new one points to it. That hides no later patch.
    first["state"] = "closed"
    world.tags.add("3.14.14")
    assert _alerts(world, key, NOW + timedelta(days=3)) == 0 and len(world.issues) == 13
    first["state"] = "open"
    assert _alerts(world, key, NOW + timedelta(days=4)) == 0 and _facts(world.issues[12])["same_as"] == 12
    first["state"] = "closed"
    world.tags.add("3.14.15")
    assert _alerts(world, key, NOW + timedelta(days=5)) == 0
    assert "Security alert: Python 3.14.11 has a newer version, 3.14.15" in world.titles()


def test_the_alerts_follow_todays_main_when_an_old_run_is_repeated(world: World, key: str) -> None:
    """GitHub checks out the commit of the old run again. Main may ship other versions since."""
    read, asked = world.read, []
    world.read = lambda ref, path: (asked.append(ref), read(ref, path))[1]  # type: ignore[method-assign,func-returns-value]
    assert _alerts(world, key) == 0 and "HEAD" not in asked and "origin/main" in asked
    asked.clear()
    assert _check(world) == 0 and "HEAD" in asked and "origin/main" not in asked


def _story(lose: tuple[int, str] | None = None) -> World:
    """Two alerts that become one, a reminder, a version that goes and comes back, a failed check, two newer patches, an
    owner who was removed, and main that leaves the version with the newer patch and comes back to it.

    Each day has two runs. The write that is lost hits one of them; the next one is an ordinary run."""
    world = World()
    world.lose = lose
    world.words |= {"CVE-2026-147483": "HIGH", "CVE-2026-159501": "HIGH"}
    world.records["cpython", "3.12.16"] = world.records["cpython", "3.12.16"][:1]
    other = RECORDS["cpython", "3.14.11"][1]
    main = tool.shipped_places(world.read)["main"]
    days = [(0, (PSF, other)), (1, (PSF, CVE, other)), (2, (*LINKED, other)), (7, None), (8, "unshipped"), (9, "a failed check"), (10, "3.14.12"), (14, "3.14.13"), (15, "main leaves"), (16, None), (22, None)]
    for day, change in days:
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(tool, "sign_in", lambda *_: ("glow-alerts[bot]", "short-lived"))
            if isinstance(change, tuple):
                _python(world, *change)
            elif change == "unshipped":
                patch.setattr(tool, "shipped_places", lambda read, ref: {place: main for place in tool.PLACES})
            elif change == "main leaves":
                usual = tool.shipped_places(world.read)
                patch.setattr(tool, "shipped_places", lambda read, ref: {**usual, "main": lambda: main() - {("cpython", "3.14.11")} | {("cpython", "3.14.13")}})
            elif change in ("3.14.12", "3.14.13"):
                world.tags.add(change)
                world.issues[0]["assignees"] = []
            world.records["gunicorn", "21.2.0"] = [] if change == "a failed check" else RECORDS["gunicorn", "21.2.0"]
            for part in (0, 0.2):
                with contextlib.suppress(KeyboardInterrupt):
                    _alerts(world, "", NOW + timedelta(days=day + part))
    return world


def _outcome(world: World, times: bool) -> tuple[list, list, list]:
    """The alerts with their facts and owners, and every notice. The issue of the failed check is looked at apart: a lost write opens it."""
    failed = [issue for issue in world.issues if issue["title"] == "Security check failed"]
    names = {issue["number"]: issue["title"] for issue in world.issues}
    alerts, notices = [], []
    for issue in world.issues:
        if issue not in failed:
            facts = {**_facts(issue), "same_as": names.get(_facts(issue).get("same_as"))}
            alerts.append((issue["title"], issue["state"], [one["login"] for one in issue["assignees"]], {k: v for k, v in facts.items() if times or k != "first_seen"}))
    for number, text in world.comments:
        if number not in [issue["number"] for issue in failed]:
            text = re.sub(r"#(\d+)", lambda found: names[int(found[1])], text.partition("\n\n<!--")[0])
            notices.append((names[number], text if times else re.sub(r"\d{4}-\d\d-\d\dT\d\d:\d\dZ", "", text)))
    closed = [(issue["state"], len(issue["assignees"]), [number for number, _ in world.comments].count(issue["number"])) for issue in failed]
    return sorted(alerts, key=str), sorted(notices), closed


@pytest.mark.parametrize("effect", ["before", "after", "stops"])
def test_after_any_lost_write_the_next_run_ends_where_an_undisturbed_one_does(effect: str) -> None:
    """Closed list: every write of the story, refused before it takes effect, done while only its answer is lost, or the last one of a run that stops."""
    whole = _story()
    forms = {re.sub(r"/repos/amthorn78/glow-docs|/\d+", "", write) for write in whole.writes}
    assert forms == {"POST /issues ['assignees', 'body', 'labels', 'title']", "PATCH /issues ['assignees', 'labels']", "POST /issues/comments ['body']", "PATCH /issues ['body']",
                     "PATCH /issues ['body', 'state']", "PATCH /issues ['body', 'title']", "PATCH /issues ['state']"}
    assert len(set(whole.comments)) == len(whole.comments)
    for lost, write in enumerate(whole.writes):
        # An alert that this run couldn't write, or didn't get to, is first seen later.
        times = effect == "after" or effect == "before" and not write.endswith("['assignees', 'body', 'labels', 'title']")
        world = _story((lost, effect))
        again = _outcome(world, times)
        assert again[:2] == (_outcome(whole, times)[:2]), (lost, write)
        assert set(again[2]) == {("closed", 1, 1)}, (lost, write)


def test_the_next_page_is_read_and_an_empty_continuation_is_the_end(world: World, key: str) -> None:
    plain, pages = world.http, {None: {"vulns": [PSF], "next_page_token": "a"}, "a": {"vulns": [CVE], "next_page_token": ""}}
    world.http = lambda url, body=None, *a, **k: (  # type: ignore[method-assign]
        (200, json.dumps(pages[body.get("page_token")]).encode()) if url == tool.OSV and body["version"] == "v3.14.11" else plain(url, body, *a, **k))
    assert _check(world) == 0 == _alerts(world, key)
    assert len([title for title in world.titles() if "Python 3.14.11" in title]) == 2


@pytest.mark.parametrize("form", [["page"], []])
def test_a_continuation_of_another_form_is_reported_and_the_other_alerts_are_written(form: list, world: World, key: str, capsys: pytest.CaptureFixture[str]) -> None:
    _answer(world, "v3.14.11", {"vulns": RECORDS["cpython", "3.14.11"], "next_page_token": form})
    assert _alerts(world, key) == 1
    assert "NOT COVERED N-6: the database on cpython 3.14.11: unexpected form" in capsys.readouterr().out
    assert len(world.titles()) == 9 and "N-6: " in next(issue["body"] for issue in world.issues if issue["title"] == "Security check failed")


@pytest.mark.parametrize(("part", "drill"), [("POST https://api.github.com/repos/amthorn78/glow-docs/issues", "none"), ("PATCH ", "none"), ("/comments", "known-flaw"),
                                            ("POST https://api.github.com/repos/amthorn78/glow-docs/issues/1/comments", "known-flaw"), ("issues?state=all", "none")])
@pytest.mark.parametrize("answer", [b"<html>", b"[7]"])
def test_an_answer_of_github_in_another_form_is_red_and_named(part: str, drill: str, answer: bytes, world: World, key: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert _alerts(world, key, drill=drill) == 0
    for issue in world.issues:
        issue["assignees"] = []
    if part.endswith("/issues"):
        world.issues.clear()
    capsys.readouterr()
    world.broken[part] = (201 if part.startswith("POST") else 200, answer)
    assert _alerts(world, key, NOW + timedelta(days=1), drill) == 1
    assert re.search(r"NOT COVERED N-[69]: ", capsys.readouterr().out)


@pytest.mark.parametrize("runs", [["text"], [{}], [{"run_started_at": 7}], [{"run_started_at": "yesterday"}], [{"run_started_at": "2027-01-02T05:00:00"}]])
def test_a_list_of_runs_in_another_form_is_red_and_named(runs: list, world: World, key: str, capsys: pytest.CaptureFixture[str]) -> None:
    world.runs = runs
    assert tool.watch(world.http, NOW, {**APP, "KNOWN_FLAWS_APP_KEY": key}, lambda: NOW) == 1
    assert "NOT COVERED N-6: GitHub, the daily runs" in capsys.readouterr().out and world.issues == []


# --- drills -----------------------------------------------------------------------------------


def test_the_drills_are_marked_and_never_count(world: World, key: str) -> None:
    assert _alerts(world, key, drill="known-flaw") == 0
    assert _alerts(world, key, drill="failed-check") == 1
    assert world.titles() == ["[TEST] Security alert: GHSA-w3h3-4rj7-4ph4 in gunicorn 21.2.0", "[TEST] Security check failed"]
    assert all("This is a test" in issue["body"] for issue in world.issues)
    world.issues[0]["assignees"] = []
    for _ in range(2):  # the same alert with its owner and its reminder, and nothing new the third time
        assert _alerts(world, key, drill="known-flaw") == 0
        assert len(world.issues) == 2 and [number for number, _ in world.comments] == [1] and _owners(world) == [{"amthorn78"}] * 2
    assert _alerts(world, key) == 0
    assert len(world.titles()) == 12 and world.titles("closed") == ["[TEST] Security check failed"]


def test_a_drill_can_be_repeated_after_its_alert_was_closed_and_names_a_missing_control(world: World, key: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert _alerts(world, key, drill="known-flaw") == 0
    world.issues[0]["state"] = "closed"
    assert _alerts(world, key, drill="known-flaw") == 0
    assert len(world.issues) == 2 and world.issues[1]["title"] == world.issues[0]["title"] and world.issues[1]["state"] == "open"
    assert _alerts(world, key, drill="failed-check") == 1
    world.records["gunicorn", "21.2.0"] = []
    assert _alerts(world, key) == 1  # an incomplete run leaves the test alert open
    assert "[TEST] Security check failed" in world.titles()
    capsys.readouterr()
    assert _alerts(world, key, drill="known-flaw") == 1 and "N-8: the control gunicorn 21.2.0" in capsys.readouterr().out


def test_a_failed_check_shows_the_reason_of_the_last_run(world: World, key: str) -> None:
    world.records["gunicorn", "21.2.0"] = []
    assert _alerts(world, key) == 1
    world.records["gunicorn", "21.2.0"] = RECORDS["gunicorn", "21.2.0"]
    world.tags.remove("3.12.16")
    assert _alerts(world, key, NOW + timedelta(days=1)) == 1
    failed = [issue for issue in world.issues if issue["title"] == "Security check failed"]
    assert len(failed) == 1 and "N-4: " in failed[0]["body"] and "N-8: " not in failed[0]["body"] and "Since | 2027-01-02T05:20Z" in failed[0]["body"]
    assert world.comments == []


# --- a proposed change ------------------------------------------------------------------------


def test_a_change_is_red_only_for_a_flaw_that_main_does_not_have(world: World, capsys: pytest.CaptureFixture[str]) -> None:
    assert _check(world, "origin/main") == 0
    out = capsys.readouterr().out
    assert "flaws that main has too: 3" in out and "PSF-" not in out and len([v for v in world.asked if v not in tool.CONTROLS]) == 17
    read = world.read
    world.read = lambda ref, path: read(ref, path).replace("flask==3.1.3", "flask==2.3.3") if (ref, path) == ("HEAD", tool.LOCK) else read(ref, path)  # type: ignore[method-assign]
    assert _check(world, "origin/main") == 1
    out = capsys.readouterr().out
    assert "BROUGHT IN GHSA-68rp-wp8r-4726 in flask 2.3.3" in out and "PSF-" not in out


def test_a_change_that_cannot_be_compared_with_main_names_no_flaw(world: World, capsys: pytest.CaptureFixture[str]) -> None:
    """Without main's side a flaw of main would look new, and the log is public."""
    read = world.read
    world.read = lambda ref, path: "" if (ref, path) == ("origin/main", tool.LOCK) else read(ref, path)  # type: ignore[method-assign]
    assert _check(world, "origin/main") == 1
    out = capsys.readouterr().out
    assert "NOT COVERED N-1: the lock of origin/main" in out and out.endswith("result: not covered\n")
    assert not re.search(r"PSF-|CVE-|GHSA-|PYSEC-", out)


# --- the workflows ------------------------------------------------------------------------------


def _workflow(name: str) -> str:
    text = (ROOT / ".github/workflows" / name).read_text(encoding="utf-8")
    return "".join(line for line in text.splitlines(keepends=True) if not line.lstrip().startswith("#"))


def test_only_mains_own_job_holds_the_credential() -> None:
    text = _workflow("known-flaws.yml")
    head, jobs = text.split("\njobs:\n")
    reading, writing = jobs.split("\n  alerts:\n")
    assert re.findall(r"(?m)^  ([a-z_]+):", head.split("\npermissions:")[0]) == ["pull_request", "push", "schedule", "workflow_dispatch"]
    assert "\npermissions:\n  contents: read\n" in head and "write" not in re.sub(r"description: .*", "", text)
    for word in ("secrets.", "vars.", "environment:", "github.token"):
        assert word not in head + reading
    assert "if: ${{ !cancelled() && github.event_name != 'pull_request' && github.ref == 'refs/heads/main' }}" in writing
    assert "ref: ${{ github.sha }}" in writing and "needs." not in text and "pull_request.head" not in writing
    assert text.count("secrets.") == 1 and writing.count("      name: security-alerts\n      deployment: false\n") == 1


def test_the_workflows_share_what_keeps_them_safe() -> None:
    crons = []
    for name in ("known-flaws.yml", "known-flaws-watch.yml"):
        text = _workflow(name)
        assert "pull_request_target" not in text and "workflow_run" not in text and "${{" not in "".join(re.findall(r"run: .*", text))
        assert text.count("actions/checkout@v4") == text.count("persist-credentials: false") == text.count("fetch-depth: 0")
        assert set(re.findall(r"uses: (\S+)", text)) <= {"actions/checkout@v4", "actions/setup-python@v5"}
        assert "      group: known-flaws-alerts\n      queue: max\n" in text
        crons += re.findall(r"cron: '([^']+)'", text)
    assert len(set(crons)) == 2
    watch = _workflow("known-flaws-watch.yml")
    assert "\npermissions:\n  actions: read\n  contents: read\n" in watch and "if: ${{ github.ref == 'refs/heads/main' }}" in watch
    assert re.findall(r"(?m)^  ([a-z_]+):", watch.split("\npermissions:")[0]) == ["push", "schedule"]
    assert tool.DAILY == "known-flaws.yml"


def test_a_change_of_the_tool_or_of_the_served_record_runs_this_test() -> None:
    for path in ("tools/ci/known_flaws.py", tool.SERVED):
        assert classifier.changed_test_targets(ROOT, (path,)) == ("tests/tools/test_known_flaws.py",)
    assert classifier.changed_test_targets(ROOT, ("tools/ci/build_tools.lock",)) == ()
