# HDE-EPIC044 WU-PR-14 — PR result record: histogram-distance rule R3 and the release performance admission result

- Change: HDE-EPIC044 (EPIC). Work unit: WU-PR-14 (Distillation; Subtask HDE-DIST004.2 "advances", as the Plan maps it; status nonclaim). Requirement R-02 / AC-02.
- Plan: `docs/ephemeral/HDE-EPIC044-WU-PR-14-pr-implementation-plan-v1.0.md` in `amthorn78/glow-docs`; the Product Owner gave Proceed on it. Instruction: `docs/ephemeral/HDE-EPIC044-WU-PR-14-pr-instruction-v1.0.md`. Canon: rule R3 and the release admission result, "HDE Build Notes" addendum 2.8 R-1 and R-3.
- Base: `8e07d2280d68b032304c41fce5e3fde53af0eeaf` (the merge of amthorn78/glow-hdengine-v2#911). Tested head: `e857ec3da6f523673239dd70f5cdefcc5265e9a0`, the implementation commit.
- This record is written in the evidence commit that follows the tested head and carries no hash of its own commit. The PR-30 result in `amthorn78/glow-docs` maps this record's SHA-256 to the tested head.
- Local interpreter: CPython 3.12.3, installed by `AGENTS.md`'s readiness rule (`INSTALLED_SET_OK:subset:17`; pytest 8.4.2). Closed rails `LC_ALL=C LANG=C TZ=UTC SAFE_MODE=1 ALLOW_NETWORK=0 PYTHONDONTWRITEBYTECODE=1`, with `APP_ENV=dev` for the tests; the bench job group ran without `APP_ENV`, as CI runs it.
- Nonclaims: no benchmark result and no release admission. Run 47847742947's numbers are test inputs here, not a new reading of that run; no recorded run's result changes. No release member, route, public or compat byte changes. No bench artifact is committed. No QA verdict, acceptance token, PF09 status movement, Ops, deployment or closure.

## 1. What changed

| File | Change |
| :- | :- |
| `tools/bench/compare.py` | Rule R3 in the histogram-distance check; the check records each report's p50 and band limit and `excluded_edges_ms`; `release_performance_admission(output)`, `rails_posture`, `release_comparator_keys`, `ADMISSION_STATEMENT`; every output carries `release_performance_admission`, recomputed when written |
| `tools/bench/stats.py` | `band_limit_ns` (one report's own p50) and `EDGES_MS` (the vocabulary's millisecond strings) |
| `tools/bench/governance_table.py` | `p50_equivalence(temperature)` and `release_comparator_shapes()`; no value added or changed |
| `tools/bench/slo_verify.py` | A seventh line, `SLO_VERIFY:release_performance_admission:…`, before the last line; `_rails` delegates to `compare.rails_posture` with the same logic |
| `tests/tools/test_bench_compare.py` | 65 to 145 tests: acceptance items 1, 2, 4 and 5; the histogram-distance limit test repositioned (section 4) |
| `tests/tools/test_bench_governance_table.py` | 6 to 8 tests: acceptance item 3 (INV-11 for rule R3) and the release-comparator rows |
| `tests/tools/test_bench_slo_verify.py` | 6 to 9 tests: the added line; the six items, last line and exit status unchanged |
| `README.md` | New section "Histogram-distance rule R3 and release performance admission (HDE-EPIC044 WU-PR-14)"; one sentence in the WU-PR-05 `verify` bullet |

`report.REPORT_SCHEMA` stays `hde_bench_report.v2`. Every field the WU-PR-12 dashboard reads is unchanged. `overall_result` and each comparison's `result` keep their definitions.

## 2. Commands run on the tested head, with exit codes

| Command | Result |
| :- | :- |
| `python -m pytest -q tests/tools/test_bench_compare.py test_bench_governance_table.py test_bench_slo_verify.py test_bench_report.py test_bench_stats.py test_release_bench.py` (paths under `tests/tools/`) | exit 0; 2,293 passed (2,208 at the base) |
| `python -m pytest -q tests/tools/test_bench_harness.py` | exit 0; 16 passed |
| `python -m pytest -q tests/ops/test_post_deploy_smoke.py` | exit 0; 84 passed |
| `python tools/evidence/update_evidence_index.py --check` | exit 0 (before this record) |
| `python tools/evidence/generate_architecture_snapshot.py --check` | exit 0 |
| `ci/checks/check_mirror_schema.sh` (executed directly) | exit 0 |
| `python tools/ci/start_command_capture.py --check` | exit 0, `START_COMMAND_CAPTURE:PASS` |
| `python tools/ops/probe_artifacts.py --check` | exit 0, `PROBE_ARTIFACTS:PASS` |
| `python tools/ops/production_posture_proofs.py --check` | exit 0, `PRODUCTION_POSTURE_PROOFS:PASS` |
| `python tools/ops/internal_version_artifacts.py --check` | exit 0, `INTERNAL_VERSION_EVIDENCE:CURRENT` |
| `python -m tools.bench expected --check` | exit 0 |
| `python ci/checks/run_rails_job_definitions.py ci/jobs/bench_math_transport.yml ci/jobs/slo_verify.yml ci/jobs/bench_vendor_open.yml` (after removing both `/tmp/hde-bench-*` directories) | exit 0. `verify` on the `small` report printed the six items as before (`budgets` and `comparisons` `NOT_APPLICABLE`, the rest `PASS`), then `SLO_VERIFY:release_performance_admission:NOT_APPLICABLE:no_comparison`, then `SLO_VERIFY:PASS`; `BENCH_VENDOR_OPEN:PASS` |
| `python tools/ci/prepush_check.py lanes build-notes` | `PASS`; `lanes=product,release,bench`, 8 paths; changed-test targets `test_bench_compare.py`, `test_bench_governance_table.py`, `test_bench_harness.py`, `test_bench_slo_verify.py`, `test_bench_stats.py` (all run above). Read-only; not CI's result |
| `python tools/ci/prepush_check.py --path … membership`, one `--path` per changed path | `PASS`; admitted release 2.0.1, roster 52; every changed path `not-member` (INV-1) |

`release_id` stays `c66d7e84231d6c6ec479870e53441cd4ae9390cd5f72ab7e6b6b82e039858c70` (the membership check's admitted release; INV-2).

The instruction lists the earlier units' checks by script name alone; they live under `tools/ci/` and `tools/ops/`, as run above.

## 3. Acceptance results

**Item 1, the bands** (`test_r3_band_*`, `test_r3_no_remaining_edge_gives_zero`; both modes): all passed.
- An edge exactly at a floor-governed band limit is excluded (warm p50 750,000 ns against the 1 ms and 0.5 ms edges; cold p50 5,000,000 ns against 10 ms). One nanosecond inside is excluded; one nanosecond outside is kept. Each case runs on either report.
- A percentage-governed band is fractional, so its two cases are the integer p50s on either side of the exact limit: warm 105,263,157 / 105,263,158 ns at 100 ms; cold 333,333,333 / 333,333,334 ns at 300 ms.
- Each report's own p50 sets its band: warm B 9.6 ms excludes 10 ms; cold B 100 ms excludes 100 ms.
- One band covering two edges excludes both (warm p50 750,000 ns: 0.5 and 1 ms).
- No remaining edge gives `D = 0` in both modes. This is tested at the reducer, because no real report pair reaches it (plan P-2).

**Item 2, run 47847742947 in repeatability** (`test_r3_recorded_cases_of_run_47847742947`): all exact.

| Case | Excluded | `D` | Result | Over every edge |
| :- | :- | :- | :- | :- |
| `default` Router warm | 0.25, 0.5 ms | 7/500 | PASS | 989/5000 |
| `default` Router cold | 300 ms, by the second report's band alone (bands 26816222.4 and 28783094.8 ns) | 0/1 | PASS | 2/25 |
| `long` Core warm | none | 497/5000 | FAIL | 497/5000 |

**Item 3, INV-11** (`test_rule_r3_band_parameters_equal_the_p50_practical_equivalence_rows`): passed.
- The test holds rule R3 copied from PF10 v15.2.3 lines 1102 to 1104 with the Markdown escapes removed. The copy was compared byte for byte with the unescaped source lines.
- The parsed bands (`5`, `0.25`; `10`, `5`) equal the p50 rows.
- Mutation checks in a scratch copy, not committed, each failed the test as intended: a p50 floor of `0.3`, the rule text's `5 ms` changed to `6 ms`, and an exclusive band comparison (8 band tests failed).

**Item 4, record, determinism and words**: passed.
- Fields with role names in both modes (`test_r3_check_records_*`).
- Byte-identical CLI output, with the statement, and no match for `statistically|significan|likely|probab|confidence|p-value` (`test_r3_output_bytes_are_*`).
- Every `result` in comparisons, their entries and their checks is `PASS` or `FAIL`; the admission block's is `PASS`, `FAIL` or `NOT_APPLICABLE` (`test_result_words_*`). The copied report's budget hard conditions keep the harness's accepted `REFERENCED` word (WU-PR-04).

**Item 5, admission**, on constructed `default` reports chained repeatability then regression: every case passed.

| Case | Admission | `overall_result` |
| :- | :- | :- |
| All passing | PASS, no reason | PASS |
| A microbenchmark's warm latency alone failing (each of the two) | PASS | FAIL |
| Each of the eight entries failing p50, the histogram distance alone (every percentile bound passing), or its sample posture, in repeatability and in regression (48 cases) | FAIL, `bound:<measure>:<mode>:<entry>` or `sample_posture:<mode>:<entry>` | FAIL |
| Each of the four `default` warm budgets failing | FAIL, `budget:<entry>` only | FAIL |
| A microbenchmark entry's correctness failing, in a compared report and in the output's own report (each of the two) | FAIL, `entry_correctness:…` | FAIL |
| A comparability mismatch; parity or transport failing in the output's report or in the compared report; `parent_guard_attempts` 1 | FAIL, `comparability:repeatability`; `parity`/`transport` with `run_correctness:repeatability`, or `run_correctness:repeatability` alone; `rails` | FAIL |
| One of the eight absent from a compared report | FAIL, `entry_not_compared:repeatability:<entry>` | FAIL |
| One of the eight absent from every report | FAIL, `entry_absent:<entry>` | PASS |
| No regression comparison | NOT_APPLICABLE, `no_regression_comparison` | — |
| `small` and `long` outputs; a mixed-profile output | NOT_APPLICABLE, `profile_not_default` | — |

Through `verify` (`test_bench_slo_verify.py`): the passing chain prints `…:PASS` before `SLO_VERIFY:PASS` (exit 0). An admission `FAIL` with six passing items prints `…:FAIL:entry_absent:…`, last line `SLO_VERIFY:PASS`, exit 0. An edited stored block prints `…:FAIL:release_performance_admission_inconsistent` and the exit status of the six items (0, or 1 with a failed transport). A real `small` run report prints `NOT_APPLICABLE:no_comparison`.

## 4. Item 6: changed expected values (old and new)

Every other existing assertion stands. The six bench test files passed against the implementation with exactly these changes.

**`test_bench_compare.py::test_histogram_distance_at_inside_and_outside_its_limit`** (four cases: warm and cold, both modes).
- Under rule R3 its original inputs (moved samples at 1.5 ms) cross only edges inside both bands. The test is repositioned: the moved samples go to 15 ms, crossing edges outside both bands. Its three asserted results per case are unchanged.
- It now also asserts `value` and `excluded_edges_ms` (warm `["1"]`, cold `["0.25", "0.5", "1", "2", "5"]`).

| Case | Moved | Before R3 | Original inputs under R3 | Repositioned under R3 |
| :- | :- | :- | :- | :- |
| warm, both modes | 50 | 1/20, PASS | 0/1, PASS | 1/20, PASS |
| warm, both modes | 49 | 49/1000, PASS | 0/1, PASS | 49/1000, PASS |
| warm, both modes | 51 | 51/1000, FAIL | 0/1, PASS | 51/1000, FAIL |
| cold, both modes | 2 | 1/10, PASS | 0/1, PASS | 1/10, PASS |
| cold, both modes | 1 | 1/20, PASS | 0/1, PASS | 1/20, PASS |
| cold, both modes | 3 | 3/20, FAIL | 0/1, PASS | 3/20, FAIL |

**`test_bench_slo_verify.py::test_a_small_report_passes_with_budgets_and_comparisons_not_applicable`.** Its list of `SLO_VERIFY:<item>:…` lines was the six names. It is now the six names followed by `release_performance_admission`, and the test asserts that line `NOT_APPLICABLE` with reason `no_comparison`. The six results and the last line are unchanged.

**Unasserted values that change** (their tests pass unchanged): `test_repeatability_is_symmetric`'s pairs (10 ms, 10.4 ms) and (10 ms, 10.6 ms) give `histogram_distance` `1/1 FAIL` before R3 and `0/1 PASS` under it, because the 10 ms edge lies in the first report's band. The test asserts only that forward equals backward.

## 5. Decisions

The design decisions are the plan's P-1 to P-12, implemented as stated. In-flight decisions: none beyond the plan; the PR-30 result records any.

## 6. Secret scan (INV-14)

No repository-wide secret-scan tool exists. Over the 791 lines the implementation commit adds:
- the pattern `(api[_-]?key|authorization|bearer|password|secret|token|DATABASE_URL|HD_API_KEY|GEO_API_KEY|HDAPI_BASE_URL|GITHUB_TOKEN)` matched only the test variable `token`, which holds an admission reason token;
- the credential-shape pattern (`ghp_`, `github_pat_`, `AKIA…`, private-key blocks, `xox…`) matched nothing.

Over the bench job group's outputs, the credential-shape pattern matched nothing. A comparator output holds counts, nanoseconds, edge strings, result words, reason tokens and fixed text only.
