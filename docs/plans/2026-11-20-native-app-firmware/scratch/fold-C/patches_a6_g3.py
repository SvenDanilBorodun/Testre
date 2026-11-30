import sys; sys.path.insert(0, 'scratch/fold-C')
from foldlib import Doc
d = Doc('SPEC-C-appendix-wp-phase6-7.md')

d.replace_section('C7-02', r"""## C7-02 — The update channel (a manifest signed whole, two keys), N and N−1, firmware updates
- **Summary.**
  **The manifest is defined, and everything the client acts on is inside its signature (F-28, owner
  R11).** Canonical form: UTF-8 JSON, keys sorted, no whitespace, exactly these keys —
  `schema` (`"edubotics-native-manifest/1"`), `product` (`"edubotics-station"`), `channel`
  (`"pilot"` | `"stable"`), `repo` (the release repository `owner/name`), `version`, `min_version`,
  `issued_at`, `expires_at` (both UTC, `YYYY-MM-DDTHH:MM:SSZ`), `assets` (`user` and `machine`, each
  `{name, size, sha256}`), `key_id` (`"main"` | `"backup"`). The signature is Ed25519 over those bytes.
  The cloud serves two additive `/version` keys, `native_manifest` (that JSON as a string) and
  `native_manifest_sig` (base64); the client verifies FIRST and then reads `version`, `min_version`,
  the asset it needs and the download URL (`https://github.com/<repo>/releases/download/v<version>/<name>`)
  from the VERIFIED bytes only. No unsigned field decides anything: there is no separate
  `native_min_version` or URL key to trust (revision 3 had both beside the signature).
  **Two public keys are embedded** (`native/host/edubotics_host/update_key.py::UPDATE_PUBLIC_KEYS =
  {"main": …, "backup": …}`): the owner generates BOTH pairs offline at the same time and keeps the
  backup on a second medium in another place (`OWNER-UPDATE-KEY`, Q-C4's custody unchanged: no CI
  secret, signed by hand). A manifest is valid under the key its `key_id` names. Recovery, written
  into `native/KEYS.md`'s reserved section: a lost or exposed main key → the next release is signed
  with the backup key and its app carries a NEW pair; only when both are lost is an app installed by
  hand.
  **Freshness.** `sign_manifest.py --valid-days N` (default 180) sets `expires_at`. An expired
  manifest is treated as "no update information": one German Protokoll line and a note on the System
  page („Die Update-Information ist abgelaufen und wurde nicht verwendet."), no update, and its
  `min_version` blocks nothing — so withholding a newer manifest works for at most N days and an old
  one can never lock a school out. A manifest for another `product` or `channel`, a lower `version`,
  an asset whose size or sha256 differs, and a bad or missing signature are each refused before any
  download.
  `native/packaging/sign_manifest.py` is run by the owner on his own machine: it reads the private key
  from a path on his medium (never from the environment, never from a repository file), prints the
  canonical manifest and its base64 signature, and stores nothing. `publish-native-version.yml` is
  W6's twin: dispatch-only, from `main`, inputs `version`, `manifest` and `manifest_sig`; before it
  changes anything it proves that both assets download anonymously with the manifest's sizes and
  hashes AND that the signature verifies against `update_key.py` for exactly that manifest; then the
  two Railway variables with `--skip-deploys` for the first and one redeploy for the last,
  `environment: production`. No workflow, script or test reads a private key or a signing secret; no
  agent creates, receives or holds one.
  **The updater** (host `updater.py`, the PC's own window only — Appendix 4 B4): verify, download
  (HEAD pre-check, size, SHA-256), run the orderly end, run the installer silently — it unpacks
  `app-<new>\` beside the running version and flips the pointer (C7-01) — and restart through the
  launcher, whose first-start self-test rolls the pointer back when the new version cannot start.
  Under `UpdateMode = managed`, and whenever the install directory is not writable by the user (every
  per-machine install), it only tells the user (F-31). An installer that Windows blocked is reported
  with `POLICY_BLOCK_DE` and that version is not offered again in this session (F-27). A build older
  than the verified `min_version` keeps the cloud pages and refuses `environment/start` with
  `APP_TOO_OLD_DE`.
  **Firmware (F-29: it gets a screen; owner R12: only at the PC).** The station's `firmware` status
  and `POST /api/system/firmware/update` (local zone only) call spec B's `firmware_update(image,
  sha256, build_number, progress_cb)` only with the ONE image the app embeds, whose sha256 is in the
  allowlist C7-01 generated from the owner-signed `SIGNED-MANIFEST.json`. The call is STREAMED
  (seam §10): it runs as a job of its own with spec B's `FW_UPDATE_TIMEOUT_S` = 120 s — never under
  the 2.0 s request timeout, never on the heartbeat group —, its progress reaches
  `GET /firmware/update/status/<id>`; the arm link opens an update-only session where the board's
  protocol no longer overlaps the app's (so „Firmware zu alt" can always be healed) and confirms the
  new build itself. The station asks for both confirmations, runs the orderly end and calls
  `torque_off()` first (the board updates only limp or idle). The surface is RC-14: a card on the
  System page with the two-checkbox German consent and a progress bar. An image outside the
  allowlist, a build number that is not above the board's, a board that rolled this build back
  (`dfu_rejected`) and an app without an embedded image never reach the call. A firmware newer than
  the app is never replaced. RC-7.
  `docs/deploy/NATIVE-RELEASE.md`: the owner's runbook (tag, hardware test, sign the manifest, start
  the publish workflow, roll an advertisement back, the key-recovery steps) and the release
  conditions — the GPL licence review before any non-pilot distribution (owner Q-C10), C5-09 or its
  written waiver, the CPython security check of C4-01, the identity-validation lead time for signing.
- **dependsOn** C7-01 · **externalGates** `OWNER-MERGE-CLOUD`, `OWNER-CI-EDIT`, `OWNER-UPDATE-KEY` (an
  owner ACTION: he generates the main and the backup key pair as `native/KEYS.md` says and hands over
  the two public keys), `B-FIRMWARE-UPDATE` (spec B's B10), `B-FIRMWARE-ARTIFACT` and with it
  `OWNER-FW-CI` (as in C7-01: the firmware part needs an embedded pilot image), `SCHOOL-PC`
- **layers** 7, CI/CD, native-host, native-engine, 6
- **files.may** `RAS/cloud_training_api/app/routes/version.py`, `app/tests/test_version_native_keys.py`,
  `.github/workflows/publish-native-version.yml`, `native/packaging/sign_manifest.py`,
  `native/host/edubotics_host/updater.py`, `update_key.py`, `manifest.py`,
  `native/engine/edubotics_station/system_api.py`, `firmware_job.py`, `texts_de.py`, the files of RC-7
  and RC-14, `native/KEYS.md` (ONLY its reserved update-manifest-key section; every other line is
  spec B's), `docs/deploy/NATIVE-RELEASE.md`, `native/tests/test_updater.py`,
  `native/tests/test_update_manifest.py`, `native/tests/test_firmware_update_flow.py`,
  `RAS/tests/test_publish_native_version.py`, `RAS/tests/test_deploy_approval_gate.py`
- **files.mustNot** `publish-gui-version.yml`, the existing keys' code path in `version.py` (their
  values must be byte-identical with and without the new variables — C4-00's
  `test_legacy_client_contract.py` holds it), any migration, every other section of `native/KEYS.md`,
  `native/firmware/**`, any private key anywhere
- **testCommands** T-CLOUD, T-NATIVE (`tests/test_updater.py tests/test_update_manifest.py
  tests/test_firmware_update_flow.py`), T-DEPSFREE (`-p "test_publish_native_version.py"`,
  `-p "test_deploy_approval_gate.py"`, `-p "test_legacy_client_contract.py"`), T-REACT
- **acceptance** (1) The WSL GUI's and the Pi's keys are unchanged. (2) `test_update_manifest.py`, with
  key pairs generated inside the test: `sign_manifest.py`'s output verifies in `manifest.py` under the
  main AND under the backup key; one changed byte, a signature under a third key, an empty signature,
  a manifest signed by `main` that says `key_id: "backup"`, **an expired manifest** (no update, no
  `min_version` block, the German note), **a `min_version` given outside the signed bytes** (ignored),
  another `product` or `channel`, a lower version, an asset hash or size that does not match and a
  URL the client would build outside the signed `repo` are each refused before any download; a text
  and AST scan of `native/`, `.github/` and `robotis_ai_setup/` finds no private-key material, no
  `secrets.` reference to a signing key, and no private-key load outside `sign_manifest.py` and the
  tests. (3) The forced modal offers „Überspringen" only after a failed attempt (today's rule); in
  managed mode, and for an install directory the user cannot write, there is no modal; an installer
  blocked by policy shows `POLICY_BLOCK_DE` once and is not offered again. (4) N−2: the station
  refuses robot work in German and every cloud page still works (Playwright with the stub cloud).
  (5) `test_firmware_update_flow.py`: a firmware update is never started while a run, a recording or
  teleop is active, never to a lower build number, never with an image outside the generated
  allowlist (the fake link records every call), never from a lan session (403 `local_only`), and only
  after the orderly end left the arm limp at rest AND both confirmations of RC-14's dialog arrived;
  the call runs outside the request timeout and its progress is readable by job id; a `dfu_rejected`
  answer is shown with spec B's sentence. (6) The publish workflow's verification step, run under
  bash with stand-ins as `test_publish_gui_version.py` does, stops the run for a signature that does
  not verify, before the Railway CLI is installed. (7) The diff of `native/KEYS.md` lies entirely
  inside the reserved section and names both keys and the recovery steps. (8)
  `FirmwareUpdateCard.test.jsx` (RC-14): the card is absent on a lan page and without an embedded
  image; „Aktualisieren" stays disabled until both boxes are ticked; progress and spec B's refusal
  sentence are shown.
- **Failing tests** `app/tests/test_version_native_keys.py::test_native_keys_are_additive_and_pinned_to_the_release_repo`,
  `native/tests/test_update_manifest.py::test_one_changed_byte_is_refused` and
  `::test_an_expired_manifest_is_reported_and_blocks_nothing`.
- **risk** high · **lenses** correctness, delivery, regression
""")

