#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.

"""Every German sentence of the recording path added in Aufnahme 2.0 round 5.

One module so the wording lives in one place (spec §8): the recorder
(``data_manager.py``, ``physical_ai_server.py``), the capture integrity
(``capture_timeline.TakeIntegrity``), the Hugging Face classifier
(``hf_errors.py``) and the upload worker (``hf_api_worker.py``) all read it.
Stdlib only and free of package imports, so a deps-free test loader can load it
by path. The two prefixes and ``BUSY_DE`` are byte-equal with the page
(``features/tasks/recordSession.js``), fenced by
``robotis_ai_setup/tests/test_record_r5_lockstep.py``.

Placeholders are named in English (``{n}``, ``{source}``); the builders below
fill them, so a caller never formats a template itself.
"""

from __future__ import annotations

# ── vocabulary (F6a) ──────────────────────────────────────────────────────────

CAMERA_NAME_DE = {'gripper': 'Greifer-Kamera', 'scene': 'Szenen-Kamera'}


def camera_name_de(name) -> str:
    return CAMERA_NAME_DE.get(str(name), f'Kamera „{name}“')


# Subject of a sentence about a source, with its article: „Die Szenen-Kamera“,
# „Der Leader-Arm“, „Der Follower-Arm“.
def source_subject_de(kind: str, name=None) -> str:
    if kind == 'camera':
        return f'Die {camera_name_de(name)}'
    if kind == 'leader':
        return 'Der Leader-Arm'
    if kind == 'follower':
        return 'Der Follower-Arm'
    raise ValueError(f'unknown source kind {kind!r}')


# ── a source that stops ends the session (R5-2, spec-r5 §2.2) ─────────────────

SOURCE_STOP_PREFIX_DE = 'Aufnahme beendet: '
SOURCE_GAP_PREFIX_DE = 'Signalaussetzer: '

_KEPT_SAVED_DE = 'Gespeicherte Episoden bleiben erhalten'
_TAKE_DROPPED_DE = ', die laufende Episode wurde verworfen'

_SOURCE_STOP_REMEDY_DE = {
    'camera': 'Prüfe das Kabel.',
    'leader': 'Prüfe das USB-Kabel des Leader-Arms.',
    'follower': 'Prüfe Kabel und Stromversorgung des Follower-Arms.',
}


def source_stop_de(kind: str, name=None, take_dropped: bool = True) -> str:
    """„Aufnahme beendet: …“ for a required source silent for 2 s.

    ``take_dropped`` is False in warm-up/reset (no take was running). ``kind`` 'pc':
    the PC stood still for so long that the arm stopped following (spec C, C5-01)."""
    if kind == 'pc':
        return (f'{SOURCE_STOP_PREFIX_DE}Der Rechner hatte kurz zu viel zu tun, und der Arm hat '
                f'angehalten. {_KEPT_SAVED_DE}{_TAKE_DROPPED_DE if take_dropped else ""}.{_PC_REMEDY_DE}')
    what = 'sendet keine Bilder mehr' if kind == 'camera' else 'sendet keine Daten mehr'
    dropped = _TAKE_DROPPED_DE if take_dropped else ''
    return (f'{SOURCE_STOP_PREFIX_DE}{source_subject_de(kind, name)} {what}. '
            f'{_KEPT_SAVED_DE}{dropped}. {_SOURCE_STOP_REMEDY_DE[kind]}')


# ── a leader is needed (spec C, C5-01) ────────────────────────────────────────

# START on a robot whose arm bridge says whether the arm follows a leader. The first in
# the words of the page (components/Record/model/recordCopy.js::leaderOff).
TELEOP_OFF_START_DE = ('Zum Aufnehmen muss der Leader-Arm den Roboterarm führen, und er ist gerade '
                       'ausgeschaltet. Schalte ihn im Roboter Studio ein, dann kannst du aufnehmen.')
LEADER_MISSING_START_DE = ('Zum Aufnehmen brauchst du einen Leader-Arm. An diesem Roboter ist '
                           'keiner angeschlossen.')


# ── short gaps (O2 + C6) ──────────────────────────────────────────────────────

# A hole the PC made, by the recorder's own clock (communication/patience.py, kind
# 'pc'): then neither a camera nor a cable is blamed.
_GAP_CLAUSE_DE = '{source} hat in Episode {n} kurz keine Daten geliefert.'
_PC_CLAUSE_DE = 'Der Rechner hatte kurz zu viel zu tun, deshalb fehlen in Episode {n} Daten.'
_PC_REMEDY_DE = ' Schließe Programme, die du gerade nicht brauchst.'


def _gap_de(template: str, kind: str, name, episode: int) -> str:
    if kind == 'pc':
        return template.replace(_GAP_CLAUSE_DE, _PC_CLAUSE_DE).format(n=int(episode)) + _PC_REMEDY_DE
    return template.format(source=source_subject_de(kind, name), n=int(episode))


SOURCE_GAP_DE = (SOURCE_GAP_PREFIX_DE + '{source} hat in Episode {n} kurz keine Daten '
                 'geliefert. Die Episode wird neu aufgenommen.')

