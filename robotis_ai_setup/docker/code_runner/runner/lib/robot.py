"""Roboter-API für EduBotics-Programme (Python).

    import robot
    robot.home()
    robot.move_to([0.15, 0.0, 0.05])
    ziel = robot.find("wuerfel")
    if ziel:
        robot.move_above(ziel)

Jede Funktion schickt einen Aufruf an den Roboter und wartet auf die Antwort.
Lehnt der Roboter etwas ab, gibt es einen RobotError mit deutscher Meldung.

GENERATED FILE — do not edit by hand. Rendered from the table in
physical_ai_server/workflow/robot_api.py; test_robot_api_generated.py
refuses a drift and documents how to regenerate.
"""

from __future__ import annotations

import errno
import itertools
import json
import os
import re
import socket
import struct
import sys
import threading
import time
import unicodedata

# The call budget the robot enforces. This floor is a courtesy — the server
# sleeps on the same numbers, and that is the boundary, never this.
MAX_CALLS_PER_S = 200.0
BURST = 50
PERCEPTION_MAX_PER_S = 20.0
PERCEPTION_BURST = 5
MAX_FRAME_BYTES = 65536

_SOCKET_ENV = 'CODE_RPC_SOCKET'
_TOKEN_ENV = 'CODE_RUN_TOKEN'
# On Windows the address in CODE_RPC_SOCKET is the run's named pipe.
_PIPE_PREFIX = '\\\\.\\pipe\\'
_PIPE_WAIT_S = 2.0

# The public calls — the functions below. Right before each one the
# launcher's live-values hook may report the program's variables (_Rpc.
# before_call); the library's own `__` calls never trigger it.
_PUBLIC_METHODS = frozenset({
    'beep', 'close_gripper', 'close_on_object', 'count', 'counter_add',
    'counter_get', 'counter_reset', 'descend_to', 'drop_at', 'find', 'grasp',
    'home', 'is_holding', 'lift', 'log', 'mark_done', 'move_above', 'move_to',
    'object_position', 'open_gripper', 'pickup', 'pin', 'pin_current',
    'replay', 'sees', 'speak', 'toast', 'tone', 'wait', 'wait_until_held',
    'wait_until_seen', 'zeige', 'ziel',
})

_NO_CONNECTION_DE = ('Keine Verbindung zum Roboter — das Programm muss über '
                     'Roboter Studio gestartet werden.')
_CONNECTION_LOST_DE = 'Die Verbindung zum Roboter ist abgebrochen.'
_FRAME_TOO_BIG_DE = 'Der Aufruf ist zu groß für den Roboter.'
_BAD_REPLY_DE = 'Der Roboter hat unverständlich geantwortet.'
_NOT_A_GREIFZIEL_DE = 'Hier wird ein Greifziel erwartet — das Ergebnis von find, wenn es etwas gefunden hat.'
_GREIFZIEL_AS_TARGET_DE = 'Ein Greifziel gehört nicht hierher — hier wird der Name eines Ziels oder ein Punkt (x, y, z) erwartet. Über ein gefundenes Objekt fährt robot.move_above(…), greifen tut robot.grasp(…), an seiner Stelle ablegen geht mit robot.drop_at(robot.object_position(…)).'
_NOT_SENDABLE_DE = 'Ein Wert in diesem Aufruf kann nicht an den Roboter geschickt werden — erlaubt sind Zahlen, Texte, Wahrheitswerte und Listen davon.'
_NOT_AN_OBJECT_DE = ('Hier wird ein Objekt-Name (z. B. "wuerfel") oder eine '
                     'Greifobjekt-Klasse erwartet.')


class RobotError(Exception):
    """Der Roboter hat einen Aufruf abgelehnt; str(e) ist die deutsche Meldung."""


class Greifziel:
    """Ein gefundenes Objekt (von robot.find) — ein Handle für die Greif-Schritte."""

    __slots__ = ('_h',)

    def __init__(self, handle):
        self._h = int(handle)

    def __repr__(self):
        return f'Greifziel({self._h})'

    def __eq__(self, other):
        return isinstance(other, Greifziel) and other._h == self._h

    def __hash__(self):
        return hash(('Greifziel', self._h))


