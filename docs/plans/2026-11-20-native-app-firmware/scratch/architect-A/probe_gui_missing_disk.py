"""Probe (architect A): a registered distro whose ext4.vhdx is gone (the
2026-11-20 field text) gets the generic Disk remedy today, which points IT at
ProgramData and names no file. Run: cd robotis_ai_setup && python3 <this file>"""
import importlib.util, os, sys
sys.path.insert(0, os.getcwd()); sys.path.insert(0, os.path.join(os.getcwd(), "tests"))
spec = importlib.util.spec_from_file_location("lc", os.path.join("tests", "test_gui_install_lifecycle.py"))
lc = importlib.util.module_from_spec(spec); spec.loader.exec_module(lc)
t = lc.DistroStartProbeTest("test_a_disk_stage_gets_the_disk_words")
field = ("Fehler beim Anfügen des Datenträgers \"C:\\ProgramData\\EduBotics\\wsl\\ext4.vhdx\" an WSL2: "
         "Das System kann die angegebene Datei nicht finden.\r\n"
         "Fehlercode: Wsl/Service/CreateInstance/MountDisk/HCS/ERROR_FILE_NOT_FOUND\r\n")
body, owner, events, logs, statuses, dialogs, ns = t._make(probes=[(False, field)])
body(owner)
print("events  =", events)
print("outcome =", owner._last_setup_outcome)
print("detail  =", owner._last_setup_detail)
print("missing-disk path named:", any("ext4.vhdx" in d for d in owner._last_setup_detail or ()) and "fehlt" in (owner._last_setup_detail or ("",))[0])
