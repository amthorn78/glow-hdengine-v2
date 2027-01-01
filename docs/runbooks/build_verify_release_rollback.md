# Build, verify, release and rollback

Operator runbook for the HD Engine release flow: build once, promote by digest, roll back by digest (HDE Governance §5.2; HDE Build Checklist — Coagulation, HDE-COAG003.10 and HDE-COAG003.1). It names only commands that exist in this repository. A platform step that is not a repository command is stated with the recorded platform fact it rests on and that fact's evidence path; where no fact is recorded, the step is marked **unknown here** and belongs to the Ops Task Record of the authorized deployment.

A deployment, a promotion, a rollback, a drill and a smoke run each run only under a separately approved Ops Task Record, executed by the operator that record names. Production changes only by promotion of a verified image digest inside such a record.

In this runbook, WU-OPS-01 and WU-OPS-02 without a change name are HDE-EPIC044's Ops units. HDE-CRD-0005's units, which have the same numbers, are always written with the change name.

## Before you start

Run every repository command from the repository root, under closed rails, after installing what CI installs:

```bash
export LC_ALL=C LANG=C TZ=UTC SAFE_MODE=1 ALLOW_NETWORK=0
python -m pip install --require-hashes --only-binary=:all: -r requirements.lock
python -m pip install 'setuptools>=68' wheel -r requirements-dev.txt -e .
python -m pytest --version
```

Never hard-code a `release_id`, version or build commit into a command: read them from the tools below and from the image's release metadata record. Never put a secret, token or connection string on a command line or into a file. The database is reached only through the single configured database URL, `DATABASE_URL`.

## Identity of a release

`release_id` is the SHA-256 of the canonical bytes of `catalog/manifest.json`, derived inside the artifact at runtime. Validate the manifest and its declared inputs:

```bash
python scripts/release_id_recompute.py --check-manifest-only
python ci/checks/check_release_identity.sh
```

`ci/checks/check_release_identity.sh` is a Python file: run it with `python`, not `bash`.

A new manifest is cut only in a pull request, after the admission constants in `engine/config/registry_loader.py` name the new release, and only with the cutter, on a clean committed tree whose `HEAD` it records as `build_commit`. "Cut a release and refresh its evidence" below holds the commands.

Operators select and roll back by the image digest, then verify `release_id` inside that image (HDE Governance §5.2.1). Selecting by `release_id` alone is insufficient: two images built from different commits with the same manifest report the same `release_id`, and only the digest tells them apart. When the candidate and the last-known-good carry the same `release_id`, the smoke's H-12 passes on either image and cannot show which one runs. H-13, the digest check, decides, so give it the release metadata record of the image you meant to deploy.

### Cut a release and refresh its evidence

One pull request holds the whole cut. Use a clone with the full Git history, because step 4 reads old commits; `git fetch --unshallow` completes a shallow one. Run everything under closed rails and in this order. Closed rails do not set `APP_ENV`, and three commands refuse to run without it, so their lines set it. Nothing here deploys.

1. **Name the release.** Set `ADMITTED_RELEASE_VERSION` and `ADMITTED_RELEASE_BUILT_AT_UTC` in `engine/config/registry_loader.py`, and `ADMITTED_RELEASE_ROSTER` when the membership changes. The build time lies in the past, because the updater refuses a future one, and its seconds are not `00`, because one test of the index subtracts a second as text. If the narrative copy changes, first follow `README.md`, "Narrative copy: standard, source and evidence (HDE-CRD-0005)". Commit.
2. **Cut** on that commit, check the cut, then commit. `--check` needs no git:

   ```bash
   python scripts/cut_release_manifest.py --version <version> --built-at-utc <UTC timestamp> --roster-from-admission
   python scripts/cut_release_manifest.py --version <version> --built-at-utc <UTC timestamp> --roster-from-admission --check
   python scripts/release_id_recompute.py --check-manifest-only
   ```

3. **Refresh what the release identity reaches.** The narrative evidence comes before the updater, and the refresh of the two recorded values after the AB/BA generator. Then commit:

   ```bash
   python tools/errors/generate_error_artifacts.py
   python tools/evidence/run_canonical_json_gate.py
   python tools/evidence/generate_narrative_registry_diff.py --write-current-evidence
   python tools/evidence/generate_architecture_snapshot.py
   python tools/evidence/update_evidence_index.py
   python tools/config/generate_config_artifacts.py --publish-family
   HDE_WRITE_A7_PROOFS=1 python tools/evidence/generate_a7_transport_proofs.py
   python tools/evidence/generate_determinism_gate_proofs.py
   python tools/evidence/generate_open_rails_abba_proof.py
   python scripts/refresh_cut_identities.py
   python tools/evidence/generate_conjunction_writer_evidence.py
   python tools/evidence/generate_engine_core_evidence.py
   python tools/evidence/generate_hde_epic042_tuning_identity_hash.py
   python tools/evidence/generate_architecture_snapshot.py
   python tools/evidence/update_evidence_index.py
   ```

4. **Write the five release records**, one after another. Run the proof family record alone: one of its tests compares `git status` before and after. Then commit:

   ```bash
   python tools/evidence/generate_hde_epic042_v2_contract_evidence.py --actor <who runs it>
   python tools/evidence/generate_hde_epic043_v2_bundle_evidence.py --actor <who runs it>
   APP_ENV=dev python tools/evidence/generate_hde_epic043_v2_integration_evidence.py --actor <who runs it>
   APP_ENV=dev python tools/evidence/generate_hde_epic043_v2_proof_family_record.py --actor <who runs it>
   python tools/evidence/generate_hde_epic043_ferm009_observation_report.py --actor <who runs it>
   python tools/evidence/update_evidence_index.py
   ```

5. **Write the bench expectations, index, snapshot.** Then commit:

   ```bash
   APP_ENV=dev python -m tools.bench expected --write
   python tools/evidence/update_evidence_index.py
   python tools/evidence/generate_evidence_index_snapshot.py
   ```

   On that commit run the checks of "Verify: evidence" below, then of "Release identity closure and indexing" the attestation, which refuses uncommitted files, and the read-only checks of its second step, and the full tests. Leave out that second step's two writers: this step has just run them, and a repeat only gives the snapshot a new time.

   `tools/bench/expected_results.json` is part of the release check. After a cut rewrote it, both hosted controls of that check are due again (`README.md`, "Release check before staging (HDE-CRD-0006 S21)").

