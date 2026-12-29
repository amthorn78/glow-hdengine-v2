"""The S21 decision and its read-only replay. No code is loaded from a run.

The host driver uses the standard-library part only. Series checks requiring
the vocabulary and the harness run inside the image and in offline verification.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

from tools.bench import release_speed as speed

ROOT = Path(__file__).resolve().parents[2]
REPOSITORY = "ghcr.io/amthorn78/glow-hdengine-v2"
PREFIX = REPOSITORY + "@sha256:"
REFERENCE = re.compile(re.escape(PREFIX) + "[a-f0-9]{64}")
COMMIT = re.compile("[a-f0-9]{40}")
SHA = re.compile("[a-f0-9]{64}")
SLOW = PREFIX + "043707fbfa4ce5fa985f78be42a03d45115f3bdaa1fd45b760faf1e7b815b2c6"
STAGE_ONE = PREFIX + "18d0b6919bb83ef252556423a2ec8cd4be9ec346b30d97b69132eb4d329fae6c"
RUN_SCHEMA = "hde_release_check_run.v2"
REPORT_SCHEMA = "hde_release_check_report.v1"
TIMES_SCHEMA = "hde_release_times.v1"
PARTS = ("installed", "failure_codes", "limits", "speed")
EXIT = {"PASS": 0, "FAIL": 1, "NOT_JUDGED": 2}
RAILS = dict(LC_ALL="C", LANG="C", TZ="UTC", SAFE_MODE="1", ALLOW_NETWORK="0")
CHECK_PATHS = (".github/workflows/release-bench.yml", "tools/ci/release_bench.py",
               "tools/bench", "fixtures/charts", "ci/jobs/bench_math_transport.yml",
               "ci/jobs/slo_verify.yml", "ci/checks/run_rails_job_definitions.py")
HEADERS = ("reader_get_200", "reader_head_200", "reader_cond_304", "writer_no_store", "error_no_store")
EXPECTED = {"series": 10, "warm": 200000, "cold": 2000, "proofs": 2, "captures": 120}
PYTHON = "/opt/venv/bin/python"
DISPATCH = ("event", "purpose", "run_id", "run_attempt", "check_commit", "base_commit", "requested")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def canonical(value):
    return (json.dumps(value, separators=(",", ":"), sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n").encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def fingerprint(path):
    data = path.read_bytes()
    return {"sha256": digest(data), "size": len(data)}


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate_key")
    return obj


def read(path):
    data = path.read_bytes()
    obj = json.loads(data, object_pairs_hook=unique)
    require(canonical(obj) == data, "encoding")
    return obj


def same(actual, expected, reason):
    require(canonical(actual) == canonical(expected), reason)


def keys(obj, fields):
    require(isinstance(obj, dict) and set(obj) == set(fields.split()), "fields")


def purpose(candidate, baseline):
    if candidate == baseline:
        return "unchanged_control"
    if (candidate, baseline) == (SLOW, STAGE_ONE):
        return "slow_control"
    return "release"


def dispatch(binding):
    """What a run knew before its first pull, derived from the operator's independent binding."""
    base = binding["baseline"]["source_commit"] if binding["event"] == "pull_request" else None
    requested = {role: f"{REPOSITORY}:{base}" if base else binding[role]["image"] for role in speed.ROLES}
    return {**{key: binding[key] for key in DISPATCH[:5]}, "base_commit": base, "requested": requested}


def companions(release):
    return [f"parity_identity_{release}.log",
            *(f"transport_headers_{release}/{name}.headers.txt" for name in HEADERS)]


def series_dir(number, role):
    return f"round-{number:02}/{role}"


def bench_args(folder, identity):
    return ["run", "--profile", "default", "--temperature", "both",
            *(arg for unit in speed.UNITS for arg in ("--unit", unit)),
            "--code-image", identity["image"], "--code-commit", identity["source_commit"],
            "--out", f"/out/{folder}/bench_report.json", "--release-times"]


# These are the check's own failures, before a missing result is attributed
# to the measured program. Unknown refusals must never authorize a retry.
_CHECK = re.compile(
    r"BENCH_(?:WORKING_DIRECTORY_INVALID|ENV_PINS_MISMATCH|CODE_IMAGE_INVALID|"
    r"OUTPUT_WRITE_FAILED|OUTPUT_PATH_(?:INVALID|IN_REPOSITORY|EXISTS)|"
    r"HOST_FACT_UNAVAILABLE:(?:source_commit|os_version|cpu_model|mem_total_kib|logical_cpu_allocation|os_family)|"
    r"MANIFEST_INVALID:(?:duplicate_key|json|keys|schema_version|corpus_rule|fixtures|fixture_keys|"
    r"fixture_fields|fixture_path|order|not_canonical|unreadable)|MANIFEST_DIGEST_MISMATCH|"
    r"FIXTURE_DIGEST_MISMATCH:fixtures/charts/(?:alice|bob)\.json)"
)
_IMAGE = re.compile(
    r"BENCH_(?:RELEASE_LIMITS_FAILED|EXPECTATION_(?:RELEASE_MISMATCH|CORPUS_MISMATCH|INVALID:(?:duplicate_key|json|keys|"
    r"schema_version|release_id|fixture_manifest_sha256|category_order|pairs|pair_keys|compat_result_sha256|"
    r"reader_v1_sha256|compat_result|compat_result_categories|compat_result_row|pair_paths|unreadable))|"
    r"CHILD_(?:FAILED:(?:-?[0-9]+|None)|IDENTITY_MISMATCH|RECORD_INVALID)|REPLICA_BOUND_EXCEEDED|TIMEOUT|"
    r"(?:PREPARE|INVOCATION|PARITY)_ERROR:[a-zA-Z_][a-zA-Z0-9_]*|OUTCOME_FAIL:(?:" + "|".join(speed.UNITS) + r")|"
    r"CORRECTNESS_FAIL:(?:release_id|category_order|category_id|score|band|router_keys_only)|NETWORK_ATTEMPT|"
    r"NETWORK_REFUSED:socket\.(?:bind|connect|getaddrinfo|gethostbyaddr|gethostbyname|getnameinfo|sendmsg|sendto)|PARITY_(?:BOUND_EXCEEDED|FAILED:-?[0-9]+|IDENTITY_MISMATCH|"
    r"FAIL:(?:release_not_admitted|parity_bytes_identity|presenter_canonical_bytes)))"
)


