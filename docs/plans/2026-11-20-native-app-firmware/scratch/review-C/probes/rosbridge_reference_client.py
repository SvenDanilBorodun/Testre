"""Host side of the rosbridge differential probe: drives a REAL rosbridge_server (in a local
container, ws://127.0.0.1:19090) with exactly the ops roslib sends, and prints what comes back.

It is the reference half of the compat-layer differential test spec C asks for (R15 and the
"does not exist" contract): the same script must later produce the same normalised transcript
against the engine's rosbridge subset.
"""
import asyncio
import json
import sys
import time

import websockets

URL = sys.argv[1] if len(sys.argv) > 1 else 'ws://127.0.0.1:19090'


async def recv_until(ws, pred, timeout):
    end = time.monotonic() + timeout
    got = []
    while time.monotonic() < end:
        try:
            raw = await asyncio.wait_for(ws.recv(), max(0.01, end - time.monotonic()))
        except asyncio.TimeoutError:
            break
        msg = json.loads(raw)
        got.append(msg)
        if pred(msg):
            return msg, got
    return None, got


async def call(ws, cid, service, typ, args):
    await ws.send(json.dumps({'op': 'call_service', 'id': cid, 'service': service, 'type': typ, 'args': args}))
    msg, _ = await recv_until(ws, lambda m: m.get('op') == 'service_response' and m.get('id') == cid, 6.0)
    return msg


