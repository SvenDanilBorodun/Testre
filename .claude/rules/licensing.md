---
paths:
  - "LICENSE"
  - "NOTICE"
  - "robotis_ai_setup/installer/assets/**"
  - "**/package.xml"
  - "physical_ai_tools/physical_ai_manager/package.json"
  - "physical_ai_tools/physical_ai_manager/scripts/write-third-party-licenses.mjs"
  - ".github/scripts/third_party_python_notices.py"
  - "physical_ai_tools/physical_ai_manager/public/fonts/**"
  - "tools/fonts/**"
  - "native/protocol/vectors/gen_guard_vectors.py"
  - "native/protocol/vectors/gen_kernel_vectors.py"
  - "robotis_ai_setup/tests/test_third_party_notices.py"
  - "robotis_ai_setup/tests/test_native_protocol_headers.py"
  - "native/host/edubotics_host/webview2_api*"
  - "native/packaging/THIRD_PARTY_NOTICES.txt"
  - "native/packaging/python-*-licenses.rst"
# Named in this rule but governed by another one: no load from these.
mentions:
  - "native/packaging/python.pin"
  - "robotis_ai_setup/tests/test_licence_headers.py"
  - "native/packaging/stage_host.py"
  - "native/packaging/webview2.pin"
  - "native/packaging/stage_app.py"
  - "native/tests/test_stage_app.py"
  - "native/engine/compat_ros/rclpy/VENDORED.md"
---

# licensing

_The licence files, manifests, generated licence lists, fonts. Loaded automatically when a file matching this rule's `paths:` is read, written or edited; the index is in the root `CLAUDE.md`._

## Repository topology

**Licensing: EduBotics' own code is proprietary, ROBOTIS-derived code stays Apache-2.0** (owner decision 2026-11-05). The licensor's legal form, address and contact are not settled yet: `LICENSE`, `NOTICE`, the EULA, `THIRD_PARTY_NOTICES.txt` and the installer's `AppCopyright` carry the German placeholders „[Anbieter – wird nach Klärung der Rechtsform ergänzt]", „[Anschrift – wird ergänzt]" and „[Kontakt-E-Mail – wird ergänzt]" until they are (the GPL/LGPL written source offer names no reachable contact until then). No release gate looks for the placeholders, by owner decision (2026-11-09): a tag ships them as they are, and they must be filled before the public launch (`docs/KNOWN-ISSUES.md`). `tests/test_third_party_notices.py` keeps personal contact data out of those files by its SHAPE only (`PERSONAL_DATA_PATTERNS`: a freemail address, a street and house number, a postcode and town, a court in a named town; each proven on invented examples), never by the data itself or a hash of it.
- **The licence files:**
  - root `LICENSE` and `NOTICE`;
  - the installer's German EULA `installer/assets/license.txt`, which licenses every binary we distribute;
  - `installer/assets/THIRD_PARTY_NOTICES.txt` (third-party list and the GPL/LGPL written source offer), plus `installer/assets/licenses/`: the SPDX texts it cites.

  All of them ship to `{app}`.

- **The manifests:** `physical_ai_server`'s and `physical_ai_interfaces`' `package.xml` declare both licences; the web app's `package.json` reads `SEE LICENSE IN ../../LICENSE`.
- **The shipped licence lists are GENERATED, never written by hand:**
  - `.github/scripts/third_party_python_notices.py`, run by `installer-build.yml` (W5's read-only build) in the PyInstaller interpreter, writes `{app}\gui\THIRD_PARTY_PYTHON.txt`;
  - `physical_ai_manager/scripts/write-third-party-licenses.mjs`, run by `npm run build`, writes the served `/third-party-licenses.txt`.

  Both fail the build on an empty result.
- **Somebody else's part in the native app's source tree keeps their notice, has their licence beside it, and is named in `robotis_ai_setup/tests/test_native_protocol_headers.py`**; every other source under `native/` carries ours. Two kinds: vendored byte for byte (`THIRD_PARTY`: rclpy's scheduler, `VENDORED.md`), and made by a tool out of their description (`GENERATED`: `webview2_api.py`, out of Microsoft's IDL by `stage_host.py`). The second may hold nothing but its two tables, in the tool's own form, with the digest the tool writes into `webview2.pin`: code of ours has no place under their notice. A new one of either kind joins that test, never its list of skipped folders.
- **The native app has a list of its own**, `native/packaging/THIRD_PARTY_NOTICES.txt`, in `licences\` of the app beside the EULA and one generated list for each of its two package folders (`stage_app.py::lay_licences`; numpy lies in both, in two versions). `native/packaging/python-3.13.18-licenses.rst` is CPython's own `Doc/license.rst` of `python.pin`'s version, byte for byte: the interpreter's `LICENSE.txt` names none of the libraries in it. A new pin needs its page. What no package manager knows is named in it by hand, and `test_stage_app.py::test_every_part_of_others_is_named` holds it to those two names, the ROS definitions of `native/engine/edubotics_idl/std/` and what the stage scripts fetch. The installer's `THIRD_PARTY_NOTICES.txt` is today's product's and the Pi's, and names nothing they do not carry.
- **Every font in `public/fonts` and `tools/fonts`** ships beside its OFL text (`test_licence_headers.py::FontLicences`). The two faces in `tools/fonts` are static instances of the teacher web's own Inter Tight, made by `tools/fonts/derive_inter_tight.py` (no outline changed; Inter Tight names no Reserved Font Name), for the kit PDFs that embed their glyphs (the safety poster), which the OFL permits.
