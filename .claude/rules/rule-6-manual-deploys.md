---
paths:
  - "robotis_ai_setup/modal_training/**"
  - "robotis_ai_setup/modal_inference/**"
  - "robotis_ai_setup/runpod_training/**"
  - "robotis_ai_setup/cloud_training_api/app/services/training_dispatch.py"
  - "robotis_ai_setup/cloud_training_api/app/services/runpod_client.py"
  - "robotis_ai_setup/cloud_training_api/app/services/r2_client.py"
  - "robotis_ai_setup/supabase/migrations/**"
  - "robotis_ai_setup/supabase/rollback/**"
  - "robotis_ai_setup/docker/build-images.sh"
  - "physical_ai_tools/physical_ai_server/Dockerfile.arm64cpu"
  - "open_manipulator/docker/Dockerfile"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/inference/cloud_protocol.py"
  - "physical_ai_tools/physical_ai_server/test/test_chunk_engine_parity.py"
  - "physical_ai_tools/physical_ai_server/test/test_cloud_decode_parity.py"
  - "physical_ai_tools/physical_ai_server/test/test_decode_goldens.py"
  - "robotis_ai_setup/cloud_training_api/app/services/training_handler_hash.py"
  - "robotis_ai_setup/cloud_training_api/app/services/training_lock_hash.py"
  - "robotis_ai_setup/tests/test_hub_sync_upload.py"
  - "robotis_ai_setup/tests/test_publish_gui_version.py"
---

# rule-6-manual-deploys

_Rule §6, manual deploys: the Modal apps, managed-training operator state and rollback order, the Pi bases, applying migrations. Loaded automatically when a file matching this rule's `paths:` is read, written or edited; the index is in the root `CLAUDE.md`._

## Six non-negotiable rules

### 6. CI/CD deploys

