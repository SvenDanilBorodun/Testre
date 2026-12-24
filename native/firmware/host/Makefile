# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
#
# Host checks of the firmware core (spec B, B01, B07a, B07 and B08). The tests build the same binaries
# themselves (hostbuild.py); this file is for running them by hand.
#   make vectors   the shared vectors (codec_v0.json): prints "N cases, M mismatches"
#   make unit      CRC check value, the IPC and serial bounds, the golden PROBE
#   make robust    10^6 seeded streams; compare the digest with robust_streams.py
#   make guards    the guard vectors (vectors/guards/*.json, sm_decode) and the codec's API rules,
#                  built with the default char and with -funsigned-char
#   make fuzz      libFuzzer: needs a clang with libFuzzer (use fuzz/run_fuzz_container.sh on macOS)
#   make core      the board core on a recording HAL and a fake bus (B03), diag variant: boots it and
#                  prints what it put on the bus and the link (core_harness.c lists its scenario commands)
#   make kernel    the kernel's vector families (vectors/executor/*.json, B08), in a build without and
#                  one with BP_TRACKER, each also with -funsigned-char, plus the 2 000-sequence closed loop

CC ?= cc
CFLAGS := -std=c11 -O1 -g -Wall -Wextra -Werror -fsanitize=address,undefined
BUILD := build
CORE := ../core
VECTORS := ../../protocol/vectors/codec_v0.json
SRC := $(CORE)/bp_frame.c $(CORE)/generated/bp_msgs.c generated/bp_flat.c
INC := -I $(CORE) -I generated
export UBSAN_OPTIONS := halt_on_error=1:print_stacktrace=1

GUARD_SRC := $(CORE)/fbus.c $(CORE)/guards.c guard_vectors.c
GUARD_DEPS := $(GUARD_SRC) $(CORE)/fbus.h $(CORE)/guards.h $(CORE)/generated/bp_arm_spec.h $(CORE)/generated/bp_codes.h
GUARDS := ../../protocol/vectors/guards
GUARD_FAMILIES := reg40_span probe status_bits fbus edge edge_gate wrong_way clamp seed band

KERNEL_SRC := $(CORE)/generated/bp_msgs.c $(CORE)/fbus.c $(CORE)/busio.c $(CORE)/executor.c $(CORE)/generator.c \
	$(CORE)/tracker.c $(CORE)/watchdog.c kernel_vectors.c
KERNEL_VECTORS := ../../protocol/vectors/executor

CORE_SRC := $(CORE)/bp_frame.c $(CORE)/generated/bp_msgs.c $(CORE)/fbus.c $(CORE)/guards.c $(CORE)/busio.c \
	$(CORE)/probe.c $(CORE)/diag.c $(CORE)/monitor.c $(CORE)/board.c core_harness.c

.PHONY: vectors unit robust guards fuzz core kernel clean

$(BUILD)/bp_host: bp_host.c $(SRC) $(CORE)/bp_frame.h $(CORE)/generated/bp_msgs.h $(CORE)/generated/bp_codes.h
	mkdir -p $(BUILD)
	$(CC) $(CFLAGS) $(INC) $(SRC) bp_host.c -o $@

vectors: $(BUILD)/bp_host
	$(BUILD)/bp_host vectors $(VECTORS)

unit: $(BUILD)/bp_host
	$(BUILD)/bp_host unit

robust: $(BUILD)/bp_host
	$(BUILD)/bp_host robust $(VECTORS) 0xB01 1000000

$(BUILD)/guard_vectors: $(GUARD_DEPS)
	mkdir -p $(BUILD)
	$(CC) $(CFLAGS) -DBP_HOST_BUILD -I $(CORE) $(GUARD_SRC) -o $@

$(BUILD)/guard_vectors_uchar: $(GUARD_DEPS)
	mkdir -p $(BUILD)
	$(CC) $(CFLAGS) -funsigned-char -DBP_HOST_BUILD -I $(CORE) $(GUARD_SRC) -o $@

guards: $(BUILD)/guard_vectors $(BUILD)/guard_vectors_uchar
	for bin in $(BUILD)/guard_vectors $(BUILD)/guard_vectors_uchar; do \
		for f in $(GUARD_FAMILIES); do $$bin $$f $(GUARDS)/$$f.json || exit 1; done; \
		$$bin sm_decode && $$bin unit || exit 1; \
	done

$(BUILD)/kernel_vectors_%: $(KERNEL_SRC) $(wildcard $(CORE)/*.h) $(wildcard $(CORE)/generated/*.h)
	mkdir -p $(BUILD)
	$(CC) $(CFLAGS) $(if $(findstring uchar,$*),-funsigned-char) -DBP_HOST_BUILD \
		-DBP_TRACKER=$(if $(findstring tracker,$*),1,0) -I $(CORE) $(KERNEL_SRC) -o $@

kernel: $(BUILD)/kernel_vectors_plain $(BUILD)/kernel_vectors_plain_uchar $(BUILD)/kernel_vectors_tracker \
		$(BUILD)/kernel_vectors_tracker_uchar
	for bin in $(BUILD)/kernel_vectors_plain $(BUILD)/kernel_vectors_plain_uchar; do \
		for f in stop read_fail setpoint_validate generator; do $$bin $$f $(KERNEL_VECTORS)/$$f.json || exit 1; done; \
		$$bin sync_read_live $(GUARDS)/fbus.json || exit 1; \
		$$bin closed_loop 0xC10502 2000 60 || exit 1; \
	done
	for bin in $(BUILD)/kernel_vectors_tracker $(BUILD)/kernel_vectors_tracker_uchar; do \
		$$bin tracker $(KERNEL_VECTORS)/tracker.json && $$bin closed_loop 0x7C1002 2000 60 || exit 1; \
	done

$(BUILD)/core_harness: $(CORE_SRC) $(wildcard $(CORE)/*.h) $(wildcard $(CORE)/generated/*.h)
	mkdir -p $(BUILD)
	$(CC) $(CFLAGS) -DBP_HOST_BUILD -DBP_VARIANT=3 -I $(CORE) $(CORE_SRC) -o $@

core: $(BUILD)/core_harness
	printf 'boot\ntick 10\n' | $(BUILD)/core_harness

$(BUILD)/fuzz_frame: fuzz/fuzz_frame.c $(SRC)
	mkdir -p $(BUILD)
	clang -std=c11 -O1 -g -fsanitize=fuzzer,address,undefined -fno-sanitize-recover=undefined $(INC) \
		$(SRC) fuzz/fuzz_frame.c -o $@

fuzz: $(BUILD)/fuzz_frame
	mkdir -p $(BUILD)/corpus
	$(BUILD)/fuzz_frame -runs=10000000 $(BUILD)/corpus

clean:
	rm -rf $(BUILD)