# Round 7: the re-record cap (2 per episode) is SHARED by gaps and frame loss,
# so these two sentences must stay true after any mix (gap+gap+drop,
# drop+drop+gap): no count of one kind, no „wieder".
GAP_KEPT_DE = (SOURCE_GAP_PREFIX_DE + '{source} hat in Episode {n} kurz keine Daten geliefert. '
               'Die Episode konnte auch nach zwei Wiederholungen nicht ohne Signal- oder '
               'Bildverlust aufgenommen werden und wurde trotzdem gespeichert; nimm sie neu '
               'auf, wenn sie wichtig ist.')


def source_gap_de(kind: str, name, episode: int) -> str:
    return _gap_de(SOURCE_GAP_DE, kind, name, episode)


def source_gap_kept_de(kind: str, name, episode: int) -> str:
    return _gap_de(GAP_KEPT_DE, kind, name, episode)


# ── frame loss in the encoder (O6 + C7) ───────────────────────────────────────

FRAME_LOSS_REDO_DE = ('Episode {n}: Kamera-Bilder gingen beim Speichern verloren (der '
                      'Rechner war überlastet). Die Episode wird automatisch neu aufgenommen.')

FRAME_LOSS_END_DE = (SOURCE_STOP_PREFIX_DE + 'Episode {n} konnte auch nach zwei Wiederholungen '
                     'nicht ohne Bildverlust gespeichert werden (der Rechner ist überlastet). '
                     'Gespeicherte Episoden bleiben erhalten.')


def frame_loss_redo_de(episode: int) -> str:
    return FRAME_LOSS_REDO_DE.format(n=int(episode))


def frame_loss_end_de(episode: int) -> str:
    return FRAME_LOSS_END_DE.format(n=int(episode))


# A take discarded while the session is already finishing (FINISH/STOP): it is
# not re-recorded, the session ends with the episodes already saved.
_ENDS_WITH_SAVED_DE = 'Die Aufnahme endet mit den schon gespeicherten Episoden.'

SOURCE_GAP_FINISH_DE = (SOURCE_GAP_PREFIX_DE + '{source} hat in Episode {n} kurz keine Daten '
                        'geliefert. Die Episode wurde verworfen, die Aufnahme endet mit den '
                        'schon gespeicherten Episoden.')

FRAME_LOSS_FINISH_DE = ('Episode {n}: Kamera-Bilder gingen beim Speichern verloren, die '
                        'Episode wurde verworfen. ' + _ENDS_WITH_SAVED_DE)


def source_gap_finish_de(kind: str, name, episode: int) -> str:
    return _gap_de(SOURCE_GAP_FINISH_DE, kind, name, episode)


def frame_loss_finish_de(episode: int) -> str:
    return FRAME_LOSS_FINISH_DE.format(n=int(episode))


# The post-save length check (detect + inform): LeRobot's train-time
# FrameTimestampError condition.
SAVED_LENGTH_MISMATCH_DE = ('Episode {n}: Video und Daten der Kamera(s) {cameras} sind nicht '
                            'gleich lang. Diese Episode muss neu aufgenommen werden, sonst '
                            'bricht das Training ab.')


def saved_length_mismatch_de(episode: int, cameras) -> str:
    names = ', '.join(camera_name_de(c) for c in cameras)
    return SAVED_LENGTH_MISMATCH_DE.format(n=int(episode), cameras=names)


# The post-save video check: a camera's episode has no video file at all.
MISSING_VIDEO_DE = ('Episode {n}: Für die {cameras} wurde keine Video-Datei gespeichert. Diese '
                    'Episode muss neu aufgenommen werden, sonst ist das Training unbrauchbar.')


def missing_video_de(episode: int, cameras) -> str:
    names = ', '.join(camera_name_de(c) for c in cameras)
    return MISSING_VIDEO_DE.format(n=int(episode), cameras=names)


# A camera that shows the same image for a while during a RECORDING (warning
# only; a static scene is legitimate). The inference path keeps HEAD's own
# sentence (F3) and does not use this one.
STALE_CAMERA_RECORDING_DE = ('Die {camera} zeigt seit über {s} s dasselbe Bild. Die Aufnahme '
                             'läuft weiter – prüfe, ob die Kamera hängt.')


def stale_camera_recording_de(camera, seconds: float) -> str:
    return STALE_CAMERA_RECORDING_DE.format(camera=camera_name_de(camera),
                                            s=f'{float(seconds):.0f}')


# ── commands and error stops (O6, D5) ─────────────────────────────────────────

BUSY_DE = 'Die Aufnahme ist gerade beschäftigt. Bitte versuch es gleich noch einmal.'

ERROR_STOP_SAVED_DE = ('Die schon gespeicherten Episoden sind gesichert; du kannst sie im '
                       'Tab Daten hochladen.')

# F3 (round 6): an error stop whose finalize FAILED. The crash marker stays, and
# the page shows an incomplete dataset instead of „gesichert".
ERROR_STOP_INCOMPLETE_DE = ('Der Datensatz konnte nicht abgeschlossen '
                            'werden. Öffne den Tab Daten und wähle dort „Reparieren“.')

# The finalize failure at the end of a session (the terminating [WARNUNG]). The
# page recognises it by its first words
# (features/tasks/recordSession.js::FINALIZE_FAILED_PREFIX_DE, lockstep-tested).
FINALIZE_FAILED_PREFIX_DE = 'Datensatz konnte nicht abgeschlossen werden'
FINALIZE_FAILED_DE = (FINALIZE_FAILED_PREFIX_DE + '. Öffne den Tab Daten und wähle dort '
                      '„Reparieren“.')

