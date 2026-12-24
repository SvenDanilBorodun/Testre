# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Cameras by their links (spec C, C4-10b (a), acceptance 4 and 10): ``native/capture/edubotics_capture/mf_devices.py`` and
the owner of the open cameras, without OpenCV.

Media Foundation, DirectShow and Windows' device tree are a small world of COM objects in Python here (``Windows``), called
through the module's own prototypes: a wrong place in a table, a text cut short or an object never released shows. That the
real ones are at those places is the Windows leg's (``native/tests/test_capture_sites.py``).
"""

import ctypes
import pathlib
import sys
import threading
import time
import types
import unittest
from unittest import mock
import uuid

_REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_REPO / "native" / "tests" / "tools")]
import fake_pc  # noqa: E402
from edubotics_capture import backend, bridge, mf_devices, roles, texts_de, watch  # noqa: E402  (fake_pc put native/capture there)
from edubotics_capture import cameras as camera_owner  # noqa: E402

_INSTANCE = r"USB\VID_0C45&PID_{pid}&MI_00\7&{at}&0&0000"
_LINK = r"\\?\usb#vid_0c45&pid_{pid}&mi_00#7&{at}&0&0000#{{e5323777-f976-4f5b-9b55-b94699c46e44}}\global"
_DSHOW_LINK = r"\\?\usb#vid_0c45&pid_{pid}&mi_00#7&{at}&0&0000#{{65e8773d-8f56-11d0-a3b9-00a0c9223196}}\global"


class Com:
    """An object whose table has a Python function at the given places. ``alive`` counts references as Windows does."""

    def __init__(self, world, name, **methods):
        self.world, self.name, self.alive = world, name, 1
        slots = {2: (ctypes.c_long, (), self._release)}
        slots.update({int(slot[1:]): how for slot, how in methods.items()})
        self._functions = []
        table = (ctypes.c_void_p * (max(slots) + 1))()
        for slot, (result, types, function) in slots.items():
            made = ctypes.CFUNCTYPE(result, ctypes.c_void_p, *types)(lambda this, *given, function=function: function(*given))
            self._functions.append(made)
            table[slot] = ctypes.cast(made, ctypes.c_void_p)
        self._table = table
        self._object = (ctypes.c_void_p * 1)(ctypes.addressof(table))
        self.pointer = ctypes.addressof(self._object)
        world.objects.append(self)

    def _release(self):
        self.alive -= 1
        return 0


def _put(at, value):
    ctypes.cast(at, ctypes.POINTER(ctypes.c_void_p))[0] = value


def _guid(at):
    return uuid.UUID(bytes_le=ctypes.string_at(at, 16))


class Windows:
    """``cameras``: ``(link, name, arrived, place, HRESULT of its activation)`` in Media Foundation's order."""

    P, U32, HRESULT = ctypes.c_void_p, ctypes.c_uint32, ctypes.c_long

    def __init__(self, cameras, dshow=()):
        self.cameras, self.dshow = list(cameras), list(dshow)
        self.objects, self.memory, self.shut_down = [], {}, []
        self.asked = None
        self.GetTickCount64 = lambda: 10 ** 15       # milliseconds: this PC runs since long before 1601
        self.numbers = {}                        # link: the last part of the parent's instance, where Windows has one of its own

    # ── memory Windows hands out and wants back ─────────────────────────────

    def _text(self, text):
        buffer = ctypes.create_unicode_buffer(text)
        self.memory[ctypes.addressof(buffer)] = buffer
        return ctypes.addressof(buffer)

    def CoTaskMemFree(self, at):
        del self.memory[ctypes.cast(at, ctypes.c_void_p).value]

    # ── Media Foundation ───────────────────────────────────────────────────

    def CoInitializeEx(self, reserved, kind):
        return 0

    def MFStartup(self, version, kind):
        return 0

    def MFCreateAttributes(self, into, count):
        def set_guid(key, value):
            self.asked = _guid(key), _guid(value)
            return 0
        _put(into, Com(self, "attributes", _24=(self.HRESULT, (self.P, self.P), set_guid)).pointer)
        return 0

    def MFEnumDeviceSources(self, attributes, devices, count):
        assert self.asked == (uuid.UUID("c60ac5fe-252a-478f-a0ef-bc8fa5f7cad3"), uuid.UUID("8ac3587a-4ae7-42d8-99e0-0a6013eef90f"))
        array = (ctypes.c_void_p * max(1, len(self.cameras)))(*[self._activate(*camera) for camera in self.cameras])
        self.memory[ctypes.addressof(array)] = array
        _put(devices, ctypes.addressof(array))
        ctypes.cast(count, ctypes.POINTER(ctypes.c_uint32))[0] = len(self.cameras)
        return 0

    def _activate(self, link, name, arrived, place, code=0):
        texts = {uuid.UUID("58f0aad8-22bf-4f8a-bb3d-d2c4978c6e2f"): link, uuid.UUID("60d0e559-52f8-4fa2-bbce-acdb34a8ec01"): name}

        def allocated_string(key, text, length):
            value = texts.get(_guid(key))
            if value is None:
                return ctypes.c_long(0xC00D36E6).value               # MF_E_ATTRIBUTENOTFOUND
            _put(text, self._text(value))
            ctypes.cast(length, ctypes.POINTER(ctypes.c_uint32))[0] = len(ctypes.create_unicode_buffer(value)) - 1
            return 0

        def activate_object(kind, into):
            assert _guid(kind) == uuid.UUID("279a808d-aec7-40c8-9c6b-a6b492c78a66")
            if code == 0:
                _put(into, Com(self, "source").pointer)
            return ctypes.c_long(code).value

        def shutdown_object():
            self.shut_down.append(link)
            return 0
        return Com(self, link, _13=(self.HRESULT, (self.P, self.P, self.P), allocated_string),
                   _33=(self.HRESULT, (self.P, self.P), activate_object), _34=(self.HRESULT, (), shutdown_object)).pointer

    # ── DirectShow ─────────────────────────────────────────────────────────

    def CoCreateInstance(self, what, outer, context, kind, into):
        assert _guid(what) == uuid.UUID("62be5d10-60eb-11d0-bd3b-00a0c911ce86")

        def class_enumerator(category, enumerator, flags):
            assert _guid(category) == uuid.UUID("860bb310-5d01-11d0-bd3b-00a0c911ce86")
            if not self.dshow:
                return 1
            left = list(self.dshow)

            def following(count, moniker, fetched):
                if not left:
                    return 1
                _put(moniker, self._moniker(left.pop(0)))
                return 0
            _put(enumerator, Com(self, "monikers", _3=(self.HRESULT, (self.U32, self.P, self.P), following)).pointer)
            return 0
        _put(into, Com(self, "maker", _3=(self.HRESULT, (self.P, self.P, self.U32), class_enumerator)).pointer)
        return 0

    def _moniker(self, link):
        def read(name, value, log):
            if ctypes.wstring_at(name) != "DevicePath" or link is None:
                return ctypes.c_long(0x80070002).value
            words = ctypes.cast(value, ctypes.POINTER(ctypes.c_uint64))
            words[0], words[1] = 8, self._text(link)
            return 0

        def bind(context, left, kind, into):
            _put(into, Com(self, "bag", _3=(self.HRESULT, (self.P, self.P, self.P), read)).pointer)
            return 0
        return Com(self, "moniker", _9=(self.HRESULT, (self.P, self.P, self.P, self.P), bind)).pointer

    def VariantClear(self, value):
        del self.memory[value[1]]
        return 0

    # ── the device tree ────────────────────────────────────────────────────

    @staticmethod
    def _answer(value, into, size, kind=None):
        if value is None:
            return 0x25                                             # CR_NO_SUCH_VALUE
        ctypes.memmove(into, value, len(value))
        size._obj.value = len(value)
        return 0

    def CM_Get_Device_Interface_PropertyW(self, link, key, kind, into, size, flags):
        instance = link.value[4:].rpartition("#")[0].replace("#", "\\").upper() if link.value.startswith("\\\\?\\") else None
        return self._answer(instance and (instance + "\0").encode("utf-16-le"), into, size)

    def CM_Locate_DevNodeW(self, node, instance, flags):
        for at, camera in enumerate(self.cameras, 1):
            if camera[0][4:].rpartition("#")[0].replace("#", "\\").upper() == instance.value:
                node._obj.value = at
                return 0
        return 0x0D

    def CM_Get_Parent(self, parent, node, flags):
        parent._obj.value = node.value + 100
        return 0

    def CM_Get_DevNode_PropertyW(self, node, key, kind, into, size, flags):
        link, _, arrived, place, *_ = self.cameras[(node.value - 1) % 100]
        if key._obj.number == 102:
            return self._answer(arrived.to_bytes(8, "little") if arrived else None, into, size)
        if key._obj.number == 256:                                  # which device it is, and only the parent is asked
            assert node.value > 100
            whole = "USB\\" + link.split("#")[1].upper().rpartition("&MI_")[0] + "\\" + self.numbers.get(link, "5&2A5F0B2&0&3")
            return self._answer((whole + "\0").encode("utf-16-le"), into, size)
        if node.value > 100:                                        # the socket is the parent's
            return self._answer((place + "\0").encode("utf-16-le"), into, size)
        return self._answer("0000.0014.0000.003.000.000\0".encode("utf-16-le"), into, size)


