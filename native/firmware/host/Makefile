# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
#
# Host checks of the board protocol's C codec (spec B, B01). The tests build the same
# binary themselves (hostbuild.py); this file is for running them by hand.
#   make vectors   the shared vectors (codec_v0.json): prints "N cases, M mismatches"
#   make unit      CRC check value, the IPC and serial bounds, the golden PROBE
#   make robust    10^6 seeded streams; compare the digest with robust_streams.py
#   make fuzz      libFuzzer: needs a clang with libFuzzer (use fuzz/run_fuzz_container.sh on macOS)

CC ?= cc
CFLAGS := -std=c11 -O1 -g -Wall -Wextra -Werror -fsanitize=address,undefined
BUILD := build
CORE := ../core
VECTORS := ../../protocol/vectors/codec_v0.json
SRC := $(CORE)/bp_frame.c $(CORE)/generated/bp_msgs.c generated/bp_flat.c
INC := -I $(CORE) -I generated
export UBSAN_OPTIONS := halt_on_error=1:print_stacktrace=1

.PHONY: vectors unit robust fuzz clean

$(BUILD)/bp_host: bp_host.c $(SRC) $(CORE)/bp_frame.h $(CORE)/generated/bp_msgs.h $(CORE)/generated/bp_codes.h
	mkdir -p $(BUILD)
	$(CC) $(CFLAGS) $(INC) $(SRC) bp_host.c -o $@

vectors: $(BUILD)/bp_host
	$(BUILD)/bp_host vectors $(VECTORS)

unit: $(BUILD)/bp_host
	$(BUILD)/bp_host unit

robust: $(BUILD)/bp_host
	$(BUILD)/bp_host robust $(VECTORS) 0xB01 1000000

$(BUILD)/fuzz_frame: fuzz/fuzz_frame.c $(SRC)
	mkdir -p $(BUILD)
	clang -std=c11 -O1 -g -fsanitize=fuzzer,address,undefined -fno-sanitize-recover=undefined $(INC) \
		$(SRC) fuzz/fuzz_frame.c -o $@

fuzz: $(BUILD)/fuzz_frame
	mkdir -p $(BUILD)/corpus
	$(BUILD)/fuzz_frame -runs=10000000 $(BUILD)/corpus

clean:
	rm -rf $(BUILD)