**What `scripts/refresh_cut_identities.py` does.** It measures again and then writes two values: the release named in `tools/score_distribution/reference_baseline_v1.json`, and `FROZEN_OPEN_ABBA_SHA256` in `tools/evidence/generate_open_rails_abba_proof.py`. It takes about a minute and a half. Without a new release it writes nothing and says `CURRENT`. A second run after an interruption finishes the first.

**Read the difference of `audit/gates/determinism/open_rails_abba.json` in the review of the cut.** With a new release the command accepts that record when its own checks pass. It does not compare it with the earlier one, where only values that follow from the release should differ.

| It refuses, and writes nothing | What to do |
| :- | :- |
| `DISTRIBUTION_CHANGED`, `CONFIGURATION_CHANGED`, `SCORE_DISTRIBUTION_CORPUS_INVALID` | The release scores differently, or other inputs were used. That needs its own review and a new baseline, never this command |
| `PROOF_CHANGED_WITHOUT_A_NEW_RELEASE` | The AB/BA proof changed, but the release did not. Find out why |
| `DRIFT:` with the record's path | Run the AB/BA generator first |
| `OPEN_RAILS_ABBA_PREDICATES_FAILED` | The AB/BA proof itself fails. Find out why |
| `RELEASE_VERSION_MISMATCH`, `RELEASE_TIMESTAMP_MISMATCH` | The manifest and the admission constants name different releases |
| `PIN_NOT_FOUND`, `SOURCE_NAMES_NO_RELEASE`, `SCORE_DISTRIBUTION_BASELINE_INVALID` | One of the two files has another form. Restore it from Git |
| Exit 3 | The manifest does not hold the complete roster, so no release is admitted |

**Fixed on purpose.** People change these under review, and no command does: the admission constants and the roster, the configuration, the fixtures, the thresholds, the corpus, the expected content and all historical records.

## Build once: the image and its release metadata record

`.github/workflows/image-build.yml` builds one image per commit from `ci/image/Containerfile` and `requirements.lock`. It verifies that image (the release pre-flight, the start, runtime and install checks, the SIGTERM proof and the bytecode check) and writes its release metadata record with `tools/ci/release_image.py`. On a push to `main` it publishes exactly that image to ghcr.io/amthorn78/glow-hdengine-v2 and uploads the record as the workflow artifact `release-metadata-<source commit>`, file `release_metadata.json`.

* The record has five fields: the image reference with its digest, the source commit, the packaged manifest's SHA-256, `release_id`, and the lock's SHA-256.
* Nothing rebuilds an image for staging, promotion or rollback. The image a step selects is the published image, by digest.
* **Bytecode.** The build writes Python's compiled form, bytecode, for all code the image's processes load, because the service user cannot save it. An image without it starts and answers normally, but every new process compiles its source again. So `tools/ci/image_bytecode.py` checks it inside the image before publication, and a refusal stops the job. `README.md`, "Bytecode in the runtime image (HDE-CRD-0006 WU-PR-11)", says what to do then.
* **Never promote** the first two measured images of release `2.0.4` on CPython `3.14.11`. Neither was admitted (`audit/ops/hde-crd-0006/wu-ops-03/`).
  * `sha256:043707fbfa4ce5fa985f78be42a03d45115f3bdaa1fd45b760faf1e7b815b2c6` has no bytecode of its own code and missed seven cold-start limits.
  * `sha256:b99f4555110cadf9de014d69fae5c1c6432d4a9fd5fcd7117be2df9c007affb7` missed one check: the cold-start p99 of the engine core differed too much between its own two runs.
  * Later images of this release have the same `release_id`. Only the digest tells them apart.
* The record artifact expires after 90 days. Store the record of every image you verify, promote or keep as last-known-good as Ops evidence before it expires.
* **Retention.** A promotion does not begin unless the candidate and the last-known-good images are retained and addressable (HDE Governance §5.2.4). An anonymous read of an image manifest by digest succeeded for the image WU-OPS-01 deployed (P-2 in `audit/ops/hde-epic044/wu-ops-01/platform-facts.json`). The registry's own retention settings for the package are **unknown here**.

## Verify: evidence

Each check is read-only and is owned by one generator. All of them exit 0 on a coherent tree.

```bash
python tools/evidence/generate_a7_transport_proofs.py --check
python tools/evidence/generate_determinism_gate_proofs.py --check
python tools/evidence/generate_db_runtime_posture.py --check
python tools/evidence/generate_bodygraph_policy_proofs.py --check
```

* A7 transport (local, at the release candidate): `tools/evidence/generate_a7_transport_proofs.py`.
* Determinism and parity (Reader-to-CLI parity, AB-to-BA, two-run identity): `tools/evidence/generate_determinism_gate_proofs.py`.
* DB posture (offline, from the tracked DDL): `tools/evidence/generate_db_runtime_posture.py`.
* BodyGraph invariance (source invariance): `tools/evidence/generate_bodygraph_policy_proofs.py`.

A failing check is repaired in a pull request by its owning generator in write mode, under that evidence work's own authorization. Never edit a generated artifact by hand.

## Release identity closure and indexing

1. **Attestation**, with the bundle outside the repository (the identity closure):

   ```bash
   python tools/evidence/build_release_attestation.py --output <empty directory outside the repository> --require-clean
   python tools/evidence/build_release_attestation.py --verify <same directory> --require-clean
   ```

2. **Human Evidence Index, hash sentinel and Machine Mirror**, updated in the same pull request as the evidence they index, by the updater only. Then the index snapshot, last, because it binds their digests. CI refuses a stale one:

   ```bash
   python tools/evidence/update_evidence_index.py
   python tools/evidence/generate_evidence_index_snapshot.py
   python tools/evidence/update_evidence_index.py --check
   python tools/evidence/generate_evidence_index_snapshot.py --check
   python tools/evidence/orientation_demo.py --check
   ci/checks/check_mirror_schema.sh
   ```

   Never edit `docs/evidence/INDEX.json`, `artifacts/evidence_index.jsonl`, their sentinels or any path proof by hand.

