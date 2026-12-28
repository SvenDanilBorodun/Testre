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
    r"\besp_partition_(?:write|erase)\w*|\besp_ota_\w+|\bvTaskDelay\w*|\bvTaskSuspend\w*|\bxQueue\w*|"
    r"\bxSemaphore(?!Take\(s_tick, |GiveFromISR\(s_tick, |CreateBinaryStatic\(&s_tick_buffer\))\w*|"
    r"\b(?:port|task)ENTER_CRITICAL\w*|\bpthread_\w+|\besp_restart\w*")
FLASH_CALL = re.compile(r"\b(nvs_\w+|esp_ota_\w+|esp_partition_(?:write|erase)\w*|esp_flash_(?:write|erase)\w*|"
                        r"spi_flash_(?:write|erase)\w*)\s*\(")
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
        given = dict(re.findall(r"\.(now_us|link_write|bus_send|bus_recv|io0_low|rtc_ticks)\s*=\s*(\w+)", hal))
        self.given = given
        self.bus_functions = self._reach([tasks.get("1")] + [f for m, f in given.items() if m != "link_write"])
        # the update's flash and keys (bp_hal.h bp_update_hal_t): the core calls them on the link task
        update = dict(re.findall(r"\.(save|begin|write|digest|finish|abort|select|confirm|random|authority_signed)\s*=\s*(\w+)",
                                 everything))
        self.update = update
        self.link_functions = self._reach([tasks.get("0"), given.get("link_write"), *update.values()])
        self.boot_functions = self._reach(["hal_update_boot"]) - self.link_functions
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
    if set(tree.tasks) != {"0", "1"} or not {"now_us", "link_write", "bus_send", "bus_recv", "io0_low", "rtc_ticks"} <= set(tree.given):
        problems.append(f"the two pinned tasks and the HAL's functions were not found: {tree.tasks} {tree.given}")
    if len(tree.update) != 10:
        problems.append(f"the update's functions were not found: {tree.update}")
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
    function; the boot (hal_update_boot and what only it calls) reads before the tasks run."""
    problems = []
    start = tree.functions.get("hal_esp32_start", ("", ""))[1]
    calls = [name for name, (_path, body) in tree.functions.items() if re.search(r"\bhal_update_boot\s*\(", body)]
    before, _call, after = start.partition("hal_update_boot(")
    if calls != ["hal_esp32_start"] or re.search(r"\bhal_(?:bus|link)_start\(", before) or not re.search(
            r"\bhal_bus_start\(.*\bhal_link_start\(", after, re.S):
        problems.append(f"hal_update_boot is not the start's alone, before both tasks: {calls}")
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
                if name in tree.boot_functions:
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


# Every atomic word there is. A new one is a decision: which of xcore.h's three forms it is, and which order it needs.
WORDS = {
    ("xcore.h", "head"): "the ring's", ("xcore.h", "tail"): "the ring's", ("xcore.h", "middle"): "the newest value's",
    ("board.h", "session"): "a word of its own", ("board.h", "rx_bad"): "a word of its own",
    ("board.h", "out_lost"): "a word of its own", ("kernel.h", "summary"): "a word of its own",
    ("kernel.h", "accepts"): "a word of its own", ("bp_hal.h", "progress"): "a word of its own",
    ("hal_esp32.c", "s_bus_progress"): "progress", ("hal_esp32.c", "s_idle_keep"): "idle_keep",
    ("bp_hal.h", "idle_keep"): "crosses nothing: the bus task's, across a restart",
}


def shared_word_problems(tree):
    """What crosses between the tasks is one of xcore.h's three forms; the single words are exactly ``WORDS``."""
    found, problems = set(), []
    for folder in (tree.core, tree.main):
        for name in sorted(os.listdir(folder)):
            if not name.endswith((".c", ".h")):
                continue
            code = code_of(os.path.join(folder, name))
            found |= {(name, word) for word in re.findall(
                r"(?m)^\s*(?:static\s+)?(?:RTC_NOINIT_ATTR\s+)?bp_word_t\s+\*?(\w+)(?:\[\w+\])?\s*[;,=]", code)}
            other = re.sub(r"typedef _Atomic uint32_t bp_word_t;|_Static_assert\([^;]*;", "", code)
            problems += [f"{name}: {word} beside bp_word_t" for word in re.findall(r"\b_Atomic\b|\batomic_[a-z]+_t\b|"
                                                                                r"\batomic_(?:u?int|bool|flag|ptr)\w*", other)]
    problems += [f"{name}: the word {word} is not in the list" for name, word in sorted(found - set(WORDS))]
    return problems + [f"{name}: no word {word} any more" for name, word in sorted(set(WORDS) - found)]


