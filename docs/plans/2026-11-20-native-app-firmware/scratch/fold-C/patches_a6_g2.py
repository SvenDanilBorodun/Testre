import sys; sys.path.insert(0, 'scratch/fold-C')
from foldlib import Doc
d = Doc('SPEC-C-appendix-wp-phase6-7.md')

# ---------- C7-01 ----------
d.rep("""- **Summary.** `native/packaging/build.ps1` stages the app: the embeddable CPython 3.13 (URL and
  sha256 pinned in `native/packaging/python.pin`), `site\\` from the lock
  (`pip install --require-hashes --only-binary :all: --target`), compiled `.pyc`, the source trees
  named by `native/engine/edubotics_sources.py`, the React student build, the trimmed JDK, the
  firmware, `VERSION`, the licence files and generated third-party lists.""",
"""- **Summary.** `native/packaging/build.ps1` stages the app into ONE versioned directory,
  `app-<version>\\`: the interpreter of the ACTIVE stage of `native/packaging/python.pin` (C4-01; owner
  R10: python.org's PSF-signed embeddable 3.13.17 for every unsigned build, the python-build-standalone
  3.13.x for the first signed release and after — the build refuses the other pairing), three site
  directories filled with `pip install --require-hashes --only-binary :all: --target` from their locks
  (`site\\` engine, `site-capture\\` capture, `site-host\\` host — the host's with W5's one exception for
  `proxy-tools`, C4-12), compiled `.pyc`, the source trees named by
  `native/engine/edubotics_sources.py`, the React student build (`REACT_APP_MODE=student`,
  `REACT_APP_ALLOWED_POLICIES=act`, the cloud and Supabase URLs, `REACT_APP_BUILD_ID` → its
  `version.json`) with the `web-manifest.json` the station serves from, the trimmed JDK, the firmware,
  `VERSION`, the licence files and generated third-party lists.
  **The Visual C++ runtime ships app-locally (F-7).** torch 2.7.0 loads `msvcp140.dll`,
  `vcruntime140.dll` and `vcruntime140_1.dll` from the system; the embeddable zip carries no
  `msvcp140.dll` and the torch wheel bundles none (CONFIRMED by round 1 on the zip and the wheel's
  listing); a per-user installer cannot run `vc_redist`. So the build copies the runtime DLLs the
  stage needs — the exact list is the result of the import walk below, expected `msvcp140.dll`,
  `msvcp140_1.dll`, `msvcp140_2.dll`, `concrt140.dll`, `vcruntime140.dll`, `vcruntime140_1.dll` —
  next to `python.exe`, from Microsoft's redistributable directory of the build runner's Visual
  Studio, and only when each file's Authenticode signer is Microsoft AND its sha256 is in
  `native/packaging/vcruntime.pin` (a runner-image update that changes a file stops the build until
  the pin is moved on purpose). They are listed in the third-party notices. That Microsoft's terms
  allow shipping these files with an application is PLAUSIBLE and joins the licence review's record.
  `native/tests/test_stage_imports.py` walks the import table of EVERY PE in the stage (`pefile`) and
  fails on an import that resolves neither inside the stage nor to a DLL on a short named list of
  Windows system libraries. GitHub's Windows runners carry Visual Studio, so a green `--selftest`
  there proves nothing about this: the proof is that static test plus one run on a clean Windows 11
  image without the redistributable (`SCHOOL-PC`).""")

d.rep("""  **Launcher and installers.** `native/packaging/launcher/EduBotics.c` is a small launcher
  (`pythonw -I -m edubotics_host`, an AppUserModelID of its own).""",
"""  **Launcher, versioned directories and installers.** `native/packaging/launcher/EduBotics.c` is a
  small launcher (an AppUserModelID of its own) at the install root: it reads the pointer file
  `current.txt` (one line: a version) and starts `app-<version>\\python\\pythonw.exe -I -m
  edubotics_host`. An install or update UNPACKS a new `app-<version>\\` beside the running one and
  replaces the pointer last (F-28): nothing is replaced under a running process, the previous
  version stays as the rollback, and at most two versions are kept. On the first start of a new
  version the launcher runs its `--selftest` once; when that fails it writes the pointer back, starts
  the previous version and says so in German. A child that Windows refuses to create because of an
  application-control policy (PLAUSIBLE error codes: `ERROR_ACCESS_DISABLED_BY_POLICY`,
  `ERROR_SYSTEM_INTEGRITY_POLICY_VIOLATION`; recorded on `SCHOOL-PC`) is reported as
  `POLICY_BLOCK_DE` („Windows hat EduBotics blockiert (Smart App Control oder eine Richtlinie der
  Schule). Bitte die IT bitten, EduBotics über das Installationspaket für alle Benutzer
  einzurichten."), never as a silent exit.""")