def check_refusal(code):
    if _CHECK.fullmatch(code):
        return True
    # The check module is deliberately independent of the measured engine.
    # These are the only names first_missing can issue for the selected entries.
    field = code.removeprefix("BENCH_REPORT_FIELD_MISSING:")
    if code == field:
        return False
    if field in ("schema_version", "overall_result", "entries", "counters", "budget_statement",
                 "statements.corpus", "statements.provenance", "statements.slo", "parity.result",
                 "parity.network_guard.processes", "parity.network_guard.attempts", "transport.result",
                 "transport.snapshots", "outputs.parity_log", "outputs.transport_headers"):
        return True
    return bool(re.fullmatch(
        r"comparability\.(?:source\.(?:commit|tree)|release_id|fixture_manifest_sha256|python\.(?:implementation|version)|"
        r"dependency_lock_sha256|os\.(?:family|version|kernel)|architecture|cpu_model|logical_cpu_allocation\."
        r"(?:affinity|cgroup_cpu_max)|memory_allocation\.(?:mem_total_kib|cgroup_memory_max)|locale\.(?:LANG|LC_ALL|TZ)|"
        r"rails\.(?:SAFE_MODE|ALLOW_NETWORK|rails_state|child_environment|network_guard\.(?:kind|refused_events))|"
        r"database_fixture_posture|timer\.(?:unit|source|clock)|histogram_edges_ms)|"
        r"parity\.checks\.(?:ab_ba_byte_identity|canonical_serialization|cli_no_network|idempotence_preimage|"
        r"reader_cli_byte_identity|two_run_byte_identity)|transport\.checks\.(?:a7_capture|error_no_store|snapshot_headers_admitted)|"
        r"entries\[[0-7]\]\.(?:surface|kind|profile|profile_definition|cache_temperature|process_replica_count|"
        r"(?:measurement|warmup)_count\.(?:total|per_process)|concurrency|timeout_ms|workers|threads|result|"
        r"correctness\.(?:checks|result)|samples\.(?:expected|collected|timeouts|failed|missing|replaced|retries)|"
        r"network_guard\.(?:attempts|processes)|statistics\.(?:sample_count|percentiles\.p(?:50|95|99)\.(?:ns|ms)|"
        r"histogram_metric|counters|histogram\.(?:bucket_counts|cumulative_counts|overflow_count))|"
        r"budget\.(?:result|p(?:95|99)\.result))", field))


def bounded_code(code):
    if isinstance(code, str) and len(code) <= 166 and (_IMAGE.fullmatch(code) or check_refusal(code)):
        return code
    return "BENCH_UNKNOWN"


def failure_codes(report):
    """Bounded signals from the parent, emitted before the output directory is touched."""
    problems = [report["parity"]["failure"], *(e["correctness"]["failure"] for e in report["entries"])]
    codes = [bounded_code(problem["code"]) for problem in problems if problem]
    if any((e.get("budget") or {}).get("result") == "FAIL" for e in report["entries"]) or (
            not codes and report["overall_result"] == "FAIL"):
        codes.append("BENCH_RELEASE_LIMITS_FAILED")
    return codes


def confirmed_failure(step):
    """An observed candidate failure survives loss of later lifecycle or file evidence."""
    state = step["state"]
    if (step["role"] != "candidate" or step["kind"] == "mount" or not state
            or not state["started"] or state.get("status") != "exited" or state["running"]
            or state["kill"] in ("runner", "attach")):
        return None
    rc = state["exit_code"]
    if state["oom"] or state["timeout"]:
        return step["part"]
    if not rc or rc not in (step["attach"], step["wait"]):
        return None
    # A bench exit alone cannot distinguish usage, output errors and
    # check refusals from a candidate failure. S20 exit 2 is different.
    if step["kind"] == "bench" and rc in (1, 2, 5):
        if rc == 2 or not any(_IMAGE.fullmatch(code) for code in step["refusals"]):
            return None
    return step["part"]


def ending(step):
    """Return a failed part or an external reason. A successful step returns neither."""
    role, kind = step["role"], step["kind"]
    confirmed = confirmed_failure(step)
    if confirmed:
        return confirmed, None
    reason = step["external"]
    if reason:
        return None, reason
    state = step["state"]
    if state is not None:
        if not state["started"]:
            return None, "never_started"
        rc = state["exit_code"]
        if kind == "bench" and not state["timeout"] and not state["oom"]:
            codes = step["refusals"]
            if rc == 2:
                return None, "usage"
            if any(_IMAGE.fullmatch(code) for code in codes):
                return ("limits", None) if role == "candidate" else (None, "production")
            if any(not check_refusal(code) for code in codes):
                return None, "unattributed"
            if "BENCH_OUTPUT_WRITE_FAILED" in codes and len(codes) == 1:
                return None, "write"
            if codes:
                return None, "check"
        if state["timeout"] or state["oom"] or rc != 0:
            if role == "check" or kind == "mount":
                return None, "check"
            return (step["part"], None) if role == "candidate" else (None, "production")
    if step["fault"]:
        return (step["part"], None) if role == "candidate" else (None, "production" if role == "baseline" else "check")
    return None, None


def decide(steps, vote=None):
    failed = reason = None
    for step in steps:
        part, external = ending(step)
        failed = failed or part
        if not reason or external == "unattributed":
            reason = external or reason
    if failed:
        return "FAIL", failed, None
    if vote is not None and vote["failed"] and not any(ending(s)[1] for s in steps if s["kind"] != "interruption"):
        return "FAIL", "speed", None
    if reason or vote is None:
        return "NOT_JUDGED", None, reason or "incomplete"
    return "PASS", None, None


def answer_line(purpose_name, answer, part, reason):
    detail = part or reason
    return f"RELEASE_CHECK {purpose_name} {answer}" + (f":{detail}" if detail else "")


def positive(n):
    return type(n) is int and n > 0


def validate_descriptor(d):
    keys(d, "run_id run_attempt check_commit role round position")
    require(positive(d["run_id"]) and positive(d["run_attempt"]) and COMMIT.fullmatch(d["check_commit"])
            and positive(d["round"]) and positive(d["position"])
            and (d["round"], d["position"], d["role"]) in speed.ORDER, "descriptor")


def descriptor(context, slot):
    number, position, role = slot
    return dict(round=number, position=position, role=role,
                **{key: context[key] for key in ("check_commit", "run_id", "run_attempt")})