class _Bucket:
    """A token bucket that SLEEPS until a token is available (never drops)."""

    def __init__(self, rate, burst):
        self._rate = float(rate)
        self._burst = float(burst)
        self._tokens = float(burst)
        self._last = time.monotonic()
        self._lock = threading.Lock()

    def take(self):
        while True:
            with self._lock:
                now = time.monotonic()
                self._tokens = min(self._burst,
                                   self._tokens + (now - self._last) * self._rate)
                self._last = now
                if self._tokens >= 1.0:
                    self._tokens -= 1.0
                    return
                wait = (1.0 - self._tokens) / self._rate
            time.sleep(wait)


class _Pipe:
    """The run's named pipe, opened as a file, with the calls _Rpc makes on a
    socket."""

    def __init__(self, path):
        give_up = time.monotonic() + _PIPE_WAIT_S
        while True:
            try:
                self._file = open(path, 'r+b', buffering=0)
                return
            except OSError as exc:
                if exc.errno == errno.EMFILE:
                    raise
                # Else every instance of the pipe is taken for a moment, or all
                # of them just ended and the next is being made.
                if isinstance(exc, PermissionError) or time.monotonic() >= give_up:
                    # For the log: the student reads no stderr.
                    print("the robot's pipe does not open:", exc, file=sys.stderr, flush=True)
                    raise RobotError(_NO_CONNECTION_DE) from None
            time.sleep(0.01)

    def sendall(self, data):
        view = memoryview(data)
        while len(view):
            view = view[self._file.write(view):]

    def recv_into(self, view, n):
        return self._file.readinto(view[:n])

    def close(self):
        self._file.close()


