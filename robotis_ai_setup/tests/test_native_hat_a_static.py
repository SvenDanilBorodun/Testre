# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What each task of the HAT (A) firmware may do, read from its sources (spec B, B09 acceptance 1, 2, 3, 6).

No list of files is written here. Which units are built comes from the two components' CMakeLists; which
of them run on the bus task and which on the link task comes from the code: the functions handed to the
two pinned tasks and to the board's HAL, and everything those can reach through our own sources, headers
included. A unit both tasks reach belongs to the bus task, whose rules are the stricter ones.

Every rule is a function over a source tree that returns what is wrong. The repository must have none, and
each planted fault (``Teeth``) — a call in a new helper file, in an inline function of a header, in a
generated file, behind a macro — must be named.
"""

from __future__ import annotations

import os
import re
import shutil
import sys
import tempfile
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_FIRMWARE = os.path.join(_REPO, "native", "firmware")
sys.path.insert(0, os.path.join(_FIRMWARE, "hat_a", "tools"))

import fwbuild  # noqa: E402

# B09 acceptance 1's list, and what else would allocate, log, block on the other task or write flash.
BUS_FORBIDDEN = re.compile(
    r"\b(?:malloc|calloc|realloc|free|strdup|asprintf|heap_caps_\w+|pvPortMalloc|vPortFree)\s*\(|\w*printf\b|\bputs\b|"
    r"\bESP_(?:EARLY_|DRAM_)?LOG\w*|\besp_log\w*|\bnvs_\w+|\besp_flash\w*|\bspi_flash\w*|\bbootloader_flash\w*|"
    r"\besp_partition_(?:write|erase)\w*|\besp_ota_\w+|\bvTaskDelay\w*|\bvTaskSuspend\w*|\bxSemaphore\w*|\bxQueue\w*|"
    r"\b(?:port|task)ENTER_CRITICAL\w*|\bpthread_\w+|\besp_restart\w*")
FLASH_CALL = re.compile(r"\b(nvs_\w+|esp_ota_\w+|esp_partition_(?:write|erase)\w*|esp_flash_(?:write|erase)\w*|"
                        r"spi_flash_(?:write|erase)\w*)\s*\(")
# Reads of the boot, before either task runs.
BOOT_READS = {"esp_ota_get_running_partition", "esp_ota_get_state_partition"}
OTHER_SOURCES = re.compile(r"\b(?:target_sources|add_library|add_subdirectory|SRC_DIRS|GLOB|GLOB_RECURSE|include|"
                           r"list|set_source_files_properties|EMBED_FILES|EMBED_TXTFILES|LDFRAGMENTS)\b")


def code_of(path):
    """A C file without comments and string contents (line structure kept, preprocessor lines too)."""
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    text = re.sub(r"/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m.group(0)), text, flags=re.S)
    text = re.sub(r"//[^\n]*", "", text)
    return re.sub(r'(?m)^(?!\s*#\s*include)(.*)$', lambda m: re.sub(r'"(?:\\.|[^"\\\n])*"', '""', m.group(1)), text)


def component_sources(cmake_path):
    """The SRCS of a component's one idf_component_register, resolved; any other way to add a source is refused."""
    with open(cmake_path, encoding="utf-8") as fh:
        text = re.sub(r"(?m)#.*$", "", fh.read())
    found = re.findall(r'idf_component_register\(\s*SRCS((?:\s+"[^"$]+")+)', text)
    if len(found) != 1 or OTHER_SOURCES.search(text):
        raise AssertionError(f"{cmake_path}: its sources are not one plain SRCS list")
    return re.findall(r'"([^"]+)"', found[0])


