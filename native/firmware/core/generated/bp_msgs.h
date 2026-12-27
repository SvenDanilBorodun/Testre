/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 *
 * GENERATED — do not edit. Rendered by native/protocol/render.py from native/protocol/bp_schema.py;
 * change the schema and run render.py (render.py --check fails on any drift).
 */
#ifndef BP_MSGS_H
#define BP_MSGS_H

#include <stddef.h>
#include <stdint.h>

/* The board protocol's message codec (appendix protocol §3). Little-endian, no
 * alignment assumptions; every decoder checks the length before it reads. */

#define BP_PROTOCOL_VERSION 1
#define BP_PROTOCOL_FROZEN 0
#define BP_IPC_VERSION 1
#define BP_SCHEMA_HASH_INIT {0xccu, 0xcfu, 0xf8u, 0xe7u, 0x5bu, 0x78u, 0x87u, 0xcbu}

#define BP_FVER 1
#define BP_HEADER_SIZE 6
#define BP_CRC_SIZE 4
#define BP_FRAME_OVERHEAD 10
#define BP_MAX_PAYLOAD 1024
#define BP_MAX_ENCODED 1100
#define BP_IPC_FVER 1
#define BP_IPC_HEADER_SIZE 8
#define BP_IPC_MAX_PAYLOAD 1048576UL

#define BP_FRAME_REJECT_COBS 1
#define BP_FRAME_REJECT_SHORT 2
#define BP_FRAME_REJECT_LENGTH 3
#define BP_FRAME_REJECT_TOO_LONG 4
#define BP_FRAME_REJECT_CRC 5
#define BP_FRAME_REJECT_FVER 6
#define BP_FRAME_REJECT_OVERFLOW 7

#define BP_MSG_OK 0
#define BP_MSG_UNKNOWN_TYPE 1
#define BP_MSG_BAD_LENGTH 2
#define BP_MSG_BAD_VALUE 3
#define BP_MSG_NO_SPACE 4  /* encode only */

