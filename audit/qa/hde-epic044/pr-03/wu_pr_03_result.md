# HDE-EPIC044 WU-PR-03 — PR result record: bench harness, profiles, run shapes and surfaces

- Change: HDE-EPIC044 (EPIC). Work unit: WU-PR-03 (Distillation; Subtask HDE-DIST004.1, R-01, advances).
- Plan: `docs/ephemeral/HDE-EPIC044-WU-PR-03-pr-implementation-plan-v1.0.md` in `amthorn78/glow-docs`; the Product Owner gave Proceed on it. Instruction: `docs/ephemeral/HDE-EPIC044-WU-PR-03-pr-instruction-v1.0.md`.
- Base: `b29599ff43d45882043c922e5e978feb62b3f46e`. Implementation commits: `d2402111dcd0fa6f1e2ae77b66f400f25b797e3d`, then `99b318cdce894bf20b164f14dc4cf447708fb9f9`, which moves the guard's installation from import time to `child.main()` after CI on `d2402111` failed (§6). Tested head: `99b318cdce894bf20b164f14dc4cf447708fb9f9`.
- This record is written in the second commit and carries no hash of its own commit. The PR-30 result in `amthorn78/glow-docs` maps this record's SHA-256 to the tested head.
- Local interpreter: CPython 3.12.3, in an environment installed by `AGENTS.md`'s readiness rule (`INSTALLED_SET_OK:subset:17`); closed rails `LC_ALL=C LANG=C TZ=UTC SAFE_MODE=1 ALLOW_NETWORK=0`.
- Nonclaims: no benchmark result, no SLO result, no release admission. No QA verdict, acceptance token, PF09 status movement, Ops, deployment or closure. The bench report produced below is a transient local file, not governed evidence, and is not committed.

## 1. The run-shape table and its comparison with HDE Governance §6.1.3 (criterion 1)

`tools/bench/governance_table.py` holds the six rows, the sixteen histogram edges and the timer unit `ns`. `tests/tools/test_bench_governance_table.py` parses the six data rows of HDE Governance §6.1.3 and the edge line of §6.1.2, copied verbatim from PF04-Canon-HDE-Governance v2.8.15 in `amthorn78/glow-docs`, and asserts equality field for field: 4 passed.

| Profile | Temperature | Processes | Warm-up total / per process | Measured total / per process | Concurrency | Timeout ms | Release use |
| :- | :- | -: | -: | -: | -: | -: | :- |
| small | warm | 2 | 100 / 50 | 1,000 / 500 | 1 | 5,000 | Pull-request smoke only |
| default | warm | 5 | 500 / 100 | 5,000 / 1,000 | 4 | 5,000 | Required release comparator |
| long | warm | 10 | 1,000 / 100 | 20,000 / 2,000 | 8 | 5,000 | Capacity and pre-release evidence |
| small | cold | 20 | 0 / 0 | 20 / 1 | 1 | 15,000 | Smoke observation |
| default | cold | 50 | 0 / 0 | 50 / 1 | 1 | 15,000 | Required release cold-start comparator |
| long | cold | 100 | 0 / 0 | 100 / 1 | 1 | 15,000 | Capacity and pre-release evidence |

Histogram edges (ms): `0.25, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 300, 500, 750, 1000, 2000, 5000`.

## 2. The fixture manifest (criterion 4; HDE Build Notes addendum 2.2 R-1)

- `tools/bench/fixture_manifest.json`, 339 bytes, canonical JSON; manifest digest (SHA-256 of the file) `a7b19d5c7d1672d0c4f99ad74aca07be9ec4c2f6c6214681f447335ec748ee93`.
- Contents: `corpus_rule` "HDE Build Notes addendum 2.2 R-1"; `fixtures/charts/alice.json` SHA-256 `9e4237b9cc406d2fc21d83789536a3dd892c808f68a18bb1a21ee569fa4a87ed`; `fixtures/charts/bob.json` SHA-256 `18b5240c60fd631258c5fb90cd6b0cdcb81342d0e6f3480c280c3dcb424bd4c9`; `schema_version` `hde_bench_fixture_manifest.v1`.
- Pairs, in ASCII order, round-robin: alice→bob, bob→alice. Self-pairs are not formed (ineligible).
- Posture: tracked harness input, not governed evidence; no Index row or path proof (plan §6.5).
- `tests/tools/test_bench_corpus.py`: 6 passed, among them the addendum's two SHA-256 values, and a changed fixture refused with `BENCH_FIXTURE_DIGEST_MISMATCH:fixtures/charts/bob.json` and then giving a different manifest digest.

## 3. The pinned expected results (instruction S-3)

