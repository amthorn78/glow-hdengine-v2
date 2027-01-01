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
import functools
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
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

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
PLACES = ("main", "staging", "production")
UNREAD = "could not be read"
LOWER = ("NONE", "LOW", "MEDIUM")
SEVERITIES = (*LOWER, "HIGH", "CRITICAL")
_STRICT = (*SEVERITIES, None)  # without a published word the strict rule applies
_NUMBER = re.compile(r"[A-Za-z]+(?:-[A-Za-z0-9]+)+\Z")
_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
_VERSION = re.compile(r"[0-9]+(?:\.[0-9]+)*(?:[a-z]+[0-9]+)?(?:\.(?:post|dev)[0-9]+)?\Z")
_PYTHON = re.compile(r"3\.[0-9]+\.[0-9]+\Z")
_MARKER = re.compile(r"<!-- known-flaws (\{.*\}) -->\s*\Z")

Version = tuple[str, str]  # (normalized PyPI name or "cpython", version)
Fetch = Callable[..., tuple[int, bytes]]
Read = Callable[[str, str], str]


class NotCovered(Exception):
    word: str | None = None  # of a severity: the strictest word that could be read all the same

    def __init__(self, kind: str, detail: str) -> None:
        super().__init__(f"{kind}: {detail}")


@contextmanager
def _form(what: str) -> Iterator[None]:
    """An answer that lacks the expected form is a named failure, never a crash."""
    try:
        yield
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        raise NotCovered("N-6", f"{what}: unexpected form") from None


@contextmanager
def _apart(problems: list[str]) -> Iterator[None]:
    """One thing that can't be written doesn't stop the others."""
    try:
        yield
    except NotCovered as problem:
        problems.append(str(problem))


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
        page, token = payload.get("vulns", []), payload.get("next_page_token", "")
        if not isinstance(page, list) or not isinstance(token, str) or not set(payload) <= {"vulns", "next_page_token"}:
            raise NotCovered("N-6", f"{what}: unexpected form")
        for record in page:
            numbers = record.get("aliases", []) if isinstance(record, dict) else None
            if not isinstance(numbers, list) or not all(isinstance(n, str) and _NUMBER.match(n) for n in [record.get("id"), *numbers]):
                raise NotCovered("N-6", f"{what}: a record without a proper number")
        records += page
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


def groups_of(things: Iterable[tuple[Iterable[str], Any]]) -> list[tuple[set[str], list[Any]]]:
    """What shares a number belongs together, directly or through another."""
    groups: list[tuple[set[str], list[Any]]] = []
    for numbers, thing in things:
        together, members = set(numbers), [thing]
        for group in [group for group in groups if group[0] & together]:
            groups.remove(group)
            together |= group[0]
            members += group[1]
        groups.append((together, members))
    return groups


def flaws_of(version: Version, records: Iterable[dict]) -> list[Flaw]:
    """One flaw is one group of records that share a number or an alias."""
    listed = (([record["id"], *record.get("aliases", [])], record) for record in records if not record.get("withdrawn"))
    return [Flaw(*version, frozenset(numbers), tuple(members)) for numbers, members in groups_of(listed)]


