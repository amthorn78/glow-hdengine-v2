"""HDE-EPIC044 WU-PR-08 acceptance item 3: every environment read under adapter/ and
engine/ is classified by config/env_key_table_v1.json.

A pure-AST scan: nothing scanned is imported. Read forms (F1 to F3) and key
resolution (R1 to R4) are those of the WU-PR-08 plan §6.6:

* F1 ``os.environ.get/setdefault(K)``, ``os.environ[K]`` (load), ``K in os.environ``,
  ``os.getenv(K)``, and the same through ``environ`` / ``getenv`` imported from os;
* F2 ``m.get(K)``, ``m[K]``, ``K in m`` where ``m`` is a parameter named ``env``,
  ``environ`` or ``environment``, or a name bound in the same scope to an expression
  that contains an environment reference;
* F3 any other use of an environment reference (passing it on, iterating it) and any
  iteration of such a mapping, resolved where the expression compares names with a
  resolvable key, where it is passed to a scanned function's mapping parameter, or by
  a declaration below. Stores and ``pop`` are writes, not reads;
* R1 string literal; R2 module-level string (or string-sequence) constant, also
  imported from a scanned module; R3 loop or comprehension variable over a literal
  or constant string sequence; R4 a helper whose parameter is the key of a read,
  resolved at its call sites.

A read whose key cannot be resolved fails with its file and line. Limit: a
declaration's keys are reviewed in code review, not derived.
"""

from __future__ import annotations

import ast
import json
from dataclasses import dataclass
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCAN_ROOTS = ("adapter", "engine")
MAPPING_PARAMS = frozenset({"env", "environ", "environment"})
KEYED_METHODS = frozenset({"get", "setdefault"})
WHOLE_METHODS = frozenset({"items", "keys", "values", "copy"})

# Sites no general rule resolves: (path, enclosing function) -> the keys it reads.
# Each declaration must still match an unresolved site in that function, so none goes
# stale; its keys must be classified like any other read.
_RUNTIME_KEYS = (
    "ALLOW_NETWORK", "APP_ENV", "DATABASE_URL", "GEO_API_KEY", "HDAPI_BASE_URL", "HD_API_BASE_URL",
    "HD_API_KEY", "LANG", "LC_ALL", "PORT", "SAFE_MODE", "TZ",
)
DECLARED_READ_SITES: dict[tuple[str, str], dict[str, object]] = {
    ("adapter/env_guard.py", "check_process_environment"): {
        "keys": _RUNTIME_KEYS,
        "reason": "the allow-list itself: reads exactly the table's runtime keys and iterates only key names",
    },
    ("adapter/logging_filter.py", "redact_text"): {
        "keys": ("DATABASE_URL", "GEO_API_KEY", "HDAPI_BASE_URL", "HD_API_BASE_URL", "HD_API_KEY"),
        "reason": "boundary redaction: reads the values of the keys the table marks redact",
    },
    ("engine/db/adapter.py", "_environment_key_names"): {
        "keys": ("DB_ALLOW_BRIDGE_IN_PROD", "DB_BRIDGE_URL", "DB_FORCE_BRIDGE"),
        "reason": "returns the key names; its only caller filters them by RETIRED_DB_TRANSPORT_KEYS",
    },
    ("engine/bodygraph/ingest.py", "_client_config_env"): {
        "keys": (),
        "reason": "iterates the caller's override mapping, not the process environment; reads no key",
    },
    ("engine/bodygraph/vendor_client.py", "from_env"): {
        "keys": ("ALLOW_NETWORK", "SAFE_MODE"),
        "reason": "copies the mapping into _rails_state_from_env, which reads SAFE_MODE and ALLOW_NETWORK",
    },
    ("engine/bodygraph/resolver.py", "_vendor_config_env"): {
        "keys": (),
        "reason": "iterates the caller's override mapping, not the process environment; reads no key",
    },
}


@dataclass(frozen=True)
class Read:
    path: str
    line: int
    form: str
    name: str


@dataclass(frozen=True)
class Failure:
    code: str
    path: str
    line: int
    detail: str

    def __str__(self) -> str:
        return f"{self.code}:{self.detail}:{self.path}:{self.line}"