def watchdog_problems(tree):
    """Both tasks are under the 1 s task watchdog: each subscribes once before its loop and feeds it once in every pass.
    Only ``unwatched`` leaves it, for the two calls that check a signature, at the idle task's priority, and it
    comes back on its only way out. And the idle tasks are watched: after every sample the link task waits until its
    core's idle task has run, however fast the host is."""
    problems = []
    for core, name in sorted(tree.tasks.items()):
        before, loop, inside = tree.functions[name][1].partition("for (;;) {")
        if not loop or before.count("esp_task_wdt_add(NULL)") != 1:
            problems.append(f"{name} does not subscribe to the task watchdog before its loop")
        if len(re.findall(r"(?m)^        esp_task_wdt_reset\(\);", inside)) != 1:
            problems.append(f"{name} does not feed the task watchdog in every pass")
    link, idled, start = (re.sub(r"\s+", " ", tree.functions.get(name, ("", ""))[1]) for name in ("link_task", "idled", "hal_link_start"))
    if not (re.search(r"bp_board_link_monitor\(board, &monitor\)\) esp_restart\(\); xSemaphoreTake\(s_idled, pdMS_TO_TICKS\(IDLE_WAIT_MS\)\); \} \}$", link)
            and idled.strip() == "xSemaphoreGive(s_idled); return true; }"
            and re.search(r"xSemaphoreCreateBinaryStatic\(&s_idled_buffer\); ESP_ERROR_CHECK\(esp_register_freertos_idle_hook_for_cpu\(idled, 0\)\); "
                          r"xTaskCreateStaticPinnedToCore\(link_task, .*, 0\); \}$", start)
            and sum(code.count("s_idled") for code in tree.text.values()) == 6):
        problems.append("the link task may starve the idle task")
    for path, code in sorted(tree.text.items()):
        for call in re.findall(r"esp_task_wdt_(?:delete|deinit|reconfigure)\w*", code):
            problems.append(f"{os.path.basename(path)}: {call}")
    allowed = "hal_update.c: esp_task_wdt_delete"
    if allowed in problems:
        problems.remove(allowed)
        body = re.sub(r"\s+", " ", tree.functions.get("unwatched", ("", ""))[1])
        if not re.search(r"priority = uxTaskPriorityGet\(NULL\); esp_err_t result; ESP_ERROR_CHECK\(esp_task_wdt_delete\(NULL\)\); "
                         r"vTaskPrioritySet\(NULL, tskIDLE_PRIORITY\); result = call\(\); vTaskPrioritySet\(NULL, priority\); "
                         r"ESP_ERROR_CHECK\(esp_task_wdt_add\(NULL\)\); return result; \}$", body):
            problems.append("unwatched does not come back under the watchdog and to its priority")
        users = sorted(name for name, (_path, text) in tree.functions.items() if re.search(r"\bunwatched\(", text))
        if users != ["authority_signed", "finish"]:
            problems.append(f"unwatched is for the two calls that check a signature alone: {users}")
    boot = re.sub(r"\s+", " ", tree.functions.get("hal_update_boot", ("", ""))[1])
    if not re.search(r"int trial, aborted, good; vTaskPrioritySet\(NULL, tskIDLE_PRIORITY\); .*open_nvs\(\); .*"
                     r"vTaskPrioritySet\(NULL, priority\); return good; \}$", boot) or boot.count("return") != 1:
        problems.append("the start's flash work does not let the idle task run")
    return problems