d.replace_section('C7-03', r"""## C7-03 — iPad as the station's screen: the lan zone (pairing, the PC keeps the upkeep)
- **Summary.** Bind the lan listener only under the policy, as our own exclusive socket
  (`listen_exclusive`); port `pi_agent/pi_auth.py`'s sessions, ticket redeem and rate limits into
  `native/engine/edubotics_station/robot_login.py` WITHOUT claim and setup code; apply Appendix 4 B2's
  lan rules and B4's routes. What owner R12 decided on F-30 (it amends PLAN §2.3's "any role, without
  a teacher claim step" and replaces Q-C7):
  1. **Pairing.** Nothing tied a session to the room: any EduBotics account on the school network
     could have started the environment, moved the arm beside other people and watched the classroom
     cameras. Now an iPad must first open the URL of the QR code shown in the PC's own window: it
     carries a 128-bit pairing secret that the station mints at every app start and on „Neuen
     iPad-Code erzeugen" (which also revokes every lan session). `GET /pair/<secret>` sets a pairing
     cookie; `POST /auth/session` needs it next to the cloud ticket (401 `pair_required` with the
     German sentence as `message`, which `piAuth.js` shows as it is — no React change).
  2. **A session belongs to the address it was created from.** The robot-session cookie is not
     isolated by port, so Safari would send it to any other port of the PC an iPad is lured to. The
     station refuses a session presented from another client address (401, the page logs in again),
     which makes a cookie caught on another port worthless: the catcher would present it from the
     PC's own address. (This is the "more than the cookie" of F-30, without the per-tab secret the
     review proposed — a header cannot ride an `<img>` or a WebSocket request, so that would have
     meant editing `rosConnectionManager.js`, the three stream components and the Daten URL
     builders.)
  3. **Maintenance and both updates only at the PC.** Factory reset, scene-camera profile, wrist
     camera, robot type, the app update and the firmware update answer 403 `local_only`
     (`MAINTENANCE_AT_PC_DE`) on a lan session, for every role; the lan zone answers
     `update_available: false`, so an iPad never shows the update gate and can never restart the PC
     user's app. No teacher or admin ever has to type a cloud login on the plain-HTTP origin.
  4. **The firewall rule is scoped and removed.** The per-machine installer's task writes `LanMode =
     1` and ONE inbound rule: the station's program path, TCP, `LAN_PORT`, the Domain and Private
     profiles, the remote address `LocalSubnet`; every per-machine install re-writes it (the program
     path is versioned) and uninstall removes it with the policy key.
  Also: `/status.lan_mode`, `GET /api/system/lan/qr.svg` and `POST /api/system/lan/pairing/rotate`
  (both the PC's own window only); the German IT sheet `docs/NATIVE-IT-NETZWERK.md`; the iPad
  checklist (research/04 §5.2) run against the station and recorded in
  `docs/NATIVE-IPAD-CHECKLIST.md`.
- **dependsOn** C7-01 · **externalGates** `IPAD` (an iPad 9 and a USB-C iPad), `SCHOOL-LAN`, `OWNER-POLICY`
- **layers** native-engine, native-packaging, docs, 6
- **files.may** `native/engine/edubotics_station/robot_login.py`, `pairing.py`, `front.py`, `zones.py`,
  `system_api.py`, `texts_de.py`, `logging_redact.py` (the `/pair/` rule),
  `native/packaging/installer/EduBotics.iss` (the task, the rule, its removal), the engine lock (one
  pure-Python QR package, hashed — `segno` has a `py3-none-any` wheel, P35),
  `native/tests/test_robot_login.py`, `test_robot_login_lockstep.py`, `test_front_lan_zone.py`,
  `test_pairing.py`, `docs/NATIVE-IT-NETZWERK.md`, `docs/NATIVE-IPAD-CHECKLIST.md`,
  `MGR/src/pages/SystemPage.js` (RC-6's iPad card and the frozen maintenance controls on a lan page)
  and its test
- **files.mustNot** `RAS/pi_agent/**`, `MGR/src/features/piAuth/**`, `MGR/src/utils/rosConnectionManager.js`,
  `RAS/cloud_training_api/**`
- **testCommands** T-NATIVE (the four files), T-REACT
- **acceptance** (1) Without the policy the port is closed. (2) With it: no session → 401
  `login_required` on every protected path, an unknown path included; no answer carries the code
  `unclaimed`; a ticket the cloud accepts sets the cookie with the Pi's TTL rule; a refused ticket is
  `ticket_rejected`; the cloud unreachable is 503 `cloud_unreachable`. (3) The host cookie is
  worthless on the lan listener and the robot-session cookie on the local one. (4)
  **`test_pairing.py`**: `/auth/session` with a valid ticket and NO pairing cookie → 401
  `pair_required`; `GET /pair/<wrong>` → 403 and no cookie; `GET /pair/<secret>` → the cookie and a
  303; after `pairing/rotate` the old cookie is refused and every lan session is gone; the secret is
  in no log line; ten wrong secrets from one address are rate-limited. (5)
  **`test_front_lan_zone.py::test_a_session_is_refused_from_another_address`**: a session created
  from address A answers 401 from address B on `/api/system/status`, at the `/rosbridge` upgrade and
  on `/video/stream`. (6) **Every maintenance route, `POST /update` and `POST /firmware/update` answer
  403 `local_only` with `MAINTENANCE_AT_PC_DE` for a student's, a teacher's and an admin's lan
  session**; `GET /update/check` answers `update_available: false` on the lan listener whatever the
  cloud says; the same routes work in the local zone. (7) `/auth/claim` and `/auth/setup-code` do not
  exist. (8) A PC window and an iPad session both receive the same `/task/status` stream; the second
  token push shows the SPA's existing take-over state. (9) Cookie name, TTLs and caps equal
  `pi_auth.py`'s while that file exists (lockstep test). (10) The lan listener is exclusive
  (`listen_exclusive`), and a second station of another account that cannot bind `LAN_PORT` reports
  `lan_mode: {enabled: true, url: null}` with a German reason instead of failing. (11) The installer
  script's rule has exactly the five scopes above and the uninstall section removes it
  (`test_packaging_shape.py`). (12) The IT sheet states: the port; plain HTTP and its residuals as
  they are (an attacker on that network can read and change what an iPad sends and receives, a cloud
  login typed there included; a photographed code can be passed on until it is rotated); that Wi-Fi
  client isolation or a VLAN between the iPads and the PC breaks the feature; a DHCP reservation for
  the PC (the address is in the page's origin: a new address means a new login and lost local
  drafts); the egress hosts; the Media Feature Pack on N editions; the pilot's Smart App Control and
  AppLocker rule. (13) The checklist document lists every defect with the screen width; none is fixed
  here (O2). It has, beside research/04's rows: a copy button on the HTTP origin (`navigator.clipboard`
  is undefined there — guarded since C4-02), the camera stream after 30 minutes and after a tab
  switch, the WebSocket after the iPad slept, the login after seven days without use (Safari clears
  script-writable storage then — PLAUSIBLE, WebKit), and the wording of `piAuth.js`'s two texts that
  say „Pi".
- **Failing tests** `native/tests/test_front_lan_zone.py::test_the_listener_exists_only_under_the_policy`
  and `native/tests/test_pairing.py::test_a_ticket_without_pairing_is_refused`.
- **risk** high · **lenses** correctness, delivery, regression
""")

