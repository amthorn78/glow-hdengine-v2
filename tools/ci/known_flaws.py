#!/usr/bin/env python3
"""Known flaws in the versions the engine ships (HDE-CRD-0006 S05, WU-PR-09).

Asks the public flaw database OSV about every package version and the Python version of
``main`` and of the releases that staging and production serve. README.md, "Known flaws in
what we ship", explains the results and what an alert means.

* ``check`` only reads. With ``--against <ref>`` it compares a proposed change with that
  ref and is red when the change brings in a flaw that the ref doesn't have.
* ``alerts`` asks again and keeps one private issue per flaw, package and version.
  ``--drill`` writes a test alert instead.
* ``watch`` is red when the daily run hasn't succeeded for 36 hours.

A result is ``clean``, ``flaws found`` or ``not covered``. ``not covered`` always exits 1 and
names its kind, N-1 to N-10. The log is public: it gives counts, and names a flaw only when a
pull request brings it in. The real inputs are the tracked files at a commit, the answers of
the services, and the issues of the alert repository. This tool imports nothing of ``engine/``
or ``adapter/`` and is not part of the service.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import http.client
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SERVED = "tools/ci/served_releases.json"
LOCK = "requirements.lock"
OSV = "https://api.osv.dev/v1/query"
CVE = "https://cveawg.mitre.org/api/cve/"
CPYTHON = "https://github.com/python/cpython"
GITHUB = "https://api.github.com"
ENGINE = "amthorn78/glow-hdengine-v2"
ALERTS = "amthorn78/glow-docs"
OWNER = "amthorn78"
LABEL = "security-alert"
DAILY = "known-flaws.yml"
WEEK, STALE = timedelta(days=7), timedelta(hours=36)
MAX_PAGES = 50
#: Old versions that nobody ships and that have a known flaw. They prove that the database answers. The
#: severity of the first stands in its record there, that of the second only at the CVE service.
CONTROLS = {("gunicorn", "21.2.0"): "GHSA-w3h3-4rj7-4ph4", ("cpython", "3.11.0"): "PSF-2023-1"}
UNREAD = "could not be read"
SEVERITIES = ("NONE", "LOW", "MEDIUM", "HIGH", "CRITICAL")
_NUMBER = re.compile(r"[A-Za-z]+(?:-[A-Za-z0-9]+)+\Z")
_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
_VERSION = re.compile(r"[0-9]+(?:\.[0-9]+)*(?:[a-z]+[0-9]+)?(?:\.(?:post|dev)[0-9]+)?\Z")
_PYTHON = re.compile(r"3\.[0-9]+\.[0-9]+\Z")
_MARKER = re.compile(r"<!-- known-flaws (\{.*\}) -->\s*\Z")

Version = tuple[str, str]  # (normalized PyPI name or "cpython", version)
Fetch = Callable[..., tuple[int, bytes]]
Read = Callable[[str, str], str]


class NotCovered(Exception):
    def __init__(self, kind: str, detail: str) -> None:
        super().__init__(f"{kind}: {detail}")


# --- the outside --------------------------------------------------------------------------


def fetch(url: str, body: object = None, token: str = "", method: str = "", tries: int = 2) -> tuple[int, bytes]:
    """One request. Status 0 means no answer. Only a request that changes nothing is repeated.

    At worst 25 seconds, so that a silent service ends in a named failure before the job's limit.
    """
    headers = {"Accept": "application/json", "User-Agent": "known-flaws"}
    data = None if body is None else json.dumps(body).encode()
    if data is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    status, answer = 0, b""
    for attempt in range(tries):
        time.sleep(5 * attempt)
        request = urllib.request.Request(url, data=data, headers=headers, method=method or None)
        try:
            try:
                with urllib.request.urlopen(request, timeout=10) as response:
                    return response.status, response.read()
            except urllib.error.HTTPError as error:
                status, answer = error.code, error.read()
        except (OSError, http.client.HTTPException):  # no connection, no answer in time, or one that breaks off
            status, answer = 0, b""
        if 0 < status < 500 and status != 429:
            break
    return status, answer


def git_show(ref: str, path: str) -> str:
    done = subprocess.run(["git", "show", f"{ref}:{path}"], cwd=ROOT, capture_output=True)
    if done.returncode:
        raise KeyError(f"{path} at {ref}")
    return done.stdout.decode("utf-8")


def python_tags() -> set[str]:
    """Every released CPython 3 version, from the tags of its repository."""
    for attempt in range(2):
        time.sleep(5 * attempt)
        try:
            done = subprocess.run(
                ["git", "ls-remote", "--tags", "--refs", CPYTHON, "refs/tags/v3.*"],
                capture_output=True, text=True, timeout=30, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
            )
        except subprocess.TimeoutExpired:
            continue
        if done.returncode == 0:
            tags = {line.rpartition("refs/tags/v")[2] for line in done.stdout.splitlines()}
            return {tag for tag in tags if _PYTHON.match(tag)}
    raise NotCovered("N-5", "the tags of CPython's repository can't be read")


# --- the versions -------------------------------------------------------------------------


def packages(lock: str, python: str, where: str) -> set[Version]:
    """The pins of a lock that was compiled for the minor version of ``python``."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from tools.ci import requirements_lock as tool  # needs ``packaging``; ``watch`` runs without it

    pins, refusals = tool.parse_lock(lock)
    header = tool.INTERPRETER_HEADER.rpartition(" ")[0] + " " + python.rpartition(".")[0]
    refusals = [refusal for refusal in refusals if refusal != "LOCK_INTERPRETER_HEADER"]
    if header not in lock.splitlines():
        refusals.append("LOCK_INTERPRETER_HEADER")
    found = {(name, str(pin.version)) for name, pin in pins.items()}
    if refusals or not found or not all(_NAME.match(n) and _VERSION.match(v) for n, v in found):
        raise NotCovered("N-1", f"the lock of {where}: {', '.join(refusals) or 'no usable pin'}")
    return found


