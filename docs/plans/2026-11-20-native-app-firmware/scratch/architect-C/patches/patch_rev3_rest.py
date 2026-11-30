"""Revision 3: Appendix 5 (one line), Appendix 6 (C7-01, C7-02), Appendix 3, the main file."""
from _p import Doc

# ═════════════════════════════ Appendix 5 ════════════════════════════════════
a5 = Doc('SPEC-C-appendix-wp-phase4-5.md')
a5.rep(
    r'''(9) `on_link_state` reporting the
  board lost, or the event `boot`, sets the activation state to `failed` with the code's sentence
  and requires a new activate.''',
    r'''(9) `on_link_state` reporting the
  board lost or `armlink_gone`, the event `boot`, or a latched `link_lost` / `setpoint_lost` sets the
  activation state to `failed` with the code's sentence and requires a new activate, which is the
  only place (with C5-02's `leader-enable`) that calls `clear_latch`.''')
a5.save()

# ═════════════════════════════ Appendix 6 ════════════════════════════════════
a6 = Doc('SPEC-C-appendix-wp-phase6-7.md')
a6.rep(
    r'''**Revision 2 (2026-11-25).** The owner's answers (`SPEC-DECISIONS.md`), spec B §8.1–§8.8 as revised and
spec A's WP-A8 are folded in. Rewritten here: C7-01, C7-02, C7-05, C7-06. Touched: C7-03, C7-04,
C7-10, C7-11. The main file's §13 lists every change.
''',
    r'''**Revision 2 (2026-11-25).** The owner's answers (`SPEC-DECISIONS.md`), spec B §8.1–§8.8 as revised and
spec A's WP-A8 are folded in. Rewritten here: C7-01, C7-02, C7-05, C7-06. Touched: C7-03, C7-04,
C7-10, C7-11. The main file's §13 lists every change.

**Revision 3 (2026-11-25, final round).** C7-01: the firmware pin and fetch follow SPEC-B §8.11
exactly (`firmware.pin` is `none` or a build number; the URL is derived; spec B's
`fwcheck.verify_signed_image` is the one check), and it replaces C4-00's CLOUD-ONLY mode by the
native mode (owner Q-C13 = b). C7-02: one sentence on the same check.
''')

a6.rep(
    r'''  `native/packaging/firmware.pin` names the `build_number`, the manifest's repo path and where the
  binary is fetched from. `build.ps1` fetches it, refuses it unless its sha256 equals the manifest's
  SIGNED sha256 and the manifest's `channel` is `pilot`, and writes
  `native/engine/edubotics_station/firmware_allowlist.py` — GENERATED from the manifest (build
  number, signed sha256, protocol), never typed. `firmware.pin` may say `none` only for a
  development build (`build.ps1 -Channel dev`): it embeds no firmware and its station reports
  `firmware_embedded: false`. A tagged build refuses `none`.''',
    r'''  **Pin, fetch and check are SPEC-B §8.11's, word for word.** `native/packaging/firmware.pin` holds
  exactly `none` or the decimal `build_number` (for example `7`) — never a URL, a path or a hash. A
  number selects `native/firmware/releases/<build_number>/SIGNED-MANIFEST.json` from the same
  checkout; everything else is derived from that manifest. The binary's URL is
  `https://github.com/<channel>/releases/download/<release_tag>/<asset_name>` with `<channel>` the
  release channel the build already uses (`${{ vars.RELEASES_REPO || github.repository }}`) and the
  manifest's two fields (`hat-a-fw-b<n>`, `edubotics-hat_a-prod-b<n>.bin`; the owner uploaded the
  binary there by hand); an anonymous GET, no free URL for a tagged build. Before embedding,
  `build.ps1` calls spec B's `edubotics_boardproto.fwcheck.verify_signed_image` — size, signed and
  unsigned sha256, the ECDSA signature under the committed `release_pub.pem`, `key_sha256`, `board`,
  `variant`, `channel` `pilot`, `protocol` = the app's N — and NEVER a check of its own; any
  mismatch fails the build. It then writes `native/engine/edubotics_station/firmware_allowlist.py`,
  GENERATED from the same manifest (build number, signed sha256, protocol), never typed. An
  untagged development build may take the bytes from a local file (`build.ps1 -FirmwareFile <path>`),
  checked identically; with `none` it embeds no firmware and its station reports
  `firmware_embedded: false`. A TAGGED build is refused with `none`, with a number whose manifest is
  absent, and with an asset that fails the check.''')

a6.rep(
    r'''  smokes and uploads both installers with their sha256. `VERSION` on `main` becomes the native
  version. `release.yml` on `main`: C4-00's step `refuse-main` and its freeze test are removed;
  WP-A8's `mode` step and its four cloud gates stay byte for byte; the jobs `supabase`,
  `trainer-image`, `trainer-image-var`, `cloud-api` and `teacher-web` stay as they are; `docker`,
  `installer` and `pi-agent-tarball` are replaced by ONE job `native-build`, which takes over
  `docker`'s `needs` and `if:` in WP-A8's form, and `next-step` needs it. Order on a `main` tag:
  supabase and trainer-image → trainer-image-var → cloud-api → teacher-web → native-build →
  next-step. So the trainer image has its release path from `main` again.''',
    r'''  smokes and uploads both installers with their sha256. `VERSION` on `main` simply goes on (it is
  `3.0.N` since C4-00; the first native release is the next number the owner picks) and the
  preflight's three fallback-literal checks are replaced by the native one
  (`native/host/edubotics_host/version.py`). **`release.yml` on `main`: the cloud-only mode of C4-00
  is replaced by the native mode.** The marker `.github/release-mode` becomes `native`; the step
  `product` accepts exactly `native` on `main` (→ `client_build=true`; `cloud-only` and every other
  content fail the preflight, as before); the job `next-step-cloud` is deleted; `docker`, `installer`
  and `pi-agent-tarball` are replaced by ONE job `native-build`, which takes over `docker`'s `needs`
  and its whole `if:` (WP-A8's five lines and C4-00's `client_build == 'true'` line), and `next-step`
  needs it. WP-A8's `mode` step and its four cloud gates stay byte for byte, as do the jobs
  `supabase`, `trainer-image`, `trainer-image-var`, `cloud-api` and `teacher-web`. Order on a `main`
  tag: supabase and trainer-image → trainer-image-var → cloud-api → teacher-web → native-build →
  next-step.''')

