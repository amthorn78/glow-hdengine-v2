# HDE-EPIC044 WU-PR-04 — PR result record: metrics vocabulary, comparators, SLO probes and parity under load

- Change: HDE-EPIC044 (EPIC). Work unit: WU-PR-04 (Distillation; Subtask HDE-DIST004.2, R-02, advances).
- Plan: `docs/ephemeral/HDE-EPIC044-WU-PR-04-pr-implementation-plan-v1.0.md` in `amthorn78/glow-docs`; the Product Owner gave Proceed on it. Instruction: `docs/ephemeral/HDE-EPIC044-WU-PR-04-pr-instruction-v1.0.md`.
- Base: `881d74ad79ef115b0fe3b7eb1fd69cee70f1e1da`. Implementation commit and tested head: `5dfea452397811ec5e2c92e02fe456ea72f197ec` (27 files, +2,791 −85).
- This record is written in the second commit and carries no hash of its own commit. The PR-30 result in `amthorn78/glow-docs` maps this record's SHA-256 to the tested head.
- Local interpreter: CPython 3.12.3, in an environment installed by `AGENTS.md`'s readiness rule (`INSTALLED_SET_OK:subset:17`); closed rails `LC_ALL=C LANG=C TZ=UTC SAFE_MODE=1 ALLOW_NETWORK=0`.
- Nonclaims: no release result. A local `PASS` is not performance admission, and no figure below establishes production SLO attainment. No QA verdict, acceptance token, PF09 status movement, Ops, deployment or closure. The bench reports, parity logs and snapshots produced below are transient local files, not governed evidence, and are not committed.

## 1. The metrics vocabulary and its comparison with HDE Governance §6.1.2 (criteria 2 and 5)

`engine/ops/metrics_vocabulary.py` (102 lines; standard library only; not a release member; `engine/ops/__init__.py` unchanged):

- Histograms: `engine.latency_ms`, `presenter.latency_ms`, `reader.latency_ms` (dev harness only). The bench maps its units `compat_engine_core`, `presenter_emission` and `reader_dev_harness` to them; the Router surface and the two microbenchmarks carry no metric name (Governance names none).
- Counters: `reader.req_total`, `reader.req_ok`, `reader.req_error_usage`, `reader.req_error_typed`, `reader.req_error_transport`, `cli.stdout_ok`, `cli.stderr_typed`, `transport.etag_ok`, `transport.cond_304`, `transport.head_parity_ok`, `transport.no_store_ok`.
- Labels: `route`, `outcome` ∈ {`ok`, `usage`, `typed`, `transport`}, `rails_state` ∈ {`open`, `closed`}, `profile` ∈ {`default`, `small`, `long`}, and `attempt_idx` admitted only for the scripted vendor-conformance profile. `correlation_id` and `timeout_profile` are refused as metric labels (CC-4). `check_labels` raises `METRIC_LABEL_INVALID:<name>`.
- Edges (ms), moved here from `tools/bench/governance_table.py`: `0.25, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 300, 500, 750, 1000, 2000, 5000`.

`tests/ops/test_metrics_vocabulary.py` (8 passed) parses the §6.1.2 bullet lines, the label line and the edge line, copied verbatim from PF04-Canon-HDE-Governance v2.8.15 in `amthorn78/glow-docs`, and asserts equality. It also asserts that the edge tuple exists only in the vocabulary (an AST scan of `engine/` and `tools/bench/`), that the module imports only the standard library, and that `adapter.factory:create_app()` under `APP_ENV=prod` does not load the module (INV-4).

## 2. The bounds, distance limits and budgets and their comparison with HDE Governance §6.1.4 and §6.2 (criterion 2)

`tools/bench/governance_table.py` holds them as Governance's strings; `tests/tools/test_bench_governance_table.py` (6 passed) parses the verbatim Governance rows and asserts equality field for field.

| Temperature | p50 bound | p95 bound | p99 bound | Histogram distance |
| :- | :- | :- | :- | :- |
| warm | 5 % of the smaller, floor 0.25 ms | 10 %, floor 1 ms | 15 %, floor 2 ms | `D <= 0.05` |
| cold | 10 %, floor 5 ms | 15 %, floor 10 ms | 20 %, floor 25 ms | `D <= 0.10` |