#define BP_BOARD_KIND_HAT_A 1
#define BP_VARIANT_PROD 1
#define BP_VARIANT_BENCH 2
#define BP_VARIANT_DIAG 3
#define BP_HOST_KIND_ARMLINK 1
#define BP_HOST_KIND_PROVISIONING 2
#define BP_HOST_KIND_BENCH 3
#define BP_HOST_KIND_UPDATE_ONLY 4
#define BP_OTA_STATE_VALID 0
#define BP_OTA_STATE_PENDING_VERIFY 1
#define BP_OTA_STATE_ROLLED_BACK 2
#define BP_TRAJ_PURPOSE_PROGRAM 0
#define BP_TRAJ_PURPOSE_SYNC_GLIDE 1
#define BP_TRAJ_PURPOSE_RECOVERY 2
#define BP_TRAJ_PURPOSE_JOG 3
#define BP_TRAJ_PURPOSE_REPLAY 4
#define BP_TRAJ_PURPOSE_HOME 5
#define BP_TRAJ_PURPOSE_REST 6
#define BP_MODE_HOLD 0
#define BP_MODE_TELEOP 1
#define BP_MODE_SETPOINT 2
#define BP_MODE_TELEOP_ONBOARD 3
#define BP_STOP_KIND_PATH_DECEL 0
#define BP_STOP_KIND_HOLD_COMMANDED 1
#define BP_STOP_KIND_HOLD_MEASURED 2
#define BP_CONFIG_KEY_COLLISION_SCOPE_ADD 1
#define BP_CONFIG_KEY_LINK_TIMEOUT_MS 2
#define BP_CONFIG_KEY_TELEOP_TIMEOUT_MS 3
#define BP_CONFIG_KEY_TRACKER_SCALE_PCT 4
#define BP_KERNEL_STATE_BOOT_PROBING 0
#define BP_KERNEL_STATE_BUS_SILENT 1
#define BP_KERNEL_STATE_PROVISION_FAULT 2
#define BP_KERNEL_STATE_LIMP 3
#define BP_KERNEL_STATE_HOLD 4
#define BP_KERNEL_STATE_MIXED_TORQUE 5
#define BP_KERNEL_STATE_MOVING 6
#define BP_KERNEL_STATE_STOPPING 7
#define BP_KERNEL_STATE_TELEOP 8
#define BP_KERNEL_STATE_SETPOINT 9
#define BP_KERNEL_STATE_PASSTHROUGH 10
#define BP_KERNEL_STATE_UPDATE 11
#define BP_SETPOINT_RULE_R0 0
#define BP_SETPOINT_RULE_R1 1
#define BP_SETPOINT_RULE_R2 2
#define BP_SETPOINT_RULE_R3 3
#define BP_SETPOINT_RULE_R4 4
#define BP_SETPOINT_RULE_OUTSIDE_MODE 5
#define BP_HEALTH_WARN_KIND_TEMPERATURE 1
#define BP_HEALTH_WARN_KIND_CURRENT 2
#define BP_HEALTH_WARN_KIND_VOLTAGE 3
#define BP_DIAG_SHAPE_SR56X6 1
#define BP_DIAG_SHAPE_SR56X15 2
#define BP_DIAG_SHAPE_HEALTH_ONE 3
#define BP_DIAG_SHAPE_SR_SW 4
#define BP_DIAG_SHAPE_SR15_SW 5
#define BP_LINK_STATE_ABSENT 0
#define BP_LINK_STATE_CONNECTING 1
#define BP_LINK_STATE_OK 2
#define BP_LINK_STATE_LOST 3
#define BP_TELEOP_STATE_OFF 0
#define BP_TELEOP_STATE_PREPARED 1
#define BP_TELEOP_STATE_ON 2
#define BP_TELEOP_STATE_LOST 3
#define BP_EVENT_SOURCE_BOARD 1
#define BP_EVENT_SOURCE_ARMLINK 2
#define BP_IPC_OP_ENERGISE 1
#define BP_IPC_OP_TORQUE_OFF 2
#define BP_IPC_OP_TRAJ 3
#define BP_IPC_OP_MODE 4
#define BP_IPC_OP_STOP 5
#define BP_IPC_OP_CLEAR_LATCH 6
#define BP_IPC_OP_CONFIG 7
#define BP_IPC_OP_TELEOP_PREPARE 8
#define BP_IPC_OP_TELEOP_ON 9
#define BP_IPC_OP_TELEOP_OFF 10
#define BP_IPC_OP_FW_INFO 11
#define BP_IPC_OP_FW_UPDATE_BEGIN 12
#define BP_IPC_OP_FW_UPDATE_DATA 13
#define BP_IPC_OP_FW_UPDATE_END 14
#define BP_IPC_OP_FW_UPDATE_CONFIRM 15
#define BP_IPC_OP_READ_STATE_RING 16
#define BP_IPC_OP_SHUTDOWN 17

#define BP_FEATURES_BIT_TRACKER 0
#define BP_FEATURES_BIT_ONBOARD_TELEOP 1
#define BP_TRAJ_FLAGS_BIT_FROM_CURRENT 0
#define BP_TRAJ_FLAGS_BIT_APPEND 1
#define BP_STATE_FLAGS_BIT_BUS_FAULT 0
#define BP_STATE_FLAGS_BIT_EXECUTING 1
#define BP_STATE_FLAGS_BIT_DETECTOR_ARMED 2
#define BP_STATE_FLAGS_BIT_LINK_OK 3
#define BP_STATE_FLAGS_BIT_PROBE_OK 4
#define BP_STATE_FLAGS_BIT_STOP_KEY_DOWN 5
#define BP_LATCH_BIT_COLLISION 0
#define BP_LATCH_BIT_LINK_LOST 1
#define BP_LATCH_BIT_TELEOP_LOST 2
#define BP_LATCH_BIT_SETPOINT_LOST 3
#define BP_LATCH_BIT_TRACKING_STOP 4
#define BP_LATCH_BIT_BUS_FAULT 5
#define BP_LATCH_BIT_SERVO_TORQUE_LOST 6
#define BP_LATCH_BIT_RUNAWAY 7
#define BP_LATCH_BIT_RESTART_HOLD 8
#define BP_LATCH_BIT_STOP_KEY 9
#define BP_LATCH_BIT_IDLE_TORQUE_OFF 10
#define BP_COLLISION_SCOPE_BIT_SETPOINT 0
#define BP_COLLISION_SCOPE_BIT_PROGRAM 1