# A save did not come through, and its episode is lost (2026-12-23, save_journal). The page finds which one by the first
# sentence, wherever it stands (features/tasks/recordSession.js::EPISODE_LOST_DE, lockstep-tested).
EPISODE_LOST_DE = 'Episode {n} wurde nicht gespeichert.'
TRY_AGAIN_DE = ' Prüfe, ob noch genug Speicher frei ist, und nimm sie neu auf.'
EARLIER_EPISODES_SAVED_DE = (' Alle Episoden davor sind gesichert; du kannst sie im Tab Daten '
                             'hochladen.')


def episode_not_saved_de(episode: int) -> str:
    """The dataset is whole without it."""
    return (EPISODE_LOST_DE.format(n=int(episode)) + TRY_AGAIN_DE
            + (EARLIER_EPISODES_SAVED_DE if episode > 1 else ''))


def finalize_failed_de(episode=None) -> str:
    """What the save left could not be removed: another program holds a file. ``episode``: the one that was being saved."""
    if episode is None:
        return FINALIZE_FAILED_DE
    return FINALIZE_FAILED_DE.replace('.', ': ' + EPISODE_LOST_DE.format(n=int(episode)), 1)


def error_stop_episode_de(episode: int) -> str:
    """Why the node stopped a recording whose save raised; what is safe follows it."""
    return 'Aufnahme gestoppt: ' + EPISODE_LOST_DE.format(n=int(episode)) + TRY_AGAIN_DE


# F1 (round 6): a FINISH the server accepted while the recorder was busy; it is
# applied the moment the official discard releases the recorder.
FINISH_QUEUED_DE = 'Die Aufnahme wird beendet, sobald die verworfene Episode aufgeräumt ist.'


# ── a hard end (F1, 2026-12-11, review D-1/D-2) ───────────────────────────────

# The dataset is closed and whole after an episode, and LeRobot cannot open it for the next one (its cache has no room,
# most likely): the session ends like „Beenden“, with everything saved and uploaded.
CHECKPOINT_FAILED_DE = (SOURCE_STOP_PREFIX_DE + 'Nach Episode {n} konnte der Datensatz nicht für die nächste '
                        'Episode vorbereitet werden. Prüfe, ob noch genug Speicher frei ist.')


def checkpoint_failed_de(episode: int) -> str:
    return CHECKPOINT_FAILED_DE.format(n=int(episode))


# D-2: the Start of a dataset whose last session never finished (its crash
# marker) and which the Daten integrity gate finds broken.
DATASET_INTERRUPTED_DE = ('Die letzte Aufnahme von „{name}“ wurde unterbrochen, bevor der Datensatz '
                          'sauber abgeschlossen war. So kann er nicht fortgesetzt werden. Öffne den '
                          'Tab Daten und wähle dort „Reparieren“ – oder wähle einen anderen '
                          'Aufgabennamen.')

# D-2: the Start could not open an existing dataset, or its episodes do not fit what it counts: Daten offers its repair.
DATASET_DAMAGED_DE = ('Der Datensatz „{name}“ auf dem Roboter ist beschädigt und kann so nicht fortgesetzt '
                      'werden. Öffne den Tab Daten und wähle dort „Reparieren“ – oder wähle einen anderen '
                      'Aufgabennamen.')
# … and it is of a format whose card in Daten offers no repair: LeRobot's v2.1, or somebody else's files.
DATASET_FOREIGN_DE = ('Der Datensatz „{name}“ hat ein Format, das hier nicht fortgesetzt werden kann. Wähle einen '
                      'anderen Aufgabennamen.')
# … and it is known to be this PC (no room for LeRobot's cache, a path too long, a disk that does not answer).
DATASET_NOT_NOW_DE = ('Der Datensatz „{name}“ konnte gerade nicht geöffnet werden. Versuche es '
                      'gleich noch einmal. Hilft das nicht, prüfe im Tab Daten, ob noch genug Speicher frei ist, und '
                      'starte die Umgebung neu.')

# Nothing below had a sentence of its own.
DATASET_NOT_OPENED_DE = ('Der Datensatz konnte nicht angelegt oder geöffnet werden. Prüfe die Internetverbindung, schalte '
                         'unter „Erweitert“ das Hochladen aus oder wähle einen anderen Aufgabennamen.')

# The node's one-shot notice after a boot: datasets whose crash marker is still
# there (the boot's integrity check cleared every intact one).
INTERRUPTED_SESSIONS_DE = ('Eine frühere Aufnahme wurde unterbrochen und nicht sauber abgeschlossen: '
                           '{names}. Öffne den Tab Daten und wähle dort „Reparieren“.')


# A session ended inside a save (a power cut, a kill): that episode was taken back at the next boot or Start.
LAST_EPISODE_LOST_DE = ('Eine Aufnahme wurde mitten im Speichern unterbrochen: In {names} fehlt deshalb die letzte '
                        'Episode, sonst keine.')


