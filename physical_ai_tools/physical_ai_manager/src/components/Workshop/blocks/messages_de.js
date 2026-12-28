/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// Robot-arm safety envelope mirrored from omx_f_config.yaml so the
// editor's setValidator() can clamp move_to coordinates *before* a
// runtime safety_envelope rejects the trajectory. The values here MUST
// stay loose enough that legitimate destinations aren't rejected — the
// server is still the authoritative envelope, this is just a UX hint.
export const WORKSPACE_BOUNDS_M = {
  x: { min: -0.40, max: 0.40 },
  y: { min: -0.40, max: 0.40 },
  z: { min: -0.05, max: 0.50 },
};

export const DE = {
  // Toolbox categories. CATEGORY_BEWEGUNG is the static motion category, named
  // „Arm" (owner decision S-1), so „Bewegungen" means only the recorded
  // motions of the Sammlung; the key keeps its name.
  CATEGORY_BEWEGUNG: 'Arm',
  CATEGORY_WAHRNEHMUNG: 'Wahrnehmung',
  CATEGORY_EREIGNISSE: 'Ereignisse',
  CATEGORY_ZIELE: 'Ziele',
  CATEGORY_LOGIK: 'Logik',
  CATEGORY_LISTE: 'Listen',
  CATEGORY_VARIABLEN: 'Variablen',
  CATEGORY_FUNKTIONEN: 'Funktionen',
  CATEGORY_MATHE: 'Mathe',
  CATEGORY_TEXT: 'Text',
  CATEGORY_AUSGABE: 'Ausgabe',
  CATEGORY_ZAEHLER: 'Zähler',
  CATEGORY_VORSCHLAEGE: 'Vorschläge',
  // The two toolbox headings (sammlung/ToolboxHeading.js): over the four
  // Sammlung groups and over the static categories.
  TOOLBOX_HEADING_SAMMLUNG: 'Meine Sammlung',
  TOOLBOX_HEADING_BAUSTEINE: 'Bausteine',
  // Shown in „Vorschläge" before the student has used any block. Replaces the
  // English placeholder @blockly/suggested-blocks hardcodes (BlocklyWorkspace).
  SUGGESTED_EMPTY: 'Noch keine Blöcke benutzt — hier erscheinen die, die du oft verwendest.',

  // @blockly/workspace-backpack ships its five context-menu strings in ENGLISH
  // (`Blockly.Msg.COPY_TO_BACKPACK` …) and Blockly's German catalog defines
  // none of them, so the editor would show „Copy to Backpack" in an otherwise
  // German menu. `BlocklyWorkspace::germanizeBackpackMenu` assigns these onto
  // `Blockly.Msg` after the plugin module loads and before any Backpack is
  // constructed — two of the four menu entries capture their text at
  // REGISTRATION time, so a later assignment would come too late.
  BACKPACK_COPY: 'In den Rucksack kopieren',
  BACKPACK_COPY_ALL: 'Alle Blöcke in den Rucksack kopieren',
  BACKPACK_PASTE_ALL: 'Alle Blöcke aus dem Rucksack einfügen',
  BACKPACK_REMOVE: 'Aus dem Rucksack entfernen',
  BACKPACK_EMPTY: 'Rucksack leeren',

  // @blockly/block-plus-minus writes `Blockly.Msg.PROCEDURE_VARIABLE` in
  // ENGLISH („variable:") at module evaluation, and Blockly's German catalog
  // has no such key — so every parameter row of every „Funktion" block read
  // „variable: x". Assigned right after the plugin import, for the same reason
  // the backpack strings are.
  PROCEDURE_VARIABLE: 'Variable:',

  // @blockly/plugin-workspace-search hardcodes its four strings in English.
  // They are the Ctrl+F bar's placeholder and the aria-labels of its three
  // buttons, i.e. the only text that plugin shows a student.
  SEARCH_PLACEHOLDER: 'Suchen',
  SEARCH_NEXT: 'Nächster Treffer',
  SEARCH_PREVIOUS: 'Vorheriger Treffer',
  SEARCH_CLOSE: 'Suche schließen',

  // Editor-side warnings for a SAVED value the robot refuses. The load path
  // keeps such a value verbatim (blocks/fieldLoad.js), so this is what tells
  // the student, on the block, instead of the name being silently repaired.
  SAVED_NAME_WARNING:
    'Dieser Name passt nicht mehr zu den erlaubten Zeichen. Der Roboter lehnt '
    + 'ihn ab — bitte tippe den Namen neu ein.',
  LIST_TOO_LONG_WARNING:
    'Diese Liste hat mehr als 20 gefüllte Felder. So viele nimmt der Roboter '
    + 'nicht an — bitte entferne ein paar.',

  // Appended to an object type a block was saved with while the object list
  // does not (yet) contain it, so the student can see it is being kept.
  OBJECT_TYPE_UNKNOWN: '(unbekannt)',

  // Motion blocks
  // BlocklyWorkspace.jsx: a program that holds a block type this page does not know.
  PROGRAM_NOT_LOADABLE:
    'Dieses Programm hat Blöcke, die diese EduBotics-Version nicht kennt — bitte EduBotics auf diesem PC '
    + 'aktualisieren; gespeichert bleibt es, wie es ist.',
  HOME: 'Heimposition',
  CLEAR_VIEW: 'Arm aus dem Bild fahren',
  OPEN_GRIPPER: 'Greifer öffnen',
  CLOSE_GRIPPER: 'Greifer schließen',
  MOVE_TO: 'bewege zu %1',
  PICKUP: 'aufnehmen %1',
  DROP_AT: 'ablegen bei %1',
  WAIT_SECONDS: 'warte %1 Sekunden',
  // Grasp split (Phase 1) — explicit grasp-sequence motion steps, each
  // consuming a Greifziel (except LIFT, which has no argument).
  MOVE_ABOVE: 'fahre über %1',
  DESCEND_TO: 'senke auf %1',
  CLOSE_ON_OBJECT: 'schließe um %1',
  LIFT: 'hebe an',

  // Batch 2b — replay a recorded hand-guided motion. The trajectory NAME field
  // is a hard contract with the Python interpreter (`_build_args` lowercases →
  // args['name']; the server resolves it against ctx.trajectories). The run bar
  // (RunControls) injects the referenced trajectories as a top-level sibling.
  REPLAY_TRAJECTORY: 'spiele Bewegung %1 ab',

  // Phase-2 Tempo — OPTIONAL per-move „mit Tempo" dropdown on the transit blocks
  // (bewege zu / fahre über / hebe an / aufnehmen / ablegen). The first option
  // „Standard" → the server's _move_tempo returns None → the global run-bar
  // tempo applies; the others force that move's speed. The field name
  // GESCHWINDIGKEIT is a hard contract (interpreter lowercases → args['geschwindigkeit']).
  TEMPO_FIELD_LABEL: 'Tempo',
  TEMPO_GLOBAL: 'Standard',
  TEMPO_LANGSAM: 'langsam',
  TEMPO_NORMAL: 'normal',
  TEMPO_SCHNELL: 'schnell',
  // The one sentence the five „Tempo" blocks add to their robot_api tooltip
  // (blocks/apiDocs.js::apiTooltip).
  TEMPO_TOOLTIP: 'Tempo „Standard“ übernimmt die Geschwindigkeit aus der Leiste oben.',

  // Named-object grasping (AprilTag). Custom-init blocks use a prefix label +
  // a runtime-populated dropdown (no %1), so these are prefixes, not templates.
  GRASP_OBJECT_PREFIX: 'Greife',
  SEE_OBJECT_PREFIX: 'sehe ich',
  COUNT_OBJECT_PREFIX: 'Anzahl',
  OBJECT_TYPE_LOADING: '(lädt …)',
  OBJECT_TYPE_EMPTY: '(kein Objekt)',
  // P2 loop + event blocks (custom-init, prefix/suffix fragments around the
  // OBJECT_TYPE dropdown).
  WHILE_VISIBLE_PREFIX: 'Solange',
  WHILE_VISIBLE_SUFFIX: 'sichtbar',
  // #6 student repetition cap on the loop block (0 = unbegrenzt).
  WHILE_VISIBLE_MAX_PREFIX: 'höchstens',
  WHILE_VISIBLE_MAX_SUFFIX: 'Mal',
  WAIT_UNTIL_OBJECT_SEEN_PREFIX: 'warte bis',
  WAIT_UNTIL_OBJECT_SEEN_MID: 'sichtbar, max',
  WAIT_UNTIL_OBJECT_SEEN_SUFFIX: 's',
  // „warte bis Greifer hält (max N s)" — Boolean value block, no dropdown.
  WAIT_UNTIL_HELD_PREFIX: 'warte bis Greifer hält, max',
  WAIT_UNTIL_HELD_SUFFIX: 's',
  WHEN_OBJECT_SEEN_PREFIX: 'wenn',
  WHEN_OBJECT_SEEN_SUFFIX: 'erkannt',
  // Grasp split (Phase 1) — perception blocks producing/consuming a Greifziel.
  // FIND_OBJECT_PREFIX is a prefix label (runtime-populated dropdown, no %1).
  FIND_OBJECT_PREFIX: 'finde',
  OBJECT_POSITION: 'Position von %1',
  GRASP_HELD: 'Greifer hält etwas?',
  MARK_DONE: 'merke %1 als erledigt',

  // Control (Phase-2 quick-win blocks, Logik category)
  FOREVER: 'wiederhole fortlaufend',
  WAIT_UNTIL: 'warte bis %1',
  // Editor-side warning on „wiederhole fortlaufend": the block carries a
  // nextStatement connector, so a student can snap blocks underneath it — where
  // they are silent dead code, because the only exit from the loop is Stopp.
  // The interpreter logs the same fact at RUN time (_exec_forever); this is the
  // half that says so while the program is still being written.
  FOREVER_DEAD_CODE_WARNING:
    // Impersonal, like the rest of this surface — not „Zieh sie".
    'Blöcke unter diesem Block laufen nie. Bitte nach oben oder in die Schleife ziehen.',
  // „sonst" toggle on the Blockly controls_if block (see control.js).
  IF_ELSE_ADD: 'sonst',

  // Destinations
  DESTINATION_PIN: 'setze %1 = Pin (Klick auf Szenenkamera)',
  DESTINATION_CURRENT: 'setze %1 = aktuelle Position',
  // The value reference names its kind: %1 = „Ziel" or „Position" (a
  // non-serializable label, blocks/destinations.js), %2 = the name.
  DESTINATION_REF: '%1 %2',
  DESTINATION_REF_ZIEL: 'Ziel',
  DESTINATION_REF_POSE: 'Position',

  // Output
  LOG: 'melde %1',
  PLAY_SOUND: 'Ton spielen',
  SPEAK_DE: 'sage %1',
  PLAY_TONE: 'spiele Ton %1 Hz für %2 s',
  // On-screen message (toast). %1 = text, %2 = severity dropdown, %3 = seconds.
  TOAST: 'zeige Meldung %1 (%2) für %3 s',
  TOAST_LEVEL_INFO: 'Info',
  TOAST_LEVEL_SUCCESS: 'Erfolg',
  TOAST_LEVEL_WARNING: 'Warnung',
  TOAST_LEVEL_ERROR: 'Fehler',

  // Events
  BROADCAST: 'sende Ereignis %1',
  WHEN_BROADCAST: 'wenn Ereignis %1 empfangen',

  // Counters (Zähler) — a named per-run integer counter.
  COUNTER_RESET: 'setze Zähler %1 auf 0',
  COUNTER_ADD: 'erhöhe Zähler %1 um 1',
  COUNTER_GET: 'Zähler %1',
  WHEN_COUNTER_GT: 'wenn Zähler %1 größer als %2',

  // Sensor history
  AVERAGE_LAST_N: 'Mittelwert der letzten %1 Werte von %2',

  // Toolbar / autosave
  TOOLBAR_UNDO: 'Rückgängig',
  TOOLBAR_REDO: 'Wiederholen',
  TOOLBAR_ZOOM_FIT: 'Ansicht anpassen',
  TOOLBAR_SAVE: 'Speichern',
  TOOLBAR_EXPORT: 'Exportieren',
  TOOLBAR_IMPORT: 'Importieren',
  // loadProgram.js: what is wrong with a chosen file (%1 its name, %2 the block type nobody here knows).
  IMPORT_NO_BLOCKS:
    'In „%1“ sind keine Blöcke. Importieren kannst du eine Datei mit Blöcken, die mit „Exportieren“ gespeichert wurde.',
  IMPORT_UNKNOWN_BLOCK:
    '„%1“ wurde nicht geöffnet: Diese EduBotics-Version kennt den Block „%2“ nicht. Kommt die Datei aus einer neueren '
    + 'Version, bitte EduBotics auf diesem PC aktualisieren.',
  IMPORT_DAMAGED: '„%1“ ist beschädigt und wurde nicht geöffnet.',
  IMPORT_UNREADABLE: 'Die Datei konnte nicht gelesen werden.',
  IMPORT_DONE: 'Programm importiert.',
  // Asked by every way that replaces the open program (WorkshopPage::mayReplaceProgram).
  UNSAVED_REPLACE_CONFIRM:
    'Dein Programm hat Änderungen, die nicht gespeichert sind. Sie gehen dabei verloren. Trotzdem weitermachen?',
  TOOLBAR_PDF_EXPORT: 'Als PDF exportieren',
  TOOLBAR_THEME: 'Farbschema',
  TOOLBAR_SETTINGS: 'Einstellungen',
  AUTOSAVE_QUOTA_FULL:
    'Browser-Speicher voll. Bitte einige gespeicherte Workflows löschen oder Cache leeren.',
  AUTOSAVE_TOO_BIG:
    'Dieser Workflow ist zu groß zum Speichern (Limit 256 KB). Bitte einige Blöcke entfernen.',
  // A draft came back whose program was deleted meanwhile (WorkshopPage).
  DRAFT_ROW_GONE:
    'Dein gespeichertes Programm gibt es nicht mehr. Deine Arbeit ist als neues Programm wieder da – bitte speichern.',
  // A save whose program is gone or another student's, or was saved since this
  // PC's draft, by whom nobody knows (WorkshopPage::runSave): the work gets a
  // row of its own.
  SAVE_ROW_GONE:
    'In dieses Programm kannst du nicht speichern: Es wurde gelöscht oder gehört jemand anderem. '
    + 'Deine Arbeit ist jetzt als neues Programm gespeichert.',
  SAVE_ROW_NEWER:
    'Dieses Programm wurde inzwischen noch einmal gespeichert, vielleicht an einem anderen PC. Beide Stände bleiben: '
    + 'Deine Arbeit ist jetzt als neues Programm gespeichert.',
  AUTOSAVE_RESTORED: 'Letzte Sitzung wiederhergestellt.',

  // Themes
  THEME_STANDARD: 'Standard',
  THEME_TRITANOPIA: 'Tritanopie-freundlich',
  THEME_DEUTERANOPIA: 'Deuteranopie-freundlich',
  THEME_HIGHCONTRAST: 'Hoher Kontrast',

  // Validators
  VALIDATOR_OUT_OF_RANGE: 'Wert außerhalb des erlaubten Bereichs.',
  VALIDATOR_NEGATIVE_NOT_ALLOWED: 'Negative Werte sind nicht erlaubt.',

  // Run controls (debugger)
  RUN_START: 'Start',
  RUN_PAUSE: 'Pause',
  RUN_STEP: 'Schritt',
  RUN_CONTINUE: 'Weiter',
  RUN_STOP: 'Stopp',
  RUN_READY: 'Bereit',
  RUN_PAUSED: 'Pausiert',
  RUN_RUNNING: 'Läuft',
  RUN_ERROR: 'Fehler',

  // Phase-2 Tempo — global run-bar speed control (langsam ×0.5 / normal ×1 /
  // schnell ×2). Applied to the WHOLE program at the next Start.
  RUN_TEMPO_LABEL: 'Tempo',
  RUN_TEMPO_SLOW: 'langsam',
  RUN_TEMPO_NORMAL: 'normal',
  RUN_TEMPO_FAST: 'schnell',

  // Roboter Studio right dock (Werkzeug-Dock) — the tabbed, collapsible panel
  // that replaced the tall stacked right column. Up to two panels open at once.
  DOCK_TAB_CAMERA: 'Kamera',
  DOCK_TAB_CONTROL: 'Steuern',
  DOCK_TAB_3D: '3D-Ansicht',
  DOCK_TAB_TUTORIAL: 'Lernpfad',
  // N1 (owner decision Q5): a Lernpfad needs the calibrated real rig. The
  // simulator's „Test im Simulator." notice says so (SimScene's noticeEl).
  TUTORIAL_REAL_ONLY: 'Lernpfade gibt es nur am echten Roboter.',
  DOCK_TAB_DEBUG: 'Debug',
  DOCK_COLLAPSE: 'Werkzeuge einklappen',
  DOCK_EXPAND: 'Werkzeuge ausklappen',
  DOCK_CLOSE_PANEL: 'Panel schließen',
  DOCK_CLOSE_BUSY: 'Erst beenden, dann schließen.',
  DOCK_OPEN_WORKFLOW: 'Öffnen',
  DOCK_LOG_LABEL: 'Protokoll',
  DOCK_CODE_LABEL: 'Code',

  // Debug panel
  DEBUG_TAB_SENSORS: 'Sensoren',
  DEBUG_TAB_VARIABLES: 'Variablen',
  DEBUG_TAB_BREAKPOINTS: 'Haltepunkte',
  DEBUG_NO_VARIABLES: 'Noch keine Variablen.',
  // The Debug-Panel's „Variablen" tab holds TWO labelled sections: the
  // Blockly variables and the „Zähler" blocks' own store. Separate
  // headings because they are separate stores — a student may have a
  // variable AND a counter both called „Punkte".
  DEBUG_SECTION_VARIABLES: 'Variablen',
  DEBUG_SECTION_COUNTERS: 'Zähler',
  DEBUG_NO_COUNTERS: 'Noch keine Zähler.',
  DEBUG_NO_BREAKPOINTS: 'Noch keine Haltepunkte gesetzt.',
  DEBUG_BP_TOGGLE_HINT:
    'Alt+Klick auf einen Block, um einen Haltepunkt zu setzen.',
  DEBUG_FOLLOWER_JOINTS: 'Folge-Gelenke (rad)',
  DEBUG_GRIPPER_OPENING: 'Greifer geöffnet (rad)',
  DEBUG_VISIBLE_MARKERS: 'Sichtbare Marker',

  // Workflow versions
  VERSION_HISTORY: 'Verlauf',
  VERSION_LOAD: 'laden',
  VERSION_NONE: 'Noch keine ältere Version vorhanden.',

  // Skillmaps / tutorials
  SKILLMAP_TITLE: 'Lernpfad',
  TUTORIAL_NEXT: 'Nächster Schritt',
  TUTORIAL_PREV: 'Vorheriger Schritt',
  TUTORIAL_RESTRICT_TOOLBOX: 'Werkzeugkasten passend zum Schritt',
  TUTORIAL_DONE: 'Lernpfad abgeschlossen',

  // Gallery
  GALLERY_TITLE: 'Galerie',
  GALLERY_BY: 'von',
  GALLERY_CLONE: 'Klonen',
  GALLERY_EMPTY: 'Noch keine Workflows in der Galerie.',

  // Sammlung — Ziele and Positionen held in the workflow document
  // (sammlung/destinationStore.js). `%1` is filled by formatDe below.
  ERR_NAME_TAKEN: 'Der Name „%1" ist schon vergeben.',
  ERR_STORE_FULL: 'In diesem Workflow gibt es schon 64 Ziele und Positionen.',
  ERR_COORDINATES: 'Diese Stelle hat keine gültigen Koordinaten.',
  // rename/remove of an entry that is already gone (an undo in between).
  ERR_DESTINATION_MISSING: 'Diesen Eintrag gibt es nicht mehr.',

  // Camera click → Ziel (CameraFeedOverlay + WorkshopPage). No prompt: the
  // point gets an automatic name and an inline rename field at the click.
  CAMERA_ZIEL_CREATED: 'Ziel „%1" gesetzt.',
  CAMERA_PIN_WRITTEN: 'Koordinaten in Block „%1" geschrieben.',
  CAMERA_RENAME_ARIA: 'Ziel umbenennen',
  CAMERA_RENAME_TITLE: 'Enter speichert den Namen, Esc behält ihn.',
  TEACH_AUTO_NAME_ZIEL: 'Ziel %1',

  // Simulator previews (utils/simPreview.js::previewMessageDe). The server's
  // lead-in refusal advises lifting the arm — impossible in a simulator.
  PREVIEW_LEAD_IN_BELOW_TABLE:
    'Die Bewegung beginnt unter dem Tisch des Simulators — im Simulator kann sie nicht abgespielt werden.',
  // Card ▶ aria-label (sammlung/AssetCardInflater.js) and the drawer's preview
  // section heading / Ziel button (sammlung/DrawerRecording.jsx, DrawerPlace.jsx).
  PREVIEW_START: 'Im Simulator ansehen',
  // hooks/useSimPreview.js + RunControls.jsx (the preview in flight).
  PREVIEW_PLAY: 'Abspielen',
  PREVIEW_RUNNING: 'Vorschau läuft: %1',
  PREVIEW_DONE: 'Vorschau beendet.',
  PREVIEW_BANNER:
    'Vorschau spielt „%1" auf dem virtuellen Roboter ab. Dein Programm und deine Szene bleiben unverändert.',
  PREVIEW_LOG_RECORDING: '— Vorschau: Bewegung „%1" —',
  PREVIEW_LOG_PLACE: '— Vorschau: Ziel „%1" —',
  PREVIEW_LOG_POSE: '— Vorschau: Position „%1" —',
  PREVIEW_TOO_BIG: 'Diese Bewegung ist zu groß für eine Vorschau.',
  PREVIEW_FAILED: 'Vorschau fehlgeschlagen: %1',
  // utils/simPreview.js::PREVIEW_BLOCK_TITLES_DE — why ▶ is refused client-side.
  PREVIEW_BLOCK_OFFLINE: 'Keine Verbindung zum Roboter-Dienst.',
  PREVIEW_BLOCK_RUNNING: 'Ein Programm läuft gerade – erst auf „Stopp" drücken.',
  // Every action that replaces the open document (a gallery pick, „Öffnen",
  // „Neu", a version restore, an opening clone) while a program runs or
  // stands at a breakpoint (review round 2, owner decision R2-O3).
  STOP_PROGRAM_FIRST: 'Stoppe zuerst dein Programm.',
  // While a version restore is on its way (review round 3, nb2): no run and
  // no preview starts — the restore would land under a running program.
  VERSION_RESTORE_IN_FLIGHT: 'Eine frühere Version wird gerade wiederhergestellt – bitte kurz warten.',
  // While the program the student opened is still being fetched (review
  // round 4, mc10): the old program's files and Ziele must not run under the
  // new program's id.
  DOCUMENT_LOADING: 'Das Programm wird noch geladen – bitte kurz warten.',
  // From „Start" until the run is marked running (review round 5, MD5): the
  // start still awaits the breakpoints and the recordings, and a switch then
  // started the old program's run while the new one was shown.
  PROGRAM_STARTING: 'Das Programm startet gerade – bitte kurz warten.',
  // While a save is on its way (review round 5): a version restore landing
  // under it would part the cloud row from the editor.
  SAVE_IN_FLIGHT: 'Das Programm wird gerade gespeichert – bitte kurz warten.',
  // A start whose program was replaced while it waited (review round 5, MD5).
  PROGRAM_CHANGED_BEFORE_START: 'Inzwischen ist ein anderes Programm geöffnet – bitte noch einmal starten.',
  PREVIEW_BLOCK_TEACH: 'Erst Vormachen beenden.',
  PREVIEW_BLOCK_HANDGUIDE: 'Der Arm ist freigeschaltet – bitte zuerst festsetzen.',
  PREVIEW_BLOCK_TUTORIAL: 'Während eines Lernpfads kann der Simulator nicht geöffnet werden.',
  PREVIEW_BLOCK_LEADER:
    'Solange der Leader-Arm eingeschaltet ist, gibt es keine Vorschau. Bitte zuerst oben „Leader abschalten".',
  // Before the control bridge has answered once (useRsBridgeStatus `probed`):
  // also the disabled ▶'s title on a card and in the drawer.
  PREVIEW_BLOCK_LEADER_PENDING: 'Roboterstatus wird geprüft …',
  PREVIEW_BLOCK_LEADER_UNKNOWN:
    'Gerade ist nicht klar, ob der Leader-Arm eingeschaltet ist – die Steuerung antwortet nicht. Bitte gleich noch einmal versuchen.',
  PREVIEW_BLOCK_OTHER_ROBOT:
    'Diese Bewegung wurde mit einem anderen Robotertyp aufgenommen und kann hier nicht abgespielt werden.',
  PREVIEW_BLOCK_UNSAVED: 'Bitte zuerst den Workflow speichern.',

  // Simulator „Ziel setzen" mode (SimScene.jsx) + the twin marker labels
  // (sammlung/markers.js). A real-rig pin marker says its height is approximate:
  // a pin re-asks the measured table plane on every run.
  SIM_MODE_ZIEL: 'Ziel setzen',
  SIM_ZIEL_HINT: 'Tippe auf den Tisch — dort entsteht ein Ziel.',
  SIM_ZIEL_CREATED: 'Ziel „%1" auf den Sim-Tisch gesetzt.',
  MARKER_PIN_REAL_SUFFIX: '(z ≈)',

  // Sammlung toolbox groups (blocks/toolbox.js + sammlung/toolboxCategories.js).
  CATEGORY_AUFNAHMEN: 'Bewegungen',
  CATEGORY_POSITIONEN: 'Positionen',
  // Also the window titles of the three focused Vormachen windows
  // (teach/teachGates.js::TEACH_KIND_LABEL_DE); the kind icon is drawn beside
  // them, never inside the text.
  FLY_TEACH_RECORDING: 'Bewegung vormachen',
  FLY_TEACH_POSE: 'Position vormachen',
  FLY_TEACH_ZIEL: 'Ziel vormachen',
  FLY_MANAGE: 'Alle verwalten …',
  FLY_PIN_CAMERA: 'Ziel in der Kamera setzen',
  FLY_PIN_SIM: 'Ziel auf den Sim-Tisch setzen',
  FLY_PIN_CAMERA_HINT: 'Klicke ins Kamerabild, um ein Ziel zu setzen.',
  FLY_SECTION_MISSING: 'Fehlt im Programm',
  FLY_SECTION_PROGRAM: 'Im Programm gesetzt',
  FLY_SECTION_YOURS: 'Deine Ziele',
  FLY_RECORDINGS_COUNT: '%1 von 16',
  FLY_RECORDINGS_LOADING: 'Bewegungen werden geladen …',
  FLY_RECORDINGS_ERROR: 'Bewegungen konnten nicht geladen werden.',
  FLY_RECORDINGS_EMPTY: 'Noch keine Bewegungen.',
  FLY_RECORDINGS_TEACHER: 'Bewegungen gehören zu einem Schüler-Workflow.',
  FLY_PLACES_EMPTY: 'Noch keine Ziele in deiner Sammlung.',
  FLY_POSES_EMPTY: 'Noch keine Positionen.',
  FLY_COUNT_VARIABLEN_ONE: '1 Variable',
  FLY_COUNT_VARIABLEN: '%1 Variablen',
  FLY_COUNT_ZIELE_ONE: '1 Ziel',
  FLY_COUNT_ZIELE: '%1 Ziele',
  FLY_COUNT_POSITIONEN_ONE: '1 Position',
  FLY_COUNT_POSITIONEN: '%1 Positionen',

  // Sammlung cards: second line, chips, robot labels (sammlung/assetIndex.js,
  // sammlung/format.js).
  CARD_MANAGE: 'Verwalten',
  CARD_RECORDING_META: '%1 s · %2 Punkte',
  CARD_PLACE_META: 'x %1 · y %2 mm · %3',
  CARD_POSE_META: 'z %1 mm · %2',
  ROBOT_SHORT_OMX: 'OMX',
  ROBOT_SHORT_V1: 'V1',
  ROBOT_SHORT_RETIRED: 'früherer Arm',
  ROBOT_LABEL_OMX: 'OpenMANIPULATOR-X',
  ROBOT_LABEL_V1: 'V1',
  ROBOT_LABEL_RETIRED: 'Früherer EduBotics-Arm',
  CARD_SOURCE_CAMERA: 'Kamera',
  CARD_SOURCE_SIM: 'Sim-Tisch',
  CARD_SOURCE_TOUCH: 'am Tisch',
  CARD_SOURCE_CAPTURE: 'gemessen',
  CARD_PROGRAM_PIN_META: 'im Programm · x %1 · y %2 mm',
  CARD_VARIABLE_NO_VALUE: 'noch kein Wert',
  CARD_VARIABLE_VALUE: '%1 · vor %2 s',
  CHIP_USED: '%1× benutzt',
  CHIP_UNUSED: 'nicht benutzt',
  CHIP_VERSIONS: '%1 Versionen',
  CHIP_MISSING: 'fehlt',
  CHIP_SEARCHED_ONE_RECORDING: '1 Block sucht diese Bewegung',
  CHIP_SEARCHED_MANY_RECORDING: '%1 Blöcke suchen diese Bewegung',
  CHIP_OTHER_ROBOT: 'anderer Roboter',
  CHIP_OVERRIDDEN: 'im Programm überschrieben',
  CHIP_SIM_REFUSED: 'im Simulator abgelehnt',
  CHIP_UNREACHABLE: 'nicht erreichbar',

  // Keyed canvas warnings for names the program uses but the workflow does not
  // have (sammlung/referenceValidators.js).
  WARN_MISSING_RECORDING:
    'Eine Bewegung „%1" gibt es in diesem Workflow nicht. Mach sie vor oder wähle eine vorhandene.',
  WARN_MISSING_DESTINATION:
    '„%1" ist nicht in deiner Sammlung — lege das Ziel neu an oder wähle ein vorhandenes.',

  // Sammlung drawer (sammlung/SammlungDrawer.jsx and its detail views).
  SAMMLUNG_TITLE: 'Sammlung',
  DRAWER_CLOSE: 'Sammlung schließen',
  DRAWER_NAME: 'Name',
  DRAWER_RENAME: 'Umbenennen',
  DRAWER_SAVE_NAME: 'Speichern',
  DRAWER_CANCEL: 'Abbrechen',
  DRAWER_DURATION: 'Dauer',
  DRAWER_DURATION_VALUE: '%1 s · %2 Punkte · %3 Hz',
  DRAWER_ROBOT: 'Roboter',
  DRAWER_ROBOT_LEGACY: 'OMX (alte Bewegung)',
  DRAWER_RECORDED_AT: 'Aufgenommen',
  DRAWER_COORDS: 'Koordinaten',
  DRAWER_COORDS_VALUE: 'x %1 · y %2 · z %3 mm',
  DRAWER_SOURCE: 'Herkunft',
  // A Position's captured gripper (S3 joints); the value is TEACH_GRIPPER_OPEN/_CLOSED.
  DRAWER_STATE: 'Zustand',
  DRAWER_USED_IN: 'Benutzt in',
  DRAWER_USED_NOWHERE_RECORDING: 'Nirgends — ziehe den Block aus der Gruppe „Bewegungen" ins Programm.',
  DRAWER_USED_NOWHERE_PLACE: 'Nirgends — ziehe den Block aus der Gruppe „Ziele" ins Programm.',
  DRAWER_USED_NOWHERE_POSE: 'Nirgends — ziehe den Block aus der Gruppe „Positionen" ins Programm.',
  DRAWER_USED_NOWHERE_VARIABLE: 'Nirgends — ziehe den Block aus der Gruppe „Variablen" ins Programm.',
  DRAWER_DISABLED_SUFFIX: '(ausgeschaltet)',
  DRAWER_OLDER_VERSIONS: 'Ältere Versionen',
  DRAWER_VERSION_NOT_PLAYED: 'wird nicht abgespielt',
  DRAWER_DELETE_VERSION: 'Löschen',
  DRAWER_DELETE_RECORDING: 'Bewegung löschen',
  DRAWER_DELETE_PLACE: 'Ziel löschen',
  DRAWER_DELETE_POSE: 'Position löschen',
  DRAWER_DELETE_VARIABLE: 'Variable löschen',
  DRAWER_EMPTY_TAB: 'Hier ist noch nichts.',
  // An empty tab explains itself (SammlungDrawer.jsx); its „Neu" buttons follow.
  DRAWER_EMPTY_AUFNAHMEN:
    'Noch keine Bewegungen. Mach dem Roboter eine Bewegung vor – sie erscheint dann hier und als Block „spiele Bewegung“.',
  DRAWER_EMPTY_ZIELE: 'Noch keine Ziele. Ein Ziel ist ein Punkt auf dem Tisch, zu dem der Roboter fährt.',
  DRAWER_EMPTY_POSITIONEN: 'Noch keine Positionen. Eine Position merkt sich die ganze Armstellung – auch in der Luft.',
  DRAWER_EMPTY_VARIABLEN: 'Noch keine Variablen. Sie erscheinen hier, sobald dein Programm eine anlegt.',
  // A Ziel/Position's detail while the 3D view is not on screen (DrawerPlace.jsx).
  DRAWER_SHOW_3D: 'In 3D zeigen',
  DRAWER_LAST_VALUE: 'Letzter Wert',
  DRAWER_LAST_VALUES: 'Zuletzt',
  DRAWER_NO_VALUE: 'Noch kein Wert — starte das Programm.',
  DRAWER_SHOW_POINT: 'Im Simulator zeigen',
  CONFIRM_DELETE_USED:
    '„%1" wird in %2 Blöcken benutzt. Trotzdem löschen? Die Blöcke bleiben stehen und zeigen danach eine Warnung.',
  CONFIRM_DELETE_USED_ONE:
    '„%1" wird in 1 Block benutzt. Trotzdem löschen? Der Block bleibt stehen und zeigt danach eine Warnung.',
  CONFIRM_DELETE_VERSION: 'Diese ältere Version löschen? Das lässt sich nicht rückgängig machen.',
  CONFIRM_REPLACE_RECORDING: 'Eine Bewegung „%1" gibt es schon. Ersetzen?',
  CONFIRM_YES_DELETE: 'Löschen',
  CONFIRM_YES_REPLACE: 'Ersetzen',
  UNDO: 'Rückgängig',
  TOAST_DELETED: '„%1" gelöscht.',
  TOAST_RENAMED: '„%1" heißt jetzt „%2".',
  ERR_RENAME_FAILED: 'Umbenennen fehlgeschlagen: %1',
  ERR_RENAME_SPLIT:
    'Achtung: Die Bewegung heißt jetzt „%1", der Workflow ist aber noch nicht gespeichert. Bitte erneut speichern.',
  TOAST_DISMISS: 'Schließen',
  ERR_DELETE_FAILED: 'Löschen fehlgeschlagen: %1',
  ERR_REPLACED_LOST:
    'Die ersetzte Bewegung „%1" wurde dabei gelöscht und konnte nicht wiederhergestellt werden.',
  ERR_UNDO_FAILED: 'Rückgängig fehlgeschlagen: %1',
  ERR_UNDO_PARTIAL:
    'Rückgängig nur teilweise: %1 von %2 Versionen wiederhergestellt, nicht wiederhergestellt: %3 (%4).',
  UNDO_RATE_LIMIT_WAIT: 'Viele Versionen – die Wiederherstellung dauert etwa eine Minute …',
  ERR_UNDO_NEWER_VERSION: 'Rückgängig nicht möglich: Von „%1" gibt es inzwischen eine neuere Bewegung.',
  ERR_RECORDING_NAME:
    'Der Name darf nur Buchstaben, Ziffern, Leerzeichen, _ und - enthalten (höchstens 40 Zeichen).',

  // Vormachen (teach/teachGates.js + teach/useTeachSession.js).
  TEACH_BLOCK_OFFLINE: 'Keine Verbindung zum Roboter-Dienst.',
  TEACH_BLOCK_RUNNING: 'Ein Programm läuft gerade – erst auf „Stopp" drücken.',
  TEACH_BLOCK_SIM: 'Vormachen braucht den echten Roboter.',
  TEACH_BLOCK_JOG: 'Der Arm ist unter „Steuern" freigeschaltet — bitte dort zuerst festsetzen.',
  TEACH_BLOCK_GLIDE: 'Der Arm fährt gerade in die Grundstellung — bitte kurz warten.',
  TEACH_BLOCK_PREVIEW: 'Erst die Vorschau beenden.',
  // Leader mode (D8): the teleop broadcaster is spawned only by the Startseite
  // activation, so an un-activated rig would record a still follower.
  TEACH_BLOCK_NOT_ACTIVE: 'Aktiviere den Roboter auf der Startseite, bevor du ihn bewegst.',
  TEACH_NO_MOTION: 'Keine Bewegung aufgenommen — bitte den Arm während der Aufnahme bewegen.',
  TEACH_CAP_REACHED: 'Maximale Aufnahmedauer erreicht — Aufnahme wird beendet.',
  TEACH_OFFLINE: 'Keine Verbindung zum Roboter-Dienst.',
  // A server that ANSWERED but gave no reason — never „Keine Verbindung".
  TEACH_FREE_FAILED: 'Arm konnte nicht freigeschaltet werden.',
  TEACH_RECORD_START_FAILED: 'Aufnahme konnte nicht gestartet werden.',
  TEACH_PREVIEW_FAILED: 'Vorschau nicht möglich.',
  TEACH_CAPTURE_FAILED: 'Position konnte nicht gespeichert werden.',
  TEACH_CLOSE_OFFLINE:
    'Keine Verbindung zum Roboter-Dienst — Vormachen wurde geschlossen. Halte den Arm fest: Er wird spätestens nach 2 Minuten automatisch festgesetzt.',
  TEACH_RELOCK_FAILED: 'Der Arm konnte nicht festgesetzt werden. Halte ihn weiter fest und drücke F.',
  TEACH_LEADER_TURNED_ON:
    'Der Leader-Arm wurde eingeschaltet — Vormachen mit der Hand ist jetzt nicht möglich.',
  TEACH_COLLISION_DISCARDED: 'Kollision — die Aufnahme wurde verworfen.',
  TEACH_LEADER_GONE: 'Der Leader-Arm ist nicht mehr aktiv — bitte Vormachen schließen und neu öffnen.',
  // R7 (teach/teachGates.js::teachLeaderStatusNoticeDe): the leader-status bridge
  // cannot say whether the leader is on — no new teaching until it answers. The
  // bridge is the EduBotics program on Windows, the Orange Pi agent in Pi mode.
  TEACH_LEADER_STATUS_PENDING: 'Roboterstatus wird geprüft …',
  TEACH_LEADER_STATUS_UNKNOWN:
    'Leader-Status unbekannt — das EduBotics-Programm auf diesem PC antwortet nicht. Vormachen ist gesperrt, bis es wieder antwortet.',
  TEACH_LEADER_STATUS_UNKNOWN_PI:
    'Leader-Status unbekannt — der Roboter-Dienst antwortet nicht. Bitte die System-Seite prüfen. Vormachen ist gesperrt, bis er wieder antwortet.',
  TEACH_LEADER_DISCARD_OLD: 'Alte Aufnahme verwerfen',
  TEACH_ROBOT_PREVIEW_RUNNING: 'Der Arm fährt die Bewegung ab — Abstand halten.',
  TEACH_ROBOT_PREVIEW_NO_MOTION:
    'Der Arm hat noch nicht angefangen — er kann jederzeit losfahren. Mit „Stopp“ abbrechen.',
  TEACH_STATE_DONE: 'Arm ist fest — fertig vorgemacht',
  TEACH_REVIEW_ON_ROBOT_CONFIRM:
    'Die Bewegung jetzt auf dem echten Roboter abspielen? Bitte Abstand halten.',

  // Vormachen overlay + host (teach/TeachOverlay.jsx, teach/TeachHost.jsx) and
  // the page surfaces it locks.
  // The toolbar chooser (components/Workshop/MenuButton.jsx): one entry per
  // kind, each opening its own focused window.
  TOOLBAR_TEACH: 'Vormachen',
  TOOLBAR_TEACH_TITLE: 'Bewegungen, Positionen und Ziele am echten Roboter vormachen',
  TEACH_CHOOSER_MENU: 'Was möchtest du vormachen?',
  TEACH_MODE_HAND: 'Mit der Hand führen',
  TEACH_MODE_LEADER: 'Mit dem Leader-Arm führen',
  TEACH_STATE_LEADER_READY: 'Führe den Leader-Arm',
  TEACH_HINT_LEADER: 'Bewege den Leader-Arm — der Roboter macht mit. Leertaste startet die Aufnahme.',
  TEACH_HINT_LEADER_REC: 'Führe den Leader-Arm. Leertaste beendet die Aufnahme.',
  TEACH_HINT_LEADER_POSE: 'Bewege den Leader-Arm — der Roboter macht mit. P merkt die Stellung.',
  TEACH_HINT_LEADER_ZIEL:
    'Bewege den Leader-Arm — der Roboter macht mit. Tippe den Tisch leicht an und drücke Z.',
  TEACH_STATE_LOCKED: 'Arm ist fest',
  TEACH_STATE_FREE: 'Arm ist frei — halte ihn fest',
  TEACH_STATE_REC: 'Aufnahme läuft',
  TEACH_STATE_REVIEW: 'Bewegung prüfen',
  TEACH_COUNTDOWN: 'Halte den Arm fest — %1',
  TEACH_HINT_LOCKED: 'F gibt den Arm frei. Die Leertaste zählt herunter und startet die Aufnahme.',
  TEACH_HINT_FREE: 'Bring den Arm an den Start. Leertaste startet die Aufnahme.',
  TEACH_HINT_REC: 'Bewege den Arm. Drücke die Leertaste, bevor du loslässt.',
  // The Position and Ziel windows (hand mode): only their own key and F.
  TEACH_HINT_LOCKED_POSE: 'Drücke P, um diese Stellung zu merken. F gibt den Arm frei.',
  TEACH_HINT_FREE_POSE: 'Führe den Arm in die Stellung und drücke P. F setzt ihn wieder fest.',
  TEACH_HINT_LOCKED_ZIEL: 'F gibt den Arm frei. Tippe mit der Greiferspitze auf den Tisch und drücke Z.',
  TEACH_HINT_FREE_ZIEL: 'Tippe mit der Greiferspitze auf den Tisch und drücke Z. F setzt den Arm fest.',
  TEACH_HINT_DONE: 'Du kannst deine Sachen umbenennen oder als Programm einfügen.',
  TEACH_KEY_REC: 'Aufnahme',
  TEACH_KEY_STOP: 'Stopp',
  TEACH_KEY_POSE: 'Position merken',
  TEACH_KEY_ZIEL: 'Ziel hier',
  TEACH_KEY_FREE: 'Arm frei',
  TEACH_KEY_LOCK: 'Arm festsetzen',
  TEACH_REVIEW_KEEP: 'Behalten',
  TEACH_REVIEW_AGAIN: 'Nochmal',
  TEACH_REVIEW_DISCARD: 'Verwerfen',
  TEACH_REVIEW_ON_ROBOT: 'Auf dem Roboter ansehen',
  TEACH_REVIEW_ON_ROBOT_LEADER: 'Mit eingeschaltetem Leader-Arm nicht möglich.',
  TEACH_REVIEW_META: '%1 · %2 s',
  TEACH_ROBOT_PREVIEW_STOP: 'Stopp',
  TEACH_SLOTS_LOW: 'Noch %1 Plätze für Bewegungen frei.',
  TEACH_SLOTS_FULL: 'Es gibt schon 16 Bewegungen — beim Behalten wird die älteste gelöscht.',
  TEACH_DONE: 'Fertig',
  TEACH_CONTINUE: 'Weiter vormachen',
  TEACH_CLOSE: 'Schließen',
  TEACH_AUTOSAVED_WORKFLOW: 'Workflow als „Neuer Workflow" gespeichert.',
  TEACH_AUTO_NAME_RECORDING: 'Bewegung %1',
  TEACH_AUTO_NAME_POSE: 'Position %1',
  TEACH_LIST_TITLE: 'In dieser Runde',
  TEACH_LIST_EMPTY: 'Noch nichts vorgemacht.',
  TEACH_LIST_SAVING: 'wird gespeichert …',
  TEACH_LIST_SAVED: 'gespeichert',
  TEACH_LIST_FAILED: 'nicht gespeichert',
  TEACH_LIST_RETRY: 'Erneut speichern',
  TEACH_LIST_REVIEWING: 'wird geprüft …',
  TEACH_LIST_RECORDING_META: '%1 s · %2',
  TEACH_LIST_POSE_META: 'z %1 mm',
  TEACH_LIST_PLACE_META: 'x %1 · y %2 mm · %3',
  // „Greifer merken" (S3 capture joints): the captured gripper state, shown
  // only when the snapshot classifies it.
  TEACH_GRIPPER_OPEN: 'Greifer offen',
  TEACH_GRIPPER_CLOSED: 'Greifer zu',
  TEACH_RENAME_LOCKED: 'Umbenennen geht, wenn der Arm fest ist.',
  TEACH_BLOCK_UI_LOCKED: 'Während Vormachen nicht verfügbar.',
  TEACH_DRIVE_BLOCKED: 'Erst Vormachen beenden, dann fahren.',
  TEACH_SIM_ENTRY_BLOCKED:
    'Während Vormachen kann der Simulator nicht gestartet werden — bitte Vormachen zuerst beenden.',
  TEACH_JOG_HINT: 'Zum Vormachen oben „Vormachen" benutzen.',
  TEACH_JOG_HINT_FREE: 'Arm ist freigeschaltet — zum Merken oben „Vormachen" benutzen.',
  // Vormachen review clean-up, Ziel by touch, „Als Programm einfügen".
  TEACH_TRIM_START: 'Warten am Anfang entfernt',
  TEACH_TRIM_END: 'Ende sieht nach Loslassen aus — gekürzt',
  TEACH_TRIM_UNDO: 'Kürzung zurücknehmen',
  TEACH_PAUSES: 'Pausen kürzen',
  TEACH_STRIP_ARIA: 'Bewegungsverlauf — mit den Griffen den Anfang und das Ende wählen',
  TEACH_HANDLE_START: 'Anfang',
  TEACH_HANDLE_END: 'Ende',
  TEACH_ZIEL_TOO_HIGH: 'Die Greiferspitze ist %1 cm über dem Tisch. Als Position speichern?',
  TEACH_ZIEL_AS_POSE: 'Als Position speichern',
  TEACH_ZIEL_AS_PIN: 'Trotzdem als Ziel',
  TEACH_INSERT: 'Als Programm einfügen (%1 Blöcke)',
  TEACH_INSERT_ONE: 'Als Programm einfügen (1 Block)',
  TEACH_INSERT_DONE: '%1 Blöcke eingefügt.',
  TEACH_INSERT_DONE_ONE: '1 Block eingefügt.',
  // During a take (TeachOverlay): the REC pill, „mm:ss / mm:ss" to the limit
  // (teach/teachGates.js::TEACH_RECORD_MAX_S) and the progressbar's name.
  TEACH_REC_BADGE: 'REC',
  TEACH_REC_PROGRESS: '%1 / %2',
  TEACH_REC_PROGRESS_ARIA: 'Aufnahmezeit, höchstens zwei Minuten',
  // The review strip's time axis (teach/ReviewStrip.jsx).
  TEACH_AXIS_SECONDS: '%1 s',
  // In the simulator a Sammlung tab offers no Vormachen and says why
  // (sammlung/newActions.js::teachHintFor). The flyout draws it as three short
  // labels (teachHintLinesFor): one Blockly label wider than a card widens the
  // whole flyout.
  TEACH_SIM_HINT: 'Vormachen geht nur am echten Roboter – beende zuerst den Simulator.',
  TEACH_SIM_HINT_LINE1: 'Vormachen geht nur am',
  TEACH_SIM_HINT_LINE2: 'echten Roboter –',
  TEACH_SIM_HINT_LINE3: 'beende zuerst den Simulator.',
  // „Benutzt in" (sammlung/assetCommands.js::usageLabel): WHERE a block uses an
  // asset. The frame carries no quotes; a name carries its own.
  USAGE_STEP_IN: 'Schritt %1 in %2',
  USAGE_IN: 'in %1',
  USAGE_STACK_MAIN: 'Hauptprogramm',
  USAGE_STACK_PART: 'Programmteil %1',
  USAGE_STACK_FUNCTION: 'Funktion „%1“',
  USAGE_STACK_HAT: '„%1“',
  USAGE_LOOSE: 'liegt lose auf der Arbeitsfläche',
};

/**
 * Fill `%1`, `%2`, … in a DE template with the given arguments.
 *
 * A placeholder with no matching argument stays as written (`%2` with one
 * argument reads `%2`), so a missing argument is visible in the UI instead of
 * silently becoming „undefined".
 */
export function formatDe(template, ...args) {
  return String(template).replace(/%(\d)/g, (m, i) => (args[Number(i) - 1] ?? m));
}
