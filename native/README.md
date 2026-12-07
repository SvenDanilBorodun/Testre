# native/ — the native arm kit (firmware and arm link)

Everything of the native product lives here (spec B, decision D-B1): the board protocol, the
firmware of the Waveshare Bus Servo Driver HAT (A), the arm-link process, the bench tools and the
Windows spikes. Spec C adds its own siblings later. Every test of `native/` lives in
`robotis_ai_setup/tests/test_native_*.py`, so CI's `python-tests` job runs it without a
`ci.yml` change (D-B2).

## protocol/ — one source of the wire (B01)

| Path | What |
|---|---|
| `bp_schema.py` | The board protocol and the arm-link IPC as data: every message, field, size kind, ACK deadline, code and enumeration (appendix protocol §1–§4). |
| `render.py` | Renders the C codec, the Python codec and the vectors from the schema. `--check` exits 1 on any drift and on a changed frozen layout. |
| `edubotics_boardproto/` | The Python package (stdlib only; shipped in the app): `frame.py` (COBS, CRC-32, the stream decoder, the IPC body; hand-written), `_generated.py` and `codes.py` (generated). |
| `vectors/codec_v0.json` | The shared vectors both codecs must reproduce (generated). |
| `FROZEN-BOOTSTRAP.json` | The framing and the seven bootstrap layouts, frozen at B01 (written once by `render.py --freeze-bootstrap`). |
| `reference_paths.py` | The one place naming today's driver, bus, geometry, provisioning tool and `ClockMap` files (§8.8). |
| `fuzz/RUNS.md` | The libFuzzer runs. |

The protocol version under development is 1; it is frozen when `FROZEN-1.json` exists (B18).

## firmware/

| Path | What |
|---|---|
| `core/bp_frame.{h,c}` | The framing in portable C11 (hand-written; no ESP-IDF include). |
| `core/generated/` | `bp_msgs.{h,c}` (the message codec) and `bp_codes.h` (generated). |
| `host/` | Host checks: `bp_host.c` (vector runner, unit checks, seeded stream robustness), `robust_streams.py` (its Python twin), `hostbuild.py` (builds it for the tests), `Makefile`, `fuzz/` (the libFuzzer target and its container script). |

## Commands (from the repository root)

```bash
python3 native/protocol/render.py            # re-render after a schema change
python3 native/protocol/render.py --check    # what CI's tests also check
cd robotis_ai_setup && python3 -m unittest discover -s tests -p 'test_native_protocol_*.py' -v
native/firmware/host/fuzz/run_fuzz_container.sh frame 10000000   # local, Docker; not CI
```
