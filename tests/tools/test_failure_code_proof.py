"""The nine-case failure-code proof, and that it can fail (HDE-CRD-0006 WU-PR-10, S20)."""
from __future__ import annotations

import copy
import json
import subprocess
import sys

import pytest

from tools.errors import failure_code_proof as proof


@pytest.fixture(scope="module")
def record() -> dict:
    """One real record: 60 processes, two runs, both orders."""

    return proof.make_record(None)


def test_the_cases_are_the_approved_ones() -> None:
    # HDE Build Notes, "HDE-CRD-0006 Specification delta 01 approved", the table of required outcomes.
    assert [(case.number, case.status, case.http_code, case.cli_code) for case in proof.CASES] == [
        (1, 404, "ERR_M10_PERSON_UNRESOLVED", "ERR_M10_PERSON_UNRESOLVED"),
        (2, 503, "ERR_M10_BODYGRAPH_INCOMPLETE", "ERR_M10_BODYGRAPH_INCOMPLETE"),
        (3, 503, "ERR_M10_BODYGRAPH_INCOMPLETE", "ERR_M10_BODYGRAPH_INCOMPLETE"),
        (4, 503, "ERR_M10_BODYGRAPH_INCOMPLETE", "ERR_M10_BODYGRAPH_INCOMPLETE"),
        (5, 503, "ERR_M10_RESOLVER_UNAVAILABLE", "ERR_M10_RESOLVER_UNAVAILABLE"),
        (6, 400, "ERR_COMPAT_INVALID_JSON", "ERR_COMPAT_INVALID_JSON"),
        (7, 400, "ERR_INVALID_VIEWER_PREFS", "ERR_INVALID_VIEWER_PREFS"),
        (8, 503, "ERR_M10_RESOLVER_UNAVAILABLE", "ERR_M10_RESOLVER_UNAVAILABLE"),
        (9, 503, "ERR_WRITER_RAILS_CLOSED", "PROVIDER_REFUSED"),
    ]


def test_all_nine_cases_are_proved_on_this_package(record: dict) -> None:
    outcomes, problems = proof.judge(record, image=None)
    assert problems == []
    assert len(record["captures"]) == 60
    assert [line for line in outcomes if ":DIFFERENT:" in line] == []
    assert {line.partition(":")[0] for line in outcomes if ":EQUAL:" in line} == {f"case-{n}" for n in range(1, 9)}
    assert [line for line in outcomes if ":SEPARATE:" in line] == [
        f"case-9:vendor_attempt_closed_rails:run-{run}:none:SEPARATE:http=ERR_WRITER_RAILS_CLOSED:cli=PROVIDER_REFUSED"
        for run in (1, 2)
    ]


def _pick(record: dict, number: int, side: str, order: str | None = None) -> dict:
    return next(
        facts for facts in record["captures"]
        if (facts["case"], facts["side"], facts["run"]) == (number, side, 1) and order in (None, facts["order"])
    )


def _set(number: int, side: str, **changes: object):
    return lambda record: _pick(record, number, side).update(changes)


def _body(number: int, old: str, new: str):
    def change(record: dict) -> None:
        facts = _pick(record, number, "http")
        assert old in facts["body"]
        facts["body"] = facts["body"].replace(old, new)

    return change


def _same_wrong_code(record: dict) -> None:
    _body(1, "ERR_M10_PERSON_UNRESOLVED", "ERR_NOT_FOUND")(record)
    _pick(record, 1, "cli")["stderr"] = "ERR_NOT_FOUND\n"


def _swap_cases(record: dict) -> None:
    """Cases 2 and 3 look the same from outside; only the injected chart tells them apart."""
    two, three = _pick(record, 2, "cli"), _pick(record, 3, "cli")
    two["observed"], three["observed"] = three["observed"], two["observed"]


def _swap_orders(record: dict) -> None:
    ab, ba = _pick(record, 1, "http", "ab"), _pick(record, 1, "http", "ba")
    ab["order"], ba["order"] = "ba", "ab"


