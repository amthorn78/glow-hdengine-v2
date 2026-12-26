# Post-deploy smoke provenance

- Base URL: http://127.0.0.1:8080
- Started (UTC): 2026-12-26T08:42:48Z
- Ops task reference: HDE-CRD-0006-WU-OPS-02-OPS-TASK-v1.1
- Harness: scripts/ops/post_deploy_smoke.py (sha256 3f605285107521492ce1efe4d1eb16dd930184c97ab9835369eed9cedd2aa84a)
- Checkout HEAD: not a git checkout
- Run result: PASS

## Deployed identity (served by GET /internal/version)

- engine_tag: hdengine@prod
- build_commit: e493e2edab8d93688af343e944c89d0acab3376e
- invocation_tag: INV-f2ac55d77ce9aacc
- invocation_sha256: 3f119e727a2a1f8a5332fe8f159321ea5274988e6a05633103fe0a5ae42c6e69
- emitter_sha256: d6393900961afce43a48617884f153d1d4c7a46e7bb92dbdba35c23d881ca8bb
- release_id: 3874538350be88371ac01dbba8021d765fe06f206a35145fb51ec3ff7e03faa3

## Reference inputs

- artifacts/db/check_constraints.txt sha256 9add416795022732b73947e70c3ba6cd240f43415d7604302ef8690ba2b465aa
- artifacts/db/check_schema.txt sha256 239944b558d2dcf93e254a3ab36884c17408f31ee738c2fa540c26ec5cc9aa34
- artifacts/db/ddl_fingerprint.json sha256 42ab602694f691e49fc98563e9d51e955a3de0ab377b318ce1f0d60fee90647f
- artifacts/db/grants.txt sha256 02c6075a80f7f4d35ee97cb986f5564a3155d090edc56ee9568b62895be1f096
- docs/ENDPOINTS_CATALOG.json sha256 bd71248e0e5f6a1095eee4cade2ee16da79c0bacc8396296084f5f28210fbe8a
- migrations/011_body_graphs_durability.sql sha256 de7a55e8beae49ce4e96810203e7a51b3502220c30490619326bb68608893f85

## A7

The catalog's A7 success route GET /reader is refused in a deployed posture (H-07, reader_refusal_get.txt), so its three success-route proofs (success_get.txt, success_head.txt, success_304.txt) are not captured. This capture decides nothing about A7: whether the refusal record stands as A7 evidence is decided by the change that runs the smoke, in its Ops Task Record.

## Nonclaims

- no QA verdict
- no acceptance
- no PF09 status movement
- no A7 success-route behaviour and no A7 decision
- no A3 or A4 check
- no platform call: the release metadata record and the deployed image digest are operator inputs
- no path proof, Evidence Index row or Machine Mirror row
- server rails not observed
