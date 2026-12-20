# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The classroom safety rules: in the teacher's kit guide, linked from the tower guide, and printed as
the poster at every robot station.

The arm's motors can pinch a finger, the follower copies the leader from „Roboter aktivieren“ on, the
arm moves on its own (the arm check, the glide after „Arm festsetzen“), and everything that stops or
restarts the robot environment takes the torque off so the arm falls (E2E-13, VP-7, RVR-1, RVR-2,
RVP-4). Before a kit reaches students the teacher reads the rules in `tools/classroom_kit_README.md`,
section „Sicherheit im Unterricht“, and `docs/TURM-KIT-AUFBAU.md` links there. The subsection
„Sicherheit an der Roboterstation“ is the poster `classroom_kit/sicherheit_im_unterricht.pdf`: A3,
printed and laminated by the print shop, one per station (OQ-A), rendered from that text by
`tools/generate_safety_page.py` with its fonts embedded. This holds:

- the guide carries every rule (RULES) and lists the poster with the print-shop files;
- every label the poster quotes („…“) sits at the control the poster means (LABEL_ANCHORS: the file
  and the construct; a rename of the control, or a label without an anchor, fails; RVP-5), and so
  does every control the camera tower's texts name, quoted or as a menu path (TOWER_TEXTS: their
  „Stoppen“ dialog sent students to a „Steuern → Grundstellung“ that never existed, RV2P-4);
- every code path that stops, removes or recreates the arm container is named on the poster: the
  docker commands of every module of the window (`gui/app`) and the Orange Pi agent (`pi_agent`),
  judged by an allowlist of verbs that never stop a container (CONTAINER_FUNCTIONS), every function
  of those modules that calls one that takes the arm down (TORQUE_OFF_CALLERS), every agent route
  whose branch reaches such a caller, in any form of the router's test, and every file of the page
  that sends such a route (ROUTE_CALL_SITES); a new path without a poster line fails (RV2P-6);
- the committed PDF is the generator's output for today's guide (everything but the zlib bytes),
  one A3 page, both fonts embedded whole, the heads legible from 1.5 m and the text on an A4
  replacement (RVP-6); the same input gives the same bytes;
- the two embedded faces are the ones derived from the teacher web's own OFL font;
- the section is German with real umlauts (Rule §1): `german-strings-lint`'s transliteration stems,
  read from the lint itself, find nothing in it.