**The Modal app (`edubotics-training`) deploys MANUALLY** (the image builds in Modal's infrastructure and the CI loop is too slow to debug remotely). The owner keeps `edubotics-training` stopped; the emergency rung stays in the code and OFF (`MANAGED_MODAL_RUNG=0`); before flipping it, `modal deploy modal_app.py` at the running release (a Modal attempt is accounted like a RunPod one). Run it BEFORE pushing a tag if the release touches Modal:

```bash
cd robotis_ai_setup/modal_training
modal deploy modal_app.py
modal run -m modal_app::smoke_test    # optional
```

`modal_app.py` deploys as one of two variants, baked by `EDUBOTICS_TRAINING_VARIANT` at deploy: `prod` (app `edubotics-training`: `train`, `train_vla`, `train_managed`, `smoke_test`) or `dev` (app `edubotics-training-dev`: `train_managed`, `smoke_test`, no secret referenced anywhere; the end-to-end stack's target). Both images install the training lock (Rule §5), so the prod deploy moves `train`/`train_vla` onto it too, and `smoke_test` runs `check_training_lock.py` and imports `lerobot.policies.pi0.modeling_pi0`, `lerobot.policies.smolvla.modeling_smolvla` and `transformers`. `train_managed` (`gpu="L4"`, `cpu=8`, `timeout=7 * 3600`, fixed in code: the attempt's budget ends it, not Modal) takes NO Modal secret: `services/training_dispatch.py` spawns it with exactly `training_id, attempt, worker_token, api_url, supabase_url, supabase_anon_key`, and only while `MANAGED_MODAL_RUNG=1` (default `0`: the managed ladder is RunPod-only and never calls Modal). **Deploy before the tag whenever `training_handler.py`, the lock or `modal_app.py` changed**: a stale handler or lock makes every Modal attempt answer `wrong_image`; a stale `modal_app.py` is detected by nothing, and while the switch is off nothing exercises `train_managed` at all, so a stale Modal deploy is noticed only when the switch is flipped (every Modal attempt answers `wrong_image`, and attempt 4, Modal-only under the switch, is lost): deploy `modal_app.py` at the running release before flipping it.

**Managed training needs operator state before `TRAINING_DISPATCH=managed`** (`docs/deploy/DEPLOY.md`): the existing Cloudflare R2 bucket (default jurisdiction, owner E40) with two lifecycle rules, `train/` after 3 days and `keep/` after 9 days (the 7-day continuable copy plus the janitor's grace), and an R2 token with Object Read & Write on that bucket only; a RunPod key with `pods: read + write` and `catalog: read`, prepaid balance, auto-reload, a low-balance alert and a spend limit (about $15/h); the GHCR package `edubotics-trainer` created by one `trainer-image.yml` dispatch and made public BEFORE the first tag (the release's anonymous-pull probe fails otherwise); the R2 TEST bucket `edubotics-training-test` (WEUR, default jurisdiction; created 2026-10-29 for gate G0 — no test bucket existed before, whatever older notes say) and, before the first release that signs checkpoint checksums, gate G0 (`runpod_training/e2e/r2_checksum_gate.py --run`, TEST bucket only, the owner's OK) passed; Railway `SUPABASE_ANON_KEY`, `TRAINING_WORKER_API_URL`, `R2_ENDPOINT_URL`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET`, `RUNPOD_API_KEY` and `HF_TOKEN` with write access to `EduBotics-Solutions` (`RUNPOD_TRAINER_IMAGE` is set by the release). `MANAGED_ACT_CAP_S` (3600, 7200 or 10800; default 10800 = the 3-hour maximum per training) is the ceiling of a reservation; the boot refuses any other value. `TRAINING_DISPATCH=legacy` stops new trainings (503); it is no longer a fallback. `TRAINING_SAVE_FREQ`, `TRAINING_MIRROR_EVERY` and `TRAINING_E2E` are never set in production. **Rollback, in this order** (the v2.36.0 API's `budget_for` reads the GLOBAL cap, not a row's reservation or `lost_seconds`, so `legacy` comes first and the rows drain before the API goes back): (1) optionally `MANAGED_MODAL_RUNG=1` after a `modal deploy` at the running release (the Modal rung returns as the last rung and attempt 4 is Modal-only; with `RUNPOD_LADDER='[{"rung":"modal"}]'` managed rows place on Modal only), or a Secure-only `RUNPOD_LADDER` (no third-party hosts); (2) `TRAINING_DISPATCH=legacy` (stops new trainings); (3) wait until no `ledger` and no managed row is `queued|running|cancel_requested` (the managed loops keep driving them, „Managed ACT training"); (4) the API and the teacher web back to v2.36.0, first resetting `RUNPOD_TRAINER_IMAGE` to that release's digest (`docker buildx imagetools inspect ghcr.io/svendanilborodun/edubotics-trainer:<that VERSION>`) with `--skip-deploys`, else its `TRAINING_LOCK_SHA256` / `TRAINING_HANDLER_SHA256` meet the newer image and every RunPod attempt ends `wrong_image` (the v2.36.0 API boots against 052: its probe finds every function it names with its old argument set, and it presigns PUTs without the checksum, which 052 does not need). **The student React stays at the newer release on every robot until its images are rolled back too, and under a v2.36.0 API its Start key stays disabled** (the old `/trainings/quota` answers no hour fields, so the page reads 0 hours): roll the robots back as well (install the older `.exe` AND pin) or accept that nobody starts until the API is forward again; (5) the 052 rollback; (5′) `TRAINING_DISPATCH=managed` again: under v2.36.0 that is the RunPod path with derived credits, while `legacy` would send every ACT start to the stopped Modal `train` app; (6) only if needed, 051 → 050 → 049 → 047 as before (the 050 rollback, then the 049 rollback, then the 047 rollback). A pre-feature API must never run while a managed row is active: its reconcilers fail such rows.

**The Cloud-Inferenz app (`edubotics-inference`) deploys MANUALLY too**, before the tag that needs it (Modal CLI ≥ 1.6; Modal is not in `release.yml`, and protocol N/N−1 keeps older robots working). One file: `EDUBOTICS_INFERENCE_VARIANT=prod|dev` and `EDUBOTICS_INFERENCE_SNAPSHOT=1|0` are baked at deploy (dev = `edubotics-inference-dev`, a static backend, its own secret); prod reads the Modal secret `edubotics-inference-secrets` (`SUPABASE_URL`, `SUPABASE_ANON_KEY`, `HF_TOKEN` = a read-only org token), and the Modal workspace must carry a spending alert and limit (owner Q-B, an operator setting). The robot images bake the server URL (`cloud_protocol.CLOUD_BASE_URL`) at W4, so after a prod deploy `modal.Server.from_name("edubotics-inference", "CloudInference").get_url()` must equal it (else fix the constant and rebuild BEFORE the tag). **A deploy does not move new sessions to the new build**: a warm container of the previous deploy keeps receiving them and, while it does, never scales down. After EVERY inference deploy (a fix, a rollback) `modal container stop` each container of `edubotics-inference` started before it (outside lessons: Modal's proxy then answers its live runs 502, so each robot ends by the 15 s stall rule with the connection sentence, and the terminate loop's `sessions.terminate` for those sessions fails until the edge idle timeout; Modal may start a replacement container of the NEW build, which idles out) and check `GET /v1/health`'s `server_sha` on a FRESH session. Rollback: `modal deploy` of the previous commit (then the same stop), or `modal app stop edubotics-inference` (the reserve route then answers 503). Since 3.0.0 no CI job runs `test_chunk_engine_parity.py` and `test_cloud_decode_parity.py` in a robot image (they ran in the robot images W4 no longer builds from `main`; native-proof's fence step runs the first with the trainer's LeRobot 0.5.1, not on the image the robots carry, and its native stack skips the second without `cv_bridge`), so before a deploy from `main` both run in the 2.41.9 server image with the checkout's package first on `PYTHONPATH`, together with `test_decode_goldens.py`'s `cv_bridge` half, a skip failing the gate (owner decision Q19; `docs/deploy/DEPLOY.md` §2b); then, still before the deploy, `modal run inference_app.py::smoke` (an ephemeral app, the deployed one untouched) must print `smoke_test`'s answer with its `decode_goldens` (it raises on a differing fixture; `modal run` of `smoke_test` itself prints nothing).

```bash
cd robotis_ai_setup/modal_inference
modal run inference_app.py::smoke              # FIRST, an ephemeral app: prints smoke_test's answer (the decode goldens, imports, CUDA + GPU name, the variant's secrets, one chunk)
modal deploy inference_app.py                  # prod; EDUBOTICS_INFERENCE_VARIANT=dev deploys the dev app
```

**The two self-built Docker BASES (the Orange Pi's) also deploy manually** (Rule §3): rebuild + push and bump the tag in `build-images.sh` BEFORE the tag, or the release silently ships on the old base. Every other manual `railway up`, `psql -f` or full `build-images.sh` run is EMERGENCY-only; CI refuses to build from a dirty tree.

**Applying migrations:** `supabase db push` works; the Supabase MCP `apply_migration` also works but re-stamps the version prefix into the ledger, so **rename the on-disk file to the MCP-stamped value afterwards** (the doubled-prefix filename on migration 026 is this scar).
