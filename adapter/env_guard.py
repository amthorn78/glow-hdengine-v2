#!/usr/bin/env python3
from __future__ import annotations

from typing import Mapping, Optional, Dict, List, Any
import os

class EnvGuardError(Exception):
    def __init__(self, code: str, message: str, details: Dict[str, Any]):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details
    def __str__(self) -> str:
        return self.message

# --- Constants (no env reads at import) ---
_PROD_ALIASES = {"prod", "production", "live"}
_FORBIDDEN_IN_PROD = (
    "ENGINE_SECRETS_DIR",
    "ENGINE_PROVIDER",
    "KEEP_REAL_SECRETS",
    "FEATURE_TOGGLES",
    "PRESET_OVERRIDE",
    "COPY_OVERRIDE",
    "HD_ADMIN",
)

def _norm(s: Optional[str]) -> str:
    return (s or "").strip().lower()

def _compute_env_mode(env: Mapping[str, str]) -> str:
    """
    APP_ENV precedence:
      - If APP_ENV is non-empty -> decide solely from APP_ENV.
      - Else fallback to ENGINE_ENV.
      - If neither set -> dev.
    Normalize to:
      - 'prod' if in aliases
      - otherwise the lowercased value (e.g., 'dev', 'staging', etc.)
    """
    app = env.get("APP_ENV")
    if app is not None and app.strip() != "":
        v = _norm(app)
        return "prod" if v in _PROD_ALIASES else v

    eng = env.get("ENGINE_ENV")
    if eng is not None and eng.strip() != "":
        v = _norm(eng)
        return "prod" if v in _PROD_ALIASES else v

    return "dev"

def validate_or_fail(environ: Optional[Mapping[str, str]] = None) -> None:
    """
    Pure, silent guard. Reads env ONLY when called.
    In 'prod' mode, forbids any of the known override keys when value is present after .strip().
    Canonical SAFE_MODE/ALLOW_NETWORK rails remain valid production configuration.
    Returns None if allowed; raises EnvGuardError otherwise.
    """
    env = os.environ if environ is None else environ
    mode = _compute_env_mode(env)
    if mode == "prod":
        offending: List[str] = []
        for key in _FORBIDDEN_IN_PROD:
            val = env.get(key)
            # 'present' means non-empty after .strip(); '0'/'false' count as present
            if val is not None and val.strip() != "":
                offending.append(key)
        if offending:
            offending.sort()
            raise EnvGuardError(
                code="CANON_TOGGLES_OVERRIDE_IN_PROD",
                message="forbidden config present in prod; remove overrides or use non-prod",
                details={"env_mode": "prod", "forbidden_keys": offending},
            )
    return None


# --- hotfix: accept Flask app or any object; coerce to Mapping before core ---
from collections.abc import Mapping as _Mapping

def _as_mapping(obj):
    if obj is None:
        import os as _os
        return _os.environ
    if isinstance(obj, _Mapping):
        return obj
    cfg = getattr(obj, "config", None)
    if isinstance(cfg, _Mapping):
        return cfg
    env = getattr(obj, "environ", None)
    if isinstance(env, _Mapping):
        return env
    import os as _os
    return _os.environ

try:
    _orig_validate_or_fail  # type: ignore[name-defined]
except Exception:
    _orig_validate_or_fail = validate_or_fail  # type: ignore[misc]

def validate_or_fail(environ=None):  # wrapper keeps API but coerces to Mapping
    env = _as_mapping(environ)
    return _orig_validate_or_fail(env)
# --- end hotfix ---


# --- HDE-EPIC044 WU-PR-08: the environment allow-list -------------------------------
# HDE Mechanics Guide §32.2 and §32.6; Implementation Audit EC-07. One tracked table
# (config/env_key_table_v1.json) holds three classes of key: runtime keys the service
# may read; platform keys, admitted and never read; and everything else, refused in a
# deployed mode. The table is read on first use, never at import, so importing this
# module stays free of I/O. _compute_env_mode, EnvGuardError and validate_or_fail
# above are unchanged: release members import them.

import json as _json
import re as _re
from dataclasses import dataclass as _dataclass
from pathlib import Path as _Path

ENV_KEY_TABLE_PATH = _Path(__file__).resolve().parents[1] / "config" / "env_key_table_v1.json"
ENV_KEY_TABLE_SCHEMA = "env_key_table.v1"
ENV_ALLOW_LIST_REFUSED = "ENV_ALLOW_LIST_REFUSED"
ENV_KEY_TABLE_INVALID = "ENV_KEY_TABLE_INVALID"

_TABLE_FIELDS = frozenset(
    {
        "capture",
        "expected_posture",
        "non_deployed_modes",
        "platform_keys",
        "refused_code_read_keys",
        "runtime_keys",
        "schema_version",
    }
)
_RUNTIME_DOMAINS = frozenset({"base_url", "mode", "opaque", "pin", "port", "rail"})
_KEY_NAME = _re.compile(r"^[A-Z_][A-Z0-9_]*$")
# HDE-EPIC044 WU-REM-01: the closed set of lowercase names the platform supplies at
# start, admitted in platform_keys.exact only and never read. Provenance:
# audit/ops/hde-epic044/wu-ops-02/v1/deployment.json (engine git blob
# 46ec851854cc952f335b5708be5e45a5de3f0b49), startup_refusal.unknown_keys.
_PLATFORM_LOWERCASE_NAMES = frozenset({"container"})
_RAIL_VALUES = ("0", "1")