def write_times(folder, d, subject, release, written, results):
    validate_descriptor(d)
    entries = [dict(surface=item.unit, temperature=item.shape.temperature, profile=item.shape.profile,
                    processes=item.trace) for item in results]
    data = dict(schema_version=TIMES_SCHEMA, **d, **subject, release_id=release, entries=entries,
                report_sha256=digest(written) if written is not None else None)
    with (folder / "times.json").open("xb") as f:
        f.write(canonical(data))


def samples(entry, unit, temp):
    shape = speed.table.run_shape("default", temp)
    processes = entry["processes"]
    same(entry, dict(profile="default", surface=unit, temperature=temp, processes=processes), "entry")
    require(isinstance(processes, list) and len(processes) == shape.processes, "process_count")
    times = []
    for i, row in enumerate(processes):
        values = row["samples_ns"]
        same(row, dict(index=i, outcome="PASS", collected=shape.measured_per_process,
                       discarded=shape.warmup_per_process, samples_ns=values), "process")
        require(isinstance(values, list) and len(values) == shape.measured_per_process and
                all(type(t) is int and 0 <= t <= shape.timeout_ms * 1_000_000 for t in values), "samples")
        times.extend(values)
    return times


def validate_parity(folder, native, answers):
    from tools.bench import harness, parity, report

    release = answers.release_id
    digests = native["parity"]["digests"]
    require(set(digests) == {f"{pair.a}|{pair.b}" for pair in answers.pairs}, "pairs")
    for pair in answers.pairs:
        row = digests[f"{pair.a}|{pair.b}"]
        reader = pair.reader_v1_sha256
        idem = row["idempotence_hash_stored"]
        require(SHA.fullmatch(idem) and SHA.fullmatch(row["presenter_sha256"]), "digest")
        same(row, dict(cli_reader_v1_sha256=reader, reader_v1_sha256=reader, reader_v1_second_run_sha256=reader,
                       idempotence_hash_stored=idem, idempotence_hash_recomputed=idem,
                       presenter_sha256=row["presenter_sha256"]), "identity")
    require(len({canonical(row) for row in digests.values()}) == 1, "ab_ba")
    record = dict(digests=digests, checks=dict.fromkeys(parity.RUN_CHECKS, "PASS"),
                  transport_checks=dict.fromkeys(parity.TRANSPORT_CHECKS, "PASS"),
                  snapshots=dict.fromkeys(HEADERS), guard_attempts=0, bootstrap=dict(records=2, attempts=0),
                  cli_environment_keys=sorted([*harness.child_environment(), "HDE_BENCH_GUARD_RECORD",
                                               "PIP_NO_INDEX", "PYTHONPATH"]),
                  presenter_canonical=dict.fromkeys(digests, True))
    same(native["parity"], harness.parity_block(record), "parity")
    same(native["transport"], harness.transport_block(record), "transport")
    log, *headers = companions(release)
    require((folder / log).read_bytes() == report.render_parity_log(native), "parity_log")
    get, head, cond, writer, error = [(folder / name).read_bytes() for name in headers]
    validator = (f'etag: "{reader}"\ncache-control: private, max-age=0, must-revalidate\n'
                 'vary: Authorization, Accept-Encoding\n').encode()
    representation = rb"content-type: application/json; charset=utf-8\ncontent-length: [1-9][0-9]*\n"
    require(get == head and cond == validator and re.fullmatch(representation + re.escape(validator), get)
            and all(re.fullmatch(representation + b"cache-control: no-store\n", data)
                    for data in (writer, error)), "headers")
    return record


def rebuild_entry(unit, temp, times, record):
    from tools.bench import harness, surfaces

    cls = surfaces.unit_class(unit)
    shape = speed.table.run_shape("default", temp)
    result = harness.EntryResult(unit=unit, kind=cls.kind, check_name=cls.check_name, shape=shape,
                                 extra_checks=cls.extra_checks, completed=True, collected=len(times),
                                 processes=shape.processes, samples_ns=times)
    for check, field in (("parity_bytes_identity", "reader_v1_sha256"),
                         ("presenter_canonical_bytes", "presenter_sha256")):
        if check in cls.extra_checks:
            result.observations = {k: {row[field]} for k, row in record["digests"].items()}
    harness.apply_entry_checks(result, record)
    return harness.entry_report(result, parity_checks=record["checks"], transport_ok=True, no_io=True)


def comparable(facts, identity, corpus_hash):
    from tools.bench import compare, guard, harness

    result = {name: compare._get(facts, name) for name in compare.comparability_fields()}
    expected = dict(architecture=identity["machine"], os=dict(facts["os"], family="Linux"),
                    python=identity["python"], source=dict(tree="image", commit=identity["source_commit"]),
                    dependency_lock_sha256=identity["probe"]["lock_sha256"],
                    release_id=identity["probe"]["release_id"], fixture_manifest_sha256=corpus_hash,
                    database_fixture_posture="none", locale=dict(LANG="C", LC_ALL="C", TZ="UTC"),
                    rails=dict(SAFE_MODE="1", ALLOW_NETWORK="0", rails_state="closed",
                               network_guard=dict(kind=guard.GUARD_KIND, refused_events=sorted(guard.REFUSED_EVENTS)),
                               child_environment=harness.child_environment()),
                    histogram_edges_ms="0.25 0.5 1 2 5 10 20 50 100 200 300 500 750 1000 2000 5000".split(),
                    timer=dict(unit="ns", source="time.perf_counter_ns", clock="clock_gettime(CLOCK_MONOTONIC)"))
    same(facts, {**expected, **{k: facts[k] for k in ("cpu_model", "logical_cpu_allocation", "memory_allocation")}},
         "comparability")
    keys(facts["os"], "family version kernel")
    keys(facts["logical_cpu_allocation"], "affinity cgroup_cpu_max")
    keys(facts["memory_allocation"], "mem_total_kib cgroup_memory_max")
    for key, value in result.items():
        if key in ("logical_cpu_allocation.affinity", "memory_allocation.mem_total_kib"):
            require(positive(value), key)
        elif key not in ("rails.child_environment", "rails.network_guard.refused_events", "histogram_edges_ms"):
            require(isinstance(value, str) and value.strip(), key)
    return result


def utc(value):
    import datetime
    require(isinstance(value, str) and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value), "utc")
    return datetime.datetime.fromisoformat(value)


def subject(image):
    return {k: image[k] for k in ("image", "source_commit")}


