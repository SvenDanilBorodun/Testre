---
paths:
  - "native/packaging/build.ps1"
  - "native/packaging/installers.ps1"
  - "native/packaging/sign.ps1"
  - "native/packaging/visual_studio.ps1"
  - "native/packaging/stage_app.py"
  - "native/packaging/app_source_parity.py"
  - "native/packaging/handed_on.py"
  - "native/packaging/fetch_firmware.py"
  - "native/packaging/release_gate.py"
  - "native/packaging/*.pin"
  - "native/packaging/THIRD_PARTY_NOTICES.txt"
  - "native/packaging/launcher/**"
  - "native/packaging/installer/**"
  - "native/engine/edubotics_sources.py"
  - "native/engine/edubotics_station/firmware_allowlist.py"
  - "native/engine/edubotics_proc/loaded.py"
  - "native/engine/edubotics_robot/self_test.py"
  - "native/capture/edubotics_capture/self_test.py"
  - "native/host/edubotics_host/selftest.py"
  - "native/host/edubotics_host/smart_app_control.py"
  - "native/ci/run_as_pupil.ps1"
  - "native/ci/read_setup_log.py"
  - ".github/workflows/native-build.yml"
  - "native/tests/test_stage_app.py"
  - "native/tests/test_stage_imports.py"
  - "native/tests/test_built_app.py"
  - "native/tests/test_packaging_shape.py"
  - "native/tests/test_fetch_firmware.py"
  - "native/tests/test_selftest.py"
  - "native/tests/test_robot_self_test.py"
  - "native/tests/test_installer.py"
  - "native/tests/test_installer_machine.py"
  - "native/tests/test_installed_app.py"
  - "native/tests/test_a_pc_with_a_fault.py"
  - "native/tests/tools/small_app.py"
  - "native/tests/tools/boxes.py"
  - "native/tests/tools/process_tree.py"
# Named in this rule but governed by another one: no load from these.
mentions:
  - "native/packaging/stage_base.ps1"
  - "native/packaging/stage_sandbox.py"
  - "native/packaging/stage_host.py"
  - "native/packaging/import_roots.py"
  - "native/engine/edubotics_proc/kit_calib.py"
  - "native/host/edubotics_host/__main__.py"
  - "native/host/edubotics_host/host.py"
  - "native/host/edubotics_host/texts_de.py"
  - "native/protocol/edubotics_boardproto/fwcheck.py"
  - "native/sandbox/edubotics_sandbox/win_acl.py"
  - "native/tests/tools/host_world.py"
---

# native-packaging

_Spec C, C7-01: the native app as one folder and two installers; what goes into it, its self-test, the launcher, updates beside a running app, signing, what holds a release back. Loaded automatically when a file matching this rule's `paths:` is read, written or edited; the index is in the root `CLAUDE.md`._

## The app is one folder, `app-<version>\`

