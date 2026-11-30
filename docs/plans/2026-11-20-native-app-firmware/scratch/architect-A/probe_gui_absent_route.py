"""Probe (architect A): today's GUI routes an ABSENT distro into the ELEVATED
finalize; Phase 0 wants the account's own, un-elevated import. Reuses the
shipped test's harness. Run: cd robotis_ai_setup && python3 <this file>"""
import importlib.util, os, sys
sys.path.insert(0, os.getcwd()); sys.path.insert(0, os.path.join(os.getcwd(), "tests"))
spec = importlib.util.spec_from_file_location("lc", os.path.join("tests", "test_gui_install_lifecycle.py"))
lc = importlib.util.module_from_spec(spec); spec.loader.exec_module(lc)
t = lc.PrerequisiteRegistrationRoutingTest("test_an_absent_distro_still_routes_into_finalize")
method, owner, events, logs, statuses, calls = t._make(registration="absent")
owner._import_distro_for_this_account = lambda **kw: events.append("import")
method(owner)
print("events =", events)
print("PROBE", "FAILS-ON-TODAY (finalize, not import)" if events == ["finalize"] else "unexpected")