@_dataclass(frozen=True)
class RuntimeKey:
    name: str
    domain: str
    redact: bool
    value: Optional[str]


@_dataclass(frozen=True)
class EnvKeyTable:
    runtime: Dict[str, RuntimeKey]
    platform_exact: frozenset
    platform_server_set: frozenset
    platform_prefixes: tuple
    refused_code_read: frozenset
    non_deployed_modes: frozenset
    expected_posture: Dict[str, Dict[str, Optional[str]]]
    capture: Dict[str, str]

    @property
    def redact_keys(self) -> tuple:
        return tuple(sorted(name for name, key in self.runtime.items() if key.redact))

    def is_admitted(self, name: str) -> bool:
        """Whether a deployed process may hold ``name``: a runtime or a platform key."""
        if name in self.runtime or name in self.platform_exact or name in self.platform_server_set:
            return True
        return any(name.startswith(prefix) for prefix in self.platform_prefixes)


def _table_invalid(field: str) -> EnvGuardError:
    return EnvGuardError(
        code=ENV_KEY_TABLE_INVALID,
        message=f"environment key table invalid: {field}",
        details={"field": field},
    )


def _sorted_unique_names(value: Any, field: str) -> List[str]:
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise _table_invalid(field)
    if value != sorted(set(value)):
        raise _table_invalid(field)
    return value


def parse_env_key_table(payload: Any) -> EnvKeyTable:
    """Validate the table's closed shape; a failure is ``ENV_KEY_TABLE_INVALID``."""
    if not isinstance(payload, dict) or set(payload) != _TABLE_FIELDS:
        raise _table_invalid("top_level_fields")
    if payload["schema_version"] != ENV_KEY_TABLE_SCHEMA:
        raise _table_invalid("schema_version")

    raw_runtime = payload["runtime_keys"]
    if not isinstance(raw_runtime, dict) or not raw_runtime:
        raise _table_invalid("runtime_keys")
    runtime: Dict[str, RuntimeKey] = {}
    for name, spec in raw_runtime.items():
        field = f"runtime_keys.{name}"
        if not _KEY_NAME.match(name) or not isinstance(spec, dict):
            raise _table_invalid(field)
        domain = spec.get("domain")
        expected = {"domain", "redact", "value"} if domain == "pin" else {"domain", "redact"}
        if set(spec) != expected or domain not in _RUNTIME_DOMAINS or not isinstance(spec["redact"], bool):
            raise _table_invalid(field)
        value = spec.get("value")
        if domain == "pin" and (not isinstance(value, str) or not value):
            raise _table_invalid(field)
        runtime[name] = RuntimeKey(name=name, domain=domain, redact=spec["redact"], value=value)
    if len([name for name, key in runtime.items() if key.domain == "base_url"]) not in (0, 2):
        raise _table_invalid("runtime_keys.base_url")

    platform = payload["platform_keys"]
    if not isinstance(platform, dict) or set(platform) != {"exact", "prefixes", "server_set", "server_set_source", "source"}:
        raise _table_invalid("platform_keys")
    exact = _sorted_unique_names(platform["exact"], "platform_keys.exact")
    prefixes = _sorted_unique_names(platform["prefixes"], "platform_keys.prefixes")
    # Names the image's own server sets in its process (exact names the image itself
    # sets, Audit EC-07), which a shell read of the platform cannot observe.
    server_set = _sorted_unique_names(platform["server_set"], "platform_keys.server_set")
    if not isinstance(platform["server_set_source"], str) or not platform["server_set_source"].strip():
        raise _table_invalid("platform_keys.server_set_source")
    source = platform["source"]
    if not isinstance(source, dict) or set(source) != {"blob", "path"} or not all(
        isinstance(source[key], str) and source[key] for key in ("blob", "path")
    ):
        raise _table_invalid("platform_keys.source")
    if (
        any(not _KEY_NAME.match(name) and name not in _PLATFORM_LOWERCASE_NAMES for name in exact)
        or any(not _KEY_NAME.match(name) for name in server_set)
    ) or any(
        not _re.match(r"^[A-Z][A-Z0-9]*_$", prefix) for prefix in prefixes
    ):
        raise _table_invalid("platform_keys.names")

    refused_rows = payload["refused_code_read_keys"]
    if not isinstance(refused_rows, list):
        raise _table_invalid("refused_code_read_keys")
    refused: List[str] = []
    for row in refused_rows:
        if (
            not isinstance(row, dict)
            or set(row) != {"name", "reason"}
            or not isinstance(row["name"], str)
            or not _KEY_NAME.match(row["name"])
            or not isinstance(row["reason"], str)
            or not row["reason"].strip()
        ):
            raise _table_invalid("refused_code_read_keys")
        refused.append(row["name"])
    if refused != sorted(set(refused)):
        raise _table_invalid("refused_code_read_keys.order")

    classes = [set(runtime), set(exact), set(server_set), set(refused)]
    if any(classes[i] & classes[j] for i in range(4) for j in range(i + 1, 4)):
        raise _table_invalid("classes_overlap")
    if any(name.startswith(prefix) for name in list(runtime) + refused + server_set for prefix in prefixes):
        raise _table_invalid("platform_prefix_overlap")

    modes = _sorted_unique_names(payload["non_deployed_modes"], "non_deployed_modes")
    if any(mode != mode.strip().lower() or not mode for mode in modes):
        raise _table_invalid("non_deployed_modes")

    posture = payload["expected_posture"]
    if not isinstance(posture, dict) or set(posture) != {"environments", "notes", "source"}:
        raise _table_invalid("expected_posture")
    environments = posture["environments"]
    if not isinstance(environments, dict) or not environments:
        raise _table_invalid("expected_posture.environments")
    for env_name, row in environments.items():
        if not isinstance(row, dict) or any(
            key not in runtime or not (value is None or isinstance(value, str)) for key, value in row.items()
        ):
            raise _table_invalid(f"expected_posture.environments.{env_name}")
    notes = posture["notes"]
    if not isinstance(notes, dict) or any(key not in environments for key in notes):
        raise _table_invalid("expected_posture.notes")

    capture = payload["capture"]
    capture_fields = {"compared_environment", "path", "port_binding", "port_binding_source"}
    if (
        not isinstance(capture, dict)
        or set(capture) != capture_fields
        or any(not isinstance(capture[key], str) or not capture[key] for key in capture_fields)
        or capture["compared_environment"] not in environments
    ):
        raise _table_invalid("capture")

    return EnvKeyTable(
        runtime=runtime,
        platform_exact=frozenset(exact),
        platform_server_set=frozenset(server_set),
        platform_prefixes=tuple(prefixes),
        refused_code_read=frozenset(refused),
        non_deployed_modes=frozenset(modes),
        expected_posture={name: dict(row) for name, row in environments.items()},
        capture=dict(capture),
    )