#define BP_TYPE_PROBE 0x01
#define BP_TYPE_HELLO 0x02
#define BP_TYPE_HEARTBEAT 0x03
#define BP_TYPE_ENERGISE 0x04
#define BP_TYPE_TORQUE_OFF 0x05
#define BP_TYPE_TRAJ 0x07
#define BP_TYPE_SETPOINT 0x08
#define BP_TYPE_MODE 0x09
#define BP_TYPE_STOP 0x0A
#define BP_TYPE_CLEAR_LATCH 0x0B
#define BP_TYPE_CONFIG 0x0C
#define BP_TYPE_PROV_CHALLENGE 0x10
#define BP_TYPE_PROV_UNLOCK 0x11
#define BP_TYPE_PASSTHROUGH 0x12
#define BP_TYPE_PASSTHROUGH_END 0x13
#define BP_TYPE_DFU_BEGIN 0x20
#define BP_TYPE_DFU_DATA 0x21
#define BP_TYPE_DFU_END 0x22
#define BP_TYPE_REBOOT 0x23
#define BP_TYPE_DFU_CONFIRM 0x24
#define BP_TYPE_DIAG_BUS_TIMING 0x30
#define BP_TYPE_DIAG_ECHO 0x31
#define BP_TYPE_DIAG_STATE_RING 0x33
#define BP_TYPE_PROBE_ACK 0x41
#define BP_TYPE_HELLO_ACK 0x42
#define BP_TYPE_STATE 0x43
#define BP_TYPE_HEALTH 0x44
#define BP_TYPE_ACK 0x45
#define BP_TYPE_EVENT 0x46
#define BP_TYPE_LOG 0x47
#define BP_TYPE_ARM_SPEC 0x48
#define BP_TYPE_ERROR 0x4F
#define BP_TYPE_PROV_CHALLENGE_ACK 0x50
#define BP_TYPE_PASSTHROUGH_REPLY 0x52
#define BP_TYPE_DIAG_RESULT 0x53
#define BP_TYPE_DIAG_ECHO_REPLY 0x54
#define BP_TYPE_DIAG_STATE_RING_ITEM 0x55
#define BP_TYPE_DIAG_CURRENTS 0x56
#define BP_TYPE_I_HELLO 0x80
#define BP_TYPE_I_HELLO_ACK 0x81
#define BP_TYPE_I_HEARTBEAT 0x82
#define BP_TYPE_I_REQUEST 0x83
#define BP_TYPE_I_SETPOINT 0x84
#define BP_TYPE_I_REPLY 0x85
#define BP_TYPE_I_FOLLOWER 0x86
#define BP_TYPE_I_LEADER 0x87
#define BP_TYPE_I_HEALTH 0x88
#define BP_TYPE_I_EVENT 0x89
#define BP_TYPE_I_LINK_STATE 0x8A
#define BP_TYPE_I_TELEOP_STATE 0x8B
#define BP_TYPE_I_CURRENTS 0x8C