EDIT_BROUGHT_BACK_DE = ('Im Tab Daten war eine Bearbeitung mittendrin abgebrochen. Wieder da: {names}. Darin können auch '
                        'Episoden sein, die du gelöscht hattest oder die noch in einem anderen Datensatz liegen.')


def edit_brought_back_de(names) -> str:
    return EDIT_BROUGHT_BACK_DE.format(names=names)


def last_episode_lost_de(names) -> str:
    return LAST_EPISODE_LOST_DE.format(names=names)


def dataset_interrupted_de(name) -> str:
    return DATASET_INTERRUPTED_DE.format(name=name)


def dataset_damaged_de(name) -> str:
    return DATASET_DAMAGED_DE.format(name=name)


def dataset_foreign_de(name) -> str:
    return DATASET_FOREIGN_DE.format(name=name)


def dataset_not_now_de(name) -> str:
    return DATASET_NOT_NOW_DE.format(name=name)


def interrupted_sessions_de(names) -> str:
    return INTERRUPTED_SESSIONS_DE.format(names=names)


# ── dataset existence and resume (D7, D4) ─────────────────────────────────────

# F4/D7 (round 6): the hub answered, and refused the rig's token. Since 042 the
# token is the student's own and is replaced on the Startseite.
HUB_CHECK_AUTH_DE = ('Hugging Face lehnt den Token des Roboters ab (ungültig oder abgelaufen). '
                     'Ersetze dein Token auf der Startseite oder schalte unter „Erweitert“ das '
                     'Hochladen aus.')

# F4 (round 6): a session started WITHOUT upload because the rig has no usable
# token. The page recognises the notice by its prefix (lockstep-tested).
UPLOAD_OFF_PREFIX_DE = 'Aufnahme ohne Hochladen: '
UPLOAD_OFF_NO_TOKEN_DE = (UPLOAD_OFF_PREFIX_DE + 'Auf dem Roboter ist kein Hugging-Face-Token '
                          'gespeichert. Der Datensatz bleibt auf dem Roboter; hinterlege dein '
                          'Token auf der Startseite und lade ihn später im Tab Daten hoch.')
UPLOAD_OFF_TOKEN_INVALID_DE = (UPLOAD_OFF_PREFIX_DE + 'Hugging Face lehnt den Token des Roboters '
                               'ab (ungültig oder abgelaufen). Der Datensatz bleibt auf dem '
                               'Roboter; ersetze dein Token auf der Startseite und lade ihn '
                               'später im Tab Daten hoch.')

# 042: the answers of /register_hf_user (the per-student token slot, see
# data_processing/hf_token_store.py). The reply is read by the SPA's token
# relay, which turns a refusal into the card's own wording, so these are the
# robot-side explanation (logs, a raw service call). None of them carries a
# token, a fingerprint or an exception text.
HF_TOKEN_SET_OK_DE = 'Dein Hugging-Face-Token ist auf dem Roboter aktiv.'
HF_TOKEN_CLEARED_DE = 'Das Hugging-Face-Token wurde vom Roboter entfernt.'
HF_TOKEN_NONE_DE = 'Auf dem Roboter ist kein Hugging-Face-Token gespeichert.'
# is_busy() is true for downloads, list fetches and uploads alike (audit M4),
# so the sentence names all three beside the recording (review e).
HF_TOKEN_BUSY_DE = ('Während der Roboter aufnimmt, etwas hoch- oder herunterlädt oder eine Liste '
                    'bei Hugging Face abfragt, kann das Token nicht geändert werden. Bitte versuche '
                    'es danach noch einmal.')
# A clear refused while busy is not forgotten: the node applies it by itself
# once the robot is idle (physical_ai_server.py::_apply_pending_hf_token_clear).
HF_TOKEN_CLEAR_QUEUED_DE = ('Während der Roboter aufnimmt, etwas hoch- oder herunterlädt oder eine '
                            'Liste bei Hugging Face abfragt, kann das Token nicht entfernt werden. Der '
                            'Roboter entfernt es von selbst, sobald er damit fertig ist.')
HF_TOKEN_SHAPE_DE = ('Das ist kein gültiges Hugging-Face-Token. Es beginnt mit „hf_“ und enthält '
                     'keine Leerzeichen.')
HF_TOKEN_UNSUPPORTED_DE = 'Dieser Roboter verwendet ein eigenes Token und nimmt kein persönliches an.'
HF_TOKEN_WRITE_FAILED_DE = 'Das Token konnte nicht auf dem Roboter gespeichert werden.'
# 2026-11-13: the token arrives ENCRYPTED for the robot's ephemeral key
# (data_processing/hf_token_crypto.py). The robot restarted since the page read
# its key (another key id), the ciphertext does not decrypt, or this node has no
# key at all. The SPA sends again with the key the next state message carries.
HF_TOKEN_ENC_STALE_DE = ('Der Roboter wurde inzwischen neu gestartet. Das Token wird gleich noch '
                         'einmal übertragen.')
HF_TOKEN_ENC_BAD_DE = 'Das verschlüsselte Token konnte auf dem Roboter nicht gelesen werden.'
# Verification round C (VC-05): an encrypted value is opened at most once.
HF_TOKEN_ENC_REPLAYED_DE = ('Diese verschlüsselte Übertragung wurde schon einmal angenommen und gilt '
                            'kein zweites Mal. Bitte das Token erneut übertragen.')