@dataclass
class _Module:
    path: str
    name: str
    tree: ast.Module
    constants: dict[str, tuple[str, ...]]
    imports: dict[str, tuple[str, str]]
    os_aliases: set[str]


def _string_sequence(node: ast.AST) -> tuple[str, ...] | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return (node.value,)
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        if all(isinstance(e, ast.Constant) and isinstance(e.value, str) for e in node.elts):
            return tuple(e.value for e in node.elts)
    if isinstance(node, ast.Dict):
        if node.keys and all(isinstance(k, ast.Constant) and isinstance(k.value, str) for k in node.keys):
            return tuple(k.value for k in node.keys)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in {"frozenset", "tuple", "set"}:
        if len(node.args) == 1:
            return _string_sequence(node.args[0])
    return None


def _load_modules(root: Path, roots=SCAN_ROOTS) -> dict[str, _Module]:
    modules: dict[str, _Module] = {}
    for top in roots:
        for path in sorted((root / top).rglob("*.py")):
            rel = path.relative_to(root).as_posix()
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
            dotted = rel[:-3].replace("/", ".").removesuffix(".__init__")
            constants: dict[str, tuple[str, ...]] = {}
            imports: dict[str, tuple[str, str]] = {}
            os_aliases: set[str] = set()
            for node in tree.body:
                targets: list[ast.AST] = []
                value = None
                if isinstance(node, ast.Assign):
                    targets, value = node.targets, node.value
                elif isinstance(node, ast.AnnAssign) and node.value is not None:
                    targets, value = [node.target], node.value
                for target in targets:
                    seq = _string_sequence(value) if value is not None else None
                    if isinstance(target, ast.Name) and seq is not None:
                        constants[target.id] = seq
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module:
                    for alias in node.names:
                        imports[alias.asname or alias.name] = (node.module, alias.name)
                        if node.module == "os" and alias.name in {"environ", "getenv"}:
                            os_aliases.add(alias.asname or alias.name)
            modules[dotted] = _Module(rel, dotted, tree, constants, imports, os_aliases)
    return modules