#define BP_SIZE_PROBE 4
#define BP_SIZE_HELLO 6
#define BP_SIZE_HEARTBEAT 4
#define BP_SIZE_ENERGISE 8
#define BP_SIZE_TORQUE_OFF 6
#define BP_BASE_SIZE_TRAJ 20
#define BP_TRAJ_POINTS_MIN 1
#define BP_TRAJ_POINTS_MAX 60
#define BP_TRAJ_POINTS_ELEM_SIZE 16
#define BP_SIZE_SETPOINT 32
#define BP_SIZE_MODE 10
#define BP_SIZE_STOP 6
#define BP_SIZE_CLEAR_LATCH 10
#define BP_SIZE_CONFIG 10
#define BP_SIZE_PROV_CHALLENGE 4
#define BP_SIZE_PROV_UNLOCK 68
#define BP_BASE_SIZE_PASSTHROUGH 8
#define BP_PASSTHROUGH_PKT_MIN 0
#define BP_PASSTHROUGH_PKT_MAX 250
#define BP_PASSTHROUGH_PKT_ELEM_SIZE 1
#define BP_SIZE_PASSTHROUGH_END 4
#define BP_SIZE_DFU_BEGIN 44
#define BP_BASE_SIZE_DFU_DATA 10
#define BP_DFU_DATA_DATA_MIN 1
#define BP_DFU_DATA_DATA_MAX 512
#define BP_DFU_DATA_DATA_ELEM_SIZE 1
#define BP_SIZE_DFU_END 4
#define BP_SIZE_REBOOT 4
#define BP_SIZE_DFU_CONFIRM 8
#define BP_SIZE_DIAG_BUS_TIMING 12
#define BP_BASE_SIZE_DIAG_ECHO 5
#define BP_DIAG_ECHO_DATA_MIN 0
#define BP_DIAG_ECHO_DATA_MAX 64
#define BP_DIAG_ECHO_DATA_ELEM_SIZE 1
#define BP_SIZE_DIAG_STATE_RING 8
#define BP_SIZE_PROBE_ACK 18
#define BP_MIN_SIZE_HELLO_ACK 175
#define BP_MIN_SIZE_STATE 87
#define BP_STATE_ONBOARD_SIZE 25
#define BP_MIN_SIZE_HEALTH 66
#define BP_SIZE_ACK 8
#define BP_MIN_SIZE_EVENT 32
#define BP_BASE_SIZE_LOG 2
#define BP_LOG_TEXT_MIN 0
#define BP_LOG_TEXT_MAX 200
#define BP_LOG_TEXT_ELEM_SIZE 1
#define BP_SIZE_ARM_SPEC 8
#define BP_SIZE_ERROR 8
#define BP_SIZE_PROV_CHALLENGE_ACK 48
#define BP_BASE_SIZE_PASSTHROUGH_REPLY 8
#define BP_PASSTHROUGH_REPLY_BYTES_MIN 0
#define BP_PASSTHROUGH_REPLY_BYTES_MAX 600
#define BP_PASSTHROUGH_REPLY_BYTES_ELEM_SIZE 1
#define BP_SIZE_DIAG_RESULT 104
#define BP_BASE_SIZE_DIAG_ECHO_REPLY 5
#define BP_DIAG_ECHO_REPLY_DATA_MIN 0
#define BP_DIAG_ECHO_REPLY_DATA_MAX 64
#define BP_DIAG_ECHO_REPLY_DATA_ELEM_SIZE 1
#define BP_SIZE_DIAG_STATE_RING_ITEM 43
#define BP_SIZE_DIAG_CURRENTS 24

typedef struct {
    uint8_t magic[4];
} bp_probe_t;

typedef struct {
    uint8_t proto;
    uint8_t host_kind;
    uint32_t session_nonce;
} bp_hello_t;

typedef struct {
    uint32_t session_nonce;
} bp_heartbeat_t;

typedef struct {
    uint32_t cmd_id;
    uint32_t stops;
} bp_energise_t;

typedef struct {
    uint32_t cmd_id;
    uint8_t mask;
    uint8_t reserved;
} bp_torque_off_t;

typedef struct {
    uint32_t t_us;
    int16_t tick[6];
} bp_traj_point_t;

