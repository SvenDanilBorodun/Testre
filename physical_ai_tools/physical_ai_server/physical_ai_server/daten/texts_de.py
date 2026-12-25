#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.

"""Every German sentence of the Daten service, the sidecar and the edit and
download workers (spec §J.6, the constants tagged [D]).

The recorder's and the upload's sentences live in
``data_processing/record_texts_de.py`` (tagged [R]). The page shows each one
verbatim (Rule §1); quotes are typographic („…“), never straight
(``robotis_ai_setup/tests/test_daten_texts_de.py``). Stdlib only and free of
package imports, so a worker or a deps-free test can load it by path.
"""

from __future__ import annotations

# ── busy: one sentence per kind (§D3) ─────────────────────────────────────────

BUSY_RECORD_DE = 'Dieser Datensatz wird gerade aufgenommen. Bearbeiten geht erst nach der Aufnahme.'
# T1-3: an upload (the Daten upload, the old page's /huggingface/control upload)
# refused because the dataset records says „Hochladen“, not „Bearbeiten“.
BUSY_RECORD_UPLOAD_DE = 'Dieser Datensatz wird gerade aufgenommen. Hochladen geht erst nach der Aufnahme.'
BUSY_UPLOAD_DE = 'Dieser Datensatz wird gerade hochgeladen. Warte, bis das Hochladen fertig ist.'
BUSY_DOWNLOAD_DE = ('Dieser Datensatz wird gerade von Hugging Face geladen. Warte, bis das '
                    'fertig ist.')
BUSY_EDIT_DE = 'Es läuft gerade eine andere Bearbeitung. Warte, bis sie fertig ist.'

# ── refusals of /daten/command (§J.3) ─────────────────────────────────────────

NOT_FOUND_DE = 'Diesen Datensatz gibt es auf dem Roboter nicht mehr. Lade die Liste neu.'
EXISTS_DE = 'Einen Datensatz mit diesem Namen gibt es hier schon. Wähle einen anderen Namen.'
STALE_DE = 'Der Datensatz hat sich inzwischen geändert. Lade ihn neu und markiere erneut.'
STALE_ACTION_DE = ('Der Datensatz auf dem Roboter hat sich inzwischen geändert. Schau dir den neuen Stand an und entscheide '
                   'dann noch einmal.')
# R2-2: a keep_both whose dataset's own sync record already names the head the
# page showed (`stale`): nothing to merge, a plain upload is right, and the
# union would bring back the episodes deleted here.
KEEP_BOTH_NOTHING_TO_MERGE_DE = ('Auf Hugging Face hat sich seit dem letzten Abgleich nichts '
                                 'geändert. Lade den Datensatz einfach hoch.')
NAMESPACE_EDIT_DE = 'Der neue Datensatz kann nur in deinem eigenen Hugging-Face-Konto angelegt werden.'
INVALID_EPISODES_DE = ('Die Auswahl der Episoden passt nicht zu diesem Datensatz. Lade die Seite neu '
                       'und wähle noch einmal.')
INCOMPLETE_DE = ('Dieser Datensatz ist unvollständig und kann so nicht bearbeitet werden. Wähle '
                 '„Reparieren“: Alle heilen Episoden bleiben erhalten.')
EMPTY_DE = 'In diesem Datensatz ist noch keine Episode.'
IN_SESSION_DE = ('Dieser Datensatz wird gerade aufgenommen, oder die Aufnahme wurde unterbrochen. '
                 'Nimmt gerade niemand auf, wähle „Reparieren“.')
OLD_FORMAT_DE = 'Dieser Datensatz hat ein älteres Format (v2.1) und kann hier nur ganz gelöscht werden.'
UNSUPPORTED_DE = ('Dieser Datensatz ist in einem Format gespeichert, das EduBotics nicht bearbeiten '
                  'kann. Du kannst ihn ganz löschen.')
UNAVAILABLE_DE = ('Hugging Face ist auf dem Roboter gerade nicht verfügbar. Versuche es gleich noch '
                  'einmal.')