def of_commit(read: Read, ref: str, where: str) -> set[Version]:
    """What a commit of this repository ships: its lock, and the Python of its image definition."""
    try:
        image = re.findall(r"^FROM python:(\S+?)-", read(ref, "ci/image/Containerfile"), re.M)
        pin = re.findall(r'^PYTHON = "([^"]+)"$', read(ref, "tools/ci/requirements_lock.py"), re.M)
    except KeyError as error:
        raise NotCovered("N-4", f"no Python pin of {where}: {error}") from None
    if len(image) != 1 or image != pin or not _PYTHON.match(image[0]):
        raise NotCovered("N-4", f"the Python pins of {where} disagree: {image} and {pin}")
    try:
        lock = read(ref, LOCK)
    except KeyError as error:
        raise NotCovered("N-1", f"no lock of {where}: {error}") from None
    return packages(lock, image[0], where) | {("cpython", image[0])}


def of_service(read: Read, ref: str, environment: str) -> set[Version]:
    """What an environment serves, by the Ops record that ``served_releases.json`` names."""
    try:
        paths = json.loads(read(ref, SERVED))[environment]
        serving = json.loads(read(ref, paths["serving"]))
        metadata = json.loads(read(ref, paths["release_metadata"]))
        python, digest = serving["python"], serving["deployed_digest"]
        lock = read(metadata["source_commit"], LOCK)
        lock_sha256 = hashlib.sha256(lock.encode()).hexdigest()
        fits = {
            "result": serving["result"] == "PASS" and serving["environment"] == environment,
            "digest": metadata["image"] == f"ghcr.io/{ENGINE}@{digest}",
            "lock": serving["files"][LOCK] == metadata["lock_sha256"] == lock_sha256,
            "python": bool(_PYTHON.match(python)),
        }
        found = packages(lock, python, environment) if all(fits.values()) else set()
        fits["installed set"] = serving["installed_set"] == f"INSTALLED_SET_OK:exact:{len(found)}"
    except (KeyError, TypeError, ValueError) as error:
        raise NotCovered("N-3", f"the record of {environment}: {error!r}") from None
    if not all(fits.values()):
        raise NotCovered("N-3", f"the record of {environment} doesn't fit: {[k for k, v in fits.items() if not v]}")
    return found | {("cpython", python)}


# --- the questions ------------------------------------------------------------------------


def _json(status: int, answer: bytes, what: str, kind: str = "N-5") -> dict:
    if status != 200:
        raise NotCovered(kind, f"{what}: HTTP {status}" if status else f"{what}: no answer")
    try:
        payload = json.loads(answer)
    except ValueError:
        payload = None
    if not isinstance(payload, dict):
        raise NotCovered("N-6", f"{what}: the answer isn't a JSON object")
    return payload


