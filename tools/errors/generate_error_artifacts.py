#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.compat.error_tokens import ERROR_TOKEN_MAP
from engine.runtime.determinism_env import ensure_determinism_env
from engine.serializer import canon
from tools.errors.failure_code_proof import CASES, Case, capture

ERROR_SCHEMA_PATH = ROOT / "adapter/schemas/error_v1.schema.json"

try:
    import jsonschema  # type: ignore
except Exception:  # pragma: no cover - optional dependency
    jsonschema = None

# The four stored scenarios are cases 6 to 9 of the failure-code proof, in its order.
SCENARIOS: tuple[Case, ...] = tuple(case for case in CASES if case.number >= 6)


def _minimal_validate(instance: Mapping[str, object], schema: Mapping[str, object]) -> None:
    required = set(schema.get("required", []))
    props = schema.get("properties", {}) if isinstance(schema.get("properties"), Mapping) else {}
    if schema.get("type") == "object":
        if not isinstance(instance, Mapping):
            raise AssertionError("error payload must be object")
    if not set(instance.keys()).issuperset(required):
        raise AssertionError("error payload missing required keys")
    if schema.get("additionalProperties") is False:
        for key in instance.keys():
            if key not in props:
                raise AssertionError(f"unexpected key: {key}")


def validate_error_payload(payload: Mapping[str, object]) -> None:
    schema = json.loads(ERROR_SCHEMA_PATH.read_text(encoding="utf-8"))
    if jsonschema:
        jsonschema.validate(instance=payload, schema=schema)  # type: ignore[attr-defined]
        return
    _minimal_validate(payload, schema)


def capture_scenario(scenario: Case) -> tuple[dict[str, Any], dict[str, Any]]:
    """Both raw captures of one scenario, the HTTP body checked against the error schema."""

    http_result, cli_result = capture(scenario, "http"), capture(scenario, "cli")
    body = json.loads(http_result["body"])
    validate_error_payload(body)
    if body.get("code") not in ERROR_TOKEN_MAP:
        raise AssertionError(f"unknown error token: {body.get('code')}")
    return http_result, cli_result


def render_token_map() -> list[dict[str, object]]:
    records: list[dict[str, object]] = []
    for code, meta in sorted(ERROR_TOKEN_MAP.items()):
        records.append(
            {
                "code": code,
                "message": meta.get("message", ""),
                "aliases": sorted(meta.get("aliases", ())),
            }
        )
    return records


def render_http(result: Mapping[str, Any]) -> bytes:
    """``body_text`` is the exact body, its key order and final LF included."""

    payload = {
        "body": json.loads(result["body"]),
        "body_text": result["body"],
        "headers": {key.lower(): value for key, value in result["headers"]},
        "status": result["status"],
    }
    return (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")


def render_cli(result: Mapping[str, Any]) -> bytes:
    """Both streams follow their label unchanged, so the last LF is the command line's own."""

    text = f"returncode: {result['exit']}\nstdout:\n{result['stdout']}stderr:\n{result['stderr']}"
    return text.encode("latin-1")


def _write_canonical_json(path: Path, payload: object) -> None:
    """Write a promoted release member in its exact canonical byte form.

    ``errors/token_map/token_map.json`` is a member of the admitted release
    roster, whose member-format rule requires canonical JSON bytes; the parity
    captures keep their indented writer.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(canon.sercanon(payload, sort_keys=True))


def render_schema_log(scenario: Case, http_result: Mapping[str, Any]) -> bytes:
    code = json.loads(http_result["body"])["code"]
    return f"scenario: {scenario.name}\nstatus: {http_result['status']}\ncode: {code}\nschema: ok\n".encode("utf-8")


def write_parity_artifacts() -> None:
    ensure_determinism_env(apply=True)
    parity_dir = ROOT / "parity"
    schema_dir = ROOT / "errors/schema_check"
    for scenario in SCENARIOS:
        http_result, cli_result = capture_scenario(scenario)
        (parity_dir / f"errors_reader_cli.{scenario.name}.http.json").write_bytes(render_http(http_result))
        (parity_dir / f"errors_reader_cli.{scenario.name}.cli.txt").write_bytes(render_cli(cli_result))
        (schema_dir / f"error_envelope_{scenario.name}.log").write_bytes(render_schema_log(scenario, http_result))
    _write_canonical_json(ROOT / "errors/token_map/token_map.json", render_token_map())

    scenario_list = ", ".join(s.name for s in SCENARIOS)
    readme = (
        "Error parity artifacts between HTTP Reader/Compat endpoints and CLI error handling.\n"
        f"Scenarios: {scenario_list}.\n"
        "Artifacts include HTTP error envelopes, CLI stderr snapshots, schema validation logs, and token map snapshot.\n"
    )
    (parity_dir / "README.md").write_text(readme, encoding="utf-8")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Regenerate the error parity captures, schema-check logs and the release "
            "member errors/token_map/token_map.json."
        )
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Parse arguments before any write (HDE-CRD-0003 S19-R04)."""

    parse_args([] if argv is None else list(argv))
    write_parity_artifacts()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