"""
import ast
import hashlib
import importlib.util
import math
import re
import tempfile
import unittest
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
KIT = REPO / 'tools' / 'classroom_kit_README.md'
TOWER = REPO / 'docs' / 'TURM-KIT-AUFBAU.md'
POSTER = REPO / 'classroom_kit' / 'sicherheit_im_unterricht.pdf'
GENERATOR = REPO / 'tools' / 'generate_safety_page.py'
FONTS_DIR = REPO / 'tools' / 'fonts'
APP = REPO / 'physical_ai_tools' / 'physical_ai_manager' / 'src'
GUI = REPO / 'robotis_ai_setup' / 'gui' / 'app'
PI = REPO / 'robotis_ai_setup' / 'pi_agent'
HEADING = '## Sicherheit im Unterricht'
POSTER_HEADING = '### Sicherheit an der Roboterstation'
ANCHOR = 'classroom_kit_README.md#sicherheit-im-unterricht'
# What the poster must say (E2E-13, the spec's P14a list, VP-7, RVR-1, RVR-2, RVP-4).
RULES = (
    'Bereich frei',                          # nothing in the arm's reach before a start
    'Hände und Gesicht',                     # out of reach while the arm can move:
    'Programm',                              # Roboter Studio runs a program
    'abgespielt',                            # a replay
    'Tippbetrieb',                           # the jog buttons under „Steuern"
    'In der Cloud',                          # Cloud-Inferenz drives the arm
    'Roboter aktivieren',                    # the activation glide ...
    'folgt ab dann jeder Bewegung des Leader-Arms, auch ohne Aufnahme',   # ... then teleop, on every page
    'Arm-Check',                             # the arm moves on its own in the arm check ...
    'Arm festsetzen',                        # ... and the glide home after re-locking, ...
    'Grundstellung erneut anfahren',         # ... the Startseite's re-home glide ...
    'Follower in Grundstellung fahren',      # ... and the collision dialog's glide home (RV2P-8)
    'Vormachen',                             # hand-guided teaching frees the arm ...
    'Arm frei',                              # ... („Arm frei", key F) ...
    'Arm lockern',                           # ... so does the V1 tower hint's freeing flow ...
    'keine Kraft und fällt',                 # ... and a freed arm falls
    'stoppt oder neu startet, schaltet die Motoren ab: Der Arm fällt',    # the principle (RVR-1)
    'Umgebung starten',                      # the buttons it covers
    'Leader abschalten (Roboter Studio)',
    'Leader verbinden',
    'Arme scannen',
    'Arm scannen',
    'Jetzt aktualisieren',
    'Daten zurücksetzen',
    'Schließen oder erneute Öffnen des EduBotics-Fensters',
    'von selbst stoppt',
    'Netzteil',                              # the 12 V supply within everybody's reach
    'Verletzung',                            # after an injury or an unexpected movement
    'unerwarteter Bewegung',
    'Erste Hilfe',
    'beschädigter Arm',                      # a damaged arm is not used
    'nie allein',                            # a powered arm is never left alone
    'Haare',                                 # long hair tied back
    'erwachsene Person',                     # one adult per station at the first runs
)
# Each label the poster quotes and the control(s) it names: the file and a pattern of the construct
# itself, so a rename of THAT control fails, not only a rename of every string with that text (RVP-5).
LABEL_ANCHORS = {
    'Steuern': [(APP / 'components/Workshop/blocks/messages_de.js', r"\bDOCK_TAB_CONTROL: 'Steuern',")],
    'In der Cloud': [(APP / 'components/CloudInference/cloudCopy.js', r"target: \{ cloud: 'In der Cloud' \}")],
    'Roboter aktivieren': [(APP / 'components/Home/ActivationCard.jsx', r"\bconst TITLE = 'Roboter aktivieren';")],
    'Arm-Check': [],  # quoted nowhere: the calibration's own word, held by RULES only
    'Grundstellung erneut anfahren': [(APP / 'components/Home/ActivationCard.jsx',
                                       r"\(isActive \? 'Grundstellung erneut anfahren' : TITLE\)")],
    'Follower in Grundstellung fahren': [(APP / 'components/CollisionModal.js',
                                          r"onClick=\{handleHome\}[^>]*>\s*\{isHoming \? 'Fährt in Grundstellung …' : "
                                          r"'Follower in Grundstellung fahren'\}")],
    'Arm lockern': [(APP / 'components/TowerHint/towerHintCopy.js', r"\bexport const TOWER_FREE_DE = 'Arm lockern';"),
                    (APP / 'components/TowerHint/TowerHint.jsx', r"onClick=\{ask\}[^>]*>\s*\{TOWER_FREE_DE\}\s*</Btn>")],
    'Arm festsetzen': [(APP / 'components/Workshop/blocks/messages_de.js', r"\bTEACH_KEY_LOCK: 'Arm festsetzen',"),
                       (APP / 'components/Workshop/JogPanel.jsx',
                        r"onClick=\{\(\) => toggleHandGuide\(false\)\}[^<]*>\s*Arm festsetzen\s*</button>")],
    'Arm frei': [(APP / 'components/Workshop/blocks/messages_de.js', r"\bTEACH_KEY_FREE: 'Arm frei',")],
    'Arm freischalten': [(APP / 'components/Workshop/JogPanel.jsx', r">\s*Arm freischalten\s*</button>")],
    'Stoppen': [(GUI / 'gui_app.py', r'self\.btn_stop = ttk\.Button\(\s*btn_frame, text="Stoppen",'),
                (APP / 'pages/SystemPage.js', r"\{stoppingEnv \? 'Wird gestoppt …' : 'Stoppen'\}")],
    'System': [(APP / 'StudentApp.js', r"\{ key: PageType\.SYSTEM, label: 'System',")],
    'Umgebung starten': [(GUI / 'gui_app.py', r'self\.btn_start = ttk\.Button\(\s*btn_frame, text="Umgebung starten",'),
                         (APP / 'pages/SystemPage.js', r"\{startingEnv \? 'Wird gestartet …' : 'Umgebung starten'\}")],
    'Leader abschalten (Roboter Studio)': [(APP / 'components/Workshop/LeaderToggle.jsx',
                                            r"onClick=\{\(\) => setShowLeaderOff\(true\)\}[^<]*>\s*"
                                            r"Leader abschalten \(Roboter Studio\)\s*</button>")],
    'Leader verbinden': [(APP / 'components/Workshop/LeaderToggle.jsx',
                          r"onClick=\{\(\) => setShowReconnect\(true\)\}[^<]*>\s*Leader verbinden\s*</button>")],
    'Arme scannen': [(GUI / 'gui_app.py',
                      r'leader_row, text="Arme scannen", command=self\._scan_arms_after_tower_check'),
                     (APP / 'pages/SystemPage.js', r"\(scanRequiresLeader \? 'Arme scannen' : 'Arm scannen'\)")],
    'Arm scannen': [(GUI / 'gui_app.py',
                     r'follower_row, text="Arm scannen", command=self\._scan_arms_after_tower_check'),
                    (APP / 'pages/SystemPage.js', r"\(scanRequiresLeader \? 'Arme scannen' : 'Arm scannen'\)")],
    'Jetzt aktualisieren': [(APP / 'pages/SystemPage.js',
                             r"onClick=\{askUpdate\}[^>]*>\s*\{updating \? 'Aktualisierung läuft …' : "
                             r"'Jetzt aktualisieren'\}"),
                            (APP / 'components/PiUpdateGate.jsx', r"\? 'Erneut versuchen'\s*: 'Jetzt aktualisieren';")],
    'Daten zurücksetzen': [(GUI / 'gui_app.py',
                            r'self\.btn_factory_reset = ttk\.Button\(\s*btn_frame, text="Daten zurücksetzen",'),
                           (APP / 'pages/SystemPage.js',
                            r"onClick=\{\(\) => setResetStep\(1\)\}>\s*<Icon name=\"trash\" size=\{16\} />\s*"
                            r"Daten zurücksetzen\s*</Btn>")],
}
# The camera tower's texts, on the page and in the window: every control they name is held to it.
TOWER_TEXTS = (APP / 'components/TowerHint/towerHintCopy.js', GUI / 'tower_stop_dialog.py')
# The modules whose docker commands are scanned: every module of the window and of the Orange Pi
# agent, so a new module (a tray icon, a kiosk) is read too (RV2P-6).
SCANNED = (GUI, PI)
# Docker and compose verbs that never stop, remove or recreate a container. Every other verb counts
# as a stop (a compose `down`, `stop`, `rm`, `restart`, `kill` or `up`; a `docker kill`, `rm` or `run`),
# so a new verb stops until it is listed here, and so does a shell line that kills or restarts a
# process or the daemon (`_reset_dockerd`'s `pkill dockerd` ends every container: RV2P-6).
SAFE_DOCKER_VERBS = frozenset({'buildx', 'exec', 'image', 'images', 'info', 'inspect', 'logs', 'manifest', 'ps',
                               'pull', 'tag', 'version'})
SAFE_COMPOSE_VERBS = frozenset({'config', 'images', 'logs', 'ps', 'pull', 'version'})
KILLS = re.compile(r'\b(?:pkill|killall|kill)\b|\b(?:systemctl|service)\b[^;\n]*\b(?:stop|restart)\b')
# Every function those modules hold that stops, removes or recreates containers (by its own docker
# command or by calling such a function of its module), and what it takes down. ARM and EVERY take
# the arm container (`open_manipulator`, whose entrypoint turns the follower's torque off on SIGTERM)
# down; EVERY is exactly the functions that reach a kill of the daemon. The scan finds them; a
# function it finds that is not classified here fails, and so does a classified one it no longer finds.
ARM, EVERY = 'the arm container', 'every container (dockerd is restarted)'
MANAGER, SCANNER = 'the manager alone', 'the arm scanner alone'
CONTAINER_FUNCTIONS = {
    GUI / 'docker_manager.py': {
        'restart_open_manipulator': ARM,
        'stop_containers': ARM,
        'ensure_environment_stopped': ARM,
        'factory_reset': ARM,
        'stop_cloud_only': MANAGER,
        # A stuck pull restarts dockerd (`_pull_one_image` → `_reset_dockerd`), and both starts refresh
        # their images first (`_compose_pull`).
        'start_containers': EVERY,
        'start_cloud_only': EVERY,
        '_reset_dockerd': EVERY,
        '_pull_one_image': EVERY,
        '_pull_fallback_and_retag': EVERY,
        '_pull_image_with_fallback': EVERY,
        '_compose_pull': EVERY,
        'check_for_updates': EVERY,
        'pull_images': EVERY,
    },
    GUI / 'device_manager.py': {
        'start_scanner_container': SCANNER,
        'stop_scanner_container': SCANNER,
        'scan_and_identify_arms': SCANNER,
    },
    PI / 'docker_manager.py': {
        '_compose_up': ARM,
        'start_robot_tier': ARM,
        'stop_robot_tier': ARM,
        'ensure_environment_stopped': ARM,
        'restart_open_manipulator': ARM,
        'set_leader_mode': ARM,
        'factory_reset': ARM,
        'start_cloud_only': MANAGER,
        'start_manager': MANAGER,
    },
    PI / 'identify_arm.py': {
        'start_scanner_container': SCANNER,
        'stop_scanner_container': SCANNER,
        'scan_and_identify_arms': SCANNER,
    },
}
TAKES_THE_ARM = {ARM, EVERY}
# Every function of those modules that calls an ARM or EVERY function of its package's
# docker_manager, and the poster's words for it.
TORQUE_OFF_CALLERS = {
    GUI / 'gui_app.py': {
        '_stop_environment._do_stop': '„Stoppen“ (im EduBotics-Fenster',
        '_on_close': 'Schließen oder erneute Öffnen des EduBotics-Fensters',
        # The start-up check stops an environment an earlier window left running (a crash), and
        # its image refresh may restart dockerd.
        '_run_prerequisite_checks_body': 'Schließen oder erneute Öffnen des EduBotics-Fensters',
        '_scan_arms._do_scan': '„Arme scannen“ und „Arm scannen“',
        '_rs_set_leader_mode': '„Leader abschalten (Roboter Studio)“ und „Leader verbinden“',
        # Both buttons are disabled while the window runs the environment, but containers a failed
        # start left running are recreated or stopped by them.
        '_start_environment._do_start': '„Umgebung starten“ und „Daten zurücksetzen“, solange noch ein Teil',
        '_factory_reset._do_reset': '„Umgebung starten“ und „Daten zurücksetzen“, solange noch ein Teil',
    },
    PI / 'agent.py': {
        'handle_environment_stop': '„Stoppen“ (im EduBotics-Fenster, auf dem Orange Pi unter „System“)',
        'handle_environment_start': '„Umgebung starten“ und „Daten zurücksetzen“, solange noch ein Teil',
        'handle_scan_arms': '„Arme scannen“ und „Arm scannen“',
        'handle_rs_set_mode': '„Leader abschalten (Roboter Studio)“ und „Leader verbinden“',
        '_run_update_job': '„Jetzt aktualisieren“',
        'handle_factory_reset': '„Umgebung starten“ und „Daten zurücksetzen“, solange noch ein Teil',
        # The login guard stops the robot tier by itself when the web page checks no login.
        '_login_guard_tick': 'eine Umgebung, die von selbst stoppt',
    },
}
# Every agent route whose branch reaches such a caller, and every file of the page that sends it
# (the file that carries the route, and each file that calls a function imported from it), with the
# number of places and the poster's label; a new page, button or hook that sends one fails until it
# is named here (RV2P-6).
ROUTE_CALL_SITES = {
    '/environment/stop': {'pages/SystemPage.js': (1, 'Stoppen')},
    '/environment/start': {'pages/SystemPage.js': (1, 'Umgebung starten')},
    '/scan-arms': {'pages/SystemPage.js': (1, 'Arm scannen')},
    '/roboter-studio/leader-disable': {'components/Workshop/LeaderToggle.jsx': (1, 'Leader abschalten (Roboter Studio)')},
    '/roboter-studio/leader-enable': {'components/Workshop/LeaderToggle.jsx': (1, 'Leader verbinden')},
    '/update': {'hooks/useAgentUpdate.js': (1, 'Jetzt aktualisieren'),
                'pages/SystemPage.js': (1, 'Jetzt aktualisieren'),
                'components/PiUpdateGate.jsx': (1, 'Jetzt aktualisieren')},
    '/factory-reset': {'pages/SystemPage.js': (1, 'Daten zurücksetzen')},
}
# The poster's faces: derived by tools/fonts/derive_inter_tight.py from the teacher web's own OFL font.
FONT_SOURCE = (REPO / 'physical_ai_tools' / 'physical_ai_manager' / 'public' / 'fonts'
               / 'inter-tight-latin-wght-normal.woff2',
               '98a96c159ff5f98901c47019fa8c5a1432896ed153b94c8257b884ae7a0e3507')
FONT_FACES = {
    'InterTight-Regular.ttf': '6f32bf7cd70bd34ac1e476707b3da6aaaca5c096db64dc0329da6e2e1c2a057b',
    'InterTight-Bold.ttf': '4bc50e8d8274f9d5aca0f54e5fe8d0c24f69c07eaac94567072cbac2adcff6be',
}

try:  # the generator draws with generate_scene_mat's raster (numpy, and cv2 for the mats)
    import cv2  # noqa: F401
    import numpy  # noqa: F401
    _HAVE_DRAWING = True
except ImportError:  # pragma: no cover - environment dependent
    _HAVE_DRAWING = False


def _lint():
    spec = importlib.util.spec_from_file_location('german_detail_lint',
                                                  REPO / '.github' / 'scripts' / 'german_detail_lint.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _section(text):
    start = text.index(HEADING)
    nxt = re.search(r'^## ', text[start + len(HEADING):], re.M)
    return text[start:start + len(HEADING) + (nxt.start() if nxt else len(text))]


def _poster_section(text):
    start = text.index('\n%s\n' % POSTER_HEADING) + 1
    nxt = re.search(r'^#{1,3} ', text[start + len(POSTER_HEADING):], re.M)
    return text[start:start + len(POSTER_HEADING) + (nxt.start() if nxt else len(text))]


def _flat(text):
    """The text on one line: Markdown wraps a phrase anywhere."""
    return re.sub(r'\s+', ' ', text)


def _poster_text():
    return _flat(_poster_section(KIT.read_text(encoding='utf-8'))).replace('**', '')


def _generator():
    spec = importlib.util.spec_from_file_location('generate_safety_page', GENERATOR)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _pdf_objects(path):
    """Every object of a kit-tools PDF (``generate_scene_mat.write_pdf``) as ``{number: (dictionary,
    stream)}``: a stream decompressed and its ``/Length`` left out, so two PDFs compare by what they
    hold, independent of the zlib that packed them."""
    data = Path(path).read_bytes()
    out = {}
    for m in re.finditer(rb'(?m)^(\d+) 0 obj\n', data):
        end = data.index(b'\nendobj\n', m.end())
        body = data[m.end():end]
        dictionary, stream = body, b''
        s = body.find(b'\nstream\n')
        if s >= 0:
            dictionary = body[:s]
            length = int(re.search(rb'/Length (\d+)', dictionary).group(1))
            stream = body[s + len(b'\nstream\n'):s + len(b'\nstream\n') + length]
            if b'/FlateDecode' in dictionary:
                stream = zlib.decompress(stream)
        out[int(m.group(1))] = (re.sub(rb'/Length \d+', b'', dictionary), stream)
    return out


def _string_literals(path):
    """The texts a module defines (comments and docstrings left out): a Python module's string
    constants (``NAME = "…"``), a JS module's ``export const NAME = '…'`` / ``"…"`` values."""
    text = path.read_text(encoding='utf-8')
    if path.suffix == '.py':
        return [n.value.value for n in ast.parse(text).body if isinstance(n, ast.Assign)
                and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str)]
    return [m.group(2) for m in re.finditer(r"export const \w+ =\s*(['\"])(.*?)\1;", text, re.S)]