@dataclass
class Coverage:
    shipped: dict[Version, set[str]] = field(default_factory=dict)
    flaws: list[Flaw] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    inventory_complete: bool = True
    unread: set[str] = field(default_factory=set)  # the places whose record can't be read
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
            result.unread.add(place)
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
    what = f"the severity of a flaw of {flaw.package}"
    with _form(what):
        word = _strictest((record.get("database_specific") or {}).get("severity") for record in flaw.records)
    if word:
        return word, "GitHub advisory"
    words: list[object] = []
    missing: NotCovered | None = None
    for number in sorted(flaw.numbers):
        if re.match(r"CVE-[0-9]{4}-[0-9]+\Z", number):
            try:
                payload = _json(*http(CVE + number), f"the CVE service on a flaw of {flaw.package}")
                with _form(what):
                    parts = payload.get("containers") or {}
                    for part in [parts.get("cna") or {}, *(parts.get("adp") or [])]:
                        for metric in part.get("metrics") or []:
                            words += [value.get("baseSeverity") for value in metric.values() if isinstance(value, dict)]
            except NotCovered as problem:
                missing = missing or problem
    word = _strictest(words)
    if missing:
        missing.word = word
        raise missing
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
    owners: set[str] = field(default_factory=set)
    labels: set[str] = field(default_factory=set)
    said: set[str] | None = None  # the notices in it, once they were read
    unsure: bool = False  # a write to it has no sure answer, so nobody knows what it says now

    @property
    def decided(self) -> bool:
        """Closed by a person. What this tool closed itself carries ``gone``."""
        return not self.open and not self.facts.get("gone")

    def points_into(self, group: list["Alert"]) -> bool:
        """It only points to another one of these. Once a person closed it, it counts for nothing, also when the other one is gone."""
        return "same_as" in self.facts and (self.decided or self.facts["same_as"] in [alert.number for alert in group])


class Issues:
    """The job's own issues in the alert repository. Every request can fail alone, before or after it took effect, so
    each run starts from what GitHub holds and never from what an earlier run meant to write."""

    def __init__(self, login: str, token: str, http: Fetch) -> None:
        self.login, self.token, self.http = login, token, http
        self.url = f"{GITHUB}/repos/{ALERTS}/issues"
        # The label finds the alerts again. Without it every run would write them anew.
        status, _ = http(f"{GITHUB}/repos/{ALERTS}/labels", {"name": LABEL}, token, "POST", tries=1)
        if status not in (201, 422):  # made, or there already
            raise NotCovered("N-9", f"the label of the alerts can't be made: HTTP {status}")

    def _own(self, url: str) -> Iterator[dict]:
        """The entries of a list that the app wrote itself. Anybody with access can write a copy."""
        for page in range(1, MAX_PAGES + 1):
            status, answer = self.http(f"{url}per_page=100&page={page}", token=self.token)
            entries = json.loads(answer) if status == 200 else None
            if not isinstance(entries, list):
                break
            yield from (entry for entry in entries if (entry["user"] or {}).get("login") == self.login)
            if len(entries) < 100:
                return
        raise NotCovered("N-9", "the alerts can't be read")

    def all(self) -> list[Alert]:
        found: dict[int, Alert] = {}
        with _form("GitHub, the alerts"):
            for issue in self._own(f"{self.url}?state=all&labels={LABEL}&"):
                try:
                    facts = json.loads(_MARKER.search(issue["body"] or "")[1])
                    text(facts)  # every fact is there
                except (KeyError, TypeError, ValueError):
                    raise NotCovered("N-9", "the last line of one alert was changed, so it can't be read") from None
                found[issue["number"]] = alert = Alert(facts, issue["number"], issue["state"] == "open")
                self._take(alert, issue)
        return list(found.values())

    @contextmanager
    def _writing(self, alert: Alert) -> Iterator[None]:
        """Without a sure answer this run doesn't write to the alert again. The next run reads what GitHub holds."""
        if alert.unsure:
            raise NotCovered("N-9", "an alert waits for the next run, because an answer about it is missing")
        alert.unsure = True
        with _form("GitHub, an alert"):
            yield
        alert.unsure = False

    def _write(self, url: str, body: dict, method: str, wanted: int) -> dict:
        # Written once: a repeated request could open a second alert.
        status, answer = self.http(url, body, self.token, method, tries=1)
        if status != wanted:
            raise NotCovered("N-9", f"an alert couldn't be written: HTTP {status}")
        return _json(200, answer, "GitHub, an alert")

    def _take(self, alert: Alert, issue: dict) -> None:
        alert.owners, alert.labels = {one["login"] for one in issue["assignees"]}, {one["name"] for one in issue["labels"]}

    def open(self, alert: Alert, title: str, body: str) -> None:
        with self._writing(alert):
            issue = self._write(self.url, {"title": title, "body": body, "labels": [LABEL], "assignees": [OWNER]}, "POST", 201)
            alert.number = int(issue["number"])
            self._take(alert, issue)

    def assign(self, alert: Alert) -> None:
        """GitHub can leave out an owner or a label without an error, and a person can remove one. The alert counts as
        delivered when GitHub's own answer shows both."""
        if OWNER not in alert.owners or LABEL not in alert.labels:
            fields = {"assignees": sorted({*alert.owners, OWNER}), "labels": sorted({*alert.labels, LABEL})}
            with self._writing(alert):
                self._take(alert, self._write(f"{self.url}/{alert.number}", fields, "PATCH", 200))
        if OWNER not in alert.owners or LABEL not in alert.labels:
            raise NotCovered("N-9", "an alert is without its label or its owner")

    def edit(self, alert: Alert, **fields: str) -> bool:
        """Whether the alert is open now, by GitHub's own answer: he may have closed it since it was read."""
        with self._writing(alert):
            is_open = self._write(f"{self.url}/{alert.number}", fields, "PATCH", 200)["state"] == "open"
        return is_open

    def say(self, alert: Alert, notice: str, words: str) -> bool:
        """A comment, once. It carries the name of its notice, so it is its own record that it was written."""
        url = f"{self.url}/{alert.number}/comments"
        if alert.said is None:
            with _form("GitHub, the notices"):
                alert.said = {json.loads(found[1])["said"] for entry in self._own(f"{url}?") if (found := _MARKER.search(entry["body"] or ""))}
        if notice in alert.said:
            return False
        with self._writing(alert):
            self._write(url, {"body": f"{words}\n\n{_marked({'said': notice})}"}, "POST", 201)
        alert.said.add(notice)
        return True