class _Scanner:
    def __init__(self, modules: dict[str, _Module], declared=DECLARED_READ_SITES) -> None:
        self.modules = modules
        self.declared = declared
        self.reads: list[Read] = []
        self.failures: list[Failure] = []
        self.declared_hits: set[tuple[str, str]] = set()
        self.helpers: list[tuple[_Module, str, str, int]] = []  # module, function, param, index
        self.functions: dict[str, dict[str, ast.FunctionDef]] = {
            name: {n.name: n for n in ast.walk(m.tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
            for name, m in modules.items()
        }

    # -- references -----------------------------------------------------------
    def _is_env_ref(self, module: _Module, node: ast.AST) -> bool:
        if isinstance(node, ast.Attribute) and node.attr == "environ" and isinstance(node.value, ast.Name) and node.value.id == "os":
            return True
        return isinstance(node, ast.Name) and node.id in module.os_aliases and node.id != "getenv"

    def _contains_env_ref(self, module: _Module, node: ast.AST) -> bool:
        return any(self._is_env_ref(module, sub) for sub in ast.walk(node))

    def _is_getenv(self, module: _Module, func: ast.AST) -> bool:
        if isinstance(func, ast.Attribute) and func.attr == "getenv" and isinstance(func.value, ast.Name) and func.value.id == "os":
            return True
        return isinstance(func, ast.Name) and func.id == "getenv" and "getenv" in module.os_aliases

    # -- key resolution -------------------------------------------------------
    def _constant(self, module: _Module, name: str, seen=frozenset()) -> tuple[str, ...] | None:
        if name in module.constants:
            return module.constants[name]
        if name in module.imports and module.name not in seen:
            source, original = module.imports[name]
            target = self.modules.get(source)
            if target is not None:
                return self._constant(target, original, seen | {module.name})
        return None

    def _loop_values(self, module: _Module, scope: ast.AST, name: str) -> tuple[str, ...] | None:
        values: list[str] = []
        found = False
        for node in ast.walk(scope):
            pairs = []
            if isinstance(node, (ast.For, ast.AsyncFor)):
                pairs = [(node.target, node.iter)]
            elif isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
                pairs = [(gen.target, gen.iter) for gen in node.generators]
            for target, iterable in pairs:
                if isinstance(target, ast.Tuple) and target.elts and isinstance(target.elts[0], ast.Name):
                    # ``for key, value in CONSTANT.items()``: the key is the first element.
                    if target.elts[0].id != name:
                        continue
                    if not (
                        isinstance(iterable, ast.Call)
                        and isinstance(iterable.func, ast.Attribute)
                        and iterable.func.attr == "items"
                        and isinstance(iterable.func.value, ast.Name)
                    ):
                        return None
                    target, iterable = target.elts[0], iterable.func.value
                if isinstance(target, ast.Name) and target.id == name:
                    found = True
                    seq = _string_sequence(iterable)
                    if seq is None and isinstance(iterable, ast.Name):
                        seq = self._constant(module, iterable.id)
                    if seq is None:
                        return None
                    values.extend(seq)
        return tuple(values) if found else None

    def _resolve(self, module: _Module, scope: ast.AST, key: ast.AST | None) -> tuple[str, ...] | tuple[str, str] | None:
        if key is None:
            return None
        if isinstance(key, ast.Constant) and isinstance(key.value, str):
            return (key.value,)
        if isinstance(key, ast.Name):
            looped = self._loop_values(module, scope, key.id)
            if looped is not None:
                return looped
            if isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)):
                params = [a.arg for a in scope.args.posonlyargs + scope.args.args + scope.args.kwonlyargs]
                if key.id in params:
                    return ("__helper__", key.id)
            constant = self._constant(module, key.id)
            if constant is not None and len(constant) == 1:
                return constant
        return None

    # -- scanning -------------------------------------------------------------
    def _scopes(self, module: _Module):
        yield module.tree, "<module>"
        for node in ast.walk(module.tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                yield node, node.name

    def _own_nodes(self, scope: ast.AST):
        """Nodes of ``scope`` without descending into nested function definitions."""
        stack = list(ast.iter_child_nodes(scope))
        while stack:
            node = stack.pop()
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                continue
            yield node
            stack.extend(ast.iter_child_nodes(node))

    def _aliases(self, module: _Module, scope: ast.AST) -> set[str]:
        names: set[str] = set()
        if isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)):
            names |= {a.arg for a in scope.args.posonlyargs + scope.args.args + scope.args.kwonlyargs if a.arg in MAPPING_PARAMS}
        for node in self._own_nodes(scope):
            if isinstance(node, ast.Assign) and self._contains_env_ref(module, node.value):
                names |= {t.id for t in node.targets if isinstance(t, ast.Name)}
            if isinstance(node, ast.AnnAssign) and node.value is not None and self._contains_env_ref(module, node.value):
                if isinstance(node.target, ast.Name):
                    names.add(node.target.id)
        return names

    def _unresolved(self, module: _Module, scope_name: str, line: int, form: str) -> None:
        site = (module.path, scope_name)
        if site in self.declared:
            self.declared_hits.add(site)
            for key in self.declared[site]["keys"]:
                self.reads.append(Read(module.path, line, "declared", key))
            return
        self.failures.append(Failure("ENV_READ_UNRESOLVED", module.path, line, form))

    def _record(self, module: _Module, scope: ast.AST, scope_name: str, node: ast.AST, form: str, key: ast.AST | None) -> None:
        resolved = self._resolve(module, scope, key)
        if resolved is None:
            self._unresolved(module, scope_name, node.lineno, form)
            return
        if resolved and resolved[0] == "__helper__":
            params = [a.arg for a in scope.args.posonlyargs + scope.args.args]
            self.helpers.append((module, scope_name, resolved[1], params.index(resolved[1]) if resolved[1] in params else -1))
            return
        for name in resolved:
            self.reads.append(Read(module.path, node.lineno, form, name))

    def scan(self) -> "_Scanner":
        for module in self.modules.values():
            for scope, scope_name in self._scopes(module):
                aliases = self._aliases(module, scope)
                consumed: set[int] = set()
                for node in self._own_nodes(scope):
                    def is_mapping(value: ast.AST) -> bool:
                        return self._is_env_ref(module, value) or (isinstance(value, ast.Name) and value.id in aliases)

                    if isinstance(node, ast.Call):
                        func = node.func
                        if self._is_getenv(module, func):
                            self._record(module, scope, scope_name, node, "getenv", node.args[0] if node.args else None)
                        elif isinstance(func, ast.Attribute) and func.attr in KEYED_METHODS and is_mapping(func.value):
                            consumed.add(id(func.value))
                            self._record(module, scope, scope_name, node, f"mapping.{func.attr}", node.args[0] if node.args else None)
                    elif isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Load) and is_mapping(node.value):
                        consumed.add(id(node.value))
                        self._record(module, scope, scope_name, node, "mapping[]", node.slice)
                    elif isinstance(node, ast.Compare) and any(isinstance(op, (ast.In, ast.NotIn)) for op in node.ops):
                        for comparator in node.comparators:
                            if is_mapping(comparator):
                                consumed.add(id(comparator))
                                self._record(module, scope, scope_name, node, "in-mapping", node.left)
                self._whole_environment_sites(module, scope, scope_name, aliases, consumed)
        self._resolve_helpers()
        return self

    def _whole_environment_sites(self, module, scope, scope_name, aliases, consumed) -> None:
        parents: dict[int, ast.AST] = {}
        for node in self._own_nodes(scope):
            for child in ast.iter_child_nodes(node):
                parents[id(child)] = node
        for node in self._own_nodes(scope):
            if not self._is_env_ref(module, node) or id(node) in consumed:
                continue
            parent = parents.get(id(node))
            # Bound to an alias in this scope: the alias's keyed reads are scanned.
            chain = node
            while parent is not None and isinstance(parent, (ast.IfExp, ast.BoolOp, ast.Call, ast.Attribute)) and not (
                isinstance(parent, ast.Call) and self._callee_mapping_param(module, parent, chain)
            ):
                if isinstance(parent, ast.Call) and not (isinstance(parent.func, ast.Name) and parent.func.id in {"dict", "ChainMap"}):
                    if not (isinstance(parent.func, ast.Attribute) and parent.func.attr == "items"):
                        break
                chain, parent = parent, parents.get(id(parent))
            if isinstance(parent, (ast.Assign, ast.AnnAssign)):
                targets = parent.targets if isinstance(parent, ast.Assign) else [parent.target]
                if any(isinstance(t, ast.Name) and t.id in aliases for t in targets):
                    continue
            if isinstance(parent, ast.Call) and self._callee_mapping_param(module, parent, chain):
                continue
            if self._inline_comparison(module, scope, node, parents):
                continue
            self._unresolved(module, scope_name, node.lineno, "whole-environment")
        # Iterating a mapping alias or parameter reads every key name it holds.
        for node in self._own_nodes(scope):
            iterated = None
            if isinstance(node, (ast.For, ast.AsyncFor)):
                iterated = node.iter
            elif isinstance(node, ast.comprehension):
                iterated = node.iter
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "iter" and node.args:
                iterated = node.args[0]
            if isinstance(iterated, ast.Call) and isinstance(iterated.func, ast.Attribute) and iterated.func.attr in WHOLE_METHODS:
                iterated = iterated.func.value
            if isinstance(iterated, ast.Name) and iterated.id in aliases:
                if isinstance(node, ast.comprehension) and self._inline_comparison(module, scope, iterated, parents):
                    continue
                self._unresolved(module, scope_name, getattr(node, "lineno", iterated.lineno), "whole-mapping-iteration")

    def _callee_mapping_param(self, module: _Module, call: ast.Call, arg: ast.AST) -> bool:
        if not isinstance(call.func, ast.Name):
            return False
        target_module, name = module, call.func.id
        if name in module.imports:
            source, original = module.imports[name]
            if source in self.modules:
                target_module, name = self.modules[source], original
        definition = self.functions.get(target_module.name, {}).get(name)
        if definition is None:
            return False
        params = [a.arg for a in definition.args.posonlyargs + definition.args.args]
        for index, value in enumerate(call.args):
            if value is arg and index < len(params) and params[index] in MAPPING_PARAMS:
                return True
        return any(kw.value is arg and kw.arg in MAPPING_PARAMS for kw in call.keywords)

    def _inline_comparison(self, module, scope, env_node, parents) -> bool:
        """``any(name == K for name in os.environ)`` with K resolvable."""
        parent = parents.get(id(env_node))
        if not isinstance(parent, ast.comprehension) or not isinstance(parent.target, ast.Name):
            return False
        holder = parents.get(id(parent))
        if not isinstance(holder, (ast.GeneratorExp, ast.ListComp, ast.SetComp)):
            return False
        names = []
        for node in ast.walk(holder.elt):
            if isinstance(node, ast.Compare) and isinstance(node.left, ast.Name) and node.left.id == parent.target.id:
                for comparator in node.comparators:
                    resolved = self._resolve(module, scope, comparator)
                    if resolved is None or resolved[0] == "__helper__":
                        return False
                    names.extend(resolved)
        if not names:
            return False
        for name in names:
            self.reads.append(Read(module.path, env_node.lineno, "inline-comparison", name))
        return True

    def _resolve_helpers(self) -> None:
        for module, function, param, index in self.helpers:
            calls = 0
            for caller in self.modules.values():
                local = function if caller is module else next(
                    (alias for alias, (src, orig) in caller.imports.items() if src == module.name and orig == function), None
                )
                if local is None:
                    continue
                for scope, _ in self._scopes(caller):
                    for node in self._own_nodes(scope):
                        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == local:
                            calls += 1
                            arg = node.args[index] if 0 <= index < len(node.args) else next(
                                (kw.value for kw in node.keywords if kw.arg == param), None
                            )
                            resolved = self._resolve(caller, scope, arg)
                            if resolved is None or resolved[0] == "__helper__":
                                self.failures.append(Failure("ENV_READ_UNRESOLVED", caller.path, node.lineno, f"helper:{function}"))
                                continue
                            for name in resolved:
                                self.reads.append(Read(caller.path, node.lineno, f"helper:{function}", name))
            if calls == 0:
                self.failures.append(Failure("ENV_READ_UNRESOLVED", module.path, 0, f"helper-without-calls:{function}"))