def _named_controls(text):
    """The controls a sentence names: each „…“ label (closed by “ or by a straight quote) and each part
    of a menu path (``A → B → C``)."""
    names = re.findall(r'„([^“"]+)[“"]', text)
    for path in re.findall(r'[\wÄÖÜäöüß-]+(?: [\wÄÖÜäöüß-]+)*(?: → [\wÄÖÜäöüß-]+(?: [\wÄÖÜäöüß-]+)*)+', text):
        names += path.split(' → ')
    return names


def _modules():
    return sorted(p for root in SCANNED for p in root.rglob('*.py') if 'tests' not in p.relative_to(root).parts)


def _call_name(call):
    f = call.func
    return f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None


def _docker_verbs(fn):
    """``(kind, verbs)`` for each docker command the function builds: through the modules' builders
    (``_docker``, ``_docker_cmd``, ``_compose``, ``_docker_cmd(*_compose_args(…), …)``) or a literal
    ``["docker", …]`` list. A verb the call does not spell as a string (``*action``) is every bare
    word the function spells: it fails closed onto the words the function could pass."""
    words = {c.value for c in ast.walk(fn) if isinstance(c, ast.Constant) and isinstance(c.value, str)
             and re.fullmatch(r'[a-z][a-z-]*', c.value)}
    found = []
    for node in ast.walk(fn):
        args, kind = None, 'docker'
        if isinstance(node, ast.Call) and _call_name(node) in ('_docker', '_docker_cmd', '_compose'):
            args = list(node.args)
            if _call_name(node) == '_compose':
                kind = 'compose'
            elif (args and isinstance(args[0], ast.Starred) and isinstance(args[0].value, ast.Call)
                  and _call_name(args[0].value) == '_compose_args'):
                kind, args = 'compose', args[1:]
        elif (isinstance(node, (ast.List, ast.Tuple)) and len(node.elts) >= 2
              and all(isinstance(e, ast.Constant) for e in node.elts[:2]) and node.elts[0].value == 'docker'):
            args = node.elts[1:]
            if args[0].value == 'compose':
                # `docker compose [-f F] [--env-file E] <verb>`: the builder itself spells no verb.
                verbs = [e.value for e in args[1:] if isinstance(e, ast.Constant) and isinstance(e.value, str)
                         and re.fullmatch(r'[a-z][a-z-]*', e.value)]
                if verbs:
                    found.append(('compose', {verbs[0]}))
                continue
        if args is None:
            continue
        first = args[0] if args else None
        verb = first.value if isinstance(first, ast.Constant) and isinstance(first.value, str) else None
        found.append((kind, {verb} if verb is not None else (words or {None})))
    return found


