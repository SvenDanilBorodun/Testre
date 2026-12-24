# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The HAT (A) firmware project's configuration (spec B, B03 acceptance 1; appendix protocol §8).

Nothing in the project may burn an eFuse (owner Q4): no secure boot, no flash encryption, no
anti-rollback, no ROM download-mode lock, and the signature is checked on update only, never at
boot (owner R2). The build runs only in the ESP-IDF image pinned by digest (D-B3). The partition
table, the project files and the HAL are held to the spec's text here; the container build itself
(build.sh) is local, not CI (owner Q-B1).
"""

from __future__ import annotations

import glob
import os
import re
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_HAT = os.path.join(_REPO, "native", "firmware", "hat_a")

PINNED_IMAGE = "espressif/idf@sha256:2b4f966c37eaedc19542b0637a5f850b2eff9478d8e858192aa0073d92c2dc91"

# Appendix protocol §8 and B03 acceptance 1, verbatim; a "*" ends a prefix.
FORBIDDEN = (
    "CONFIG_SECURE_BOOT",
    "CONFIG_SECURE_FLASH_ENC_ENABLED",
    "CONFIG_BOOTLOADER_APP_ANTI_ROLLBACK",
    "CONFIG_SECURE_BOOT_V2_ENABLED",
    "CONFIG_SECURE_UART_ROM_DL_MODE_*",
    "CONFIG_ESP32_DISABLE_BASIC_ROM_CONSOLE",
    "CONFIG_SECURE_SIGNED_ON_BOOT_NO_SECURE_BOOT",
)
REQUIRED = (
    "CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE",
    "CONFIG_SECURE_SIGNED_APPS_NO_SECURE_BOOT",
    "CONFIG_SECURE_SIGNED_APPS_ECDSA_SCHEME",
    "CONFIG_SECURE_SIGNED_ON_UPDATE_NO_SECURE_BOOT",
    "CONFIG_ESP_CONSOLE_NONE",
    "CONFIG_APP_REPRODUCIBLE_BUILD",
)
# The only CONFIG_SECURE_* options a defaults file may switch on: the signed-app scheme, checked on
# update. Any other one is new security hardware use (most of them burn eFuses) and needs the owner.
SECURE_ALLOWED_ON = {
    "CONFIG_SECURE_SIGNED_APPS_NO_SECURE_BOOT",
    "CONFIG_SECURE_SIGNED_APPS_ECDSA_SCHEME",
    "CONFIG_SECURE_SIGNED_ON_UPDATE_NO_SECURE_BOOT",
}
VARIANT_FILES = {"prod": 1, "bench": 2, "diag": 3}
LINE = re.compile(r"^(CONFIG_[A-Z0-9_]+)=(.*)$")


def _defaults_files():
    """Every sdkconfig.defaults* of the project tree (the QEMU runner's included), build outputs aside."""
    return sorted(p for p in glob.glob(os.path.join(_HAT, "**", "sdkconfig.defaults*"), recursive=True)
                  if "build" not in os.path.relpath(p, _HAT).split(os.sep)[:-1])


def _parse(path):
    """{option: value} of one defaults file (comments and blank lines skipped)."""
    out = {}
    with open(path, encoding="utf-8") as fh:
        for raw in fh:
            line = raw.strip()
            match = LINE.match(line)
            if match:
                out[match.group(1)] = match.group(2)
    return out


def _effective(variant):
    """The options of one variant: the common file, then the variant's file on top (ESP-IDF order)."""
    merged = _parse(os.path.join(_HAT, "sdkconfig.defaults"))
    merged.update(_parse(os.path.join(_HAT, f"sdkconfig.defaults.{variant}")))
    return merged


def _read(name):
    with open(os.path.join(_HAT, name), encoding="utf-8") as fh:
        return fh.read()


def _code(text):
    """C source without its comments, so a mention in a comment is never mistaken for a call."""
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    return re.sub(r"//[^\n]*", " ", text)


class NoEfuseBurningConfig(unittest.TestCase):
    def test_no_option_that_burns_efuses(self):
        files = _defaults_files()
        top = {os.path.basename(p) for p in files if os.path.dirname(p) == _HAT}
        self.assertEqual(top, {"sdkconfig.defaults"} | {f"sdkconfig.defaults.{v}" for v in VARIANT_FILES})
        self.assertIn(os.path.join(_HAT, "qemu_vectors", "sdkconfig.defaults"), files)
        for path in files:
            options = _parse(path)
            for option, value in options.items():
                with self.subTest(file=os.path.relpath(path, _HAT), option=option):
                    on = value.strip() == "y"
                    for forbidden in FORBIDDEN:
                        if forbidden.endswith("*"):
                            self.assertFalse(on and option.startswith(forbidden[:-1]), f"{option}=y burns an eFuse")
                        else:
                            self.assertFalse(on and option == forbidden, f"{option}=y burns an eFuse")
                    if option.startswith("CONFIG_SECURE_") and on:
                        self.assertIn(option, SECURE_ALLOWED_ON, f"{option}=y is not an allowed security option")
        for variant in VARIANT_FILES:
            with self.subTest(variant=variant):
                options = _effective(variant)
                for required in REQUIRED:
                    self.assertEqual(options.get(required), "y", f"{required} must be y")
                # The image is never signed by the build (no private key in any build): the owner
                # signs a prod image afterwards with sign_release.sh (D-B19).
                self.assertEqual(options.get("CONFIG_SECURE_BOOT_BUILD_SIGNED_BINARIES"), "n")
                # The verification key is the variant's, chosen by build.sh, never a committed path.
                self.assertNotIn("CONFIG_SECURE_BOOT_VERIFICATION_KEY", options)

    def test_the_build_image_is_the_pinned_digest(self):
        refs = []
        for name in ("build.sh", "sign_release.sh"):
            text = _read(name)
            refs += re.findall(r"espressif/idf[^\s\"'`)]*", text)
            self.assertNotIn("espressif/idf:", text, f"{name} names the image by a tag")
        for dockerfile in glob.glob(os.path.join(_HAT, "**", "Dockerfile*"), recursive=True):
            with open(dockerfile, encoding="utf-8") as fh:
                refs += re.findall(r"espressif/idf[^\s\"'`)]*", fh.read())
        self.assertTrue(refs, "no image reference found")
        self.assertEqual(set(refs), {PINNED_IMAGE})


class Variants(unittest.TestCase):
    def test_each_variant_declares_its_number_and_radio(self):
        for variant, number in VARIANT_FILES.items():
            with self.subTest(variant=variant):
                own = _parse(os.path.join(_HAT, f"sdkconfig.defaults.{variant}"))
                self.assertEqual(own.get("CONFIG_BP_VARIANT"), str(number))
                options = _effective(variant)
                if variant == "bench":
                    self.assertEqual(options.get("CONFIG_BT_ENABLED"), "y")
                    self.assertEqual(options.get("CONFIG_BT_NIMBLE_ENABLED"), "y")
                else:
                    self.assertNotEqual(options.get("CONFIG_BT_ENABLED"), "y")
        common = _parse(os.path.join(_HAT, "sdkconfig.defaults"))
        self.assertNotIn("CONFIG_BP_VARIANT", common)

    def test_the_variant_option_is_declared(self):
        text = _read(os.path.join("main", "Kconfig.projbuild"))
        self.assertRegex(text, r"config BP_VARIANT\s+int")
        self.assertRegex(text, r"range 1 3")


class CommonOptions(unittest.TestCase):
    def test_appendix_section_8_common_options(self):
        common = _parse(os.path.join(_HAT, "sdkconfig.defaults"))
        expected = {
            "CONFIG_IDF_TARGET": '"esp32"',
            "CONFIG_ESPTOOLPY_FLASHSIZE_4MB": "y",
            "CONFIG_PARTITION_TABLE_CUSTOM": "y",
            "CONFIG_PARTITION_TABLE_CUSTOM_FILENAME": '"partitions.csv"',
            "CONFIG_PARTITION_TABLE_OFFSET": "0x10000",
            "CONFIG_BOOTLOADER_LOG_LEVEL_NONE": "y",
            "CONFIG_FREERTOS_HZ": "1000",
            "CONFIG_ESP_TASK_WDT_EN": "y",
            "CONFIG_ESP_TASK_WDT_TIMEOUT_S": "1",
            "CONFIG_ESP_TASK_WDT_PANIC": "y",
            "CONFIG_ESP_TIMER_SUPPORTS_ISR_DISPATCH_METHOD": "y",
            "CONFIG_COMPILER_OPTIMIZATION_PERF": "y",
        }
        for option, value in expected.items():
            with self.subTest(option=option):
                self.assertEqual(common.get(option), value)


class PartitionTable(unittest.TestCase):
    def test_layout_is_the_specified_one_and_fits_4_mb(self):
        rows = []
        for line in _read("partitions.csv").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            rows.append([cell.strip() for cell in line.split(",")])
        names = [r[0] for r in rows]
        self.assertEqual(names, ["nvs", "otadata", "phy_init", "ota_0", "ota_1"])
        by = {r[0]: r for r in rows}
        self.assertEqual(by["nvs"][1:3], ["data", "nvs"])
        self.assertEqual(int(by["nvs"][4], 16), 0x6000)
        self.assertEqual(by["otadata"][1:3], ["data", "ota"])
        self.assertEqual(int(by["otadata"][4], 16), 0x2000)
        self.assertEqual(by["phy_init"][1:3], ["data", "phy"])
        self.assertEqual(int(by["phy_init"][4], 16), 0x1000)
        self.assertEqual(by["ota_0"][1:3], ["app", "ota_0"])
        self.assertEqual(int(by["ota_0"][3], 16), 0x20000)
        self.assertEqual(int(by["ota_0"][4], 16), 0x1E0000)
        self.assertEqual(by["ota_1"][1:3], ["app", "ota_1"])
        self.assertEqual(int(by["ota_1"][4], 16), 0x1E0000)
        # The table sits at 0x10000 (one 4 KB sector); the data partitions follow it, the apps start
        # at their 64 KB-aligned offset, and ota_1 ends inside the 4 MB flash (an ASSUMPTION until B9).
        offset = 0x10000 + 0x1000
        for name in ("nvs", "otadata", "phy_init"):
            offset += int(by[name][4], 16)
        self.assertLessEqual(offset, 0x20000)
        end = 0x20000 + 2 * 0x1E0000
        self.assertLessEqual(end, 4 * 1024 * 1024)


class ProjectFiles(unittest.TestCase):
    def test_minimal_build_and_project_version(self):
        text = _read("CMakeLists.txt")
        self.assertIn("idf_build_set_property(MINIMAL_BUILD ON)", text)
        self.assertRegex(text, r'set\(PROJECT_VER "b\$\{BP_BUILD_NUMBER\}-\$\{BP_VARIANT_NAME\}"\)')

    def test_main_keeps_the_image_description(self):
        text = _read(os.path.join("main", "CMakeLists.txt"))
        self.assertIn('"-u bp_image_desc"', text)
        desc = _code(_read(os.path.join("main", "image_desc.c")))
        self.assertIn('section(".rodata_custom_desc")', desc)
        self.assertRegex(desc, r"\{\s*'E',\s*'D',\s*'B',\s*'D'\s*\}")

    def test_the_build_number_is_one_integer(self):
        text = _read("BUILD_NUMBER").strip()
        self.assertRegex(text, r"^[1-9][0-9]*$")


class HalDrivesNoDirection(unittest.TestCase):
    """The HAT switches the bus direction from the TX line itself (D-B4, revision 7)."""

    def hal(self, name):
        return _code(_read(os.path.join("main", name)))

    def test_uart1_is_plain_uart_on_pins_19_and_18(self):
        everything = "".join(self.hal(os.path.basename(p)) for p in glob.glob(os.path.join(_HAT, "main", "*.c")))
        self.assertNotIn("UART_MODE_RS485", everything)
        self.assertNotIn("uart_set_mode", everything)
        self.assertNotIn("uart_set_rts", everything)
        bus, link = self.hal("hal_bus.c"), self.hal("hal_link.c")
        self.assertRegex(bus, r"#define BUS_TX_PIN 19\s*\n#define BUS_RX_PIN 18\s*\n")
        self.assertRegex(bus, r"uart_set_pin\(\s*BUS_UART\s*,\s*BUS_TX_PIN\s*,\s*BUS_RX_PIN\s*,\s*UART_PIN_NO_CHANGE\s*,"
                              r"\s*UART_PIN_NO_CHANGE\s*\)")
        self.assertRegex(bus, r"#define BUS_UART UART_NUM_1\s*\n#define BUS_BAUD 1000000\s*\n")
        self.assertRegex(link, r"#define LINK_UART UART_NUM_0\s*\n#define LINK_BAUD 2000000\s*\n")

    def test_boot_identity_and_the_boot_key(self):
        hal, bus = self.hal("hal_esp32.c"), self.hal("hal_bus.c")
        enable = hal.find("bootloader_random_enable()")
        draw = hal.find("esp_random()")
        disable = hal.find("bootloader_random_disable()")
        self.assertTrue(0 <= enable < draw < disable, "boot_id must be drawn with the entropy source on")
        self.assertIn("RTC_NOINIT_ATTR", hal)
        self.assertIn("esp_reset_reason()", hal)
        self.assertRegex(bus, r"pin_bit_mask = 1ULL << GPIO_NUM_0,\s*\.mode = GPIO_MODE_INPUT,"
                              r"\s*\.pull_up_en = GPIO_PULLUP_ENABLE,")
        self.assertRegex(bus, r"return gpio_get_level\(GPIO_NUM_0\) == 0;")
        self.assertRegex(bus, r"\.dispatch_method = ESP_TIMER_ISR,")


if __name__ == "__main__":
    unittest.main()
