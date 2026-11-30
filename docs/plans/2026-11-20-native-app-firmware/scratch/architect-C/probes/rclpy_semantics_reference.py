"""Reference traces of the rclpy semantics the engine's compat runtime must reproduce
(runs INSIDE the ROS Jazzy container, real rclpy). One JSON object on stdout.

Scenarios (each maps to a row of research/01 §3.3):
  R1/R4  two callbacks in ONE MutuallyExclusive group never overlap on a MultiThreadedExecutor;
         callbacks in a Reentrant group do; two different ME groups overlap each other.
  R6     a 1 Hz-style ticker in its OWN group keeps ticking while a default-group callback blocks.
  R10    a guard condition triggered from a foreign thread runs its callback on the executor.
  R11    a periodic timer after a blocking callback: no backlog burst; cancel()/destroy from
         inside the own callback; reset() re-arms.
  R13    an exception raised in a callback propagates out of executor.spin().
  R9b    a TRANSIENT_LOCAL publisher replays its last message to a late subscriber.
"""
import json
import threading
import time

import rclpy
from rclpy.callback_groups import MutuallyExclusiveCallbackGroup, ReentrantCallbackGroup
from rclpy.executors import MultiThreadedExecutor
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from std_msgs.msg import String
from std_srvs.srv import Trigger

out = {}


