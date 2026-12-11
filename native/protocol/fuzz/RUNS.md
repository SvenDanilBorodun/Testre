# libFuzzer runs of the board protocol

One row per run of `native/firmware/host/fuzz/run_fuzz_container.sh` (local, Docker; never in CI,
owner Q-B1). The target `fuzz_frame` covers the stream decoder, every message decoder (each input
is also decoded directly as `[type][payload]` and wrapped into a valid frame), the IPC body and
COBS; anything accepted must re-encode to the bytes it came from (`fuzz_frame.c`). Seeds: every
frame, COBS encoding, IPC body and payload of `vectors/codec_v0.json`.

| Date | Command | Image | clang | Arch | Executions | Time | Seeds → corpus | Coverage | Result |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-07 | `native/firmware/host/fuzz/run_fuzz_container.sh frame 10000000` (libFuzzer `-seed=1`) | `ubuntu:24.04@sha256:168a88cc61bdd95c8f871e3903d4e0a525e340c2b28a70dadd6d1503ecc7c391` | Ubuntu clang 18.1.3 (1ubuntu1) | aarch64 | 10 000 000 | 247 s (40 485/s) | 489 seeds → 429 units, 133 KB (482 files in the corpus directory) | cov 438, ft 1882 | **no finding** (exit 0, peak RSS 488 MB) |

The harness was shown to catch a defect before this run: with the canonical-COBS check removed
from `bp_cobs_decode` (in a scratch copy), a seeded run aborted after 451 executions.