def series(folder, d, identity, answers_path):
    """Reconstruct a v2 report from the raw boundaries and the image's pinned answers."""
    from tools.bench import corpus, expected, harness, report

    validate_descriptor(d)
    location = series_dir(d["round"], d["role"])
    image = subject(identity)
    corpus_data = corpus.load_manifest(ROOT)
    answers = expected.load(ROOT, answers_path)
    release = identity["probe"]["release_id"]
    expected.bind(answers, corpus_data, release)
    require(answers.sha256 == identity["expectations_sha256"] and len(set(answers.category_order)) == 10, "answers")
    source = folder / "bench_report.json"
    native = read(source)
    raw = read(folder / "times.json")
    require(report.first_missing(native) is None, "fields")
    same(raw, dict(schema_version=TIMES_SCHEMA, **d, **image, release_id=release, entries=raw["entries"],
                   report_sha256=digest(source.read_bytes())), "times")
    facts = comparable(native["comparability"], identity, corpus_data.sha256)
    record = validate_parity(folder, native, answers)
    entries, statistics = [], []
    for (unit, temp), item in zip(speed.KEYS, raw["entries"], strict=True):
        entry = rebuild_entry(unit, temp, samples(item, unit, temp), record)
        entries.append(entry)
        stats = entry["statistics"]
        statistics.append(dict(surface=unit, temperature=temp, statistics=stats,
                               limits=speed.limits(unit, stats["percentiles"]) if temp == "warm" else None))
    counters = harness.run_counters({}, "default")
    for counter, count in zip(counters, (2, 0, 4, 4, 1, 3), strict=True):
        counter["value"] = count
    rebuilt = report.build_report(native["comparability"], entries, parent_guard_attempts=0,
                                  command=["python", "-m", "tools.bench", *bench_args(location, image)],
                                  parity=native["parity"], transport=native["transport"], counters=counters,
                                  code_under_test=image)
    stamp = native["provenance"]["generated_at_utc"]
    utc(stamp)
    rebuilt["provenance"]["generated_at_utc"] = stamp
    same(native, rebuilt, "native_report")
    exceeded = any(v["failed"] for entry in statistics for v in (entry["limits"] or {}).values())
    require(native["overall_result"] == ("FAIL" if exceeded else "PASS"), "absolute")
    return dict(**d, **image, release_id=release, entries=statistics, comparability=facts,
                generated_at_utc=stamp, result=native["overall_result"], transport=native["transport"],
                files={f"{location}/{name}": fingerprint(folder / name)
                       for name in ["bench_report.json", "times.json", *companions(release)]})


ROLE_FIELDS = {"source.commit", "release_id", "dependency_lock_sha256", "python.version"}
HOST_FIELDS = {"cpu_model", "os.kernel", "logical_cpu_allocation.affinity", "logical_cpu_allocation.cgroup_cpu_max",
               "memory_allocation.mem_total_kib", "memory_allocation.cgroup_memory_max"}


def differences(first, row):
    a, b = first["comparability"], row["comparability"]
    ignore = ROLE_FIELDS if first["role"] != row["role"] else set()
    return {field for field in set(a).union(b) - ignore
            if field not in a or field not in b or canonical(a[field]) != canonical(b[field])}



GOLDENS = "tests/fixtures/magic10/v2/goldens.json"
PROOF_INPUTS = ("tools/errors/failure_code_proof.py", "fixtures/charts/alice.json", "fixtures/charts/bob.json")
SOURCE = "https://github.com/amthorn78/glow-hdengine-v2"
IMAGE_FILES = ("manifest.json", "requirements.lock", "identity.json", "installed.json", "expected_results.json")
PROOF_FILES = ("record.json", "run_verdict.txt", "verify_verdict.txt")


def image_files(role):
    return [f"images/{role}/{name}" for name in IMAGE_FILES]


def verify_labels(identity, base):
    image, commit = identity["image"], identity["source_commit"]
    require(REFERENCE.fullmatch(image) and COMMIT.fullmatch(commit) and (base is None or commit == base), "image")
    require(identity["requested"] == (f"{REPOSITORY}:{base}" if base else image), "request")
    same(identity["labels"], {"org.opencontainers.image.source": SOURCE,
                              "org.opencontainers.image.revision": commit,
                              "hde.release.source_commit": commit,
                              **{"hde.release." + k: v for k, v in identity["probe"].items()}}, "labels")
    require(identity["user"] == "10001:10001" and identity["machine"] == "x86_64"
            and identity["os"] == "linux" and identity["architecture"] == "amd64"
            and identity["workdir"] == "/app" and identity["executable"] == PYTHON, "platform")
    same(identity["effective"], [10001, 10001], "uid")
    keys(identity["python"], "implementation version")
    require(identity["python"]["implementation"] == "CPython"
            and re.fullmatch(r"\d+\.\d+\.\d+", identity["python"]["version"]), "python")


def verify_image(folder, identity, base):
    keys(identity, "image source_commit requested labels probe user machine os architecture workdir executable "
                   "effective python members expectations_sha256 proof_inputs version goldens")
    verify_labels(identity, base)
    package = read(folder / "manifest.json")
    keys(package, "build_commit built_at_utc emitter_sha256 files root version")
    release = digest((folder / "manifest.json").read_bytes())
    lock = digest((folder / "requirements.lock").read_bytes())
    same(identity["probe"], dict(release_id=release, packaged_manifest_sha256=release, lock_sha256=lock), "probe")
    require(identity["version"] == package["version"] and package["root"] == "catalog/"
            and COMMIT.fullmatch(package["build_commit"]) and SHA.fullmatch(package["emitter_sha256"]), "package")
    previous = ""
    for row in package["files"]:
        keys(row, "path size sha256")
        name = row["path"]
        require(name > previous and all(part not in ("", ".", "..") for part in name.split("/"))
                and "\\" not in name and type(row["size"]) is int and row["size"] >= 0
                and SHA.fullmatch(row["sha256"]), "member")
        previous = name
    require(previous, "empty")
    same(package["files"], identity["members"], "members")
    require(identity["expectations_sha256"] == digest((folder / "expected_results.json").read_bytes()), "expectation")
    require(set(identity["proof_inputs"]) == set(PROOF_INPUTS)
            and all(SHA.fullmatch(v) for v in identity["proof_inputs"].values()), "proof_inputs")
    g = identity["goldens"]
    keys(g, "sha256 count result config_id")
    require(SHA.fullmatch(g["sha256"]) and positive(g["count"]) and g["result"] == "PASS"
            and isinstance(g["config_id"], str) and g["config_id"], "goldens")