typedef struct {
    uint32_t cmd_id;
    uint32_t stops;
    uint8_t flags;
    uint8_t purpose;
    uint64_t start_at_us;
    uint16_t n;
    bp_traj_point_t points[60];
} bp_traj_t;

typedef struct {
    uint32_t seq;
    int16_t tick[6];
    int16_t v_ff[6];
    uint32_t span_us;
} bp_setpoint_t;

typedef struct {
    uint32_t cmd_id;
    uint32_t stops;
    uint8_t mode;
    uint8_t reserved;
} bp_mode_t;

typedef struct {
    uint32_t cmd_id;
    uint8_t kind;
    uint8_t reserved;
} bp_stop_t;

typedef struct {
    uint32_t cmd_id;
    uint32_t stops;
    uint16_t mask;
} bp_clear_latch_t;

typedef struct {
    uint32_t cmd_id;
    uint8_t key;
    uint8_t reserved;
    int32_t value;
} bp_config_t;

typedef struct {
    uint32_t cmd_id;
} bp_prov_challenge_t;

typedef struct {
    uint32_t cmd_id;
    uint8_t sig[64];
} bp_prov_unlock_t;

typedef struct {
    uint32_t cmd_id;
    uint16_t timeout_ms;
    uint8_t expected_replies;
    uint8_t pkt_len;
    uint8_t pkt[250];
} bp_passthrough_t;

typedef struct {
    uint32_t cmd_id;
} bp_passthrough_end_t;

typedef struct {
    uint32_t cmd_id;
    uint32_t size;
    uint8_t sha256[32];
    uint32_t build_number;
} bp_dfu_begin_t;

typedef struct {
    uint32_t cmd_id;
    uint32_t offset;
    uint16_t len;
    uint8_t data[512];
} bp_dfu_data_t;

typedef struct {
    uint32_t cmd_id;
} bp_dfu_end_t;

typedef struct {
    uint32_t cmd_id;
} bp_reboot_t;

typedef struct {
    uint32_t cmd_id;
    uint32_t build_number;
} bp_dfu_confirm_t;

typedef struct {
    uint32_t cmd_id;
    uint8_t shape;
    uint8_t reserved;
    uint16_t cycles;
    uint32_t period_us;
} bp_diag_bus_timing_t;

typedef struct {
    uint32_t cmd_id;
    uint8_t len;
    uint8_t data[64];
} bp_diag_echo_t;

typedef struct {
    uint32_t cmd_id;
    uint16_t from_index;
    uint16_t count;
} bp_diag_state_ring_t;

typedef struct {
    uint8_t magic[4];
    uint8_t board_kind;
    uint8_t proto_min;
    uint8_t proto_max;
    uint8_t variant;
    uint32_t build_number;
    uint8_t mac[6];
} bp_probe_ack_t;

typedef struct {
    uint8_t id;
    uint8_t present;
    uint16_t model;
    uint8_t fw_major;
    uint8_t fw_minor;
    uint8_t angular_resolution;
    uint16_t fp_code;
    uint8_t fp_register;
    uint16_t fp_read;
    uint16_t fp_expected;
} bp_hello_ack_servos_t;

typedef struct {
    uint8_t proto_accepted;
    uint16_t refuse_code;
    uint32_t session_nonce;
    uint8_t variant;
    uint8_t fw_version[16];
    uint8_t git_sha[20];
    uint32_t build_number;
    uint16_t chip_rev;
    uint8_t mac[6];
    uint8_t reset_reason;
    uint32_t boot_count;
    uint32_t uptime_ms;
    uint8_t ota_state;
    uint8_t kernel_state;
    uint8_t torque_mask;
    uint16_t probe_code;
    uint32_t seen_ids;
    uint8_t n_servos;
    bp_hello_ack_servos_t servos[6];
    uint32_t boot_id;
    uint8_t schema_hash[8];
    uint32_t features;
} bp_hello_ack_t;