@pytest.mark.parametrize(("change", "difference"), [
    pytest.param(_set(1, "cli", stderr="BODYGRAPH_NOT_FOUND\n"), "case-1:person_missing:cli:run-1:ab:stderr", id="wrong-cli-code"),
    pytest.param(_body(1, "PERSON_UNRESOLVED", "X"), "case-1:person_missing:codes:run-1:ab", id="wrong-http-code"),
    pytest.param(_same_wrong_code, "case-1:person_missing:cli:run-1:ab:stderr", id="same-wrong-code-on-both"),
    pytest.param(_set(1, "http", status=503), "case-1:person_missing:http:run-1:ab:status", id="wrong-status"),
    pytest.param(_body(1, "BodyGraph not found", "not found"), "case-1:person_missing:http:run-1:ab:body", id="wrong-message"),
    pytest.param(_body(5, "{", '{"details":{},'), "case-5:db_connect_failure:http:run-1:ab:body", id="extra-key"),
    pytest.param(_set(2, "http", headers=[["ETag", '"x"']]), "case-2:gates_empty:http:run-1:ab:headers", id="wrong-headers"),
    pytest.param(_body(2, ",", ", "), "case-2:gates_empty:http:run-1:ab:body", id="body-byte"),
    pytest.param(_body(2, "\n", "\n\n"), "case-2:gates_empty:http:run-1:ab:body", id="http-lf-count"),
    pytest.param(_set(3, "cli", stderr="ERR_M10_BODYGRAPH_INCOMPLETE"), "case-3:gates_duplicate:cli:run-1:ab:stderr", id="cli-lf-count"),
    pytest.param(_set(6, "cli", exit=64), "case-6:invalid_json:cli:run-1:none:exit", id="wrong-exit"),
    pytest.param(_set(7, "cli", stdout="x"), "case-7:invalid_viewer_prefs:cli:run-1:none:stdout", id="extra-output"),
    pytest.param(_set(9, "cli", stderr="ERR_WRITER_RAILS_CLOSED\n"), "case-9:vendor_attempt_closed_rails:cli:run-1:none:stderr", id="aliased-refusal"),
    pytest.param(_body(9, "RAILS_CLOSED", "FORBIDDEN"), "case-9:vendor_attempt_closed_rails:http:run-1:none:body", id="changed-refusal"),
    pytest.param(lambda record: record["captures"].pop(), "case-9:vendor_attempt_closed_rails:cli:run-2:none:missing", id="missing-capture"),
    pytest.param(lambda record: record["captures"].append(record["captures"][0]), "repeated:(1, 'http', 1, 'ab')", id="repeated-capture"),
    pytest.param(_set(9, "http", run=3), "unexpected:(9, 'http', 3, 'none')", id="unexpected-capture"),
    pytest.param(_swap_cases, "case-2:gates_empty:cli:run-1:ab:observed", id="swapped-cases"),
    pytest.param(_swap_orders, "case-1:person_missing:http:run-1:ab:request", id="swapped-orders"),
    pytest.param(lambda record: record["subject"].update(release_id="0" * 64), "subject:release_id", id="another-package"),
    pytest.param(lambda record: record["subject"].update(image="other"), "subject:image", id="another-image"),
    pytest.param(lambda record: record["subject"].update(executable="/other/venv/bin/python"), "subject:executable", id="another-executable"),
    pytest.param(lambda record: record["subject"].update(python="3.11.0"), "subject:python", id="another-python"),
    pytest.param(_set(6, "cli", exit=True), "case-6:invalid_json:cli:run-1:none:exit", id="non-integer-exit"),
    pytest.param(_set(1, "cli", status=None), "case-1:person_missing:cli:run-1:ab:status", id="extra-null-field"),
    pytest.param(
        _set(9, "http", observed={"failure_injected": False, "network_attempts": 1, "queries": []}),
        "case-9:vendor_attempt_closed_rails:http:run-1:none:observed", id="network-attempt"),
    pytest.param(
        _set(8, "cli", observed={"failure_injected": False, "network_attempts": 0, "queries": []}),
        "case-8:db_unavailable:cli:run-1:ab:observed", id="query-not-reached"),
])
def test_a_wrong_record_is_refused(record: dict, change, difference: str) -> None:
    changed = copy.deepcopy(record)
    change(changed)
    assert difference in proof.judge(changed, image=None)[1]


def test_verify_reads_a_stored_record_and_fails_on_a_difference(record: dict, tmp_path, capsys) -> None:
    path = tmp_path / "record.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    assert proof.main(["verify", str(path)]) == 0
    assert capsys.readouterr().out.splitlines()[-1].startswith("FAILURE_CODE_PROOF:PASS:")
    assert proof.main(["verify", str(path), "--image", "another"]) == 1
    assert capsys.readouterr().out.splitlines()[-1].startswith("FAILURE_CODE_PROOF:FAIL:")
    path.write_text("[]", encoding="utf-8")
    assert proof.main(["verify", str(path)]) == 2


@pytest.mark.parametrize("body", ["{}", '{"subject":null}', '{"subject":[]}'])
def test_verify_refuses_an_unidentified_record(body, tmp_path, capsys) -> None:
    path = tmp_path / "record.json"
    path.write_text(body, encoding="utf-8")
    assert proof.main(["verify", str(path)]) == 2
    assert capsys.readouterr().err.startswith("FAILURE_CODE_PROOF:REFUSED:")


def test_a_package_that_differs_from_its_manifest_is_refused(monkeypatch, tmp_path, capsys) -> None:
    (tmp_path / "catalog").mkdir()
    (tmp_path / "member.py").write_text("changed", encoding="utf-8")
    manifest = {"files": [{"path": "member.py", "sha256": "0" * 64}], "version": "1"}
    (tmp_path / "catalog/manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    monkeypatch.setattr(proof, "ROOT", tmp_path)
    assert proof.main(["run"]) == 2
    assert capsys.readouterr().err == "FAILURE_CODE_PROOF:REFUSED:PACKAGE_STALE:member.py\n"


@pytest.mark.parametrize("attempt", [
    "socket.create_connection(('127.0.0.1', 9))", "socket.getaddrinfo('localhost', 9)", "__import__('psycopg')"])
def test_a_network_attempt_is_counted_and_stopped(attempt: str) -> None:
    code = (
        "import socket\nfrom tools.errors.failure_code_proof import count_network_attempts\n"
        "seen = {'network_attempts': 0}\ncount_network_attempts(seen)\n"
        f"try:\n    {attempt}\nexcept OSError:\n    print(seen['network_attempts'])\n"
    )
    result = subprocess.run([sys.executable, "-B", "-c", code], cwd=proof.ROOT, capture_output=True, text=True, timeout=60)
    assert (result.stdout, result.stderr) == ("1\n", "")