def verify_installed(folder, identity=None):
    from tools.ci.requirements_lock import INTERPRETER_HEADER, compare_installed

    data = read(folder / "installed.json")
    keys(data, "distributions prefix base_prefix result")
    require(data["prefix"] == "/opt/venv" and data["base_prefix"] != data["prefix"]
            and data["result"] == "PASS", "inventory")
    pairs = data["distributions"]
    require(isinstance(pairs, list) and all(isinstance(pair, list) and len(pair) == 2
            and all(isinstance(s, str) and s for s in pair) for pair in pairs), "packages")
    # parse_lock checks its own build interpreter's header before looking
    # at the pins. Bind that one comment to the subject first. Pass every
    # requirement and hash unchanged to the exact installed-set comparator.
    version = (identity or read(folder / "identity.json"))["python"]["version"]
    prefix = "# This file is autogenerated by pip-compile with Python "
    header = prefix + version.rpartition(".")[0]
    lines = (folder / "requirements.lock").read_text().splitlines()
    require([s for s in lines if s.startswith(prefix)] == [header], "interpreter")
    lines[lines.index(header)] = INTERPRETER_HEADER
    require(not compare_installed("\n".join(lines) + "\n", pairs, mode="exact"), "installed")


def proof_contract(identity):
    # The trusted code supplies the fixed cases. The package's judge alone
    # checks its running interpreter. Replay never substitutes sys.executable.
    from tools.errors import failure_code_proof as proof

    expected = [proof.expected(*slot) for slot in proof._slots()]
    require(len(expected) == 60, "slots")
    subject_info = dict(image=identity["image"], executable=PYTHON, python=identity["python"]["version"],
                        version=identity["version"], release_id=identity["probe"]["release_id"])
    record = dict(schema=proof.SCHEMA, subject=subject_info, captures=expected)
    lines = []
    for case, side, run, order in proof._slots():
        if side == "http":
            kind = "SEPARATE" if case.number == 9 else "EQUAL"
            lines.append(f"case-{case.number}:{case.name}:run-{run}:{order}:{kind}:"
                         f"http={case.http_code}:cli={case.cli_code}")
    lines.append("FAILURE_CODE_PROOF:PASS:{version}:{release_id}".format(**subject_info))
    return record, ("\n".join(lines) + "\n").encode()


def proof_hashes(record, inputs):
    return dict(inputs=inputs, slots=[digest(canonical(row)) for row in record["captures"]])


def verify_proofs(folder, identity):
    required, verdict = proof_contract(identity)
    same(identity["proof_inputs"], {p: fingerprint(ROOT / p)["sha256"] for p in PROOF_INPUTS}, "proof_source")
    same(read(folder / "expected.json"), proof_hashes(required, identity["proof_inputs"]), "proof_basis")
    for number in ("01", "02"):
        base = folder / number
        same(read(base / "record.json"), required, "captures")
        for name in PROOF_FILES[1:]:
            require((base / name).read_bytes() == verdict, "verdict")


def file_paths(images):
    paths = {"dispatch.json": ("check", "dispatch")}
    for role in speed.ROLES:
        image = images.get(role, {})
        paths.update(dict.fromkeys(image_files(role), (role, "bind")))
        if "probe" in image and SHA.fullmatch(image["probe"].get("release_id", "")):
            for n, _, side in speed.ORDER:
                if side == role:
                    names = ["bench_report.json", "times.json", *companions(image["probe"]["release_id"])]
                    paths.update({f"{series_dir(n, side)}/{name}": (side, f"bench-{n}") for name in names})
    paths["failure_codes/expected.json"] = ("candidate", "expectations")
    for number in (1, 2):
        for name in PROOF_FILES:
            paths[f"failure_codes/{number:02}/{name}"] = ("candidate", f"proof-{number}")
    if SHA.fullmatch(images.get("candidate", {}).get("probe", {}).get("release_id", "")):
        release = images["candidate"]["probe"]["release_id"]
        paths.update(dict.fromkeys([f"bench_report_{release}.json", *companions(release)], ("candidate", "answer")))
    return paths


def regular(path):
    require(path.absolute() == path.resolve(strict=True) and path.is_file() and path.stat().st_nlink == 1, "file")


def indexed(path, name, observed_hash):
    """Check both governed data sources without deriving the path from content."""
    root = ROOT
    human = root / "docs/evidence/INDEX.json"
    mirror = root / "artifacts/evidence_index.jsonl"
    for target, sentinel in ((human, human.with_suffix(".sha256")), (mirror, Path(str(mirror) + ".sha256"))):
        same(sentinel.read_text().split(), [digest(target.read_bytes()), str(target.relative_to(root))], "index")
    index = json.loads(human.read_bytes(), object_pairs_hook=unique)
    row, = [x for x in index if x["discovered_physical_path"] == name]
    key = row["artifact_key"]
    require(sum(x["artifact_key"] == key for x in index) == 1, "key")
    matches = (json.loads(line, object_pairs_hook=unique) for line in mirror.read_bytes().splitlines())
    record, = [x for x in matches if x["discovered_physical_path"] == name or x["artifact_key"] == key]
    require(record["artifact_key"] == key and record["discovered_physical_path"] == name
               and record["proof_anchor"] == name + ".path_proof.txt", "mirror")
    proof = unique([line.split(": ", 1) for line in (root / record["proof_anchor"]).read_text().splitlines()
                       if ": " in line])
    require(proof["path"] == name and proof["sha256"] == observed_hash == record["sha256"]
               and int(proof["size_bytes"]) == path.stat().st_size == record["size_bytes"]
               and proof["produced_at_utc"] == record["produced_at_utc"], "proof")
    for field in ("sha256", "size_bytes", "produced_at_utc"):
        if field in row:
            same(row[field], record[field], "human")
    utc(proof["mtime_utc"])
    utc(proof["produced_at_utc"])
    return record


def registered_proof(path):
    primary = path.with_name(path.name.removesuffix(".path_proof.txt"))
    regular(primary)
    name = primary.relative_to(ROOT).as_posix()
    require(re.fullmatch(r"audit/ops/hde-crd-0006/wu-ops-06/bench/[a-f0-9]{64}/attempt-[0-9]{2,}/.+", name), "proof")
    registry = ROOT / "audit/ops/hde-crd-0006/00_meta/evidence_registration.json"
    data = json.loads(registry.read_bytes(), object_pairs_hook=unique)
    require(data["schema_version"] == "evidence_registration.v1" and data["change_id"] == "HDE-CRD-0006", "registration")
    row, = [item for item in data["entries"] if item["path"] == name]
    record = indexed(primary, name, digest(primary.read_bytes()))
    same(row["artifact_key"], record["artifact_key"], "registration")
    if "produced_at_utc" in row:
        same(row["produced_at_utc"], record["produced_at_utc"], "time")