def classify(reads, table) -> list[Failure]:
    failures = []
    runtime = set(table["runtime_keys"])
    refused = {row["name"] for row in table["refused_code_read_keys"]}
    exact = set(table["platform_keys"]["exact"]) | set(table["platform_keys"]["server_set"])
    prefixes = tuple(table["platform_keys"]["prefixes"])
    for read in reads:
        if read.name in exact or read.name.startswith(prefixes):
            failures.append(Failure("ENV_READ_PLATFORM_KEY", read.path, read.line, read.name))
        elif read.name not in runtime and read.name not in refused:
            failures.append(Failure("ENV_READ_UNCLASSIFIED", read.path, read.line, read.name))
    return failures


def run_scan(root: Path, table: dict, roots=SCAN_ROOTS, declared=DECLARED_READ_SITES):
    scanner = _Scanner(_load_modules(root, roots), declared).scan()
    return scanner, scanner.failures + classify(scanner.reads, table)


def _table() -> dict:
    return json.loads((ROOT / "config/env_key_table_v1.json").read_text(encoding="utf-8"))


# --- the real tree -----------------------------------------------------------------


def test_every_environment_read_under_adapter_and_engine_is_classified() -> None:
    scanner, failures = run_scan(ROOT, _table())
    assert [str(f) for f in failures] == []
    assert len(scanner.reads) > 0