class _Rpc:
    """The one client: framing, token, the rate floor, the reply unwrapping.

    Every socket byte of this module is written or read here, and every
    write is preceded by the rate floor — a structural property the server
    package's tests assert over this file.

    ``before_call`` is the launcher's live-values hook (``None`` outside
    Roboter Studio): called on the calling thread right before every public
    call, it may send one ``__vars`` frame of its own. Whatever it does, the
    call itself goes ahead unchanged: an exception out of it switches the hook
    off for the rest of the run and never reaches the program."""

    def __init__(self):
        self._sock = None
        self._lock = threading.RLock()
        self._next_id = 0
        self._calls = _Bucket(MAX_CALLS_PER_S, BURST)
        self._perception = _Bucket(PERCEPTION_MAX_PER_S, PERCEPTION_BURST)
        self.project_root = None
        self.before_call = None

    def connect(self, path, token, project_root=None):
        """Connect and greet; the launcher calls this, or the first call does
        from the two environment variables. A reconnect (no project root
        given) keeps the launcher's."""
        with self._lock:
            if self._sock is not None:
                return
            self._sock = self._open(path)
            if project_root is not None:
                self.project_root = project_root
            self.call('__hello', [token], 'call')

    @staticmethod
    def _open(path):
        if path.startswith(_PIPE_PREFIX):
            return _Pipe(path)
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            sock.connect(path)
        except OSError:
            sock.close()
            raise RobotError(_NO_CONNECTION_DE) from None
        return sock

    def _ensure_connected(self):
        if self._sock is not None:
            return
        path = os.environ.get(_SOCKET_ENV)
        token = os.environ.get(_TOKEN_ENV)
        if not path or not token:
            raise RobotError(_NO_CONNECTION_DE)
        self.connect(path, token)

    def _rate_floor(self, kind):
        self._calls.take()
        if kind == 'perception':
            self._perception.take()

    def _position(self):
        """(file, line) of the student's own frame, for the status display."""
        try:
            frame = sys._getframe(3)
        except ValueError:
            return None, None
        path = frame.f_code.co_filename
        if type(path) is not str:
            # A code object compiled with a str SUBCLASS as its file name
            # would run that subclass's own methods here.
            return None, None
        if self.project_root and path.startswith(self.project_root):
            path = os.path.relpath(path, self.project_root).replace(os.sep, '/')
        else:
            path = os.path.basename(path)
        return path, int(frame.f_lineno)

    def call(self, method, args, kind):
        hook = self.before_call
        if hook is not None and method in _PUBLIC_METHODS:
            try:
                hook()
            except Exception:  # noqa: BLE001 — the live values never break a call
                self.before_call = None
        with self._lock:
            self._ensure_connected()
            self._rate_floor(kind)
            self._next_id += 1
            request = {'id': self._next_id, 'm': method, 'a': list(args)}
            file, line = self._position()
            if file is not None:
                request['f'] = file
                request['l'] = line
            try:
                data = json.dumps(request, ensure_ascii=False,
                                  separators=(',', ':')).encode('utf-8')
            except (TypeError, ValueError, RecursionError):
                # Nothing is sent: the connection stays usable.
                raise RobotError(_NOT_SENDABLE_DE) from None
            if len(data) > MAX_FRAME_BYTES:
                raise RobotError(_FRAME_TOO_BIG_DE)
            try:
                self._sock.sendall(struct.pack('>I', len(data)) + data)
                reply = self._read_reply()
            except OSError:
                self.close()
                raise RobotError(_CONNECTION_LOST_DE) from None
            except RobotError:
                # A connection the robot ended, or a reply that cannot be read,
                # is closed: the next call connects again with the run's token
                # instead of writing into a dead socket.
                self.close()
                raise
        if reply.get('ok') is True:
            return reply.get('r')
        raise RobotError(str(reply.get('e') or _BAD_REPLY_DE))

    def _recv_exact(self, n):
        buf = bytearray(n)
        view = memoryview(buf)
        got = 0
        while got < n:
            k = self._sock.recv_into(view[got:], n - got)
            if k == 0:
                raise RobotError(_CONNECTION_LOST_DE)
            got += k
        return bytes(buf)

    def _read_reply(self):
        (length,) = struct.unpack('>I', self._recv_exact(4))
        if length > MAX_FRAME_BYTES:
            raise RobotError(_BAD_REPLY_DE)
        try:
            reply = json.loads(self._recv_exact(length).decode('utf-8'))
        except ValueError:
            raise RobotError(_BAD_REPLY_DE) from None
        if not isinstance(reply, dict):
            raise RobotError(_BAD_REPLY_DE)
        return reply

    def close(self):
        with self._lock:
            sock, self._sock = self._sock, None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass


_rpc = _Rpc()


def _handle(value):
    if isinstance(value, Greifziel):
        return value._h
    raise RobotError(_NOT_A_GREIFZIEL_DE)


def _target(value):
    if isinstance(value, Greifziel):
        raise RobotError(_GREIFZIEL_AS_TARGET_DE)
    return value


def _type_name(value):
    if isinstance(value, str):
        return value
    if isinstance(value, type) and issubclass(value, Greifobjekt):
        return value.name or _type_name_for(value.__name__)
    raise RobotError(_NOT_AN_OBJECT_DE)


def _greifziel(r):
    if isinstance(r, dict) and 'h' in r:
        return Greifziel(r['h'])
    return None


def _point(r):
    if isinstance(r, (list, tuple)) and len(r) == 3:
        return (float(r[0]), float(r[1]), float(r[2]))
    return None


# What zeige() sends: a JSON-safe rendering of any value, bounded as a WHOLE
# (a character budget spent across the tree) so the frame stays far below
# MAX_FRAME_BYTES whatever the program hands over. The robot shows at most
# 2000 characters of it.
_SHOWN_BUDGET_CHARS = 4000
_SHOWN_MAX_DEPTH = 3
_SHOWN_MAX_ITEMS = 50
_SHOWN_BIG_INT = 2 ** 53
_SHOWN_TOO_BIG_DE = 'sehr große Zahl'