def inventory(root, images, cause):
    possible = file_paths(images)
    folders = {p for name in possible for p in (root / name).parents if p.is_relative_to(root)}
    found = []
    for path in sorted(root.rglob("*")):
        if path.is_dir():
            require(path in folders and not path.is_symlink(), "directory")
            continue
        regular(path)
        name = path.relative_to(root).as_posix()
        if name.endswith(".path_proof.txt"):
            registered_proof(path)
            continue
        if name == "run_manifest.json":
            continue
        require(name in possible, "extra")
        role, step = possible.pop(name)
        found.append(dict(path=name, role=role, step=step, **fingerprint(path)))
    return found, [dict(path=name, reason=cause) for name in sorted(possible)]


def counts(root):
    result = dict.fromkeys(EXPECTED, 0)
    for n, _, role in speed.ORDER:
        path = root / series_dir(n, role) / "times.json"
        if path.exists():
            record = read(path)
            result["series"] += int((path.parent / "bench_report.json").is_file())
            for entry in record["entries"]:
                result[entry["temperature"]] += sum(len(p["samples_ns"]) for p in entry["processes"])
    for index in (1, 2):
        path = root / f"failure_codes/{index:02}/record.json"
        if path.exists():
            result["proofs"] += 1
            result["captures"] += len(read(path)["captures"])
    return result


def summary(run, rows):
    complete = len(rows) == len(speed.ORDER)
    medians = {(row["round"], row["role"], item["surface"], item["temperature"]):
               item["statistics"]["percentiles"]["p50"]["ns"] for row in rows for item in row["entries"]}
    vote = speed.vote(medians) if complete else None
    answer, part, reason = decide(run["steps"], vote)
    parts = dict.fromkeys(PARTS, "NOT_EXECUTED")
    for name in PARTS[:-1]:
        steps = [s for s in run["steps"] if s["part"] == name]
        if any(ending(s)[0] for s in steps):
            parts[name] = "FAIL"
        elif any(ending(s)[1] for s in steps):
            parts[name] = "NOT_JUDGED"
        elif name == "installed" and sum(s["kind"] == "installed" for s in steps) == 2:
            parts[name] = "PASS"
        elif name == "failure_codes" and sum(s["kind"] == "verify" for s in steps) == 2:
            parts[name] = "PASS"
        elif name == "limits" and complete:
            parts[name] = "PASS"
    if complete and all(parts[k] == "PASS" for k in PARTS[:-1]):
        parts["speed"] = "FAIL" if vote["failed"] else "PASS"
    decision = dict(parts=parts, answer=answer, part=part, reason=reason)
    require(answer != "PASS" or all(v == "PASS" for v in parts.values()), "premature")
    if not complete:
        return decision, None
    same(run["actual_counts"], EXPECTED, "counts")
    report = {k: run[k] for k in ("run_id", "run_attempt", "purpose", "check_commit", "environment", "actual_counts")}
    bindings = {role: subject(identity) for role, identity in run["images"].items()}
    first = rows[1]
    report.update(schema_version=REPORT_SCHEMA, **decision, images=bindings, series=rows,
                  comparability=dict(fields=sorted(first["comparability"]), role_specific=sorted(ROLE_FIELDS)),
                  comparisons=vote["comparisons"], votes=vote["votes"],
                  provenance=dict(code_under_test=bindings["candidate"], generated_at_utc=run["finished_at_utc"]),
                  transport=first["transport"])
    return decision, report



def check_files():
    # Only the caller's trusted checkout. No command ever runs in or from the archive.
    import subprocess
    found = subprocess.check_output(["git", "ls-files", "-z", "--", *CHECK_PATHS], cwd=ROOT)
    return {name: fingerprint(ROOT / name) for name in found.decode().split("\0") if name}


def schedule():
    for role in ("candidate", "baseline"):
        for kind in ("pull", "identity", "manifest", "sanity", "inventory", "installed", "goldens"):
            part = "installed" if kind in ("inventory", "installed") else "limits"
            yield kind, role, part, 0
    yield "expectations", "candidate", "failure_codes", 0
    for n in (1, 2):
        yield "proof", "candidate", "failure_codes", n
        yield "verify", "candidate", "failure_codes", n
    for n, _, role in speed.ORDER:
        for kind in ("mount", "bench", "judge"):
            yield kind, role, "limits", n


def copies(root, image):
    result = []
    for name in companions(image["probe"]["release_id"]):
        src = series_dir(1, "candidate") + "/" + name
        attrs = fingerprint(root / src)
        same(fingerprint(root / name), attrs, "copy")
        result.append(dict(source=src, destination=name, **attrs))
    return result


EXTERNAL = {"registry", "runner", "mount", "docker", "write", "check", "never_started", "usage", "production",
            "host", "unattributed", "incomplete"}


def validate_step(step):
    keys(step, "kind role part number external fault refusals state container create start attach wait inspect "
               "cleanup daemon command_sha256 verdict")
    require(step["external"] is None or step["external"] in EXTERNAL, "cause")
    require(step["fault"] in (None, "missing_result", "contradiction", "program", "failure"), "fault")
    require(isinstance(step["refusals"], list) and all(re.fullmatch(r"BENCH_[\w.:/\[\]-]{1,160}", code)
            for code in step["refusals"]), "refusal")
    state = step["state"]
    if state is not None:
        keys(state, "status started started_at finished_at running exit_code oom error timeout kill")
        require(all(type(state[k]) is bool for k in ("started", "running", "oom", "timeout"))
                and type(state["exit_code"]) is int and SHA.fullmatch(step["container"]), "state")
        require(state["started"] == bool(state["started_at"] and not state["started_at"].startswith("0001-")), "start")
        if state["started"] and not step["external"]:
            require(state["status"] == "exited" and not state["running"] and state["finished_at"]
                    and step["wait"] == state["exit_code"] and step["inspect"] == 0, "wait")
    part, reason = ending(step)
    require(step["verdict"] == ("FAIL" if part else "NOT_JUDGED" if reason else "PASS"), "ending")
    for key in ("create", "attach", "wait", "inspect", "cleanup"):
        require(step[key] is None or type(step[key]) is int, "returncode")
    if state is not None:
        require(state["kill"] in (None, "runner", "deadline", "attach") and state["error"] in (None, "runtime")
                and state["started"] == step["start"] and isinstance(state["finished_at"], str), "lifecycle")
    if part is None and reason is None:
        require(step["verdict"] == "PASS" and step["daemon"] is True and not step["refusals"]
                and SHA.fullmatch(step["command_sha256"]), "verdict")
        if step["kind"] == "pull":
            require(state is None and all(step[k] is None for k in
                    ("container", "create", "start", "attach", "wait", "inspect", "cleanup")), "pull")
        else:
            require(state and not state["error"] and not state["kill"] and not state["timeout"]
                    and step["start"] is True and step["attach"] == step["create"] == 0, "process")