def _kills(fn):
    return any(isinstance(c, ast.Constant) and isinstance(c.value, str) and KILLS.search(c.value) for c in ast.walk(fn))


def _stops(fn):
    return _kills(fn) or any(verbs - (SAFE_COMPOSE_VERBS if kind == 'compose' else SAFE_DOCKER_VERBS)
                             for kind, verbs in _docker_verbs(fn))


def _reach(calls, seeds):
    """``seeds`` and every function that calls one of the set, to a fixed point."""
    found = set(seeds)
    while True:
        more = {name for name, called in calls.items() if name not in found and called & found}
        if not more:
            return found
        found |= more


def _container_functions(path):
    """``{name: kills}`` for the module's top-level functions that build a docker command whose verb
    is not on the allowlists or a shell line that kills, and every one that calls such a function;
    ``kills`` is whether the function reaches a killing shell line."""
    tree = ast.parse(path.read_text(encoding='utf-8'))
    funcs = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    calls = {name: {_call_name(c) for c in ast.walk(fn) if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)}
             for name, fn in funcs.items()}
    kills = _reach(calls, {name for name, fn in funcs.items() if _kills(fn)})
    return {name: name in kills for name in _reach(calls, {name for name, fn in funcs.items() if _stops(fn)})}


def _callers(path, targets):
    """The qualified names (``outer.inner``, classes left out) of the innermost functions that call
    one of ``targets`` of the package's docker_manager: ``docker_manager.<t>(…)``, through an alias
    of the module (``import … docker_manager as dm``) or a name imported from it."""
    tree = ast.parse(path.read_text(encoding='utf-8'))
    modules, names = {'docker_manager'}, {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name == 'docker_manager':
                    modules.add(alias.asname or alias.name)
                elif (node.module or '').split('.')[-1] == 'docker_manager':
                    names[alias.asname or alias.name] = alias.name
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split('.')[-1] == 'docker_manager':
                    modules.add(alias.asname or alias.name)
    found = set()

    class Visitor(ast.NodeVisitor):
        def __init__(self):
            self.stack = []

        def visit_FunctionDef(self, node):
            self.stack.append(node.name)
            self.generic_visit(node)
            self.stack.pop()

        visit_AsyncFunctionDef = visit_FunctionDef

        def visit_Call(self, node):
            f = node.func
            name = (f.attr if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id in modules
                    else names.get(f.id) if isinstance(f, ast.Name) else None)
            if name in targets and self.stack:
                found.add('.'.join(self.stack))
            self.generic_visit(node)

    Visitor().visit(tree)
    return found


def _agent_routes(tree):
    """Every route of the agent's router and the ``app.<name>`` its branch names: ``path == "/x"``,
    ``path in ("/x", "/y")`` and ``path.startswith("/x")`` alike."""
    routes = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.If):
            continue
        t, paths = node.test, []
        if (isinstance(t, ast.Compare) and isinstance(t.left, ast.Name) and t.left.id == 'path'
                and len(t.ops) == 1):
            right = t.comparators[0]
            if isinstance(t.ops[0], ast.Eq) and isinstance(right, ast.Constant):
                paths = [right.value]
            elif isinstance(t.ops[0], ast.In) and isinstance(right, (ast.Tuple, ast.List, ast.Set)):
                paths = [e.value for e in right.elts if isinstance(e, ast.Constant)]
        elif (isinstance(t, ast.Call) and isinstance(t.func, ast.Attribute) and t.func.attr == 'startswith'
              and isinstance(t.func.value, ast.Name) and t.func.value.id == 'path'):
            paths = [a.value for a in t.args if isinstance(a, ast.Constant)]
        names = {n.attr for stmt in node.body for n in ast.walk(stmt)
                 if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == 'app'}
        for path in paths:
            routes.setdefault(path, set()).update(names)
    return routes


