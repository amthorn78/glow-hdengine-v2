# Emitters and presenter (EPIC020)

## Public envelope
- Single allow-listed presenter/emitter: `engine/presenter/emitter.py` (`emit_public` / `emit_compact_json`).
- Canonical serializer: `engine/serializer/canon.py` (UTF-8, sorted keys, compact separators, one trailing LF, arrays-as-sets, channel normalization).
- Reader, CLI, and public presenter outputs share the emitter/serializer; AB↔BA and two-run identity proofs apply to all public bytes and presenter artifacts, with preimage recompute preserved.
- Errors use the canonical `error_v1` envelope with typed tokens; CLI writes errors to stderr only, LF-terminated JSON.

## Determinism rails
- Rails are enforced via `engine.runtime.determinism_env.ensure_determinism_env` (pins `LC_ALL=C LANG=C TZ=UTC SAFE_MODE=1 ALLOW_NETWORK=0`). Use it in CLI guards, presenter/evidence scripts, and sanity checks (env pins also gated by `ci/checks/check_env_pins.sh`).
- Emitter provenance is proven via CLI guard tools:
  - `tools/cli/serializer_grep_guard.py` (forbids ad-hoc JSON in governed CLI scope).
  - `tools/cli/emitter_symbol_proof.py` (proves governed CLI handlers call the allow-listed presenter/emitter).

## Surfaces and harnesses
- Public surfaces: the Reader endpoints (Reader v1, and since HDE-EPIC040 Reader v2, on `POST /api/reader`; the dev `GET /reader` is Reader v1) and `hdctl showcompat` share the presenter/emitter and remain the only public APIs. See `docs/contracts/reader_v1_public_bytes.md` and `docs/contracts/reader_v2_public_bytes.md`.
- Dev/admin sampler surfaces: `hdctl dev:sampler` (APP_ENV=dev) and `/internal/dev/sampler` (APP_ENV=dev via `scripts/dev_start_reader.sh`) mirror public bytes for QA only.
- QA harnesses: closed-rails healthcheck and Live QA (`scripts/qa/dev_sampler_healthcheck.py`, `scripts/qa/dev_sampler_live_qa.py`) plus open-rails vendor Live QA (`scripts/qa/d6_live_vendor_qa.py`, controlled vendor identity). Outputs are governed evidence under `audit/qa/hde-epic019/`; EPIC020 evidence families live under `errors/` and `parity/` (error envelopes), `artifacts/presenter/` (presenter identity proofs), and `artifacts/ops/internal_version/` + `artifacts/math/` (internal identity).

## Evidence coupling
- Governed artifacts using the presenter/emitter must carry `.path_proof.txt` files, human index entries, and machine mirror entries. Update with `tools/evidence/update_evidence_index.py`, then regenerate the snapshot, last, with `tools/evidence/generate_evidence_index_snapshot.py`, and validate with `tools/evidence/orientation_demo.py`.
- Sanity pipeline (`tools/evidence/run_sanity_pipeline.py`) asserts serializer parity, presenter identity outputs, mirror posture, and LF termination for emitter outputs.

See PF12 — Schemas & Artifacts, PF05 — CLI/API/Vendor Ref, and PF14 — Mechanics Guide for canonical rules (title references only).