def _camera(at, pid=6366, name="Innomaker-U20CAM-1080P", arrived=0, code=0):
    return (_LINK.format(pid=pid, at=at), name, arrived or 1000 + at, f"Port_#{at:04}.Hub_#0002", code)


class TheList(unittest.TestCase):

    def _in(self, world):
        mf_devices._start_of_windows.cache_clear()
        for patch in (mock.patch.object(ctypes, "WinDLL", lambda name: world, create=True),
                      mock.patch.object(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE, create=True),
                      mock.patch.object(sys, "platform", "win32"), mock.patch.object(mf_devices, "_started", False)):
            patch.start()
            self.addCleanup(patch.stop)
        return world

    def _nothing_is_left(self, world):
        self.assertEqual([one.name for one in world.objects if one.alive != 0], [])
        self.assertEqual(world.memory, {})

    def test_every_camera_with_its_link_its_name_and_its_socket_in_the_order_of_the_list(self):
        world = self._in(Windows([_camera(3), _camera(1, 6367, "Kamera für Schüler \U0001F600")]))
        self.assertEqual(mf_devices.plugged(), [
            mf_devices.Device(_LINK.format(pid=6366, at=3), "Innomaker-U20CAM-1080P", 1003, "Port_#0003.Hub_#0002"),
            mf_devices.Device(_LINK.format(pid=6367, at=1), "Kamera für Schüler \U0001F600", 1001, "Port_#0001.Hub_#0002")])
        self._nothing_is_left(world)

    def test_a_serial_number_is_the_maker_s_and_never_windows_own_invention(self):
        """The camera is a part of the device in the socket; that one has the number."""
        numbered, plain = _camera(1), _camera(2)
        world = self._in(Windows([numbered, plain, (r"\\?\usb#vid_1111&pid_2222#SN77#{x}\global", "Eine", 7, "Port_#0001.Hub_#0001"),
                                  (r"\\?\usb#vid_1111&pid_2222#6&1&0&2#{x}\global", "Keine", 8, "")]))
        world.numbers[numbered[0]] = "200901010001"
        self.assertEqual([device.serial for device in mf_devices.plugged()], ["200901010001", "", "SN77", ""])
        self._nothing_is_left(world)

    def test_a_time_before_windows_started_stays_and_is_called_so(self):
        """Two of one model may have changed their sockets while the PC was off, and Windows calls each by its socket. The time
        stays what it is: a plug that bounces changes it, and 0 would be equal to every other 0."""
        now = int((time.time() + 11_644_473_600) * 10_000_000)
        hour = 3600 * 10_000_000
        world = self._in(Windows([_camera(1, arrived=now - 3 * hour), _camera(2, arrived=now - hour), _camera(3, arrived=now)]))
        world.GetTickCount64 = lambda: 2 * 3600 * 1000
        self.assertEqual([(device.arrived, device.is_from_before) for device in mf_devices.plugged()],
                         [(now - 3 * hour, True), (now - hour, False), (now, False)])
        mf_devices._start_of_windows.cache_clear()
        world.GetTickCount64 = lambda: 3600 * 1000 - 5000        # the clock was put forward by five seconds since
        self.assertEqual([(device.arrived, device.is_from_before) for device in mf_devices.plugged()],
                         [(now - 3 * hour, True), (now - hour, False), (now, False)])

    def test_no_camera_is_an_empty_list(self):
        world = self._in(Windows([]))
        self.assertEqual(mf_devices.plugged(), [])
        self.assertEqual(mf_devices.plugged(dshow=True), [])
        self._nothing_is_left(world)

    def test_what_windows_does_not_know_is_left_out_and_the_camera_is_not(self):
        world = self._in(Windows([("not a device's link", "Kamera", 0, "")]))
        self.assertEqual(mf_devices.plugged(), [mf_devices.Device("not a device's link", "Kamera")])
        self._nothing_is_left(world)

    def test_directshow_s_order_under_media_foundation_s_links(self):
        """The rollback counts in an order of its own; the kit's links are the same."""
        cameras = [_camera(1), _camera(2), _camera(3)]
        world = self._in(Windows(cameras, dshow=[_DSHOW_LINK.format(pid=6366, at=3), None, _DSHOW_LINK.format(pid=6366, at=1)]))
        listed = mf_devices.plugged(dshow=True)
        self.assertEqual([device.link for device in listed], [cameras[2][0], "", cameras[0][0]])
        self.assertEqual(listed[0], mf_devices.plugged()[2])
        self._nothing_is_left(world)

    def test_the_process_counts_as_the_opencv_it_opens_with(self):
        """Under the rollback's variable OpenCV opens by DirectShow's positions: Media Foundation's list would name another
        camera at each of them."""
        cameras = [_camera(1), _camera(2)]
        self._in(Windows(cameras, dshow=[_DSHOW_LINK.format(pid=6366, at=at) for at in (2, 1)]))
        cv2 = types.SimpleNamespace(CAP_DSHOW=700, CAP_MSMF=1400)
        for chosen, order in (("dshow", [1, 0]), ("msmf", [0, 1]), ("", [0, 1])):
            with self.subTest(chosen=chosen), mock.patch.dict(sys.modules, {"cv2": cv2}), \
                    mock.patch.dict("os.environ", {"EDUBOTICS_CAMERA_BACKEND": chosen}):
                self.assertEqual([device.link for device in backend.plugged()], [cameras[at][0] for at in order])

    def test_windows_own_reason_why_a_camera_does_not_open(self):
        cameras = [_camera(1), _camera(2, code=mf_devices.E_ACCESSDENIED), _camera(3, code=0xC00D3704)]
        world = self._in(Windows(cameras))
        self.assertEqual([mf_devices.why_not(camera[0]) for camera in cameras], [0, mf_devices.E_ACCESSDENIED, 0xC00D3704])
        self.assertIsNone(mf_devices.why_not(_camera(4)[0]))
        self.assertEqual(world.shut_down, [cameras[0][0]], "one that opened is given back")
        self._nothing_is_left(world)

    def test_an_answer_that_is_a_failure_raises_and_leaves_nothing(self):
        world = self._in(Windows([_camera(1)]))
        world.MFEnumDeviceSources = lambda *given: ctypes.c_long(0x80070005).value
        with self.assertRaisesRegex(OSError, "0x80070005"):
            mf_devices.plugged()
        self._nothing_is_left(world)