class Tree:
    """The firmware's sources: what is built, and on which task it runs."""

    def __init__(self, firmware):
        self.core = os.path.join(firmware, "core")
        self.main = os.path.join(firmware, "hat_a", "main")
        listed = component_sources(os.path.join(firmware, "hat_a", "components", "bp_core", "CMakeLists.txt"))
        self.core_units = [os.path.join(self.core, os.path.relpath(name, "core")) for name in listed]
        self.main_units = [os.path.join(self.main, name)
                           for name in component_sources(os.path.join(self.main, "CMakeLists.txt"))]
        self.text = {path: code_of(path) for path in self.core_units + self.main_units if os.path.exists(path)}
        self.functions = {}                      # name → (unit, body)
        for path in self.main_units:
            for name, body in self._definitions(self.text.get(path, "")):
                self.functions[name] = (path, body)
        hal = self.text.get(os.path.join(self.main, "hal_esp32.c"), "")
        everything = "".join(self.text.get(p, "") for p in self.main_units)
        tasks = {core: name for name, core in re.findall(r"xTaskCreate\w*\(\s*(\w+)\s*,[^;]*?,\s*([01])\s*\)\s*;", everything)}
        self.tasks = tasks
        given = dict(re.findall(r"\.(now_us|link_write|bus_send|bus_recv|io0_low)\s*=\s*(\w+)", hal))
        self.given = given
        self.bus_functions = self._reach([tasks.get("1")] + [f for m, f in given.items() if m != "link_write"])
        self.link_functions = self._reach([tasks.get("0"), given.get("link_write")])
        self.bus_units = self.core_units + sorted({self.functions[f][0] for f in self.bus_functions})
        self.link_units = sorted({self.functions[f][0] for f in self.link_functions} - set(self.bus_units))

    @staticmethod
    def _definitions(text):
        for match in re.finditer(r"(?m)^[A-Za-z_][\w \t\*]*?\b(\w+)\s*\([^;{}]*\)\s*\{", text):
            depth, at = 1, match.end()
            while depth and at < len(text):
                depth += {"{": 1, "}": -1}.get(text[at], 0)
                at += 1
            yield match.group(1), text[match.end():at]

    def _reach(self, roots):
        """Our own main/ functions reached from the roots: every function whose name a reached one mentions."""
        seen, todo = set(), [r for r in roots if r in self.functions]
        while todo:
            name = todo.pop()
            if name in seen:
                continue
            seen.add(name)
            todo += [w for w in set(re.findall(r"\b\w+\b", self.functions[name][1])) if w in self.functions]
        return seen

    def with_headers(self, unit):
        """The unit and every header of ours it includes, transitively: {path: code}."""
        out, todo = {}, [unit]
        while todo:
            path = todo.pop()
            if path in out or not os.path.exists(path):
                continue
            out[path] = code_of(path)
            for name in re.findall(r'(?m)^\s*#\s*include\s+"([^"]+)"', out[path]):
                for folder in (os.path.dirname(path), self.core, self.main):
                    if os.path.exists(os.path.join(folder, name)):
                        todo.append(os.path.normpath(os.path.join(folder, name)))
                        break
        return out


# ── the rules ──────────────────────────────────────────────────────────────
def unit_list_problems(tree):
    """Every core/*.c is built, nothing is built that is not there, and both tasks are found."""
    on_disk = {os.path.join(folder, name) for folder, _dirs, names in os.walk(tree.core) for name in names
               if name.endswith(".c")}
    problems = [f"{os.path.relpath(p, tree.core)} is not in the bp_core component" for p in on_disk - set(tree.core_units)]
    problems += [f"{p} is listed but not there" for p in set(tree.core_units + tree.main_units) if not os.path.exists(p)]
    problems += [f"main/{name} is not built" for name in os.listdir(tree.main)
                 if name.endswith(".c") and os.path.join(tree.main, name) not in tree.main_units]
    if set(tree.tasks) != {"0", "1"} or not {"now_us", "link_write", "bus_send", "bus_recv", "io0_low"} <= set(tree.given):
        problems.append(f"the two pinned tasks and the HAL's functions were not found: {tree.tasks} {tree.given}")
    return problems


def bus_task_problems(tree):
    """Acceptance 1: no unit of the bus task, nor a header it includes, allocates, logs, sleeps, takes a lock or
    touches flash."""
    problems = []
    for unit in tree.bus_units:
        for path, code in tree.with_headers(unit).items():
            for match in BUS_FORBIDDEN.finditer(code):
                line = code.count("\n", 0, match.start()) + 1
                problems.append(f"{os.path.basename(path)}:{line}: {match.group(0).strip()}")
    return sorted(set(problems))