- Source: `python -m tools.bench expected --write`, which runs the product's own path (`resolve_compat_chart(..., source_policy="local")`, `evaluation_party`, `evaluate_pair`, `emit_public`, and `GET /reader?v=1` on the dev application). `expected --check`: exit 0.
- `tools/bench/expected_results.json`: 7,529 bytes; SHA-256 `1fb0025fde5fe76a99a809236d68bcbaddfd2364dae834a411019d2b620cf560`; `release_id` `c66d7e84231d6c6ec479870e53441cd4ae9390cd5f72ab7e6b6b82e039858c70`; `fixture_manifest_sha256` equal to §2's digest.
- Expected scores and bands, both pairs (equal, because `evaluate_pair` orients the pair): harmony 40 Open, heat 31 Cool, communication 48 Warm, alignment 38 Cool, comfort 40 Open, consistency 42 Open, expansion 24 Cool, creativity 51 Warm, drive 35 Cool, balance 55 Open. Compat emission SHA-256 `c730bc9db781e3f1b69994c098293961f1933ad823673031042e8ec2afd43d49`; dev Reader v1 body SHA-256 `45ca6fb58434385739a959b8e1e96ef039fcfbb4071648471b097bd0e9ea35f0`.
- Anchors, by `tests/tools/test_bench_expected.py` (5 passed): the category order equals the `category_id` order of `catalog/magic10_mechanics_v2.json`'s `center_map`; the Reader digests equal `ab_sha256` and `ba_sha256` of `audit/gates/parity/reader_cli/summary.json`; the harmony band equals `audit/gates/parity/reader_cli/ab.json`'s; an expectation for another release is refused with `BENCH_EXPECTATION_RELEASE_MISMATCH`.

## 4. The business-case measure (the `small` profile, every unit, exact counts, closed rails)

- Command, at the tested head `99b318cd` on a clean tree, from the repository root: `python -m tools.bench run --profile small --out <temporary directory outside the repository>/bench_report_c66d7e84231d6c6ec479870e53441cd4ae9390cd5f72ab7e6b6b82e039858c70.json`.
- Result: exit 0; `overall_result` `PASS`; 12 entries; started 2026-12-07T03:46:50Z, finished 03:47:44Z (53.9 s). The tree was clean before and after. The same command at `d2402111` (03:22:42Z to 03:23:36Z, 54.0 s) gave the same result.
- The report (transient, not committed): 13,506 bytes; SHA-256 `6cd88416b42019c949a03a800e96c6664b1a50da0bee776d33dd36306843e7da`. `source` `{"commit": "99b318cdce894bf20b164f14dc4cf447708fb9f9", "tree": "clean"}`; `release_id` and `fixture_manifest_sha256` as §2 and §3; `dependency_lock_sha256` `ae7ade4935059428acb244b315e696a66174034a71fa1ff1b2bf6b9855e9ec0b`.

| Unit | Temperature | Collected / expected | Timeouts | Failed | Missing | Network attempts / processes | Correctness | Result |
| :- | :- | -: | -: | -: | -: | -: | :- | :- |
| compat_engine_core | warm | 1,000 / 1,000 | 0 | 0 | 0 | 0 / 2 | PASS | PASS |
| compat_engine_core | cold | 20 / 20 | 0 | 0 | 0 | 0 / 20 | PASS | PASS |
| presenter_emission | warm | 1,000 / 1,000 | 0 | 0 | 0 | 0 / 2 | PASS | PASS |
| presenter_emission | cold | 20 / 20 | 0 | 0 | 0 | 0 / 20 | PASS | PASS |
| reader_dev_harness | warm | 1,000 / 1,000 | 0 | 0 | 0 | 0 / 2 | PASS | PASS |
| reader_dev_harness | cold | 20 / 20 | 0 | 0 | 0 | 0 / 20 | PASS | PASS |
| narrative_selection_router | warm | 1,000 / 1,000 | 0 | 0 | 0 | 0 / 2 | PASS | PASS |
| narrative_selection_router | cold | 20 / 20 | 0 | 0 | 0 | 0 / 20 | PASS | PASS |
| microbench_compat_core_computation | warm | 1,000 / 1,000 | 0 | 0 | 0 | 0 / 2 | PASS | PASS |
| microbench_compat_core_computation | cold | 20 / 20 | 0 | 0 | 0 | 0 / 20 | PASS | PASS |
| microbench_narrative_key_lookup | warm | 1,000 / 1,000 | 0 | 0 | 0 | 0 / 2 | PASS | PASS |
| microbench_narrative_key_lookup | cold | 20 / 20 | 0 | 0 | 0 | 0 / 20 | PASS | PASS |

