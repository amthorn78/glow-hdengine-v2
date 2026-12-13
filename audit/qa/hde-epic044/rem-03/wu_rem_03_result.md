# HDE-EPIC044 WU-REM-03 — PR result record: release bench report for the replacement final candidate

- Change: HDE-EPIC044 (EPIC). Work unit: WU-REM-03 (Distillation; Subtasks HDE-DIST004.1, HDE-DIST004.2 and HDE-DIST004.4, "as WU-PR-13, for the replacement final candidate's results", as Plan v1.3 §6.2 maps them; status nonclaim). Requirements R-01, R-02, R-04; AC-01, AC-02, AC-04, for the replacement final candidate.
- Plan: `docs/ephemeral/HDE-EPIC044-WU-REM-03-pr-implementation-plan-v1.0.md` in `amthorn78/glow-docs`; the Product Owner gave Proceed on it. Instruction: `docs/ephemeral/HDE-EPIC044-WU-REM-03-pr-instruction-v1.0.md`. Canon: HDE Build Notes addendum 2.24 R-4 (this location, CC-12), R-5 (admission), R-6 (A7 proof sources, CC-5); addendum 2.8 R-3 (the release admission result).
- Base: `d77f1531d7935015218edb043f1025561c7ec4d6` (the merge of amthorn78/glow-hdengine-v2#916, WU-REM-02). The run was dispatched on `main` at this head.
- This record is written in the evidence commit and carries no hash of its own commit. Every value below is copied from the run's files or from the GitHub API; only SHA-256 and size comparisons are computed here.
- Nonclaims: controlled evidence; not production SLO attainment; not a QA verdict; no acceptance token; no PF09 status movement; no Ops, deployment, release or closure. The release admission result is reported here, not decided or repaired. WU-PR-13's recorded result and disposition are not reopened. The two measured images run the same service code and differ only in the release runbook, so the regression comparison shows no performance effect of Stage B's units; WU-PR-13's recorded regression stays the record of that effect (RK-26).

## 1. The run

| Field | Value |
| :- | :- |
| Workflow | `.github/workflows/release-bench.yml` (`release-bench`) |
| Run ID, attempt | 49161285168, 1 |
| Event, ref | `workflow_dispatch`, `main` |
| Head commit | `d77f1531d7935015218edb043f1025561c7ec4d6` |
| Created, started | 2026-12-13T20:42:17Z, 2026-12-13T20:42:17Z |
| Job `bench` (151230539952) | started 2026-12-13T20:42:21Z, completed 2026-12-13T21:25:26Z, `success` |
| Run updated, conclusion | 2026-12-13T21:25:27Z, `success` |
| Inputs | `candidate` `ghcr.io/amthorn78/glow-hdengine-v2@sha256:d59b5906ab2b1d50a4484f37ee8c37c9f3b5f5bb4de2897c5e213eb6aba3188e`; `baseline` `ghcr.io/amthorn78/glow-hdengine-v2@sha256:d64bdd8dbf9850128f2a3db35cbf27964cdc5aab7ab5422c803b440adbe490ad` |
| Artifact | `release-bench-d77f1531d7935015218edb043f1025561c7ec4d6-1`, ID 16698260651, 77,440 bytes, digest `sha256:cab72bb116ab8611e22c25f4bec6bfa18f932b727570524e9592ce82c6bc8ace` |
| Artifact expiry | **2027-03-13T20:42:18Z** (90-day retention) |
| Downloaded zip SHA-256 | `cab72bb116ab8611e22c25f4bec6bfa18f932b727570524e9592ce82c6bc8ace` (equal to the artifact digest) |
| `run_manifest.json` SHA-256 | `5333a8e700fe7c17495d4d665148fa6d117273e7c390537d17f7467dfe963161` (21,830 bytes) |
| Manifest | schema `hde_release_bench_run.v1`, `mode` `regression`, `failure` `null`, `run` `{"attempt": "1", "id": "49161285168"}`, 18 steps, 48 outputs |
| Integrity | every one of the 48 `outputs[]` entries exists with equal SHA-256 and size; no file other than `run_manifest.json` is unlisted |

Last lines of the job log:

```text
RELEASE_BENCH_RESULT:default:repeatability:FAIL
RELEASE_BENCH_RESULT:default:regression:PASS
RELEASE_BENCH_RESULT:default:verify:FAIL
RELEASE_BENCH_RESULT:long:repeatability:PASS
RELEASE_BENCH_RESULT:long:regression:PASS
RELEASE_BENCH_RESULT:long:verify:PASS
RELEASE_BENCH_COMPLETE
```

The run completed (`RELEASE_BENCH_COMPLETE`, `failure: null`). It is final, whatever it found. It is the unit's one run, and no second dispatch was made.

## 2. The two images (`run_manifest.json` `images`)

| Role | Digest reference | Source commit | `release_id` |
| :- | :- | :- | :- |
| candidate | `ghcr.io/amthorn78/glow-hdengine-v2@sha256:d59b5906ab2b1d50a4484f37ee8c37c9f3b5f5bb4de2897c5e213eb6aba3188e` | `d77f1531d7935015218edb043f1025561c7ec4d6` | `c66d7e84231d6c6ec479870e53441cd4ae9390cd5f72ab7e6b6b82e039858c70` |
| baseline | `ghcr.io/amthorn78/glow-hdengine-v2@sha256:d64bdd8dbf9850128f2a3db35cbf27964cdc5aab7ab5422c803b440adbe490ad` | `350b8e4b30d77f7931db86fe6f0bf281bde869f5` | `c66d7e84231d6c6ec479870e53441cd4ae9390cd5f72ab7e6b6b82e039858c70` |

Both `release_id` values equal the tree's, the SHA-256 of `catalog/manifest.json` (INV-2). Both references equal the dispatch inputs.

**Acceptance item 2** (the instruction's reading R-1):
- The committed report names the candidate by `comparability.source.commit` `d77f1531d7935015218edb043f1025561c7ec4d6` and by digest in `provenance.code_under_test.image` `ghcr.io/amthorn78/glow-hdengine-v2@sha256:d59b5906ab2b1d50a4484f37ee8c37c9f3b5f5bb4de2897c5e213eb6aba3188e`.
- It names the baseline in `comparisons[1].inputs.baseline`: `source_commit` `350b8e4b30d77f7931db86fe6f0bf281bde869f5`, `release_id` `c66d7e84231d6c6ec479870e53441cd4ae9390cd5f72ab7e6b6b82e039858c70`, `report_sha256` `fbaa03b7a04db703be5989e06fa7fcaa32a69f8515f943a48b56e1a07df019f1`.
- That `report_sha256` equals the manifest's SHA-256 of `default/baseline/bench_report.json` (`fbaa03b7a04db703be5989e06fa7fcaa32a69f8515f943a48b56e1a07df019f1`).
- The table above binds each source commit to its digest. The chain from digest to commit to report is closed for both images.

## 3. Rails and comparability

- `run_manifest.json` `rails`: `ALLOW_NETWORK=0`, `LANG=C`, `LC_ALL=C`, `SAFE_MODE=1`, `TZ=UTC`.
- The committed report's `comparability` block, copied:

```json
{"architecture": "x86_64", "cpu_model": "Intel(R) Xeon(R) 6975P-C", "database_fixture_posture": "none", "dependency_lock_sha256": "ae7ade4935059428acb244b315e696a66174034a71fa1ff1b2bf6b9855e9ec0b", "fixture_manifest_sha256": "a7b19d5c7d1672d0c4f99ad74aca07be9ec4c2f6c6214681f447335ec748ee93", "histogram_edges_ms": ["0.25", "0.5", "1", "2", "5", "10", "20", "50", "100", "200", "300", "500", "750", "1000", "2000", "5000"], "locale": {"LANG": "C", "LC_ALL": "C", "TZ": "UTC"}, "logical_cpu_allocation": {"affinity": 4, "cgroup_cpu_max": "max 100000"}, "memory_allocation": {"cgroup_memory_max": "max", "mem_total_kib": 16077528}, "os": {"family": "Linux", "kernel": "7.0.0-1018-aws", "version": "debian 13"}, "python": {"implementation": "CPython", "version": "3.12.16"}, "rails": {"ALLOW_NETWORK": "0", "SAFE_MODE": "1", "child_environment": {"ALLOW_NETWORK": "0", "APP_ENV": "dev", "LANG": "C", "LC_ALL": "C", "PYTHONHASHSEED": "0", "SAFE_MODE": "1", "TZ": "UTC"}, "network_guard": {"kind": "audit_hook_refuse", "refused_events": ["socket.bind", "socket.connect", "socket.getaddrinfo", "socket.gethostbyaddr", "socket.gethostbyname", "socket.getnameinfo", "socket.sendmsg", "socket.sendto"]}, "rails_state": "closed"}, "release_id": "c66d7e84231d6c6ec479870e53441cd4ae9390cd5f72ab7e6b6b82e039858c70", "source": {"commit": "d77f1531d7935015218edb043f1025561c7ec4d6", "tree": "image"}, "timer": {"clock": "clock_gettime(CLOCK_MONOTONIC)", "source": "time.perf_counter_ns", "unit": "ns"}}
```

## 4. The committed files and the map

`<rid>` = `c66d7e84231d6c6ec479870e53441cd4ae9390cd5f72ab7e6b6b82e039858c70`. Each file was copied with `cp`, with no re-serialization. Each committed SHA-256 and size equals the manifest entry for its source path.

| Committed path | Source in the run | SHA-256 | Bytes |
| :- | :- | :- | -: |
| `audit/qa/hde-epic044/rem-03/bench_report_<rid>.json` | `default/regression.json` | `7c694b46c35c5558f2b94eb1eb11544c88ec9837e8acfe8f5cdf857750b3a10a` | 46550 |
| `audit/qa/hde-epic044/rem-03/parity_identity_<rid>.log` | `default/candidate-1/parity_identity_<rid>.log` | `7d7c5ee81b1e72d211913e224782be8b2ce9b7ab912ebffd1b82ccfb4789c1fa` | 3518 |
| `audit/qa/hde-epic044/rem-03/transport_headers_<rid>/reader_get_200.headers.txt` | `default/candidate-1/transport_headers_<rid>/reader_get_200.headers.txt` | `c953c08eb3adc49bbe1312e6f5a3a2c2797bf57a0fb7c62f5dec014dc6e6ab54` | 227 |
| `audit/qa/hde-epic044/rem-03/transport_headers_<rid>/reader_head_200.headers.txt` | `default/candidate-1/transport_headers_<rid>/reader_head_200.headers.txt` | `c953c08eb3adc49bbe1312e6f5a3a2c2797bf57a0fb7c62f5dec014dc6e6ab54` | 227 |
| `audit/qa/hde-epic044/rem-03/transport_headers_<rid>/reader_cond_304.headers.txt` | `default/candidate-1/transport_headers_<rid>/reader_cond_304.headers.txt` | `45390b9f7a260fc136398c0dae90cd52af5e37625c3b960c3a829896cd835245` | 161 |
| `audit/qa/hde-epic044/rem-03/transport_headers_<rid>/writer_no_store.headers.txt` | `default/candidate-1/transport_headers_<rid>/writer_no_store.headers.txt` | `7a09f05acf0b30ad8fa7757203153c7581fe8ebf0004e218daec9ab0af881bfa` | 89 |
| `audit/qa/hde-epic044/rem-03/transport_headers_<rid>/error_no_store.headers.txt` | `default/candidate-1/transport_headers_<rid>/error_no_store.headers.txt` | `980f41cd129a2d9464e051a820b60c46343a8bca443d38c6ab908a1b89e1e093` | 90 |

Why these sources: the release comparator is `default`; `default/regression.json` is the only output holding the candidate's `default` warm and cold entries, both comparisons, `overall_result` and the release admission result. Its `parity` and `transport` blocks are candidate-1's, so the parity log and snapshots are candidate-1's `default` run. `long/regression.json` is not committed. WU-PR-13's family under `artifacts/bench/` is unchanged (section 7, item 3).

Other run reports (manifest SHA-256):
- `default/candidate-1/bench_report.json` `ccb8ffddd2f3f1c5fbc2a9a2287eeef344f0c93e1829f78ad6155cb45e251cfa`
- `default/candidate-2/bench_report.json` `50ced0a85f68fdf4ea0a9da86e1ad0294dfba892985f251a6187a2acf1bb5998`
- `default/baseline/bench_report.json` `fbaa03b7a04db703be5989e06fa7fcaa32a69f8515f943a48b56e1a07df019f1`
- `long/regression.json` `86567ef40d2c63f870aa42a2830caf53a64c67166d13923678e9b1615e03b93d`

## 5. The baseline report member (the baseline's A7 proof; addendum 2.24 R-4, R-6)

- `default/baseline/bench_report.json`: SHA-256 `fbaa03b7a04db703be5989e06fa7fcaa32a69f8515f943a48b56e1a07df019f1`, 25,945 bytes. It equals the committed report's `comparisons[1].inputs.baseline.report_sha256`.
- Its `transport.checks`: `a7_capture` `PASS`, `error_no_store` `PASS`, `snapshot_headers_admitted` `PASS`; `transport.result` `PASS`.
- Its five snapshots (manifest SHA-256):
  - `default/baseline/transport_headers_<rid>/reader_get_200.headers.txt` `c953c08eb3adc49bbe1312e6f5a3a2c2797bf57a0fb7c62f5dec014dc6e6ab54`
  - `default/baseline/transport_headers_<rid>/reader_head_200.headers.txt` `c953c08eb3adc49bbe1312e6f5a3a2c2797bf57a0fb7c62f5dec014dc6e6ab54`
  - `default/baseline/transport_headers_<rid>/reader_cond_304.headers.txt` `45390b9f7a260fc136398c0dae90cd52af5e37625c3b960c3a829896cd835245`
  - `default/baseline/transport_headers_<rid>/writer_no_store.headers.txt` `7a09f05acf0b30ad8fa7757203153c7581fe8ebf0004e218daec9ab0af881bfa`
  - `default/baseline/transport_headers_<rid>/error_no_store.headers.txt` `980f41cd129a2d9464e051a820b60c46343a8bca443d38c6ab908a1b89e1e093`
- The member is recorded here, not committed. Its byte-copy into WU-OPS-02's evidence is WU-OPS-02's (addendum 2.24 R-6, R-7), and must be made before the artifact expires: **2027-03-13T20:42:18Z**.

## 6. Results, as the run gives them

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
SLO_VERIFY:comparisons:PASS
SLO_VERIFY:overall:PASS
SLO_VERIFY:release_performance_admission:NOT_APPLICABLE:profile_not_default
SLO_VERIFY:PASS
```

**Release admission result of the committed report** (`release_performance_admission`, verbatim): `result` `FAIL`; `reasons` `["bound:p99:repeatability:narrative_selection_router.default.warm"]`. Its `entries`: `compat_engine_core.default.warm`, `presenter_emission.default.warm`, `reader_dev_harness.default.warm`, `narrative_selection_router.default.warm`, `compat_engine_core.default.cold`, `presenter_emission.default.cold`, `reader_dev_harness.default.cold`, `narrative_selection_router.default.cold`.

**Candidate A7 check** (committed report): `transport.checks.a7_capture` `PASS`; `transport.result` `PASS`. **Baseline A7 check**: section 5.

Every non-`PASS` comparator check in the run, recorded as found (values copied from the check objects):

| Profile | Comparison | Entry | Check | Result | Values |
| :- | :- | :- | :- | :- | :- |
| `default` | repeatability | `narrative_selection_router warm` | `p99` | `FAIL` | `{"delta_ns": 5175727, "first_ns": 10422881, "limit_ns": "2000000", "second_ns": 5247154}` |

`overall_result` of the committed report is `FAIL`. Admission is read from the release admission result, not from `overall_result` (addendum 2.8 R-3). The `long` profile and the microbenchmarks are recorded results, not admission conditions.

**The committed report's `default` entries, read and recorded (AC-01; never edited):**

| Entry | Kind | `result` | samples collected / expected | failed, missing, replaced, retries, timeouts | network guard attempts | `budget.result` |
| :- | :- | :- | :- | :- | -: | :- |
| `compat_engine_core` warm | governed_surface | `PASS` | 5000 / 5000 | 0, 0, 0, 0, 0 | 0 | `PASS` |
| `compat_engine_core` cold | governed_surface | `PASS` | 50 / 50 | 0, 0, 0, 0, 0 | 0 | `-` |
| `presenter_emission` warm | governed_surface | `PASS` | 5000 / 5000 | 0, 0, 0, 0, 0 | 0 | `PASS` |
| `presenter_emission` cold | governed_surface | `PASS` | 50 / 50 | 0, 0, 0, 0, 0 | 0 | `-` |
| `reader_dev_harness` warm | governed_surface | `PASS` | 5000 / 5000 | 0, 0, 0, 0, 0 | 0 | `PASS` |
| `reader_dev_harness` cold | governed_surface | `PASS` | 50 / 50 | 0, 0, 0, 0, 0 | 0 | `-` |
| `narrative_selection_router` warm | governed_surface | `PASS` | 5000 / 5000 | 0, 0, 0, 0, 0 | 0 | `PASS` |
| `narrative_selection_router` cold | governed_surface | `PASS` | 50 / 50 | 0, 0, 0, 0, 0 | 0 | `-` |
| `microbench_compat_core_computation` warm | microbenchmark | `PASS` | 5000 / 5000 | 0, 0, 0, 0, 0 | 0 | `-` |
| `microbench_compat_core_computation` cold | microbenchmark | `PASS` | 50 / 50 | 0, 0, 0, 0, 0 | 0 | `-` |
| `microbench_narrative_key_lookup` warm | microbenchmark | `PASS` | 5000 / 5000 | 0, 0, 0, 0, 0 | 0 | `-` |
| `microbench_narrative_key_lookup` cold | microbenchmark | `PASS` | 50 / 50 | 0, 0, 0, 0, 0 | 0 | `-` |

- `rails_state` `closed`; `provenance.parent_guard_attempts` 0; `parity.result` `PASS` with `network_guard.attempts` 0 over 3 processes; `transport.result` `PASS`.

## 7. Acceptance items (Plan v1.3 WU-REM-03; instruction §8.1)

1. **The report exists at its path with its admission result and both transport A7 checks.** `audit/qa/hde-epic044/rem-03/bench_report_<rid>.json`; admission `FAIL` (section 6); candidate `a7_capture` `PASS` (section 6); baseline `a7_capture` `PASS` in the member named by SHA-256 (section 5).
2. **Its inputs name the two digests exactly.** Section 2.
3. **WU-PR-13's three artifacts are unchanged, by hash check.** Every one of the seven files equals its WU-PR-13 SHA-256 before and after this commit:

   | Path | SHA-256 before | SHA-256 after |
   | :- | :- | :- |
   | `artifacts/bench/bench_report_<rid>.json` | `bfbaf23b55d2e934bbf07f5cc14c50338fc33e7292b8818589ce1e02b70af936` | `bfbaf23b55d2e934bbf07f5cc14c50338fc33e7292b8818589ce1e02b70af936` |
   | `artifacts/bench/parity_identity_<rid>.log` | `b1dbb09404bf26d2ad1354eda6c5b8364b4769de564a6b74539c52f9e05f81e7` | `b1dbb09404bf26d2ad1354eda6c5b8364b4769de564a6b74539c52f9e05f81e7` |
   | `artifacts/bench/transport_headers_<rid>/reader_get_200.headers.txt` | `c953c08eb3adc49bbe1312e6f5a3a2c2797bf57a0fb7c62f5dec014dc6e6ab54` | `c953c08eb3adc49bbe1312e6f5a3a2c2797bf57a0fb7c62f5dec014dc6e6ab54` |
   | `artifacts/bench/transport_headers_<rid>/reader_head_200.headers.txt` | `c953c08eb3adc49bbe1312e6f5a3a2c2797bf57a0fb7c62f5dec014dc6e6ab54` | `c953c08eb3adc49bbe1312e6f5a3a2c2797bf57a0fb7c62f5dec014dc6e6ab54` |
   | `artifacts/bench/transport_headers_<rid>/reader_cond_304.headers.txt` | `45390b9f7a260fc136398c0dae90cd52af5e37625c3b960c3a829896cd835245` | `45390b9f7a260fc136398c0dae90cd52af5e37625c3b960c3a829896cd835245` |
   | `artifacts/bench/transport_headers_<rid>/writer_no_store.headers.txt` | `7a09f05acf0b30ad8fa7757203153c7581fe8ebf0004e218daec9ab0af881bfa` | `7a09f05acf0b30ad8fa7757203153c7581fe8ebf0004e218daec9ab0af881bfa` |
   | `artifacts/bench/transport_headers_<rid>/error_no_store.headers.txt` | `980f41cd129a2d9464e051a820b60c46343a8bca443d38c6ab908a1b89e1e093` | `980f41cd129a2d9464e051a820b60c46343a8bca443d38c6ab908a1b89e1e093` |

4. **The evidence lane passes, and the Index, sentinel and Mirror list the new artifacts one to one.** The eight files of this unit are registered in `audit/qa/hde-epic044/00_meta/evidence_registration.json` (keys `audit.qa.hde_epic044.rem03.*`) and indexed by `python tools/evidence/update_evidence_index.py`. The lane's commands are those of `.github/workflows/ci.yml` (governed evidence integrity lane). Their outcomes follow the tree they describe, so this record does not carry them; they are in the PR-30 result in `amthorn78/glow-docs` and in the pull request's checks.

## 8. Credential scan (INV-14)

The scan of plan v1.0 P-7 (its `grep -n -i -E` pattern, verbatim there) ran over the seven committed files and over this record. Counts per file:

| File | Count |
| :- | -: |
| `bench_report_<rid>.json` | 0 |
| `parity_identity_<rid>.log` | 0 |
| `reader_get_200.headers.txt` | 1 |
| `reader_head_200.headers.txt` | 1 |
| `reader_cond_304.headers.txt` | 1 |
| `writer_no_store.headers.txt` | 0 |
| `error_no_store.headers.txt` | 0 |
| `this record` | 0 |

**Each of the three matches** is the whole line in which the response header `vary` names, as its first member, the request header the response varies on. It carries no credential value.
- The `vary` line is the A7 transport header that HDE Governance requires on every Reader response (`A7_VARY_AUTH_AE_OK`).
- It is the fixed constant `VARY_VAL` in `adapter/etag_core.py`.
- The snapshots must record A7 results (AC-02), so every lawful run of the harness contains it. Plan v1.0 P-7 classifies exactly this line as a header name.

**A stricter check** found nothing in the seven files:
- The snapshots' header names are only `cache-control`, `content-length`, `content-type`, `etag` and `vary`.
- No credential value of the pattern's shapes (a token-scheme credential, a key or access-key form, a PEM block, a GitHub token form, or a JSON web token) appears in any file.

## 9. Nonclaims

- Controlled evidence on the hosted runner; not production SLO attainment; not a QA verdict; no acceptance token; no PF09 status movement; no Ops, deployment, release or closure.
- No admission is decided here: the release admission result is recorded as the run gives it (addendum 2.24 R-5; Product Owner decision D-2).
- RK-26: the two images run the same service code; the regression comparison shows no performance effect of Stage B's units.
- WU-PR-13's recorded result and disposition are not reopened; its family is unchanged.