def _app_files():
    return {str(p.relative_to(APP)): p.read_text(encoding='utf-8') for p in sorted(APP.rglob('*'))
            if p.suffix in ('.js', '.jsx') and '__tests__' not in p.parts and '.test.' not in p.name}


def _route_call_sites(route, files):
    """``{file: places}``: the files carrying ``'<route>'`` (places = its occurrences), and every file
    that calls a function it imports from one of them (places = those calls)."""
    sites = {name: text.count("'%s'" % route) for name, text in files.items() if "'%s'" % route in text}
    for carrier in list(sites):
        stem = re.escape(Path(carrier).with_suffix('').name)
        for name, text in files.items():
            if name == carrier:
                continue
            for m in re.finditer(r"import\s*(?:(\w+)\s*,?\s*)?(?:\{([^}]*)\})?\s*from\s*'[\w./]*/%s'" % stem, text):
                bound = [m.group(1)] if m.group(1) else []
                bound += [b.split(' as ')[-1].strip() for b in (m.group(2) or '').split(',') if b.strip()]
                body = text[:m.start()] + text[m.end():]
                places = sum(len(re.findall(r'\b%s\(' % re.escape(b), body)) for b in bound)
                if places:
                    sites[name] = sites.get(name, 0) + places
    return sites


class TheSafetyPage(unittest.TestCase):
    def test_the_kit_guide_has_the_section_with_every_rule(self):
        text = KIT.read_text(encoding='utf-8')
        self.assertIn('\n%s\n' % HEADING, text)
        section = _section(text)
        self.assertIn('\n%s\n' % POSTER_HEADING, section)
        poster = _poster_text()
        for rule in RULES:
            with self.subTest(rule=rule):
                self.assertIn(rule, poster)
        self.assertIn('privat', section, 'how a student makes an uploaded dataset private')

    def test_every_rule_starts_with_its_head(self):
        rules = [line for line in _poster_section(KIT.read_text(encoding='utf-8')).split('\n') if line.startswith('- ')]
        self.assertGreaterEqual(len(rules), 12)
        for rule in rules:
            with self.subTest(rule=rule[:40]):
                self.assertTrue(rule.startswith('- **'), 'a rule starts with its bold head')

    def test_every_quoted_label_sits_at_the_control_it_names(self):
        labels = set(re.findall(r'„([^“]+)“', _poster_text()))
        self.assertEqual(sorted(labels - set(LABEL_ANCHORS)), [], 'a quoted label without an anchor')
        for label, anchors in sorted(LABEL_ANCHORS.items()):
            with self.subTest(label=label):
                self.assertIn(label, _poster_text())
                if not anchors:
                    self.assertNotIn(label, labels, '„%s“ is quoted: give it an anchor' % label)
                for path, pattern in anchors:
                    self.assertIsNotNone(re.search(pattern, path.read_text(encoding='utf-8')),
                                         '„%s“ is no longer at its control in %s: %s' % (label, path.name, pattern))

    def test_every_control_the_tower_texts_name_sits_at_its_control(self):
        for path in TOWER_TEXTS:
            for text in _string_literals(path):
                for name in _named_controls(text):
                    with self.subTest(file=path.name, control=name):
                        self.assertTrue(LABEL_ANCHORS.get(name), '„%s“ names no control the fence knows' % name)
                        for anchor, pattern in LABEL_ANCHORS[name]:
                            self.assertRegex(anchor.read_text(encoding='utf-8'), pattern,
                                             '„%s“ is no longer at its control in %s' % (name, anchor.name))

    def test_the_guide_points_to_the_poster_and_lists_it_with_the_print_shop_files(self):
        text = KIT.read_text(encoding='utf-8')
        self.assertIn('`classroom_kit/sicherheit_im_unterricht.pdf`', _section(text))
        self.assertIn('`python3 tools/generate_safety_page.py`', _section(text))
        contents = text[text.index('## Inhalt des Kits'):text.index(HEADING)]
        row = [line for line in contents.split('\n') if 'sicherheit_im_unterricht.pdf' in line]
        self.assertEqual(len(row), 1)
        self.assertIn('fertig geliefert, laminiert, 1 pro Station', row[0])
        shop = text[text.index('## Turm-Kit: Druckdateien'):]
        self.assertIn('| `sicherheit_im_unterricht.pdf` |', shop)
        self.assertIn('Bestelltext für die Druckerei – Aushang', shop)

    def test_it_comes_before_the_class_starts(self):
        text = KIT.read_text(encoding='utf-8')
        self.assertLess(text.index(HEADING), text.index('### 4. Erst-Test mit der Lehrkraft'),
                        'the rules are read before the first run with the class')

    def test_the_tower_guide_links_to_it(self):
        self.assertIn('(../tools/%s)' % ANCHOR, TOWER.read_text(encoding='utf-8'))

    def test_the_section_is_german_with_real_umlauts(self):
        section = _section(KIT.read_text(encoding='utf-8'))
        self.assertEqual(_lint().TRANSLITERATIONS.findall(section), [])
        self.assertRegex(section, '[äöüß]')