def _shown(value, text_max=None):
    # robot.log passes its text whole, up to text_max characters (the robot
    # writes at most that many); every other value is rendered like zeige's.
    if text_max is not None and isinstance(value, str):
        return value[:text_max]
    return _shown_part(value, 0, [_SHOWN_BUDGET_CHARS])


def _shown_part(value, depth, budget):
    if budget[0] <= 0:
        return '…'
    budget[0] -= 4
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        if -_SHOWN_BIG_INT <= value <= _SHOWN_BIG_INT:
            return value
        try:
            return float(value)
        except OverflowError:
            return _SHOWN_TOO_BIG_DE
    if isinstance(value, float):
        if value != value or value in (float('inf'), float('-inf')):
            return repr(value)
        return value
    if isinstance(value, str):
        text = value[:max(0, min(budget[0], 1000))]
        budget[0] -= len(text)
        return text
    if isinstance(value, Greifziel):
        return repr(value)
    try:
        if depth < _SHOWN_MAX_DEPTH:
            if isinstance(value, (list, tuple, set, frozenset)):
                return [_shown_part(v, depth + 1, budget)
                        for v in itertools.islice(value, _SHOWN_MAX_ITEMS)]
            if isinstance(value, dict):
                out = {}
                for k, v in itertools.islice(value.items(), _SHOWN_MAX_ITEMS):
                    key = str(k)[:100]
                    budget[0] -= len(key)
                    out[key] = _shown_part(v, depth + 1, budget)
                return out
        text = repr(value)[:max(0, min(budget[0], 200))]
    except Exception:  # noqa: BLE001 — a hostile __repr__/__str__ must not break zeige
        return '<?>'
    budget[0] -= len(text)
    return text


# A Greifobjekt registered without a name is named from its class name
# (robot_api.type_name_for, rendered from its source).
_TYPE_NAME_MAX_CHARS = 24
_TYPE_NAME_FALLBACK = 'objekt'
_GERMAN_PAIRS = (('ä', 'ae'), ('ö', 'oe'), ('ü', 'ue'), ('Ä', 'Ae'),
                 ('Ö', 'Oe'), ('Ü', 'Ue'), ('ß', 'ss'), ('ẞ', 'SS'))


def _type_name_for(label):
    """The type name a Greifobjekt is registered under when it names none
    (F17): NFC, the German letter pairs, lowercase, every run of anything but
    a–z/0–9 one ``_``, no ``_`` at either end, at most _TYPE_NAME_MAX_CHARS.
    "Rote Banane" → "rote_banane", "Würfel" → "wuerfel". Rendered into the
    Python stub verbatim and spelled once more in Java
    (Greifobjekt.typeNameFor, asserted equal by SmokeMain)."""
    text = unicodedata.normalize('NFC', str(label))
    for umlaut, pair in _GERMAN_PAIRS:
        text = text.replace(umlaut, pair)
    text = re.sub(r'[^a-z0-9]+', '_', text.lower()).strip('_')
    return text[:_TYPE_NAME_MAX_CHARS].rstrip('_') or _TYPE_NAME_FALLBACK


def home():
    """Fährt den Arm in die Grundstellung; der Greifer bleibt, wie er ist."""
    _rpc.call('home', [], 'call')

def open_gripper():
    """Öffnet den Greifer."""
    _rpc.call('open_gripper', [], 'call')

def close_gripper():
    """Schließt den Greifer."""
    _rpc.call('close_gripper', [], 'call')

def move_to(target):
    """Fährt zum Ziel: ein Punkt [x, y, z] in Metern oder der Name eines gemerkten Ziels; bei einem Ziel auf dem Tisch hält der Greifer darüber an (Ablagehöhe)."""
    _rpc.call('move_to', [_target(target)], 'call')

def pickup(target):
    """Nimmt an dieser Stelle etwas auf: hinfahren, absenken, Greifer schließen, anheben."""
    _rpc.call('pickup', [_target(target)], 'call')