_LOADED_TABLE: Optional[EnvKeyTable] = None


def load_env_key_table() -> EnvKeyTable:
    """The tracked table, read and validated once per process on first use."""
    global _LOADED_TABLE
    if _LOADED_TABLE is None:
        try:
            payload = _json.loads(ENV_KEY_TABLE_PATH.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, ValueError) as exc:
            raise _table_invalid("unreadable") from exc
        _LOADED_TABLE = parse_env_key_table(payload)
    return _LOADED_TABLE


def is_deployed_mode(environ: Mapping[str, str]) -> bool:
    """A deployed mode is every mode _compute_env_mode returns outside the table's
    non-deployed modes (dev, test, local): prod/production/live, stage, staging and
    every unrecognized value. Unset APP_ENV and ENGINE_ENV give dev (not deployed)."""
    return _compute_env_mode(environ) not in load_env_key_table().non_deployed_modes


def _is_port_number(value: str) -> bool:
    return value.isascii() and value.isdigit() and 1 <= int(value) <= 65535


def check_process_environment(environ: Mapping[str, str]) -> None:
    """Refuse unknown or malformed configuration (HDE Mechanics Guide §32.2).

    In a deployed mode every key outside the runtime and platform classes is
    refused by name, whatever its value; both rails keys and the three pins are
    required with their exact values. Outside a deployed mode unknown keys are
    ignored and each runtime key that is set must still be well formed. The
    refusal names keys only, never a value. Success is silent.
    """
    table = load_env_key_table()
    deployed = is_deployed_mode(environ)
    unknown = sorted(name for name in environ if not table.is_admitted(name)) if deployed else []
    malformed: List[str] = []
    for name, key in table.runtime.items():
        present = name in environ
        value = environ.get(name) if present else None
        if key.domain == "rail":
            ok = value in _RAIL_VALUES if present else not deployed
        elif key.domain == "pin":
            ok = value == key.value if present else not deployed
        elif key.domain == "port":
            ok = (not present) or (isinstance(value, str) and _is_port_number(value))
        else:
            ok = True
        if not ok:
            malformed.append(name)
    base_urls = sorted(name for name, key in table.runtime.items() if key.domain == "base_url")
    if base_urls and all(name in environ for name in base_urls):
        if len({environ.get(name) for name in base_urls}) > 1:
            malformed.extend(base_urls)
    malformed = sorted(set(malformed))
    if unknown or malformed:
        posture = "deployed mode" if deployed else "non-deployed mode"
        raise EnvGuardError(
            code=ENV_ALLOW_LIST_REFUSED,
            message=(
                f"environment refused at start ({posture}): "
                f"unknown keys: {', '.join(unknown) or 'none'}; "
                f"malformed keys: {', '.join(malformed) or 'none'}"
            ),
            details={"deployed": deployed, "unknown_keys": unknown, "malformed_keys": malformed},
        )
    return None
# --- end HDE-EPIC044 WU-PR-08 ---
