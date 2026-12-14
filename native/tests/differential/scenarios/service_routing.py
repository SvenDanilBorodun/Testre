# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""service_routing: each response reaches the client that asked, never another one.

Two clients on two nodes call one ``SetBool`` service at the same time, each with its own value (both count their
sequence numbers from 1); the service answers the value it was sent. Compared: each client's futures hold the
answers to its own requests, in order.
"""

import time


def run(side):
    import rclpy
    from rclpy.executors import MultiThreadedExecutor
    from std_srvs.srv import SetBool
    from scenario_kit import spin_in_thread

    rclpy.init()
    server = rclpy.create_node("service_routing_server")

    def answer(request, response):
        response.success = True
        response.message = "yes" if request.data else "no"
        return response
    server.create_service(SetBool, "/service_routing/echo", answer)
    callers = [rclpy.create_node(f"service_routing_caller_{index}") for index in range(2)]
    clients = [node.create_client(SetBool, "/service_routing/echo") for node in callers]
    executor = MultiThreadedExecutor(num_threads=4)
    for node in (server, *callers):
        executor.add_node(node)
    spin_in_thread(executor)
    for client in clients:
        client.wait_for_service(timeout_sec=5.0)
    futures = {index: [client.call_async(SetBool.Request(data=bool(index))) for _ in range(3)]
               for index, client in enumerate(clients)}
    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline and not all(f.done() for fs in futures.values() for f in fs):
        time.sleep(0.02)
    answers = {str(index): [f.result().message if f.done() else None for f in fs] for index, fs in futures.items()}
    executor.shutdown()
    for node in (server, *callers):
        node.destroy_node()
    rclpy.try_shutdown()
    return {"answers": answers}