def drop_at(target):
    """Legt das Gehaltene über dem Ziel ab und öffnet den Greifer."""
    _rpc.call('drop_at', [_target(target)], 'call')

def wait(seconds):
    """Wartet so viele Sekunden (höchstens 300)."""
    _rpc.call('wait', [seconds], 'call')

def replay(name, speed=1.0):
    """Spielt eine aufgenommene Bewegung ab; speed 1.0 ist die Geschwindigkeit der Aufnahme, höchstens 3.0."""
    _rpc.call('replay', [name, speed], 'call')

def move_above(ziel):
    """Fährt in Anfahrhöhe über das gefundene Objekt."""
    _rpc.call('move_above', [_handle(ziel)], 'call')

def descend_to(ziel):
    """Senkt den geöffneten Greifer auf das gefundene Objekt ab; steht er nicht schon darüber, fährt er zuerst darüber."""
    _rpc.call('descend_to', [_handle(ziel)], 'call')

def close_on_object(ziel):
    """Schließt den Greifer um das gefundene Objekt."""
    _rpc.call('close_on_object', [_handle(ziel)], 'call')

def lift():
    """Hebt den Greifer gerade nach oben an — um bis zu 6 cm, weniger, wenn der Arm nicht so hoch kommt."""
    _rpc.call('lift', [], 'call')

def grasp(obj):
    """Greift das nächste sichtbare Objekt dieses Typs: finden, anfahren, schließen, prüfen. Ist keines zu sehen, fährt der Arm aus dem Bild und der Roboter schaut noch einmal; dann wird gewartet, bis eines still im Greifbereich liegt — so lange geht das Programm hier nicht weiter; Stopp beendet das Warten (im Simulator wird nicht gewartet)."""
    _rpc.call('grasp', [_type_name(obj)], 'call')

def mark_done(ziel):
    """Merkt dieses Objekt als erledigt, damit es nicht noch einmal gefunden wird."""
    _rpc.call('mark_done', [_handle(ziel)], 'call')

def pin(name, x, y, z):
    """Merkt den Tischpunkt (x, y) in Metern unter diesem Namen als Ziel für move_to und drop_at; z gilt nur, wenn der Tisch nicht vermessen ist (im Simulator nie)."""
    _rpc.call('pin', [name, x, y, z], 'call')

def pin_current(name):
    """Merkt die Stelle, an der der Greifer gerade steht, als Ziel (nur den Punkt, nicht die Armstellung)."""
    _rpc.call('pin_current', [name], 'call')

def log(message):
    """Schreibt eine Zeile ins Protokoll — Zahlen, Texte und Listen, höchstens 2000 Zeichen."""
    _rpc.call('log', [_shown(message, 2000)], 'call')

def beep():
    """Spielt einen kurzen Signalton ab — hörbar im Browser."""
    _rpc.call('beep', [], 'call')

def speak(text):
    """Liest den Text mit deutscher Stimme vor (höchstens 240 Zeichen)."""
    _rpc.call('speak', [text], 'call')

def tone(freq=880.0, seconds=0.25):
    """Spielt einen Ton mit dieser Frequenz in Hertz für so viele Sekunden (höchstens 5)."""
    _rpc.call('tone', [freq, seconds], 'call')

def toast(text, level='info', seconds=3):
    """Zeigt eine Meldung auf dem Bildschirm; level ist info, success, warning oder error, seconds höchstens 15."""
    _rpc.call('toast', [text, level, seconds], 'call')

def counter_reset(name):
    """Setzt den Zähler mit diesem Namen auf 0."""
    _rpc.call('counter_reset', [name], 'call')

def counter_add(name):
    """Erhöht den Zähler mit diesem Namen um 1."""
    _rpc.call('counter_add', [name], 'call')

def ziel(name):
    """Gibt den Namen eines gemerkten Ziels für move_to und drop_at zurück; ein unbekannter Name wird abgelehnt."""
    return _rpc.call('ziel', [name], 'call')