HF_TOKEN_ENC_UNSUPPORTED_DE = ('Dieser Roboter kann kein verschlüsseltes Token annehmen. Bitte die '
                               'Roboter-Software aktualisieren.')

RESUME_FPS_DE = ('Der Datensatz „{name}“ wurde mit {d} Bildern pro Sekunde aufgenommen. '
                 'Stell unter „Erweitert“ {d} Bilder pro Sekunde ein oder wähle einen neuen '
                 'Aufgabennamen.')

RESUME_FEATURES_DE = ('Der Datensatz „{name}“ wurde mit anderen Kameras oder Gelenken '
                      'aufgenommen. Wähle einen neuen Aufgabennamen.')

RESUME_ROBOT_DE = ('Der Datensatz „{name}“ gehört zu einem anderen Roboter. Wähle einen '
                   'neuen Aufgabennamen.')

RESUME_CODEC_DE = ('Der Datensatz „{name}“ wurde in einem Videoformat aufgenommen, das dieser '
                   'Roboter nicht aufnimmt. Wähle einen neuen Aufgabennamen.')


def resume_fps_de(name, dataset_fps) -> str:
    return RESUME_FPS_DE.format(name=name, d=int(dataset_fps))


def resume_features_de(name) -> str:
    return RESUME_FEATURES_DE.format(name=name)


def resume_robot_de(name) -> str:
    return RESUME_ROBOT_DE.format(name=name)


def resume_codec_de(name) -> str:
    return RESUME_CODEC_DE.format(name=name)


# D58: a dataset is never continued with another scene-camera arrangement
# (scene_provenance.py), and a tower session stamps the dataset it creates.
SCENE_CAMERA_NAMES_DE = {'legacy': 'der bisherigen Szenen-Kamera', 'tower_v1': 'der Turm-Kamera'}

RESUME_SCENE_CAMERA_DE = ('Der Datensatz „{name}“ wurde mit {then} aufgenommen, dieser Roboter nimmt '
                          'jetzt mit {now} auf. Die beiden Ansichten dürfen nicht in einem Datensatz '
                          'gemischt werden. Wähle einen neuen Aufgabennamen.')

SCENE_STAMP_FAILED_DE = ('Der Datensatz „{name}“ konnte nicht als Aufnahme der Turm-Kamera '
                         'gekennzeichnet werden – es wurde nichts aufgenommen. Bitte einen neuen '
                         'Aufgabennamen wählen und den freien Speicherplatz prüfen.')


def resume_scene_camera_de(name, then, now) -> str:
    """``then``/``now``: the dataset's and the robot's profile (``legacy``,
    ``tower_v1``)."""
    return RESUME_SCENE_CAMERA_DE.format(
        name=name, then=SCENE_CAMERA_NAMES_DE[then], now=SCENE_CAMERA_NAMES_DE[now])


def scene_stamp_failed_de(name) -> str:
    return SCENE_STAMP_FAILED_DE.format(name=name)


# 2.41.14 (P8): the same tower camera, another recorded window (framing).
RESUME_SCENE_FRAMING_DE = ('Der Datensatz „{name}“ wurde mit einem anderen Bildausschnitt der Turm-Kamera '
                           'aufgenommen und kann deshalb nicht fortgesetzt werden. Er bleibt erhalten – bitte '
                           'für neue Aufnahmen einen neuen Aufgabennamen wählen.')


def resume_scene_framing_de(name) -> str:
    return RESUME_SCENE_FRAMING_DE.format(name=name)


# ── the record rule of a dataset (release 2.41.6, D3/D9) ──────────────────────
# No version number in any of them (a version in a runtime sentence is a release
# fact only one commit can check); the release note carries it.

RESUME_RECORD_RULE_OLD_DE = ('Der Datensatz „{name}“ wurde mit der früheren Aufnahmeweise aufgenommen. Inzwischen '
                             'nimmt der Roboter Kamerabilder und Gelenkwerte so auf, wie ein Modell sie beim '
                             'Ausführen sieht, und alte und neue Episoden dürfen nicht in einem Datensatz gemischt '
                             'werden. Dein Datensatz bleibt erhalten. Wähle einen neuen Aufgabennamen.')

RESUME_RECORD_RULE_NEW_DE = ('Der Datensatz „{name}“ wurde mit der neuen Aufnahmeweise aufgenommen, dieser Roboter '
                             'nimmt zurzeit mit der früheren auf. Alte und neue Episoden dürfen nicht in einem '
                             'Datensatz gemischt werden. Dein Datensatz bleibt erhalten. Wähle einen neuen '
                             'Aufgabennamen.')

RECORD_RULE_STAMP_FAILED_DE = ('Der Datensatz „{name}“ konnte nicht mit seiner Aufnahmeweise gekennzeichnet werden '
                               '– es wurde nichts aufgenommen. Bitte einen neuen Aufgabennamen wählen und den '
                               'freien Speicherplatz prüfen.')


def resume_record_rule_de(name, then, now) -> str:
    """``then``/``now``: the dataset's and the robot's record rule; only the two
    pairs that are refused have a sentence (ValueError otherwise)."""
    if (then, now) == ('phase', 'grid'):
        return RESUME_RECORD_RULE_OLD_DE.format(name=name)
    if (then, now) == ('grid', 'phase'):
        return RESUME_RECORD_RULE_NEW_DE.format(name=name)
    raise ValueError(f'no refusal sentence for {then!r} -> {now!r}')


