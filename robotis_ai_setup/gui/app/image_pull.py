# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""One image is loaded, judged by the bytes that come.

A TWIN, byte for byte: ``gui/app/image_pull.py`` (the Windows program) and ``pi_agent/image_pull.py`` (the Orange Pi);
``tests/test_image_pull.py`` runs both.

``docker pull`` without a terminal says nothing while a layer comes, and the server image is one layer of 1.6 GB: judged by its
lines, or by the clock, a pull below about 100 Mbit/s looked dead and was ended. Ending one costs everything: Docker keeps
nothing of it, not even the layers that were whole. The engine's own interface (``POST /images/create``) tells every byte, of
loading and of unpacking. ``docker system dial-stdio`` carries it over the pipe of the CLI that is there anyway, through
``wsl.exe`` as well: no curl, no shell, no socket to find.

Docker helps itself where it can. A connection that is closed is opened again and its layer goes on where it was, five times per
layer; a line that is gone is noticed after 300 s (keepalive 30 s, nine probes), and then the same. So nobody ends a pull before
``SILENCE_S`` in which next to nothing came.
"""

from __future__ import annotations

import http.client
import json
import re
import subprocess
import threading
import time
from dataclasses import dataclass, field
from urllib.parse import quote

SILENCE_S = 600.0                      # twice the 300 s Docker needs to notice that a line is gone
# A line that brings less than this is silent: one byte every nine minutes would hold a pull for good. Measured: of 15 pupils
# behind 1 Mbit/s the one with the least gets 1,700 bytes a second in his worst 15 seconds; at 512 the server image takes a month.
LEAST_BYTES_PER_S = 512
POLL_S = 1.0
TELL_S = 60.0
TRIES = 3
PAUSES_S = (5.0, 15.0)                 # before the second and the third try

# Why a pull did not bring the image (``Pulled.why``).
NOT_THERE = 'not there'                # the registry has no such version
REFUSED = 'refused'                    # it does not give it, or a filter in between answers for it
RATE = 'rate limit'
FULL = 'disk full'
DAMAGED = 'damaged'                    # the bytes are not what their digest says
LINE = 'line'
SILENT = 'silent'
LIMIT = 'limit'                        # the caller's own, in all
STOPPED = 'stopped'                    # by the caller
NO_DOCKER = 'no docker'
_WHY = ((RATE, r'toomanyrequests|rate limit'), (FULL, r'no space left on device|disk quota exceeded'),
        (DAMAGED, r'verification failed|digest mismatch|does not match'),
        (NOT_THERE, r'manifest unknown|manifest for .* not found|no matching manifest'),
        (REFUSED, r'denied|unauthorized|forbidden|authentication required'))
_OF_NO_USE = (NOT_THERE, REFUSED, RATE, FULL, LIMIT, STOPPED)      # another try would end the same way


@dataclass
class Pulled:
    """What became of one pull. True when the image is there, under its name and with the digest the registry gave."""

    here: bool = False
    why: str = ''
    error: str = ''                    # Docker's own words
    came: int = 0                      # bytes, in the last try

    def __bool__(self) -> bool:
        return self.here

    def is_the_lines_fault(self) -> bool:
        """Its bytes came and stopped coming: another registry, from the first byte on, is the same line."""
        return self.why in (LINE, SILENT) and self.came > 0


@dataclass
class _Layer:
    size: int = 0
    left: int = 0                      # of the connection it comes over now: one that goes on counts from 0 again
    now: int = 0
    unpacked: int = 0
    whole: bool = False
    furthest: int = 0                  # came and unpacked, at its best: a layer that begins again is nothing new

    @property
    def came(self) -> int:
        return self.size if self.whole else max(0, self.size - self.left + self.now)


@dataclass
class _Told:
    """What the engine has said so far; written by the reader thread alone."""

    layers: dict = field(default_factory=dict)
    answered: bool = False
    digest: str = ''
    error: str = ''
    over: threading.Event = field(default_factory=threading.Event)

    def note(self, event: dict) -> None:
        status, detail = event.get('status') or '', event.get('progressDetail') or {}
        if event.get('error') or event.get('message'):
            self.error = str(event.get('error') or event.get('message'))
        if status.startswith('Digest: '):
            self.digest = status[len('Digest: '):].strip()
        if not event.get('id') or status.startswith('Pulling from'):
            return
        if status == 'Already exists':
            return
        layer = self.layers.setdefault(event['id'], _Layer())
        if status == 'Downloading':
            current, total = detail.get('current') or 0, detail.get('total') or 0
            layer.size = max(layer.size, total)
            if current < total:        # „all of it“ is also the last word of a connection that was lost
                layer.now, layer.left = current, total
        elif status == 'Extracting':
            layer.whole, layer.unpacked = True, detail.get('current') or 0
        elif status in ('Download complete', 'Verifying Checksum'):
            layer.whole = True
        elif status == 'Pull complete':
            layer.whole, layer.unpacked = True, layer.size
        layer.furthest = max(layer.furthest, layer.came + layer.unpacked)

    def sums(self) -> tuple:
        """(came, size, unpacked, whether the size of every layer is known)."""
        layers = list(self.layers.values())
        return (sum(la.came for la in layers), sum(la.size for la in layers), sum(la.unpacked for la in layers),
                all(la.size or la.whole for la in layers))


class _Watch:
    """For how long the engine has got next to nowhere."""

    def __init__(self):
        self.silent = 0.0
        self._bytes = self._done = 0

    def look(self, told: _Told, step: float) -> float:
        layers = list(told.layers.values())
        got, done = sum(la.furthest for la in layers), sum(la.whole + (la.whole and la.unpacked >= la.size) for la in layers)
        if got - self._bytes >= LEAST_BYTES_PER_S * SILENCE_S or done > self._done:
            self.silent, self._bytes, self._done = 0.0, got, done
        else:
            self.silent += step
        return self.silent


class _Pipe:
    """What ``http.client`` wants of a socket."""

    def __init__(self, stream):
        self._stream = stream

    def makefile(self, _mode):
        return self._stream


def _read(proc, image: str, told: _Told) -> None:
    try:
        proc.stdin.write(f'POST /images/create?fromImage={quote(image, safe="")} HTTP/1.1\r\n'
                         'Host: docker\r\nContent-Length: 0\r\nConnection: close\r\n\r\n'.encode())
        proc.stdin.flush()             # and it stays open: closed, the engine takes it that nobody listens and ends the pull
        answer = http.client.HTTPResponse(_Pipe(proc.stdout), method='POST')
        answer.begin()
        told.answered = True
        for line in answer:            # an error in the middle is one of these lines, in an answer that began with 200
            if line.strip():
                told.note(json.loads(line))
    except (OSError, ValueError, http.client.HTTPException) as e:
        told.error = told.error or f'{type(e).__name__}: {e}'
    finally:
        told.over.set()


def _mb(count: int) -> str:
    return f'{round(count / 1e6):,}'.replace(',', '.') + ' MB'


def _minutes(seconds: float) -> str:
    n = max(1, round(seconds / 60))
    if n < 120:
        return '1 Minute' if n == 1 else f'{n} Minuten'
    return f'{round(n / 60)} Stunden'


def progress_de(came: int, size: int, unpacked: int, known: bool, seconds: float) -> str:
    """What has come, and how long the rest takes at the pace of these ``seconds``."""
    if size and came >= size and known:
        return f'Alles geladen ({_mb(size)}), wird entpackt: {min(99, 100 * unpacked // size)} %'
    if not known:
        return f'Geladen: {_mb(came)}, weitere Teile folgen'
    rest = f', bei diesem Tempo noch etwa {_minutes((size - came) * seconds / came)}' if came and seconds >= 10 else ''
    return f'Geladen: {_mb(came)} von {_mb(size)} ({100 * came // max(1, size)} %){rest}'


def failure_de(got: Pulled) -> str:
    """Why it did not come, and what the reader can do about it."""
    came = f' ({_mb(got.came)} waren da)' if got.came else ''
    return {
        NOT_THERE: 'Diese Version gibt es dort nicht.',
        REFUSED: 'Der Zugriff wurde abgelehnt, vielleicht von einem Filter im Schulnetz.',
        RATE: 'Der Server der Images hat diesem Internetanschluss für die nächsten Stunden zu viele Abrufe gezählt. Bitte später noch einmal versuchen.',
        FULL: 'Der Speicherplatz reicht nicht für die neue Version. Bitte Platz schaffen und noch einmal versuchen.',
        DAMAGED: 'Die geladenen Daten sind beschädigt.',
        LINE: f'Die Verbindung ist abgebrochen{came}.' if came else 'Von dort kam keine brauchbare Antwort.',
        SILENT: f'Seit {_minutes(SILENCE_S)} kommt kaum noch etwas an{came}.',
        LIMIT: f'Es dauert zu lange{came}.',
        STOPPED: f'Das Laden wurde angehalten{came}.',
        NO_DOCKER: 'Docker antwortet nicht.',
    }[got.why]


def _digest_is_here(docker, image: str, digest: str, kwargs: dict) -> bool:
    try:
        found = subprocess.run(docker('image', 'inspect', image, '--format', '{{range .RepoDigests}}{{.}}|{{end}}'),
                               capture_output=True, text=True, timeout=30, **kwargs)
        return found.returncode == 0 and any(d.endswith('@' + digest) for d in found.stdout.strip().split('|'))
    except (OSError, subprocess.TimeoutExpired):
        return False


def pull(docker, image: str, say, *, limit_s=None, stop=None, room=None, kwargs=None,
         clock=time.monotonic, sleep=time.sleep) -> Pulled:
    """One try. ``docker(*args)`` is the command line of the Docker CLI, ``kwargs`` what every process here is started with;
    ``say`` hears German lines. ``limit_s`` ends it whatever comes. ``stop()``, asked every second, ends it with the reason it
    returns (``STOPPED``, ``FULL``); ``room(size, came)`` does it as soon as the size is known, and again when it grows."""
    kwargs, told, begun = kwargs or {}, _Told(), clock()
    try:
        proc = subprocess.Popen(docker('system', 'dial-stdio'), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, **kwargs)
    except OSError as e:
        return Pulled(why=NO_DOCKER, error=str(e))
    threading.Thread(target=_read, args=(proc, image, told), daemon=True, name='image-pull').start()
    watch, loading_s, asked, why = _Watch(), 0.0, 0, ''
    last, speaks = begun, begun + TELL_S / 4
    try:
        while not told.over.is_set():
            sleep(POLL_S)
            now = clock()
            step, last = min(now - last, 3 * POLL_S), now            # a PC that slept was not silent
            silent = watch.look(told, step)
            came, size, unpacked, known = told.sums()
            loading_s += step if came < size else 0
            why = stop() if stop is not None else ''
            if not why and room is not None and size > asked:
                why, asked = room(size, came), size
            if why:
                break
            if limit_s is not None and now - begun > limit_s:
                why = LIMIT
            elif silent > SILENCE_S:
                why = SILENT
            if why:
                break
            if now >= speaks:
                speaks = now + TELL_S
                if silent >= TELL_S:
                    say(f'    Seit {_minutes(silent)} kommt kaum etwas an. Es wird weiter versucht; bitte die Internetverbindung prüfen.')
                elif told.layers:
                    say(f'    {progress_de(came, size, unpacked, known, loading_s)}')
    finally:
        proc.kill()
        try:
            _out, err = proc.communicate(timeout=10)
        except (subprocess.TimeoutExpired, ValueError, OSError):
            err = b''
    came = told.sums()[0]
    if not why and told.digest and _digest_is_here(docker, image, told.digest, kwargs):
        return Pulled(True, came=came)
    error = told.error if told.answered else err.decode('utf-8', 'replace').strip() or told.error
    if not why:
        why = next((w for w, words in _WHY if re.search(words, error, re.IGNORECASE)), LINE) if told.answered else NO_DOCKER
    return Pulled(why=why, error=error, came=came)


def load(docker, image: str, say, *, tries: int = TRIES, again=None, **how) -> Pulled:
    """``pull`` until the image is there, at most ``tries`` times. Each try begins at the first byte (Docker keeps nothing
    of the one before), so there is no further one where it would end the same way, nor on a line that brought nothing for
    ``SILENCE_S``. ``again(got)`` is asked before each further try, with what became of the last."""
    for n in range(1, tries + 1):
        got = pull(docker, image, say, **how)
        if got:
            break
        say(f'    {failure_de(got)}')
        if n == tries or got.why in _OF_NO_USE or got.why == SILENT and not got.came or again is not None and not again(got):
            break
        how.get('sleep', time.sleep)(PAUSES_S[min(n, len(PAUSES_S)) - 1])
        say(f'    Versuch {n + 1} von {tries}, von vorn:')
    return got