def ask(version: Version, http: Fetch, url: str = OSV) -> list[dict]:
    """All records of the database for one version, every page."""
    name, number = version
    what = f"the database on {name} {number}"
    package = {"name": CPYTHON, "ecosystem": "GIT"} if name == "cpython" else {"name": name, "ecosystem": "PyPI"}
    question = {"package": package, "version": f"v{number}" if name == "cpython" else number}
    records: list[dict] = []
    seen: set[str] = set()
    while True:
        payload = _json(*http(url, question), what, "N-7" if seen else "N-5")
        page = payload.get("vulns", [])
        if not isinstance(page, list) or not set(payload) <= {"vulns", "next_page_token"}:
            raise NotCovered("N-6", f"{what}: unexpected form")
        for record in page:
            numbers = (record.get("aliases") or []) if isinstance(record, dict) else None
            if not isinstance(numbers, list) or not all(isinstance(n, str) and _NUMBER.match(n) for n in [record.get("id"), *numbers]):
                raise NotCovered("N-6", f"{what}: a record without a proper number")
        records += page
        token = payload.get("next_page_token")
        if not token:
            return records
        if token in seen or len(seen) >= MAX_PAGES:
            raise NotCovered("N-7", f"{what}: a page repeats")
        seen.add(token)
        question = {**question, "page_token": token}


@dataclass(frozen=True)
class Flaw:
    package: str
    version: str
    numbers: frozenset[str]
    records: tuple[dict, ...] = field(compare=False, repr=False)


def flaws_of(version: Version, records: Iterable[dict]) -> list[Flaw]:
    """One flaw is one group of records that share a number or an alias."""
    groups: list[tuple[set[str], list[dict]]] = []
    for record in records:
        if record.get("withdrawn"):
            continue
        numbers, members = {record["id"], *(record.get("aliases") or [])}, [record]
        for group in [group for group in groups if group[0] & numbers]:
            groups.remove(group)
            numbers |= group[0]
            members += group[1]
        groups.append((numbers, members))
    return [Flaw(*version, frozenset(numbers), tuple(members)) for numbers, members in groups]


@dataclass
class Coverage:
    shipped: dict[Version, set[str]] = field(default_factory=dict)
    flaws: list[Flaw] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    inventory_complete: bool = True
    tags: set[str] = field(default_factory=set)
    asked: list[Version] = field(default_factory=list)


def questions(shipped: Iterable[Version]) -> list[Version]:
    return sorted(shipped)


def look(places: dict[str, Callable[[], set[Version]]], http: Fetch, tags: Callable[[], set[str]]) -> Coverage:
    """Ask about every version of ``places`` once, and about both controls."""
    result = Coverage()
    for place, versions in places.items():
        try:
            for version in versions():
                result.shipped.setdefault(version, set()).add(place)
        except NotCovered as problem:
            result.problems.append(str(problem))
            result.inventory_complete = False
    try:
        result.tags = tags()
        for name, number in result.shipped:
            if name == "cpython" and number not in result.tags:
                result.problems.append(f"N-4: CPython has no version {number}")
                result.inventory_complete = False
    except NotCovered as problem:
        result.problems.append(str(problem))
    failed = 0
    for version in questions(result.shipped):
        try:
            result.flaws += flaws_of(version, ask(version, http))
            result.asked.append(version)
        except NotCovered as problem:
            result.problems.append(str(problem))
            failed += 1
    if len(result.asked) + failed != len(result.shipped) or len(set(result.asked)) != len(result.asked):
        result.problems.append(f"N-2: {len(result.asked)} answers for {len(result.shipped)} versions")
    for control, number in CONTROLS.items():
        try:
            known = [flaw for flaw in flaws_of(control, ask(control, http)) if number in flaw.numbers]
            if not known or severity(known[0], http)[0] is None:
                missing = "severity" if known else "known flaw"
                result.problems.append(f"N-8: the control {control[0]} {control[1]} comes back without its {missing}")
        except NotCovered as problem:
            result.problems.append(str(problem))
    return result


def _strictest(words: Iterable[object]) -> str | None:
    known = [{"MODERATE": "MEDIUM"}.get(str(word).upper(), str(word).upper()) for word in words if word]
    return max((word for word in known if word in SEVERITIES), key=SEVERITIES.index, default=None)