def record_rule_stamp_failed_de(name) -> str:
    return RECORD_RULE_STAMP_FAILED_DE.format(name=name)


# ── upload (F7, R5-4b) ────────────────────────────────────────────────────────

# The end-of-session upload could not be handed to the worker.
UPLOAD_NOT_STARTED_DE = ('Das Hochladen konnte nicht gestartet werden. Du kannst den Datensatz '
                         'später im Tab Daten hochladen.')

# The namespace guard: the rig's token does not own the target account. Names
# neither namespace nor repo (an arbitrary-text oracle otherwise).
NAMESPACE_REFUSED_DE = ('Upload abgelehnt: Der Roboter darf nicht in dieses HuggingFace-Konto '
                        'hochladen. Bitte die „Benutzer-ID“ prüfen und erneut anmelden.')

# The training pointer (`v3.0`) could not be moved to the uploaded commit
# (Daten 2.0 §E2 step 7: the data is on the hub, the tag is not).
HUB_TAG_FAILED_DE = ('Der Versions-Tag des Datensatzes konnte nicht aktualisiert werden. Ohne '
                     'aktuellen Tag trainiert die Cloud auf einem alten Stand — bitte den Upload '
                     'erneut versuchen.')

# ── Daten 2.0: the guarded upload, the sync at Start, the auto-upload (§J.6 [R]) ─
#
# Every sentence below that sends the student somewhere names the Daten tab, so
# the Aufnahme finish card adds no second „später hochladen" line
# (components/Record/model/finishModel.js::POINTS_TO_DATEN_TAB).

# §E2 step 3/6: the hub moved between the decision and the commit (Hugging Face
# refused the commit's stale parent, or our read-back found other data). R2-1:
# the sentence makes no promise about what „Beide behalten" keeps, because that
# depends on the dataset (three-way with a sync record, the union without one);
# it points to the Daten tab, whose per-dataset tip states it exactly
# (datenCopy.js keepBoth.tip / keepBoth.tipNoBase).
HUB_CHANGED_SINCE_CHECK_DE = ('Auf Hugging Face hat sich der Datensatz inzwischen geändert. Es wurde '
                              'nichts hochgeladen. Öffne den Tab Daten und entscheide, welche Version '
                              'du behalten willst. Dort steht auch, was „Beide behalten“ bei diesem '
                              'Datensatz behält.')
# §E2 step 0 (audit M3): a crash marker — a running session, or one never finalized.
# T1-3: both local-gate refusals happen before anything reaches the hub, also for
# a copy that was never uploaded (no online version): neither sentence assumes one.
# True as well of a whole dataset whose marker another program held when the lesson ended.
UPLOAD_IN_SESSION_DE = ('Nicht hochgeladen: Die letzte Aufnahme dieses Datensatzes ist noch nicht abgeschlossen. Auf Hugging '
                        'Face wurde nichts verändert. Wähle im Tab Daten „Reparieren“: Alle heilen Episoden bleiben erhalten.')
# §E2 step 5b (audit M3/m2): our own checks found damage. A repair leaves out what is not whole and names it.
UPLOAD_DAMAGED_DE = ('Nicht hochgeladen: Der Datensatz ist beschädigt. Auf Hugging Face wurde nichts verändert. '
                     'Wähle im Tab Daten „Reparieren“: Alle heilen Episoden bleiben erhalten.')
# LeRobot alone refuses it, and it is not known to be this PC.
UPLOAD_NOT_KNOWN_DE = ('Nicht hochgeladen: Der Datensatz lässt sich nicht öffnen, und der Grund ist nicht '
                       'bekannt. Wähle im Tab Daten „Reparieren“.')
# §E2 step 0 (audit M3): a file that was synced is not the synced one any more, and nothing here says which is right.
UPLOAD_BROKEN_DE = ('Nicht hochgeladen: Der Datensatz auf dem Roboter ist unvollständig oder '
                    'beschädigt. Auf Hugging Face wurde nichts verändert. Lade im Tab Daten die '
                    'Online-Version, falls es eine gibt.')
# The dataset passed our own checks, and LeRobot could not load it on this PC (its cache has no room or no path).
UPLOAD_NOT_CHECKED_DE = ('Nicht hochgeladen: Der Datensatz konnte gerade nicht geprüft werden. '
                         'Versuche es gleich noch einmal. Hilft das nicht, prüfe im Tab Daten, '
                         'ob noch genug Speicher frei ist, und starte die Umgebung neu.')
# hub_sync's local gate, by its codes.
LOCAL_GATE_REFUSALS_DE = {
    'in_session': UPLOAD_IN_SESSION_DE, 'damaged': UPLOAD_DAMAGED_DE, 'not_known': UPLOAD_NOT_KNOWN_DE,
    'not_checked': UPLOAD_NOT_CHECKED_DE, 'local_broken': UPLOAD_BROKEN_DE,
}
# §E2 step 6 (G-13): the commit landed but could not be read back (status Success).
UPLOAD_UNCONFIRMED_DE = ('Hochgeladen, aber Hugging Face hat es noch nicht bestätigt. Im Tab Daten '
                         'siehst du, ob noch etwas zu tun ist.')
