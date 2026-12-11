# HDE-EPIC044 WU-PR-13 — PR result record: release bench report for the final candidate

- Change: HDE-EPIC044 (EPIC). Work unit: WU-PR-13 (Distillation; Subtasks HDE-DIST004.1, HDE-DIST004.2 and HDE-DIST004.4 "satisfies", as the Plan maps them; status nonclaim). Requirements R-01, R-02, R-04; AC-01, AC-02, AC-04.
- Plan: `docs/ephemeral/HDE-EPIC044-WU-PR-13-pr-implementation-plan-v1.1.md` in `amthorn78/glow-docs`; the Product Owner gave Proceed on it. Instruction: `docs/ephemeral/HDE-EPIC044-WU-PR-13-pr-instruction-v1.0.md`. Rescope: HDE Build Notes addendum 2.21 (record `docs/ephemeral/HDE-EPIC044-PF10-build-notes-addendum-WU-PR-13-rescope-01-v1.0.md`).
- Base: `97ff2d016f17ac4191b88a308d7602e75fb0176a` (the merge of amthorn78/glow-hdengine-v2#912, WU-PR-14). The run was dispatched on `main` at this head.
- This record is written in the evidence commit and carries no hash of its own commit. Every value below is copied from the run's files or from the GitHub API; none is computed here.
- Nonclaims: controlled evidence; not production SLO attainment; not a QA verdict; no acceptance token; no PF09 status movement; no Ops, deployment, release or closure. The release admission result is reported here, not decided or repaired.

## 1. The run

| Field | Value |
| :- | :- |
| Workflow | `.github/workflows/release-bench.yml` (`release-bench`) |
| Run ID, attempt | 48751899887, 1 |
| Event, ref | `workflow_dispatch`, `main` |
| Head commit | `97ff2d016f17ac4191b88a308d7602e75fb0176a` |
| Created, started | 2026-12-11T09:12:31Z, 2026-12-11T09:12:31Z |
| Job `bench` (149869485530) | started 2026-12-11T09:12:35Z, completed 2026-12-11T10:17:09Z, `success` |
| Run updated, conclusion | 2026-12-11T10:17:10Z, `success` |
| Inputs | `candidate` `ghcr.io/amthorn78/glow-hdengine-v2@sha256:b46869960a595846326bbe7a0f976403a88a6f8b65d6bc91a5745d7531f18bf0`; `baseline` `ghcr.io/amthorn78/glow-hdengine-v2@sha256:1a265a2cf59c5fa39acafadf34d43a39e9dc5f07a8c9d0eabee664406a249fc6` |
| Artifact | `release-bench-97ff2d016f17ac4191b88a308d7602e75fb0176a-1`, ID 16509908147, 77,912 bytes, digest `sha256:739fded35bbae7014605069ff900e2822ecbbf567e7a91b7c29989b98d0e4377` |
| Downloaded zip SHA-256 | `739fded35bbae7014605069ff900e2822ecbbf567e7a91b7c29989b98d0e4377` (equal to the artifact digest) |
| `run_manifest.json` SHA-256 | `453c7ff8eba9134a092e86253485675e578d85cddeec75c56a51a965f4d9b2e5` (21,829 bytes) |
| Manifest | schema `hde_release_bench_run.v1`, `mode` `regression`, `failure` `null`, `run` `{"attempt": "1", "id": "48751899887"}`, 18 steps, 48 outputs |
| Integrity | every one of the 48 `outputs[]` entries exists with equal SHA-256 and size; no file other than `run_manifest.json` is unlisted |

Last lines of the job log:

```text
RELEASE_BENCH_RESULT:default:repeatability:FAIL
RELEASE_BENCH_RESULT:default:regression:FAIL
RELEASE_BENCH_RESULT:default:verify:FAIL
RELEASE_BENCH_RESULT:long:repeatability:FAIL
RELEASE_BENCH_RESULT:long:regression:FAIL
RELEASE_BENCH_RESULT:long:verify:FAIL
RELEASE_BENCH_COMPLETE
```

The run completed (`RELEASE_BENCH_COMPLETE`, `failure: null`). It is final, whatever it found. It is the unit's one run, and no second dispatch was made.

## 2. The two images (`run_manifest.json` `images`)

| Role | Digest reference | Source commit | `release_id` |
| :- | :- | :- | :- |
| candidate | `ghcr.io/amthorn78/glow-hdengine-v2@sha256:b46869960a595846326bbe7a0f976403a88a6f8b65d6bc91a5745d7531f18bf0` | `8e07d2280d68b032304c41fce5e3fde53af0eeaf` | `c66d7e84231d6c6ec479870e53441cd4ae9390cd5f72ab7e6b6b82e039858c70` |
| baseline | `ghcr.io/amthorn78/glow-hdengine-v2@sha256:1a265a2cf59c5fa39acafadf34d43a39e9dc5f07a8c9d0eabee664406a249fc6` | `adbf0af6f56333a1202b5b2d90f3be52d1bf656e` | `c66d7e84231d6c6ec479870e53441cd4ae9390cd5f72ab7e6b6b82e039858c70` |

Both `release_id` values equal the tree's, the SHA-256 of `catalog/manifest.json` (INV-2).

**Acceptance item 1** (the instruction's reading R-1, adopted by the plan):
- The committed report names the candidate by `comparability.source.commit` `8e07d228…` and by digest in `provenance.code_under_test.image`.
- It names the baseline in `comparisons[1].inputs.baseline`: `source_commit` `adbf0af6…`, `report_sha256` `784578b72b7da3c662ed181f03e53744634548964b0ad74185ff6e5ac88d8cda`.
- That `report_sha256` equals the manifest's SHA-256 of `default/baseline/bench_report.json`.
- The table above binds the baseline's source commit to its digest. The chain from digest to commit to report is closed for both images.

## 3. Rails and comparability

- `run_manifest.json` `rails`: `ALLOW_NETWORK=0`, `LANG=C`, `LC_ALL=C`, `SAFE_MODE=1`, `TZ=UTC`.
- The committed report's `comparability` block (copied): architecture `x86_64`; CPU `AMD EPYC 7763 64-Core Processor`; logical CPU allocation affinity 4, `cgroup_cpu_max` `max 100000`; memory `cgroup_memory_max` `max`, `mem_total_kib` 16366632; OS Linux, kernel `7.0.0-1020-azure`, `debian 13`; CPython 3.12.16; locale `LANG=C`, `LC_ALL=C`, `TZ=UTC`; `dependency_lock_sha256` `ae7ade4935059428acb244b315e696a66174034a71fa1ff1b2bf6b9855e9ec0b`; `fixture_manifest_sha256` `a7b19d5c7d1672d0c4f99ad74aca07be9ec4c2f6c6214681f447335ec748ee93`; `database_fixture_posture` `none`; histogram edges 0.25 to 5000 ms (16 edges); timer `time.perf_counter_ns`, `clock_gettime(CLOCK_MONOTONIC)`, `ns`; `rails_state` `closed`, network guard `audit_hook_refuse`; source commit `8e07d2280d68b032304c41fce5e3fde53af0eeaf`, tree `image`; `release_id` `c66d7e84…8c70`.

## 4. The committed files and the map

`<rid>` = `c66d7e84231d6c6ec479870e53441cd4ae9390cd5f72ab7e6b6b82e039858c70`. Each file was copied with `cp`, with no re-serialization. Each committed SHA-256 and size equals the manifest entry for its source path.

| Committed path | Source in the run | SHA-256 | Bytes |
| :- | :- | :- | -: |
| `artifacts/bench/bench_report_<rid>.json` | `default/regression.json` | `bfbaf23b55d2e934bbf07f5cc14c50338fc33e7292b8818589ce1e02b70af936` | 46551 |
| `artifacts/bench/parity_identity_<rid>.log` | `default/candidate-1/parity_identity_<rid>.log` | `b1dbb09404bf26d2ad1354eda6c5b8364b4769de564a6b74539c52f9e05f81e7` | 3518 |
| `artifacts/bench/transport_headers_<rid>/reader_get_200.headers.txt` | `default/candidate-1/transport_headers_<rid>/reader_get_200.headers.txt` | `c953c08eb3adc49bbe1312e6f5a3a2c2797bf57a0fb7c62f5dec014dc6e6ab54` | 227 |
| `artifacts/bench/transport_headers_<rid>/reader_head_200.headers.txt` | `default/candidate-1/transport_headers_<rid>/reader_head_200.headers.txt` | `c953c08eb3adc49bbe1312e6f5a3a2c2797bf57a0fb7c62f5dec014dc6e6ab54` | 227 |
| `artifacts/bench/transport_headers_<rid>/reader_cond_304.headers.txt` | `default/candidate-1/transport_headers_<rid>/reader_cond_304.headers.txt` | `45390b9f7a260fc136398c0dae90cd52af5e37625c3b960c3a829896cd835245` | 161 |
| `artifacts/bench/transport_headers_<rid>/writer_no_store.headers.txt` | `default/candidate-1/transport_headers_<rid>/writer_no_store.headers.txt` | `7a09f05acf0b30ad8fa7757203153c7581fe8ebf0004e218daec9ab0af881bfa` | 89 |
| `artifacts/bench/transport_headers_<rid>/error_no_store.headers.txt` | `default/candidate-1/transport_headers_<rid>/error_no_store.headers.txt` | `980f41cd129a2d9464e051a820b60c46343a8bca443d38c6ab908a1b89e1e093` | 90 |

Why these sources:
- The release comparator is `default`. `default/regression.json` is the only output holding the candidate's `default` warm and cold entries, both comparisons, `overall_result` and the release admission result.
- Its `parity` and `transport` blocks are candidate-1's, so the parity log and snapshots are candidate-1's `default` run.
- `long/regression.json` is not committed (SHA-256 in the manifest; results in section 5); the family has one report.

Other run reports named in the comparisons (manifest SHA-256): `default/candidate-1/bench_report.json` `57fca98eee1de000e43e55bdce364a17a9a2d41d6d484021cbaa7ac0b12e7e04`; `default/candidate-2/bench_report.json` `fc60bc6c229a8a1d8b03a2b4efcce2447451b1c4f488f5abd008dd88675387c9`; `default/baseline/bench_report.json` `784578b72b7da3c662ed181f03e53744634548964b0ad74185ff6e5ac88d8cda`.

## 5. Results, as the run gives them

`default/slo_verify.txt`:

```text
SLO_VERIFY:budgets:PASS
SLO_VERIFY:parity:PASS
SLO_VERIFY:transport:PASS
SLO_VERIFY:rails:PASS
SLO_VERIFY:comparisons:FAIL:comparison_failed
SLO_VERIFY:overall:FAIL:overall_result_failed
SLO_VERIFY:release_performance_admission:FAIL:bound:p99:repeatability:narrative_selection_router.default.warm
SLO_VERIFY:FAIL
```

`long/slo_verify.txt`:

```text
SLO_VERIFY:budgets:NOT_APPLICABLE:no_budgeted_entry
SLO_VERIFY:parity:PASS
SLO_VERIFY:transport:PASS
SLO_VERIFY:rails:PASS
SLO_VERIFY:comparisons:FAIL:comparison_failed
SLO_VERIFY:overall:FAIL:overall_result_failed
SLO_VERIFY:release_performance_admission:NOT_APPLICABLE:profile_not_default
SLO_VERIFY:FAIL
```

**Release admission result of the committed report** (`release_performance_admission`, verbatim): `result` `FAIL`; `reasons` `["bound:p99:repeatability:narrative_selection_router.default.warm"]`. Its `entries` are the eight release-comparator entries: the four governed surfaces (`compat_engine_core`, `presenter_emission`, `reader_dev_harness`, `narrative_selection_router`) at `default` warm and cold.

The failing check behind the reason: the repeatability comparison, `narrative_selection_router` `default` warm, `p99`. First 5,444,573 ns, second 10,875,152 ns, delta 5,430,579 ns, limit 2,000,000 ns, `FAIL`. Its `p50`, `p95` and histogram-distance checks are `PASS` (`D` 49/5000 against 1/20, edge 0.25 ms excluded).

**Q-06 re-entry condition, as the reason shows it.** The reason is a `bound:p99:` reason on a governed surface (`narrative_selection_router`) of the release comparator (`default` warm). This is the condition the Q-06 decision v1.0 names for re-entry ("a percentile bound fails on a governed surface of the release comparator"). Under HDE Build Notes addendum 2.8 R-3, the candidate is not performance-admitted, WU-OPS-02's preflight does not pass, and the matter goes to the Product Owner. This record decides nothing about it.

Every other non-`PASS` comparator check in the run, recorded as found:

| Profile | Comparison | Entry | Check | Values |
| :- | :- | :- | :- | :- |
| `default` | repeatability | `microbench_compat_core_computation` warm | `p95` | first 39,442,457 ns, second 43,525,477 ns, delta 4,083,020 ns, limit 3,944,245.7 ns |
| `default` | regression | `microbench_compat_core_computation` warm | histogram distance | `D` 183/2500 against 1/20 |
| `long` | repeatability | `narrative_selection_router` warm | `p99` | first 15,691,623 ns, second 31,810,588 ns, delta 16,118,965 ns, limit 2,353,743.45 ns |
| `long` | regression | `narrative_selection_router` warm | `p99` | delta 10,300,117 ns, limit 2,000,000 ns |

The microbenchmarks and the `long` profile are recorded results, not admission conditions. `overall_result` of the committed report is `FAIL`, but admission is read from the release admission result, not from `overall_result`.

**Items 2 and 3, read from the committed report.**
- Each of the twelve `default` entries (the four governed surfaces and the two microbenchmarks, warm and cold) has `result` `PASS`.
- Each has `collected` equal to `expected` (5,000 warm, 50 cold), with `failed`, `missing`, `replaced`, `retries` and `timeouts` all 0.
- `rails_state` is `closed` and `provenance.parent_guard_attempts` is 0.
- `parity.result` is `PASS`, with `network_guard.attempts` 0 over 3 processes. `transport.result` is `PASS`.
- Each governed `default` warm `budget.result` is `PASS`.

## 6. Facts for HDE Build Notes addendum 2.20 O-1 (not admission inputs)

| Report | Governed `default` warm `budget.result` (Core, Presenter, Reader, Router) | `provenance.parent_guard_attempts` | Equal to candidate-1's |
| :- | :- | -: | :- |
| candidate-1 (`default/candidate-1/bench_report.json`) | PASS, PASS, PASS, PASS | 0 | — |
| candidate-2 (`default/candidate-2/bench_report.json`) | PASS, PASS, PASS, PASS | 0 | yes |
| baseline (`default/baseline/bench_report.json`) | PASS, PASS, PASS, PASS (O-1 asks only for its guard attempts) | 0 | yes |

All three reports also read parity `PASS` (attempts 0), transport `PASS` and `rails_state` `closed`. The admission result is unchanged by these facts.

## 7. Credential scan (INV-14)

The scan of plan v1.1 P-6 (its `grep -n -i -E` pattern, verbatim there) ran over the seven committed files and over this record. Counts per file:

| File | Count |
| :- | -: |
| `bench_report_<rid>.json` | 0 |
| `parity_identity_<rid>.log` | 0 |
| `reader_get_200.headers.txt` | 1 |
| `reader_head_200.headers.txt` | 1 |
| `reader_cond_304.headers.txt` | 1 |
| `writer_no_store.headers.txt` | 0 |
| `error_no_store.headers.txt` | 0 |
| this record | 0 |

**Each of the three matches** is the first member of the value of the response header `vary`, in the line the snapshot holds at its SHA-256 above. That member names a request header the response varies on and carries no credential value.
- The `vary` line is the A7 transport header that HDE Governance requires on every Reader response (`A7_VARY_AUTH_AE_OK`).
- It is the fixed constant `VARY_VAL` in `adapter/etag_core.py`.
- The snapshots must record A7 results (AC-02), so every lawful run of the harness contains it.

**A stricter check** found nothing in the seven files:
- The snapshots' header names are only `cache-control`, `content-length`, `content-type`, `etag` and `vary`.
- No line's header name is one of the header names the pattern lists or their proxy and response-setting variants.
- No credential value of the pattern's shapes (a token-scheme credential, a key or access-key form, a PEM block, a GitHub token form, or a JSON web token) appears in any file.

## 8. The one test edit (HDE Build Notes addendum 2.21 R-1)

- File: `tests/evidence/test_evidence_index_missing_state.py`. Base blob at `97ff2d0`: `68b552e57a78ec97a56b371b140dd0e8f69a4cd6`.
- The approved diff was extracted from §1.1 of `docs/ephemeral/HDE-EPIC044-WU-PR-13-rescope-proposal-v1.0.md` in `amthorn78/glow-docs`. Its SHA-256 is `dbeca558d01f236a9b8056ba0c5e975df64f0c9a4449ca91498737430000a934`, equal to addendum 2.21's `approved_delta_digest`.
- It was applied with `git apply` to the unchanged base file. `git diff --numstat 97ff2d0 -- <file>` prints `7	2`.
- Equality test: the base file with the approved diff applied, in a new empty directory, is byte-equal to the committed file (`cmp` exit 0).
- It enters this commit together with the complete family, as R-2 requires. No other line of the module changes, and no test is skipped, deselected or removed.

The lane's counts and hosted CI follow the tree they describe, so this record does not carry them. They are in the PR-30 result in `amthorn78/glow-docs`.