def flash_problems(tree):
    """Acceptance 3: a flash call lies in the link task's units, between bp_board_flash_begin and _end of its own
    function; the boot may read its OTA state before the tasks run."""
    problems = []
    for unit in tree.main_units:
        inside = {}
        for name, (path, body) in tree.functions.items():
            if path == unit:
                inside[name] = body
        code = tree.text.get(unit, "")
        in_functions = 0
        for name, body in inside.items():
            for match in FLASH_CALL.finditer(body):
                in_functions += 1
                call = match.group(1)
                if call in BOOT_READS and unit not in tree.bus_units + tree.link_units:
                    continue
                before, after = body[:match.start()], body[match.end():]
                opened = len(re.findall(r"\bbp_board_flash_begin\s*\(", before)) - len(
                    re.findall(r"\bbp_board_flash_end\s*\(", before))
                if unit not in tree.link_units:
                    problems.append(f"{os.path.basename(unit)}: {call} outside the link task's units")
                elif opened != 1 or not re.search(r"\bbp_board_flash_end\s*\(", after):
                    problems.append(f"{os.path.basename(unit)}: {call} outside a flash epoch")
        if len(FLASH_CALL.findall(code)) != in_functions:
            problems.append(f"{os.path.basename(unit)}: a flash call outside every function (a macro?)")
    return problems


def portability_problems(tree):
    """Acceptance 2: core/ knows no platform; and neither side synchronises with `volatile`."""
    problems = []
    for folder, _dirs, names in os.walk(tree.core):
        for name in names:
            if not name.endswith((".c", ".h")):
                continue
            code = code_of(os.path.join(folder, name))
            for word in re.findall(r"\bESP_PLATFORM\b|\b__XTENSA__\b|\b__xtensa__\b|\bESP32\b|\bIDF_\w+|"
                                   r"(?m:^\s*#\s*(?:el)?if.*?\b)(CONFIG_\w+)", code):
                problems.append(f"{name}: {word or 'a platform name'}")
            if re.search(r"\bvolatile\b", code):
                problems.append(f"{name}: volatile")
    problems += [f"{os.path.basename(p)}: volatile" for p in tree.main_units if re.search(r"\bvolatile\b", tree.text.get(p, ""))]
    return problems


RULES = {"units": unit_list_problems, "bus": bus_task_problems, "flash": flash_problems, "portable": portability_problems}


class UnitsFromTheBuild(unittest.TestCase):
    def test_every_core_file_is_built_and_every_unit_has_its_task(self):
        tree = Tree(_FIRMWARE)
        self.assertEqual(unit_list_problems(tree), [])
        names = [os.path.basename(p) for p in tree.bus_units]
        self.assertIn("kernel.c", names)
        self.assertIn("bp_msgs.c", names, "the generated codec runs on the bus task too")
        self.assertEqual([n for n in names if n.startswith("hal_")], ["hal_bus.c"])
        self.assertEqual([os.path.basename(p) for p in tree.link_units], ["hal_link.c"])


class BusTaskDoesNotAllocate(unittest.TestCase):
    def test_no_unit_of_the_bus_task_allocates_logs_or_touches_flash(self):
        self.assertEqual(bus_task_problems(Tree(_FIRMWARE)), [])


class FlashOnlyFromTheLinkTask(unittest.TestCase):
    def test_every_flash_call_is_the_link_tasks_and_inside_an_epoch(self):
        self.assertEqual(flash_problems(Tree(_FIRMWARE)), [])


class OneCoreForEveryPlatform(unittest.TestCase):
    def test_core_names_no_platform_and_nobody_synchronises_with_volatile(self):
        self.assertEqual(portability_problems(Tree(_FIRMWARE)), [])

    def test_the_kernel_is_attached_in_prod_and_bench_and_never_in_diag(self):
        code = code_of(os.path.join(_FIRMWARE, "hat_a", "main", "hal_esp32.c"))
        self.assertRegex(code, r"#if BP_VARIANT != BP_VARIANT_DIAG\n[^#]*bp_kernel_attach\([^#]*#endif")
        self.assertEqual(code.count("bp_kernel_attach("), 1)