def _marked(facts: dict) -> str:
    return f"<!-- known-flaws {json.dumps(facts, sort_keys=True)} -->"


def _utc(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%MZ")


def _moment(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)


def due(facts: dict) -> datetime | None:
    """High, Critical or no published severity: seven days after first seen. Anything lower, or no longer listed, has no date."""
    lower = facts["severity"] in LOWER or facts.get("unlisted")
    return None if lower else _moment(facts["first_seen"]) + WEEK


def _what(facts: dict) -> str:
    return f"{'Python' if facts['package'] == 'cpython' else facts['package']} {facts['version']}"


def text(facts: dict) -> tuple[str, str]:
    """Title and body of an alert. Every part comes from our files or fits a strict pattern."""
    test = "[TEST] " if facts["kind"].startswith("test-") else ""
    kind = facts["kind"].removeprefix("test-")
    rows = []
    left = kind == "newer-patch" and facts.get("unlisted")  # main has another version now, so nobody brings the severity up to date
    if kind in ("flaw", "newer-patch"):
        word = facts["severity"]
        date = due(facts)
        shown = {None: "not published, so the strict rule applies", "NONE": "None, scored 0"}.get(word, str(word).capitalize())
        where = ", ".join(facts["places"]) or ("nowhere any more" if facts.get("gone") else "not in `main` any more" if kind == "newer-patch" else
                                               "not known while a record can't be read")
        rows = [("Where", where), *([] if left else [("Severity", shown + (f" ({facts['source']})" if facts["source"] else ""))]), ("First seen", facts["first_seen"]),
                ("Decide by", "Nothing to decide" if facts.get("gone") else f"See #{facts['same_as']}" if "same_as" in facts else
                 "No date. " + ("The flaw database doesn't list it any more" if kind == "flaw" else "`main` has another version now") if facts.get("unlisted") else
                 _utc(date) if date else "No date. Decide when the next change is planned")]
    if kind == "flaw":
        title = f"Security alert: {facts['title']} in {_what(facts)}"
        lead = f"`{_what(facts)}` has a known security flaw. Please decide what to do about it."
        others = sorted(n for n in facts["numbers"] if n.startswith("CVE-") and n != facts["title"])
        link = f"[{facts['title']}](https://osv.dev/vulnerability/{facts['title']})"
        rows.insert(0, ("Flaw", ", ".join([link, *others])))
    elif kind == "newer-patch":
        title = f"Security alert: {_what(facts)} has a newer version, {facts['title']}"
        lead = f"Python {facts['title']} is out, and `main` " + (
            f"doesn't have {facts['version']} any more. The job closes this alert when that version is no longer shipped anywhere." if left else
            f"has {facts['version']}. What was accepted \"until the next patch\" ends now. Please decide again.")
    else:
        title = {"failed-check": "Security check failed", "missed-daily-run": "Security check hasn't run"}[kind]
        lead = {"failed-check": "The check for known flaws is incomplete, so a new flaw could be missed.",
                "missed-daily-run": "The daily check for known flaws hasn't succeeded for more than 36 hours."}[kind]
        rows = [("Since", facts["first_seen"]), *(("Reason", reason) for reason in facts["reasons"])]
    if facts.get("gone") and "same_as" in facts:
        lead = f"This turned out to be the same as #{facts['same_as']}. The job closed this alert without a decision. There is nothing to do here."
    elif facts.get("gone"):
        lead = f"`{_what(facts)}` is no longer shipped, in `main`, staging or production. The job closed this alert without a decision. " + (
            "It opens again if `main` comes back to that version." if kind == "newer-patch" else "It opens again if that version comes back with this flaw.")
    elif "same_as" in facts:
        lead = f"This turned out to be the same as #{facts['same_as']}. Please decide there. This issue needs no decision: close it."
    if test:
        lead = "**This is a test. Nothing is wrong and nothing needs a decision.** " + lead
    rows.append(("Run", f"https://github.com/{ENGINE}/actions/runs/{facts['run']}"))
    table = "\n".join(["| | |", "| :- | :- |", *(f"| {name} | {value} |" for name, value in rows)])
    todo = ("Start a Claude session and give it the link to this issue. It explains what this means and what a fix involves. "
            "You choose: fix it now, fix it with the next change, or accept it with a reason. "
            "The session writes your decision here and closes the issue. Closed means decided."
            if kind in ("flaw", "newer-patch") else
            "Usually nothing: the next complete run closes this issue. If it is still open tomorrow, start a Claude session and give it the link.")
    guide = "The rules are in the engine's README, \"Known flaws in what we ship\"."
    nothing = "same_as" in facts or facts.get("gone") or left
    return test + title, f"@{OWNER} {lead}\n\n{table}\n\n{'' if nothing else todo + ' '}{guide}\n\n{_marked(facts)}"


def _title_number(flaw: Flaw) -> str:
    """A number that the database has a page for, in this order of preference."""
    ids = {record["id"] for record in flaw.records}
    order = ("PSF-", "GHSA-", "CVE-", "PYSEC-")
    return min(ids, key=lambda number: (next((i for i, p in enumerate(order) if number.startswith(p)), 9), number))


def _notices(alert: Alert, now: datetime) -> Iterator[tuple[str, str]]:
    """What the stored state of an open alert calls for. So a state is always stored before it is announced: what he
    does because of a notice then means what the notice says."""
    facts, date = alert.facts, due(alert.facts)
    if "same_as" in facts:
        yield f"same {facts['same_as']}", f"@{OWNER} This turned out to be the same as #{facts['same_as']}. Please decide there and close this issue."
        return
    if facts.get("returns") and facts["places"]:  # a notice that failed comes late, and it has to be true then too
        yield f"back {facts['returns']}", f"{_what(facts)} is shipped again, so this alert is open again."
    if facts["kind"] == "newer-patch" and len(facts["numbers"]) > 1:
        yield f"newer {facts['title']}", f"@{OWNER} Python {facts['title']} is out as well. This alert now means that version."
    if date and now >= date:
        yield (f"reminder {_utc(date + (now - date) // WEEK * WEEK)}",
               f"@{OWNER} Your decision was due on {_utc(date)}. The limit is for the decision, not for the fix.")


def standing(group: list[Alert]) -> tuple[list[Alert], list[Alert]]:
    """Which alerts of one flaw, or of one newer patch, count. Whatever asks that asks here.

    The decided ones, and the undecided ones, the first one first. Of these one goes on, and ``keep`` marks each other one
    "the same as" it, also one that this tool closed. So every undecided one is up to date, and together they say what is known.
    """
    # An alert that turned out to be the same as another one only points to it: closing it decides nothing.
    own = [alert for alert in group if not alert.points_into(group)]
    decided = [alert for alert in own if alert.decided]
    covered = {number for alert in decided for number in alert.facts["numbers"]}
    # The first alert keeps its number and its date, in whatever order GitHub lists them. What this tool closed doesn't
    # come back when he has decided all its numbers in another alert since.
    undecided = sorted((alert for alert in own if not alert.decided and (alert.open or not covered >= set(alert.facts["numbers"]))),
                       key=lambda alert: (alert.facts["first_seen"], alert.number))
    return decided, undecided


def _known(group: list[Alert]) -> dict | None:
    """The severity that counts while an answer is missing, the strictest one, and whether the database lists the flaw no longer."""
    facts = [alert.facts for alert in standing(group)[1]]
    if not facts:
        return None
    strictest = max(facts, key=lambda one: _STRICT.index(one["severity"]))
    return {"severity": strictest["severity"], "source": strictest["source"], **({"unlisted": True} if all(one.get("unlisted") for one in facts) else {})}


def keep(fresh: dict | None, listed: bool, group: list[Alert], rate: Callable[[], dict], places: list[str], issues: Issues, now: datetime,
         count: dict[str, int], problems: list[str]) -> None:
    """One flaw or newer patch, with every alert that it has had. At most one of them is active.

    ``fresh`` is what today's answer says. Without it, ``listed`` tells a missing answer from one that takes it back.
    While the answer is missing, what is known stays true: the date counts on. ``places`` is where the version is shipped;
    that is another service's answer, so it counts also while the database is silent. The alert of a newer patch is about
    ``main`` only, so it names no other place, and none once ``main`` has left the version.

    A person decides an alert with the numbers that stand in it. A later link of the database covers another number only
    while the database has it, so that a wrong link can't hide another flaw for good.
    """
    decided, undecided = standing(group)
    active = [alert for alert in undecided if alert.open and (places or not listed or not alert.facts.get("gone"))]
    if not active and places:  # what the job closed comes back, unless the last answer didn't list it
        active = [alert for alert in undecided if fresh or listed and not alert.facts.get("unlisted")][:1]
    if not active:
        for alert in undecided if places and not listed else []:  # so that it stays closed also while nobody answers
            if not alert.facts.get("unlisted"):
                with _apart(problems):
                    issues.edit(alert, body=text({**alert.facts, "unlisted": True})[1])
        if fresh and not decided:
            alert = Alert(fresh | rate())
            with _apart(problems):
                issues.open(alert, *text(alert.facts))
                count["opened"] += 1
                issues.assign(alert)
        return
    alert = active[0]
    old, gone = alert.facts, alert.facts.get("gone")
    new = {key: value for key, value in old.items() if key not in ("gone", "same_as", "unlisted")}
    new |= {"numbers": sorted({number for one in group for number in one.facts["numbers"]} | set(fresh["numbers"] if fresh else ())),
            "first_seen": undecided[0].facts["first_seen"], "places": places}
    if gone:
        new["returns"] = old.get("returns", 0) + 1
    if fresh:
        new |= {"title": fresh["title"] if fresh["kind"] == "newer-patch" else old["title"]} | rate()
    else:
        new |= (_known(group) or {}) | ({} if listed else {"unlisted": True})
    with _apart(problems):
        if new != old:
            title, body = text(new)
            # "open" is only sent for what this tool closed, so that nothing opens what he closes during the run.
            alert.open = issues.edit(alert, body=body, **({"state": "open"} if gone else {}), **({"title": title} if new["title"] != old["title"] else {}))
            alert.facts = new
    # Only a person closes an alert, so the others stay open and say where to decide. That has to be true: they wait until
    # the first one is open with their numbers. Else a flaw could end without a decision and without an active alert.
    # What this tool closed stays closed and is marked too: nobody brings its facts up to date any more.
    for other in [one for one in undecided if one is not alert] if alert.open and alert.facts == new else []:
        with _apart(problems):
            facts = {**other.facts, "same_as": alert.number}
            issues.edit(other, body=text(facts)[1])
            other.facts = facts
    for one in [alert, *(one for one in group if one.open and "same_as" in one.facts)] if alert.open else []:
        for name, words in _notices(one, now):
            with _apart(problems):
                count["reminded"] += issues.say(one, name, words) and name.startswith("reminder")
    for other in decided if alert.open else []:
        with _apart(problems):
            issues.say(alert, f"decided {other.number}", f"@{OWNER} This turned out to be the same as #{other.number}, which is decided. "
                                                         "If that decision holds for this one too, close this issue.")


def close_unshipped(coverage: Coverage, alerts: list[Alert], issues: Issues, count: dict[str, int], problems: list[str]) -> None:
    """One request closes the alert and says why, so that neither can happen without the other."""
    if not coverage.inventory_complete:
        return
    for alert in alerts:
        if alert.open and alert.facts["kind"] in ("flaw", "newer-patch") \
                and (alert.facts["package"], alert.facts["version"]) not in coverage.shipped:
            with _apart(problems):
                facts = {**alert.facts, "gone": True, "places": []}
                issues.edit(alert, body=text(facts)[1], state="closed")
                alert.facts, alert.open = facts, False
                count["closed"] += 1


def deliver(kinds: tuple[str, ...], alerts: list[Alert], issues: Issues, problems: list[str]) -> None:
    """Every open alert has its owner, whether or not today's check says anything about it."""
    for alert in alerts:
        if alert.open and alert.facts["kind"] in kinds:
            with _apart(problems):
                issues.assign(alert)


def keep_failure(kind: str, reasons: list[str], alerts: list[Alert], issues: Issues, now: datetime, run: str,
                 count: dict[str, int]) -> None:
    """The one issue of a failed check: open while there is a reason, with today's reason, closed by the next complete run."""
    current = [alert for alert in alerts if alert.open and alert.facts["kind"] == kind]
    if reasons and not current:
        alert = Alert({"kind": kind, "first_seen": _utc(now), "reasons": reasons, "run": run})
        issues.open(alert, *text(alert.facts))
        count["opened"] += 1
        issues.assign(alert)
    for alert in current if reasons else []:
        if alert.facts["reasons"] != reasons:
            alert.facts = {**alert.facts, "reasons": reasons, "run": run}
            issues.edit(alert, body=text(alert.facts)[1])
        issues.assign(alert)
    for alert in [] if reasons else current:
        issues.say(alert, "complete", "The check is complete again.")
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


def shipped_places(read: Read, ref: str = "HEAD") -> dict[str, Callable[[], set[Version]]]:
    return {"main": lambda: of_commit(read, ref, "main"),
            "staging": lambda: of_service(read, ref, "staging"),
            "production": lambda: of_service(read, ref, "production")}


def _facts(flaw: Flaw, places: Iterable[str], now: datetime, run: str) -> dict:
    return {"kind": "flaw", "package": flaw.package, "version": flaw.version, "numbers": sorted(flaw.numbers),
            "title": _title_number(flaw), "places": [place for place in PLACES if place in places],
            "severity": None, "source": "", "first_seen": _utc(now), "run": run}


def _rate(flaws: list[Flaw], group: list[Alert], http: Fetch, problems: list[str]) -> dict:
    """The severity of what one alert covers. That is more than one flaw when the database no longer links its numbers:
    then the strictest counts, and a CVE record without a word is the strictest. A record that names no CVE and has no word
    says nothing about the severity, so it takes no word back.

    The known word stays while a record can't be read or the one that has it isn't named today; only a stricter word counts
    at once. When that record answers without a word, none is published any more, and the strict rule applies."""
    rated, known, missing = [], _known(group), False
    for flaw in flaws:
        try:
            one = severity(flaw, http)
            if one[0] or any(number.startswith("CVE-") for number in flaw.numbers):
                rated.append(one)
        except NotCovered as problem:
            problems.append(str(problem))
            missing = True
            if problem.word:
                rated.append((problem.word, "CVE record"))
    if missing:
        rated = [(known["severity"], known["source"]), *rated] if known else [(None, UNREAD)]
    word, source = max(rated, key=lambda one: _STRICT.index(one[0]), default=(None, ""))
    if word is None and not missing:
        unnamed = {number.partition("-")[0] for alert in group for number in alert.facts["numbers"]
                   if not any(number in flaw.numbers for flaw in flaws)}
        if known and known["severity"] and ("CVE" if known["source"] == "CVE record" else "GHSA") in unnamed:
            word, source = known["severity"], known["source"]
        elif not known and unnamed & {"CVE", "GHSA"}:  # he decided it, and his alert may hold an older word
            source = UNREAD
    return {"severity": word, "source": source}


def _main_python(coverage: Coverage) -> str:
    return next((number for (name, number), places in coverage.shipped.items() if name == "cpython" and "main" in places), "")


def _newer_patch(coverage: Coverage, now: datetime, run: str) -> dict | None:
    """``main``'s Python has a newer patch: what was accepted until then has to be decided again."""
    ours = _main_python(coverage)
    minor, _, patch = ours.rpartition(".")
    newer = [int(tag.rpartition(".")[2]) for tag in coverage.tags if tag.rpartition(".")[0] == minor]
    if not newer or max(newer) <= int(patch):
        return None
    newest = f"{minor}.{max(newer)}"
    return {"kind": "newer-patch", "package": "cpython", "version": ours, "numbers": [newest], "title": newest,
            "places": ["main"], "severity": None, "source": "", "first_seen": _utc(now), "run": run}


def keep_flaws(coverage: Coverage, existing: list[Alert], issues: Issues, http: Fetch, now: datetime, run: str,
               count: dict[str, int]) -> dict[Version, list[tuple[Callable[[], dict], bool]]]:
    """Every flaw that is known, from today's answers or from its alerts. An answer that is missing takes nothing back.

    Returns the ratings of today's flaws, by version, and whether he has decided the flaw. They are looked up when somebody
    asks, and once.
    """
    problems, ratings = coverage.problems, {}
    alerts = [alert for alert in existing if alert.facts["kind"] == "flaw"]
    for version in sorted({(alert.facts["package"], alert.facts["version"]) for alert in alerts} | set(coverage.shipped)):
        places = coverage.shipped.get(version, set())
        if not places and coverage.inventory_complete:
            continue
        found = [flaw for flaw in coverage.flaws if (flaw.package, flaw.version) == version]
        mine = [alert for alert in alerts if (alert.facts["package"], alert.facts["version"]) == version]
        for _, members in groups_of([*((flaw.numbers, flaw) for flaw in found), *((alert.facts["numbers"], alert) for alert in mine)]):
            flaws, group = [one for one in members if isinstance(one, Flaw)], [one for one in members if isinstance(one, Alert)]
            fresh, rate, listed = None, dict, bool(flaws) or version not in coverage.asked
            known = {place for alert in standing(group)[1] for place in alert.facts["places"]}
            # Only a place whose record can't be read today stays as it was.
            where = [place for place in PLACES if place in places | coverage.unread & known]
            if flaws:
                flaw = Flaw(*version, frozenset(number for one in flaws for number in one.numbers), tuple(record for one in flaws for record in one.records))
                fresh = _facts(flaw, where, now, run)
                rate = functools.cache(functools.partial(_rate, flaws, group, http, problems))
                ratings.setdefault(version, []).append((rate, _known(group) is None and bool(group)))
            keep(fresh, listed, group, rate, where, issues, now, count, problems)
    return ratings


def keep_patch(coverage: Coverage, ratings: dict[Version, list[tuple[Callable[[], dict], bool]]], existing: list[Alert], issues: Issues, now: datetime, run: str,
               count: dict[str, int]) -> None:
    """The newer patch of ``main``'s Python. One alert, also when a still newer one comes out before he has decided."""
    alerts = [alert for alert in existing if alert.facts["kind"] == "newer-patch"]
    if not coverage.tags:  # a patch that came out stays out, also while nobody can list them
        coverage.tags = {number for alert in alerts for number in alert.facts["numbers"]}
    problems, ours, fresh = coverage.problems, _main_python(coverage), _newer_patch(coverage, now, run)

    def rate(group: list[Alert]) -> dict:
        known = _known(group)
        kept = {key: known[key] for key in ("severity", "source")} if known else {"severity": None, "source": UNREAD}
        if ("cpython", ours) not in coverage.asked:  # only a complete answer can show that this version has no flaws
            return kept
        today = [(one(), decided) for one, decided in ratings.get(("cpython", ours), [])]
        # A decided flaw that can't be rated today says nothing new. What this alert says already includes it.
        rated = [kept if decided and one["source"] == UNREAD else one for one, decided in today]
        unknown = [one["source"] for one in rated if one["severity"] is None]
        return {"severity": None if unknown else _strictest(one["severity"] for one in rated) or "NONE",
                "source": UNREAD if UNREAD in unknown else "the strictest flaw of this version"}

    if fresh:
        undecided = standing([alert for alert in alerts if alert.facts["version"] == ours])[1]
        fresh["numbers"] = sorted({*fresh["numbers"], *(number for alert in undecided for number in alert.facts["numbers"])})
    for version in sorted({alert.facts["version"] for alert in alerts} | {ours}):
        today = fresh if version == ours else None
        mine = [alert for alert in alerts if alert.facts["version"] == version]
        for _, members in groups_of([*([(today["numbers"], None)] if today else []), *((alert.facts["numbers"], alert) for alert in mine)]):
            group = [one for one in members if one is not None]
            on_main = None in members
            # Without ``ours`` nobody can say today what main has, so that stays as it was.
            where = ["main"] if on_main or not ours and any(alert.facts["places"] for alert in standing(group)[1]) else []
            keep(today if on_main else None, on_main or not ours, group, functools.partial(rate, group), where, issues, now, count, problems)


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
    # Today's main, also when somebody repeats an old run: GitHub checks out that run's commit again.
    coverage = look(shipped_places(read, "origin/main"), http, tags)
    problems = coverage.problems
    close_unshipped(coverage, existing, issues, count, problems)
    ratings = keep_flaws(coverage, existing, issues, http, now, run, count)
    keep_patch(coverage, ratings, existing, issues, now, run, count)
    deliver(("flaw", "newer-patch"), existing, issues, problems)
    with _apart(problems):
        keep_failure("failed-check", list(dict.fromkeys(problems)), existing, issues, now, run, count)
    if not problems:
        with _apart(problems):
            keep_failure("test-failed-check", [], existing, issues, now, run, count)
    print(f"versions asked: {len(coverage.asked)}, known flaws: {len(coverage.flaws)}, alerts " + ", ".join(f"{k} {v}" for k, v in count.items()))
    return _report(list(dict.fromkeys(problems)))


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
        keep(facts, True, [alert for alert in existing if alert.facts["kind"] == "test-flaw"], functools.partial(_rate, [flaw], [], http, problems), ["nowhere"], issues, now, count, problems)
        deliver(("test-flaw",), existing, issues, problems)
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
        with _form("GitHub, the daily runs"):
            last = datetime.fromisoformat(runs[0]["run_started_at"]) if runs else landed()
            late = now - last > STALE
        what = f"the last successful daily run started at {_utc(last)}" if runs else f"no successful daily run since {_utc(last)}"
        print(what)
        reasons = [f"N-10: {what}"] if late else []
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