3. **Cutover guard**, before the deploy of a release that changes the active Magic10 configuration. Run it from the root of a checkout, over a clean checkout of the release candidate and the prior release's commit: the source commit in the release metadata record of the image production runs.

   ```bash
   LC_ALL=C LANG=C TZ=UTC SAFE_MODE=1 ALLOW_NETWORK=0 PYTHONDONTWRITEBYTECODE=1 python scripts/m10_cutover_guard.py --candidate <candidate checkout root> --prior <prior release commit>
   ```

   | Exit | Meaning |
   | :- | :- |
   | 0 | all four proofs passed: one active configuration; no reachable v1 configuration or legacy fallback; a new release identity that binds every new member; a compatible complete prior release |
   | 1 | a proof failed; the JSON report on stdout names each failing proof and its refusal codes |
   | 2 | usage error |
   | 3 | a precondition refused (`M10_CUTOVER_GUARD_REFUSED:<token>` on stderr): closed rails are not set, the candidate is not the root of a clean git checkout, or the prior commit does not resolve in it |
   | 4 | the candidate checkout changed during the run |
   | 5 | the guard stopped on an internal error |

   Any exit other than 0 stops the deployment. At the cutover the guard runs over the frozen candidate as the Ops Task Record's preflight, and the record captures its stdout report.

## Run the release check before staging (HDE-CRD-0006 S21)