def test_refused_list_equals_the_code_read_names_outside_the_runtime_class() -> None:
    table = _table()
    scanner, _ = run_scan(ROOT, table)
    read_names = {read.name for read in scanner.reads}
    refused = [row["name"] for row in table["refused_code_read_keys"]]
    assert set(refused) == read_names - set(table["runtime_keys"])


def test_every_declaration_still_matches_a_whole_environment_site() -> None:
    scanner, _ = run_scan(ROOT, _table())
    assert scanner.declared_hits == set(DECLARED_READ_SITES)


# --- non-vacuity on planted trees ---------------------------------------------------


def _plant(tmp_path: Path, source: str, extra: dict[str, str] | None = None) -> Path:
    (tmp_path / "adapter").mkdir()
    (tmp_path / "adapter" / "planted.py").write_text(source, encoding="utf-8")
    for rel, text in (extra or {}).items():
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return tmp_path


def _codes(root: Path) -> list[str]:
    _, failures = run_scan(root, _table(), roots=("adapter",), declared={})
    return sorted(f"{f.code}:{f.detail}" for f in failures)


def test_planted_unclassified_read_fails(tmp_path) -> None:
    root = _plant(tmp_path, 'import os\nVALUE = os.environ.get("HDE_PLANTED_UNCLASSIFIED")\n')
    assert _codes(root) == ["ENV_READ_UNCLASSIFIED:HDE_PLANTED_UNCLASSIFIED"]


