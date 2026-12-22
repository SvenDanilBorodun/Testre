# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""An installer Windows refuses to start never locks the update dialog.

``os.startfile`` raises when the administrator prompt is declined or forbidden. The dialog has no
close button, so with both of its buttons left disabled the student could only kill the program.
A failed launch now ends like a failed download: both buttons work, the status line says that an
administrator has to approve the update, and „Erneut versuchen" starts the installer that is
already downloaded and verified instead of downloading it again.

``_show_update_dialog`` and ``_launch_installer_and_exit`` run from their own source against a
stand-in Tk (the CI venv has none); the downloader is the real one, reading a fake response into a
temporary directory.
"""

import hashlib
import os
import tempfile
import textwrap
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from gui.app import update_checker

_GUI_SRC = Path(__file__).resolve().parents[1] / "gui" / "app" / "gui_app.py"
_BODY = b"MZ" + b"\x00" * 5000
_SHA = hashlib.sha256(_BODY).hexdigest()


def _cancelled(path):
    """What Windows raises when the administrator prompt is declined (ERROR_CANCELLED)."""
    exc = OSError(22, "The operation was canceled by the user", path)
    exc.winerror = 1223
    raise exc


def _blocked(path):
    """A launch a policy forbids (ERROR_ACCESS_DISABLED_BY_POLICY)."""
    exc = OSError(13, "This program is blocked by group policy", path)
    exc.winerror = 1260
    raise exc


class _Exited(Exception):
    pass


class _Widget:
    def __init__(self, *args, **options):
        self.options = options
        self.alive = True

    def config(self, **options):
        if not self.alive:
            raise RuntimeError("invalid command name")   # what Tk answers for a destroyed widget
        self.options.update(options)

    def winfo_exists(self):
        return self.alive

    def __getattr__(self, name):
        return lambda *args, **kwargs: 0


class _Var:
    def __init__(self, value=None):
        self.value = value

    def set(self, value):
        self.value = value


class _Response:
    headers = {"Content-Length": str(len(_BODY))}

    def __init__(self):
        self._rest = _BODY

    def read(self, _size):
        chunk, self._rest = self._rest, b""
        return chunk

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _Dialog:
    """The real dialog over a stand-in Tk; ``launches`` answers each ``os.startfile`` in turn."""

    def __init__(self, tmp, launches, sha=_SHA):
        self.launches = list(launches)
        self.started, self.downloads, self.log, self.checks = [], [], [], []
        self.widgets, self.status, self.after = [], None, []
        self.tmp = tmp
        ns = self._namespace()
        source = _GUI_SRC.read_text(encoding="utf-8")
        for name in ("_show_update_dialog", "_launch_installer_and_exit"):
            start = source.index(f"    def {name}(self")
            rest = source[start:]
            end = rest.find("\n    def ", 10)
            exec(compile(textwrap.dedent(rest[:end]), str(_GUI_SRC), "exec"), ns)  # noqa: S102
        root = types.SimpleNamespace(after=lambda _ms, fn: self.after.append(fn), winfo_x=lambda: 0, winfo_y=lambda: 0,
                                     winfo_width=lambda: 900, winfo_height=lambda: 700)
        app = types.SimpleNamespace(
            root=root, _log=self.log.append, _set_status=lambda _s: None,
            _run_prerequisite_checks=lambda: self.checks.append("checks"),
            _stop_camera_previews=lambda: None, _stop_camera_bridge=lambda: None,
            _stop_phone_server=lambda: None, _stop_rs_control_server=lambda: None)
        app._launch_installer_and_exit = types.MethodType(ns["_launch_installer_and_exit"], app)
        ns["_show_update_dialog"](app, {"version": "9.9.9", "download_url": "http://x/EduBotics_Setup.exe",
                                        "sha256": sha})

    def _namespace(self):
        def widget(*args, **options):
            made = _Widget(*args, **options)
            self.widgets.append(made)
            return made

        def string_var(value=None):
            self.status = _Var(value)
            return self.status

        def startfile(path):
            self.started.append(path)
            self.launches.pop(0)(path)

        def leave(code):
            raise _Exited(code)

        class InlineThread:
            def __init__(self, target, daemon=None):
                self.start = target

        return {
            "tk": types.SimpleNamespace(Toplevel=widget, DoubleVar=_Var, StringVar=string_var, BOTH="both",
                                        LEFT="left", CENTER="center", DISABLED="disabled", NORMAL="normal"),
            "ttk": types.SimpleNamespace(Frame=widget, Label=widget, Progressbar=widget, Button=widget),
            "os": types.SimpleNamespace(startfile=startfile, _exit=leave),
            "sys": types.SimpleNamespace(stdout=_Widget(), stderr=_Widget()),
            "threading": types.SimpleNamespace(Thread=InlineThread),
            "theme_mod": types.SimpleNamespace(FONT_FAMILY="f"),
            "webview_window": types.SimpleNamespace(destroy_all=lambda: None),
            "docker_manager": types.SimpleNamespace(stop_keepalive=lambda: None),
            "update_checker": update_checker, "APP_VERSION": "1.0.0",
            "_apply_window_icon": lambda _dialog: None,
        }

    def button(self, *labels):
        return next(w for w in self.widgets if w.options.get("text") in labels)

    @property
    def update(self):
        return self.button("Jetzt aktualisieren", "Erneut versuchen")

    @property
    def skip(self):
        return self.button("Ohne Update fortfahren")

    def pump(self):
        while self.after:
            self.after.pop(0)()

    def click(self, button, pump=True):
        """A click on a disabled button does nothing, as in Tk."""
        if button.options.get("state", "normal") == "disabled":
            raise AssertionError("the button is disabled: %s" % button.options["text"])

        def urlopen(_request, timeout=None):
            self.downloads.append(timeout)
            return _Response()

        with patch.object(tempfile, "tempdir", self.tmp), \
                patch("gui.app.update_checker.urllib.request.urlopen", urlopen):
            button.options["command"]()
            if pump:
                self.pump()


class TheUpdateDialogAfterAFailedLaunch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.installer = os.path.join(self.tmp, "EduBotics_Setup.exe")

    def _assert_usable(self, dialog):
        self.assertEqual(dialog.update.options.get("state"), "normal")
        self.assertEqual(dialog.update.options["text"], "Erneut versuchen")
        self.assertEqual(dialog.skip.options.get("state"), "normal")

    def test_a_declined_administrator_prompt_leaves_both_buttons_working(self):
        dialog = _Dialog(self.tmp, [_cancelled])
        dialog.click(dialog.update)
        self._assert_usable(dialog)
        self.assertIn("Administrator", dialog.status.value)
        self.assertNotIn("canceled", dialog.status.value)

    def test_another_launch_error_leaves_both_buttons_working_and_names_its_code(self):
        dialog = _Dialog(self.tmp, [_blocked])
        dialog.click(dialog.update)
        self._assert_usable(dialog)
        self.assertIn("Administrator", dialog.status.value)
        self.assertIn("1260", dialog.status.value)
        self.assertNotIn("blocked", dialog.status.value)

    def test_a_retry_starts_the_downloaded_installer_without_downloading_again(self):
        dialog = _Dialog(self.tmp, [_cancelled, lambda _path: None])
        dialog.click(dialog.update)
        with self.assertRaises(_Exited):
            dialog.click(dialog.update)
        self.assertEqual(len(dialog.downloads), 1)
        self.assertEqual(dialog.started, [self.installer] * 2)

    def test_a_second_refusal_leaves_the_buttons_working_too(self):
        dialog = _Dialog(self.tmp, [_cancelled, _cancelled])
        dialog.click(dialog.update)
        dialog.click(dialog.update)
        self._assert_usable(dialog)
        self.assertEqual(len(dialog.downloads), 1)

    def test_a_changed_installer_is_never_started_but_downloaded_again(self):
        dialog = _Dialog(self.tmp, [_cancelled, lambda path: self.assertEqual(Path(path).read_bytes(), _BODY)])
        dialog.click(dialog.update)
        Path(self.installer).write_bytes(b"MZ something else")
        with self.assertRaises(_Exited):
            dialog.click(dialog.update)
        self.assertEqual(len(dialog.downloads), 2)

    def test_a_deleted_installer_is_downloaded_again(self):
        for sha in (_SHA, ""):
            with self.subTest(sha=bool(sha)):
                dialog = _Dialog(self.tmp, [_cancelled, lambda _path: None], sha=sha)
                dialog.click(dialog.update)
                os.remove(self.installer)
                with self.assertRaises(_Exited):
                    dialog.click(dialog.update)
                self.assertEqual(len(dialog.downloads), 2)

    def test_without_an_advertised_checksum_the_kept_file_is_started_again(self):
        dialog = _Dialog(self.tmp, [_cancelled, lambda _path: None], sha="")
        dialog.click(dialog.update)
        with self.assertRaises(_Exited):
            dialog.click(dialog.update)
        self.assertEqual(len(dialog.downloads), 1)

    def test_continuing_without_the_update_runs_the_checks_as_after_a_failed_download(self):
        dialog = _Dialog(self.tmp, [_cancelled])
        dialog.click(dialog.update)
        dialog.click(dialog.skip)
        self.assertEqual(dialog.checks, ["checks"])
        self.assertTrue(any("Update übersprungen" in line for line in dialog.log))

    def test_a_retry_the_student_left_behind_never_starts_the_installer(self):
        """„Ohne Update fortfahren" stays usable while a retry runs; the installer must not then
        close the window the student is working in."""
        dialog = _Dialog(self.tmp, [_cancelled, lambda _path: None])
        dialog.click(dialog.update)
        dialog.click(dialog.update, pump=False)
        toplevel = dialog.widgets[0]
        toplevel.destroy = lambda: [setattr(w, "alive", False) for w in dialog.widgets]
        dialog.click(dialog.skip)
        self.assertEqual(len(dialog.started), 1)


class TheKeptInstallerIsCheckedBeforeAnotherStart(unittest.TestCase):
    def test_only_an_unchanged_file_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "EduBotics_Setup.exe")
            self.assertFalse(update_checker.installer_is_intact(path, _SHA))
            self.assertFalse(update_checker.installer_is_intact(path, ""))
            Path(path).write_bytes(_BODY)
            self.assertTrue(update_checker.installer_is_intact(path, _SHA))
            self.assertTrue(update_checker.installer_is_intact(path, f" {_SHA.upper()} "))
            self.assertTrue(update_checker.installer_is_intact(path, None))
            self.assertFalse(update_checker.installer_is_intact(path, "00" * 32))
            self.assertFalse(update_checker.installer_is_intact(tmp, ""), "a directory is no installer")


if __name__ == "__main__":
    unittest.main()