class EveryWayTheArmFallsIsOnThePoster(unittest.TestCase):
    """RVR-1, RV2P-6: a stop or a recreate of the arm container takes the follower's torque off
    (`entrypoint_omx.sh`'s cleanup on SIGTERM) and the arm falls. Every path to one, in the window,
    the agent and the page, is named on the poster; a new path fails until it is."""

    def test_every_container_function_is_classified(self):
        for path in _modules():
            with self.subTest(module=str(path.relative_to(REPO))):
                found = _container_functions(path)
                table = CONTAINER_FUNCTIONS.get(path, {})
                self.assertEqual(sorted(found), sorted(table),
                                 'classify each function that stops, removes or recreates containers')
                self.assertEqual(sorted(name for name, kills in found.items() if kills),
                                 sorted(name for name, kind in table.items() if kind == EVERY),
                                 'a function that reaches a kill of the daemon takes every container down')

    def test_every_caller_that_takes_the_arm_down_is_on_the_poster(self):
        poster = _poster_text()
        for root in SCANNED:
            arm = {name for name, kind in CONTAINER_FUNCTIONS[root / 'docker_manager.py'].items()
                   if kind in TAKES_THE_ARM}
            for path in _modules():
                if not path.is_relative_to(root) or path.name == 'docker_manager.py':
                    continue
                with self.subTest(module=str(path.relative_to(REPO))):
                    self.assertEqual(sorted(_callers(path, arm)), sorted(TORQUE_OFF_CALLERS.get(path, {})),
                                     'a new way the arm container stops: name it on the poster and here')
        for table in TORQUE_OFF_CALLERS.values():
            for caller, words in table.items():
                with self.subTest(caller=caller):
                    self.assertIn(words, poster)

    def test_every_route_the_page_takes_to_such_a_caller_is_on_the_poster(self):
        tree = ast.parse(PI.joinpath('agent.py').read_text(encoding='utf-8'))
        callers = TORQUE_OFF_CALLERS[PI / 'agent.py']
        methods = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}

        def reaches(handler):
            """The handler is such a caller, or names one (a job it starts on a thread)."""
            names = {n.attr for n in ast.walk(methods[handler]) if isinstance(n, ast.Attribute)}
            return handler in callers or bool(names & set(callers))
        arm_routes = {route for route, handlers in _agent_routes(tree).items()
                      if any(reaches(h) for h in handlers if h in methods)}
        self.assertEqual(sorted(arm_routes), sorted(ROUTE_CALL_SITES))
        files = _app_files()
        for route, sites in ROUTE_CALL_SITES.items():
            with self.subTest(route=route):
                self.assertEqual(_route_call_sites(route, files), {f: n for f, (n, _label) in sites.items()},
                                 'a new place of the page sends %s: name it on the poster and here' % route)
                for _n, label in sites.values():
                    self.assertIn('„%s“' % label, _poster_text())