def test_planted_unresolvable_read_fails_with_file_and_line(tmp_path) -> None:
    root = _plant(tmp_path, "import os\n\ndef compute():\n    return 'X'\n\nVALUE = os.getenv(compute())\n")
    _, failures = run_scan(root, _table(), roots=("adapter",), declared={})
    assert [str(f) for f in failures] == ["ENV_READ_UNRESOLVED:getenv:adapter/planted.py:6"]


def test_planted_platform_read_fails(tmp_path) -> None:
    root = _plant(
        tmp_path,
        'import os\nA = os.getenv("HOSTNAME")\nB = os.environ["RAILWAY_ANYTHING"]\nC = os.getenv("SERVER_SOFTWARE")\n',
    )
    assert _codes(root) == [
        "ENV_READ_PLATFORM_KEY:HOSTNAME",
        "ENV_READ_PLATFORM_KEY:RAILWAY_ANYTHING",
        "ENV_READ_PLATFORM_KEY:SERVER_SOFTWARE",
    ]


def test_undeclared_whole_environment_iteration_fails(tmp_path) -> None:
    root = _plant(tmp_path, "import os\n\ndef names():\n    return [n for n in os.environ]\n")
    assert _codes(root) == ["ENV_READ_UNRESOLVED:whole-environment"]


def test_resolution_forms_resolve(tmp_path) -> None:
    source = (
        "import os\n"
        "from adapter.consts import IMPORTED\n"
        "KEY = 'SAFE_MODE'\n"
        "NAMES = ('LC_ALL', 'LANG')\n"
        "A = os.environ.get(KEY)\n"
        "B = os.getenv(IMPORTED)\n"
        "C = {n: os.environ.get(n) for n in NAMES}\n"
        "def helper(key):\n"
        "    return os.getenv(key)\n"
        "D = helper('TZ')\n"
        "def reader(env):\n"
        "    return env.get('APP_ENV'), 'PORT' in env\n"
        "E = reader(os.environ)\n"
        "def aliased(env=None):\n"
        "    source = env if env is not None else os.environ\n"
        "    return source['DATABASE_URL']\n"
        "F = any(name == 'GEO_API_KEY' for name in os.environ)\n"
    )
    root = _plant(tmp_path, source, {"adapter/consts.py": "IMPORTED = 'ALLOW_NETWORK'\n"})
    scanner, failures = run_scan(root, _table(), roots=("adapter",), declared={})
    assert failures == []
    assert {r.name for r in scanner.reads} == {
        "SAFE_MODE", "ALLOW_NETWORK", "LC_ALL", "LANG", "TZ", "APP_ENV", "PORT", "DATABASE_URL", "GEO_API_KEY",
    }


@pytest.mark.parametrize("call", ["helper(compute())", "helper(VALUE_FROM_NOWHERE)"])
def test_helper_with_an_unresolvable_argument_fails(tmp_path, call) -> None:
    source = f"import os\n\ndef compute():\n    return 'X'\n\ndef helper(key):\n    return os.getenv(key)\n\nX = {call}\n"
    root = _plant(tmp_path, source)
    assert _codes(root) == ["ENV_READ_UNRESOLVED:helper:helper"]