Host facts the report recorded: Linux, Ubuntu 24.04, kernel 6.18.44-fc-v1252; x86_64; "Intel(R) Xeon(R) Processor @ 2.10GHz"; CPU affinity 4, cgroup `cpu.max` absent; MemTotal 16,473,424 KiB, cgroup `memory.max` absent; CPython 3.12.3; timer `time.perf_counter_ns` on `clock_gettime(CLOCK_MONOTONIC)`, unit `ns`; child environment `LC_ALL=C LANG=C TZ=UTC SAFE_MODE=1 ALLOW_NETWORK=0 APP_ENV=dev PYTHONHASHSEED=0`; database-fixture posture `none`. The same run inside `tests/tools/test_bench_harness.py`'s business-case test passed locally (§6). A report on this corpus establishes no Human Design provenance under HDE Governance §6.2 and no production SLO attainment.

## 5. The no-connection guard (criterion 6)

- In the measure of §4, every one of the 132 child processes reported zero refused network attempts, and the parent reported zero (`parent_guard_attempts` 0).
- `tests/tools/test_bench_harness.py::test_importing_the_harness_installs_no_guard`: importing every bench module in a fresh process installs no guard (it reports an installed guard on `d2402111`).
- `tests/tools/test_bench_harness.py::test_the_guard_refuses_and_counts_every_network_attempt`: a loopback `connect`, a `getaddrinfo` and a UDP `sendto` were each refused (`BENCH_NETWORK_REFUSED:socket.connect`, `:socket.getaddrinfo`, `:socket.sendto`) and counted (3). A record with one attempt fails its entry (`BENCH_NETWORK_ATTEMPT`).

## 6. Commands run at the tested head and their exit codes

Local. The first rows ran on the tested head `99b318cd`; the rows marked `d2402111` ran on the first implementation commit, whose only later change is the guard's installation point in `tools/bench/child.py` and one added test.

| Command | Result |
| :- | :- |
| `python -m pytest -q -p no:cacheprovider` over the five bench owner tests with `tests/arch/test_arch_guards.py` and `tests/evidence/test_http_reader_ci_ownership.py` | 103 passed (95 owner, 8 guards) |
| `python -m pytest` in one process over `tests/ops/test_post_deploy_smoke.py`, `tests/scripts/test_dev_sampler_healthcheck.py`, `tests/scripts/test_dev_start_reader.py`, `tests/unit/test_no_io_guard.py` and the five bench owner tests (the 61 tests CI failed on `d2402111`, run with the bench modules imported) | 167 passed |
| `d2402111`: `python -m pytest` over `tests/tools/test_score_distribution.py`, `tests/http/test_reader_a7_transport.py`, `tests/reader_v1/test_goldens.py`, `tests/evidence/test_evidence_tool_ownership.py`, `tests/qa/test_qa_tool_ownership.py`, `tests/tools/test_pf_document_reader_guard.py`, `tests/bodygraph/test_check_magic10_gate_readiness.py`, `tests/config/test_config_artifacts.py`, `tests/evidence/test_hde_epic043_cut_record.py` (with the two guards above) | 545 passed |
| `d2402111`: `python -m pytest` over `tests/ops/test_evidence_index.py`, `tests/tools/test_pf_tool_inputs.py`, `tests/evidence/test_evidence_index_missing_state.py`, `tests/qa/test_generate_epic_close_pack.py` | 1,117 passed |
| `python -m pytest tests/evidence/test_rails_ci_workflow_integration.py` (with `tests/tools/test_prepush_check.py`, before `d2402111` was committed) | 316 passed, 1 failed: the clone test compared a clone of `HEAD` without the then-uncommitted classifier change. `d2402111`: `tests/tools/test_prepush_check.py` 78 passed |
| `python -m pytest tests/tools/test_prepush_check.py` at `99b318cd` | 78 passed |
| `d2402111`: `python tools/evidence/update_evidence_index.py --check`, `orientation_demo.py --check`, `refresh_step_logs_manifest.py --check`, `ci/checks/check_evidence_index_hash.sh`, `validate_evidence_paths.py`, `ci/checks/check_mirror_schema.sh`, `ci/checks/check_final_lf.sh`, `generate_architecture_snapshot.py --check` | each exit 0 |
| `d2402111`: `ci/checks/check_env_pins.sh`; `python scripts/release_id_recompute.py --check-manifest-only` | exit 0; exit 0 (`release_id` `c66d7e84231d6c6ec479870e53441cd4ae9390cd5f72ab7e6b6b82e039858c70`, INV-2) |
| `d2402111`: `python3 ci/checks/check_agents_md_citations.py`; `tests/unit/test_check_agents_md_citations.py` | `AGENTS_MD_CITATIONS_OK`; 60 passed |
| `python -m tools.bench expected --check` | exit 0 |
| `d2402111`: `python tools/ci/prepush_check.py lanes build-notes` | PASS; `lanes=product,compat,db,rails,evidence,qa,release`; 216 changed-test targets |
| `d2402111`: `python tools/ci/prepush_check.py --path <p> membership`, all 20 changed paths | PASS; 20 not-member (INV-1) |