class Teeth(unittest.TestCase):
    """Each rule names its planted fault, wherever it hides."""

    # rule, what is planted: {file: (text to find or None = append / new file, what to put there)}, named in the problem
    FAULTS = {
        "malloc in the generated codec": ("bus", {"core/generated/bp_msgs.c": (None, "\nvoid *bp_x(void) { return malloc(4); }\n")},
                                          "bp_msgs.c"),
        "calloc in an inline function of a header": ("bus", {"core/xcore.h": ("#endif /* BP_XCORE_H */",
                                                     "static inline void *bp_y(void) { return calloc(1, 4); }\n#endif")}, "xcore.h"),
        "printf behind a macro": ("bus", {"core/guards.h": ("#endif /* BP_GUARDS_H */", "#define BP_SAY printf\n#endif")}, "guards.h"),
        "a helper file the bus task calls": ("bus", {
            "hat_a/main/bus_util.c": (None, "#include \"hal_esp32.h\"\nvoid bus_util(void)\n{\n    nvs_commit(0);\n}\n"),
            "hat_a/main/CMakeLists.txt": ('"hal_bus.c"', '"hal_bus.c" "bus_util.c"'),
            "hat_a/main/hal_bus.c": ("        bp_board_bus_tick(board);\n", "        bus_util();\n        bp_board_bus_tick(board);\n"),
        }, "bus_util.c"),
        "the bus task sleeps": ("bus", {"hat_a/main/hal_bus.c": ("    size_t got = 0;\n", "    size_t got = 0;\n    vTaskDelay(1);\n")},
                                "hal_bus.c"),
        "the bus task takes a lock": ("bus", {"core/kernel.c": (None, "\nvoid bp_z(void) { portENTER_CRITICAL(0); }\n")}, "kernel.c"),
        "a function shared with the bus task writes flash": ("bus", {
            "hat_a/main/hal_link.c": (None, "\nvoid shared(void)\n{\n    esp_partition_write(0, 0, 0, 0);\n}\n"),
            "hat_a/main/hal_bus.c": ("    int64_t left = ", "    shared();\n    int64_t left = "),
        }, "hal_link.c"),
        "a core file nobody builds": ("units", {"core/late.c": (None, "int late;\n")}, "late.c"),
        "a main file nobody builds": ("units", {"hat_a/main/late.c": (None, "int late;\n")}, "late.c"),
        "flash from the start": ("flash", {"hat_a/main/app_main.c": ("    hal_esp32_start();\n", "    nvs_flash_init();\n    hal_esp32_start();\n")},
                                 "app_main.c"),
        "flash from the link task without an epoch": ("flash", {"hat_a/main/hal_link.c": (
            "        slept = 0;\n", "        slept = 0;\n        esp_ota_mark_app_valid_cancel_rollback();\n")}, "outside a flash epoch"),
        "flash after the epoch": ("flash", {"hat_a/main/hal_link.c": (
            "        slept = 0;\n",
            "        slept = 0;\n        bp_board_flash_begin(board);\n        bp_board_flash_end(board);\n        nvs_commit(0);\n")},
            "outside a flash epoch"),
        "flash hidden in a macro": ("flash", {"hat_a/main/hal_link.c": ("#define LINK_STACK 8192\n",
                                              "#define LINK_STACK 8192\n#define SAVE() nvs_commit(0)\n")}, "a macro"),
        "a platform switch in core": ("portable", {"core/diag.c": (None, "\n#ifdef ESP_PLATFORM\n#endif\n")}, "diag.c"),
        "an ESP-IDF option in core": ("portable", {"core/board.c": (None, "\n#if defined(X) || CONFIG_IDF_TARGET_ESP32\n#endif\n")},
                                      "board.c"),
        "volatile for a barrier": ("portable", {"core/board.h": ("    bp_word_t session;", "    volatile uint32_t session;")}, "board.h"),
        "volatile in the HAL": ("portable", {"hat_a/main/hal_link.c": (None, "\nstatic volatile int ready;\n")}, "hal_link.c"),
    }

    def tree(self, edits):
        folder = tempfile.mkdtemp(prefix="bp_static_")
        self.addCleanup(shutil.rmtree, folder, True)
        root = os.path.join(folder, "firmware")
        for part in ("core", os.path.join("hat_a", "main"), os.path.join("hat_a", "components")):
            shutil.copytree(os.path.join(_FIRMWARE, part), os.path.join(root, part))
        for name, (old, new) in edits.items():
            path = os.path.join(root, name)
            text = ""
            if os.path.exists(path):
                with open(path, encoding="utf-8") as fh:
                    text = fh.read()
            if old is None:
                text += new
            else:
                self.assertEqual(text.count(old), 1, f"{name} no longer holds the text this fault edits: {old!r}")
                text = text.replace(old, new)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
        return Tree(root)

    def test_each_rule_names_its_planted_fault(self):
        for name, (rule, edits, where) in self.FAULTS.items():
            with self.subTest(fault=name):
                problems = RULES[rule](self.tree(edits))
                self.assertTrue(any(where in problem for problem in problems), f"{where} not named in {problems}")

    def test_a_flash_write_done_right_passes(self):
        tree = self.tree({"hat_a/main/hal_link.c": ("        slept = 0;\n", """        slept = 0;
        if (bp_board_flash_request(board)) {
            bp_board_flash_begin(board);
            nvs_commit(0);
            bp_board_flash_end(board);
        }
""")})
        self.assertEqual(flash_problems(tree), [])
        self.assertEqual(bus_task_problems(tree), [])

    def test_another_way_to_add_a_source_is_refused(self):
        for text in ('target_sources(${COMPONENT_LIB} PRIVATE "x.c")\n', "file(GLOB more core/*.c)\n"):
            with self.subTest(text=text):
                with self.assertRaises(AssertionError):
                    self.tree({"hat_a/components/bp_core/CMakeLists.txt": (None, text)})