def link_write_problems(tree):
    """``uart_write_bytes`` spins while its buffer is full: every write to the link asks for the room first."""
    problems, total = [], 0
    for unit in tree.link_units:
        bodies = [body for path, body in tree.functions.values() if path == unit]
        asked = r"if \(uart_get_tx_buffer_free_size\(LINK_UART, &room\) != ESP_OK \|\| room < n\) return 0;\s*return uart_write_bytes\("
        writes = tree.text[unit].count("uart_write_bytes(")
        total += writes
        if sum(len(re.findall(asked, body)) for body in bodies) != writes:
            problems.append(f"{os.path.basename(unit)}: uart_write_bytes without asking for the room first")
    return problems + ([] if total else ["nobody writes to the link"])


def wake_problems(tree):
    """No task is woken by a task notification: given from core 0 right after a flash write, ESP-IDF's parks a task of core
    1 where core 1 never looks (hal_bus.c). The tick's semaphore does not."""
    return [f"{os.path.basename(path)}: {name}" for path, code in sorted(tree.text.items())
            for name in re.findall(r"\b\w*TaskNotify\w*", code)]


def idle_keep_problems(tree):
    """The two words that outlive a restart have one reader and one writer, the kernel on the bus task."""
    problems = []
    for path, code in tree.text.items():
        calls = {name: len(re.findall(rf"\b{name}\(", code)) for name in ("bp_idle_keep", "bp_idle_since")}
        want = {"kernel.c": 1, "watchdog.c": 1}.get(os.path.basename(path), 0)      # the call; the definition
        problems += [f"{os.path.basename(path)}: {name} {n} times" for name, n in calls.items() if n != want]
        uses = len(re.findall(r"\bs_idle_keep\b", code))
        if uses != (2 if os.path.basename(path) == "hal_esp32.c" else 0):
            problems.append(f"{os.path.basename(path)}: s_idle_keep {uses} times")
    return problems


# What hal_update.c alone can get wrong, for the soft board has a flash, keys and random numbers of its own: per function what
# it has to say, in this order (white space apart). Most of it shows under QEMU too, in minutes and only by its harm.
UPDATE_FACTS = {
    "hal_update_boot": (
        "trial = esp_ota_get_state_partition(s_running, &mine) != ESP_OK ? BP_DFU_UNREAD : mine == ESP_OTA_IMG_PENDING_VERIFY ? BP_DFU_ON_TRIAL : BP_DFU_SETTLED;",
        "aborted = esp_ota_get_state_partition(s_slot, &other) == ESP_OK && (other == ESP_OTA_IMG_ABORTED || other == ESP_OTA_IMG_INVALID);",
        "bp_dfu_start(info, &hal_update, NULL, (uint8_t)trial, (uint8_t)aborted);"),
    "save": ("result = nvs_set_blob(s_nvs, NVS_KEY, record, sizeof *record);", "if (result == ESP_OK) result = nvs_commit(s_nvs);",
             "return paused(result);"),
    "name_slot": ("entry.ota_state = ESP_OTA_IMG_VALID;", "esp_partition_erase_range(table,", "esp_partition_write(table,", "if (!paused(result)) return 0;",
                  "return esp_partition_read(table,", "memcmp(&reads, &entry, sizeof entry) == 0;"),
    "name_running": ("|| entry[k].crc != bootloader_common_ota_select_crc(&entry[k])) continue;",
                     "if (own >= 0 && entry[own].ota_state == ESP_OTA_IMG_PENDING_VERIFY) return 0;", "first = own >= 0 ? 1 - own : active >= 0 ? 1 - active : 0;",
                     "for (k = 0; k < 2; k++) {", "seq += seq % 2u == mine ? 1u : 2u;", "if (!name_slot(table, k == 0 ? first : 1 - first, seq)) return 0;"),
    "keep": ("return name_running();",),
    "begin": ("result = esp_ota_begin(s_slot,",),
    "finish": ("return unwatched(end_ota) == ESP_OK;",),
    "end_ota": ("result = esp_ota_end(s_ota);", "return result;"),
    "wipe": ("esp_partition_erase_range(s_slot, 0, s_slot->erase_size);",),
    "select_slot": ("result = esp_ota_set_boot_partition_skip_validate(s_slot);", "return paused(result);"),
    "confirm": ("ours = esp_ota_get_boot_partition() == s_running;", "if (ours) result = esp_ota_mark_app_valid_cancel_rollback();",
                "return ours ? paused(result) : name_running();"),
    "true_random": ("bootloader_random_enable();", "esp_fill_random(out, n);", "bootloader_random_disable();"),
    "check_authority": ("{0x04, BP_AUTHORITY_KEY};", "esp_err_t result = ESP_FAIL;", "&key) != PSA_SUCCESS) return ESP_FAIL;",
                        "if (psa_verify_message(key, PSA_ALG_ECDSA(PSA_ALG_SHA_256), s_signed.message, s_signed.n, s_signed.signature, 64) == "
                        "PSA_SUCCESS) result = ESP_OK;", "return result;"),
    "authority_signed": ("return unwatched(check_authority) == ESP_OK;",),
}


