"""Reference node for the rosbridge differential probe (runs INSIDE the ROS container).

Serves /probe/set_bool (std_srvs/SetBool; data=True sleeps 1.5 s first), publishes a latched
/probe/latched once, /probe/fast at 100 Hz, and logs anything a rosbridge CLIENT publishes on
/probe/client_pub (the VB-03 hole the engine must close).
"""
import time

import rclpy
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from std_msgs.msg import Int32, String
from std_srvs.srv import SetBool


class Probe(Node):
    def __init__(self):
        super().__init__('probe_node')
        group = ReentrantCallbackGroup()
        self.create_service(SetBool, '/probe/set_bool', self.on_set_bool, callback_group=group)
        self.create_service(SetBool, '/probe/slow6', self.on_slow6, callback_group=group)
        latched = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE,
                             durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.latched = self.create_publisher(String, '/probe/latched', latched)
        msg = String()
        msg.data = 'latched-once'
        self.latched.publish(msg)
        self.fast = self.create_publisher(Int32, '/probe/fast', 10)
        self.n = 0
        self.create_timer(0.01, self.tick)
        self.create_subscription(String, '/probe/client_pub', self.on_client_pub, 10)

    def tick(self):
        m = Int32()
        m.data = self.n
        self.n += 1
        self.fast.publish(m)

    def on_set_bool(self, request, response):
        if request.data:
            time.sleep(1.5)
        response.success = True
        response.message = 'slow' if request.data else 'fast'
        return response

    def on_slow6(self, request, response):
        time.sleep(6.0)
        response.success = True
        response.message = 'slow6'
        return response

    def on_client_pub(self, msg):
        print('CLIENT_PUBLISH_ARRIVED', msg.data, flush=True)


def main():
    rclpy.init()
    node = Probe()
    ex = MultiThreadedExecutor(num_threads=4)
    ex.add_node(node)
    ex.spin()


if __name__ == '__main__':
    main()