CI on pull request amthorn78/glow-hdengine-v2#898:

- `d2402111`: `image` run 47742160228, `verify / image` success. `ci` run 47742160214, job `test` 146375594019: failure. The affected-tests step ran 4,968 tests: 61 failed, 4,907 passed. Every failure was `PermissionError: BENCH_NETWORK_REFUSED:socket.getaddrinfo` or `:socket.bind` in a test that opens a socket (`tests/ops/test_post_deploy_smoke.py` 49, `tests/scripts/test_dev_start_reader.py` 10, `tests/scripts/test_dev_sampler_healthcheck.py` 1, `tests/unit/test_no_io_guard.py` 1): importing `tools.bench.child` at collection had installed the guard in pytest's own process. The later lanes were skipped as a consequence. Corrected by `99b318cd`.
- `99b318cd` (the tested head): `ci` run 47744842291, job `test` 146384167441, success (2026-12-07T03:48:00Z to 04:25:48Z). Classification `paths=20;lanes=product,compat,db,rails,evidence,qa,release`. Affected tests in isolation: 4,969 passed. Product lane 85 passed; CLI and compatibility lane 199 passed, 3 skipped, 2 xfailed; database lane 270, 120, 113 and 155 passed; rails lane 239 passed; evidence lane 209 passed; QA lane 488 passed; release lane 103 passed and the exact-source attestation built and verified; the applicability and clean-tree check passed. `image` run 47744842324, `verify / image` success.

## 7. The classifier entries

`ci/checks/classify_ci_changes.py`: `_BENCH_TOOL_PREFIX = "tools/bench/"`; `_BENCH_TOOL_LANES = {"product"}`; `_BENCH_TOOL_TEST_OWNERS`, one entry per file under the prefix; `_bench_tool_owner_targets`, fail-closed with `CI_BENCH_TOOL_OWNER_TEST_MISSING:<path>` and `CI_BENCH_TOOL_OWNER_TEST_INVALID`; wired into `changed_test_targets` and `_lanes_for_path`; the owners join `_registered_owner_test_paths`, so full validation runs them. The owner tests under `tests/tools/` take the existing `{product, release}` rule; this record and the registration file take `{evidence}`.

## 8. Secret scan

No repository-wide secret-scan tool exists. Over the 20 files the implementation commit adds or changes, the command was `git diff --name-only b29599ff d2402111 | xargs grep -n -I -i -E '(api[_-]?key|authorization|bearer|password|secret|token|DATABASE_URL|HD_API_KEY|GEO_API_KEY|HDAPI_BASE_URL|GITHUB_TOKEN)'`. No new file under `tools/bench/` or `tests/tools/` had a hit. Every hit in `ci/checks/classify_ci_changes.py` is a pre-existing line (test and tool path names, a comment, a byte token and variable names). The two hits in the added `README.md` lines are prose ("no secret", "value-free token"). No value of a secret, header or payload appears. The credential-shape pattern (`ghp_`, `github_pat_`, `AKIA`, private-key blocks, `xox`) matched 0 lines. The same scan runs over this record's commit before it is pushed.

## 9. For the Epic's Doc-Delta (written at close, not by this pull request)

- The fixture-manifest path: `tools/bench/fixture_manifest.json`.
- The report's field list: `schema_version`; `statements` (`corpus`, `provenance`, `slo`); `comparability` (`source.commit`, `source.tree`, `release_id`, `fixture_manifest_sha256`, `python.implementation`, `python.version`, `dependency_lock_sha256`, `os.family`, `os.version`, `os.kernel`, `architecture`, `cpu_model`, `logical_cpu_allocation.affinity`, `logical_cpu_allocation.cgroup_cpu_max`, `memory_allocation.mem_total_kib`, `memory_allocation.cgroup_memory_max`, `locale.LC_ALL`, `locale.LANG`, `locale.TZ`, `rails.SAFE_MODE`, `rails.ALLOW_NETWORK`, `rails.rails_state`, `rails.child_environment`, `rails.network_guard`, `database_fixture_posture`, `timer.unit`, `timer.source`, `timer.clock`, `histogram_edges_ms`); per entry `surface`, `kind`, `profile`, `cache_temperature`, `profile_definition`, `process_replica_count`, `warmup_count`, `measurement_count`, `concurrency`, `timeout_ms`, `workers`, `threads`, `correctness`, `samples` (`expected`, `collected`, `timeouts`, `failed`, `missing`, `replaced`, `retries`), `network_guard`, `result`; `overall_result`; `provenance`.