def update_problems(tree):
    """hal_update.c says what the core takes its word for."""
    problems = []
    for name, facts in UPDATE_FACTS.items():
        path, body = tree.functions.get(name, ("", ""))
        body, at = re.sub(r"\s+", " ", body), 0
        for fact in facts:
            found = body.find(re.sub(r"\s+", " ", fact), at)
            if found < 0:
                problems.append(f"{name} no longer says, in its place: {fact}")
                break
            at = found + 1
    return problems


RULES = {"update": update_problems, "units": unit_list_problems, "bus": bus_task_problems, "flash": flash_problems, "portable": portability_problems,
         "words": shared_word_problems, "watchdog": watchdog_problems, "room": link_write_problems,
         "idle": idle_keep_problems, "wake": wake_problems}


class UnitsFromTheBuild(unittest.TestCase):
    def test_every_core_file_is_built_and_every_unit_has_its_task(self):
        tree = Tree(_FIRMWARE)
        self.assertEqual(unit_list_problems(tree), [])
        names = [os.path.basename(p) for p in tree.bus_units]
        self.assertIn("kernel.c", names)
        self.assertIn("bp_msgs.c", names, "the generated codec runs on the bus task too")
        self.assertEqual([n for n in names if n.startswith("hal_")], ["hal_bus.c"])
        self.assertEqual([os.path.basename(p) for p in tree.link_units], ["hal_link.c", "hal_update.c"])


class BusTaskDoesNotAllocate(unittest.TestCase):
    def test_no_unit_of_the_bus_task_allocates_logs_or_touches_flash(self):
        self.assertEqual(bus_task_problems(Tree(_FIRMWARE)), [])


class FlashOnlyFromTheLinkTask(unittest.TestCase):
    def test_every_flash_call_is_the_link_tasks_and_inside_an_epoch(self):
        self.assertEqual(flash_problems(Tree(_FIRMWARE)), [])