d.rep("""  `EduBotics_Setup_Machine.exe` (admin, into `{autopf}\\EduBotics Station`, writes the policy key's
  defaults, offers the task „iPad als Bildschirm erlauben").""",
"""  `EduBotics_Setup_Machine.exe` (admin, into `{autopf}\\EduBotics Station`, writes the policy key's
  defaults — **always `UpdateMode = managed`**: a standard user cannot run the machine installer
  (F-31) —, creates the kit root `%ProgramData%\\EduBoticsStation\\kit` with its ACL (Appendix 4 B6,
  owner R8), grants the sandbox's package SID read and execute on the runtime directories
  (`win_acl.grant_runtime`, C6-03), offers the task „iPad als Bildschirm erlauben"). The script runs
  in **64-bit install mode** (`ArchitecturesAllowed=x64compatible`,
  `ArchitecturesInstallIn64BitMode=x64compatible`): the policy key is read by a 64-bit Python and must
  not land under `WOW6432Node`. Uninstalling the per-machine channel removes the firewall rule and
  the policy key. **Inno Setup's licence terms are read and the result recorded before the first
  installer leaves the owner's hands** (owner R11; gate `OWNER-INNO-LICENCE`: who read which licence
  text when, and what was bought if its terms for commercial use ask for it).""")
d.rep("""`sign.ps1` signs every PE when `EDUBOTICS_SIGN_CMD` is set and says so when it is not
  (pilot builds are unsigned, PLAN §2.2).""",
"""`sign.ps1` signs every PE — ours and third-party, after the parity hash is taken, with an RFC 3161
  timestamp — when `EDUBOTICS_SIGN_CMD` is set and says so when it is not.
  **Pilot builds are unsigned, and that has preconditions (owner R10; F-27).** Smart App Control in
  enforcement mode blocks unknown unsigned code outright, and AppLocker's default rules let a
  standard user run programs only from Windows and Program Files (PLAUSIBLE, Microsoft's pages as
  read by the reviewer's agent). So: (1) the pilot rule is written into the IT sheet and
  `docs/NATIVE-SCHOOL-PC.md` — Smart App Control off or in evaluation; on a PC with AppLocker only
  the per-machine installer — and each pilot PC's Smart-App-Control and application-control state is
  RECORDED there before the install; (2) an UNSIGNED installer reads the Smart-App-Control state
  itself at start and refuses under enforcement with `SAC_BLOCKS_PILOT_DE` („Auf diesem PC ist „Smart
  App Control“ aktiv. Diese Testversion ist noch nicht signiert und kann hier nicht laufen. Bitte die
  IT ansprechen.") instead of installing an app that cannot start; (3) `EduBotics.exe --selftest`
  imports EVERY compiled module of every site directory — not only the recorder's closure —, so one
  blocked `.pyd` is found at install time and named with `POLICY_BLOCK_DE`. Long term: Microsoft's
  Artifact Signing once the legal entity exists; its identity validation takes weeks, which
  `docs/deploy/NATIVE-RELEASE.md` records as a lead time.""")

d.rep("""- **dependsOn** C5-07, C5-08, C6-04 · **externalGates** `B-PROTOCOL-FREEZE` (spec B's B18), `B-S7`,""",
"""- **dependsOn** C4-12 (the host the launcher starts), C5-03 (the collision recovery's engine half),
  C5-04 (the orderly end), C5-07, C5-08, C6-04 — F-4: revision 3's list let this package build an app
  without its window host, without a way out of a board collision latch and without the owner-decided
  end. **Not a dependency but a named release condition:** C5-09 (the V1 pictures).
  · **externalGates** `OWNER-INNO-LICENCE` (owner R11), `B-PROTOCOL-FREEZE` (spec B's B18), `B-S7`,""")