def sees(obj):
    """Prüft, ob gerade ein noch nicht erledigtes Objekt dieses Typs zu sehen ist. Verdeckt der Arm vielleicht eines, fährt er dafür einmal aus dem Bild – nur nach Grundstellung, Greifen oder Ablegen und nie mit etwas im Greifer."""
    return _rpc.call('sees', [_type_name(obj)], 'perception')

def count(obj):
    """Zählt die sichtbaren, noch nicht erledigten Objekte dieses Typs. Verdeckt der Arm vielleicht eines, fährt er dafür einmal aus dem Bild – nur nach Grundstellung, Greifen oder Ablegen und nie mit etwas im Greifer."""
    return _rpc.call('count', [_type_name(obj)], 'perception')

def wait_until_seen(obj, timeout=10.0):
    """Wartet, bis ein Objekt dieses Typs zu sehen ist; False, wenn es nach timeout Sekunden nicht da ist. Verdeckt der Arm vielleicht eines, fährt er dafür einmal aus dem Bild – nur nach Grundstellung, Greifen oder Ablegen und nie mit etwas im Greifer."""
    return _rpc.call('wait_until_seen', [_type_name(obj), timeout], 'perception')

def wait_until_held(timeout=10.0):
    """Wartet, bis der Greifer etwas hält; False, wenn er nach timeout Sekunden noch leer ist. Ein offener Greifer hält nie etwas."""
    return _rpc.call('wait_until_held', [timeout], 'call')

def find(obj):
    """Findet das nächste greifbare Objekt dieses Typs und gibt ein Greifziel zurück, sonst None. Verdeckt der Arm vielleicht eines, fährt er dafür einmal aus dem Bild – nur nach Grundstellung, Greifen oder Ablegen und nie mit etwas im Greifer."""
    r = _rpc.call('find', [_type_name(obj)], 'perception')
    return _greifziel(r)

def object_position(ziel):
    """Gibt die Position [x, y, z] des Greifziels in Metern zurück — die Mitte des Objekts in Greifhöhe. Zum Hinfahren robot.move_above, zum Greifen robot.grasp benutzen; robot.move_to oder robot.pickup an diesem Punkt fahren seitlich bzw. greifen blind."""
    r = _rpc.call('object_position', [_handle(ziel)], 'perception')
    return _point(r)

def is_holding():
    """Prüft, ob der Greifer etwas hält. Ein offener Greifer hält nie etwas."""
    return _rpc.call('is_holding', [], 'call')

def counter_get(name):
    """Gibt den Wert des Zählers zurück; 0, wenn er noch nie gesetzt wurde."""
    return _rpc.call('counter_get', [name], 'call')

def zeige(name, wert):
    """Zeigt einen Wert unter diesem Namen im Variablen-Bereich an — Zahlen, Texte, Listen; höchstens 40 Zeichen Name."""
    _rpc.call('zeige', [name, _shown(wert)], 'call')

class Greifobjekt:
    """Eigener Objekt-Typ: eine Unterklasse anlegen, fertig.

        class Banane(Greifobjekt):
            tag_ids = [30, 31]
            hoehe_m = 0.040
            greiftiefe_m = 0.015

    Optional: name (sonst aus dem Klassennamen: Kleinbuchstaben, ä wird ae, ß
    wird ss, alles andere _), label (sonst der Klassenname),
    greifer_schliessen_rad, anfahrhoehe_m. Die Klasse wird beim Anlegen für
    diesen Lauf beim Roboter angemeldet; robot.grasp(Banane) und
    robot.sees(Banane) nehmen die Klasse oder ihren Namen.
    """

    name = None
    label = None
    tag_ids = ()
    hoehe_m = None
    greiftiefe_m = None
    greifer_schliessen_rad = None
    anfahrhoehe_m = None

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        name = cls.name or _type_name_for(cls.__name__)
        label = cls.label or cls.__name__
        _rpc.call('register_object', [name, label, list(cls.tag_ids), cls.hoehe_m, cls.greiftiefe_m, cls.greifer_schliessen_rad, cls.anfahrhoehe_m], 'perception')