def severity(flaw: Flaw, http: Fetch) -> tuple[str | None, str]:
    """The published severity word and its source. ``None``: no word is published."""
    try:
        word = _strictest((record.get("database_specific") or {}).get("severity") for record in flaw.records)
        if word:
            return word, "GitHub advisory"
        words: list[object] = []
        for number in sorted(flaw.numbers):
            if re.match(r"CVE-[0-9]{4}-[0-9]+\Z", number):
                payload = _json(*http(CVE + number), f"the CVE service on a flaw of {flaw.package}")
                parts = payload.get("containers") or {}
                for part in [parts.get("cna") or {}, *(parts.get("adp") or [])]:
                    for metric in part.get("metrics") or []:
                        words += [value.get("baseSeverity") for value in metric.values() if isinstance(value, dict)]
    except (AttributeError, TypeError):
        raise NotCovered("N-6", f"the severity of a flaw of {flaw.package}: unexpected form") from None
    word = _strictest(words)
    return word, "CVE record" if word else ""


# --- the alerts ---------------------------------------------------------------------------


def _segment(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode()


def sign_in(app: str, key: str, now: datetime, http: Fetch) -> tuple[str, str]:
    """A one-hour token of the GitHub App, for the issues of the alert repository only, and its login."""
    if not app or not key:
        raise NotCovered("N-9", "the environment security-alerts lacks the variable KNOWN_FLAWS_APP_ID "
                                "or the secret KNOWN_FLAWS_APP_KEY, so no alert can be written")
    start = int(now.timestamp())
    claims = {"iat": start - 60, "exp": start + 540, "iss": app}
    signed = ".".join(_segment(json.dumps(part).encode()) for part in ({"alg": "RS256", "typ": "JWT"}, claims))
    with tempfile.NamedTemporaryFile() as message:  # the key goes through standard input, never into a file
        message.write(signed.encode())
        message.flush()
        done = subprocess.run(["openssl", "dgst", "-sha256", "-sign", "/dev/stdin", message.name],
                              input=key.encode(), capture_output=True)
    if done.returncode:
        raise NotCovered("N-9", "KNOWN_FLAWS_APP_KEY isn't a usable private key")
    signed += "." + _segment(done.stdout)
    login = _json(*http(f"{GITHUB}/app", token=signed), "GitHub, signing in", "N-9").get("slug")
    place = _json(*http(f"{GITHUB}/repos/{ALERTS}/installation", token=signed), "GitHub, the app's place", "N-9")
    wanted = {"repositories": [ALERTS.partition("/")[2]], "permissions": {"issues": "write"}}
    status, answer = http(f"{GITHUB}/app/installations/{place.get('id')}/access_tokens", wanted, signed, tries=1)
    token = _json(200 if status == 201 else status, answer, "GitHub, the token", "N-9").get("token")
    if not login or not token:
        raise NotCovered("N-9", "GitHub gave no token for the alerts")
    return f"{login}[bot]", token


@dataclass
class Alert:
    facts: dict
    number: int = 0
    open: bool = True


class Issues:
    """The job's own issues in the alert repository."""

    def __init__(self, login: str, token: str, http: Fetch) -> None:
        self.login, self.token, self.http = login, token, http
        self.url = f"{GITHUB}/repos/{ALERTS}/issues"
        # The label finds the alerts again. Without it every run would write them anew.
        status, _ = http(f"{GITHUB}/repos/{ALERTS}/labels", {"name": LABEL}, token, "POST", tries=1)
        if status not in (201, 422):  # made, or there already
            raise NotCovered("N-9", f"the label of the alerts can't be made: HTTP {status}")

    def all(self) -> list[Alert]:
        found: list[Alert] = []
        for page in range(1, MAX_PAGES + 1):
            status, answer = self.http(f"{self.url}?state=all&labels={LABEL}&per_page=100&page={page}", token=self.token)
            try:
                issues = json.loads(answer) if status == 200 else None
            except ValueError:
                issues = None
            if not isinstance(issues, list):
                break
            for issue in issues:
                if (issue["user"] or {}).get("login") != self.login:
                    continue  # a copy: anybody with access can write one
                try:
                    facts = json.loads(_MARKER.search(issue["body"] or "")[1])
                except (TypeError, ValueError):
                    raise NotCovered("N-9", "the last line of one alert was changed, so it can't be read") from None
                found.append(Alert(facts, issue["number"], issue["state"] == "open"))
            if len(issues) < 100:
                return found
        raise NotCovered("N-9", "the alerts can't be read")

    def _write(self, url: str, body: dict, method: str, wanted: int) -> dict:
        # Written once: a repeated request could open a second alert.
        status, answer = self.http(url, body, self.token, method, tries=1)
        if status != wanted:
            raise NotCovered("N-9", f"an alert couldn't be written: HTTP {status}")
        return json.loads(answer)

    def open(self, alert: Alert, title: str, body: str) -> None:
        issue = self._write(self.url, {"title": title, "body": body, "labels": [LABEL], "assignees": [OWNER]}, "POST", 201)
        alert.number = issue["number"]
        if [item["login"] for item in issue["assignees"]] != [OWNER] or LABEL not in [item["name"] for item in issue["labels"]]:
            raise NotCovered("N-9", "an alert was written without its label or its owner")

    def edit(self, alert: Alert, **fields: str) -> None:
        self._write(f"{self.url}/{alert.number}", fields, "PATCH", 200)

    def comment(self, alert: Alert, text: str) -> None:
        self._write(f"{self.url}/{alert.number}/comments", {"body": text}, "POST", 201)


def _utc(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%MZ")


def _moment(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)


def due(facts: dict) -> datetime | None:
    """High, Critical or no published severity: seven days after first seen. Anything lower has no date."""
    lower = facts["severity"] in ("NONE", "LOW", "MEDIUM")
    return None if lower else _moment(facts["first_seen"]) + WEEK


def _what(facts: dict) -> str:
    return f"{'Python' if facts['package'] == 'cpython' else facts['package']} {facts['version']}"


def text(facts: dict) -> tuple[str, str]:
    """Title and body of an alert. Every part comes from our files or fits a strict pattern."""
    test = "[TEST] " if facts["kind"].startswith("test-") else ""
    kind = facts["kind"].removeprefix("test-")
    rows = []
    if kind in ("flaw", "newer-patch"):
        word = facts["severity"]
        date = due(facts)
        shown = {None: "not published, so the strict rule applies", "NONE": "None, scored 0"}.get(word, str(word).capitalize())
        rows = [("Where", ", ".join(facts["places"])), ("Severity", shown + (f" ({facts['source']})" if facts["source"] else "")),
                ("First seen", facts["first_seen"]),
                ("Decide by", _utc(date) if date else "No date. Decide when the next change is planned")]
    if kind == "flaw":
        title = f"Security alert: {facts['title']} in {_what(facts)}"
        lead = f"`{_what(facts)}` has a known security flaw. Please decide what to do about it."
        others = sorted(n for n in facts["numbers"] if n.startswith("CVE-") and n != facts["title"])
        link = f"[{facts['title']}](https://osv.dev/vulnerability/{facts['title']})"
        rows.insert(0, ("Flaw", ", ".join([link, *others])))
    elif kind == "newer-patch":
        title = f"Security alert: {_what(facts)} has a newer version, {facts['title']}"
        lead = (f"Python {facts['title']} is out, and `main` has {facts['version']}. "
                "What was accepted \"until the next patch\" ends now. Please decide again.")
    else:
        title = {"failed-check": "Security check failed", "missed-daily-run": "Security check hasn't run"}[kind]
        lead = {"failed-check": "The check for known flaws is incomplete, so a new flaw could be missed.",
                "missed-daily-run": "The daily check for known flaws hasn't succeeded for more than 36 hours."}[kind]
        rows = [("Since", facts["first_seen"]), *(("Reason", reason) for reason in facts["reasons"])]
    if test:
        lead = "**This is a test. Nothing is wrong and nothing needs a decision.** " + lead
    rows.append(("Run", f"https://github.com/{ENGINE}/actions/runs/{facts['run']}"))
    table = "\n".join(["| | |", "| :- | :- |", *(f"| {name} | {value} |" for name, value in rows)])
    todo = ("Start a Claude session and give it the link to this issue. It explains what this means and what a fix involves. "
            "You choose: fix it now, fix it with the next change, or accept it with a reason. "
            "The session writes your decision here and closes the issue. Closed means decided."
            if kind in ("flaw", "newer-patch") else
            "Usually nothing: the next complete run closes this issue. If it is still open tomorrow, start a Claude session and give it the link.")
    marker = f"<!-- known-flaws {json.dumps(facts, sort_keys=True)} -->"
    guide = "The rules are in the engine's README, \"Known flaws in what we ship\"."
    return test + title, f"@{OWNER} {lead}\n\n{table}\n\n{todo} {guide}\n\n{marker}"


def _title_number(flaw: Flaw) -> str:
    """A number that the database has a page for, in this order of preference."""
    ids = {record["id"] for record in flaw.records}
    order = ("PSF-", "GHSA-", "CVE-", "PYSEC-")
    return min(ids, key=lambda number: (next((i for i, p in enumerate(order) if number.startswith(p)), 9), number))


def find(facts: dict, alerts: list[Alert]) -> Alert | None:
    """The alert of the same thing: same version, and at least one number in common. An open one first."""
    same = [alert for alert in alerts
            if all(alert.facts.get(key) == facts[key] for key in ("kind", "package", "version"))
            and set(alert.facts["numbers"]) & set(facts["numbers"])]
    return next((alert for alert in same if alert.open), same[0] if same else None)


def decided(alert: Alert | None) -> bool:
    """Closed by a person. What this tool closed itself carries ``gone``."""
    return alert is not None and not alert.open and not alert.facts.get("gone")


def keep(facts: dict, alerts: list[Alert], issues: Issues, now: datetime, count: dict[str, int]) -> None:
    """One flaw or newer patch: open its alert, or bring the existing one up to date and remind."""
    alert = find(facts, alerts)
    if decided(alert):
        return
    if alert is None:
        alert = Alert(facts)
        issues.open(alert, *text(facts))
        alerts.append(alert)
        count["opened"] += 1
        return
    old = alert.facts
    new = {**old, "numbers": sorted({*old["numbers"], *facts["numbers"]}), "places": facts["places"]}
    if facts["source"] != UNREAD:
        new |= {"severity": facts["severity"], "source": facts["source"]}
    if old.get("gone"):
        issues.comment(alert, f"{_what(old)} is shipped again, so this alert is open again.")
        new.pop("gone")
        issues.edit(alert, state="open")
        alert.open = True
    date = due(new)
    if date and now >= date and ("reminded" not in old or now >= _moment(old["reminded"]) + WEEK):
        issues.comment(alert, f"@{OWNER} Your decision was due on {_utc(date)}. The limit is for the decision, not for the fix.")
        new["reminded"] = _utc(now)
        count["reminded"] += 1
    if new != old:
        issues.edit(alert, body=text(new)[1])
        alert.facts = new


def close_unshipped(coverage: Coverage, alerts: list[Alert], issues: Issues, count: dict[str, int]) -> None:
    if not coverage.inventory_complete:
        return
    for alert in alerts:
        if alert.open and alert.facts["kind"] in ("flaw", "newer-patch") \
                and (alert.facts["package"], alert.facts["version"]) not in coverage.shipped:
            issues.comment(alert, f"{_what(alert.facts)} is no longer shipped, in `main`, staging or production. Closed without a decision.")
            alert.facts = {**alert.facts, "gone": True}
            issues.edit(alert, body=text(alert.facts)[1], state="closed")
            alert.open = False
            count["closed"] += 1


def keep_failure(kind: str, reasons: list[str], alerts: list[Alert], issues: Issues, now: datetime, run: str,
                 count: dict[str, int]) -> None:
    """The one issue of a failed check: open while there is a reason, with today's reason, closed by the next complete run."""
    current = [alert for alert in alerts if alert.open and alert.facts["kind"] == kind]
    if reasons and not current:
        alert = Alert({"kind": kind, "first_seen": _utc(now), "reasons": reasons, "run": run})
        issues.open(alert, *text(alert.facts))
        count["opened"] += 1
    for alert in current if reasons else []:
        if alert.facts["reasons"] != reasons:
            alert.facts = {**alert.facts, "reasons": reasons, "run": run}
            issues.edit(alert, body=text(alert.facts)[1])
    for alert in [] if reasons else current:
        issues.comment(alert, "The check is complete again.")
        issues.edit(alert, state="closed")
        count["closed"] += 1


# --- commands -----------------------------------------------------------------------------


def _report(problems: list[str]) -> int:
    for problem in problems:
        print(f"NOT COVERED {problem}")
    return 1 if problems else 0


def check(against: str, read: Read, http: Fetch, tags: Callable[[], set[str]]) -> int:
    if against:
        places = {"proposed": lambda: of_commit(read, "HEAD", "the proposed change"), "main": lambda: of_commit(read, against, against)}
    else:
        places = shipped_places(read)
    coverage = look(places, http, tags)
    print(f"versions asked: {len(coverage.asked)} of {len(coverage.shipped)}, and {len(CONTROLS)} controls")
    new: list[Flaw] = []
    if coverage.problems:  # no comparison: a flaw of main could pass for a new one, and this log is public
        _report(coverage.problems)
        print("result: not covered")
        return 1
    if against:
        known = {(flaw.package, number) for flaw in coverage.flaws
                 if "main" in coverage.shipped[flaw.package, flaw.version] for number in flaw.numbers}
        new = [flaw for flaw in coverage.flaws if not any((flaw.package, number) in known for number in flaw.numbers)]
        print(f"flaws that main has too: {len(coverage.flaws) - len(new)}")
        for flaw in new:
            print(f"BROUGHT IN {_title_number(flaw)} in {flaw.package} {flaw.version}: use a version without it. "
                  "If this change doesn't touch that version, the branch is older than main: merge main into it")
    else:
        print(f"known flaws: {len(coverage.flaws)}")
    print("result: " + ("flaws found" if coverage.flaws else "clean"))
    return 1 if new else 0


def shipped_places(read: Read) -> dict[str, Callable[[], set[Version]]]:
    return {"main": lambda: of_commit(read, "HEAD", "main"),
            "staging": lambda: of_service(read, "HEAD", "staging"),
            "production": lambda: of_service(read, "HEAD", "production")}


def _facts(flaw: Flaw, places: Iterable[str], now: datetime, run: str) -> dict:
    return {"kind": "flaw", "package": flaw.package, "version": flaw.version, "numbers": sorted(flaw.numbers),
            "title": _title_number(flaw), "places": [p for p in ("main", "staging", "production") if p in places],
            "severity": None, "source": "", "first_seen": _utc(now), "run": run}


def _rate(facts: dict, flaw: Flaw, http: Fetch, problems: list[str]) -> dict:
    try:
        word, source = severity(flaw, http)
    except NotCovered as problem:
        problems.append(str(problem))
        word, source = None, UNREAD
    return {**facts, "severity": word, "source": source}


def _newer_patch(coverage: Coverage, now: datetime, run: str) -> dict | None:
    """``main``'s Python has a newer patch: what was accepted until then has to be decided again."""
    ours = next((v for (name, v), places in coverage.shipped.items() if name == "cpython" and "main" in places), "")
    minor, _, patch = ours.rpartition(".")
    newer = [int(tag.rpartition(".")[2]) for tag in coverage.tags if tag.rpartition(".")[0] == minor]
    if not newer or max(newer) <= int(patch):
        return None
    newest = f"{minor}.{max(newer)}"
    return {"kind": "newer-patch", "package": "cpython", "version": ours, "numbers": [newest], "title": newest,
            "places": ["main"], "severity": None, "source": "", "first_seen": _utc(now), "run": run}


def alerts(drill: str, read: Read, http: Fetch, tags: Callable[[], set[str]], now: datetime, environ: dict[str, str]) -> int:
    run = environ.get("GITHUB_RUN_ID", "0")
    count = {"opened": 0, "reminded": 0, "closed": 0}
    try:
        issues = Issues(*sign_in(environ.get("KNOWN_FLAWS_APP_ID", ""), environ.get("KNOWN_FLAWS_APP_KEY", ""), now, http), http)
        existing = issues.all()
        if drill != "none":
            return _drill(drill, existing, issues, http, now, run, count)
    except NotCovered as problem:
        return _report([str(problem)])
    coverage = look(shipped_places(read), http, tags)
    problems = coverage.problems

    def flaw_alert(flaw: Flaw) -> None:
        facts = _facts(flaw, coverage.shipped[flaw.package, flaw.version], now, run)
        if not decided(find(facts, existing)):
            keep(_rate(facts, flaw, http, problems), existing, issues, now, count)

    def patch_alert(facts: dict) -> None:
        if decided(find(facts, existing)):
            return
        version = facts["package"], facts["version"]
        if version not in coverage.asked:
            # Only a complete answer can establish that this version has no flaws.
            facts["source"] = UNREAD
        else:
            rated = [_rate({}, flaw, http, problems) for flaw in coverage.flaws
                     if (flaw.package, flaw.version) == version]
            words = [one["severity"] for one in rated]
            facts |= {"severity": None if None in words else _strictest(words) or "NONE",
                      "source": UNREAD if UNREAD in [one["source"] for one in rated] else "the strictest flaw of this version"}
        keep(facts, existing, issues, now, count)

    newer = _newer_patch(coverage, now, run)
    steps = [*((flaw_alert, flaw) for flaw in coverage.flaws), *([(patch_alert, newer)] if newer else []),
             (lambda _: close_unshipped(coverage, existing, issues, count), None),
             (lambda _: keep_failure("failed-check", list(problems), existing, issues, now, run, count), None),
             (lambda _: problems or keep_failure("test-failed-check", [], existing, issues, now, run, count), None)]
    for step, subject in steps:
        try:
            step(subject)
        except NotCovered as problem:  # one alert that can't be written doesn't stop the others
            problems.append(str(problem))
    print(f"versions asked: {len(coverage.asked)}, known flaws: {len(coverage.flaws)}, alerts " + ", ".join(f"{k} {v}" for k, v in count.items()))
    return _report(problems)


def _drill(drill: str, existing: list[Alert], issues: Issues, http: Fetch, now: datetime, run: str, count: dict[str, int]) -> int:
    """A test alert through the real services. Normal runs never count one as a finding."""
    existing = [alert for alert in existing if alert.open]  # after a closed one a drill starts anew
    if drill == "known-flaw":
        control, number = next(iter(CONTROLS.items()))
        flaw = next((flaw for flaw in flaws_of(control, ask(control, http)) if number in flaw.numbers), None)
        if flaw is None:
            raise NotCovered("N-8", f"the control {control[0]} {control[1]} comes back without its known flaw")
        problems: list[str] = []
        # Eight days back, so that a second drill shows the reminder.
        facts = _facts(flaw, (), now - timedelta(days=8), run) | {"kind": "test-flaw", "places": ["nowhere"]}
        keep(_rate(facts, flaw, http, problems), existing, issues, now, count)
        print("drill known-flaw: " + ", ".join(f"{k} {v}" for k, v in count.items()))
        return _report(problems)
    try:
        ask(next(iter(CONTROLS)), http, OSV + "-drill")
        reasons = []
    except NotCovered as problem:
        reasons = [str(problem)]
    keep_failure("test-failed-check", reasons, existing, issues, now, run, count)
    print("drill failed-check: " + ", ".join(f"{k} {v}" for k, v in count.items()))
    return _report(reasons or ["the drill didn't fail"])


def watch(http: Fetch, now: datetime, environ: dict[str, str], landed: Callable[[], datetime]) -> int:
    """Red when the daily run last succeeded, or the workflow came to ``main``, more than 36 hours ago."""
    reasons: list[str] = []
    try:
        url = f"{GITHUB}/repos/{ENGINE}/actions/workflows/{DAILY}/runs?event=schedule&status=success&branch=main&per_page=1"
        runs = _json(*http(url, token=environ.get("GITHUB_TOKEN", "")), "GitHub, the daily runs").get("workflow_runs")
        if not isinstance(runs, list):
            raise NotCovered("N-6", "GitHub, the daily runs: unexpected form")
        last = datetime.fromisoformat(runs[0]["run_started_at"]) if runs else landed()
        what = f"the last successful daily run started at {_utc(last)}" if runs else f"no successful daily run since {_utc(last)}"
        print(what)
        reasons = [f"N-10: {what}"] if now - last > STALE else []
        issues = Issues(*sign_in(environ.get("KNOWN_FLAWS_APP_ID", ""), environ.get("KNOWN_FLAWS_APP_KEY", ""), now, http), http)
        keep_failure("missed-daily-run", reasons, issues.all(), issues, now, environ.get("GITHUB_RUN_ID", "0"), {"opened": 0, "closed": 0})
    except NotCovered as problem:
        return _report([*reasons, str(problem)])
    return _report(reasons)


def workflow_landed() -> datetime:
    done = subprocess.run(["git", "log", "-1", "--first-parent", "-m", "--diff-filter=A", "--format=%cI", "--", f".github/workflows/{DAILY}"],
                          cwd=ROOT, capture_output=True, text=True, check=True)
    return datetime.fromisoformat(done.stdout.strip())


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check").add_argument("--against", default="", help="compare the commit with this ref")
    sub.add_parser("alerts").add_argument("--drill", choices=("none", "known-flaw", "failed-check"), default="none")
    sub.add_parser("watch")
    args = parser.parse_args(argv)
    now = datetime.now(timezone.utc)
    if args.command == "check":
        return check(args.against, git_show, fetch, python_tags)
    if args.command == "alerts":
        return alerts(args.drill, git_show, fetch, python_tags, now, dict(os.environ))
    return watch(fetch, now, dict(os.environ), workflow_landed)


if __name__ == "__main__":
    raise SystemExit(main())
