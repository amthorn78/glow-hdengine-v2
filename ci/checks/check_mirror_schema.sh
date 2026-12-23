#!/usr/bin/env python3
import datetime as _dt
import hashlib
import json
import re
import sys
from pathlib import Path

REQUIRED_KEYS = {
    "artifact_key",
    "discovered_physical_path",
    "produced_at_utc",
    "proof_anchor",
    "role",
    "sha256",
    "size_bytes",
}

OPTIONAL_KEYS = {
    "crd_id",
    "epic_id",
    "notes",
    "record_type",
    "schema_version",
    "tokens",
}

EPIC020_ACCEPTANCE = Path("docs/acceptance_map_epic020.json")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def load_proof(path: Path):
    data = {}
    for line in path.read_text().splitlines():
        if not line:
            continue
        if ": " not in line:
            raise ValueError(f"proof format mismatch: {path}")
        key, value = line.split(": ", 1)
        if not key or not value:
            raise ValueError(f"proof field empty: {path}: {key}")
        if key in data:
            raise ValueError(f"proof field duplicate: {path}: {key}")
        data[key] = value
    return data


# Production-time rule (HDE Schemas and Artifacts §8.3). This program judges it
# on its own: it imports nothing from the updater and accepts no verdict of it.
# A diagnostic names the artifact key, path and field, never a payload value.
PRODUCED_FORM = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", re.ASCII)
GENERATED_FORM = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?(Z|\+00:00)", re.ASCII)
MUST_STATE_GENERATION_KEYS = {
    "engine_core_abba_logs",
    "engine_core_json_compare_logs",
    "engine_core_purity_report",
    "engine_core_two_run_logs",
    "sampler_abba_logs",
    "sampler_diversity_artifacts",
    "sampler_pool_snapshots",
    "sampler_seed_replay_logs",
    "sampler_two_run_logs",
}
MUST_STATE_GENERATION_SCHEMAS = {key + ".v1" for key in MUST_STATE_GENERATION_KEYS} | {
    "canonical_json.gate.v1",
    "registry_report.v1",
}
MUST_STATE_GENERATION_PATHS = {
    "artifacts/audit/ENDPOINTS_CATALOG.json",
    "artifacts/reader/endpoints_snapshot.json",
    "artifacts/registry/registry_report.json",
    "audit/gates/canonical_json/canonical_json.gate.json",
    "audit/gates/determinism/open_rails_abba.json",
    "audit/gates/determinism/open_rails_vendor_abba.json",
    "audit/gates/evidence_index_snapshot/evidence_index_snapshot.json",
    "audit/gates/json_gate/canonical/json_gate_structured_record.json",
    "audit/gates/parity/reader_cli/summary.json",
    "docs/ENDPOINTS_CATALOG.json",
    "docs/acceptance_map_epic033.json",
    "docs/acceptance_map_epic034.json",
    "docs/acceptance_map_epic035.json",
    "docs/acceptance_map_epic036.json",
    "docs/acceptance_map_epic037.json",
}
VENDOR_JSON_DIRECTORY = "artifacts/vendor/hdapi_v2"
BENCH_REPORT_SCHEMA = "hde_bench_report.v2"
BENCH_REPORT_NAME = re.compile(r"bench_report(_[0-9a-f]{64})?\.json", re.ASCII)


class Members(list):
    """The (name, value) members of one JSON object, repeats included."""

    def all(self, name):
        return [value for key, value in self if key == name]


def instant(raw, form):
    if not isinstance(raw, str) or not form.fullmatch(raw):
        return None
    try:
        return _dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None


def generation_problems(path: Path, keys, produced: _dt.datetime):
    """Name every way a JSON payload's own generation time breaks the rule."""
    if path.suffix != ".json":
        return []
    try:
        document = json.loads(path.read_bytes().decode("utf-8"), object_pairs_hook=Members)
    except (UnicodeError, ValueError, RecursionError):
        document = None
    root = document if isinstance(document, Members) else Members()
    schemas = [value for name in ("schema", "schema_version") for value in root.all(name)]
    is_bench = BENCH_REPORT_SCHEMA in schemas or BENCH_REPORT_NAME.fullmatch(path.name)
    must_state = (
        any(key in MUST_STATE_GENERATION_KEYS for key in keys)
        or any(isinstance(value, str) and value in MUST_STATE_GENERATION_SCHEMAS for value in schemas)
        or path.as_posix() in MUST_STATE_GENERATION_PATHS
        or path.parent.as_posix() == VENDOR_JSON_DIRECTORY
    )
    stated = []
    if is_bench:
        blocks = root.all("provenance")
        if len(blocks) == 1 and isinstance(blocks[0], Members):
            stated.append(("$.provenance.generated_at_utc", blocks[0].all("generated_at_utc"), True))
        else:
            return [("DUPLICATE" if len(blocks) > 1 else "MISSING", "$.provenance")]
    stated.append(("$.generated_at_utc", root.all("generated_at_utc"), must_state))
    problems = []
    for field, values, required in stated:
        if not values:
            if required:
                problems.append(("MISSING", field))
            continue
        if len(values) > 1:
            problems.append(("DUPLICATE", field))
            continue
        generated = instant(values[0], GENERATED_FORM)
        if generated is None:
            problems.append(("INVALID", field))
        elif generated > produced:
            problems.append(("AFTER_PRODUCTION", field))
    return problems


