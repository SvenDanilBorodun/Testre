# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""service_routing: each response reaches the client that asked, never another one; every server serves every request.

Two clients on two nodes call one ``SetBool`` service at the same time, each with its own value (both count their
sequence numbers from 1); two servers on two nodes offer that service and each answers the value it was sent (a
DDS request topic reaches every server; a client keeps the first response per request). Compared: each client's
futures hold the answers to its own requests, in order, and how many requests each server served.
"""

import time


def run(side):
    import rclpy
    from rclpy.executors import MultiThreadedExecutor
    from std_srvs.srv import SetBool
    from scenario_kit import spin_in_thread

    rclpy.init()
    served = {"first": 0, "second": 0}

    def answering(name):
        def answer(request, response):
            served[name] += 1
            response.success = True
            response.message = "yes" if request.data else "no"
            return response
        return answer
    servers = [rclpy.create_node(f"service_routing_server_{name}") for name in served]
    for node, name in zip(servers, served):
        node.create_service(SetBool, "/service_routing/echo", answering(name))
    callers = [rclpy.create_node(f"service_routing_caller_{index}") for index in range(2)]
    clients = [node.create_client(SetBool, "/service_routing/echo") for node in callers]
    executor = MultiThreadedExecutor(num_threads=4)
    for node in (*servers, *callers):
        executor.add_node(node)
    spin_in_thread(executor)
    for client in clients:
        client.wait_for_service(timeout_sec=5.0)
    futures = {index: [client.call_async(SetBool.Request(data=bool(index))) for _ in range(3)]
               for index, client in enumerate(clients)}
    requests = sum(len(fs) for fs in futures.values())
    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline and not (all(f.done() for fs in futures.values() for f in fs)
                                               and all(count == requests for count in served.values())):
        time.sleep(0.02)
    answers = {str(index): [f.result().message if f.done() else None for f in fs] for index, fs in futures.items()}
    executor.shutdown()
    for node in (*servers, *callers):
        node.destroy_node()
    rclpy.try_shutdown()
    return {"answers": answers, "served": dict(served)}