class TheHalsOwnRules(unittest.TestCase):
    def test_the_shared_words_the_watchdogs_the_room_and_the_kept_words(self):
        for rule in ("words", "watchdog", "room", "idle", "wake", "update"):
            with self.subTest(rule=rule):
                self.assertEqual(RULES[rule](Tree(_FIRMWARE)), [])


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
        "malloc in the gravity model": ("bus", {"core/gravity.c": (None, "\nvoid *bp_g(void) { return malloc(4); }\n")}, "gravity.c"),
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
        "the bus task takes another semaphore than its tick's": ("bus", {"hat_a/main/hal_bus.c": (
            "    size_t got = 0;\n", "    size_t got = 0;\n    xSemaphoreTake(s_flash, portMAX_DELAY);\n")}, "hal_bus.c"),
        "the tick notifies the task": ("wake", {"hat_a/main/hal_bus.c": (
            "    xSemaphoreGiveFromISR(s_tick, &woken);\n", "    vTaskNotifyGiveFromISR(s_bus_task, &woken);\n")}, "hal_bus.c"),
        "a core file nobody builds": ("units", {"core/late.c": (None, "int late;\n")}, "late.c"),
        "a main file nobody builds": ("units", {"hat_a/main/late.c": (None, "int late;\n")}, "late.c"),
        "flash from the start": ("flash", {"hat_a/main/app_main.c": ("    hal_esp32_start();\n", "    nvs_flash_init();\n    hal_esp32_start();\n")},
                                 "app_main.c"),
        "flash from the link task without an epoch": ("flash", {"hat_a/main/hal_link.c": (
            "        xSemaphoreTake(s_idled, pdMS_TO_TICKS(IDLE_WAIT_MS));\n", "        xSemaphoreTake(s_idled, pdMS_TO_TICKS(IDLE_WAIT_MS));\n        esp_ota_mark_app_valid_cancel_rollback();\n")}, "outside a flash epoch"),
        "flash after the epoch": ("flash", {"hat_a/main/hal_link.c": (
            "        xSemaphoreTake(s_idled, pdMS_TO_TICKS(IDLE_WAIT_MS));\n",
            "        xSemaphoreTake(s_idled, pdMS_TO_TICKS(IDLE_WAIT_MS));\n        bp_board_flash_begin(board);\n        bp_board_flash_end(board);\n        nvs_commit(0);\n")},
            "outside a flash epoch"),
        "the record is written outside an epoch": ("flash", {"hat_a/main/hal_update.c": (
            "    bp_board_flash_begin(s_board);\n    result = nvs_set_blob(", "    result = nvs_set_blob(")}, "nvs_set_blob outside a flash epoch"),
        "the boot's reads once more, from the link task": ("flash", {"hat_a/main/hal_link.c": (
            "        xSemaphoreTake(s_idled, pdMS_TO_TICKS(IDLE_WAIT_MS));\n", "        xSemaphoreTake(s_idled, pdMS_TO_TICKS(IDLE_WAIT_MS));\n        hal_update_boot(NULL, board);\n")}, "nvs_open outside a flash epoch"),
        "the boot reads the flash beside the running tasks": ("flash", {"hat_a/main/hal_esp32.c": (
            "    if (!hal_update_boot(&info, &s_board)) esp_restart();",
            "    hal_link_start(&s_board);\n    if (!hal_update_boot(&info, &s_board)) esp_restart();")}, "before both tasks"),
        "the image is checked and the link task stays off the watchdog": ("watchdog", {"hat_a/main/hal_update.c": (
            "    ESP_ERROR_CHECK(esp_task_wdt_add(NULL));\n", "")}, "come back"),
        "a way out of the check that forgets the watchdog": ("watchdog", {"hat_a/main/hal_update.c": (
            "    result = call();\n", "    result = call();\n    if (result != ESP_OK) return result;\n")}, "come back"),
        "the check starves the idle task's watchdog": ("watchdog", {"hat_a/main/hal_update.c": (
            "    ESP_ERROR_CHECK(esp_task_wdt_delete(NULL));\n    vTaskPrioritySet(NULL, tskIDLE_PRIORITY);\n",
            "    ESP_ERROR_CHECK(esp_task_wdt_delete(NULL));\n")}, "come back"),
        "the start's flash work starves the idle task": ("watchdog", {"hat_a/main/hal_update.c": (
            "    int trial, aborted, good;\n    vTaskPrioritySet(NULL, tskIDLE_PRIORITY);\n", "    int trial, aborted, good;\n")}, "let the idle task run"),
        "the link task never lets the idle task run": ("watchdog", {"hat_a/main/hal_link.c": (
            "        xSemaphoreTake(s_idled, pdMS_TO_TICKS(IDLE_WAIT_MS));\n", "        vTaskDelay(1);\n")}, "may starve the idle task"),
        "it asks and does not wait": ("watchdog", {"hat_a/main/hal_link.c": (
            "xSemaphoreTake(s_idled, pdMS_TO_TICKS(IDLE_WAIT_MS))", "xSemaphoreTake(s_idled, 0)")}, "may starve the idle task"),
        "it asks the other core's idle task": ("watchdog", {"hat_a/main/hal_link.c": (
            "idle_hook_for_cpu(idled, 0)", "idle_hook_for_cpu(idled, 1)")}, "may starve the idle task"),
        "it answers for the idle task itself": ("watchdog", {"hat_a/main/hal_link.c": (
            "                bp_board_link_rx(board, buf, (size_t)r);\n", "                bp_board_link_rx(board, buf, (size_t)r);\n                xSemaphoreGive(s_idled);\n")},
            "may starve the idle task"),
        "a write leaves the watchdog too": ("watchdog", {"hat_a/main/hal_update.c": (
            "static int name_running(void)\n", "static int another(void)\n{\n    return unwatched(NULL) == ESP_OK;\n}\n\nstatic int name_running(void)\n")}, "alone"),
        "the link task leaves the watchdog by itself": ("watchdog", {"hat_a/main/hal_link.c": (
            "        xSemaphoreTake(s_idled, pdMS_TO_TICKS(IDLE_WAIT_MS));\n", "        xSemaphoreTake(s_idled, pdMS_TO_TICKS(IDLE_WAIT_MS));\n        esp_task_wdt_delete(NULL);\n")}, "hal_link.c"),
        "a confirm marks the old image's entry": ("update", {"hat_a/main/hal_update.c": (
            "    ours = esp_ota_get_boot_partition() == s_running;\n", "    ours = 1;\n")}, "confirm"),
        "an update confirms an image on trial": ("update", {"hat_a/main/hal_update.c": (
            "if (own >= 0 && entry[own].ota_state == ESP_OTA_IMG_PENDING_VERIFY) return 0;", "")}, "name_running"),
        "an entry whose checksum is wrong counts": ("update", {"hat_a/main/hal_update.c": (
            "if (entry[k].ota_seq == UINT32_MAX || entry[k].crc != bootloader_common_ota_select_crc(&entry[k])) continue;",
            "if (entry[k].ota_seq == UINT32_MAX) continue;")}, "name_running"),
        "the entry that names us is written first": ("update", {"hat_a/main/hal_update.c": (
            "first = own >= 0 ? 1 - own :", "first = own >= 0 ? own :")}, "name_running"),
        "nobody reads back what was written": ("update", {"hat_a/main/hal_update.c": (
            "           memcmp(&reads, &entry, sizeof entry) == 0;", "           1;")}, "name_slot"),
        "an aborted image is not seen": ("update", {"hat_a/main/hal_update.c": (
            "    aborted = esp_ota_get_state_partition(s_slot, &other) == ESP_OK &&", "    aborted = 0 && esp_ota_get_state_partition(s_slot, &other) == ESP_OK &&")},
            "hal_update_boot"),
        "the record is not committed": ("update", {"hat_a/main/hal_update.c": (
            "    if (result == ESP_OK) result = nvs_commit(s_nvs);\n", "")}, "save"),
        "the generator is not fed": ("update", {"hat_a/main/hal_update.c": ("    bootloader_random_enable();\n", "")}, "true_random"),
        "the authority signs everything": ("update", {"hat_a/main/hal_update.c": (
            "s_signed.signature, 64) == PSA_SUCCESS)", "s_signed.signature, 64) == PSA_SUCCESS || 1)")}, "check_authority"),
        "the signature of an image is not asked": ("update", {"hat_a/main/hal_update.c": (
            "    return unwatched(end_ota) == ESP_OK;", "    (void)unwatched(end_ota);\n    return 1;")}, "finish"),
        "keep only says so": ("update", {"hat_a/main/hal_update.c": ("    (void)ctx;\n    return name_running();\n", "    (void)ctx;\n    return 1;\n")}, "keep"),
        "only one of the two entries is written": ("update", {"hat_a/main/hal_update.c": (
            "        if (!name_slot(table, k == 0 ? first : 1 - first, seq)) return 0;\n",
            "        if (k == 0 && !name_slot(table, first, seq)) return 0;\n")}, "name_running"),
        "flash hidden in a macro": ("flash", {"hat_a/main/hal_link.c": ("#define LINK_STACK 8192\n",
                                              "#define LINK_STACK 8192\n#define SAVE() nvs_commit(0)\n")}, "a macro"),
        "a platform switch in core": ("portable", {"core/diag.c": (None, "\n#ifdef ESP_PLATFORM\n#endif\n")}, "diag.c"),
        "an ESP-IDF option in core": ("portable", {"core/board.c": (None, "\n#if defined(X) || CONFIG_IDF_TARGET_ESP32\n#endif\n")},
                                      "board.c"),
        "volatile for a barrier": ("portable", {"core/board.h": ("    bp_word_t session;", "    volatile uint32_t session;")}, "board.h"),
        "a word nobody decided on": ("words", {"core/kernel.h": ("    bp_word_t summary; ", "    bp_word_t collision;\n    bp_word_t summary; ")},
                                     "collision"),
        "an atomic flag of another type": ("words", {"hat_a/main/hal_link.c": ("static StaticTask_t s_link_tcb;\n",
                                           "static StaticTask_t s_link_tcb;\nstatic atomic_bool s_ready;\n")}, "atomic_bool"),
        "the bus task is not watched": ("watchdog", {"hat_a/main/hal_bus.c": ("    ESP_ERROR_CHECK(esp_task_wdt_add(NULL));\n", "")},
                                        "bus_task does not subscribe"),
        "the bus task feeds only once": ("watchdog", {"hat_a/main/hal_bus.c": ("        esp_task_wdt_reset();\n", "")},
                                         "bus_task does not feed"),
        "the link task is not watched": ("watchdog", {"hat_a/main/hal_link.c": ("    ESP_ERROR_CHECK(esp_task_wdt_add(NULL));\n", "")},
                                         "link_task does not subscribe"),
        "the link task feeds it only when a byte came": ("watchdog", {"hat_a/main/hal_link.c": (
            "        esp_task_wdt_reset();\n", "        if (avail > 0) esp_task_wdt_reset();\n")}, "link_task does not feed"),
        "the link task writes without asking": ("room", {"hat_a/main/hal_link.c": (
            "    if (uart_get_tx_buffer_free_size(LINK_UART, &room) != ESP_OK || room < n) return 0;\n", "    (void)room;\n")},
            "without asking"),
        "a second writer of the idle time": ("idle", {"core/board.c": (None, "\nvoid bp_q(bp_board_t *b) { bp_idle_keep(b->hal->idle_keep, 0); }\n")},
                                             "board.c"),
        "the HAL clears the idle time": ("idle", {"hat_a/main/hal_esp32.c": ("    boot_info(&info);\n", "    boot_info(&info);\n    s_idle_keep[0] = 0;\n")},
                                         "s_idle_keep"),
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
        tree = self.tree({"hat_a/main/hal_link.c": ("        xSemaphoreTake(s_idled, pdMS_TO_TICKS(IDLE_WAIT_MS));\n", """        waits = 0;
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
    """Acceptance 6: what the two host runners can run is what --qemu-vectors runs on the ESP32, the collision stop's float
    families (B16) too."""

    NATIVE = os.path.join(_REPO, "native")

    def test_both_builds_together_run_every_family_and_every_vector_file(self):
        known = set()
        for runner in ("guard_vectors.c", "kernel_vectors.c"):
            with open(os.path.join(_FIRMWARE, "host", runner), encoding="utf-8") as fh:
                # any comparison of the family's name, not only fwbuild's own pattern
                known |= set(re.findall(r'strcmp\(family,\s*"(\w+)"\)', fh.read()))
        self.assertLessEqual({"stop", "generator", "setpoint_validate", "tracker", "wrong_way", "clamp", "gravity",
                              "collision"}, known)
        plain, tracker = (fwbuild.qemu_families(self.NATIVE, t) for t in (0, 1))
        self.assertEqual({name for _k, name, _f in plain + tracker}, known)
        self.assertIn("tracker", [name for _k, name, _f in tracker])
        self.assertIn("generator", [name for _k, name, _f in plain])
        files = {os.path.join(folder, name) for folder in (os.path.join(self.NATIVE, "protocol", "vectors", part)
                                                          for part in ("guards", "executor", "collision"))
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