- **`edubotics_sources.py::SHIPPED` is the one list of what the app has of the repository**, `NOT_SHIPPED` the rest with its reason, and every file of a folder in `DECIDED` is in exactly one of them: a new one nobody named stops the build and `test_stage_app.py`. A new module of a package that ships needs no entry. `app\` is laid out as the repository is, so `edubotics_sources.abspath` holds in both.
- **The sources come out of HEAD's own bytes, never out of the checkout** (`stage_app.py::lay_sources`): a Windows checkout has other line ends, and what is not committed stops the build. `app_source_parity.py` holds a stage and an installed app to HEAD, and the bytecode to its source, because Python itself does not compare it any more (`UNCHECKED_HASH`: an installer need not keep a file's date, and nobody can compile under Program Files).
- **`stage_base.ps1` stays as the proof uses it**: it writes where the sources lie on the machine that builds, and `stage_app.py::find_them` turns exactly those lines into paths beside the interpreter. No other line of a `._pth` may name a place of a machine.
- **What only a compiler reads is left out** (`ONLY_TO_BUILD_WITH`, `OF_THE_BASE`): about half of the bytes. A new suffix there is judged by the self-test on the installed app, never by a list of what „is not needed“. OpenCV's own FFmpeg goes too (`FILMS_OF_OPENCV`): cameras come through Windows, films through PyAV.
- **`msvcp140.dll` lies beside each interpreter** (`vcruntime.pin`): GitHub's machines have Visual Studio, so an app that runs there proves nothing for a pupil's PC. `test_stage_imports.py` walks the import table of every program instead, for each process by itself.
- The longest path of the app is held to what Windows leaves below the longest profile a recording fits in (`test_built_app.py`).

## The self-test (`edubotics_host/selftest.py`)

- **It judges a PC, and a person reads it**: German lines, `[TECHNIK]` lines, last one sentence that stands for itself, which the installer shows. No name of a person, a PC or a folder of theirs is in it, for a teacher sends it on.
- Every compiled file of both package folders is loaded, by Windows' own word (`edubotics_proc/loaded.py`): only 1260 and 4551 are „blocked by a policy“, everything else is a part that is missing or damaged. What loads more only when it is used is used once (`edubotics_robot/self_test.py`); a new package that does so gets its line there.
- **Window and programs need an account with a desktop.** Without one (`there_is_a_desktop`), and where this account's app runs, both are left out and said to be: the sandbox's own check empties the one sandbox folder of the account under a running lesson. The ordinary start is the window's test then, and a program's start its own (`native-sandbox.md`). It runs in a folder of its own, but for `DataRoot`: that one is the account's real folder, whose lock the window needs, so it is given back before. There is no second full test at a first start: on a PC that forgets its accounts at every logoff it would run in every lesson.
- „Shown“ is no proof of a page: a white one is shown as well. The window is in order when the page took the X (`Host._ask_page` logs it), and its script hears it only a moment after the page is there: until then the window asks by itself, and the self-test answers „Abbrechen“ and tries again.
- **An N edition of Windows (as sold in the EU) lacks Media Foundation, and nothing of the app is damaged then**: only the capture process's OpenCV may need it (`test_stage_imports.py::MEDIA`), its self-test asks first (`edubotics_capture/self_test.py`) and says its sentence.
- Programs that cannot run on a PC fail nothing: the app works, and says so.

## The installer (`installer/native_setup.iss`, compiled twice)

- **`current.txt` names the version that starts, and only the installer writes it, after the new version has tested itself on this PC**: in one step, flushed first (`WriteCurrent`). So an installation that is cut off anywhere leaves the old version starting, one that does not work here never starts, and the launcher has nothing to choose and nothing to put back. Never write into the folder that starts, also for the same version again: it becomes `app-<version>b`. The clean-up after a failure never touches the folder the line names. **„No line“ and „a line nobody can read now“ are two answers** (`ReadCurrent`): the line is read once, before anything is deleted, and a setup that cannot read it refuses. One setup runs at a time (`SetupMutex`).
- **Nothing of a running app is replaced**, so nobody is asked to close it and the Restart Manager is off. „Runs“ is asked of Windows (`Runs`: a program that runs cannot be opened for writing), in whatever session. One version before the current one stays until the next installation begins, so two lie on the disk at the most, and without room for the new one it says so before anything is written (`NeedsMB`, measured at the build). A refusal for want of room has already taken the version before, so nobody may promise that there is always one to go back to; the one that starts is never touched. To go back by hand, its name without `app-` is written into `current.txt`.
- The app's files are not in the uninstaller's list (`uninsneveruninstall`): it would grow with every update. The folders are deleted as they are.
- **Nothing is fetched during an installation**, WebView2 included: Windows 11 has it, and where it is missing the window says what the teacher does.
- Both share the sandbox's folder with its container by `win_acl`'s command, and the one for a PC makes the robot's folder by `kit_calib`'s: no access list stands in the script. Where the sharing fails the installation goes on: Python and Java do not run then, the self-test says so, and the app works. What the IT wrote into the policy key stays at an uninstall. Recordings and calibrations go only with a „Ja“; a silent removal (a program of the IT) asks nothing and keeps them, and what a „Ja“ could not delete is said. Where the IT has named the account's folder (`DataRoot`) nothing is asked, and which folders stay is said, those of other accounts too. **The uninstaller asks in its own code** (`CurUninstallStepChanged`): Inno Setup judges the `Check:` of an uninstall entry while it installs, so a question there comes at every installation and an old „Ja“ deletes without a word.
- The name a person sees is `texts_de.APP_DE` and nothing else has it: `handed_on.py` gives the launcher and the installer their names and sentences at the build. The WSL product is another one on the same PC: another AppId, folder and data root (`test_packaging_shape.py`).

## The launcher (`launcher/launcher.c`)

- It needs nothing but Windows' own libraries, because it speaks where the app does not start. It waits for the host: 0 and 3 are silent, every other code is asked about, and only a click opens the app again.

## Building, signing, releasing

- `native-build.yml` has no secret and publishes nothing. On a pull request that touches the installer, the launcher or what tries them it runs the small app's job alone, about ten minutes; its filter is held to what that job uses. The real app is tried by hand or on `spike/c7-**`. Its page speaks to an address that does not exist. **An artifact of this public repository is a publication**: the installers are kept only on demand, and not before the owner has decided on the licences.
- `release_gate.py` holds back a build of a tag: a value that waits for the bench, no firmware, a page without a cloud, another version. It is asked before anything is built.
- Whether a file is the board's firmware is for `fwcheck` alone to say; `fetch_firmware.py` hashes and verifies nothing itself, and `firmware_allowlist.py` is made by it.
- `sign.ps1` leaves a valid signature of a publisher alone and fails when one program is left without any. An unsigned build says so of itself (`app-<version>\build.json`), and then installer and host refuse a PC whose Smart App Control is on or evaluating (`smart_app_control.py`); what cannot be read decides nothing.
- `test_installer.py` installs a small app many times (`tools/small_app.py`), kills it at moments spread over the whole installation, fills a disk of its own and closes the window. A change of the script goes through it first.