# ── the edit engine's failures (§D1, SurgeryError codes) ──────────────────────

LAYOUT_DE = ('Dieser Datensatz ist beschädigt und kann so nicht bearbeitet werden. Wähle '
             '„Reparieren“: Alle heilen Episoden bleiben erhalten.')
UNALIGNED_DE = ('Die Videos dieses Datensatzes sind nicht an den Episodengrenzen geschnitten. '
                'Bearbeiten geht hier nicht; trainieren kannst du ihn trotzdem.')
INCOMPATIBLE_DE = 'Diese Datensätze lassen sich nicht zusammenführen: {names}.'
VERIFY_FAILED_DE = 'Das Ergebnis der Bearbeitung war nicht in Ordnung.'
RUN_EDIT_FAILED_DE = 'Beim Bearbeiten des Datensatzes ist ein unerwarteter Fehler aufgetreten.'
# What a failure left is said by whoever looked at the dataset before and after it (node_service.what_it_left_de), and by no
# sentence of its own: „nicht verändert“ was false after a merge that only could not be uploaded (2026-12-24).
UNCHANGED_DE = 'Auf dem Roboter wurde nichts verändert.'
CHANGED_DE = 'Der Datensatz auf dem Roboter ist aber schon verändert. Sieh ihn dir an, bevor du es noch einmal versuchst.'
NOT_LOOKED_DE = ('Ob sich der Datensatz auf dem Roboter verändert hat, lässt sich gerade nicht sagen. Sieh ihn dir an, bevor du '
                 'es noch einmal versuchst.')
MERGED_NOT_UPLOADED_DE = 'Beide Versionen sind hier schon zusammengeführt, nur das Hochladen fehlt noch.'
# Windows: another program held a file of the dataset for longer than the retry (platform_compat.REPLACE_RETRY_S).
DATASET_FILE_BUSY_DE = ('Eine Datei des Datensatzes wird gerade von einem anderen Programm benutzt, zum '
                        'Beispiel vom Virenscanner. Bitte in ein paar Sekunden erneut versuchen.')
# Something this PC cannot do just now (platform_compat.unreadable): no memory, no file handle, a full disk.
NOT_NOW_DE = ('Das ging gerade nicht. Versuche es gleich noch einmal. Hilft das nicht, '
              'prüfe im Tab Daten, ob noch genug Speicher frei ist, und starte die Umgebung neu.')


def failure_de(error, platform, otherwise):
    """What the student reads about ``error`` when it may be the PC's (``platform``: ``utils.platform_compat``)."""
    if platform.is_busy(error):
        return DATASET_FILE_BUSY_DE
    pcs = platform.unreadable(error) or getattr(error, 'pcs', False)            # (v3_surgery.NotChecked)
    return NOT_NOW_DE if pcs else otherwise


# „Reparieren“: every take is whole, and the videos of a dataset from elsewhere cannot be cut between them.
REPAIR_UNALIGNED_DE = ('Dieser Datensatz lässt sich hier nicht reparieren: Seine Videos sind nicht an den '
                       'Episodengrenzen geschnitten. Lade die Online-Version, '
                       'falls es eine gibt.')
# F1 (2026-12-11): … it found nothing it can prove whole.
REPAIR_IMPOSSIBLE_DE = ('Dieser Datensatz lässt sich nicht sicher reparieren – zu viel davon ist '
                        'nicht mehr lesbar. Du kannst ihn ganz löschen '
                        'oder die Online-Version laden, falls es eine gibt.')
UNKNOWN_MODE_DE = 'Diese Bearbeitung kennt der Roboter nicht.'

# The German label of each compatibility check (contract.MERGE_CHECKS order); the
# page's merge panel names the same checks.
MERGE_CHECK_LABELS_DE = {
    'version': 'Datensatz-Format',
    'robot': 'Roboter',
    'fps': 'Bildrate',
    'cameras': 'Kameras',
    'joints': 'Gelenke',
    'video': 'Videoformat',
    'stats': 'Statistiken',
    'scene_camera': 'Szenen-Kamera',
    'record_rule': 'Aufnahmeweise',
}

