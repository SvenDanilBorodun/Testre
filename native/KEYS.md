# Key custody — the owner's keys for the native arm kit

The runbook for every signing key of the native product (spec B, B03; owner Q-B3, R2; D-B12, D-B13,
D-B19). Spec C adds the app update key's procedure in its own section below. English, like every bench document.

## The keys

| Key | Algorithm | Signs | First needed | Public half |
|---|---|---|---|---|
| Firmware release key | ECDSA P-256 | pilot firmware images (`sign_release.sh --channel pilot`, B10) | public half at B10 (gate `OWNER-KEYS`), first signature at gate `PILOT-FW-1` | `native/firmware/keys/release_pub.pem` |
| Provisioning-authority key | ECDSA P-256 | the board's single-use passthrough challenge, for a servo swap on an assembled kit (B10, B11) | B10 / B11 | `native/firmware/keys/provision_authority_pub.pem` |
| App update-manifest key | Ed25519 | the native app's update manifest (spec C, C7-02, gate `OWNER-UPDATE-KEY`) | spec C | spec C decides |
| Bench key | ECDSA P-256 | P7's update images | `native/bench/images.sh p7` | never committed |

The first three are the owner's, held offline. The bench key lives for one build: `images.sh p7` makes it
outside the repository, signs that image's updates with it and deletes it; it is never a release key and never
signs a pilot. In that image it is the provisioning authority too.

**No kit is set up for good before the two public halves of the firmware keys are committed** (B11): the `prod` image carries a
scratch key until then, and a kit with it takes no update and opens for no servo swap (`native/bench/KIT-ASSEMBLY.md`;
`flash_image.py --kit` refuses it).

B03 needs none of them: `diag` and `bench` images are flashed unsigned by esptool (owner R2), and
`build.sh --scratch-key` compiles a throwaway public key whose private half is never written (it
exists only inside a pipe); `sign_release.sh` refuses such an image.

## What the keys protect — and what they do not

The firmware checks a signature when an update is installed, never at boot (owner R2): the running
app verifies a DFU image against the key compiled into itself, so an update that arrives through our
own tools is ours. The passthrough key keeps the student app from re-provisioning a servo. Neither
protects against a USB attacker with esptool: without secure boot (which burns eFuses, owner Q4) an
ESP32 can be re-flashed by anybody holding the cable. That is accepted.

## Generating a key (the owner, on his own machine, network off)

```bash
openssl ecparam -name prime256v1 -genkey -noout | openssl ec -aes256 -out <medium>/<name>.pem
openssl ec -in <medium>/<name>.pem -pubout -out <name>_pub.pem
```

`openssl ec -aes256` asks for a passphrase; the private key never exists unencrypted on disk. Only
the public half (`…_pub.pem`) leaves the medium: it is committed verbatim under
`native/firmware/keys/` (`test_native_keys.py` holds that folder to these two P-256 public keys).
The firmware compiles the public point as ESP-IDF's verifier reads it — the raw 64-byte X‖Y, which
`build.sh` derives from the committed PEM; nobody converts it by hand.

## Storing a key

- On an encrypted medium that is mounted only while signing or provisioning. A second encrypted
  copy stored somewhere else is recommended; the owner decides.
- Never in the repository (`sign_release.sh` and `build.sh` refuse a key path inside the work tree,
  symlinks followed), never as a CI secret (`sign_release.sh` exits 2 under `CI` or `GITHUB_ACTIONS`,
  and no workflow names it), never on a cloud drive, in a container, on the build session's machine
  or in a log.

## Signing (D-B19)

The host's openssl signs with the key on its medium (it asks for the passphrase); `sig_der_to_raw.py`
turns the DER signature into r‖s; only the public key, the unsigned image and the raw signature
enter the pinned ESP-IDF container, where espsecure assembles the signed image and verifies it.
The key's path is used by one command and printed by none. The servo swap's signature is made the same way, by the provisioning tool
itself (`--transport board --authority-key <medium>/<name>.pem`), which refuses a key in any Git work tree. Host ECDSA signatures are randomised:
two signings of one image differ, so a signed file is kept until its upload is confirmed.

```bash
native/firmware/hat_a/sign_release.sh --channel bench --image native/firmware/hat_a/build/bench/edubotics_hat_a.bin \
    --key <medium>/bench_key.pem
native/firmware/hat_a/sign_release.sh --self-test   # throwaway keys only; proves the path end to end
```

### A pilot firmware (the release key; the owner)

`tools/fwsign.py` refuses with exit code 3, before the key is used, unless the image is a `prod` image with both committed
public keys, passed every check of `build.sh`, and is newer than every firmware signed in this repository, by 100 build
numbers at most: a board that has taken a number never goes back below it. It must have been built from the very commit
that is checked out, with nothing under `native/` changed since, so **sign before you commit anything else**, and commit the
SIGNED-MANIFEST.json before the next one. And it refuses as long as `tools/pilot_gate.py` has a condition open: the owner's
answer `OWNER-FW-CI` is on file, no value waits for a bench any more (`native/bench/unmeasured.json` is empty), P7 and the HIL
checklist are signed off by records that lie in the repository, whole, and P7's met the very update this firmware has
(`tools/update_ground.py`), the protocol is frozen. A part that needs a condition of its own adds one line there. What is
signed is the script's own copy, taken before anything is checked: a build in the other terminal changes nothing.

```bash
cd native/firmware/hat_a
./build.sh --variant prod --check-repro --map-check --check-key --qemu-vectors --qemu-board
# mount the medium
./sign_release.sh --channel pilot --image build/prod/edubotics_hat_a.bin --key <medium>/release_key.pem
# unmount it; commit native/firmware/releases/<n>/SIGNED-MANIFEST.json; run the upload command it printed
./sign_release.sh --print-upload <n>      # the same command again
./sign_release.sh --upload-done <n>       # deletes the kept file: only after the upload
```

The kept file is the only one whose signature the manifest names. The installer's build checks the download with
`edubotics_boardproto/fwcheck.py`, the check the script has made itself.

## Rotation

The verification key lives in the app only (owner R2), so a signed update can carry a new key: image
N, signed with the old key, compiles the new public half; every image after it is signed with the
new key. Commit the new public half in the same change that builds image N. `sign_release.sh` does not sign image N
yet: it checks every signature against the key inside the image. Teaching it that one case belongs to the first rotation.

## Loss or compromise

- Release key lost: no new pilot firmware can be installed over DFU on boards that trust it; boards
  can still be re-flashed over USB with esptool (a kit visit). Generate a new key and plan the
  re-flash; B10 records the procedure.
- Release key compromised: an attacker could sign firmware our tools would install. Rotate at once
  (a signed update carrying a new key), then treat the old key as hostile.
- Provisioning-authority key: as above for the passthrough; a new public half needs a firmware
  release that compiles it.

## App update-manifest key (spec C)

Reserved for spec C's signing procedure (C7-02, gate `OWNER-UPDATE-KEY`). The custody rules above
apply to it unchanged.