@unittest.skipUnless(_HAVE_DRAWING, 'numpy / cv2 not available (the kit tools draw with them)')
class ThePoster(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.gen = _generator()

    def test_the_kit_file_is_the_generators_output_for_todays_guide(self):
        with tempfile.TemporaryDirectory() as tmp:
            fresh = self.gen.write_poster(Path(tmp) / 'poster.pdf')
            self.assertEqual(_pdf_objects(POSTER), _pdf_objects(fresh),
                             'the rules changed: run python3 tools/generate_safety_page.py')

    def test_the_same_guide_gives_the_same_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            one = self.gen.write_poster(Path(tmp) / 'one.pdf').read_bytes()
            two = self.gen.write_poster(Path(tmp) / 'two.pdf').read_bytes()
        self.assertEqual(one, two)
        self.assertNotIn(b'/CreationDate', one)

    def test_it_is_one_a3_page_carrying_every_word_of_the_rules(self):
        data = Path(POSTER).read_bytes()
        media = re.search(rb'/MediaBox \[([^\]]+)\]', data).group(1)
        self.assertEqual([round(float(x) * 25.4 / 72.0, 2) for x in media.split()], [0.0, 0.0, 297.0, 420.0])
        self.assertEqual(data.count(b'/Type /Page '), 1)
        texts, _ = self.gen.layout(KIT.read_text(encoding='utf-8'))
        printed = ''.join(t.text for t in texts).replace(' ', '')
        body = _poster_section(KIT.read_text(encoding='utf-8'))[len('### '):].replace('**', '')
        want = re.sub(r'\s+', '', re.sub(r'^- ', '', body, flags=re.M))
        self.assertTrue(printed.startswith(want), 'the poster prints the subsection, word for word')

    def test_both_fonts_are_embedded_whole(self):
        objects = _pdf_objects(POSTER)
        fonts = [d for d, _s in objects.values() if b'/Type /Font ' in d]
        self.assertEqual(len(fonts), 2)
        for d in fonts:
            self.assertIn(b'/Subtype /TrueType', d)
        self.assertNotIn(b'Helvetica', b''.join(d for d, _s in objects.values()))
        files = [s for d, s in objects.values() if b'/Length1 ' in d]
        self.assertEqual(sorted(hashlib.sha256(s).hexdigest() for s in files), sorted(FONT_FACES.values()))
        content = objects[4][1]
        self.assertIn(b'BT /F1 ', content)
        self.assertIn(b'BT /F2 ', content)

    def test_the_heads_read_from_1_5_m_and_the_text_on_an_a4_replacement(self):
        """x-height ≥ 0.2° of visual angle (the critical print size of normal reading)."""
        bold, regular = self.gen.FONTS[1], self.gen.FONTS[0]
        head = bold.x_height * self.gen.HEAD_MM / bold.units
        text_a4 = regular.x_height * self.gen.BODY_MM / regular.units * 210.0 / 297.0
        self.assertGreaterEqual(head, 1500.0 * math.tan(math.radians(0.2)))
        self.assertGreaterEqual(text_a4, 500.0 * math.tan(math.radians(0.2)))
        texts, _ = self.gen.layout(KIT.read_text(encoding='utf-8'))
        heads = [t for t in texts if t.size_mm == self.gen.HEAD_MM]
        self.assertTrue(heads and all(t.bold for t in heads))
        rules = [line for line in _poster_section(KIT.read_text(encoding='utf-8')).split('\n') if line.startswith('- ')]
        self.assertGreaterEqual(len({t.v for t in heads}), len(rules), 'every rule has its head at head size')
        self.assertEqual({t.size_mm for t in texts if not t.bold} - {self.gen.FOOTER_MM}, {self.gen.BODY_MM})

    def test_a_size_below_its_legibility_bar_is_refused(self):
        guide = KIT.read_text(encoding='utf-8')
        for name, size in (('HEAD_MM', 9.5), ('BODY_MM', 4.4)):
            with self.subTest(constant=name):
                old = getattr(self.gen, name)
                setattr(self.gen, name, size)
                try:
                    with self.assertRaisesRegex(ValueError, 'not legible'):
                        self.gen.layout(guide)
                finally:
                    setattr(self.gen, name, old)

    def test_what_does_not_fit_one_page_or_print_plainly_is_refused(self):
        guide = KIT.read_text(encoding='utf-8')
        poster = _poster_section(guide)
        rules = poster[poster.index('\n- '):].rstrip('\n')
        with self.assertRaisesRegex(ValueError, 'do not fit one A3 page'):
            self.gen.layout(guide.replace(poster, poster.rstrip('\n') + '\n' + rules + '\n'))
        for bad in ('- **Kopf:** Siehe [die Anleitung](x).', '- **Kopf:** Starte `ros2`.',
                    '- **Kopf:** eins\n  - zwei', '- Eine Regel ohne Kopf.'):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    self.gen.layout(guide.replace(poster, poster.rstrip('\n') + '\n' + bad + '\n'))


class TheFonts(unittest.TestCase):
    def test_the_faces_are_the_ones_derived_from_the_teacher_webs_font(self):
        source, digest = FONT_SOURCE
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), digest,
                         'the source font changed: run tools/fonts/derive_inter_tight.py and re-pin')
        for name, want in FONT_FACES.items():
            with self.subTest(face=name):
                self.assertEqual(hashlib.sha256((FONTS_DIR / name).read_bytes()).hexdigest(), want)
        self.assertEqual(sorted(p.name for p in FONTS_DIR.glob('*.ttf')), sorted(FONT_FACES))
        self.assertTrue((FONTS_DIR / 'OFL-InterTight.txt').is_file())


if __name__ == '__main__':
    unittest.main()
