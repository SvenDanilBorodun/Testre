# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The firmware core is portable C: no ESP-IDF include anywhere under ``native/firmware/core``
(spec B, B03 acceptance 3; main spec §2). Everything the board does goes through ``bp_hal.h``,
which the ESP32 (``hat_a/main/hal_esp32.c``) and the host harness implement.
"""

from __future__ import annotations

import os
import re
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_CORE = os.path.join(_REPO, "native", "firmware", "core")
INCLUDE = re.compile(r'^\s*#\s*include\s*[<"]([^>"]+)[>"]', re.M)
FORBIDDEN = re.compile(r"^(esp_|freertos/|driver/|hal/|soc/|rom/|sdkconfig\.h$)")


def _sources():
    for dirpath, _dirs, files in os.walk(_CORE):
        for name in files:
            if name.endswith((".c", ".h")):
                yield os.path.join(dirpath, name)


class CoreHasNoIdfIncludes(unittest.TestCase):
    def test_no_core_file_includes_an_idf_header(self):
        files = list(_sources())
        self.assertGreaterEqual(len(files), 10)
        for path in files:
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            for header in INCLUDE.findall(text):
                with self.subTest(file=os.path.relpath(path, _REPO), header=header):
                    self.assertIsNone(FORBIDDEN.match(header), f"{header} is an ESP-IDF header")

    def test_the_hal_is_the_one_seam(self):
        # bp_hal.h exists and no core file names a FreeRTOS or ESP-IDF symbol outside comments.
        self.assertTrue(os.path.isfile(os.path.join(_CORE, "bp_hal.h")))
        symbol = re.compile(r"\b(xTask\w*|vTask\w*|xSemaphore\w*|esp_\w+|uart_\w+|gpio_\w+|portMAX_DELAY)\b")
        for path in _sources():
            with open(path, encoding="utf-8") as fh:
                code = re.sub(r"/\*.*?\*/|//[^\n]*", " ", fh.read(), flags=re.S)
            with self.subTest(file=os.path.relpath(path, _REPO)):
                self.assertEqual(symbol.findall(code), [])


if __name__ == "__main__":
    unittest.main()
