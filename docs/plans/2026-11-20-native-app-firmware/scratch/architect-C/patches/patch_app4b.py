from _p import Doc
a4 = Doc('SPEC-C-appendix-system-api.md')
a4.rep(
    r'''`firmware: {version, protocol, update_available}`, `wrist_camera: bool` | session |''',
    r'''`firmware: {version, protocol, update_available, embedded}` (`embedded` is false in a development build without the owner-signed pilot image; then no update is ever offered, C7-01), `wrist_camera: bool` | session |''')
a4.rep(
    r'''| new key `legacy_product` in `GET /status`; new `POST /legacy-product/ack` |''',
    r'''| new `POST /firmware/update` | — | C7-02: streams ONLY the one embedded image whose sha256 is in the allowlist generated from spec B's `SIGNED-MANIFEST.json`; refused while anything runs, without the German consent, or when the board's build number is not lower | maintenance |
| new key `legacy_product` in `GET /status`; new `POST /legacy-product/ack` |''')
a4.insert_before('## B1. Process tree', r'''**Revision 2 (2026-11-25).** The data root moved out of the WSL product's folder (B6); the import
routes are gone and the upload-first notice's key and route are in (B4, owner Q-C3); maintenance on a
lan session is decided (Q-C7); the firmware route and the `embedded` flag follow spec B's pilot
artefact (SPEC-B §8.1).
''')
a4.save()