def load_epic020_tokens():
    if not EPIC020_ACCEPTANCE.exists():
        return set()
    payload = json.loads(EPIC020_ACCEPTANCE.read_text())
    if payload.get("epic_id") != "HDE-EPIC020":
        return set()
    return set(payload.get("token_status", {}))


def parse_utc_iso8601(raw: str) -> _dt.datetime:
    dt = _dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
    if dt.tzinfo != _dt.timezone.utc:
        raise ValueError("non-UTC timestamp")
    if dt.microsecond:
        raise ValueError("sub-second mtime not allowed")
    return dt


def main():
    ok = True
    prev = None
    seen_keys = set()
    self_records = []
    index_path = Path("artifacts/evidence_index.jsonl")
    if not index_path.exists():
        print("MISSING:artifacts/evidence_index.jsonl", file=sys.stderr)
        return 1

    lines = index_path.read_text().splitlines(True)
    epic020_tokens = load_epic020_tokens()
    keys_by_path = {}
    for raw in lines:
        try:
            row = json.loads(raw)
            keys_by_path.setdefault(row["discovered_physical_path"], []).append(row["artifact_key"])
        except (ValueError, KeyError, TypeError):
            continue  # reported below, by row
    judged_paths = set()
    for i, raw in enumerate(lines, 1):
        if not raw:
            print(f"EMPTY:{i}", file=sys.stderr)
            ok = False
            continue
        try:
            obj = json.loads(raw)
        except Exception as exc:  # noqa: BLE001
            print(f"JSON:{i}:{exc}", file=sys.stderr)
            ok = False
            continue

        key_set = set(obj.keys())
        missing_keys = REQUIRED_KEYS - key_set
        extra_keys = key_set - (REQUIRED_KEYS | OPTIONAL_KEYS)
        if missing_keys:
            print(f"KEYS_MISSING:{i}:{sorted(missing_keys)}", file=sys.stderr)
            ok = False
        if extra_keys:
            print(f"KEYS_EXTRA:{i}:{sorted(extra_keys)}", file=sys.stderr)
            ok = False

        if "epic_id" in obj and "crd_id" in obj:
            print(f"EPIC_CRD_EXCLUSIVE:{i}", file=sys.stderr)
            ok = False

        key_pair = (obj["artifact_key"], obj["discovered_physical_path"])
        if key_pair in seen_keys:
            print(f"DUPLICATE:{i}:{key_pair}", file=sys.stderr)
            ok = False
        seen_keys.add(key_pair)

        if prev and (obj["artifact_key"], obj["discovered_physical_path"]) < prev:
            print(f"SORT:{i}:{(obj['artifact_key'], obj['discovered_physical_path'])} < {prev}", file=sys.stderr)
            ok = False
        prev = (obj["artifact_key"], obj["discovered_physical_path"])

        if "tokens" in obj:
            tokens = obj.get("tokens")
            if not isinstance(tokens, list) or not tokens:
                print(f"TOKENS:{i}:{tokens}", file=sys.stderr)
                ok = False
            elif obj.get("epic_id") == "HDE-EPIC020":
                if not epic020_tokens:
                    print(f"TOKENS_CANON_GAP:{i}", file=sys.stderr)
                    ok = False
                else:
                    invalid = [tok for tok in tokens if tok not in epic020_tokens]
                    if invalid:
                        print(f"TOKENS_CANON:{i}:{invalid}", file=sys.stderr)
                        ok = False

        artifact_path = Path(obj["discovered_physical_path"])
        proof_path = Path(obj["proof_anchor"])

        if not proof_path.as_posix().endswith(".path_proof.txt"):
            print(f"PROOF_SUFFIX:{i}:{proof_path}", file=sys.stderr)
            ok = False
        elif obj["proof_anchor"] != f"{obj['discovered_physical_path']}.path_proof.txt":
            print(f"PROOF_ANCHOR:{i}:{obj['artifact_key']}:{artifact_path}:proof_anchor", file=sys.stderr)
            ok = False
        if not proof_path.exists():
            print(f"PROOF_MISSING:{i}:{proof_path}", file=sys.stderr)
            ok = False
            continue

        try:
            proof_data = load_proof(proof_path)
        except (OSError, UnicodeError, ValueError) as exc:
            print(f"PROOF_PARSE:{i}:{proof_path}:{exc}", file=sys.stderr)
            ok = False
            continue
        required_proof_fields = {
            "path",
            "size_bytes",
            "sha256",
            "mtime_utc",
            "produced_at_utc",
        }
        if artifact_path == index_path:
            required_proof_fields.add("mirror_body_sha256")
        if set(proof_data) != required_proof_fields:
            print(
                f"PROOF_FIELDS:{i}:{sorted(proof_data)}"
                f"!={sorted(required_proof_fields)}",
                file=sys.stderr,
            )
            ok = False
        if proof_data.get("path") != artifact_path.as_posix():
            print(f"PROOF_PATH:{i}:{proof_data.get('path')}!={artifact_path.as_posix()}", file=sys.stderr)
            ok = False

        if "mtime_utc" not in proof_data or "produced_at_utc" not in proof_data:
            print(f"PROOF_FIELDS:{i}", file=sys.stderr)
            ok = False

        mtime = proof_data.get("mtime_utc")
        produced_at_raw = proof_data.get("produced_at_utc")
        try:
            if mtime is None or produced_at_raw is None:
                raise ValueError("missing")
            parse_utc_iso8601(mtime)
            parse_utc_iso8601(produced_at_raw)
        except Exception:
            print(f"PROOF_MTIME:{i}:{mtime}", file=sys.stderr)
            ok = False

        # Every alias, the self-record included, before that record's own branch.
        produced_at = instant(produced_at_raw, PRODUCED_FORM)
        if produced_at is None:
            print(f"PRODUCED_INVALID:{i}:{obj['artifact_key']}:{artifact_path}:produced_at_utc", file=sys.stderr)
            ok = False
        if obj.get("produced_at_utc") != produced_at_raw:
            print(f"PRODUCED_MISMATCH:{i}:{obj['artifact_key']}:{artifact_path}:produced_at_utc", file=sys.stderr)
            ok = False
        if produced_at is not None and artifact_path not in judged_paths and artifact_path.is_file():
            judged_paths.add(artifact_path)
            keys = keys_by_path[obj["discovered_physical_path"]]
            for problem, field in generation_problems(artifact_path, keys, produced_at):
                print(
                    f"GENERATION_{problem}:{i}:{','.join(sorted(keys))}:{artifact_path}:{field}",
                    file=sys.stderr,
                )
                ok = False

        if artifact_path == index_path:
            body_lines = [line for j, line in enumerate(lines, 1) if j != i]
            body_text = "".join(body_lines)
            canonical_sha = hashlib.sha256(body_text.encode()).hexdigest()
            actual_sha = sha256(index_path)
            expected_size = index_path.stat().st_size
            if obj.get("sha256") != canonical_sha:
                print(f"SELF_SHA:{i}:{obj.get('sha256')}!={canonical_sha}", file=sys.stderr)
                ok = False
            if obj.get("size_bytes") != expected_size:
                print(f"SELF_SIZE:{i}:{obj.get('size_bytes')}!={expected_size}", file=sys.stderr)
                ok = False
            if proof_data.get("sha256") != actual_sha:
                print(f"PROOF_SHA:{i}:{proof_data.get('sha256')}!={actual_sha}", file=sys.stderr)
                ok = False
            mirror_body_sha = proof_data.get("mirror_body_sha256")
            if mirror_body_sha != canonical_sha:
                print(f"PROOF_MIRROR_BODY_SHA:{i}:{mirror_body_sha}!={canonical_sha}", file=sys.stderr)
                ok = False
            proof_size_val = proof_data.get("size_bytes")
            if proof_size_val is None or int(proof_size_val) != expected_size:
                print(f"PROOF_SIZE:{i}:{proof_size_val}!={expected_size}", file=sys.stderr)
                ok = False
            if obj.get("role") != "self_record":
                print(f"SELF_ROLE:{i}:{obj.get('role')}", file=sys.stderr)
                ok = False
            self_records.append(key_pair)
            continue

        if not artifact_path.exists():
            print(f"ARTIFACT_MISSING:{i}:{artifact_path}", file=sys.stderr)
            ok = False
            continue

        actual_sha = sha256(artifact_path)
        actual_size = artifact_path.stat().st_size

        if obj.get("sha256") != actual_sha:
            print(f"SHA_MISMATCH:{i}:{obj.get('sha256')}!={actual_sha}", file=sys.stderr)
            ok = False
        if obj.get("size_bytes") != actual_size:
            print(f"SIZE_MISMATCH:{i}:{obj.get('size_bytes')}!={actual_size}", file=sys.stderr)
            ok = False

        if proof_data.get("sha256") != actual_sha:
            print(f"PROOF_SHA:{i}:{proof_data.get('sha256')}!={actual_sha}", file=sys.stderr)
            ok = False
        proof_size_val = proof_data.get("size_bytes")
        if proof_size_val is None or int(proof_size_val) != actual_size:
            print(f"PROOF_SIZE:{i}:{proof_size_val}!={actual_size}", file=sys.stderr)
            ok = False

    if len(self_records) != 1:
        print(f"SELF_RECORD_COUNT:{len(self_records)}", file=sys.stderr)
        ok = False

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