# ── disk (§D3, §E3, §E10) ─────────────────────────────────────────────────────

DISK_EDIT_DE = ('Für diese Bearbeitung ist zu wenig Speicher frei ({free} frei, etwa {need} nötig). '
                'Lösche zuerst alte Datensätze.')
DOWNLOAD_DISK_DE = ('Für diesen Datensatz ist zu wenig Speicher frei ({free} frei, {need} nötig, und '
                    'für Aufnahmen müssen 3 GB frei bleiben). Lösche zuerst alte Datensätze.')
KEEP_BOTH_DISK_DE = ('Zum Zusammenführen ist zu wenig Speicher frei ({free} frei, etwa {need} '
                     'nötig). Lösche zuerst alte Datensätze.')

# ── downloads (§E3) ───────────────────────────────────────────────────────────

DOWNLOAD_OLD_FORMAT_DE = 'Dieser Datensatz hat ein älteres Format und kann nicht geladen werden.'
DOWNLOAD_OTHER_ROBOT_DE = ('Dieser Datensatz stammt von einem anderen Roboter und kann hier nicht '
                           'geöffnet werden.')
DOWNLOAD_UNSUPPORTED_DE = 'Dieser Datensatz ist in einem Format gespeichert, das EduBotics nicht öffnen kann.'
DOWNLOAD_BROKEN_DE = 'Der geladene Datensatz ist unvollständig oder beschädigt.'
DOWNLOAD_EXISTS_DE = 'Diesen Datensatz gibt es hier schon. Lade die neuere Version im Tab Daten.'
DOWNLOAD_NOT_FOUND_DE = 'Diesen Datensatz gibt es auf Hugging Face nicht (mehr), oder dein Konto darf ihn nicht lesen.'
DOWNLOAD_TOKEN_CHANGED_DE = 'Das Laden wurde abgebrochen, weil sich ein anderes Konto angemeldet hat.'
DOWNLOAD_FAILED_DE = 'Beim Laden ist ein unerwarteter Fehler aufgetreten.'

# ── the sidecar under the native robot tier (spec C, C4-05c) ──────────────────

# Its third exit inside a minute: the robot tier waits 30 s before the next start
# (edubotics_robot/sidecar.py: BURST_EXITS, BURST_WINDOW_S, PAUSE_S); one
# [FEHLER] line in the Protokoll.
SIDECAR_PAUSED_DE = ('Der Hintergrunddienst für den Tab Daten ist dreimal innerhalb einer Minute '
                     'abgestürzt und startet in 30 Sekunden neu. Bis dahin kann der Tab Daten keine '
                     'Datensätze anzeigen. Das Aufnehmen läuft normal weiter.')


def format_gb_de(n) -> str:
    """Decimal gigabytes, one decimal, German comma — the same rule as
    ``signal_status.format_gb_de`` (a test pins the two equal)."""
    return f'{int(n) / 1e9:.1f}'.replace('.', ',') + ' GB'


def disk_edit_de(free, need) -> str:
    return DISK_EDIT_DE.format(free=format_gb_de(free), need=format_gb_de(need))


def download_disk_de(free, need) -> str:
    return DOWNLOAD_DISK_DE.format(free=format_gb_de(free), need=format_gb_de(need))


def keep_both_disk_de(free, need) -> str:
    return KEEP_BOTH_DISK_DE.format(free=format_gb_de(free), need=format_gb_de(need))


def incompatible_de(names) -> str:
    """``names``: the failing check ids (``MERGE_CHECKS``) or German labels."""
    labels = [MERGE_CHECK_LABELS_DE.get(str(n), str(n)) for n in (names or [])]
    return INCOMPATIBLE_DE.format(names=', '.join(labels))