typedef struct {
    uint8_t leader_ok_mask;
    int16_t leader_pos[6];
    int16_t action_tick[6];
} bp_state_onboard_t;

typedef struct {
    uint64_t board_us;
    uint32_t cycle;
    uint8_t kernel_state;
    uint8_t mode;
    uint8_t torque_mask;
    uint16_t latch_mask;
    uint32_t stops;
    uint8_t flags;
    uint8_t missed_mask;
    uint32_t last_cmd_id;
    uint16_t queue_free;
    uint32_t horizon_us;
    int16_t pos[6];
    int16_t vel[6];
    int16_t load[6];
    int16_t goal[6];
    uint8_t status[6];
    uint8_t has_onboard;
    bp_state_onboard_t onboard;
} bp_state_t;

typedef struct {
    uint8_t voltage_dv;
    uint8_t temp_c;
    uint16_t current_raw;
    uint8_t status;
    uint8_t torque_enable;
    uint16_t age_cycles;
} bp_health_servos_t;

typedef struct {
    uint64_t board_us;
    bp_health_servos_t servos[6];
    uint16_t rx_bad_frames;
    uint16_t bus_corrupt;
    uint16_t bus_missed;
    uint16_t cycle_overruns;
    uint16_t max_cycle_us;
} bp_health_t;

typedef struct {
    uint32_t cmd_id;
    uint16_t result;
    uint16_t detail;
} bp_ack_t;

typedef struct {
    uint64_t board_us;
    uint16_t code;
    uint32_t cmd_id;
    uint8_t joint_mask;
    uint8_t reserved;
    int32_t data[4];
} bp_event_t;

typedef struct {
    uint8_t level;
    uint8_t len;
    uint8_t text[200];
} bp_log_t;

typedef struct {
    uint8_t arm_spec_hash[8];
} bp_arm_spec_t;

typedef struct {
    uint16_t code;
    uint8_t related_type;
    uint8_t reserved;
    uint32_t related_cmd_id;
} bp_error_t;

typedef struct {
    uint32_t cmd_id;
    uint8_t nonce[32];
    uint8_t mac[6];
    uint32_t counter;
    uint16_t expires_in_ms;
} bp_prov_challenge_ack_t;

typedef struct {
    uint32_t cmd_id;
    uint8_t n_replies;
    uint8_t reserved;
    uint16_t total_len;
    uint8_t bytes[600];
} bp_passthrough_reply_t;

typedef struct {
    uint32_t cmd_id;
    uint8_t shape;
    uint8_t reserved;
    uint16_t n;
    uint16_t hist[32];
    uint32_t p50_us;
    uint32_t p99_us;
    uint32_t max_us;
    uint32_t missed;
    uint32_t corrupt;
    uint16_t t_first_byte_median_us[6];
} bp_diag_result_t;

typedef struct {
    uint32_t cmd_id;
    uint8_t len;
    uint8_t data[64];
} bp_diag_echo_reply_t;

typedef struct {
    uint32_t cmd_id;
    uint16_t index;
    uint64_t board_us;
    uint8_t kernel_state;
    uint8_t mode;
    uint16_t latch_mask;
    uint8_t torque_mask;
    int16_t pos[6];
    int16_t goal[6];
} bp_diag_state_ring_item_t;

typedef struct {
    uint64_t board_us;
    uint32_t cycle;
    int16_t current[6];
} bp_diag_currents_t;