# ---------- C7-06 ----------
d.rep("""  directory, its tests and their run in `python-tests` stay untouched and the lockstep test keeps
  reading `pi_auth.py`. Adds `RAS/tests/test_legacy_client_contract.py`.""",
"""  directory, its tests and their run in `python-tests` stay untouched and the lockstep test keeps
  reading `pi_auth.py`. **The fence that keeps 2.41.x clients working is NOT added here any more**: it
  is C4-00's (`RAS/tests/test_legacy_client_contract.py`, recorded from the `v2.41.3` tag — F-9), and
  it must be green before and after this package. Also here (F-10, owner R15): every Dependabot entry
  of a directory this package deletes from `main` leaves `.github/dependabot.yml` — the
  `target-branch: release/2.41` entries stay, they read the branch. And (F-32): the released images of
  the frozen fleet are never cleaned away — `tools/docker-hub-cleanup.sh` and the GHCR retention keep
  every released `2.41.x` tag of the eight repositories (`-opi` included) for as long as
  `release/2.41` lives; `docs/deploy/DEPLOY.md` says so and a test holds the script's keep pattern.""")
d.rep("""- **dependsOn** C7-02 (the update channel exists), C7-05 (the upload-first notice and the switch
  guide have shipped: schools were told before anything is removed) · **externalGates** `TRIAL-PASSED`""",
"""- **dependsOn** C7-02 (the update channel exists), C7-03 (the iPad screen mode is in the first
  release by the owner's decision, and its lockstep with `pi_auth.py` must have been proven against
  the source before `pi_agent/` can be deleted — F-4), C7-05 (the upload-first notice and the switch
  guide have shipped: schools were told before anything is removed), C5-10 (the trial protocol the
  gate `TRIAL-PASSED` is judged by). C7-04 (the cloud-host build) is independent of this package in
  both directions. · **externalGates** `TRIAL-PASSED`""")