async def main():
    async with websockets.connect(URL, max_size=None) as ws:
        print('== 1 missing service')
        print(json.dumps(await call(ws, 'c1', '/nope/service', 'std_srvs/SetBool', {'data': False})))

        print('== 2 missing request field (default filling)')
        print(json.dumps(await call(ws, 'c2', '/probe/set_bool', 'std_srvs/SetBool', {})))

        print('== 3 wrong type')
        print(json.dumps(await call(ws, 'c3', '/probe/set_bool', 'std_srvs/SetBool', {'data': '1'})))

        print('== 4 unknown field')
        print(json.dumps(await call(ws, 'c4', '/probe/set_bool', 'std_srvs/SetBool', {'data': False, 'extra': 1})))

        print('== 5 concurrent calls: slow first, then fast')
        t0 = time.monotonic()
        await ws.send(json.dumps({'op': 'call_service', 'id': 'slow', 'service': '/probe/set_bool',
                                  'type': 'std_srvs/SetBool', 'args': {'data': True}}))
        await asyncio.sleep(0.05)
        await ws.send(json.dumps({'op': 'call_service', 'id': 'fast', 'service': '/probe/set_bool',
                                  'type': 'std_srvs/SetBool', 'args': {'data': False}}))
        order = []
        while len(order) < 2:
            msg, _ = await recv_until(ws, lambda m: m.get('op') == 'service_response', 5.0)
            if msg is None:
                break
            order.append((msg['id'], round((time.monotonic() - t0) * 1000)))
        print(order)

        print('== 6 latched topic: time to first message after subscribe')
        t0 = time.monotonic()
        await ws.send(json.dumps({'op': 'subscribe', 'id': 's-lat', 'topic': '/probe/latched',
                                  'type': 'std_msgs/String', 'compression': 'none',
                                  'throttle_rate': 0, 'queue_length': 0}))
        msg, _ = await recv_until(ws, lambda m: m.get('op') == 'publish' and m.get('topic') == '/probe/latched', 3.0)
        print('first:', None if msg is None else (msg['msg'], round((time.monotonic() - t0) * 1000), 'ms'))
        await ws.send(json.dumps({'op': 'unsubscribe', 'id': 's-lat', 'topic': '/probe/latched'}))

        print('== 7 one subscription (throttle 1000 ms, queue 1) on a 100 Hz topic, 2 s')
        await ws.send(json.dumps({'op': 'subscribe', 'id': 's-slow', 'topic': '/probe/fast', 'type': 'std_msgs/Int32',
                                  'compression': 'none', 'throttle_rate': 1000, 'queue_length': 1}))
        _, got = await recv_until(ws, lambda m: False, 2.0)
        print('deliveries:', sum(1 for m in got if m.get('op') == 'publish'))

        print('== 8 add a second id (throttle 30 ms, queue 0) on the SAME topic, 2 s: per-client min/min merge')
        await ws.send(json.dumps({'op': 'subscribe', 'id': 's-fast', 'topic': '/probe/fast', 'type': 'std_msgs/Int32',
                                  'compression': 'none', 'throttle_rate': 30, 'queue_length': 0}))
        _, got = await recv_until(ws, lambda m: False, 2.0)
        pubs = [m for m in got if m.get('op') == 'publish']
        print('deliveries:', len(pubs), 'keys of one publish frame:', sorted(pubs[0]) if pubs else None)

        print('== 9 unsubscribe the fast id: back to the slow rate?')
        await ws.send(json.dumps({'op': 'unsubscribe', 'id': 's-fast', 'topic': '/probe/fast'}))
        await asyncio.sleep(0.2)
        _, got = await recv_until(ws, lambda m: False, 2.0)
        print('deliveries:', sum(1 for m in got if m.get('op') == 'publish'))
        await ws.send(json.dumps({'op': 'unsubscribe', 'id': 's-slow', 'topic': '/probe/fast'}))

        print('== 10 client advertise + publish (the VB-03 hole in real rosbridge)')
        await ws.send(json.dumps({'op': 'advertise', 'id': 'a1', 'topic': '/probe/client_pub', 'type': 'std_msgs/String'}))
        await asyncio.sleep(0.5)
        await ws.send(json.dumps({'op': 'publish', 'id': 'p1', 'topic': '/probe/client_pub', 'msg': {'data': 'forged'}}))
        _, got = await recv_until(ws, lambda m: False, 1.0)
        print('server said:', [m for m in got if m.get('op') != 'publish'])

        print('== 11 unknown op')
        await ws.send(json.dumps({'op': 'bogus_op', 'id': 'x1'}))
        _, got = await recv_until(ws, lambda m: m.get('op') == 'status', 1.5)
        print('server said:', [m for m in got if m.get('op') != 'publish'])

        print('== 12 subscribe to a topic that does not exist, with a type')
        await ws.send(json.dumps({'op': 'subscribe', 'id': 's-none', 'topic': '/probe/never', 'type': 'std_msgs/String',
                                  'compression': 'none', 'throttle_rate': 0, 'queue_length': 0}))
        _, got = await recv_until(ws, lambda m: False, 1.0)
        print('server said:', got)

        print('== 13 subscribe to a topic that does not exist, WITHOUT a type')
        await ws.send(json.dumps({'op': 'subscribe', 'id': 's-none2', 'topic': '/probe/never2'}))
        _, got = await recv_until(ws, lambda m: False, 1.0)
        print('server said:', got)

        print('== 14 malformed JSON frame')
        await ws.send('{not json')
        _, got = await recv_until(ws, lambda m: False, 1.0)
        print('server said:', got)

        print('== 15 a 6 s service (default_call_service_timeout)')
        t0 = time.monotonic()
        await ws.send(json.dumps({'op': 'call_service', 'id': 'c6', 'service': '/probe/slow6', 'type': 'std_srvs/SetBool', 'args': {'data': True}}))
        msg, _ = await recv_until(ws, lambda m: m.get('op') == 'service_response' and m.get('id') == 'c6', 9.0)
        print(json.dumps(msg), round((time.monotonic() - t0) * 1000), 'ms')

        print('== 16 type spelled with /msg/ vs without, both on one topic from one client')
        await ws.send(json.dumps({'op': 'subscribe', 'id': 't-a', 'topic': '/probe/fast', 'type': 'std_msgs/Int32', 'compression': 'none', 'throttle_rate': 500, 'queue_length': 1}))
        await ws.send(json.dumps({'op': 'subscribe', 'id': 't-b', 'topic': '/probe/fast', 'type': 'std_msgs/msg/Int32', 'compression': 'none', 'throttle_rate': 500, 'queue_length': 1}))
        _, got = await recv_until(ws, lambda m: False, 1.5)
        print('frames:', [m.get('op') for m in got][:6], 'publish count', sum(1 for m in got if m.get('op')=='publish'))


asyncio.run(main())