/* One decoded board-family message. */
typedef struct {
    uint8_t type;
    union {
        bp_probe_t probe;
        bp_hello_t hello;
        bp_heartbeat_t heartbeat;
        bp_energise_t energise;
        bp_torque_off_t torque_off;
        bp_traj_t traj;
        bp_setpoint_t setpoint;
        bp_mode_t mode;
        bp_stop_t stop;
        bp_clear_latch_t clear_latch;
        bp_config_t config;
        bp_prov_challenge_t prov_challenge;
        bp_prov_unlock_t prov_unlock;
        bp_passthrough_t passthrough;
        bp_passthrough_end_t passthrough_end;
        bp_dfu_begin_t dfu_begin;
        bp_dfu_data_t dfu_data;
        bp_dfu_end_t dfu_end;
        bp_reboot_t reboot;
        bp_dfu_confirm_t dfu_confirm;
        bp_diag_bus_timing_t diag_bus_timing;
        bp_diag_echo_t diag_echo;
        bp_diag_state_ring_t diag_state_ring;
        bp_probe_ack_t probe_ack;
        bp_hello_ack_t hello_ack;
        bp_state_t state;
        bp_health_t health;
        bp_ack_t ack;
        bp_event_t event;
        bp_log_t log;
        bp_arm_spec_t arm_spec;
        bp_error_t error;
        bp_prov_challenge_ack_t prov_challenge_ack;
        bp_passthrough_reply_t passthrough_reply;
        bp_diag_result_t diag_result;
        bp_diag_echo_reply_t diag_echo_reply;
        bp_diag_state_ring_item_t diag_state_ring_item;
        bp_diag_currents_t diag_currents;
    } u;
} bp_msg_t;

/* ACK deadline and re-send budget of every command (appendix protocol §3.4, FX-A3). */
typedef struct {
    uint8_t type;
    uint8_t patience;  /* given up after this many deadlines */
    uint8_t plus_timeout_ms;  /* 1: add the message's timeout_ms */
    uint32_t deadline_ms;
} bp_ack_rule_t;

extern const uint8_t bp_schema_hash[8];
extern const bp_ack_rule_t bp_ack_rules[];
extern const size_t bp_ack_rules_count;
extern const uint8_t bp_msg_types[];   /* every board-family id, ascending */
extern const size_t bp_msg_types_count;