def validate_binding(binding, ordinal):
    keys(binding, "ordinal event purpose run_id run_attempt check_commit candidate baseline manifest_sha256 interruption")
    require(positive(binding["ordinal"]) and binding["ordinal"] == ordinal and positive(binding["run_id"])
            and positive(binding["run_attempt"]) and COMMIT.fullmatch(binding["check_commit"]), "binding")
    for role in speed.ROLES:
        image = binding[role]
        keys(image, "image source_commit")
        require(REFERENCE.fullmatch(image["image"]) and COMMIT.fullmatch(image["source_commit"]), "publication")
    name = purpose(binding["candidate"]["image"], binding["baseline"]["image"])
    require(name == binding["purpose"] and (name != "unchanged_control" or binding["candidate"] == binding["baseline"]),
            "purpose")
    require(binding["event"] == "workflow_dispatch" or
            (binding["event"] == "pull_request" and name == "unchanged_control"), "event")
    if binding["manifest_sha256"] is None:
        gap = binding["interruption"]
        keys(gap, "step reason part")
        require(gap["reason"] in ("runner", "docker", "write", "unattributed")
                and (gap["part"] is None or gap["part"] in PARTS)
                and isinstance(gap["step"], str) and re.fullmatch("[a-z_]{1,40}", gap["step"]), "gap")
    else:
        require(SHA.fullmatch(binding["manifest_sha256"]) and binding["interruption"] is None, "bound_hash")


def verify_retained(root, b):
    """Check what an interrupted run left behind. The log alone holds its answer.

    Without a manifest no file can show that others are missing. Each one
    that names a run or an image must name this run's, and none is judged.
    """
    if not root.exists() and not root.is_symlink():
        return
    manifest = root / "run_manifest.json"
    require(root.is_dir() and not manifest.exists() and not manifest.is_symlink(), "unbound_manifest")
    images = {}
    for role in speed.ROLES:
        package = root / "images" / role / "manifest.json"
        if package.exists():
            images[role] = dict(probe=dict(release_id=fingerprint(package)["sha256"]))
    files = {row["path"]: row for row in inventory(root, images, "interrupted")[0]}
    if not files:
        return
    data = {name: read(root / name) for name in files if name.endswith(".json")}
    same(data.get("dispatch.json"), dispatch(b), "dispatch")
    subjects = {role: b[role] for role in speed.ROLES}
    for name, value in data.items():
        role, step = files[name]["role"], files[name]["step"]
        folder, _, leaf = name.rpartition("/")
        if leaf == "identity.json":
            same(subject(value), b[role], "image")
        elif leaf == "record.json":
            same(value["subject"]["image"], b[role]["image"], "image")
        elif leaf == "times.json":
            slot, = [slot for slot in speed.ORDER if series_dir(slot[0], slot[2]) == folder]
            expected = {**descriptor(b, slot), **b[role]}
            same({key: value[key] for key in expected}, expected, "times")
            report = files.get(folder + "/bench_report.json")
            require(report is None or value["report_sha256"] in (None, report["sha256"]), "times")
        elif leaf == "bench_report.json":
            same(value["provenance"]["code_under_test"], b[role], "image")
        elif step == "answer":
            expected = {**{key: b[key] for key in ("run_id", "run_attempt", "check_commit", "purpose")}, "images": subjects}
            same({key: value[key] for key in expected}, expected, "report")
    for name, row in files.items():
        source = files.get(f"{series_dir(1, 'candidate')}/{name}")
        require(row["step"] != "answer" or source is None or row["sha256"] == source["sha256"], "copy")


