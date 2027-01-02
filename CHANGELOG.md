# CHANGELOG

In progress — HDE-CRD-0006: release 2.0.4, whose first image went live on 2026-12-26; on `main` also Python 3.14, Flask 3.1.3, the release check, the alerts for known flaws and the repairs below

### Added
- S21 (WU-PR-13) replaces the earlier release comparisons and named cold-start recorder below with one check per finished change before staging. It verifies installed packages, failure codes, limits and speed, and keeps all warm and cold measurements for offline verification. Both hosted controls must hold for the landed check before release use. They held on 2026-12-29. A PASS authorizes nothing. Rare slow requests or starts and typical 5–10% slowdowns are reported without a relative stop. No absolute start budget applies. Warm limits and timeouts remain. Every record names both requested images from its first file on, and the offline commands check them even when the run ended before a pull. A failure in the log stays the answer when a later write was interrupted, also with the files that were kept.
- Release `2.0.4` (S02, S20; WU-PR-10): 52 members, `release_id` `3874538350be88371ac01dbba8021d765fe06f206a35145fb51ec3ff7e03faa3`, `build_commit` `e493e2edab8d93688af343e944c89d0acab3376e`. It carries the corrected command-line failure codes below. Two members differ from `2.0.3`: `engine/cli/main.py` and `engine/config/registry_loader.py`. The configuration, scores, Reader shapes and all 360 narrative texts are unchanged. `main` no longer admits release `2.0.3`, which will never be promoted.
- `tools/errors/failure_code_proof.py` proves nine failure cases in real processes, on a checkout or inside an image: eight that the command line and the web service share, and one pair of separate refusals: `docs/CLI_commands.md`, "Failure codes shared with the web service" (S20; WU-PR-10).
- Release `2.0.3` (S02; #946, #947): 52 members, `release_id` `8e188de7f95f667814a55c91e821bfcdbde2441b901d605e9f72735e8c2a3041`, `build_commit` `58e738db260f3ff6475877bd51067bd7c07df271`, on `main` from 2026-12-23 to 2026-12-26. #947 cut it from the narrative copy that #946 corrected. It corrects three fallback texts, `nar.alignment.open.shared.3.face-01`, `nar.creativity.cool.shared.2.make-01` and `nar.creativity.warm.b_to_a.2.make-01`. The configuration (`config_id` `m10-relevance-centers-type-v2.0.0`), scores and Reader shapes are unchanged. `main` no longer admits release `2.0.2`.
- #946 and #947 landed under HDE-CRD-0005's name but outside its approved scope. HDE-CRD-0006 completed the independent review of `2.0.3` and retired it before promotion. Its replacement, `2.0.4`, was promoted on 2026-12-26.
- The release bench could accept one declared update until S21 above replaced it: `tools/bench/declared_updates.json`, since removed, named a baseline image and the exact old and new dependency lock, and optionally Python version, that one regression comparison could differ in. A dispatch used it only by name; without a name the comparison was strict, as before. The declaration `hde-crd-0006-release-2.0.4-stage-1` served this change's first promotion; the one for release `2.0.3` had been retired before (WU-PR-10). The driver also reads and records each image's lock, Python version and installed set before it measures. No limit changed, and nothing was admitted by this (S01; WU-PR-03).
- CI refuses three more faults by itself (S06, S07, S13; WU-PR-06): a test file that no lasting job runs (`python tools/ci/prepush_check.py sweep --no-run`, on every change that starts CI); an evidence index snapshot that is not current; and stale, missing or incomplete current narrative evidence, before the Index check. The sanity pipeline and the release closure run the narrative generator and its check before the Index too. Registering a new CRD's QA evidence no longer needs a test edit (S08).
- `python scripts/refresh_cut_identities.py` refreshes, after a release cut, the two recorded values that only name the release: the release in the score-distribution baseline and the pin of the AB/BA proof. It measures both again and refuses changed counts, another configuration and a changed proof without a new release. Three tests now derive their release values from governed records. A later cut needs no hand edit of these five values, and the release runbook holds the whole order of a cut (S09; WU-PR-07).
- Every package version and the Python version that we ship are checked for known flaws on every change of `main` and once a day, and the proposed versions on every pull request (`tools/ci/known_flaws.py`, `known-flaws.yml`, `known-flaws-watch.yml`). A new flaw becomes one private issue for Nathan, and an incomplete check is always red. A run repairs what an earlier one left undone, so an alert keeps its owner and its date, each notice comes once, and what an answer has lifted doesn't come back: `README.md`, "Known flaws in what we ship". The development test tool is pytest 9, today exactly `9.2.0` (WU-PR-14 below), which fixes CVE-2025-71176 (S05, S12; WU-PR-09).

### Changed / Fixed
- The current narrative registry diff, `audit/gates/narratives/hde-crd-0005/registry.diff.json`, names the last released pack whose bytes differ, release `2.0.2`'s, and `catalog/narratives/templates.json` as the one changed file. It said that no prior baseline existed, which was untrue. The generator refuses `release_coupling=not_proven` instead of recording it (S13; WU-PR-06).
- `hdctl showcompat` gives the web service's code for the same failure, and exits 1 (S20; WU-PR-10). A person who is not stored is `ERR_M10_PERSON_UNRESOLVED` (was `BODYGRAPH_NOT_FOUND`). A stored chart that cannot be used is `ERR_M10_BODYGRAPH_INCOMPLETE` (was `ERR_READER_MISSING_PARAM`, `ERR_READER_INVALID_CHART` or `INVALID_BODYGRAPH_PAYLOAD`). An unavailable database or a broken stored row is `ERR_M10_RESOLVER_UNAVAILABLE` (was `DB_QUERY_FAILED` or `INVALID_BODYGRAPH_PAYLOAD`). Malformed pair JSON is `ERR_COMPAT_INVALID_JSON` (was `INVALID_JSON`). Bad viewer preferences are `ERR_INVALID_VIEWER_PREFS` (was `INVALID_VIEWER_PREFS`). Charts supplied directly keep their codes, usage errors keep exit 64, and no HTTP answer changes.
- The stored failure captures under `parity/` hold the exact bytes of both sides. The database scenario now records the Reader's real outage instead of a writer refusal, and the captures' evidence role is `log` (S20; WU-PR-10).
- `docs/INDEX.md` names the release on `main` and the release last recorded in production separately. The release runbook states the standing A7 rule for staging, production and rollback, in place of a decision by each change, and says that only the digest check tells two images of one release apart (S02; WU-PR-01).
- The production web server is Gunicorn `23.0.0`; it was `21.2.0`. It fixes CVE-2024-1135 and CVE-2024-6827. The start command is unchanged. The server now refuses more malformed requests itself, with a plain HTML answer, and ignores request headers whose name contains an underscore (S01; WU-PR-02).
- The web framework on `main` is Flask `3.1.3`; it was `2.3.3`. It fixes CVE-2026-27205, which concerns login sessions; the engine uses none. No response changes (S11; WU-PR-04).
- The interpreter on `main` is CPython `3.14.11`, pinned as one exact patch in the image, every workflow that sets up Python, the lock tool and the dev container; it was `3.12` (`3.11` in the dev container). The lock no longer needs `typing-extensions`. `adapter/probe_hooks.py` keeps the bytes of the web server's own error pages, which Python 3.14 would change, and `engine/cli/__init__.py` keeps colour codes out of `hdctl`'s help and usage texts, which Python 3.14 would add in a terminal. No response of the deployed service changes. `tools/bench/declared_updates.json`, since removed (S21), held a second declaration, `hde-crd-0006-release-2.0.4-stage-2` (S04; WU-PR-05).
- The runtime image holds valid bytecode for all Python code its processes load, written when the image is built. Before, every new process compiled its source again. `tools/ci/image_bytecode.py` checks this inside every built image before publication. The first image on CPython `3.14.11`, `sha256:043707fbfa4ce5fa985f78be42a03d45115f3bdaa1fd45b760faf1e7b815b2c6`, lacked it: it was measured, missed seven cold-start limits, was not admitted and is never promoted. In `tools/bench/declared_updates.json`, since removed (S21), the declaration `hde-crd-0006-release-2.0.4-stage-2-bytecode` replaced the used `hde-crd-0006-release-2.0.4-stage-2`. No response, package, start command or release member changes (S04; WU-PR-11).
- Until S21 above replaced it, a release bench run that named a declared update recorded every measured cold start in `cold_starts.json` beside each report: its place in the order, its time or its failure, the computing time and page faults of its process, and the machine's stolen time and I/O wait. `python -m tools.bench cold-starts`, since removed, checked these files against the reports and showed the starts behind a missed cold limit. The second image on CPython `3.14.11`, `sha256:b99f4555110cadf9de014d69fae5c1c6432d4a9fd5fcd7117be2df9c007affb7`, missed one cold-start limit through a single slow start that its reports cannot locate; it was not admitted and is never promoted. In `tools/bench/declared_updates.json`, since removed, the declaration `hde-crd-0006-release-2.0.4-stage-2-cold-starts` replaced the used `hde-crd-0006-release-2.0.4-stage-2-bytecode`. A record named no cause and decided nothing. No limit, report, comparison, response, package or release member changed (S04; WU-PR-12).
- A loaded narrative pack computes its category set once instead of on every route. Every route result is unchanged (S03; WU-PR-02).
- The test of the served engine tag compares it with its current source instead of a stored copy (S17; WU-PR-07).
- An edit to `scripts/release_id_recompute.py` now runs its owner test in CI (S15; WU-PR-07).
- GitHub's own "Dependency Graph" job took two proof files (`*.path_proof.txt`) for pip package lists and failed on them. `.github/dependabot.yml` tells it to skip proof files and to open no update pull request. `requirements-dev.txt` now names one exact version for each development package: `pytest==9.2.0`, `pytest-cov==4.1.0` and `pytest-mock==3.17.0` replace the three ranges, so that GitHub's package list can show a version for each of them. They are raised by hand. No test, tool, workflow, lock, proof file or release member changes: `README.md`, "Known flaws in what we ship" (S05, S12; WU-PR-14).
- This documentation pass brings `README.md`, `AGENTS.md`, `docs/INDEX.md`, `docs/EVIDENCE_INDEX.md`, this file, the release runbook and eight smaller guides to the delivered state. `docs/INDEX.md` begins with what runs today and what to go back to. In the runbook only the line on the QA pass and the statements about what runs today change (WU-DOC-01).

### Removed
- Two tests of `/internal/version` that failed on every run, with the superseded `adapter/schemas/version_v1.schema.json` (S10); the unused `scripts/release_id_tools.py`, which would have overwritten tracked files (S15); and the link `artifacts/ops/internal_version/body_get.json.sha256`, a second name of `body_get.sha256` (S16; WU-PR-07). CI refuses each path if it comes back.
- The retired v1 scoring package `engine/magic10/` (S19), the presets validator `engine/presets/validator.py`, which nothing called, and three HDE-EPIC037 evidence generators, `field_sufficiency`, `bg_resolve` and `parent_binding`, whose records are frozen and unchanged (S14; WU-PR-08). The test of today's scoring has its own table of expected results instead of the old code. The cutover guard now starts from every app factory and refuses any tracked or reachable file of the old package, and every rule that can change its answer has a test that fails without it (S18). No answer, score or release member changes.

### Operations
- WU-OPS-01 (#955, #957): release performance admission of two images against release `2.0.2`'s. Release `2.0.3`'s image and then release `2.0.4`'s first image, `sha256:18d0b6919bb83ef252556423a2ec8cd4be9ec346b30d97b69132eb4d329fae6c`, were each admitted with `PASS`, one declared update and no exception. Release `2.0.3` was retired before its promotion, and its bench result and A7 report belong to its image only. Evidence: `audit/ops/hde-crd-0006/wu-ops-01/` and `artifacts/bench/`.
- WU-OPS-02 (#958): release `2.0.4`'s first image promoted by digest to staging and production on 2026-12-26, health-gated and verified on the first attempt, with no rollback. It replaced release `2.0.2`'s image. What runs today, and what to go back to: `docs/INDEX.md`. Evidence: `audit/ops/hde-crd-0006/wu-ops-02/`.
- WU-OPS-03 (#961, #963): two images of release `2.0.4` on CPython `3.14.11` measured and refused, `sha256:043707fbfa4ce5fa985f78be42a03d45115f3bdaa1fd45b760faf1e7b815b2c6` and `sha256:b99f4555110cadf9de014d69fae5c1c6432d4a9fd5fcd7117be2df9c007affb7`. A third image was chosen and never measured, and the release check then replaced this test. Evidence: `audit/ops/hde-crd-0006/wu-ops-03/`.
- WU-OPS-05 (#979): the alerts for known flaws tried on the real GitHub, with their drills and their mails. GitHub started the daily run by itself; a green one that it started with the key had not been seen yet on 2027-01-01. GitHub refused to switch off its "Dependency Graph" job. The job works again since WU-PR-14 above. Evidence: `audit/ops/hde-crd-0006/wu-ops-05/`.
- Not done yet for the finished change: its release check, staging, independent QA and promotion. CPython `3.14.11` and Flask `3.1.3` are on `main` and not in production.
- Nonclaims: no release check result, QA verdict, acceptance, SLO attainment, canon drainage or closure is claimed.

Released on 2026-12-22 — HDE-CRD-0005: Magic-10 narrative redesign, app-owned discovery ranking and carried engineering defects, in release 2.0.2 (final repository documentation, WU-DOC-01)

### Added
- Release `2.0.2` (S02, S06; WU-PR-14; #938): 52 members, `release_id` `d1eebe6d77e70588161a3a95082d246665614ef4c7cd2715264ddcf879417400`, `build_commit` `21d1bdd5951b6200063fe48c1ec8cdb71f626daf`, cut with the same configuration (`config_id` `m10-relevance-centers-type-v2.0.0`). It landed on `main` on 2026-12-21 with the release-candidate branch's two units. Release `2.0.1` is no longer admitted.
- The narrative editorial standard `docs/crd/hde-crd-0005-narrative-standard-v1.md` and its build-time check `tools/evidence/check_narrative_standard.py` (S01; WU-PR-08; #931); representative examples written to it (S01; WU-PR-09; #932); the examples' second version, their evaluation and the decision record `docs/adr/hde/narrative_editorial_standard_adr.md` (S01, S03, S04; WU-PR-10; #934).
- The rewritten narrative bank copy as approved, `docs/crd/hde-crd-0005-narrative-bank-copy-v1.md` (S02; WU-PR-11; #935).
- The current keys-only narrative evidence under `audit/gates/narratives/hde-crd-0005/`, with the generator modes `--write-current-evidence` and `--check-current-evidence` (S02; WU-PR-12; #937).

### Changed / Fixed
- The narrative bank under `catalog/narratives/` is the published copy, exported from HDE Narrative Deliverables; the suppression map is empty (S02; WU-PR-12; #937).
- The production request line is written to the process's standard output; `WARNING` and above stay on standard error (S12; WU-PR-05; #930).
- The close-pack check works in an installed checkout: ignored build artifacts no longer refuse it. Two tests no longer depend on the umask (S10, S11; WU-PR-01; #926).
- A change under `docs/runbooks/` selects `tests/ops/test_runbook_commands.py` and the `evidence` lane (S14; WU-PR-02; #927).
- A pre-push check test no longer depends on `TMPDIR`, and `tools/evidence/generate_open_rails_abba_proof.py` restores the vendor client it patches, so test order no longer matters (S09, S13; WU-PR-04; #929).
- Stale comments and docstrings in four release members are corrected: they named removed code or the removed `Procfile`, called the live v2 path dormant, or described the v2 cut as still to come (S06; WU-PR-07; #936).
- The release bench checks each image against its own expectations, so images of different releases can be compared (WU-PR-15; #939).
- Evidence production times follow the bytes they describe (S02; WU-PR-16). The updater's `--check` and `ci/checks/check_mirror_schema.sh` each refuse a JSON record produced before its own generation time; replaced and new evidence no longer inherits an older proof's time; the canonical JSON gate's fixed content time and the open-rails ABBA fixture's fixed row time are no longer production times; and `--refresh-proofs` rebinds named stale proofs under exact preconditions. The proofs this change left with a wrong time, seven older ones the new check refuses, and four Ops registration times are corrected. No release member, benchmark, Ops or QA payload changed, and the 2.0.2 benchmark's recorded result is unchanged.
- This documentation pass changes `AGENTS.md`, `README.md`, `docs/INDEX.md`, `docs/EVIDENCE_INDEX.md`, `CHANGELOG.md` and the release runbook to the delivered state, and corrects older errors there, in `docs/CLI_commands.md` and in `docs/config_and_bundles.md` (WU-DOC-01).

### Removed
- `scripts/scratch.py`, notes that never parsed as Python, and `engine/presets/loader.py`, which failed at import (S07, S08; WU-PR-03; #928).
- The unused path proof of `catalog/manifest.json` (S16; WU-PR-06; #933).
- `validate_compat_result` in `engine/compat/compute.py`, a compat result validator that nothing called (S06; WU-PR-07; #936).

### Operations
- WU-OPS-01 (#940): release performance admission of the 2.0.2 image, measured against release 2.0.1's. The recorded result is `FAIL` on one check, the Narrative Selection Router's default warm p99 repeatability; the Product Owner's scoped exception admits that one image for that one check. Evidence: `audit/ops/hde-crd-0005/wu-ops-01/` and `artifacts/bench/`.
- WU-OPS-02 (#941): release 2.0.2 promoted by digest to staging and production on 2026-12-22, health-gated and verified, with no rollback. Production request lines are now recorded as `info`. Evidence: `audit/ops/hde-crd-0005/wu-ops-02/`.
- Member discovery ranking belongs to the Glow app, so this change adds no engine code, route or schema for it (S05).
- Nonclaims: no Reader shape, route, score, band or configuration changed. No QA verdict, acceptance, SLO attainment, performance pass, canon drainage or closure is claimed.

Unreleased — HDE-EPIC044: Distillation Pass 4 and Coagulation Pass 1 (final repository documentation, WU-DOC-01)

### Added
- Evidence registration by identity under a change's own QA root, `audit/qa/<change-dir>/00_meta/evidence_registration.json`, with no updater edit; the Coagulation evidence families declared (WU-PR-01; #896).
- The hashed dependency lock `requirements.lock`, the runtime image `ci/image/Containerfile`, the build-once workflow `.github/workflows/image-build.yml` with its release metadata record, and the SBOM `sbom/cyclonedx.json` (WU-PR-02; #897).
- The bench harness `tools/bench/` with its profiles, run shapes and surfaces (WU-PR-03; #898); the metrics vocabulary `engine/ops/metrics_vocabulary.py`, comparators, SLO probes and parity under load (WU-PR-04; #899); the bench CI jobs, the release comparator `.github/workflows/release-bench.yml` and the declared bench evidence family (WU-PR-05; #900).
- The release pre-flight `tools/evidence/run_release_preflight.py` with injected-defect proofs (WU-PR-06; #901).
- The `/internal/version` proof tool `tools/ops/internal_version_artifacts.py` and the refreshed bundle under `artifacts/ops/internal_version/` (WU-PR-07; #902).
- Ops evidence registration by identity under a change's own Ops root, `audit/ops/<change-dir>/00_meta/evidence_registration.json` (WU-PR-15; #903).
- Liveness and readiness probes, `GET /healthz` and `GET /readyz`, and the stopping state (WU-PR-09; #907).
- The release bench report for the first final candidate under `artifacts/bench/` (WU-PR-13; #913).

### Changed
- The production factory refuses environment keys outside `config/env_key_table_v1.json`, logs keys only with secrets redacted, and sends `no-store` and no ETag on every error and writer response (WU-PR-08; #906).
- The `CMD` of `ci/image/Containerfile` is the service's single start definition, with the image SIGTERM proof (WU-PR-10; #908).
- The release runbook `docs/runbooks/build_verify_release_rollback.md` describes release by digest, and the post-deploy smoke gained the probe checks and the optional release-identity and digest inputs (WU-PR-11; #909).
- The production request line carries the bounded labels `outcome`, `rails_state` and the route class, and `artifacts/ops/alerts/` holds the seven alert files and the dashboard definition (WU-PR-12; #910, with the refusal-rule correction #911).
- The comparator applies histogram-distance rule R3, and every comparator output states a release performance admission result (WU-PR-14; #912).
- This documentation pass changes `AGENTS.md`, `README.md`, `docs/INDEX.md`, `docs/EVIDENCE_INDEX.md`, `CHANGELOG.md` and the release runbook to the delivered state (WU-DOC-01).

### Fixed
- The environment allow-list admits the platform-supplied start-up name `container` (WU-REM-01; #915).
- The release runbook requires a health-gated staging activation and a representative launch environment, and records the platform's start-up name (WU-REM-02; #916).
- The release bench report for the replacement final candidate, under `audit/qa/hde-epic044/rem-03/`; it records `FAIL` on one check, and the Product Owner's scoped exception admits that one image for that one check (WU-REM-03; #917).

### Operations
- WU-OPS-01 (#904, #905): the staging environment runs by image digest; production was held across the engine merges.
- WU-OPS-02 (#914, #918, #919): the first production promotion of the replacement baseline, one promotion drill and one exact-artifact rollback drill, each health-gated and verified; production and staging end on the final candidate by digest. Evidence: `audit/ops/hde-epic044/wu-ops-02/`.
- WU-OPS-03 (#920): 29 blocks added to production's Observability dashboard from `artifacts/ops/alerts/`; no monitor or alert rule exists. Evidence: `audit/ops/hde-epic044/wu-ops-03/`.
- Nonclaims: no release cut (`release_id` unchanged); no Reader shape changed. No QA verdict, acceptance, SLO attainment, PF09 movement, canon drainage or closure is claimed; the dashboard acceptance criterion stays open with the Product Owner.

Unreleased — HDE-CRD-0004: Post-HDE-EPIC043 repair: carried defects, pre-push note, close-pack verification and release build identity (final repository documentation, WU-DOC-01 and WU-REM-02)

### Added
- Release `2.0.1` (S09; WU-PR-08; #887): 52 members, `release_id` `c66d7e84231d6c6ec479870e53441cd4ae9390cd5f72ab7e6b6b82e039858c70`, `build_commit` `5d15061df05b7079da43e97efd3a07e7ec3f9603`, cut with the same configuration (`config_id` `m10-relevance-centers-type-v2.0.0`). The manifest records `build_commit` and `emitter_sha256`, and runtime identity reads both from it instead of literals. HDE-CRD-0004 WU-OPS-01 promoted it to `main` and production on 2026-12-03, where production served its `release_id` and `build_commit`; its Ops evidence is under `audit/ops/hde-crd-0004/wu-ops-01/` (#888). Release `2.0.0` is no longer admitted.

### Changed / Fixed
- The pre-push check's `documentation_only` note is derived from the CI workflow's own path filter, not restated (S01; WU-PR-03; #882).
- The two retired v1 threshold modules that failed at import, `engine/magic10/thresholds.py` and `engine/compat/thresholds.py`, are deleted, and the cutover guard checks both absent (S02; WU-PR-05; #884).
- Compat calculation admits the release once per process, keyed by `release_id`, and validates the admitted bundle and the compat v2 result once each per calculation (S03; WU-PR-07; #886).
- The six failing QA and validation tools are retired, each with its reason in `tests/retired_tests.md`; their committed outputs stay as frozen history (S04; WU-PR-06; #885).
- The pre-push check's child process has a private directory holding the running interpreter first on its `PATH` (S05; WU-PR-03; #882).
- CI selects a governed evidence record's owner test whenever the record or any input it binds changes, derived from the record's own bound-input list (S06; WU-PR-02; #881). WU-REM-01 (#890) extended the record class to JSON records with a top-level `source_sha256` map, whose writers are found through `OUT_REL` or a module-level dict literal naming a governed record, so a change to any engine-core bound input selects `tests/evidence/test_engine_core_evidence.py`.
- `python scripts/release_id_recompute.py --check-manifest-only` is the only source check; the full `--check` mode is retired and refuses with a message naming it (S07; WU-PR-04; #883).
- Close-pack check mode verifies a committed close pack against its bound inputs at the commit that wrote it, read from the git object store; the pack being written is still checked against the current tree (S08; WU-PR-01; #880).
- These documentation passes change `AGENTS.md`, `README.md` and `docs/EVIDENCE_INDEX.md` (WU-DOC-01; #889), and `docs/EVIDENCE_INDEX.md`, `docs/INDEX.md`, `ARCHITECTURE.md`, `tests/retired_tests.md` and `CHANGELOG.md` (WU-REM-02).
- Nonclaims: no Reader shape changed. No QA verdict, acceptance, PF09 movement, canon drainage or closure is claimed.

Unreleased — HDE-EPIC043: Magic10 v2 cutover, deployment and final repository documentation (WU-DOC-01)

### Added
- Operator runbooks `docs/runbooks/build_verify_release_rollback.md` and `docs/runbooks/incidents.md` (HDE-COAG003.1; WU-PR-06).
- The post-deploy smoke harness `scripts/ops/post_deploy_smoke.py` (HDE-COAG003.5; WU-PR-06), Product Owner-authorized and never run as PR validation; its owner tests pass with or without the live capture (WU-PR-15).
- The cutover guard `scripts/m10_cutover_guard.py` (HDE-COAG003.6; WU-PR-07): a read-only release preflight with four proofs, exiting 0 only when all pass.
- The governed synthetic observation population `tools/score_distribution/observation_population_v1.json` and the `observation` mode of `tools/score_distribution/score_distribution.py` (HDE-FERM009; WU-PR-08), and its report `audit/qa/hde-epic043/pr-14/ferm009_observation_report.txt` (WU-PR-14).
- The HDE-EPIC043 PR evidence records under `audit/qa/hde-epic043/pr-10/` to `pr-14/`, each written by its owner generator and indexed by `tools/evidence/update_evidence_index.py` (WU-PR-10 to WU-PR-14), and the Ops evidence under `audit/ops/hde-epic043/wu-ops-01/` (WU-OPS-01).

### Changed
- The switch (WU-PR-09): the surfaces and release admission moved to the Magic-10 v2 calculation, and v1 was retired.
- The v2 cut (HDE-DIST008.2; WU-PR-10): release `2.0.0`, 52 members, `release_id` `be9ec30aa100ba80c5ad9517ed3bfd2a42db9621a684769753403e01476046d0`, `config_id` `m10-relevance-centers-type-v2.0.0`; the release members `catalog/magic10_mechanics_v2.json` and the version-2 `math/thresholds.json`; the cut also wrote `artifacts/thresholds/band_edges.json` (`band_edges.v2`) and the v2 goldens `tests/fixtures/magic10/v2/goldens.json`, which are not release members.
- The typed bundles carry the cut's maxima (WU-PR-11). WU-PR-13 recorded the final proof family, the validation pair and the attestation of the frozen candidate.
- The promotion (HDE-COAG003.7; WU-OPS-01): the frozen candidate reached `main` on 2026-11-26 and was deployed; production served the v2 `release_id` and the post-deploy smoke passed. Release `1.3.0` (`m10-channel-state-v1.0.0`) is no longer admitted.
- This documentation pass changes `AGENTS.md`, `README.md`, `docs/INDEX.md` and `CHANGELOG.md` (WU-DOC-01): it adds the HDE-EPIC043 posture, moves the HDE-EPIC042 posture to history and corrects the statements that described v2 as admitted only on the release candidate branch.
- Nonclaims: no Reader shape changed. No QA verdict, acceptance, PF09 movement, canon drainage or closure is claimed.

Unreleased — HDE-EPIC042: Separation v2 contract (WU-PR-02 to WU-PR-04) and final repository documentation (WU-DOC-01)

### Added
- Governed catalogs `catalog/centers_v1.json` (nine Centers) and `catalog/type_pairing_v1.json` (four aura classes, six rules, 60 explicit offsets), and six strict schemas: `schemas/centers_v1.schema.json`, `schemas/type_pairing_v1.schema.json`, `schemas/magic10_mechanics_v2.schema.json`, `schemas/thresholds_v2.schema.json`, `schemas/magic10_result_v2.schema.json` and `schemas/magic10_compat_result_v2.schema.json` (WU-PR-02).
- Labelled non-canon fixtures under `tests/fixtures/magic10_v2/` (a v2 thresholds and a v2 configuration instance, and `LABEL.txt`) (WU-PR-02).
- The fail-closed loader `engine/config/magic10_v2_loader.py`, outside `engine/core/` and not a release member: it admits a complete v2 bundle from a root, beside the active release, with stable `M10V2_*` refusal codes and no default; the v2 `config_id` `m10-relevance-centers-type-v2.0.0`, canonical configuration and source-bundle digests, and the cache-key prefix `magic10:v2:` (WU-PR-03).
- The contract evidence record `audit/qa/hde-epic042/pr-04/v2_contract_evidence.txt` (273 rows), written only by `tools/evidence/generate_hde_epic042_v2_contract_evidence.py` and verified by its `--check`, with its owner test and Index and Mirror rows (WU-PR-04).

### Changed
- The canonical JSON gate `tools/evidence/run_canonical_json_gate.py` covers 34 targets, the earlier 26 plus the two catalogs and six schemas; its six arrays-as-sets rules are unchanged (WU-PR-04). The classifier registrations, the updater row (`EPIC042_PR04_PRIMARY_ARTIFACTS`) and the regenerated outputs of these units are as their pull requests recorded.
- This documentation pass changes `docs/INDEX.md`, `README.md`, `AGENTS.md` and `CHANGELOG.md` (WU-DOC-01): it adds the v2 contract files and their inactive posture, and corrects the three statements of the gate's target count.
- Nonclaims: no release member, `release_id`, active configuration or Reader shape changed; v1 stays active. No maxima value is canon, and the fixture identity values prove the procedure only. No QA verdict, acceptance, PF09 movement, canon drainage or closure is claimed.

Unreleased — HDE-EPIC042 WU-PR-01: real-path tuning-run identity proof (HDE-DISS005.3; Dissolution)

### Added
- Generator `tools/evidence/generate_hde_epic042_tuning_identity_hash.py`, with write and `--check` modes, and its owner test `tests/evidence/test_hde_epic042_tuning_identity_hash.py`. Per fixture pair (`fixtures/charts/alice.json` and `bob.json`) it hashes the LF-terminated canonical compat body that `hdctl showcompat` prints, computed through `evaluate_pair` and `compute_core`, for four runs: AB, BA, AB again and `python -m engine.cli showcompat` stdout. The proof passes only when all four bodies are canonical and equal. The generator probes release admission first: while the release is not admitted it prints `HDE_EPIC042_TUNING_IDENTITY_CHECK:RELEASE_NOT_ADMITTED`, exits 3 and writes nothing. It reads neither `artifacts/compat/AB.json` nor `BA.json`.
- The proof `audit/qa/hde-epic042/pr-01/tuning_identity_hash.txt` (`status: PASS`), with its path proof and Index and Mirror rows written by `tools/evidence/update_evidence_index.py`.

### Changed
- `ci/checks/classify_ci_changes.py` registers the generator's owner test; `tools/evidence/update_evidence_index.py` lists the proof (`EPIC042_PR01_PRIMARY_ARTIFACTS`); the architecture snapshot is regenerated by its owner.
- `README.md` and `docs/EVIDENCE_INDEX.md` mark `band_thresholds_identity_hash.txt` and `artifacts/compat/identity_hash.txt` as placeholder-era history and name the new proof.
- Nonclaims: no release member, threshold or configuration changes, and `release_id` is unchanged. The HDE-EPIC030 PR-04 records and the placeholder-era captures stay as written. The proof shows identity of the real compat body across the four runs; it does not prove compat score correctness. No GATE:CORE-DET change, PF09 movement, QA verdict, acceptance or closure is claimed.

Unreleased — HDE-CRD-0003: S19 review fixes, PF tool inputs, CI and evidence tooling, score-distribution utility (final repository documentation, WU-DOC-01)

### Added
- PF tool inputs `tools/pf_tool_inputs/` (S17; WU-PR-01; #835): the manifest `manifest.json` (`pf_tool_inputs.v1`), which names every PF document of `docs/hde/pfcanon/` in `amthorn78/glow-docs` at one source commit; digest-pinned copies of the documents that tools and tests read by content; the resolver `resolver.py`; and `refresh.py` with `--check` and `--source <path>`. Readers no longer need a `docs/pfcanon/` tree, so the gate, determinism, rails, close-pack and citation checks run again. The copies are tool input with no PF authority. Usage: README, "PF tool inputs (HDE-CRD-0003 S17)".
- Score-distribution utility `tools/score_distribution/score_distribution.py`, with its reference corpus and frozen baseline; it scores through `engine.compat.compute.evaluate_pair` with the admitted bundle and registers no route or `hdctl` command (S16; WU-PR-03; #837). Usage: README, "Score-distribution utility (HDE-CRD-0003 S16)".
- `hdctl showcompat --allow-prod-vendor <AUTHORIZATION_REF>`: showcompat's vendor acquisition meets the production vendor gate `bg:resolve` already had, with audit events whose `command` is `showcompat` or `showcompat:conjunction` (S01; WU-PR-06; #840). Details: `docs/CLI_commands.md`.
- `ADMITTED_CRD_QA` in `tools/evidence/update_evidence_index.py` admits HDE-CRD-0003 (`audit/qa/hde-crd-0003`, `audit.qa.hde_crd_0003`) (S14; WU-PR-04; #838).
- CI checks the architecture snapshot's currency: `python tools/evidence/generate_architecture_snapshot.py --check` runs in the product and evidence lanes, and a stale-copy test guards it (S12; WU-PR-08; #842).

### Changed / Fixed
- Vendor route selection: only an absolute HTTPS base with a host, no userinfo, query or fragment, and a terminal path segment exactly `v1` (legacy `bodygraphs`) or `v2` (`charts`) selects a route; every other base fails with `PROVIDER_ROUTE_UNSUPPORTED` before credential projection or I/O (S02; WU-PR-06; #840).
- The rails readers in `engine/providers/vendor_http.py` and `scripts/bodygraph/run_refresh_worker.py` open only on exactly `SAFE_MODE=0` and `ALLOW_NETWORK=1` (S06 X-03; WU-PR-06; #840).
- The compat route `/api/compat/v1` and its namespace answer 403 `ERR_WRITER_FORBIDDEN` unless `APP_ENV` is exactly `dev`, `test` or `local`; production-like posture still answers 404 `ERR_NOT_FOUND`, and `run_flask_dev.sh` sets `APP_ENV=dev` only when `APP_ENV` and `ENGINE_ENV` are both unset or empty (S03; WU-PR-07; #841).
- `run_sanity_pipeline.py --log-path` is validated before any step, and `build_release_attestation.py` claims its output root atomically and removes only what the run created (S04; WU-PR-05; #839).
- Governed gate check rows carry closed issue tokens, not exception text (S05; WU-PR-05; #839).
- Three owner tools parse their arguments before any side effect, so `--help` changes no tracked file (S06 S19-R04; WU-PR-05; #839).
- Close packs: a v2 manifest binds the close-pack writer decision record and the v2 source schema at a commit on `main`, and a v2 `--write` names `--governance-commit` (S15); Epic close runs are admitted by an identity rule through a tracked v2 candidate source, not a table edit (S13) (WU-PR-04; #838).
- The named tests are hermetic to git auto-maintenance, the temporary directory, an `HDAPI_BASE_URL` override and the caller's environment (S07), and the pre-push check's `replay` report is removed (S11) (WU-PR-02; #836).
- The architecture snapshot is regenerated by its owner (S12; WU-PR-08; #842).
- Release `1.3.0` is refreshed in place, with no version cut: 45 members, `release_id` `2d5a4ec485fde5dd51004e0286fff1cb1211e4ee79fa71bc62b2a5ecd0b6c129` (#840, #841).
- This documentation pass changes `AGENTS.md`, `README.md`, `docs/CLI_commands.md`, `docs/INDEX.md`, `docs/RUN.md` and `CHANGELOG.md` (WU-DOC-01).
- Not delivered: the S19 findings S19-R06, X-01, X-02 and X-04 are accepted unchanged by Product Owner decision P-1, each with the Specification's recorded reason; so `run_flask.py` still sets no `APP_ENV`. The vendored HDE Build Notes copy is not refreshed by this change.
- Nonclaims: no QA verdict, acceptance, Ops, deployment, PF09 movement, canon drainage or closure is claimed.

Unreleased — HDE-EPIC041: chart-loader boundary separation, final repository documentation (WU-PR-03)

### Added
- Adapter-owned chart entry `adapter/chart_orchestration.py::load_chart`, called as `load_chart(birthdate, birthtime, place, *, tz=None, correlation_id=None, log_sink=None)` or with the three birth arguments by keyword (HDE-SEPA006.1; WU-PR-01; #791). It owns the `SAFE_MODE` read for its log field, both clocks, the correlation id, the reads of the pinned ISO-3166 and IANA lists (anchored at the repository root, not the working directory), the fixture chart and one keys-only log line per call (`ts`, `route`, `provider`, `source`, `status`, `duration_ms`, `safe_mode`, `correlation_id`; `route` is `loader.load_chart`, `provider` is `fixtures`). The line goes to `log_sink` when given and to a module logger otherwise. The entry registers no route and writes no file.
- Pure Engine chart module `engine/charts/pure.py` (HDE-SEPA006.1; WU-PR-01; #791): `validate_birth_inputs(birthdate, birthtime, place, tz, *, iso_codes, iana_zones)`, `normalize_chart(obj)` and `ChartInputError` (`code` `READER_INVALID_INPUT`; `details.field` is `date`, `time`, `place` or `tz`). It does no time, randomness, environment, network, provider, logging or filesystem access, at import or in a call.
- Boundary checks: `tests/charts/test_chart_pure_interface.py` and `tests/charts/test_chart_pure_purity.py` for the pure module and `tests/adapter/test_chart_orchestration.py` for the entry (WU-PR-01; #791); `tests/charts/test_chart_loader_import_guard.py`, which fails if a tracked Python file outside the historical captures and the planning and canon trees imports `engine.charts.loader` or references `_call_legacy`, or if the module path exists; and `tests/scripts/test_make_compat_determinism_artifacts.py`, which pins the generator's exit 2 (HDE-SEPA006.2; WU-PR-02; #796).

### Changed / Fixed
- `engine/charts/loader.py` is removed (HDE-SEPA006.2; WU-PR-02; #796), with its legacy `load_chart(user_id)` signature, its provider-resolution path and its resolver-unavailable fallback chart. There is no compatibility shim, and `engine/charts/` holds only `pure.py`.
- The one intended failure-behavior change, by Product Owner decision: an argument shape that only the legacy signature took, such as `load_chart(user_id)`, raises `TypeError("Invalid arguments to load_chart")` from the Adapter entry.
- `scripts/make_compat_determinism_artifacts.py` imports the Adapter entry (#796). It still exits 2 with `compat_public not implemented` before its chart call and writes nothing.
- `tests/adapter/test_chart_orchestration_characterization.py` is retired, with a `tests/retired_tests.md` row that names `tests/adapter/test_chart_orchestration.py` as its replacing coverage (#796).
- No supported run of the chart path writes `artifacts/logs/loader_call.jsonl`; the tracked file is unchanged history.
- No release member, route, flag, CLI option, schema, governed evidence family or public byte changed. The admitted release stays `1.3.0` with 45 members and `release_id` `77204764c225b6458e748d8ba6ca2b196dd741b88a7250221a94a1640666c51e`.
- This documentation pass changes `CHANGELOG.md`, `ARCHITECTURE.md` and `AGENTS.md` (WU-PR-03).
- Not delivered: the generator's compat computation is not restored; `engine/util/input_validators.py` still reads its pinned lists relative to the working directory and its date parser still reads `TZ`; `artifacts/architecture/architecture_snapshot.keys_only.json` is not regenerated and still names `engine/charts/loader.py`.
- Nonclaims: no QA verdict, acceptance, Ops, deployment, release change, PF09 or board movement, canon drainage or closure is claimed.

Unreleased — HDE-CRD-0002: repository corrections, CI coverage, pre-push check and close-pack writer (final repository documentation, WU-DOC-01)

### Added
- Read-only pre-push check `tools/ci/prepush_check.py` with the reports `lanes`, `membership`, `build-notes`, `sweep` and `replay` (S20; #660). Usage, exit status and limits: README, "Pre-push check (HDE-CRD-0002)".
- Close-pack source schema `schemas/close_candidate_source.v2.json` for Epic and CRD identities, read by `tools/qa/generate_epic_close_pack.py` beside v1; the post-verdict CRD close-run family, published only by the updater's `publish_crd_close_run_family`; and the architecture decision record `docs/adr/hde/close_pack_writer_adr.md` (S21; #668). HDE-CRD-0002's own close pack, candidate source and close-run family (HDE-CRD-0002 close mutation set), HDE-EPIC041's (HDE-EPIC041 close mutation set, after its close-tooling repair admitted the Epic's close run), HDE-CRD-0003's (HDE-CRD-0003 close mutation set), HDE-EPIC042's (HDE-EPIC042 close mutation set, with its acceptance map and viability log), HDE-EPIC043's (HDE-EPIC043 close mutation set, with its acceptance map and viability log), HDE-CRD-0004's (HDE-CRD-0004 close mutation set), HDE-EPIC044's (HDE-EPIC044 close mutation set, with its acceptance map and viability log) and HDE-CRD-0005's (HDE-CRD-0005 close mutation set) are the only ones produced with it.
- CRD admission in the evidence updater: the source-owned `ADMITTED_CRD_QA` table admits HDE-CRD-0001 and HDE-CRD-0002 (S22; #634, #637).
- Release labels in the Machine Mirror `notes` of current-release captures, applied only when a capture's owner regenerates it (S11, S12, S13; #634, #637).
- `GEO_API_KEY` in `.env.example`, which CI now classifies (S16; #687).
- The S19 code and security review record, with its fixes landed or routed (S19; #656).

### Changed / Fixed
- CI coverage: every tracked test file reaches a CI lane or a full-validation target, or is retired with its reason in `tests/retired_tests.md`; the workflow's skip list matches the classifier's documentation prefixes (S03, S04, S05; #627, #630).
- The release attestation builds under a distribution-patched setuptools (S06; #634, #637).
- Every app factory answers an unknown path with the JSON `ERR_NOT_FOUND` envelope (S02; #643).
- `hdctl --help` describes showcompat's `magic10_compat_result.v1` output (S07; #643).
- `aux-preview --band` applies to pair-file input (S08; #651).
- The dev Reader harness `dev/reader_harness/app.py` is retired; `scripts/dev_start_reader.sh` is the dev Reader harness. `GET /reader` is served only when `APP_ENV` is exactly `dev`, and the runner binds `127.0.0.1` on `PORT`, default `8000` (S09, S10; #643, #646). The 2025-10-16 entry below that names the old harness is history.
- `bg:resolve --source vendor` needs a recognized `APP_ENV`; production-like vendor access needs `--allow-prod-vendor` and writes keys-only audit events to the sink named by `HDE_VENDOR_OVERRIDE_AUDIT_PATH` (S14; #651).
- The Endpoint Catalog matches the served routes; three canon-retired routes stay mounted but uncatalogued (S15; #643, #646).
- `docs/ADAPTER_009.md` states `invalid_json` for a compat GET with a body (S18; #643), and its readiness and port statements are corrected (S17; #687).
- Release `1.3.0` is refreshed in place, with no version cut: 45 members, `release_id` `77204764c225b6458e748d8ba6ca2b196dd741b88a7250221a94a1640666c51e` (#643, #646, #651, #656).
- This documentation pass brings `README.md`, `AGENTS.md`, `docs/EVIDENCE_INDEX.md`, `docs/CLI_commands.md`, `docs/RUN.md`, `docs/ADAPTER_009.md`, `docs/qa_harness_pattern.md`, `docs/contracts/reader_v2_public_bytes.md` and `docs/acceptance/reader_a7_crib.md` to the delivered state (WU-DOC-01).
- Not delivered: S01 (every release member in the wheel) was removed from the change; a wheel built from this tree still omits release members.
- Nonclaims: no QA verdict, acceptance, Ops, deployment, activation, PF09 or PF30 movement, canon drainage or closure is claimed.

Unreleased — HDE-EPIC040: Separation Pass 3 final repository documentation (README/CHANGELOG/AGENTS/docs/)

### Added
- Documented the delivered HDE-EPIC040 contract: the four-argument `compute_core(member_a, member_b, mechanics_bundle, release_id)` core reached through `evaluate_pair`; the strict `magic10_mechanics_config.v1`, `magic10_result.v1` and `magic10_compat_result.v1` schemas; canonical writers and sources; and the complete-versus-candidate boundary of the admitted `1.3.0` release with 45 members.
- Added `docs/contracts/reader_v2_public_bytes.md` for Reader v2 (`POST /api/reader?v=2`: the ten Magic-10 bands in canonical order, `[]` when ineligible, bands-only and numeric-free) and documented the production route `POST /api/reader` with its `v=1`/`v=2` selection.
- Documented the read-only golden comparator (`generate_config_artifacts.py --compare-goldens`) and Gate-readiness tool (`check_magic10_gate_readiness.py`) with their non-mutation and closed-rails constraints, and routed readers to the decided C040-06 Channel taxonomy record, including why Integration uses the broad `individual` grouping.

### Changed / Fixed
- Corrected the Reader v1 contract page: a schema-valid example from the goldens, the conformed error branch (`schema`, `ok`, `code`, `error`; governed pairs only; C040-08) and the retired `*_leader` identities recorded as history.
- Corrected live-path descriptions: `docs/server/reader_v1.md` no longer documents `GET /api/reader` (the production Reader is `POST /api/reader`; dev `GET /reader` is Reader v1); the transport-evidence pages scope the Reader 405 predicate to the unprefixed `POST /reader`; the README `aux-preview` example reads a `showcompat` stdout pair file; the release-cut guidance names the admission constants a new release must change; and configuration pages name the current Magic-10 sources.
- Recorded Canon status: C040-06, C040-07 and C040-08 are decided and delivered, and their drainage into permanent PF canon is pending with its maintainers as of HDE-EPIC040-PR07. No QA verdict, acceptance, OPS01 attestation, deployment, activation, PF09 movement or epic closure is claimed.

Unreleased — HDE-EPIC039: Calcination Pass 6 documentation alignment (README/CHANGELOG/AGENTS/docs/)

### Added
- Documented the five landed HDE-EPIC039 workstream families: the exact canonical-JSON/narrative inventory, unified evidence publication, reusable current-state QA mechanics, change-aware ordinary CI plus generic release posture, and deterministic generic closeout-candidate capability.
- Recorded the canonical JSON boundary as 26 governed targets with six explicitly declared arrays-as-sets rules, alongside the 360-row/template direction-native narrative pack split 120 each across `shared`, `a_to_b`, and `b_to_a` with two governed suppressions.

### Changed / Fixed
- Corrected evidence ownership so `tools/evidence/update_evidence_index.py` is the sole active skeleton writer and orientation compatibility writes delegate to it; subsequent updater, orientation, and mirror validation is described as read-only.
- Updated agent and developer references to the generic QA harness's stable epic/check identities and five statuses, and to ordinary CI's one exact-head `test` job, automatic pull-request supersession cancellation, seven change-aware lanes, and truthful final audit marker.
- Documented removal of active HDE-EPIC038-specific closeout, receipt, private-variable, network, and source-feedback bindings plus the epic-agnostic two-file closeout-candidate writer/checker and isolated manual validation workflow, while preserving the generic fifteen-stage release posture and historical HDE-EPIC038 evidence. No real HDE-EPIC039 candidate, report, manifest, acceptance map, token matrix, QA log, OPS, Live QA, acceptance, PF09 movement, Product Owner closeout, deployment, or epic closeout is claimed.

Unreleased — HDE-EPIC038: Distillation reliability final repo docs sweep (README/CHANGELOG/AGENTS/docs/)

### Added
- Documented HDE-EPIC038 as a docs-visible Distillation reliability slice covering direct-only PostgreSQL transport, manifest-derived release identity, updater-owned evidence graph discipline, configured-v2 mapped-cache boundaries, and its historical nineteen-stage release-sanity chain. Under PF10 §2.3, current exact-source admission is the fifteen-stage generic chain; frozen historical-bridge and OPS packets are no longer current release gates.
- Added navigation for current HDE-EPIC038 evidence anchors including `artifacts/runtime/direct_db_selection.snapshot.json`, `artifacts/audit/env/env_snapshot.json`, `artifacts/architecture/architecture_snapshot.keys_only.json`, `artifacts/bodygraph/v2_mapped_cache/`, `audit/ops/hde-epic038/ops-02/`, `audit/ops/hde-epic038/ops-03/`, and `audit/gates/sanity_pipeline/sanity_pipeline.log`.

### Changed / Fixed
- Refreshed top-level release-attestation wording from PR-A/stage-14-stop posture to the current exact-source external attestation posture: the fifteen-stage generic gate emits PF12's `PR06R_B_FINAL_PASS` v1 compatibility value without claiming HDE-EPIC038 completion, QA PASS, acceptance, PF09 movement, OPS, deployment, or closeout.
- Clarified that current DB runtime selection is direct-only through `DATABASE_URL`; `DB_ALLOW_BRIDGE_IN_PROD`, `DB_BRIDGE_URL`, and `DB_FORCE_BRIDGE` are retired presence-sensitive refusal keys, while bridge and OPS-01 artifacts remain historical integrity evidence only.
- Corrected mapped-cache documentation to describe the bounded explicit-upsert mapped-payload write/read-back path while preserving closed-rails zero I/O, legacy fallback, no raw vendor-payload persistence, production-like write refusal, and no QA/PF09/deployment/epic-closeout claims.

Unreleased — HDE-EPIC037: Fermentation Pass 8 final repo docs sweep (README/CHANGELOG/AGENTS/docs/)

### Added
- Documented HDE-EPIC037 as the completed Fermentation Pass 8 repo-evidence slice for HDE-FERM008.7 through HDE-FERM008.12, including field-sufficiency, deterministic v2 ChartResult adapter mapping, configured-v2 `bg:resolve --source vendor --dry-run` charts-route wiring, v2-to-compat proof, PO-produced OPS-01 smoke evidence, and PR-05 parent binding.
- Added repo-doc navigation for PR-01 through PR-05 evidence families, PO-only OPS-01 evidence under `audit/ops/hde-epic037/ops-hde-epic037-001/`, and parent binding artifacts under `docs/acceptance_map_epic037.json` and `audit/qa/hde-epic037/`.

### Changed / Fixed
- Refreshed public and developer docs from HDE-EPIC036 Fermentation Pass 7 wording to HDE-EPIC037 Fermentation Pass 8 current repo truth while preserving EPIC036 as historical pre-adapter route-policy evidence.
- Clarified that `parent_posture=supportable_to_done` is supportable for later PF09 drainage from repo evidence only; this docs sweep does not move PF09 status, claim QA PASS, rerun OPS, make live vendor calls, claim PO closeout, or close the epic.
- Preserved HDE-EPIC037 nonclaims: no public Reader change, new public route, public flag, public payload or transport change, new HTTP home, app-side HumanDesignAPI ownership or call-path transfer, raw secret/request/response/vendor payload persistence, production deployment, board update, broad HumanDesignAPI v2 platform conformance, or AI scope.

Unreleased — HDE-EPIC036: Fermentation Pass 7 final repo docs sweep (README/CHANGELOG/AGENTS/docs/)

### Added
- Documented HDE-EPIC036 `bg:resolve --source vendor` route-policy classification: configured v2 bases select `unsupported_runtime_nonclaim` before legacy `bodygraphs` request construction, while non-v2 bases preserve explicit legacy BodyGraph fallback.
- Added repo-doc navigation for PR-01 route-policy artifacts under `artifacts/vendor/hdapi_v2/` and `audit/qa/hde-epic036/`, plus PR-02 evidence-loop binding through `docs/acceptance_map_epic036.json`, token matrix, viability log, doc-delta candidate surfaces, Human Evidence Index, Machine Mirror, hash sentinels, and path proofs.

### Changed / Fixed
- Refreshed public and developer docs from HDE-EPIC035 Fermentation Pass 6 wording to HDE-EPIC036 Fermentation Pass 7 current repo truth while preserving prior evidence history.
- Clarified that HDE-FERM008.6 is supportable for later PF09.5 HDE Build Checklist Fermentation drainage from repo evidence, but this docs sweep does not move PF09.5 status or complete the HDE-FERM008 parent.
- Preserved HDE-EPIC036 nonclaims: no QA PASS, OPS completion, OPS execution, live vendor observation, PF09.5 status movement, HDE-FERM008 parent Done, epic closeout, full HumanDesignAPI v2 runtime-conformance claim, public Reader change, public route/flag/payload/transport change, new HTTP home, app-side HumanDesignAPI credential ownership, raw payload persistence, or AI scope.

Unreleased — HDE-EPIC035: Fermentation Pass 6 final repo docs sweep (README/CHANGELOG/AGENTS/docs/)

### Added
- Documented HDE-EPIC035 evidence outcomes for PR-01 provider-outcome mapping, PR-02 response-normalization exact schema/adapter gap, OPS-01 retained v2 `charts/simple` geokey/auth evidence plus legacy `bg:resolve` runtime gap, and PR-03 evidence-loop binding.
- Added repo-doc posture for secret-safe v2 chart/geokey validation: v2 chart-style routes use `Authorization: Bearer <redacted>`, geocode-required v2 chart routes use `HD-Geocode-Key: <redacted>`, and preserved legacy BodyGraph-style routes use `HD-Api-Key: <redacted>` only where intentionally retained.

### Changed / Fixed
- Refreshed public and developer docs from HDE-EPIC034 Fermentation Pass 5 wording to HDE-EPIC035 Fermentation Pass 6 current repo truth while preserving prior evidence history.
- Clarified that `hdctl bg:resolve --source vendor` remains a legacy BodyGraph ingest-path workflow and must not be presented as the canonical v2 chart/geokey validation path; v2 `charts` / `charts/simple` observations carry that evidence posture.
- Preserved HDE-EPIC035 nonclaims: no public Reader change, public route/flag/payload/transport change, new HTTP home, app-side HumanDesignAPI call path, raw secrets or raw payload persistence, vendor-v2-specific acceptance token, QA PASS, OPS completion, PF09 status movement, HDE-FERM008 parent Done, epic closeout, full HumanDesignAPI v2 runtime-conformance claim, or AI scope.

Unreleased — HDE-EPIC034: Fermentation Pass 5 final repo docs sweep (README/CHANGELOG/AGENTS/docs/)

### Added
- Documented HDE-EPIC034 evidence families for source selection / v1 legacy isolation, request shaping, response-envelope mapping, adapter/presenter boundary proof, closed-rails deterministic shaping/refusal proof, OPS-02 open-rails smoke evidence, and PR-06 evidence binding.
- Added repo-doc posture for `HD_API_BASE_URL` as the vendor API version owner, version-neutral runtime resources (`charts`, `charts/simple`, `charts/coordinates`), and v2 Bearer-auth versus legacy `HD-Api-Key` auth boundaries.

### Changed / Fixed
- Refreshed public and developer docs from HDE-EPIC033 inventory-only wording to HDE-EPIC034 current repo truth while preserving `artifacts/vendor/hdapi_v2/` as a governed evidence-family name rather than runtime API-version authority.
- Clarified that OPS-02 / PR-06 supports HDE-FERM008.2 only and does not claim HDE-FERM008 parent completion, HDE-FERM008.3/.4/.5 completion, full HumanDesignAPI v2 runtime conformance, public Reader changes, a new HTTP home, public transport changes, OPS execution by this PR, or AI scope.

Unreleased — HDE-EPIC033 PR-01: HDAPI contract-inventory evidence (README/CHANGELOG/AGENTS/docs/)

### Added
- Documented the HDE-EPIC033 PR-01 HumanDesignAPI v2 and legacy v1 contract-inventory evidence family under `artifacts/vendor/hdapi_v2/`, including source inventory, validated route-spec posture, known-anomaly quarantine, endpoint reference, contract map, source-cache inputs, path proofs, acceptance map, token evidence matrix, and Evidence Index / Machine Mirror coverage.
- Added repo-doc posture for the closed-rails source-cache default in `tools/evidence/generate_hdapi_v2_contract_inventory.py` and the explicit public-doc refresh mode (`--refresh-public-docs` with `SAFE_MODE=0` and `ALLOW_NETWORK=1`).

### Changed / Fixed
- Clarified that HDE-EPIC033 PR-01 is inventory-only for HDE-FERM006.1 through HDE-FERM006.4 and does not claim HumanDesignAPI v2 runtime request shaping, source selection, live conformance, public Reader changes, open-rails vendor smoke, a new HTTP home, or AI scope; HDE-FERM007 and HDE-FERM008 remain follow-up/out of scope.
- Clarified that `llms.txt` / `llms-full.txt` are documentation-discovery-only context and that the suspect `api-reference/openapi.json` source is quarantined rather than trusted authority.

Unreleased — HDE-EPIC032: final repo docs sweep (README/CHANGELOG/AGENTS/docs/)

### Added
- Documented HDE-EPIC032 Fermentation Pass 3 outcomes in repo docs with verified evidence homes for narrative router parity/indexing, narrative registry diff/pack identity/indexing, DB bridge/provider parity posture, non-dev typed DB failure posture, and OPS-01 provider parity closure evidence.
- Added repo-verified EPIC032 evidence references: `audit/gates/narratives/keys_10x4.table.json`, `artifacts/narratives/router/parity_abba.log`, `artifacts/narratives/router/cli_http_parity.log`, `audit/gates/narratives/registry.diff.json`, `audit/gates/narratives/pack_identity.txt`, and `audit/docdeltas/hde-epic032_doc_deltas.md`.

### Changed / Fixed
- Clarified EPIC032 DB evidence references and proof-label posture: `tools/evidence/generate_db_bridge_parity.py`, `artifacts/db_bridge/provider_parity.proof.json`, `artifacts/runtime/env_connectivity.nondev_failure.json`, `audit/ops/hde-epic032/db-provider-parity/provider_parity_closure_decision.json`; `DB_PROVIDER_PARITY_OK` / `DB_BRIDGE_CAPS_OK` / `DB_BRIDGE_FALLBACK_OK` are documented as proof labels while `DEV_DB_BRIDGE_FALLBACK_OK` remains the acceptance token for dev bridge fallback scope.
- Clarified OPS-01 provider parity closure evidence as OPS evidence only (not QA PASS, not PF09 status move, not epic closure claim) and preserved the unchanged public Reader contract posture.

Unreleased — HDE-EPIC031: final repo docs sweep (README/CHANGELOG/AGENTS/docs/)

### Added
- Documented HDE-EPIC031 as the first SAFE rails Fermentation Pass 2 docs sweep for PF09.5 HDE-FERM001.2, HDE-FERM001.3, and HDE-FERM001.4, with PR-01 provider-gate policy evidence, PR-02 keys-only vendor log evidence, and PR-03 evidence/index coherence evidence.
- Added repo-verified EPIC031 evidence homes: `audit/qa/hde-epic031/pr-01/`, `audit/qa/hde-epic031/pr-02/`, `audit/qa/hde-epic031/pr-03/`, and supporting PR-01 vendor policy artifacts under `artifacts/vendor/`.

### Changed / Fixed
- Clarified that HDE-EPIC031 preserved public-surface boundaries: no public Reader contract change, no public route/flag/payload-field change, no live vendor execution, no HDAPI v2 runtime conformance, no close-pack output, no token-matrix rows, and no PF-Canon edit.
- Clarified that PR-02 vendor-specific evidence lives under `audit/qa/hde-epic031/pr-02/` rather than shared DB-bridge paths such as `artifacts/logs/keys_only.sample.jsonl` or `artifacts/ops/rails_open_scope.txt`.

Unreleased — HDE-EPIC030: final repo docs sweep (README/CHANGELOG/AGENTS/docs/)

### Added
- Documented EPIC030 Dissolution Pass 3 evidence families under `audit/qa/hde-epic030/pr-01/` … `pr-05/` with governed `.path_proof.txt` siblings and Index/Mirror bindings.
- Documented PR-05 category-framework closure evidence for `HDE-DISS006.3`, `HDE-DISS006.4`, and `HDE-DISS006.5` via `per_channel_mechanics.json`, `category_canonical_compare.log`, and `category_framework_binding.log`.

### Changed / Fixed
- Updated docs posture from EPIC027-led wording to EPIC030 current truth: internal/admin/dev-surface closure focus, explicit public-vs-admin split, and unchanged public Reader bands-only numeric-free contract.
- Clarified EPIC030 slice evidence roles (`pr-01`…`pr-05`) without implying new public routes/flags, alternate evidence homes, or EPIC030 close-pack artifacts.

Unreleased — HDE-EPIC027: final repo docs sweep (README/CHANGELOG/AGENTS/docs/)

### Added
- Documented explicit conjunction compat `identity_hash` capture and evidence-index coverage (`artifacts/compat/identity_hash.txt` in `docs/evidence/INDEX.json` + `artifacts/evidence_index.jsonl`).
- Documented canonical EPIC027 acceptance-ledger and close-pack homes: `docs/acceptance_map_epic027.json`, `audit/qa/hde-epic027/token_evidence_matrix.md`, `audit/qa/hde-epic027/acceptance_map_viability.log`, `audit/EPIC-027_MANIFEST.json`, and `audit/EPIC-027_close_report.md`.
- Documented CLI installability/help/version evidence generated by `tools/cli/generate_cli_conformance_artifacts.py` under `artifacts/cli/install/` and `artifacts/cli/help/` (including console entrypoint proof in `artifacts/cli/install/entrypoints.txt`).

### Changed / Fixed
- Refreshed README/AGENTS/docs references from EPIC026-focused QA ledger wording to EPIC027 current surfaces, including conjunction writer readback evidence (`artifacts/writer/conjunction_write_readback.log`, `artifacts/writer/conjunction_writer_summary.json`).
- Clarified writer conjunction evidence posture: open rails for provider acquisition are caller-provided and explicit (`SAFE_MODE=0` + `ALLOW_NETWORK=1`) rather than silently forced open by tooling.

Unreleased — HDE-EPIC025: Repo Docs Sweep (README/CHANGELOG/AGENTS/docs/)

### Added
- Documented the EPIC025 compat contract and endpoint catalog posture (probe-only GET, POST-only internal admin surface, env-gate + catalog entry) alongside CLI stdout LF discipline and deterministic emitter coupling.
- Documented `/reader` A7 transport proofs and the proof artifacts emitted under `artifacts/proofs/` when `HDE_WRITE_A7_PROOFS=1`, plus the env-gate proof for `/reader`.
- Added EPIC025 QA evidence root and close-pack documentation: `audit/qa/hde-epic025/qa_step_logs_manifest.json`, per-check logs under `audit/qa/hde-epic025/checks/<check_id>/primary.log`, and close-pack outputs (`audit/EPIC-025_MANIFEST.json`, `audit/EPIC-025_close_report.md`, `audit/docdeltas/hde-epic025_doc_deltas.md`).
- Added documentation for the evidence-paths validation and LF-endings gates (`tools/evidence/validate_evidence_paths.py`, `tools/evidence/check_lf_endings.py`) and their QA logs in the EPIC025 root.

### Changed / Fixed
- README/AGENTS/docs refreshed to align EPIC025 evidence posture (compat contract, showcompat stdout rules, `/reader` A7 proofs, QA evidence root) and EPIC025 close-pack outputs.

2026-01-05 — HDE-EPIC022 Remediation 1 (Freeze-Pack identity contract hardening)

### Added
- Freeze-Pack manifest contract clarified: single SoT at `catalog/manifest.json` (top-level keys exactly `root`, `version`, `built_at_utc`, `files`, no self-listing) with canonical JSON bytes; `release_id = sha256(canonical_bytes(catalog/manifest.json))` (lowercase hex). Evidence copy is `artifacts/math/freeze_pack_manifest.json` (byte-identical), and evidence-only summaries (e.g., `manifest_snapshot.json`) are not identity inputs.
- Canonical recompute and evidence set: `python scripts/release_id_recompute.py --check` (fail-closed canonical recompute; writes recompute log/sha) and governed outputs `artifacts/math/release_id.txt`, `artifacts/math/release_id_recompute.log`, `artifacts/math/checksums_audit.log`, `artifacts/math/manifest_snapshot.json`, `artifacts/proofs/env_pins.txt`.
- Fail-closed identity gate wired to closed rails: `python ci/checks/check_release_identity.sh` (Python entrypoint) validates schema/bytes/evidence and runs the recompute `--check`; the gate also runs inside `python tools/evidence/run_sanity_pipeline.py` alongside deterministic suites.
- Regression coverage retained: `tests/scripts/test_release_id_recompute.py` proves `--check` fails closed without rewriting freeze-pack inputs and that write-mode recovery produces the full evidence set in an isolated workspace.
- Note added 2026-12-01 (HDE-CRD-0004, S07): the full `python scripts/release_id_recompute.py --check` mode that the three items above cite is retired. It refuses with a message naming `--check-manifest-only`, now the only source check, and derived release evidence is verified by the external attestation, `tools/evidence/build_release_attestation.py`. The items above are kept as written.

### Changed / Fixed
- README/AGENTS/docs call out the release identity workflow (closed rails by default), canonical commands used in CI, and the governed evidence set/posture to prevent alternate manifest semantics or stale operator guidance.

2025-12-29 — EPIC-021: Calcination evidence pass (registry, sanity, QA harness)

### Added
- Serializer consolidation: canonical serializer and presenter remain the single source for Reader/CLI bytes; closed-rails pins documented for CLI suites.
- Evidence posture: `tools/generate_registry_report.py` emits `artifacts/registry/registry_report.json`; `tools/evidence/run_sanity_pipeline.py` captures `artifacts/sanity/sanity.log` with path proofs; `tools/evidence/update_evidence_index.py` refreshes Index/Mirror bindings for registry/sanity artifacts.
- QA harness: `tools/qa/epic021_qa.py` writes QA_ROOT logs under `audit/qa/hde-epic021/` (bootstrap log, per-step logs, QA step manifest, acceptance-map viability log) and references `docs/acceptance_map_epic021.json` plus `audit/qa/hde-epic021/token_evidence_matrix.md`.

### Changed / Fixed
- README/AGENTS/docs refreshed to align with EPIC021 deterministic rails, registry report governance, sanity pipeline, and QA harness workflows; PF-Canon titles are used for authoritative references.
- EPIC021 is a Calcination evidence pass; no breaking changes to the public Reader/CLI API, but QA artifacts and evidence indices were updated.

2025-12-22 — EPIC-020: Separation Pass 1 — Error & Identity Surfaces

### Added
- Canonical `error_v1` envelope with typed error tokens, CLI stdout/stderr separation, LF discipline, and usage-exit 64 handling; error parity harnesses and schema checks wired into governed evidence under `errors/*` and `parity/*`.
- Shared presenter/emitter across Reader HTTP and CLI with serializer guards; `showcompat` emits canonical JSON bytes with AB↔BA/two-run identity and preimage recompute proofs captured under `artifacts/presenter/*`.
- `/internal/version` internal identity surface returns fixed-order fields (`engine_tag`, `build_commit`, `invocation_tag`, `invocation_sha256`, `emitter_sha256`, `release_id`) with GET/HEAD/conditional parity and identity artifacts under `artifacts/ops/internal_version/*` and `artifacts/math/*`.
- EPIC020 closed-rails CI job (SAFE_MODE=1, ALLOW_NETWORK=0, LC_ALL=C, LANG=C, TZ=UTC) plus EPIC020 QA checklist (`docs/QA_CHECKLIST_EPIC020.md`) covering deterministic suites, env-pin evidence, and scoped evidence-only expectations.

### Changed / Fixed
- README/AGENTS/docs now describe EPIC020 separation posture, presenter/emitter allow-listing, canonical error handling, and the `/internal/version` ops-only surface.
- Evidence and QA references updated to point to EPIC020 artifact families (`ERROR_*`, `PRESENTER_*`, `INTVER_*`) and acceptance map bindings.

2025-12-18 — EPIC-019: Remedial harnesses and evidence wiring (C1–C3)

### Added
- Dev Reader helper (`scripts/dev_start_reader.sh`) and infra-owned `DEV_SAMPLER_URL` binding documented for Codespaces/local dev; dev sampler healthcheck harness (`scripts/qa/dev_sampler_healthcheck.py`) captures APP_ENV gating under closed rails.
- Dev sampler Live QA harness (`scripts/qa/dev_sampler_live_qa.py`) produces governed D3 evidence (allowed/forbidden APP_ENV permutations) under `audit/qa/hde-epic019/dev_sampler_http/` and is indexed into acceptance map/manifest bindings.
- D6 open-rails Live Vendor QA harness (`scripts/qa/d6_live_vendor_qa.py`) with classified outcomes (`OK`, `FAIL_VENDOR`, `FAIL_TOOLING`) and governed logs/snapshots under `audit/qa/hde-epic019/d6-vendor-live-qa/`, mapped to D6 tokens.

### Changed / Fixed
- Dev Reader helper now tolerates empty/unset APP_ENV when invoked by harnesses; README/AGENTS/docs describe dev/admin-only posture and APP_ENV gating semantics without over-specifying edge cases.
- Evidence docs and acceptance roster updated to reflect EPIC019 remedial bindings (D3 Live QA + D6 vendor Live QA) and to reference PF-Canon titles for rails semantics.

2025-12-15 — EPIC-019: HD Dissolution Pass 2 close-out

### Added
- Sampler core (HDE-DISS003) completed with deterministic sampler harnesses (dev-only CLI `hdctl dev:sampler` and HTTP `/internal/dev/sampler`), seeded replay logs, diversity proofs, and governed evidence families indexed for sampler pool snapshots, ABBA parity, two-run identity, and seed replay.
- Engine Core (HDE-DISS004) completed with purity checks, JSON compare logs, ABBA parity, and two-run identity evidence; outputs are governed under `artifacts/core/` with schemas in `docs/schemas/core/`.
- Determinism/sanity pipeline now executes sampler and Engine Core evidence generators under closed rails, enforcing env pins and mirroring evidence to INDEX/Mirror with path proofs.
- Acceptance posture updated: EPIC019 sampler/core tokens are Green and mapped in `docs/acceptance_map_epic019.json` with manifest references in `docs/acceptance_maps.json`.

### Changed / Fixed
- Env-pins mismatch resolved: determinism helper enforcement is documented alongside `ci/checks/check_env_pins.sh` to gate SAFE_MODE/ALLOW_NETWORK/locale/timezone pins for docs and tests.
- Manifest token bindings corrected for EPIC019 acceptance, aligning sampler/core artifacts with the acceptance map and mirror records.
- `SANITY_PIPELINE_OK` manifest hash/size corrected to reflect the updated pipeline log and mirror entries.

2025-12-02 — EPIC-018: HD Calcination Pass 3 close-out

### Added
- Determinism rails (D1/D2) finalized with canonical JSON, AB↔BA/two-run identity proofs, and a determinism helper that pins locale/timezone and blocks network.
- CLI guard rails (D3): serializer grep guard and emitter symbol proof, both gated by the determinism helper and writing governed artifacts under `artifacts/cli/guards/`.
- Evidence skeleton and sanity pipeline (D4): orientation demo, sanity log capture, and governed index/mirror/path-proof discipline for all artifacts.
- Governed config artifacts and acceptance map (D5): config generators plus `audit/EPIC-018_config_acceptance_map.json` tying PF09 tasks to governed outputs.
- Typed FE/BE bundles (D6): bundle generator and schemas for frontend/backend parity with governed config and registry.
- Epic manifest and close report (D7): `audit/EPIC-018_MANIFEST.json` and `audit/EPIC-018_close_report.md` with path proofs.

### Changed
- README/AGENTS/docs now describe closed-rails posture, evidence harness workflow, config governance, and EPIC018 manifest/close-pack references.
- Deprecated guidance about manual evidence edits and open-rails runs removed; documentation now points to PF-Canon titles for transport and acceptance specifics.

2025-11-22 — EPIC-017: HD Calcination Pass 2 close-out

### Added
- EPIC017 manifest and close-out report under `audit/` plus PF doc-delta drafts for PF09/PF10/PF12/PF14/PF19/PF20/PF04.
- Acceptance map for EPIC017 foundations (`docs/acceptance_map_epic017.json`).

### Changed
- README/AGENTS/docs refreshed to describe the canonical emitter, registry loader, deterministic ordering layer, and the evidence ledger now backed by a machine mirror self-record.
- CHANGELOG now marks Calcination foundations as complete; vendor ingest (EPIC011) remains parked while matching foundations carry forward.

2025-11-14 — EPIC-011: Bridge adapter evidence (S2–S7)

### Added
- HTTPS pg-bridge coverage in `BridgeProvider`, including `/health`, `/`, `/query`, and `/introspect/{search_path,grants,fingerprint}` with typed error mapping and a version probe.
- Adapter-level introspection helpers (`DBAccess.introspect_version/search_path/grants/fingerprint`) and harness scripts:
  - `scripts/db_bridge/capture_introspection.py`
  - `scripts/db_adapter/capture_adapter_introspection.py`
  - `scripts/ops/capture_rails_open_scope.py`
- Keys-only HTTP logging via `engine.ops.http_log.log_http_call`, writing canonical JSONL to `artifacts/logs/keys_only.sample.jsonl`.
- Rails-open scope evidence at `artifacts/ops/rails_open_scope.txt` proving only bridge routes were exercised.
- Human and machine evidence indices updated with `.path_proof.txt` files for all S2–S7 artifacts (PF09 / PF12 discipline).

### Changed
- Updated documentation (README, AGENTS, docs/ADAPTER_DB.md, design package) to reflect the HTTPS bridge adapter workflow and evidence lifecycle.

2025-11-12 — EPIC-010: R7 remediation (docs & evidence pointers)

### Changed
- Confirmed the canonical Aux route `GET /api/aux/narrative?v=1` with `/aux/narrative?v=1` as the byte-identical BC alias.
- Documented the generic suppression posture (200 empty, no ETag, optional `X-Narrative-Policy: suppressed`).
- Captured provenance echoes on both outcomes (headers `X-Narrative-Pack-Sha`, `X-Narrative-Composition`).
- Recorded determinism under `LC_ALL=C`, `LANG=C`, `TZ=UTC` with two-run identity checks.
- Refreshed the Aux header snapshots and synchronized the human index plus single-file machine mirror (JSONL with proof anchors).

2025-11-11 — EPIC-010: Aux Narrative Surface (single PR)

### Added
- **Sealed narrative pack** under `catalog/narratives/{keys.json,templates.json,palettes.json,suppression_map.json,manifest.json}` with one `.sha256` sidecar per file; `pack_sha` = sha256 over canonical `manifest.json`.
- **Loader mount** at `/narratives/<pack_sha>/…` (verify → atomic swap; **no DB on hot path**).
- **Keys-only router & composer**: deterministic routing `(category, band, perspective, viewer_top, flags)` → `{personal_key, shared_key}`; tuple validation; **echo** `pack_sha` & `composition_id`.
- **Aux narrative surface**: `GET /aux/narrative` returns **200 text/plain** + quoted strong `ETag` on text; **200 empty/no-ETag** on suppression.
- **Evidence** (same PR): 10×4 coverage at `audit/gates/narratives/keys_10x4.table.json`; two Aux header snapshots at `tests/transport/headers/aux_text_200.snap` and `tests/transport/headers/aux_suppression_200.snap`; Human Index + Machine Mirror updated.

### Tokens (PASS)
JSON_CANONICAL_CHECK_OK · PACK_SHA256_SIDECARS_OK · PACKS_MANIFEST_OK · NARR_PACK_IDENTITY_OK ·
NARR_ROUTER_KEYS_ONLY_OK · NARR_DETERMINISM_OK · NARR_AB_BA_COHERENCE_OK · COMPOSE_IDS_DETERMINISM_OK ·
NARR_200_TEXT_OK · NARR_SUPPRESSED_NO_ETAG_OK · NARR_REGISTRY_CLOSURE_OK ·
EVIDENCE_INDEX_UPDATED_OK · EVIDENCE_INDEX_HASH_OK · EVIDENCE_INDEX_MIRROR_OK · EVIDENCE_PATHS_VALIDATED_OK

2025-11-07 — EPIC-009: Ops Safety & DB Runtime Posture

### Added
- **SAFE rails refusal** at `/ops/rails/refusal` (GET/POST identical 503) with typed JSON body,
  `Content-Type: application/json; charset=utf-8`, `Cache-Control: no-store`, and **no ETag**.
- **Keys-only logging** for refusal using canonical keys `{at, route, status, duration_ms, idempotence_hash, release_id}`.
- **No-I/O guard** proving zero external I/O (HTTP/DNS/sockets/SDK) during refusal.
- **Env-matrix (selection-only)** evidence: success chooses `DATABASE_URL` or `DB_BRIDGE_URL` (redacted),
  failure is a frozen typed envelope; no connectivity in snapshots.
- **DB runtime posture** with connection-time fallback for scripts:
  try `DATABASE_URL`, on connection failure fall back to **Postgres-scheme** `DB_BRIDGE_URL`; fail if neither connects.
  Evidence includes exact `search_path = "hde, public"`, schema-qualified **grants** (ASCII sort; present-even-empty ADP),
  normalized **DDL fingerprint** (extensions/sequences/indexes/constraints/domains/functions; strips volatiles & ext versions),
  and **migration two-run identity** (`no-op` on second run).
- **PF12 parity**: updated **Human Evidence Index** + **Machine mirror JSONL** in the **same PR**;
  added **INDEX.sha256** sentinel (LF-terminated, lower-hex; not mirrored); path-proofs present.

### Tokens (PASS)
ENV_RAILS_POLICY_OK · ERROR_CACHECTL_NOSTORE_OK · ERROR_CTYPE_JSON_UTF8_OK · NO_CONTENT_ENCODING_OK
· NO_EXTERNAL_IO_ON_REFUSAL_OK · OBS_KEYS_ONLY_OK · PII_REDACTION_OK · DB_CONN_ENV_OK · DB_CONN_TYPED_ERROR_OK
· DB_RUNTIME_SEARCH_PATH_OK · DB_ROLE_OK · DB_SCHEMA_FINGERPRINT_OK · MIGRATION_RUNNER_OK · MIGRATION_LOGGED_OK
· MIGRATION_REPLAY_IDENTITY_OK · EVIDENCE_INDEX_UPDATED_OK · EVIDENCE_INDEX_MIRROR_OK · EVIDENCE_PATHS_VALIDATED_OK
· EVIDENCE_INDEX_HASH_OK · CI_CHECK_FINAL_LF_OK · CI_CHECK_MIRROR_SCHEMA_OK

2025-11-05 — EPIC-008: Writers & Auth

### Added
- Admin-only diagnostic writer endpoint to prove 2xx JSON rules.
- Deterministic writer transport: `Cache-Control: no-store`, **no ETag**, **never 304**, **no compression**; **HEAD→405** (no body) and **OPTIONS→204** (no body) with `Allow: POST, OPTIONS` and `Content-Length: 0`.
- Strict request validation for writer routes:
  - wrong/missing `Content-Type` → **415** (`invalid_content_type`)
  - malformed JSON/UTF-8/BOM → **400** (`invalid_json`)
  - unknown fields → **422** (`unknown_key`)
  - other schema violations → **422** (`invalid_input`)
  - payloads over **32 768 bytes** → **413** (`request_too_large`)
- Auth boundary for writers: `Authorization: Bearer`, **401** (with `WWW-Authenticate: Bearer`) vs **403**.
- Idempotent write path (preimage → sha256 digest → transactional persist) with **same-status** behavior on duplicates.
- Evidence updates: human index (`docs/evidence/INDEX.json`) and PF12 machine mirror (`artifacts/evidence_index.jsonl`) updated in the same commit; hash sentinel added.
- DB migration DDL: `migrations/008_writers_auth.sql` (creates `hde.idempotent_writes`).

### Changed
- `/api/compat/v1` success responses now explicitly set `Cache-Control: no-store`.

### Notes
- DB ops migration tooling/runbook is scheduled for a later ops epic; this release includes DDL only.

2025-10-31 — CLI file inputs and transport key-order fix
- CLI: add --pair-file / --a-file & --b-file plus --dump-reader/--dump-admin-dir; stdin and --a/--b preserved.
- Service: enforce internal/version key order and header invariants.
- Tests, QA admin dumps, and docs updated; Evidence Index entries added.

2025-10-31 — EPIC-006 Mechanics Foundations (closure)

**Highlights**
- Deterministic mechanics (comparators/helpers, arrays-as-sets, channel `NN-NN` min-first; stable-on-equal).
- Frozen denominators and direct Motor→Throat set.
- Category framework (harmony-first Magic-10), unknown-ID hard-fail; canonical registry report emitted.
- `/internal/version` posture: GET/HEAD 200, no-store, no ETag, conditionals ignored; headers-only proofs captured.
- Evidence Index (human + machine JSONL) updated in the same change.

**Acceptance tokens achieved (subset)**
- TIEBREAK_TOTAL_ORDER_OK, ORDER_STABLE_EQUAL_OK, CHANNEL_ID_FORMAT_OK, ARRAYS_AS_SETS_OK
- CONSTANTS_FROZEN_OK, MOTOR_THROAT_DIRECT_ONLY_OK
- CATEGORY_FRAMEWORK_OK, CATEGORY_CALC_PURE_OK, CONFIG_REPORT_CANON_OK
- LOCALE_TZ_INVAR_OK, LC_ALL_C_OK, TZ_UTC_DEFAULT_OK
- INTVER_200_CTYPE_JSON_UTF8_OK, INTVER_HEAD_PARITY_OK, INTVER_200_NO_ETAG_OK, INTVER_CONDITIONAL_IGNORED_OK
- EVIDENCE_INDEX_MIRROR_OK, CHANGE_AWARE_GATES_ON_OK

2025-10-16 — Repo docs consolidation (SoT + HTTP home)
• SoT clarified: Public body & determinism → “HD Engine — Math & Technical Spec”; Transport/caching acceptance → “Governance & Process (Acceptance)”.
• HTTP home: canonical adapter at adapter/http_reader.py; dev runner at dev/reader_harness/app.py (APP_ENV=dev). server/ is legacy (kept temporarily).
• Removed restatements of A7 tables from repo docs; link to Governance instead.
• Embedded evidence pointers in notes: tests/test_emitter_determinism.py, tests/test_reader_transport.py, tests/cli/*.

2025-10-02 — A7 alignment and contract centralization (v2.0 / v0.1.5)

[Env & Integration] Environment & Integration Plan v2.0

Canonical home for HTTP transport (A7): strong quoted ETag = sha256(final LF-terminated public bytes, pre-compression), Cache-Control: private, max-age=0, must-revalidate, Vary: Authorization, Accept-Encoding.

Conditional GET: CSV If-None-Match, weak tags ignored, strong compare only. 304 returns empty body; validators preserved; Content-Length: 0 or absent; Content-Type optional.

HEAD parity: validators identical to GET 200; no body; Content-Length == len(identity body).

Compression invariance: same ETag for identity, gzip, br.

Writers and errors: no ETag, Cache-Control: no-store.

Non-negotiables summarized: canonical serializer, idempotence preimage, single emitter, SAFE rails, security headers, logging and correlation.


[Reader] docs/server/reader_v1.md v2.0

Dev harness surface reaffirmed and gated to APP_ENV=dev; path policy under fixtures/charts/ with traversal and symlink denial.

Transport section links to Env v2.0; examples and acceptance markers added.

Bytes returned by Reader remain identical to CLI for the same inputs; one trailing LF.


[Contract] docs/contracts/reader_v1_public_bytes.md v1.0 (new)

Single canonical public body example (minified, sorted keys, UTF-8, one trailing LF).

Allowed enums and closed public set for Alpha: categories[0] = {"id":"harmony","band":"Cool|Open|Warm|Glow"}.

Idempotence preimage rule and a worked ETag over the final bytes.

De-duplicates schema examples across repo docs.


[Spec] Glow HD Engine — CLI, API & Vendor Ingest Spec v0.1.5

Front matter bumped; supersession map added: transport → Env v2.0, public body → Contract, Reader surface → reader_v1.md.

§2.1/2.2 tightened (serializer and regexes, including correlation id); §2.4 public categories clarified; §2.5 numeric policy clarified (Reader numeric-free; CLI --score gated).

§3.1 retitled to Idempotence (hash preimage); transport specifics moved to Env v2.0.

§18 acceptance updated to point to Env v2.0 for transport; markers kept prose-only.


[CLI] docs/CLI_commands.md v2.0

Purpose and scope clarified; stdout contract pinned (bands-only by default).

Numeric policy: top-level score_pct only with --score; half-up to 2dp; does not affect any other bytes.

Idempotence preimage coupling and strict sidecar gate restated; exit codes and acceptance evidence names listed.


[Emitters] docs/architecture/emitters.md v2.0

Single-emitter canon: CLI and Reader must import the same public emitter.

Serializer and idempotence rules centralized; AB↔BA and two-run identity required.

Provenance evidence names listed; no commands embedded.


[Alpha Acceptance] docs/alpha_acceptance.md v1.4

A3 and A5 acceptance tightened with evidence paths and PASS marker names.

Notes that A7 transport acceptance lives in Env v2.0; not restated here.


[Governance] Glow Governance & Process Handbook v1.1

Human/AI disclosure and access model restated: one human with agency; AI access via bundles only.

Source-of-truth map added; acceptance delivery policy (one revert-friendly commit with evidence) affirmed.


[Engine Tasks] HD Engine Tasks v10

Tracks updated to align with A7 and current canon.

F2: ETag and 304 discipline spelled out with Do and Accept.

I2: Rate limits clarified (Reader 120/480; Aux 30/120; 429 with Retry-After delta seconds or HTTP-date); evidence expectations listed.

Sources-of-truth pointers added to avoid duplicating transport or public body rules.


[Acceptance crib] docs/acceptance/reader_a7_crib.md (new)

One-page, command-free acceptance checklist names and artifact expectations for A7 transport, suitable for FE and QA rehearsals.



## 2025-10-30 — EPIC-010 (R7) Aux Narrative readiness
- Transport fixes: suppressed posture stays generic with no ETag.
- Vary confirmed on text and suppressed outcomes; canonical/alias routes remain byte-identical.
- CLI harness `hdctl aux-preview` shares the Aux emitter and its stdout + sidecar artifacts are indexed.
- Human and Machine evidence indices stay in parity with a single JSONL mirror and proof_anchor discipline.

---

2025-10-01 — Alpha docs/playbooks refresh (v1.2)

(unchanged from prior; retained here for history)

[A3] CLI Alpha Public Invariant (docs/CLI_commands.md v1.2)

Public stdout pinned to canonical key set and order: ["categories","eligible","idempotence_hash","meta","release_id"] (sorted-keys JSON), one trailing LF, BOM-free, ANSI-free.

Categories rule clarified: single element with only {"id":"harmony","band":"Cool|Open|Warm|Glow"}.

Idempotence preimage rule affirmed (lowercase sha256 over canonical preimage).

Sidecar gate hardened: requires --showmath AND --admin-out AND (--admin OR HD_ADMIN=1); negative gate → exit 2, stdout empty, no file; positive gate → atomic, 0600, LF.

TS-v0 in A3/A5 remains minimal (no admin numerics).

Determinism: AB↔BA parity and two-run identity required.

Minimal artifacts standardized: cli_stdout_AB.json, cli_stdout_BA.json, release_id.txt, IDENTITY_OK.txt, validation.log (sidecar only if gate exercised).

Release identity discipline: scripts/release_id.sh prints a single 64-hex + LF (no args, no extra text).


[A5] Reader v1 Minimal API (docs/server/reader_v1.md v1.2)

Dev harness only: APP_ENV!=dev → 403 with {"error":"forbidden"}\n, no filesystem access.

Path policy: relative a/b resolved under fixtures/charts/; reject absolute paths, traversal, symlinks.

Transport: Content-Type: application/json; charset=utf-8 for success and errors; no ETag/Cache-Control, no 304 (A6 will add).

Public bytes equal CLI bytes for AB and BA; optional two-run identity.

Error bodies: single-line JSON + LF with tokens invalid_path|invalid_json|missing_tz_A|missing_tz_B.

Provenance: record EMITTER_SHA256=<64hex> for engine/emit_public.py.

Minimal artifacts standardized: reader_AB.json, reader_BA.json, headers_AB.txt, headers_BA.txt, validation.log.


[Emitters] Single Emitter Canon (docs/architecture/emitters.md v1.2)

Canonical module engine/emit_public.py required by both CLI and Reader.

Public envelope keys/order and preimage rule pinned; AB↔BA parity required.

Purity rules: no import-time I/O, no network, no file writes; keys-only logs.

Evidence: record EMITTER_SHA256 in A5 validation log.


[Alpha Acceptance] Consolidated Gate (docs/alpha_acceptance.md v1.2)

Aggregates A3/A5 invariants, minimal artifacts, and minimal validation markers.

Governance restated: single revert-friendly commit to main with evidence under artifacts/cards/<CARD>/; no PRs for final approval.

SAFE rails: acceptance runs with SAFE_MODE=1; network only if both SAFE_MODE=0 and ALLOW_NETWORK=1 are set.



---

Operator note
Repo docs are implementation playbooks. Canonical project documents (Environment & Integration Plan, Governance/Process, Engine Math/TS-v0, Spec) carry the authoritative rules and links.


## 2025-10-23 — HDE-EPIC004 Closed
### Added
- HTTP Transport Evidence goldens for Reader v1 (200, 304-after-200, HEAD, error & method posture, identity↔gzip invariance).
- Architecture snapshot `_arch/EPIC-004_<ts>/{homes.json,tree.txt}` proving single HTTP home.
### Changed
- Reader consolidated to **adapter/http_reader.py** as the only HTTP home.
- All public JSON now emitted via **engine/presenter/emitter.py** calling **engine/serializer/canon.py:sercanon**.
- Canonical start command pinned in docs: `python -m adapter.http_reader`.
### Removed/Deprecated
- “A7” wording in docs replaced by **HTTP Transport Evidence**.