No release may rely on this check until the unchanged control passes and the authorized slower control fails only on speed for the implementation on `main`. WU-OPS-06 verifies the deployed digest and both publications, then runs one check per finished change before staging. Follow the [release check instructions](../../README.md#release-check-before-staging-hde-crd-0006-s21) for the two required full digest references, dispatch, 90-day retention, independent bindings and offline commands.

Require `release PASS` on installed packages, failure codes, limits and speed for the exact candidate. There is no absolute start budget. Isolated slow calls or starts and typical 5–10% slowdowns are reported without a relative stop. Absolute warm limits and invocation timeouts remain. Preserve every attempt, the seven primary files, logs and supporting records. Only an established external interruption permits a complete new attempt. A failed candidate requires repair and a new publication. Verify the merged evidence, timestamps, A7, proofs and indexes. A `PASS` authorizes nothing. Keep the separate QA and promotion decisions and confirm the last-known-good digest remains available for rollback.

## Verify the candidate in staging, by digest

The staging environment `staging` runs the HD Engine service glow-hdengine-v2-staging from an image pinned by digest, with no repository connection and no build, pre-deploy or start command, its own PostgreSQL database, `APP_ENV=prod` and closed rails. It has no public domain and no TCP proxy. Evidence: `audit/ops/hde-epic044/wu-ops-01/staging-posture.json` and `audit/ops/hde-epic044/wu-ops-01/staging-identity.json`.

1. **Set and read back the healthcheck, before every activation.** Before each deployment of an image to the staging service, set the healthcheck path `/readyz`, a healthcheck timeout and a draining time on the service, then read the three settings back and record them in the Ops record. The service's settings hold them as `healthcheckPath`, `healthcheckTimeout` and `drainingSeconds`; all three were `null` at WU-OPS-02's first staging activation, which therefore ran with no healthcheck (`settings` in `audit/ops/hde-epic044/wu-ops-02/v1/deployment.json`). The service answers `/readyz` with 200 only when it is ready, and with 503 when a readiness prerequisite is false or the worker is stopping (`adapter/probes.py`; `artifacts/ops/probes/readyz_not_ready_503.headers.txt`); a process the environment guard refuses at start does not serve.
   * **Recorded by WU-OPS-02:** the source and the three settings were staged together in one staged change of the environment, reviewed, then committed, and the settings were read back after the deployment (`audit/ops/hde-epic044/wu-ops-02/attempt-2/actions.log`; `activation.live_readback` in `audit/ops/hde-epic044/wu-ops-02/attempt-3/retry-1/v3/deployment.json`). The values WU-OPS-02 set were a 300 s healthcheck timeout and 30 s draining (`settings` in the same record); the values for a later activation remain the Ops Task Record's. The health report's form is in step 2.
2. **Deploy the candidate digest to staging.** For a promotion, first confirm that the candidate's A7 report exists and that the Ops Task Record names it and the last-known-good image's own report (step 6). Without the candidate's report, the promotion does not start. Set the staging service's source to the candidate image by digest, with no repository and no start command, and deploy. Recorded fact: WU-OPS-01 connected the service's source to its image digest verbatim, with repository and branch unset and no build, pre-deploy or start command, and committed the staged change; the deployment succeeded with a running instance (`audit/ops/hde-epic044/wu-ops-01/actions.log`; P-1 in `audit/ops/hde-epic044/wu-ops-01/platform-facts.json`). The operator invocation for a later deployment is the Ops Task Record's.
   * **The activation is verified only once the platform reports the deployment healthy through `/readyz`.** No later step runs before that. The observed form: the platform wrote "Starting Healthcheck" and then "[1/1] Healthcheck succeeded!" on the deployment's build log stream, and nothing on the deploy stream, at every production activation WU-OPS-02 ran (`activation.healthcheck_logs` in `audit/ops/hde-epic044/wu-ops-02/attempt-3/retry-1/v2/deployment.json` to `audit/ops/hde-epic044/wu-ops-02/attempt-3/retry-1/v6/deployment.json`). A SUCCESS deployment with a RUNNING instance is not that report: WU-OPS-02's first staging deployment, with no healthcheck path, read SUCCESS with a RUNNING replica and then CRASHED (`deployment_status`, `replica_status` and `final_platform_status` in `audit/ops/hde-epic044/wu-ops-02/v1/deployment.json`).
   * **Reading the platform's lines.** Recorded by HDE-CRD-0005 WU-OPS-02: the Railway connector's `railql-query` reads them. Find the health lines by the deployment's `snapshotId`, not its ID: `build_logs{snapshot=<snapshotId> message:~healthcheck}`. Find the request lines by the deployment ID: `logs{deployment=<deployment ID> @route=*}`. Request lines are `info` since release 2.0.2, refused requests included, so find refusals by `status`; in production, `outcome` is on every line but those of the six refusal routes named in `adapter/logging_filter.py`. The queries are in §5.6 of the HDE-CRD-0005 WU-OPS-02 Ops task v1.0 in amthorn78/glow-docs; their recorded results are in `audit/ops/hde-crd-0005/wu-ops-02/p1/activation.json` and `audit/ops/hde-crd-0005/wu-ops-02/p1/request-lines.json`.
   * **`/readyz` is also requested after the activation.** Observed on 2026-12-22, after release 2.0.2's promotion: `/readyz` is requested every 30 seconds on both services, from about 50 seconds after each deployment became healthy. The likely source is Railway's continuous health check; that is not proven, and whether someone switched it on is not recorded. Railway documents that a replica that keeps failing that check is restarted under the service's restart policy, so a replica that stays not ready may be restarted while it serves (observation O-1 of the HDE-CRD-0005 WU-OPS-02 Ops task receipt in amthorn78/glow-docs).
   * A start the environment guard refuses is named in the deployment's logs, keys only: the refused names and the exception class, as WU-OPS-02 read them (`startup_refusal` in the same record). The activation is then not verified, and the Ops Task Record's stop rule applies.
3. **Read the deployment's digest.** Read Railway's deployment metadata `meta.imageDigest` on the SUCCESS deployment with a RUNNING instance, as WU-OPS-01 read it (`digest_source` in `audit/ops/hde-epic044/wu-ops-01/staging-identity.json`), and record it in the Ops record. The Railway connector no longer lists that field; HDE-CRD-0005 WU-OPS-02 read it with the Railway CLI, `railway status --json` for the project and environment. The connector fact is in §3, and the command in §5.1, of the HDE-CRD-0005 WU-OPS-02 Ops task v1.0 in amthorn78/glow-docs; the digest it returned is `image_digest` in `audit/ops/hde-crd-0005/wu-ops-02/s1/activation.json`.
4. **Capture the serving process's environment names, keys only.** Capture the names in the environment of the running service process, never a value, and compare them with the key table's runtime keys (`runtime_keys`) and platform keys (`platform_keys`) in `config/env_key_table_v1.json`; record the names and the comparison in the Ops record. Capture from the serving process, not from an SSH session, whose environment is not the start-up environment: WU-OPS-01's capture, Python's `os.environ` inside the deployment over Railway SSH, does not hold `container` (`method` and `names` in `audit/ops/hde-epic044/wu-ops-01/runtime-keys.json`), which the started process held (`startup_refusal` in `audit/ops/hde-epic044/wu-ops-02/v1/deployment.json`).
   * **Recorded by WU-OPS-02:** a names-only helper that the Ops Task Record supplied was placed in a private directory inside the deployment and run over Railway SSH against the serving master and workers; it compared the names with the key table and recorded no value. It passed at every point (`audit/ops/hde-epic044/wu-ops-02/attempt-3/retry-1/v3/env-names.json` for staging; `audit/ops/hde-epic044/wu-ops-02/attempt-3/retry-1/v2/env-names.json`, `audit/ops/hde-epic044/wu-ops-02/attempt-3/retry-1/v4/env-names.json`, `audit/ops/hde-epic044/wu-ops-02/attempt-3/retry-1/v5/env-names.json` and `audit/ops/hde-epic044/wu-ops-02/attempt-3/retry-1/v6/env-names.json` for production). The deployment's logs of a refused start remain the other recorded read, keys only.
   * **In production, capture under the serving process's identity.** Run the helper, and read its output back, with the recorded prefix `/usr/bin/setpriv --reuid=10001 --regid=10001 --clear-groups --no-new-privs`, from a fresh private directory that identity owns. Production's SSH root lacks `CAP_SYS_PTRACE`, and the serving processes' environment files are mode 0400 and owned by that identity, so a capture as root fails with a permission error (`audit/ops/hde-epic044/wu-ops-02/attempt-3/retry-1/moon-production-identity.json`; `serving_identity` in `audit/ops/hde-epic044/wu-ops-02/attempt-3/retry-1/v2/deployment.json`; the commands verbatim in `audit/ops/hde-epic044/wu-ops-02/attempt-3/retry-1/actions.log`). Staging ran without the prefix.
5. **Run the smoke with the candidate's record and that digest.** The route the recorded facts support is inside the deployment: over Railway SSH attached to the instance, against loopback. WU-OPS-01 read `/internal/version` there on port 8080 (`audit/ops/hde-epic044/wu-ops-01/actions.log`). The image holds this repository's tracked tree in its working directory `/app` and the runtime interpreter `/opt/venv/bin/python`:

   ```bash
   cd /app && LC_ALL=C LANG=C TZ=UTC /opt/venv/bin/python scripts/ops/post_deploy_smoke.py --base-url http://127.0.0.1:<PORT> --evidence-dir <new directory on a writable path> --ops-task-ref <Ops Task Record ID> --target-app-env prod --release-metadata <release_metadata.json of the candidate> --deployed-digest <digest read in step 3>
   ```

   * **Recorded by WU-OPS-02:** the evidence directory was a fresh private directory under `/tmp` (the runtime user cannot write under `/app`); each file was placed by piping it on the SSH session's standard input into the file and reading its SHA-256 back (`audit/ops/hde-epic044/wu-ops-02/attempt-3/actions.log`); each capture came back on the SSH session's standard output and was verified by hash (`audit/ops/hde-epic044/wu-ops-02/attempt-3/retry-1/actions.log`), in the form the Ops Task Record v1.4 states, a tar archive encoded with `base64`.
   * Which `DATABASE_URL` the DB spot-check uses is the Ops Task Record's. Inside the deployment the session's environment holds the service's own `DATABASE_URL`, the runtime role's (`audit/ops/hde-epic044/wu-ops-01/runtime-keys.json`), not a read-only URL. WU-OPS-02 used it, after checking read-only that the service's search path is `hde, public` (step 5 of "Promote to production").
   * Any other route is an address the Ops Task Record establishes; establishing one is a platform setting.
6. **A3, A4 and A7 on staging** (HDE Governance §5.2.2 step 3). The smoke performs no A3, A4 or A7 success check. A3 and A4 need stored identities in the environment's database, and both pass on staging and on production (HDE Governance §5.2.5). A7 follows the standing rule below. This runbook claims no A3, A4 or A7 result.
   * **The A7 rule** (HDE Build Notes, "A7 at promotion and rollback, standing rule"). It is judged for each environment, and it applies where the environment serves no route that the Endpoint Catalog, `docs/ENDPOINTS_CATALOG.json`, marks A7-eligible. The only such route is `GET` and `HEAD` `/reader`, and staging and production both refuse it. A7 then passes for an environment only when both parts hold for the image digest deployed there:
     * **The image proof, before the promotion starts.** A governed report of a controlled run of that exact image, selected by digest, records A7 as passed on the eligible route and names the digest. Today it is the release bench report (`.github/workflows/release-bench.yml`): `transport.checks.a7_capture` is `PASS`, and `provenance.code_under_test.image` names the digest. Only the report's A7 result counts here. Verify the release decision separately under the release check above.
     * **The deployed refusal, after the activation.** That environment records that the route is refused with its governed error, and that the running deployment's digest is the same digest. Today these are the smoke's H-07 and H-13.
   * **If a part is missing, fails or names another digest,** A7 is not established for that environment, and no other evidence replaces it. Without the image proof, the promotion does not start. If staging's part is missing or fails, production is not promoted. Production's part is step 7 of "Promote to production, by digest"; a rollback's is under "Rollback".
   * The Ops Task Record names the report and each environment's capture.
   * An environment that serves an A7-eligible route proves A7 on that route instead, as HDE Governance §5.2 states. The rule opens no route.
   * **A4 covers failures too.** For the same failure, `hdctl showcompat` and the web service give the same code (HDE CLI/API/Vendor Ref §4.1.4). Two proofs are needed:
     * **On the image, before the promotion starts,** nine failure cases pass inside the candidate image, selected by digest, with its network disabled. The Ops Task Record keeps the printed record:

       ```bash
       python -m tools.errors.failure_code_proof run --image <candidate image by digest>
       ```

     * **On the deployment, after each activation and each rollback,** one case is read, in both person orders: a valid person ID that is not stored, beside an existing synthetic one. `POST /api/reader?v=1` answers 404 `ERR_M10_PERSON_UNRESOLVED`, and `showcompat --source db` exits 1 with that code. Cause no other failure on a deployment.
   * **A rehearsal uses a representative launch environment, not an empty one.** A rehearsal outside the deployment of a step that starts the service's factory, such as an A3 and A4 helper an Ops Task Record supplies, runs under closed rails in an environment that holds the names the serving process holds: the names step 4 captured, or, before a capture exists, the runtime and platform names the key table admits, `container` among them. Every value is a recorded non-secret pin or a placeholder, never a secret. `tests/adapter/test_env_allow_list.py` builds such an environment for its probe (2b). An empty environment, such as one `env -i` starts, removes every platform-supplied name, so it cannot show a start-up refusal.
7. A promotion requires the smoke's exit 0 (`PASS`). Exit 7 (`INCOMPLETE`) is not a pass.

## Promote to production, by digest

1. **Preconditions.** The candidate passed staging by this exact digest, staging's part of the A7 rule included (step 6 of "Verify the candidate in staging, by digest"). Independent QA passed on this exact image digest in staging, and the Ops Task Record names the QA Report. Three cases need no QA pass: a rollback to the last-known-good image; a promotion before QA that the Product Owner directed for one named change in a recorded decision; and a change approved earlier that keeps the order of its own Plan. If the QA pass is missing and none of these holds, do not begin (HDE Build Notes 2.19). The candidate's A7 report exists, and the Ops Task Record names it. The Ops Task Record also names the last-known-good image's own A7 report, so that a rollback does not wait for it. The candidate and the last-known-good images are retained and addressable, and their records are stored as Ops evidence. If the last-known-good is not retained and addressable, do not begin (HDE Governance §5.2.4).
2. **The current production posture**, recorded by HDE-CRD-0006 WU-OPS-02 on 2026-12-26 (`audit/ops/hde-crd-0006/wu-ops-02/production-after.json`): the active deployment, `5f254721-9b44-4cb3-bc98-6c5f05e76b88`, runs release 2.0.4's first image by digest since 08:43:22 UTC, sha256:18d0b6919bb83ef252556423a2ec8cd4be9ec346b30d97b69132eb4d329fae6c, built from commit `4910c433b0be34b3a4396623c5241a6e31d19680`, with CPython 3.12.16, Flask 2.3.3 and Gunicorn 23.0.0, from an image source with no repository binding; the healthcheck path is `/readyz` with a 300 s timeout and 30 s draining; no start-command override is set. Staging runs the same image with the same settings since 08:41:21 UTC on that day, deployment `8730044e-bc1d-4bb9-9b7b-31b4881d4dd9` (`audit/ops/hde-crd-0006/wu-ops-02/staging-after.json`). **The last-known-good image, two cases.** To undo this state: release 2.0.2's, sha256:0b69072c85c086a96ab2fea9978f77e48ffeab5711c0c5e0607ab5989491f4d7. At the next promotion: the image that runs now, named first in this step. Automatic deploys were read as off (`NO_REPO`) on 2026-12-14, after HDE-EPIC044's promotion (`snapshot.facts.autoDeploy` in `audit/ops/hde-epic044/wu-ops-02/attempt-3/retry-1/production-after.json`); the 2026-12-26 record holds no such reading and shows that no repository is connected. Before WU-OPS-02 the posture WU-OPS-01 recorded held: automatic deploys from `main` disabled, the repository binding to `main` preserved, a start-command override set, and the active deployment built from the repository (`audit/ops/hde-epic044/wu-ops-01/production-after.json`). `main` carries the same release 2.0.4 and the same `release_id` in later images, with CPython 3.14.11 and Flask 3.1.3. None of them has been promoted, and only the digest tells them from the image that runs. A merge to `main` publishes an image and deploys nothing, so a release on `main` is not a release in production.
3. **Promote.** Set the production service's source to the candidate image by digest, with no repository connection and no start command, so the image's own start definition runs, and deploy. The platform settings the runtime needs, the healthcheck path and the draining time, are the Ops Task Record's. The healthcheck applies to every activation, each promotion and each rollback redeploy, as staging step 1 states it for staging. The recorded invocation (WU-OPS-02): stage, in the production environment by its id, the source switch to the image by digest and the three healthcheck settings, with the start command emptied (`audit/ops/hde-epic044/wu-ops-02/attempt-2/actions.log`); review the staged change before committing it: the first switch from a repository listed seven records, among them the removal of the previous repository and branch (`source.repo`, `source.branch`), and every record was checked (`activation.staged_review` in `audit/ops/hde-epic044/wu-ops-02/attempt-3/v2/deployment.json`); commit (`audit/ops/hde-epic044/wu-ops-02/attempt-3/actions.log`); then wait for the health report (staging step 2). A later promotion stages one record, `source.image` (`audit/ops/hde-epic044/wu-ops-02/attempt-3/retry-1/actions.log`; `audit/ops/hde-crd-0005/wu-ops-02/p1/review.json`). The procedure that ran is the WU-OPS-02 Ops Task Record v1.4 in amthorn78/glow-docs.
4. **The first promotion** ran on 2026-12-14, of the replacement baseline ghcr.io/amthorn78/glow-hdengine-v2@sha256:d64bdd8dbf9850128f2a3db35cbf27964cdc5aab7ab5422c803b440adbe490ad (deployment `4f5c1e64…`), followed by the promotion drill and the exact-artifact rollback drill, and production ended on HDE-EPIC044's final candidate (`audit/ops/hde-epic044/wu-ops-02/attempt-3/retry-1/`). Production has had a digest-addressed last-known-good since then, so the platform's own rollback is a fallback only for a service that has none (see "Rollback").
   * **Release 2.0.2** was promoted on 2026-12-22 by HDE-CRD-0005 WU-OPS-02, to staging and then to production, as sha256:0b69072c85c086a96ab2fea9978f77e48ffeab5711c0c5e0607ab5989491f4d7 (production deployment `f7e45456…`), and ran until 2026-12-26. In each environment the full check set passed on release 2.0.1 first, one record was staged, and the activation was health-gated and verified on the first attempt; nothing was rolled back (`audit/ops/hde-crd-0005/wu-ops-02/result.json`; the staged record, `audit/ops/hde-crd-0005/wu-ops-02/s1/review.json` and `audit/ops/hde-crd-0005/wu-ops-02/p1/review.json`). The cutover guard was not run, because the active Magic10 configuration did not change (§3 of the HDE-CRD-0005 WU-OPS-02 Ops task v1.0 in amthorn78/glow-docs). It was the last-known-good for the promotion of 2026-12-26, and it stays the image to go back to until the next promotion starts (step 2). The image it replaced, release 2.0.1's sha256:d59b5906ab2b1d50a4484f37ee8c37c9f3b5f5bb4de2897c5e213eb6aba3188e, resolved in the registry by digest before the promotion (`audit/ops/hde-crd-0005/wu-ops-02/preflight.json`; `audit/ops/hde-crd-0005/wu-ops-02/release-metadata-last-known-good.json`).
   * **A7 for that promotion** was recorded as two halves for the same digest: the release bench report's A7 capture on the image (`artifacts/bench/bench_report_d1eebe6d77e70588161a3a95082d246665614ef4c7cd2715264ddcf879417400.json`), and the smoke's refusal capture in each environment (`a7` in `audit/ops/hde-crd-0005/wu-ops-02/s1/attempt-1/verify.json` and `audit/ops/hde-crd-0005/wu-ops-02/p1/attempt-1/verify.json`). No deployed service answered an A7 success request. The Product Owner's decision for it covered that promotion only. Later promotions follow the standing A7 rule (step 6 of "Verify the candidate in staging, by digest").
   * **Release 2.0.4** is the release on `main`. Its first image was promoted on 2026-12-26 by HDE-CRD-0006 WU-OPS-02, to staging and then to production, as sha256:18d0b6919bb83ef252556423a2ec8cd4be9ec346b30d97b69132eb4d329fae6c. In each environment the full check set ran on release 2.0.2 first and passed but for its one known difference in failure codes ("A4 after going back to release 2.0.2" under "Rollback"), one record was staged, and the activation was health-gated and verified on the first attempt; nothing was rolled back (`audit/ops/hde-crd-0006/wu-ops-02/result.json`; the staged record, `audit/ops/hde-crd-0006/wu-ops-02/s1/review.json` and `audit/ops/hde-crd-0006/wu-ops-02/p1/review.json`). This image is the last-known-good for the next promotion, not for undoing today's state (step 2). Each new candidate needs its own release check including both failure-code proofs and the image A7 report. The deployed half of A7 remains separate. Release 2.0.3 was cut before it and will never be promoted (HDE-CRD-0006).
5. **Verify.** Read the active deployment's ID and its `meta.imageDigest` (staging step 3), then run the smoke with the promoted image's record and that digest. The route is the Ops Task Record's choice. WU-OPS-02 ran it inside the deployment, as for staging: over Railway SSH against loopback, with the service's own `DATABASE_URL`, after checking read-only that the service's search path is `hde, public` (`gates.production_probes` in `audit/ops/hde-epic044/wu-ops-02/attempt-3/preflight.json`), plus public https reads of `/readyz` and `/internal/version` (`public_reads` in `audit/ops/hde-epic044/wu-ops-02/attempt-3/retry-1/v6/deployment.json`). The smoke's DB spot-check (H-08) needs that search path. The other route is the base URL over https from an operator checkout, as the HDE-EPIC043 deployment ran it (`audit/ops/hde-epic043/wu-ops-01/smoke/provenance_note.md`): set `SAFE_MODE` and `ALLOW_NETWORK` (each `0` or `1`), and set `DATABASE_URL` to the read-only database URL the Ops Task Record supplies; never echo it.

   ```bash
   LC_ALL=C LANG=C TZ=UTC python scripts/ops/post_deploy_smoke.py --base-url <base URL> --evidence-dir <evidence directory the Ops Task Record assigns> --ops-task-ref <Ops Task Record ID> --target-app-env prod --release-metadata <release_metadata.json of the promoted image> --deployed-digest <digest the platform reports>
   ```

6. **Record the deployment record** (HDE Governance §5.2.2 step 6) as separate fields: the active artifact identity (the image reference with its digest, and the platform deployment ID) and the `release_id` the service serves. The Ops evidence holds the deployment record.
7. **Conclude A7, then accept.** Production's part of the A7 rule is this activation's own H-07 and H-13, for the digest the candidate's A7 report names (step 6 of "Verify the candidate in staging, by digest"). If it is missing or fails, the promotion is not accepted, and the last-known-good is restored (HDE Governance §5.2.5; "Rollback" below). A3 and A4 pass on production as well as on staging. Once the promotion is accepted, the promoted image is the last-known-good for the next promotion.
8. **Name the new record for the check of known flaws.** In the pull request of the Ops evidence, point the environment's entry in `tools/ci/served_releases.json` to its new `serving-last.json` and release metadata record. Staging and production each have an entry. The change runs the check's own tests in CI, which refuse a record that doesn't fit.

### The post-deploy smoke

`scripts/ops/post_deploy_smoke.py` runs eleven fixed read-only requests against the service and writes its capture set and a retained-path manifest into a new, empty evidence directory. It makes no platform call: the release metadata record (`--release-metadata`) and the digest the platform reports (`--deployed-digest`) are operator inputs, given together or not at all. The capture is indexed by running the updater in the Ops evidence pull request, through the change's Ops registration file.

| Check | What it checks |
| :- | :- |
| H-01 | The run's environment pins and key presence, never a value, recorded in `env_pins.txt` |
| H-02 to H-04 | `/internal/version`: GET, HEAD and the two conditional GETs, with the governed `no-store`, no-ETag, JSON posture and a canonical body |
| H-05 | The served identity recorded in `provenance_note.md` |
| H-06 | Two invalid Reader requests answer typed, numeric-free, `no-store` errors |
| H-07 | The catalog's A7 route `GET /reader` is refused in the deployed posture (`ERR_READER_FORBIDDEN`) |
| H-08 | The read-only DB posture spot-check through `DATABASE_URL` |
| H-09 | The retained-path manifest |
| H-10 | `/healthz`, GET and HEAD: 200, the canonical body with status `ok`, `no-store`, no ETag |
| H-11 | `/readyz`, GET and HEAD: 200, the canonical body with the four flags true and status `ok`; a `not_ready` or `stopping` body fails, with the false flags named |
| H-12 | The `release_id` the service serves equals the release metadata record's |
| H-13 | The digest the platform reports equals the record's image digest |

| Exit | Meaning |
| :- | :- |
| 0 | every check passed; the capture set and its retained-path manifest are written |
| 3 | a precondition refused (`OPS_REFUSED:<token>` on stderr), including a malformed or incomplete record or digest input; nothing was written |
| 4 | the smoke failed: a check failed or the DB spot-check was refused; the capture shows which |
| 5 | the secret scan refused the capture; nothing was written |
| 6 | a write failed; the files of the run were removed |
| 7 | incomplete: every check that ran passed, but H-12 and H-13 did not run because no record and digest were given; not a pass for a promotion or a rollback |

Exit 4 is a failed deployment smoke: the deployment decision rests on it, and the rollback section applies.

The catalog's A7 success route is refused in a deployed posture, so the smoke captures that refusal and not the three success-route proofs. The refusal (H-07), with the matching digest (H-13), is the second part of the A7 rule for that environment (step 6 of "Verify the candidate in staging, by digest"). Alone it does not prove A7: the first part is the image's own report. The A7 paragraph the smoke writes into `provenance_note.md` predates the rule; the rule reads the two checks, not that paragraph.

## Rollback

* **Pattern.** Use the "pointer-flip" rollback pattern, by title. Here the pointer is the production service's image reference, and the flip sets it back to the recorded last-known-good image by digest. `release_id` is verified after the flip and never used to select (HDE Governance §5.2.1 and §5.2.4).
* **Target.** The exact last-known-good image, by the digest recorded at its accepted promotion, with its release metadata record. The image is one complete release, so its code, catalog, configuration, schemas and manifest bytes stay mutually compatible; never mix prior code with current configuration or current schemas (HDE Schemas and Artifacts, "Release rollback coupling"). If the exact last-known-good image is unavailable, there is no proven rollback: stop, record rollback readiness as failed, and claim no rollback. A source checkout, branch, tag or rebuild is not a substitute (HDE Governance §5.2.3 and §5.2.5).
* **Redeploy without mutation.** Set the service's source to the last-known-good digest and deploy, with no rebuild and no other setting changed. Recorded by WU-OPS-02's rollback drill: the staged change held one record, `source.image` to the last-known-good digest; it was reviewed and committed, passed the health gate and was verified (`audit/ops/hde-epic044/wu-ops-02/attempt-3/retry-1/v5/deployment.json`).
* **Verify.** Read the active deployment's `meta.imageDigest` (staging step 3) and run the smoke with the last-known-good's record and that digest: H-12 verifies the restored `release_id`, H-13 the deployment's digest, H-10 and H-11 the probes. If the failed candidate carries the same `release_id`, only H-13 shows that the flip took effect ("Identity of a release"). Re-run the applicable A3 and A4 checks as the Ops Task Record states.
* **A7 on a rollback.** The A7 rule's two parts apply to the restored image (step 6 of "Verify the candidate in staging, by digest"): its own report, for its own digest, never the failed candidate's; and, after the flip, that environment's H-07 and H-13. The Ops Task Record names the report before the promotion starts. A missing report never delays the rollback: restore the last-known-good, and record its A7 as not established until the report exists.
* **A4 after going back to release 2.0.2.** For a person who is not stored, release 2.0.2's command line gives `BODYGRAPH_NOT_FOUND`, and its Reader gives `ERR_M10_PERSON_UNRESOLVED`. So a rollback to 2.0.2 can restore the service and still fail A4; it is then recorded as `Rejected` (HDE Governance §5.2.5). Restore first: no check delays a rollback.
* **The platform's own rollback is not exact-artifact rollback.** Railway's deployment rollback control restores "the prior successful image and custom variables within retention", 120 hours after removal on the Pro plan; database and volume restoration were not observed; the control was not exercised (`rollback` in `audit/ops/hde-epic044/wu-ops-01/platform-facts.json`). It is the time-limited fallback for a promotion that has no digest-addressed last-known-good. Production has had one since the first promotion, and WU-OPS-02's drills did not use the platform's rollback. Its effect beyond the documented scope is **unknown here**.
* **Data safety.** A rollback rewrites no stored record and no user identity into a result.
* **After the rollback, check:**
  * the identity served: H-12 and H-13 of the smoke, as above;
  * no stale cache entry: cache keys carry the configuration in their prefix (`magic10:v1:` and `magic10:v2:` are disjoint) and the `pair_key` under each `config_id` (HDE Schemas and Artifacts §2.9), so a rolled-back configuration reads only its own entries. The production method for inspecting the cache is **unknown here** and belongs to the Ops Task Record;
  * no A7 breakage: both parts of the A7 rule for the restored image, as "A7 on a rollback" above states. The local A7 transport proofs run on the repository's tree, not on the deployed image, and replace neither part. This runbook claims no A7 result.
* **Name the restored record for the check of known flaws,** as after a promotion (step 8 of "Promote to production, by digest").
* **Record and investigate.** Record the rollback in the Change Log with a one-line reason, the time, the prior and restored artifact identities and their `release_id` values. Preserve the failed candidate; do not re-promote it until the investigation fixes it (HDE Governance §5.2.3).

## Platform facts and what remains unknown

The target names come from Glow Infrastructure: provider Railway; project ample-illumination; HD Engine service glow-hdengine-v2; base URL https://glow-hdengine-v2-production.up.railway.app. The staging environment `staging` and its service glow-hdengine-v2-staging come from WU-OPS-01's evidence. Production and staging run by image digest (step 2 of "Promote to production"; `audit/ops/hde-crd-0005/wu-ops-02/staging-after.json`; `audit/ops/hde-crd-0006/wu-ops-02/staging-after.json`).

| Step | Recorded fact | Evidence | Still unknown here |
| :- | :- | :- | :- |
| Set a service's source to an image by digest | Staging (WU-OPS-01): digest accepted verbatim; repository, branch, build, pre-deploy and start unset (P-1 observed). Production (WU-OPS-02): staged with the three health settings, reviewed (seven records at the first switch), committed | `audit/ops/hde-epic044/wu-ops-01/actions.log`; `audit/ops/hde-epic044/wu-ops-01/staging-identity.json`; `audit/ops/hde-epic044/wu-ops-02/attempt-2/actions.log`; `audit/ops/hde-epic044/wu-ops-02/attempt-3/v2/deployment.json` | — |
| Deploy the change | Committing the staged change deploys it; each staging and production activation with the healthcheck path set reported healthy through `/readyz` ("[1/1] Healthcheck succeeded!" on the build log stream) with a running instance; WU-OPS-02's first staging activation had no healthcheck and crashed (staging steps 1 and 2) | `audit/ops/hde-epic044/wu-ops-02/v1/deployment.json`; `audit/ops/hde-crd-0005/wu-ops-02/s1/activation.json`; `audit/ops/hde-crd-0005/wu-ops-02/p1/activation.json`; `activation` in `audit/ops/hde-epic044/wu-ops-02/attempt-2/v1/deployment.json`, `audit/ops/hde-epic044/wu-ops-02/attempt-3/v2/deployment.json` and `audit/ops/hde-epic044/wu-ops-02/attempt-3/retry-1/v2/deployment.json` to `audit/ops/hde-epic044/wu-ops-02/attempt-3/retry-1/v6/deployment.json` | — |
| The service's start-up environment | The started service process holds the lowercase name `container`, which an SSH session into the deployment does not show, and which neither the image configuration nor the service declares. WU-OPS-02's first staging start was refused on it, read from the deployment's logs, names only. The key table admits it as an exact platform name, never read (`config/env_key_table_v1.json`). Production's serving processes' names were captured under the serving identity and passed at every point | `audit/ops/hde-epic044/wu-ops-02/v1/deployment.json`; `audit/ops/hde-epic044/wu-ops-01/runtime-keys.json`; `audit/ops/hde-epic044/wu-ops-02/attempt-3/retry-1/v2/env-names.json` | Which platform layer sets it |
| Read the active image digest | `meta.imageDigest` on the SUCCESS deployment with a RUNNING instance; production's active deployment also supplies it. The Railway connector no longer lists it; `railway status --json` supplies it (staging step 3) | `audit/ops/hde-epic044/wu-ops-01/staging-identity.json`; `audit/ops/hde-epic044/wu-ops-01/preflight.json`; `audit/ops/hde-crd-0005/wu-ops-02/p1/activation.json` | — |
| Reach the service for the smoke | Staging: no public domain or TCP proxy; loopback inside the deployment over Railway SSH, port 8080. Production: the same route inside the deployment, plus public https reads, or the base URL over https. Inside a deployment: a fresh private directory under `/tmp`; files piped on SSH standard input with their SHA-256 read back; captures returned on standard output and verified by hash | `audit/ops/hde-epic044/wu-ops-01/staging-posture.json`; `audit/ops/hde-epic043/wu-ops-01/smoke/provenance_note.md`; `audit/ops/hde-epic044/wu-ops-02/attempt-3/actions.log`; `audit/ops/hde-epic044/wu-ops-02/attempt-3/retry-1/actions.log` | — |
| Keep images retained and addressable | Anonymous manifest read by digest (P-2) | `audit/ops/hde-epic044/wu-ops-01/platform-facts.json` | The registry's retention settings |
| Promote to production by digest | Done by WU-OPS-02 and again, for release 2.0.2, by HDE-CRD-0005 WU-OPS-02 and, for release 2.0.4, by HDE-CRD-0006 WU-OPS-02: image source, no repository binding, `/readyz` with a 300 s timeout, 30 s draining, no start-command override. Automatic deploys read as off on 2026-12-14. The running image is in step 2 of "Promote to production" | `audit/ops/hde-epic044/wu-ops-02/attempt-3/retry-1/production-after.json`; `audit/ops/hde-crd-0005/wu-ops-02/production-after.json`; `audit/ops/hde-crd-0006/wu-ops-02/production-after.json` | The health settings for a later promotion are the Ops Task Record's |
| Redeploy the last-known-good by digest | Done by WU-OPS-02's rollback drill: one staged record, `source.image`, reviewed, committed, health-gated and verified | `audit/ops/hde-epic044/wu-ops-02/attempt-3/retry-1/v5/deployment.json` | — |
| The platform's rollback control | Available, not exercised; prior successful image and custom variables within 120 h on the Pro plan; database and volume restoration not observed | `audit/ops/hde-epic044/wu-ops-01/platform-facts.json` | Its effect beyond the documented scope |
| The deployment record's home | The Ops evidence of each promotion | `audit/ops/hde-epic044/wu-ops-02/`; `audit/ops/hde-crd-0005/wu-ops-02/`; `audit/ops/hde-crd-0006/wu-ops-02/` | — |
| Railway's edge behaviour | Not observed | — | Its behaviour |

Incidents: see `docs/runbooks/incidents.md`.
