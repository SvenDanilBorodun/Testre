---
paths:
  - "robotis_ai_setup/gui/**"
  - "physical_ai_tools/physical_ai_manager/src/**"
  - "robotis_ai_setup/cloud_training_api/app/**"
  - "robotis_ai_setup/pi_agent/**"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/**"
  - "robotis_ai_setup/docker/**"
  - "robotis_ai_setup/installer/**"
  - "robotis_ai_setup/modal_inference/**"
  - "robotis_ai_setup/modal_training/**"
  - "robotis_ai_setup/runpod_training/**"
  - "tools/**"
  - ".github/scripts/german_detail_lint.py"
  - "physical_ai_tools/physical_ai_server/test/test_code_errors_de.py"
  - "physical_ai_tools/physical_ai_server/test/test_record_texts_de.py"
  - "robotis_ai_setup/tests/test_feetech_bus.py"
  - "robotis_ai_setup/tests/test_managed_training_lockstep.py"
---

# rule-1-german-ui

_Rule §1 in full: the `[TECHNIK]` exception, the `german-strings-lint` scopes. Loaded automatically when a file matching this rule's `paths:` is read, written or edited; the index is in the root `CLAUDE.md`._

## Six non-negotiable rules

### 1. German UI / English code

- **German** for everything a student/teacher/admin reads: tkinter labels, React UI, API `detail` fields, user-visible log strings, toasts. Literal `ä ö ü ß` (legacy files use `Schueler`; new code uses `Schüler`).
- **English** for everything the maintainer reads: code, comments, docstrings, internal logs, JSON keys, function names, commit messages.
- **One sanctioned exception, an invariant and not a lapse: the `[TECHNIK] ` line** (owner decision A14). A student running their own Python or Java is shown the tool's own last line: a CPython traceback line in English, a `javac` message in German since 2026-12-27 (`runner_limits.JAVAC_GERMAN_FLAGS`, last on javac's line in the image and in the native app; `supervisor.parse_javac_output` reads both languages, a JDK without the German words answers in English). The German sentence leads (`code_errors_de.sentence`); the raw line is a SEPARATE `log_message` prefixed `[TECHNIK] ` (`code_program.py::_raise_error`; every line break inside it becomes one space, `_TOOL_LINE_BREAK_RE`, the „melde" rule with `\r\n` counted once, so an exception message can never start a second Protokoll line, from an old runner too), rendered monospace by the Protokoll and repeated under the run bar's error banner (`RunControls.jsx`, `CODE_DE.ERROR_TECHNIK_LABEL`), never spliced into the sentence and never replacing it. The reason does not generalise: for Java, `javac`'s text is the only thing that says what was wrong. Do not "fix" it as a German-strings violation: `german-strings-lint` cannot see `code_errors_de.py`, and `test_code_errors_de.py` enforces that the SENTENCE stays German with no English tool fragment.
- CI guard `german-strings-lint` = a grep for transliterations on `[FEHLER]`/`[WARNUNG]`/`[STOPP]` lines + `.github/scripts/german_detail_lint.py`, an `ast.parse` walker over exactly two scopes (`SCAN_SCOPES`): cloud-API `detail=`/`error_message=` and pi_agent `message=` (the pi_agent `{"ok","message"}` JSON is student-facing). `# english-ok` is the escape hatch. The two violation classes are deliberately asymmetric: TRANSLITERATION runs on every string BEFORE the language test; ENGLISH only on strings that do not classify as German. Never nest the transliteration check inside `is_german` (a string with no umlaut and no `GERMAN_WORDS` hit classifies as neither language and would never be checked). The walker cannot see React or `tools/`; the umlaut rule binds there by review (`tests/test_feetech_bus.py` runs the lint pattern over `tools/feetech_provision.py`'s literals). Nor can it see managed training's sentences S1–S40 (`cloud_training_api/app/services/training_texts_de.py`) or the training-hour sentences (`credit_texts_de.py`, held to the same rules by `app/tests/test_credit_texts_de.py`), both passed by NAME, never as a literal `detail=`: `tests/test_managed_training_lockstep.py` pins them verbatim to the spec and applies the lint's own `TRANSLITERATIONS` and `GERMAN_CHARS`/`GERMAN_WORDS` to every constant of that module, never a naive `ae|oe|ue|ss` search („abgeschlossen" and „passen" are correct German). S1 and S2 carry no marker word, so they are the one named exception, and the test requires the marker-less set to be exactly those two.
