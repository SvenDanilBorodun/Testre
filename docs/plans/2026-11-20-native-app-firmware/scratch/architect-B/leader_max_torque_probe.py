# Throwaway probe (architect B, 2026-11-25): what today's provisioning tool does
# when the leader role's Max_Torque_Limit is 0 (owner answer Q-B2 = (a)).
# Uses the tool unmodified and the test suite's own _ProvFakeBus; patches only
# the two torque constants and adds a temporary ids-11..16 spec IN MEMORY.
import importlib.util
import os
import sys

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', '..'))
TESTS = os.path.join(REPO, 'robotis_ai_setup', 'tests')
sys.path.insert(0, TESTS)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


tfb = load('tfb_probe', os.path.join(TESTS, 'test_feetech_bus.py'))
fb = tfb.fb
prov = load('prov_probe', os.path.join(REPO, 'tools', 'feetech_provision.py'))

LEADER_IDS = (11, 12, 13, 14, 15, 16)


def fake(ids, factory_max_torque=1000):
    bus = tfb._ProvFakeBus({sid: 2048 for sid in ids})
    for sid in ids:
        bus.mem[sid][fb.REG_MAX_TORQUE_LIMIT:fb.REG_MAX_TORQUE_LIMIT + 2] = fb.le16(factory_max_torque)
    return bus


print('fake-bus default Max_Torque without seeding:',
      tfb._ProvFakeBus({1: 2048}).read_u16(1, fb.REG_MAX_TORQUE_LIMIT))

# 1) follower as today
prov.apply_arm_spec('v1')
fbus = fake(range(1, 7))
frec = prov.provision(fbus, 'V1-0001', (1,) * 6, prov._ARM_SPECS['v1'])
print('follower max_torque:', [e['max_torque'] for e in frec['servos']])

# 2) leader: ids 11..16, both torque constants 0
prov._ARM_SPECS['v1_leader_probe'] = dict(prov._ARM_SPECS['v1'], servo_ids=LEADER_IDS,
                                          profile_id='v1_leader_probe')
spec = prov.apply_arm_spec('v1_leader_probe')
prov.ARM_MAX_TORQUE = 0
prov.GRIPPER_MAX_TORQUE = 0
lbus = fake(LEADER_IDS)
lrec = prov.provision(lbus, 'V1-0001', (1,) * 6, spec)
print('leader ids:', [e['id'] for e in lrec['servos']])
print('leader max_torque:', [e['max_torque'] for e in lrec['servos']])
reg16 = {sid: [d.hex() for a, d in lbus.writes_for(sid) if a == fb.REG_MAX_TORQUE_LIMIT] for sid in LEADER_IDS}
print('writes to reg 16 per servo:', reg16)
te = sorted({d.hex() for s, a, d in lbus.writes if a == fb.REG_TORQUE_ENABLE})
print('distinct Torque_Enable values written:', te)
print('read back reg 16 after run:', [lbus.read_u16(s, fb.REG_MAX_TORQUE_LIMIT) for s in LEADER_IDS])
print('reg 48 (RAM Torque_Limit) in the fake after run (fake does not model power-on copy):',
      [lbus.read_u16(s, fb.REG_TORQUE_LIMIT) for s in LEADER_IDS])
same_entries_follower_values = [dict(e, max_torque=(150 if e['id'] == 16 else 800)) for e in lrec['servos']]
print('checksum moves with max_torque:',
      lrec['checksum'] != prov.record_checksum(same_entries_follower_values, 'V1-0001', (1,) * 6))
print('record keys:', sorted(lrec))

# 3) re-run on an already-provisioned leader: read-compare-skip (no reg-16 write)
lrec2_bus = lbus
lbus.writes.clear()
prov.provision(lrec2_bus, 'V1-0001', (1,) * 6, spec)
print('re-run writes to reg 16:', sum(1 for s, a, d in lbus.writes if a == fb.REG_MAX_TORQUE_LIMIT))
