# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""rclpy 7.1.4's public names, owner by owner (spec C, C4-04; Appendix 1 A1 rule 3).

``dir()`` of the module, of ``rclpy.qos`` and of each entity in the reference image (``test_runtime_surface.py``
holds this table equal to the recording ``native/tests/fixtures/rclpy_reference/rclpy_api.json``). A name in
this table the runtime does not serve raises ``NotImplementedError`` naming it - never a silent no-op, never
the ``AttributeError`` of a name rclpy does not have either.
"""

from __future__ import annotations

from edubotics_runtime.errors import not_served

API = {
    "rclpy": frozenset({
        "Context", "Future", "List", "Optional", "Parameter", "SignalHandlerOptions", "TYPE_CHECKING",
        "constants", "context", "create_node", "destroyable", "exceptions", "get_default_context",
        "get_global_executor", "get_rmw_implementation_identifier", "guard_condition", "impl", "init",
        "install_signal_handlers", "ok", "parameter", "shutdown", "signals", "spin", "spin_once",
        "spin_until_future_complete", "task", "try_shutdown", "uninstall_signal_handlers", "utilities"
    }),
    "rclpy.qos": frozenset({
        "DeadlineBestAvailable", "DurabilityPolicy", "Duration", "Enum", "HistoryPolicy", "IntEnum",
        "InvalidQoSProfileException", "LivelinessLeaseDurationeBestAvailable", "LivelinessPolicy",
        "QoSCompatibility", "QoSDurabilityPolicy", "QoSHistoryPolicy", "QoSLivelinessPolicy", "QoSPolicyEnum",
        "QoSPolicyKind", "QoSPresetProfiles", "QoSProfile", "QoSReliabilityPolicy", "ReliabilityPolicy",
        "Union", "qos_check_compatible", "qos_policy_name_from_kind", "qos_profile_action_status_default",
        "qos_profile_best_available", "qos_profile_default", "qos_profile_parameter_events",
        "qos_profile_parameters", "qos_profile_sensor_data", "qos_profile_services_default",
        "qos_profile_system_default", "qos_profile_unknown", "warnings"
    }),
    "Node": frozenset({
        "PARAM_REL_TOL", "add_on_set_parameters_callback", "add_post_set_parameters_callback",
        "add_pre_set_parameters_callback", "add_waitable", "clients", "context", "count_clients",
        "count_publishers", "count_services", "count_subscribers", "create_client", "create_guard_condition",
        "create_publisher", "create_rate", "create_service", "create_subscription", "create_timer",
        "declare_parameter", "declare_parameters", "default_callback_group", "describe_parameter",
        "describe_parameters", "destroy_client", "destroy_guard_condition", "destroy_node", "destroy_publisher",
        "destroy_rate", "destroy_service", "destroy_subscription", "destroy_timer", "executor",
        "get_client_names_and_types_by_node", "get_clock", "get_fully_qualified_name",
        "get_fully_qualified_node_names", "get_logger", "get_name", "get_namespace", "get_node_names",
        "get_node_names_and_namespaces", "get_node_names_and_namespaces_with_enclaves", "get_parameter",
        "get_parameter_or", "get_parameter_type", "get_parameter_types", "get_parameters",
        "get_parameters_by_prefix", "get_publisher_names_and_types_by_node", "get_publishers_info_by_topic",
        "get_service_names_and_types", "get_service_names_and_types_by_node",
        "get_subscriber_names_and_types_by_node", "get_subscriptions_info_by_topic",
        "get_topic_names_and_types", "guards", "handle", "has_parameter", "list_parameters", "publishers",
        "remove_on_set_parameters_callback", "remove_post_set_parameters_callback",
        "remove_pre_set_parameters_callback", "remove_waitable", "resolve_service_name", "resolve_topic_name",
        "services", "set_descriptor", "set_parameters", "set_parameters_atomically", "subscriptions", "timers",
        "undeclare_parameter", "wait_for_node", "waitables"
    }),
    "Publisher": frozenset({
        "assert_liveliness", "destroy", "event_handlers", "get_subscription_count", "handle", "msg_type",
        "publish", "qos_profile", "topic", "topic_name", "wait_for_all_acked"
    }),
    "Subscription": frozenset({
        "CallbackType", "callback", "callback_group", "destroy", "event_handlers", "get_publisher_count",
        "handle", "msg_type", "qos_profile", "raw", "topic", "topic_name"
    }),
    "Service": frozenset({
        "callback", "callback_group", "configure_introspection", "destroy", "handle", "qos_profile",
        "send_response", "service_name", "srv_name", "srv_type"
    }),
    "Client": frozenset({
        "call", "call_async", "callback_group", "configure_introspection", "context", "destroy",
        "get_pending_request", "handle", "qos_profile", "remove_pending_request", "service_is_ready",
        "service_name", "srv_name", "srv_type", "wait_for_service"
    }),
    "Timer": frozenset({
        "callback", "callback_group", "cancel", "clock", "destroy", "handle", "is_canceled", "is_ready",
        "reset", "time_since_last_call", "time_until_next_call", "timer_period_ns"
    }),
    "GuardCondition": frozenset({
        "callback", "callback_group", "destroy", "handle", "trigger"
    }),
    "Logger": frozenset({
        "contexts", "debug", "error", "fatal", "get_child", "get_effective_level", "info", "is_enabled_for",
        "log", "logger_sublogger_namepair", "name", "set_level", "warn", "warning"
    }),
}


def refuse(owner: str, name: str):
    """Raise for ``owner.name``, which the runtime does not have: ``NotImplementedError`` when rclpy has it."""
    if name in API[owner]:
        raise not_served(owner, name)
    raise AttributeError(f"'{owner}' object has no attribute '{name}'")