def verify_run(root, b, requested=None, *, draft=None):
    require(root.absolute() == root.resolve(), "alias")
    manifest = root / "run_manifest.json"
    if b["manifest_sha256"] is None:
        gap = b["interruption"]
        # Named before any file is opened, so that no file can hide it.
        print(f"RELEASE_CHECK_GAP run={b['run_id']} attempt={b['run_attempt']} step={gap['step']} "
              f"reason={gap['reason']} part={gap['part'] or 'none'}", file=sys.stderr)
        require(requested is None, "interruption")
        verify_retained(root, b)
        return ("FAIL", gap["part"], None) if gap["part"] else ("NOT_JUDGED", None, gap["reason"])
    if draft is None:
        regular(manifest)
        require(digest(manifest.read_bytes()) == b["manifest_sha256"], "root_hash")
        run = read(manifest)
        same(run["check_files"], check_files(), "check")
    else:
        run = draft
    keys(run, "schema_version run_id run_attempt event purpose check_commit base_commit requested check_files images environment "
              "rails started_at_utc finished_at_utc duration_ns expected_counts actual_counts steps files missing copies "
              "parts answer part reason")
    require(run["schema_version"] == RUN_SCHEMA and positive(run["duration_ns"])
            and utc(run["started_at_utc"]) <= utc(run["finished_at_utc"]), "schema")
    # Both subjects are bound here, however early the run ended.
    known = dispatch(b)
    for name in DISPATCH:
        same(run[name], known[name], name)
    if (root / "dispatch.json").exists():
        same(read(root / "dispatch.json"), known, "dispatch")
    base = known["base_commit"]
    same(run["rails"], RAILS, "rails")
    env = run["environment"]
    keys(env, "machine os kernel affinity order timeout_minutes")
    same(env["order"], speed.ORDER, "schedule")
    require(env["os"] == "Linux" and env["machine"] == "x86_64" and positive(env["affinity"])
            and env["timeout_minutes"] == 120 and isinstance(env["kernel"], str) and env["kernel"], "host")
    same(run["expected_counts"], EXPECTED, "shape")
    images = run["images"]
    require(set(images).issubset(speed.ROLES), "roles")
    for role, identity in images.items():
        same(subject(identity), b[role], "image")
        require(set(identity).issubset(set(("image source_commit requested labels probe user machine os architecture "
                "workdir executable effective python members expectations_sha256 proof_inputs version goldens").split())), "image_fields")
    files, missing = inventory(root, images, run["part"] or run["reason"])
    same(run["files"], files, "inventory")
    same(run["missing"], missing, "missing")
    same(run["actual_counts"], counts(root), "counts")
    steps = run["steps"]
    expected = list(schedule())
    require(isinstance(steps, list) and steps, "empty")
    passed = set()
    containers = set()
    rows = []
    for i, step in enumerate(steps):
        validate_step(step)
        if step["kind"] == "replay":
            require(i >= len(expected) and i == len(steps) - 1 and step["role"] == "check" and step["part"] is None
                    and step["verdict"] == "PASS" and not step["cleanup"], "replay")
            continue
        if step["kind"] == "interruption":
            require((i == len(steps) - 1 or (i == len(steps) - 2 and steps[-1]["kind"] == "replay"))
                    and step["role"] == "check" and step["external"], "interruption")
            continue
        if step["container"] is not None:
            require(step["container"] not in containers, "reused_container")
            containers.add(step["container"])
        kind, role, part, n = expected[i]
        same([step[k] for k in ("kind", "role", "part", "number")], [kind, role, part, n], "order")
        if kind == "pull":
            # A PR resolves its base tag once. The second role pulls that digest.
            ref = b["candidate"]["image"] if base and role == "baseline" else known["requested"][role]
            require(step["command_sha256"] == digest(canonical(["pull", ref])) or
                    (step["command_sha256"] is None and step["external"] in ("runner", "check", "unattributed")), "command")
        if kind == "bench" and step["state"] is not None:
            command = [PYTHON, "-m", "tools.bench", *bench_args(series_dir(n, role), b[role])]
            require(step["command_sha256"] == digest(canonical(command)), "command")
        if ending(step) != (None, None):
            require(i == len(steps) - 1 or steps[i + 1]["kind"] == "interruption" or
                    (kind == "bench" and steps[i + 1]["kind"] == "judge") or
                    (kind == "proof" and steps[i + 1]["kind"] == "verify"), "continued")
            continue
        passed.add((role, kind, n))
        if kind == "installed":
            verify_installed(root / "images" / role, images[role])
        if kind == "goldens":
            verify_image(root / "images" / role, images[role], base)
            same(read(root / "images" / role / "identity.json"), images[role], "identity")
        if kind == "verify" and n == 2 and all((role, "proof", j) in passed for j in (1, 2)):
            verify_proofs(root / "failure_codes", images[role])
        if kind == "judge":
            d = descriptor(run, speed.ORDER[len(rows)])
            row = series(root / series_dir(n, role), d, images[role], root / "images" / role / "expected_results.json")
            require(utc(run["started_at_utc"]) <= utc(row["generated_at_utc"]) <= utc(run["finished_at_utc"]),
                    "chronology")
            require(all(not differences(old, row) for old in rows), "drift")
            require((row["result"] == "PASS") == ((role, "bench", n) in passed), "limits")
            rows.append(row)
    if any(s["cleanup"] for s in steps):
        require(any(s["kind"] == "interruption" for s in steps), "cleanup")
    require(len(steps) >= len(expected) or any(ending(s) != (None, None) for s in steps), "short")
    if draft is None and len(rows) == len(speed.ORDER):
        require(steps[-1]["kind"] == "replay", "unreconciled")
    decision, report = summary(run, rows)
    for key, value in decision.items():
        same(run[key], value, key)
    if report is not None:
        require(not missing, "incomplete")
        same(run["copies"], copies(root, images["candidate"]), "copies")
        target = root / ("bench_report_" + images["candidate"]["probe"]["release_id"] + ".json")
        require(requested is None or requested.absolute() == target.absolute(), "requested_report")
        same(read(target), report, "report")
    else:
        require(not run["copies"] and requested is None and all(f["step"] != "answer" for f in files), "partial")
    return run["answer"], run["part"], run["reason"]


def draft_replay(root, run):
    """Recheck the sealed payloads before the driver commits its answer."""
    binding = {k: run[k] for k in ("event", "purpose", "run_id", "run_attempt", "check_commit")}
    binding.update({role: subject(info) for role, info in run["images"].items()})
    binding.update(ordinal=1, manifest_sha256=digest(canonical(run)), interruption=None)
    validate_binding(binding, 1)
    return verify_run(root, binding, draft=run)


def verify(binding, *, run=None, attempts=None, requested=None):
    try:
        regular(binding)
        parent = run if run is not None else attempts
        require(parent.absolute() == parent.resolve() and not binding.resolve().is_relative_to(parent.resolve()), "binding")
        rows = json.loads(binding.read_bytes(), object_pairs_hook=unique)
        require(isinstance(rows, list) and rows and (run is None or len(rows) == 1), "rows")
        seen = set()
        previous = None
        expected_dirs = set()
        for i, row in enumerate(rows, 1):
            if previous and (previous[0] != "NOT_JUDGED" or previous[2] in ("unattributed", "incomplete")):
                print("PRIOR " + answer_line(rows[0]["purpose"], *previous), file=sys.stderr)
                raise ValueError("terminal")
            validate_binding(row, i)
            for name in ("purpose", "event", "candidate", "baseline", "check_commit"):
                same(row[name], rows[0][name], name)
            key = row["run_id"], row["run_attempt"]
            require(key not in seen, "repeated_run")
            seen.add(key)
            root = run
            if attempts is not None:
                require(attempts.name == row["candidate"]["image"].removeprefix(PREFIX), "digest")
                root = attempts / f"attempt-{i:02}"
                if root.exists() or row["manifest_sha256"] is not None:
                    expected_dirs.add(root)
            previous = verify_run(root, row, requested)
        if attempts is not None:
            require(set(attempts.iterdir()) == expected_dirs, "ordinals")
        print(answer_line(rows[0]["purpose"], *previous))
        return EXIT[previous[0]]
    except Exception as exc:
        code = str(exc) if isinstance(exc, ValueError) and re.fullmatch("[a-z_]{1,40}", str(exc)) else "record"
        print("RELEASE_CHECK_INVALID:" + code, file=sys.stderr)
        return 5


if __name__ == "__main__":
    # No evidence-supplied code or argument. This runs only in the isolated image.
    try:
        context = read(Path("/run-input.json"))
        if "draft" in context:
            result = draft_replay(Path("/evidence"), context["draft"])
        else:
            d = context["descriptor"]
            result = series(Path("/evidence") / series_dir(d["round"], d["role"]), d, context["identity"],
                            ROOT / "tools/bench/expected_results.json")
    except Exception:
        sys.exit(1)
    sys.stdout.buffer.write(canonical(result))