d.rep("""- **files.may** `native/packaging/**`, `native/engine/edubotics_station/firmware_allowlist.py`
  (generated), `.github/workflows/native-build.yml`, `.github/workflows/release.yml`, `VERSION`,
  `native/host/edubotics_host/version.py`, `.github/scripts/third_party_python_notices.py`,""",
"""- **files.may** `native/packaging/**` (`vcruntime.pin`, `launcher/`, the installer script among it),
  `native/engine/edubotics_station/firmware_allowlist.py` (generated),
  `native/host/edubotics_host/selftest.py`, `texts_de.py`, `native/tests/test_stage_imports.py`,
  `native/tests/test_selftest.py`, `docs/NATIVE-SCHOOL-PC.md` (this package's rows),
  `.github/workflows/native-build.yml`, `.github/workflows/release.yml`, `VERSION`,
  `native/host/edubotics_host/version.py`, `.github/scripts/third_party_python_notices.py`,""")
d.rep("""- **acceptance** (1) The per-user installer runs to the end as a standard user with no elevation
  prompt (`native-build` runs it as the standard user and starts `EduBotics.exe --selftest`, which
  imports the recorder closure, starts and stops the station, and exits 0). (2) The per-machine
  install runs the same self-test for a standard user from Program Files.""",
"""- **acceptance** (1) The per-user installer runs to the end as a standard user with no elevation
  prompt (`native-build` runs it as the standard user and starts `EduBotics.exe --selftest` FROM THE
  INSTALLED LOCATION, which: imports every compiled module of the three site directories, each in its
  own interpreter environment; checks that the window's renderer is `edgechromium`; starts and stops
  the station; **runs one Python and one Java program in the sandbox** (the broker's self-test, C6-03
  — in the per-user layout that proves the package-SID grant); exits 0). (2) The per-machine install
  runs the same self-test for a standard user from Program Files. `test_selftest.py`: with one `.pyd`
  made unloadable the self-test exits non-zero and prints `POLICY_BLOCK_DE` naming the module; with
  the sandbox's runtime grant removed it reports `SANDBOX_UNAVAILABLE_DE` and still exits 0 for the
  rest (text programs are refused on that PC, the app runs).""")
d.rep("""(6) Uninstall removes the install directory
  only; it asks before it deletes the data root, default no, and then deletes exactly
  `%LOCALAPPDATA%\\EduBoticsStation`.""",
"""(6) Uninstall removes the install directory
  only; it asks before it deletes the data root, default no, and then deletes exactly
  `%LOCALAPPDATA%\\EduBoticsStation` of the uninstalling account; the per-machine uninstaller also
  removes the firewall rule and the policy key and asks separately (default no) before it deletes the
  kit root `%ProgramData%\\EduBoticsStation`.""")
d.rep("""(10) `docs/KNOWN-ISSUES.md` names the
  licence review as an open condition of any non-pilot distribution (owner Q-C10).""",
"""(10) `docs/KNOWN-ISSUES.md` names the
  licence review as an open condition of any non-pilot distribution (owner Q-C10), with the VC++
  runtime's redistribution terms and Inno Setup's licence among its items. (11)
  `test_packaging_shape.py`: the installer script is in 64-bit install mode; the per-machine variant
  writes `UpdateMode = managed` and its uninstall section removes the rule and the key; the stage has
  exactly the three site directories and each holds one `cv2` provider at most (`opencv-python` in
  `site-capture`, `opencv-python-headless` in `site`, none in `site-host`); **signing off ⇔ the
  `pilot` interpreter, signing on ⇔ the `signed` one** (both other pairings stop the build); an
  unsigned build contains the Smart-App-Control check and a signed one does not. (12)
  `test_stage_imports.py` passes on the staged tree, and fails when `msvcp140.dll` is removed from it.
  (13) The install is versioned: after installing 3.1.1 over 3.1.0 both `app-3.1.0\\` and `app-3.1.1\\`
  exist, `current.txt` names 3.1.1, and a third version removes the oldest; with the new version's
  self-test made to fail, the launcher starts 3.1.0 again and the pointer names it. (14) On a clean
  Windows 11 without the VC++ redistributable and with Smart App Control in evaluation mode, both
  installers' self-tests pass (`SCHOOL-PC`; recorded in `docs/NATIVE-SCHOOL-PC.md` with the PC's
  Smart-App-Control and AppLocker state).""")
d.save()