a6.rep(
    r'''  `RAS/tests/test_main_does_not_ship_wsl.py` (its two `main`-tag tests go with the step),
  `RAS/tests/test_deploy_approval_gate.py`, `RAS/tests/test_ci_supply_chain_pins.py`,''',
    r'''  `.github/release-mode`, `RAS/tests/test_main_cloud_only_release.py` (becomes the native-mode test),
  `RAS/tests/test_deploy_approval_gate.py` (the cloud-only arrivals become native arrivals; C4-00's
  mutations are re-anchored on `native-build`), `RAS/tests/test_ci_supply_chain_pins.py`,''')

a6.rep(
    r'''(8) The embedded
  firmware's sha256 equals the manifest's signed sha256 and the generated allowlist's; a binary
  with one flipped bit, a manifest whose `channel` is not `pilot`, and a tagged build with
  `firmware.pin` = `none` each stop the build; no private key, no `-sign` call and no
  `sign_release.sh` invocation exists under `native/packaging` or `.github` (text scan). (9) On a
  `main` tag the simulated job graph (`test_deploy_approval_gate.py`'s evaluator) runs supabase,
  trainer-image, trainer-image-var, cloud-api, teacher-web, native-build, next-step; WP-A8's tests
  are edited only where they name the three replaced jobs.''',
    r'''(8) Firmware:
  `test_packaging_shape.py` accepts for `firmware.pin` exactly `none` or `[1-9][0-9]*` and refuses a
  URL, a path, a hash and a blank; the fetch URL is built only from the channel and the manifest's
  `release_tag` and `asset_name`; the build calls `fwcheck.verify_signed_image` and contains no
  hashing or signature code of its own (AST: `build.ps1`'s helper imports nothing from `hashlib` or
  `cryptography`); a binary with one flipped bit, a manifest whose `channel` is not `pilot`, a
  tagged build with `none` and a tagged build whose manifest is absent each stop the build; the
  generated allowlist equals the manifest's signed sha256; no private key, no `-sign` call and no
  `sign_release.sh` invocation exists under `native/packaging` or `.github` (text scan). (9) On a
  `main` tag the simulated job graph (`test_deploy_approval_gate.py`'s evaluator, `client_build:
  'true'`) runs supabase, trainer-image, trainer-image-var, cloud-api, teacher-web, native-build,
  next-step; with an empty `client_build` `native-build` is skipped (the fail-closed gate of C4-00
  is kept); the executed test of the step `product` now expects `native` → `client_build=true` and
  `cloud-only`, a missing or any other marker → exit 1; WP-A8's tests are edited only where they
  name the three replaced jobs.''')

a6.rep(
    r'''- **Default / alternative.** Where the signed firmware binary is fetched from is spec B's and the
  owner's to say ("a release asset", SPEC-B B10); `firmware.pin` takes any https location or a local
  path, and the sha256 never comes from anywhere but the committed manifest (main file §12.2, M20).''',
    r'''- **Settled with spec B (SPEC-B §8.11, M20).** Where the binary lives, what the pin names and who
  checks it are no longer open: the public release channel, release `hat-a-fw-b<n>`, asset
  `edubotics-hat_a-prod-b<n>.bin`, uploaded by the owner by hand; the pin is a number or `none`; the
  check is spec B's function.''')

a6.rep(
    r'''  and an app without an embedded image (`firmware_embedded: false`) never reach the call. The board
  verifies the owner's signature; the app only chooses and streams.''',
    r'''  and an app without an embedded image (`firmware_embedded: false`) never reach the call. The
  embedded image was checked at build time by spec B's `fwcheck.verify_signed_image` (C7-01) and
  the board verifies the owner's signature again on its own; the app only chooses and streams.''')
a6.save()

# ═════════════════════════════ Appendix 3 ════════════════════════════════════
a3 = Doc('SPEC-C-appendix-invariants.md')
a3.rep(
    r'''| §6 W4 (`docker-publish.yml`), W5 (`release-installer.yml`), the Pi tarball job, `version-preflight`'s four sites | R on `main` |''',
    r'''| §6 (new, owner Q-C13 = b) "a tag on `main` releases the cloud only" from C4-00 until C7-01 | new | the committed marker `.github/release-mode` (`cloud-only`) decides; `release.yml` then runs W1, W2a, W2b, W2, W3 and skips W4, W5, W5b; `VERSION` on `main` is `3.0.N`; no GitHub Release exists for such a tag, so W6 cannot advertise it; CLAUDE.md Rule §3's coupling holds (a handler or lock edit ships with such a tag) | C4-00, C7-01 | `test_deploy_approval_gate.py` (cloud-only arrivals, four mutations, `test_a_cloud_only_release_cannot_run_w4_w5_w5b`, the executed `ReleaseProductIsDecidedByTheMarker`), `test_main_cloud_only_release.py` |
| §6 W4 (`docker-publish.yml`), W5 (`release-installer.yml`), the Pi tarball job, `version-preflight`'s four sites | R on `main` |''')
a3.save()