class TheTitle(unittest.TestCase):

    def test_the_page_reads_which_socket_a_camera_is_in(self):
        self.assertEqual(mf_devices.title(mf_devices.Device("l", "Innomaker", 0, "Port_#0003.Hub_#0001")),
                         "Innomaker (USB-Anschluss 3, Hub 1)")
        self.assertEqual(mf_devices.title(mf_devices.Device("l", "Innomaker", 0, "")), "Innomaker")

    def test_a_kind_is_read_out_of_what_the_kit_keeps(self):
        """The link and the title of any socket give the one kind; another product, maker or name is another one."""
        link = _LINK.format(pid=6366, at=1)
        device = mf_devices.Device(link, "Kamera (USB 2.0)", 5, "Port_#0003.Hub_#0001")
        kind = mf_devices.model(link, mf_devices.title(device))
        self.assertEqual(kind, (("0c45", "6366"), "Kamera (USB 2.0)"))
        self.assertEqual(kind, mf_devices.model_of(device._replace(link=_LINK.format(pid=6366, at=9).upper(), place="")))
        self.assertNotEqual(kind, mf_devices.model_of(device._replace(link=_LINK.format(pid=6367, at=1))))
        self.assertNotEqual(kind, mf_devices.model_of(device._replace(name="Kamera")))
        self.assertEqual(mf_devices.model("swd#virtual", "x" * 200), (None, "x" * mf_devices.NAME_MAX))