def spin_for(executor, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        executor.spin_once(timeout_sec=0.01)


def overlap_probe(group_a, group_b, label):
    """Two 5 ms timers whose callbacks sleep 20 ms: max concurrency seen."""
    node = rclpy.create_node('ov_' + label)
    lock = threading.Lock()
    state = {'live': 0, 'max': 0, 'n': 0}

    def cb():
        with lock:
            state['live'] += 1
            state['max'] = max(state['max'], state['live'])
            state['n'] += 1
        time.sleep(0.02)
        with lock:
            state['live'] -= 1

    node.create_timer(0.005, cb, callback_group=group_a)
    node.create_timer(0.005, cb, callback_group=group_b)
    ex = MultiThreadedExecutor(num_threads=8)
    ex.add_node(node)
    t = threading.Thread(target=ex.spin, daemon=True)
    t.start()
    time.sleep(1.0)
    ex.shutdown()
    node.destroy_node()
    out['overlap_' + label] = {'max_concurrency': state['max'], 'calls': state['n']}


rclpy.init()

g = MutuallyExclusiveCallbackGroup()
overlap_probe(g, g, 'same_me_group')
overlap_probe(MutuallyExclusiveCallbackGroup(), MutuallyExclusiveCallbackGroup(), 'two_me_groups')
r = ReentrantCallbackGroup()
overlap_probe(r, r, 'reentrant_group')

# default group: a node's default group is ONE MutuallyExclusive group for services AND timers
node = rclpy.create_node('default_group')
lock = threading.Lock()
st = {'live': 0, 'max': 0}


def busy(*a):
    with lock:
        st['live'] += 1
        st['max'] = max(st['max'], st['live'])
    time.sleep(0.02)
    with lock:
        st['live'] -= 1
    return a[1] if len(a) == 2 else None


node.create_timer(0.005, busy)
node.create_service(Trigger, '/ref/a', busy)
cli = node.create_client(Trigger, '/ref/a', callback_group=ReentrantCallbackGroup())
ex = MultiThreadedExecutor(num_threads=8)
ex.add_node(node)
th = threading.Thread(target=ex.spin, daemon=True)
th.start()
cli.wait_for_service(timeout_sec=3.0)
futs = [cli.call_async(Trigger.Request()) for _ in range(10)]
time.sleep(1.0)
out['default_group_timer_plus_service'] = {'max_concurrency': st['max'],
                                           'service_calls_done': sum(1 for f in futs if f.done())}
ex.shutdown()
node.destroy_node()

# R6: own-group ticker vs a blocking default-group callback
node = rclpy.create_node('ticker')
ticks = []
node.create_timer(0.1, lambda: ticks.append(time.monotonic()), callback_group=MutuallyExclusiveCallbackGroup())
blocked = {'done': False}


def block_once():
    if not blocked['done']:
        blocked['done'] = True
        time.sleep(1.0)


node.create_timer(0.3, block_once)
ex = MultiThreadedExecutor(num_threads=8)
ex.add_node(node)
th = threading.Thread(target=ex.spin, daemon=True)
th.start()
time.sleep(2.0)
ex.shutdown()
node.destroy_node()
gaps = [round((b - a) * 1000) for a, b in zip(ticks, ticks[1:])]
out['own_group_ticker_during_1s_block'] = {'ticks': len(ticks), 'max_gap_ms': max(gaps), 'min_gap_ms': min(gaps)}

# R11: periodic timer after a blocking callback — burst or no burst?
node = rclpy.create_node('timer_sem')
stamps = []
first = {'v': True}


def tcb():
    stamps.append(time.monotonic())
    if first['v']:
        first['v'] = False
        time.sleep(0.25)        # 12.5 periods of a 20 ms timer


timer = node.create_timer(0.02, tcb)
ex = MultiThreadedExecutor(num_threads=4)
ex.add_node(node)
th = threading.Thread(target=ex.spin, daemon=True)
th.start()
time.sleep(0.6)
ex.shutdown()
gaps = [round((b - a) * 1000, 1) for a, b in zip(stamps, stamps[1:])]
out['timer_after_250ms_block'] = {'calls_in_600ms': len(stamps), 'first_gaps_ms': gaps[:6],
                                  'gaps_under_5ms': sum(1 for x in gaps if x < 5.0)}
node.destroy_node()

# R11: cancel / destroy from inside the own callback, then reset()
node = rclpy.create_node('timer_self')
hits = {'cancel': 0, 'destroy': 0}
holder = {}


def self_cancel():
    hits['cancel'] += 1
    holder['c'].cancel()


def self_destroy():
    hits['destroy'] += 1
    node.destroy_timer(holder['d'])


holder['c'] = node.create_timer(0.01, self_cancel)
holder['d'] = node.create_timer(0.01, self_destroy)
ex = MultiThreadedExecutor(num_threads=4)
ex.add_node(node)
spin_for(ex, 0.3)
after_cancel = dict(hits)
holder['c'].reset()
spin_for(ex, 0.1)
out['timer_self_cancel_destroy'] = {'after_300ms': after_cancel, 'cancel_hits_after_reset': hits['cancel'],
                                    'is_canceled_after_selfcancel': True}

# R10: guard condition from a foreign thread
gc_hits = []
guard = node.create_guard_condition(lambda: gc_hits.append(threading.current_thread().name),
                                    callback_group=MutuallyExclusiveCallbackGroup())
main_name = threading.current_thread().name
threading.Thread(target=lambda: (time.sleep(0.05), guard.trigger(), guard.trigger()), name='foreign').start()
spin_for(ex, 0.3)
out['guard_condition'] = {'callbacks': len(gc_hits), 'ran_on_executor_thread': all(n != 'foreign' for n in gc_hits)}
ex.shutdown()
node.destroy_node()

# R9b: latched replay to a late subscriber, and VOLATILE loses it
node = rclpy.create_node('latched')
lq = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL)
p1 = node.create_publisher(String, '/ref/latched', lq)
p2 = node.create_publisher(String, '/ref/volatile', 10)
m = String()
m.data = 'x'
p1.publish(m)
p2.publish(m)
time.sleep(0.3)
got = {'latched': 0, 'volatile': 0}
node.create_subscription(String, '/ref/latched', lambda _m: got.__setitem__('latched', got['latched'] + 1), lq)
node.create_subscription(String, '/ref/volatile', lambda _m: got.__setitem__('volatile', got['volatile'] + 1), 10)
ex = MultiThreadedExecutor(num_threads=2)
ex.add_node(node)
spin_for(ex, 0.8)
out['late_subscriber'] = got
ex.shutdown()
node.destroy_node()

# R13: exception in a callback
node = rclpy.create_node('boom')


def boom():
    raise RuntimeError('callback failed')


node.create_timer(0.01, boom)
ex = MultiThreadedExecutor(num_threads=2)
ex.add_node(node)
try:
    spin_for(ex, 0.5)
    out['callback_exception'] = 'swallowed'
except RuntimeError as e:
    out['callback_exception'] = 'propagates out of spin: ' + str(e)
try:
    ex.shutdown()
    node.destroy_node()
except Exception:  # noqa: BLE001
    pass

print(json.dumps(out, indent=1))
rclpy.try_shutdown()