int bp_decode_probe(const uint8_t *p, size_t n, bp_probe_t *m);
int bp_encode_probe(const bp_probe_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_hello(const uint8_t *p, size_t n, bp_hello_t *m);
int bp_encode_hello(const bp_hello_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_heartbeat(const uint8_t *p, size_t n, bp_heartbeat_t *m);
int bp_encode_heartbeat(const bp_heartbeat_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_energise(const uint8_t *p, size_t n, bp_energise_t *m);
int bp_encode_energise(const bp_energise_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_torque_off(const uint8_t *p, size_t n, bp_torque_off_t *m);
int bp_encode_torque_off(const bp_torque_off_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_traj(const uint8_t *p, size_t n, bp_traj_t *m);
int bp_encode_traj(const bp_traj_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_setpoint(const uint8_t *p, size_t n, bp_setpoint_t *m);
int bp_encode_setpoint(const bp_setpoint_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_mode(const uint8_t *p, size_t n, bp_mode_t *m);
int bp_encode_mode(const bp_mode_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_stop(const uint8_t *p, size_t n, bp_stop_t *m);
int bp_encode_stop(const bp_stop_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_clear_latch(const uint8_t *p, size_t n, bp_clear_latch_t *m);
int bp_encode_clear_latch(const bp_clear_latch_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_config(const uint8_t *p, size_t n, bp_config_t *m);
int bp_encode_config(const bp_config_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_prov_challenge(const uint8_t *p, size_t n, bp_prov_challenge_t *m);
int bp_encode_prov_challenge(const bp_prov_challenge_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_prov_unlock(const uint8_t *p, size_t n, bp_prov_unlock_t *m);
int bp_encode_prov_unlock(const bp_prov_unlock_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_passthrough(const uint8_t *p, size_t n, bp_passthrough_t *m);
int bp_encode_passthrough(const bp_passthrough_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_passthrough_end(const uint8_t *p, size_t n, bp_passthrough_end_t *m);
int bp_encode_passthrough_end(const bp_passthrough_end_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_dfu_begin(const uint8_t *p, size_t n, bp_dfu_begin_t *m);
int bp_encode_dfu_begin(const bp_dfu_begin_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_dfu_data(const uint8_t *p, size_t n, bp_dfu_data_t *m);
int bp_encode_dfu_data(const bp_dfu_data_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_dfu_end(const uint8_t *p, size_t n, bp_dfu_end_t *m);
int bp_encode_dfu_end(const bp_dfu_end_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_reboot(const uint8_t *p, size_t n, bp_reboot_t *m);
int bp_encode_reboot(const bp_reboot_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_dfu_confirm(const uint8_t *p, size_t n, bp_dfu_confirm_t *m);
int bp_encode_dfu_confirm(const bp_dfu_confirm_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_diag_bus_timing(const uint8_t *p, size_t n, bp_diag_bus_timing_t *m);
int bp_encode_diag_bus_timing(const bp_diag_bus_timing_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_diag_echo(const uint8_t *p, size_t n, bp_diag_echo_t *m);
int bp_encode_diag_echo(const bp_diag_echo_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_diag_state_ring(const uint8_t *p, size_t n, bp_diag_state_ring_t *m);
int bp_encode_diag_state_ring(const bp_diag_state_ring_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_probe_ack(const uint8_t *p, size_t n, bp_probe_ack_t *m);
int bp_encode_probe_ack(const bp_probe_ack_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_hello_ack(const uint8_t *p, size_t n, bp_hello_ack_t *m);
int bp_encode_hello_ack(const bp_hello_ack_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_state(const uint8_t *p, size_t n, bp_state_t *m);
int bp_encode_state(const bp_state_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_health(const uint8_t *p, size_t n, bp_health_t *m);
int bp_encode_health(const bp_health_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_ack(const uint8_t *p, size_t n, bp_ack_t *m);
int bp_encode_ack(const bp_ack_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_event(const uint8_t *p, size_t n, bp_event_t *m);
int bp_encode_event(const bp_event_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_log(const uint8_t *p, size_t n, bp_log_t *m);
int bp_encode_log(const bp_log_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_arm_spec(const uint8_t *p, size_t n, bp_arm_spec_t *m);
int bp_encode_arm_spec(const bp_arm_spec_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_error(const uint8_t *p, size_t n, bp_error_t *m);
int bp_encode_error(const bp_error_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_prov_challenge_ack(const uint8_t *p, size_t n, bp_prov_challenge_ack_t *m);
int bp_encode_prov_challenge_ack(const bp_prov_challenge_ack_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_passthrough_reply(const uint8_t *p, size_t n, bp_passthrough_reply_t *m);
int bp_encode_passthrough_reply(const bp_passthrough_reply_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_diag_result(const uint8_t *p, size_t n, bp_diag_result_t *m);
int bp_encode_diag_result(const bp_diag_result_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_diag_echo_reply(const uint8_t *p, size_t n, bp_diag_echo_reply_t *m);
int bp_encode_diag_echo_reply(const bp_diag_echo_reply_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_diag_state_ring_item(const uint8_t *p, size_t n, bp_diag_state_ring_item_t *m);
int bp_encode_diag_state_ring_item(const bp_diag_state_ring_item_t *m, uint8_t *out, size_t cap, size_t *len);
int bp_decode_diag_currents(const uint8_t *p, size_t n, bp_diag_currents_t *m);
int bp_encode_diag_currents(const bp_diag_currents_t *m, uint8_t *out, size_t cap, size_t *len);

/* Generic forms: BP_MSG_OK or a BP_MSG_* reason. */
int bp_msg_decode(uint8_t type, const uint8_t *p, size_t n, bp_msg_t *m);
int bp_msg_encode(const bp_msg_t *m, uint8_t *out, size_t cap, size_t *len);
const char *bp_msg_name(uint8_t type);   /* NULL for an unknown type */
size_t bp_msg_min_size(uint8_t type);    /* F size, E minimum or V base; 0 if unknown */
uint32_t bp_ack_deadline_ms(const bp_msg_t *m);  /* 0: no ACK */

#endif /* BP_MSGS_H */