def _jpeg(name):
    """The header of a 640 x 480 JPEG, a scan and its end: no decoder is asked here."""
    return (b"\xff\xd8\xff\xc0\x00\x11\x08" + (480).to_bytes(2, "big") + (640).to_bytes(2, "big") + b"\x03" + b"\0" * 9
            + b"\xff\xc4\x00\x02" + b"\xff\xda\x00\x02" + name.encode() + b"\xff\xd9")


class TheRoles(unittest.TestCase):
    """The readers of two roles on the simulated PC, without a listener for their pictures."""

    def setUp(self):
        self.a = fake_pc.Camera("A", frames=[_jpeg("A")])
        self.b = fake_pc.Camera("B", fake_pc.WRIST_KIND, frames=[_jpeg("B")])
        self.pc = fake_pc.PC(self.a, self.b)
        self.cameras = camera_owner.Cameras(self.pc.open_source, self.pc.plugged, self.pc.why_not, lambda: False)
        self.roles = roles.Roles()
        self.workers = []
        self.addCleanup(self._stop)
        for module, name in ((watch, "LOOK_S"), (bridge, "RETRY_S"), (bridge, "CLOSING_S")):
            patch = mock.patch.object(module, name, 0.02)
            patch.start()
            self.addCleanup(patch.stop)

    def _stop(self):
        for worker in self.workers:
            worker.stop()
        for worker in self.workers:
            worker.join(10)
        self.assertEqual(self.pc.opened_twice, [])

    def _start(self, **roles_of):
        now = [0.0]
        self.roles.assign(fake_pc.entries(self.roles, self.pc, **roles_of), self.pc.plugged(), 0.0)

        def look():
            now[0] += 0.5
            self.roles.look(self.pc.plugged(), now[0])
        for role in roles_of:
            seat = bridge.Seat(role, False, self.cameras, self.roles, look)
            self.workers.append(bridge.RoleWorker(0, role, seat))
        self.look = look
        for worker in self.workers:
            worker.start()
        return self.workers

    def _wait(self, what):
        end = time.monotonic() + 20
        while not what():
            self.assertLess(time.monotonic(), end, [(worker.index.state, self.pc.opens) for worker in self.workers])
            time.sleep(0.005)

    def _shows(self, worker, name):
        item, _ = worker.latest()
        return item is not None and item[0].jpeg == _jpeg(name)

    def test_a_replug_in_another_order_never_binds_a_role_to_another_link(self):
        """A goes, and B is the first of the list; A comes back as the second one. Whoever counted would open B in A's role."""
        one, two = self._start(scene=self.a, gripper=self.b)
        self._wait(lambda: self._shows(one, "A") and self._shows(two, "B"))
        self.pc.pull(self.a)
        self._wait(lambda: one.index.state == roles.LOST)
        self.assertEqual(one.index.sentence, texts_de.CAPTURE_LOST_DE.format(role="Szenen-Kamera"))
        opened = len(self.pc.opens)
        for _ in range(20):
            self.look()
        self.assertEqual(len(self.pc.opens), opened, "position 0 is B's now, and nobody opens it")
        self.pc.plug(self.a, 1)
        self.assertEqual([device.link for device in self.pc.plugged()], [self.b.link(), self.a.link()])
        self._wait(lambda: len(self.pc.opens) == opened + 1 and one.index.state == bridge.STREAMING)
        self.assertEqual(self.pc.opens[-1], (self.a.link(), "A", False))
        self.assertTrue(self._shows(one, "A") and self._shows(two, "B"))

    def test_a_changed_link_takes_the_role_with_it(self):
        one, two = self._start(scene=self.a, gripper=self.b)
        self._wait(lambda: self._shows(one, "A") and self._shows(two, "B"))
        self.pc.pull(self.a)
        self._wait(lambda: one.index.state == roles.LOST)
        self.pc.plug(self.a, 5)
        self._wait(lambda: one.index.state == bridge.STREAMING)
        self.assertEqual(self.pc.opens[-1], (self.a.link(), "A", False))

    def test_two_of_one_model_that_were_swapped_are_opened_by_nobody(self):
        twin = fake_pc.Camera("T", frames=[_jpeg("T")])
        self.pc.plug(twin, 3)
        one, two = self._start(scene=self.a, gripper=twin)
        self._wait(lambda: self._shows(one, "A") and self._shows(two, "T"))
        for camera in (self.a, twin):
            self.pc.pull(camera)
        self._wait(lambda: one.index.state == two.index.state == roles.LOST)
        opened = len(self.pc.opens)
        self.pc.plug(self.a, 3), self.pc.plug(twin, 1)
        self._wait(lambda: one.index.state == two.index.state == roles.UNSURE)
        for _ in range(20):
            self.look()
        self.assertEqual(len(self.pc.opens), opened)
        self.assertIn("neu zuordnen", one.index.sentence)

    def test_a_plug_that_bounces_within_an_open_shows_by_its_time_and_without_one_nothing_opens(self):
        """Windows lists by socket: the list after is the one before, but for the time. In between position 0 was B's. With 0
        for a time that is from before Windows' start the two were equal, and the wrist's camera was the tower's."""
        for how in ("given", "from before", "none", "none of B"):
            with self.subTest(times=how):
                pc = fake_pc.PC(self.a, self.b)
                bounces = [True]

                def plugged():
                    listed = sorted(pc.plugged(), key=lambda device: device.place)
                    return [device._replace(is_from_before=how == "from before", arrived=0 if how == "none" or (
                        how == "none of B" and device.link == self.b.link()) else device.arrived) for device in listed]

                def open_source(at, tower):
                    bounced = bounces and bounces.pop()
                    if bounced:
                        pc.pull(self.a)
                    pc.cameras.sort(key=lambda camera: camera.socket)
                    source = pc.open_source(at, tower)
                    if bounced:
                        pc.plug(self.a, 1)
                    return source
                owner = camera_owner.Cameras(open_source, plugged, pc.why_not, lambda: False)
                with self.assertRaises(camera_owner.Unavailable) as refused:
                    owner.open(plugged()[0], False, threading.Event())
                is_timed = how in ("given", "from before")
                self.assertEqual(refused.exception.cause, camera_owner.ABSENT if is_timed else camera_owner.UNTIMED)
                self.assertEqual([name for _, name, _ in pc.opens], ["B"] if is_timed else [])
                self.assertFalse(pc.open)
        virtual = mf_devices.Device(r"\\?\root#camera#0000#{x}\global", "Virtuell", 0)
        pc = fake_pc.PC(self.a)
        owner = camera_owner.Cameras(pc.open_source, lambda: [*pc.plugged(), virtual], pc.why_not, lambda: False)
        owner.open(pc.plugged()[0], False, threading.Event()).release()           # one without a cable never arrived, and stays

    def test_a_list_that_changes_around_an_open_is_a_close(self):
        pulled = []

        def hand():
            if not pulled:
                pulled.append(True)
                self.pc.pull(self.a), self.pc.plug(self.a, 1)       # it is the second one now
        self.pc.while_opening = hand
        asked = self.pc.plugged()[0]
        with self.assertRaises(camera_owner.Unavailable) as refused:
            self.cameras.open(asked, False, threading.Event())
        self.assertEqual(refused.exception.cause, camera_owner.ABSENT)
        self.assertEqual([name for _, name, _ in self.pc.opens], ["B"])
        self.assertFalse(self.pc.open, "B was opened, and closed unread")
        camera = self.cameras.open(self.pc.plugged()[1], False, threading.Event())       # what it is plugged in as now
        self.assertEqual(list(self.pc.open), [self.a])
        camera.release()


if __name__ == "__main__":
    unittest.main()