| Governance surface (bench unit) | p95 budget | p99 budget | Hard condition |
| :- | -: | -: | :- |
| Compat Engine Core, complete ten-category matrix (`compat_engine_core`) | 75 ms | 150 ms | Every eligible result contains all ten categories and passes governed math goldens. |
| Presenter emission from a completed result (`presenter_emission`) | 15 ms | 30 ms | Canonical bytes and Reader↔CLI parity pass exactly. |
| Reader dev-harness end to end (`reader_dev_harness`) | 300 ms | 750 ms | A3, A4, applicable A7 assertions, and closed-rails no-I/O pass. |
| Narrative Selection Router lookup and selection (`narrative_selection_router`) | 25 ms | 75 ms | Observation is keys-only; narrative content, PII, and payload logging are absent. |

Budgets apply to the `default` warm profile only.

## 3. Statistics, exact arithmetic and the comparator (criteria 1, 3 and 4)

- `tests/tools/test_bench_stats.py` (2,012 passed): nearest rank equals `sorted_samples[ceil(p × N) − 1]` for every N from 1 to 2,000 and for 5,000 and 20,000, at p50, p95 and p99; no interpolation; display three decimals half up (1,234,499 ns → `1.234`, 1,234,500 ns → `1.235`); two values with the same display decide the 75 ms budget differently; inclusive upper edges and one overflow bucket; statistics only for an entry that passed.
- `tests/tools/test_bench_compare.py` (65 passed): each p50, p95 and p99 bound, warm and cold, in both modes, at a percentage-governed and a floor-governed limit, exactly at, one nanosecond inside and one outside its limit; the histogram distance at, inside and outside 1/20 (warm, 1,000 samples) and 1/10 (cold, 20 samples); regression passes an improvement that repeatability fails; repeatability is symmetric; every comparability field missing or mismatched gives `FAIL` (the identity group only in repeatability); a missing entry, a run-shape mismatch and a failed entry or report give `FAIL` with no latency check; the same two reports give byte-identical outputs from different paths, with no probabilistic wording; a non-JSON file, an array, a duplicate key and a v1 report are refused with `BENCH_COMPARE_INPUT_INVALID`.

## 4. The business-case measure (Plan v1.1 §7 WU-PR-04: "a constructed report pair with a degradation of E-5's size returns `FAIL`")