# §E2 steps 3/4: the hub holds another version (decided at upload time, or the exact check).
UPLOAD_HUB_DIFFERS_DE = ('Auf Hugging Face gibt es diesen Datensatz schon in einer anderen Version. '
                         'Es wurde nichts überschrieben. Öffne den Tab Daten, vergleiche beide '
                         'Versionen und entscheide dort.')

# §C4 (D14): the recording Start against the hub.
SYNC_CONFLICT_DE = ('Dieser Datensatz wurde hier geändert, und auf Hugging Face gibt es inzwischen '
                    'eine neuere Version. Entscheide im Tab Daten, welche du behalten willst, und '
                    'starte dann die Aufnahme neu.')
SYNC_UNKNOWN_DE = ('Der Datensatz hier und der auf Hugging Face sind verschieden, und EduBotics kann '
                   'nicht erkennen, welcher neuer ist. Entscheide im Tab Daten, welche Version du '
                   'behalten willst, und starte dann die Aufnahme neu.')
SYNC_HUB_UNUSABLE_DE = ('Die Version auf Hugging Face kann EduBotics nicht öffnen (älteres Format, '
                        'anderer Roboter oder unbekanntes Format). Die Aufnahme wurde nicht gestartet. '
                        'Wähle einen anderen Aufgabennamen.')
SYNC_DOWNLOAD_FAILED_DE = ('Die neuere Version von Hugging Face konnte nicht geladen werden. Die '
                           'Aufnahme wurde nicht gestartet, damit nichts überschrieben wird. Versuche '
                           'es gleich noch einmal oder schalte unter „Erweitert“ das Hochladen aus.')
SYNC_DISK_DE = ('Die neuere Version von Hugging Face braucht {need}, frei sind {free}, und für '
                'Aufnahmen müssen 3 GB frei bleiben. Die Aufnahme wurde nicht gestartet. Lösche zuerst '
                'alte Datensätze im Tab Daten.')
PRIVATE_ONTO_PUBLIC_DE = ('Der Datensatz „{name}“ ist auf Hugging Face öffentlich: Was du darin aufnimmst, kann jeder '
                          'sehen. Gib der Aufgabe einen anderen Namen. Oder wähle unter „Erweitert“ die Sichtbarkeit '
                          '„Öffentlich“, wenn jeder es sehen darf.')
PRIVATE_HERE_DE = ('Nicht hochgeladen: Der Datensatz „{name}“ ist auf Hugging Face öffentlich, und {takes} nur hier: '
                   '{episodes}. {way} Oder wähle im Tab Daten beim Hochladen „Auch die privaten Aufnahmen veröffentlichen“.')
# „Aufteilen“ leaves at least one episode where it is.
PRIVATE_HERE_SPLIT_DE = 'Lege sie im Tab Daten mit „Aufteilen“ in einen eigenen Datensatz.'
PRIVATE_HERE_ALL_DE = 'Stelle den Datensatz auf huggingface.co auf privat.'
OFFLINE_START_DE = ('Hugging Face war beim Start nicht erreichbar. Die Aufnahme läuft trotzdem; beim '
                    'Hochladen am Ende prüft EduBotics, dass auf Hugging Face nichts überschrieben '
                    'wird.')
DATASET_BUSY_START_DE = ('Dieser Datensatz wird gerade im Tab Daten bearbeitet oder geladen. Starte '
                         'die Aufnahme, wenn das fertig ist.')

# The end-of-session auto-upload could not be handed to the HF worker (the node's
# _enqueue_dataset_upload); the exception text goes to the log only.
AUTO_UPLOAD_NO_WORKER_DE = ('Automatisches Hochladen fehlgeschlagen: Der Hugging-Face-Dienst des '
                            'Roboters konnte nicht starten. Lade den Datensatz später im Tab Daten '
                            'hoch.')
AUTO_UPLOAD_BUSY_DE = ('Automatisches Hochladen übersprungen: Gerade läuft ein anderer '
                       'Hugging-Face-Vorgang. Wenn er beendet ist, lade den Datensatz im Tab Daten '
                       'hoch.')
AUTO_UPLOAD_REFUSED_DE = ('Automatisches Hochladen fehlgeschlagen: Der Hugging-Face-Dienst des '
                          'Roboters hat die Anfrage abgelehnt. Lade den Datensatz später im Tab Daten '
                          'hoch.')
AUTO_UPLOAD_FAILED_DE = 'Automatisches Hochladen fehlgeschlagen. Lade den Datensatz später im Tab Daten hoch.'


def _format_gb_de(n) -> str:
    """The same rule as signal_status.format_gb_de (this module imports no
    package; a test pins the two equal)."""
    return f'{int(n) / 1e9:.1f}'.replace('.', ',') + ' GB'


def sync_disk_de(free, need) -> str:
    """D14's sync download does not fit: ``free``/``need`` in bytes (the
    download worker's result)."""
    return SYNC_DISK_DE.format(free=_format_gb_de(free), need=_format_gb_de(need))