d.rep("""  `.github/workflows/ci.yml`, `.github/scripts/**` for the deleted jobs, `tools/docker-hub-cleanup.sh`,
  `tools/modal-cleanup.sh` (untouched), `RAS/tests/**`, `SRV/test/**` only for path changes""",
"""  `.github/workflows/ci.yml`, `.github/scripts/**` for the deleted jobs, `.github/dependabot.yml` (the
  deleted directories' entries), `tools/docker-hub-cleanup.sh` (the keep rule for released `2.41.x`
  tags only), `tools/modal-cleanup.sh` (untouched), `docs/deploy/DEPLOY.md` (the retention paragraph),
  `RAS/tests/**`, `SRV/test/**` only for path changes""")
d.rep("""- **acceptance** (1) `test_legacy_client_contract.py` (JSON fixtures of every request a 2.41.x GUI, Pi
  agent and React build makes to the cloud: `/version`'s old keys, `/pi/tickets`,
  `/pi/tickets/redeem`, the 40 any-origin bearer routes, the OMX trajectory tag) passes before and
  after.""",
"""- **acceptance** (1) C4-00's `test_legacy_client_contract.py` (request and response shapes of every
  cloud route a 2.41.x GUI, Pi agent and React build uses, the recorded Cloud-Inferenz exchange, the
  2.41.x page's Supabase columns) passes before and after, with its fixtures untouched; no
  Dependabot entry names a directory that no longer exists on `main`; the cleanup script's dry run
  over a list that holds `2.41.3`, `2.41.3-dirty` and `latest` keeps the first.""")

# ---------- C7-11 ----------
d.rep("""  it as the long form; cite `SPEC-DECISIONS.md`'s answers where a rule rests on one (Q-C3: no data
  import; Q-C4: the update key; Q-C6: no activation rollback; Q-C7: maintenance on a lan session).""",
"""  it as the long form; cite `SPEC-DECISIONS.md`'s answers where a rule rests on one (Q-C3: no data
  import; Q-C4 and R11: the two update keys; Q-C6: no activation rollback; R6: a V1 without a leader;
  R7: the end with a dead robot tier; R8: kit state per PC; R9: the rest pose outside the contract
  hash; R10: the unsigned pilot's preconditions and the interpreter's two stages; R12: pairing and
  maintenance at the PC only, which replaced Q-C7; R14: no rosbridge call time limit).""")
d.rep("""  interpreter; the ask-first list carries the five new items of Appendix 3 C5.""",
"""  interpreter; the ask-first list carries the new items of Appendix 3 C5.""")
d.save()