`python -m pytest tests/tools/test_bench_compare.py -k e5 --basetemp <outside the repository> -o tmp_path_retention_policy=all` at the tested head: 2 passed. Each case builds a baseline and a candidate report with one `compat_engine_core` `default` warm entry of 5,000 samples: the baseline `7,000,000 + (i mod 1000) × 1,000` ns (about 7 ms per call, E-5's pre-regression cost), the candidate the same plus E-5's recorded size.

| Candidate | Comparator output | p50 delta / limit | p95 delta / limit | p99 delta / limit | Histogram distance / limit | Candidate's Core budget |
| :- | :- | :- | :- | :- | :- | :- |
| +110 ms | `compare regression` exit 1, `BENCH_COMPARE:regression:FAIL` | 110,000,000 / 374,950 ns, FAIL | 110,000,000 / 1,000,000 ns, FAIL | 110,000,000 / 2,000,000 ns, FAIL | 1/1 / 1/20, FAIL | p95 117.949 ms FAIL; result FAIL |
| +160 ms | exit 1, FAIL | 160,000,000 / 374,950 ns, FAIL | 160,000,000 / 1,000,000 ns, FAIL | 160,000,000 / 2,000,000 ns, FAIL | 1/1 / 1/20, FAIL | p95 167.949 ms, p99 167.989 ms FAIL |

The baseline's percentiles: p50 7.499, p95 7.949, p99 7.989 ms; its Core budget `PASS`. SHA-256 of the transient files: baseline `cfafedeaf04429721af5f2c13708d1d2ca67e5c349c8082fc0e0d612c1091f15`; candidates `ba581fd84aa0ad70b4169c9d94739eb4358a0d806b8ac02bf78614ebd83b7004` (+110 ms) and `00f5fecb3f3a232b21dc887ec87e74a6377d9832d327f67b60e454b45cf76c92` (+160 ms); comparator outputs `42dcde4f1c1db0a7dae29562d85f57055c62ea200e38f7e4c698300d1bb0a048` and `70d3f8198fa49f4036e14e3a958a863bd3098e0ffcf9b9bb7a928f1812606618`.

## 5. Real runs at the tested head (statistics, parity, A7; the record's two runs)

Both ran from the repository root at `5dfea45` on a clean tree, each writing its three outputs into its own temporary directory outside the repository (`<directory>/bench_report_<release_id>.json`, `parity_identity_<release_id>.log`, `transport_headers_<release_id>/`). Host facts the reports recorded: Linux, `ubuntu 24.04`, kernel `6.18.44-fc-v1300`, `x86_64`, "Intel(R) Xeon(R) Processor @ 2.10GHz", affinity 4, cgroup CPU and memory files absent, `MemTotal` 16,473,404 KiB, CPython 3.12.3; source `5dfea45`, tree `clean`. The tree was unchanged after both runs.

**`python -m tools.bench run --profile small --out <directory>/bench_report_<release_id>.json`**: exit 0 in 80.6 s; `overall_result` `PASS`; 12 entries, every entry `PASS` with exact counts (1,000 per warm entry, 20 per cold entry) and zero network attempts in every child; report SHA-256 `9abdf3df510fb736f169acfe7e4d5b13cd76696d266843553ff60960266f2408`. No budget applies to `small`.

| Unit | Warm p50 / p95 / p99 (ms) | Cold p50 / p95 / p99 (ms) |
| :- | :- | :- |
| compat_engine_core | 6.907 / 10.831 / 13.072 | 665.137 / 807.628 / 821.827 |
| presenter_emission | 0.064 / 0.088 / 0.102 | 70.994 / 82.226 / 95.132 |
| reader_dev_harness | 9.557 / 11.452 / 12.058 | 744.951 / 874.482 / 875.396 |
| narrative_selection_router | 0.267 / 0.351 / 0.499 | 81.111 / 100.149 / 101.264 |
| microbench_compat_core_computation | 2.781 / 4.740 / 4.989 | 651.686 / 782.602 / 793.640 |
| microbench_narrative_key_lookup | 0.009 / 0.013 / 0.026 | 83.329 / 91.189 / 94.634 |

**`python -m tools.bench run --profile default --temperature warm --out <directory>/bench_report_<release_id>.json`**: exit 0 in 173.7 s; `overall_result` `PASS`; 6 entries, 5,000 samples each, zero network attempts; report SHA-256 `20852ef929d65a7dd1768548b7c28955fffeabcc413d2161a7fea50a081c9ad8`.

| Unit | p50 / p95 / p99 (ms) | §6.2 budget (p95 / p99) | Hard conditions |
| :- | :- | :- | :- |
| compat_engine_core | 43.514 / 69.207 / 80.263 | PASS (69.207 ≤ 75; 80.263 ≤ 150) | ten categories PASS; governed math goldens REFERENCED |
| presenter_emission | 0.043 / 0.078 / 0.111 | PASS | canonical bytes PASS; Reader↔CLI parity PASS |
| reader_dev_harness | 54.511 / 79.378 / 92.350 | PASS | A3, A4, A7, closed-rails no-I/O PASS |
| narrative_selection_router | 0.256 / 0.393 / 8.577 | PASS | keys-only PASS |
| microbench_compat_core_computation | 2.999 / 5.356 / 119.699 | none (microbenchmark) | — |
| microbench_narrative_key_lookup | 0.010 / 0.023 / 0.048 | none (microbenchmark) | — |

The plan expected the Core budget to fail on a host like this one (its O-1). In this run the Core's p95 was 69.207 ms, within 75 ms. It is a single observation on a shared four-vCPU container, about 6 ms under the limit; the instruction's two earlier runs on the same kind of host gave 77.916 and 80.078 ms. Neither outcome is a criterion of this unit.

The governed-math-goldens condition the Core budget references: `python -m pytest tests/m10_v2/test_family_goldens.py` at `5dfea45`, 11 passed.

**Parity and A7, in both runs:** every run check `PASS` (`ab_ba_byte_identity`, `two_run_byte_identity`, `reader_cli_byte_identity`, `canonical_serialization`, `idempotence_preimage`, `cli_no_network`); transport checks `PASS` (`a7_capture`, `error_no_store`, `snapshot_headers_admitted`); `parity.network_guard` 3 processes (the parity process and the two CLI processes), 0 attempts; every Reader entry's `parity_bytes_identity` and every Presenter entry's `presenter_canonical_bytes` `PASS`, every router entry's `router_keys_only` `PASS`. Per ordered pair (alice→bob, bob→alice): Reader v1, second run and CLI `--dump-reader` SHA-256 `45ca6fb58434385739a959b8e1e96ef039fcfbb4071648471b097bd0e9ea35f0`; Presenter `c730bc9db781e3f1b69994c098293961f1933ad823673031042e8ec2afd43d49`; idempotence hash stored = recomputed `d60dbbe4865a2d94619ab46a142660947b369bbbcb4bdb309c7977e4048075f3`. Counters: `cli.stdout_ok` 2, `cli.stderr_typed` 0, `transport.etag_ok` 4, `transport.head_parity_ok` 4, `transport.cond_304` 1, `transport.no_store_ok` 3.

Transport snapshot SHA-256 values (identical in both runs): `reader_get_200.headers.txt` and `reader_head_200.headers.txt` `c953c08e…`; `reader_cond_304.headers.txt` `45390b9f…`; `writer_no_store.headers.txt` `7a09f05a…`; `error_no_store.headers.txt` `980f41cd…`. `reader_get_200.headers.txt` holds exactly: `content-type: application/json; charset=utf-8`, `content-length: 330`, `etag: "45ca6fb5…35f0"`, `cache-control: private, max-age=0, must-revalidate`, `vary: Authorization, Accept-Encoding`. Parity log SHA-256: `small` `70c59e20…`, `default` warm `a9e1c1c5…` (their entry lines differ).

## 6. Commands run at the tested head and their exit codes

Local, at `5dfea45` unless marked otherwise.

| Command | Result |
| :- | :- |
| The nine bench owner tests, one file at a time: `tests/ops/test_metrics_vocabulary.py`, `tests/tools/test_bench_governance_table.py`, `test_bench_stats.py`, `test_bench_compare.py`, `test_bench_parity.py`, `test_bench_report.py`, `test_bench_harness.py`, `test_bench_corpus.py`, `test_bench_expected.py` | 8, 6, 2,012, 65, 9, 99, 15 (the full `small` business-case test of WU-PR-03 included; 102.5 s), 6, 5 passed |
| On the identical uncommitted tree, one process: the nine owner tests, `tests/arch/test_arch_guards.py`, `tests/evidence/test_http_reader_ci_ownership.py`, `tests/evidence/test_architecture_snapshot.py`, `tests/tools/test_score_distribution.py`, `tests/tools/test_prepush_check.py`, `tests/evidence/test_determinism_gate_proofs.py`, `tests/http/test_reader_a7_transport.py`, `tests/reader_v1/test_goldens.py`, `tests/m10_v2/test_family_goldens.py`, `tests/ops/test_evidence_index.py`, `tests/qa/test_generate_epic_close_pack.py`, `tests/bodygraph/test_check_magic10_gate_readiness.py`, `tests/tools/test_pf_tool_inputs.py`, `tests/evidence/test_rails_ci_workflow_integration.py`, `tests/evidence/test_evidence_index_missing_state.py`, `tests/unit/test_check_direct_db_contract.py`, `tests/tools/test_pf_document_reader_guard.py`, `tests/unit/test_check_agents_md_citations.py` | 3,965 passed, 1 failed: `test_prepush_check.py::test_reports_on_a_clone_of_the_repository_are_read_only` compared a clone of `HEAD` (the old classifier) with the uncommitted classifier's target count; at `5dfea45` the file gives 78 passed |
| `python -m tools.bench expected --check` | exit 0 |
| `python -m pytest tests/m10_v2/test_family_goldens.py` | 11 passed |
| `python tools/evidence/update_evidence_index.py --check`, `orientation_demo.py --check`, `refresh_step_logs_manifest.py --check`, `ci/checks/check_evidence_index_hash.sh`, `validate_evidence_paths.py`, `ci/checks/check_mirror_schema.sh` (executed directly), `ci/checks/check_final_lf.sh`, `generate_architecture_snapshot.py --check` (the uncommitted tree, identical to `5dfea45`) | all exit 0 |
| `ci/checks/check_env_pins.sh`; `python scripts/release_id_recompute.py --check-manifest-only` | exit 0; exit 0 (`release_id` `c66d7e84231d6c6ec479870e53441cd4ae9390cd5f72ab7e6b6b82e039858c70`, INV-2) |
| `python3 ci/checks/check_agents_md_citations.py`; `tests/unit/test_check_agents_md_citations.py` | `AGENTS_MD_CITATIONS_OK`; 60 passed |
| `python tools/ci/prepush_check.py lanes build-notes` | PASS; `paths=27;lanes=product,compat,db,rails,evidence,qa,release`; 220 changed-test targets |
| `python tools/ci/prepush_check.py --path <p> membership`, all 27 changed paths | PASS; 27 not-member (INV-1) |
| INV-4 by path | repository-root files changed: `README.md`, `AGENTS.md` only (WU-PR-03's disposition) |

CI on pull request amthorn78/glow-hdengine-v2#899 at the tested head `5dfea45`:

- `image` run 47791863212: `verify / image` (job 146535820288) success; `publish` skipped.
- `ci` run 47791863230, job `test` 146535819799, success (2026-12-07T09:37:33Z to 10:15:09Z). Classification `CI_CHANGE_CLASSIFICATION:event=pull_request;reason=selected_lanes;paths=27;lanes=product,compat,db,rails,evidence,qa,release`. Affected behavioral tests in isolation (the 220 changed-test targets, the nine bench owner tests among them): 7,099 passed in 1,341.37 s. Every lane step passed, and the run ended with `CI_APPLICABILITY_AND_EXACT_HEAD_OK`. main has no branch protection or ruleset, so every triggered workflow is the required CI; no waiver.

## 7. The classifier entries and the architecture snapshot

- `ci/checks/classify_ci_changes.py`, `_BENCH_TOOL_TEST_OWNERS`: new rows `tools/bench/compare.py`, `parity.py`, `process_guard/sitecustomize.py`, `stats.py`; owners added to `__main__.py`, `child.py`, `governance_table.py`, `harness.py`, `report.py`, `surfaces.py`; every row keeps `tests/tools/test_bench_harness.py`. `_PRODUCT_TEST_OWNER_PATHS["engine/ops/metrics_vocabulary.py"]`: `tests/ops/test_metrics_vocabulary.py`, `tests/tools/test_bench_stats.py`, `tests/tools/test_bench_report.py` (lanes `{product, release}`). Before the change, the new paths were refused with `CI_BENCH_TOOL_OWNER_TEST_MISSING` and `CI_PRODUCT_OWNER_TEST_MISSING`.
- Architecture snapshot: `generate_architecture_snapshot.py --check` reported `STALE:artifacts/architecture/architecture_snapshot.keys_only.json` once the module existed. `python tools/evidence/generate_architecture_snapshot.py`, then `python tools/evidence/update_evidence_index.py`, then both `--check` exit 0. The snapshot's only change is one added finding: `engine/ops/metrics_vocabulary.py`, `allowed`, `bounded_static_locus`, no external-I/O symbols. The updater rewrote `artifacts/architecture/architecture_snapshot.keys_only.json.path_proof.txt`, `artifacts/evidence_index.jsonl`, its `.sha256` and their path proofs. No updater edit (INV-13).

## 8. Secret scan

No repository-wide secret-scan tool exists. Over the lines the implementation commit adds (`git diff -U0` of the 27 files), the pattern `(api[_-]?key|authorization|bearer|password|secret|token|DATABASE_URL|HD_API_KEY|GEO_API_KEY|HDAPI_BASE_URL|GITHUB_TOKEN)` matched only prose or identifiers with no value: the README's "no secret", a test variable named `token`, the word "token" in a docstring, and the regenerated snapshot line's file paths. The credential-shape pattern (`ghp_`, `github_pat_`, `AKIA`, private-key blocks, `xox`) matched nothing. Over the three outputs of both real runs, the only match is `vary: Authorization, Accept-Encoding`, a header name inside the Vary validator, not a credential; the credential-shape pattern matched nothing.

## 9. For the Epic's Doc-Delta (written at close, not by this pull request)

- The metrics vocabulary's path: `engine/ops/metrics_vocabulary.py`.
- The five members of `artifacts/bench/transport_headers_<RELEASE_ID>/`: `reader_get_200.headers.txt`, `reader_head_200.headers.txt`, `reader_cond_304.headers.txt`, `writer_no_store.headers.txt`, `error_no_store.headers.txt`.