class QemuCoversEveryIntegerFamily(unittest.TestCase):
    """Acceptance 6: what the two host runners can run is what --qemu-vectors runs on the ESP32."""

    NATIVE = os.path.join(_REPO, "native")

    def test_both_builds_together_run_every_family_and_every_vector_file(self):
        known = set()
        for runner in ("guard_vectors.c", "kernel_vectors.c"):
            with open(os.path.join(_FIRMWARE, "host", runner), encoding="utf-8") as fh:
                # any comparison of the family's name, not only fwbuild's own pattern
                known |= set(re.findall(r'strcmp\(family,\s*"(\w+)"\)', fh.read()))
        self.assertLessEqual({"stop", "generator", "setpoint_validate", "tracker", "wrong_way", "clamp"}, known)
        plain, tracker = (fwbuild.qemu_families(self.NATIVE, t) for t in (0, 1))
        self.assertEqual({name for _k, name, _f in plain + tracker}, known)
        self.assertIn("tracker", [name for _k, name, _f in tracker])
        self.assertIn("generator", [name for _k, name, _f in plain])
        files = {os.path.join(folder, name) for folder in (os.path.join(self.NATIVE, "protocol", "vectors", part)
                                                          for part in ("guards", "executor"))
                 for name in os.listdir(folder) if name.endswith(".json")}
        self.assertEqual({path for _k, _n, path in plain + tracker if path}, files, "a vector file no family reads")

    def test_a_family_without_its_file_and_a_family_that_did_not_run_are_errors(self):
        folder = tempfile.mkdtemp(prefix="bp_families_")
        self.addCleanup(shutil.rmtree, folder, True)
        shutil.copytree(os.path.join(self.NATIVE, "firmware", "host"), os.path.join(folder, "firmware", "host"),
                        ignore=shutil.ignore_patterns("build", "__pycache__"))
        shutil.copytree(os.path.join(self.NATIVE, "protocol", "vectors"), os.path.join(folder, "protocol", "vectors"),
                        ignore=shutil.ignore_patterns("__pycache__"))
        path = os.path.join(folder, "firmware", "host", "kernel_vectors.c")
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        old = '    if (strcmp(family, "stop") == 0) return kv_run_stop(text);\n'
        self.assertEqual(text.count(old), 1)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text.replace(old, old + '    if (strcmp(family, "runaway") == 0) return kv_run_stop(text);\n'))
        with self.assertRaisesRegex(ValueError, "runaway"):
            fwbuild.qemu_families(folder, 0)
        board = fwbuild.parse_vector_run("family=stop cases=1 mismatches=0 hash=00000001\nrc stop 0\n")
        problems = fwbuild.compare_vector_runs(board, board, {}, ["stop", "generator"])
        self.assertEqual(problems, ["generator: not run on the board"])


if __name__ == "__main__":
    unittest.main()
