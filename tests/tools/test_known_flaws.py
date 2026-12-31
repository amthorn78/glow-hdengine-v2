"""Owner test for tools/ci/known_flaws.py, its two workflows and tools/ci/served_releases.json
(HDE-CRD-0006 S05, WU-PR-09).

The answers of the database and the CVE service are recorded ones of 2026-12-31, shortened to the
fields that the tool reads. GitHub is a small stand-in that keeps issues in memory. It tests what
the tool decides, never that a notification arrives: WU-OPS-05 shows that on the real services.
"""
from __future__ import annotations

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

    def read(self, ref: str, path: str) -> str:
        if path in self.files and ref in ("HEAD", MAIN):
            return self.files[path]
        if path == tool.SERVED:
            return json.dumps({e: {"release_metadata": f"{OPS}/release-metadata-candidate.json", "serving": f"{OPS}/{d}/attempt-1/serving-last.json"}
                               for e, d in (("production", "p1"), ("staging", "s1"))})
        return tool.git_show(MAIN if ref in ("HEAD", "origin/main") else ref, path)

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
            page = int(re.search(r"&page=(\d+)", path)[1])
            return 200, json.dumps(self.issues[(page - 1) * 100: page * 100]).encode()
        if path.endswith("/comments"):
            self.comments.append((int(path.split("/")[-2]), body["body"]))
            return 201, b"{}"
        if method == "POST":
            issue = {"number": len(self.issues) + 1, "state": "open", "user": {"login": "glow-alerts[bot]"}, "title": body["title"], "body": body["body"],
                     "assignees": [{"login": name} for name in body["assignees"]], "labels": [{"name": name} for name in body["labels"]]}
            self.issues.append(issue)
            return 201, json.dumps(issue).encode()
        self.issues[int(path.split("/")[-1]) - 1].update(body)
        return 200, b"{}"

    def titles(self, state: str = "open") -> list[str]:
        return [issue["title"] for issue in self.issues if issue["state"] == state]


@pytest.fixture
def world() -> World:
    return World()


def _alerts(world: World, key: str, now: datetime = NOW, drill: str = "none") -> int:
    return tool.alerts(drill, world.read, world.http, lambda: world.tags, now, {**APP, "KNOWN_FLAWS_APP_KEY": key})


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
    elif case == "N-6 aliases that are no list":
        world.records["click", "8.5.1"] = [{"id": "CVE-2026-1", "aliases": 7}]
    elif case == "N-6 a severity of another form":
        world.broken["/CVE-2023-24329"] = (200, b'{"containers": {"cna": "a text"}}')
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
         "N-6 a record without a number", "N-6 aliases that are no list", "N-6 a severity of another form", "N-7 a page repeats", "N-7 a page is missing", "N-8 a control without its flaw",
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
    assert len(mine) == 1 and "CVE-2026-159501" in mine[0]["body"] and "First seen | 2027-01-02T05:20Z" in mine[0]["body"]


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
        patch.setattr(tool, "shipped_places", lambda read: only_main)
        assert _alerts(world, key, NOW + timedelta(days=1)) == 0
    assert len(world.titles()) == 3 and all("3.14.11" in title for title in world.titles())
    assert len(world.comments) == 7 and "no longer shipped" in world.comments[0][1]
    assert _alerts(world, key, NOW + timedelta(days=2)) == 0  # a rollback ships it again
    assert len(world.titles()) == 10 and decided["state"] == "closed" and len(world.issues) == 11
    # With an incomplete inventory nothing is closed.
    _change(world, f"{OPS}/p1/attempt-1/serving-last.json", result="FAIL")
    _change(world, f"{OPS}/s1/attempt-1/serving-last.json", result="FAIL")
    assert _alerts(world, key, NOW + timedelta(days=3)) == 1
    assert len(world.titles()) == 11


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
    for damaged in ("edited", good.replace('"kind"', "kind"), good + "\nDecided: accept."):
        world.issues[3]["body"] = damaged
        assert _alerts(world, key) == 1
        assert "N-9: the last line of one alert was changed" in capsys.readouterr().out and len(world.issues) == 12


def test_more_than_one_page_of_alerts_is_read(world: World, key: str) -> None:
    assert _alerts(world, key) == 0
    filler = [{**world.issues[0], "user": {"login": "somebody"}}] * 100
    world.issues = filler + world.issues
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
    assert [number for number, _ in world.comments] == [patch["number"]]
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


def test_an_open_alert_counts_before_a_decided_one_when_two_flaws_turn_out_to_be_one() -> None:
    base = {"kind": "flaw", "package": "click", "version": "1"}
    first, second = tool.Alert({**base, "numbers": ["A-1"]}, 1, False), tool.Alert({**base, "numbers": ["B-1"]}, 2, True)
    assert tool.find({**base, "numbers": ["A-1", "B-1"]}, [first, second]) is second
    assert tool.find({**base, "numbers": ["A-1"]}, [first, second]) is first and tool.decided(first) and not tool.decided(second)
    assert tool.find({**base, "version": "2", "numbers": ["A-1"]}, [first, second]) is None


# --- drills -----------------------------------------------------------------------------------


def test_the_drills_are_marked_and_never_count(world: World, key: str) -> None:
    assert _alerts(world, key, drill="known-flaw") == 0
    assert _alerts(world, key, drill="failed-check") == 1
    assert world.titles() == ["[TEST] Security alert: GHSA-w3h3-4rj7-4ph4 in gunicorn 21.2.0", "[TEST] Security check failed"]
    assert all("This is a test" in issue["body"] for issue in world.issues)
    assert _alerts(world, key, drill="known-flaw") == 0  # the same alert, and its reminder
    assert len(world.issues) == 2 and [number for number, _ in world.comments] == [1]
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