UPLOAD_STALL_DE = ('Das Hochladen kommt nicht mehr voran. Prüfe die Internetverbindung des '
                   'Roboters. Der Datensatz bleibt auf dem Roboter gespeichert; du kannst ihn '
                   'später im Tab Daten hochladen.')

# Item g (2026-10-04): a download with no progress, or a list fetch / delete
# that never answers, is ended like an upload stall.
DOWNLOAD_STALL_DE = ('Das Herunterladen von Hugging Face kommt nicht mehr voran. Prüfe die '
                     'Internetverbindung des Roboters und versuche es danach noch einmal.')
HUB_QUERY_STALL_DE = ('Hugging Face hat nicht rechtzeitig geantwortet. Prüfe die '
                      'Internetverbindung des Roboters und versuche es danach noch einmal.')

# Byte-identical with DataManager.HF_AUTH_ERROR_DE (it MUST point at the
# Startseite, where the student replaces the token, never at `hf auth login`);
# fenced by test_record_texts_de.py. No „restart the environment" any more: a
# replaced token applies at once (042).
HF_AUTH_ERROR_DE = (
    'Hugging Face-Token ungültig oder abgelaufen. Ersetze dein Token auf der '
    'Startseite der EduBotics-App.'
)
HF_NETWORK_ERROR_DE = ('Hugging Face ist gerade nicht erreichbar. Prüfe die '
                       'Internetverbindung des Roboters.')
HF_BUSY_ERROR_DE = ('Hugging Face meldet gerade zu viele Anfragen. Bitte warte eine Minute '
                    'und versuche es dann erneut.')
HF_SERVER_ERROR_DE = ('Hugging Face meldet gerade einen Serverfehler. Bitte versuche es '
                      'später erneut.')

# classify_hf_error(exc) -> sentence; None (unclassified) keeps the caller's own
# generic sentence.
HF_ERROR_SENTENCES_DE = {
    'auth': HF_AUTH_ERROR_DE,
    'network': HF_NETWORK_ERROR_DE,
    'busy': HF_BUSY_ERROR_DE,
    'server': HF_SERVER_ERROR_DE,
}


# ── per-take integrity (C5, warn only) ────────────────────────────────────────

TAKE_LOST_SLOTS_DE = ('Episode {n}: Der Rechner kam nicht hinterher, {x} von {y} Bildern {verb} '
                      '({s} s). Die Episode wurde gespeichert; nimm sie neu auf, wenn sie '
                      'wichtig ist.')

# Not „mehr Licht hilft“: the dark slows a camera down evenly, and that is taken off before.
TAKE_MISSING_PICTURES_DE = ('Episode {n}: Von der {camera} fehlen {x} Bilder. Die Episode ist '
                            'gespeichert. Passiert das oft, prüfe das Kabel der Kamera.')

TAKE_ARM_LATE_DE = ('Episode {n}: Die Armdaten kamen zeitweise verspätet an (bis {ms} ms). Die '
                    'Episode wurde gespeichert; nimm sie neu auf, wenn sie wichtig ist.')


def format_seconds_de(seconds: float) -> str:
    """Seconds with a German decimal comma: 0.0333 -> '0,03', 1.5 -> '1,5', 2.0 -> '2'."""
    text = f'{max(0.0, float(seconds)):.2f}'.rstrip('0').rstrip('.')
    return text.replace('.', ',')


def take_lost_slots_de(episode: int, lost: int, planned: int, seconds: float) -> str:
    return TAKE_LOST_SLOTS_DE.format(n=int(episode), x=int(lost), y=int(planned),
                                     verb='fehlt' if int(lost) == 1 else 'fehlen',
                                     s=format_seconds_de(seconds))


def take_missing_pictures_de(episode: int, camera, missing: int) -> str:
    return TAKE_MISSING_PICTURES_DE.format(n=int(episode), camera=camera_name_de(camera), x=int(missing))


def take_arm_late_de(episode: int, milliseconds: float) -> str:
    return TAKE_ARM_LATE_DE.format(n=int(episode), ms=int(round(milliseconds)))


def private_onto_public_de(name: str) -> str:
    """„Privat“ was chosen for a dataset that is public on Hugging Face: the Start is refused."""
    return PRIVATE_ONTO_PUBLIC_DE.format(name=name)


def episodes_de(numbers) -> str:
    """``[1, 3, 4, 5]`` → „Episoden 2 und 4 bis 6“, as the page counts them."""
    runs = []
    for n in sorted(numbers):
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    said = [part for a, b in runs for part in ([f'{a + 1} bis {b + 1}'] if b > a + 1 else map(str, range(a + 1, b + 2)))]
    return ('Episode ' if len(numbers) == 1 else 'Episoden ') + ' und '.join([', '.join(said[:-1]), said[-1]] if said[1:] else said)


def private_here_de(name: str, numbers, total: int) -> str:
    """An upload into a public repository was held back: ``numbers`` of its ``total`` takes were recorded with „Privat“."""
    way = PRIVATE_HERE_SPLIT_DE if len(numbers) < total else PRIVATE_HERE_ALL_DE
    takes = 'eine private Aufnahme liegt' if len(numbers) == 1 else f'{len(numbers)} private Aufnahmen liegen'
    return PRIVATE_HERE_DE.format(name=name, takes=takes, episodes=episodes_de(numbers), way=way)
