# EduBotics

**Lernplattform für Physical AI mit echten Roboterarmen.** Schülerinnen und Schüler
bringen einem Roboterarm durch Vormachen eine Aufgabe bei, trainieren damit ein
neuronales Netz in der Cloud und lassen den Arm die Aufgabe danach selbst ausführen.
Das alles läuft auf normalen Windows-PCs, ohne Grafikkarte und ohne Vorkenntnisse.

Installationsdateien: [edubotics-releases](https://github.com/SvenDanilBorodun/edubotics-releases)

## Was EduBotics kann

1. **Installieren:** Eine einzige `.exe` richtet eine eigene WSL2-Umgebung mit Docker ein.
   Kein Docker Desktop, keine Kommandozeile.
2. **Aufnehmen:** Den Roboterarm über einen zweiten Arm (Leader-Arm) führen. Gelenk- und
   Kameradaten werden als [LeRobot](https://github.com/huggingface/lerobot)-Datensatz gespeichert.
3. **Trainieren:** Eine ACT-Policy auf einer Cloud-GPU trainieren, abgerechnet über das
   Stundenkontingent der Lehrkraft.
4. **Ausführen:** Das trainierte Modell läuft auf einer Cloud-GPU in der EU, während der
   Arm beim Schüler auf dem Tisch bleibt.
5. **Roboter Studio:** Den Arm mit Blockly oder echtem Python bzw. Java programmieren, mit
   AprilTag-Objekterkennung und 3D-Simulation.
6. **Web-Dashboard:** Lehrkräfte verwalten Klassen, Schülerkonten, Trainingsstunden und
   Aufgabenvorlagen; Admins verwalten die Lehrkräfte.

## Kennzahlen

| | Stand 21.12.2026 |
|---|---|
| Version | 3.0.1 |
| Entwicklung | 2.068 Commits seit März 2026, 162 gemergte Pull Requests |
| Tests | 383 Testdateien im React-Frontend, 578 Python-Testdateien |
| CI | 30 Prüfjobs bei jedem Push und Pull Request |
| Datenbank | Postgres-Schema in versionierten Migrationen (aktuell Nr. 060), Row Level Security |

## Architektur

```mermaid
flowchart LR
    subgraph PC["Schüler-PC: Windows 11, ohne GPU"]
        GUI["EduBotics.exe<br/>Python, tkinter"]
        subgraph WSL["WSL2-Umgebung mit Docker"]
            WEB["physical_ai_manager<br/>React-App"]
            SRV["physical_ai_server<br/>ROS 2, PyTorch, LeRobot"]
            OM["open_manipulator<br/>ROS 2, Motortreiber"]
            RUN["code_runner<br/>Python/Java-Sandbox"]
        end
    end
    ARM["Roboterarm<br/>und Kameras"]
    API["Cloud-API<br/>FastAPI auf Railway"]
    DB[("Supabase<br/>Auth, Postgres, Realtime")]
    TRAIN["Training<br/>GPU auf RunPod"]
    INF["Cloud-Inferenz<br/>GPU auf Modal, EU"]
    STORE["Cloudflare R2<br/>und Hugging Face Hub"]
    DASH["Lehrer-Dashboard<br/>React auf Railway"]

    GUI --> WSL
    WEB --> SRV
    RUN --> SRV
    SRV --> OM
    OM <--> ARM
    WEB -- HTTPS --> API
    SRV -- HTTPS --> INF
    DASH -- HTTPS --> API
    API --> DB
    API --> TRAIN
    API --> INF
    TRAIN --> STORE
    API --> STORE
```

## Tech-Stack

| Bereich | Technik |
|---|---|
| Frontend | React 19, Vite, Redux Toolkit, Tailwind CSS, three.js (3D-Modell des Arms), Blockly, CodeMirror |
| Backend | Python, FastAPI, Supabase (Auth, Postgres, Realtime) |
| KI | LeRobot, PyTorch, ACT; Training auf RunPod, Inferenz auf Modal |
| Robotik | ROS 2 Jazzy, ros2_control, Dynamixel- und Feetech-Servos, AprilTag |
| Auslieferung | Windows-Installer (Inno Setup, PowerShell), WSL2, Docker-Images auf GHCR und Docker Hub, GitHub Actions, Railway |
| Tests | Vitest und Testing Library, unittest und pytest |

## Code-Einstiege

| Bereich | Datei | Was man dort sieht |
|---|---|---|
| Frontend | [`TeacherCreditsModal.js`](physical_ai_tools/physical_ai_manager/src/components/admin/TeacherCreditsModal.js) mit [Test](physical_ai_tools/physical_ai_manager/src/components/admin/__tests__/TeacherCreditsModal.test.jsx) | React-Komponente zur Vergabe von Trainingsstunden. Eine wiederholte Anfrage nach einem Fehler wird nicht doppelt gezählt. |
| Datenbank | [`052_credit_ledger.sql`](robotis_ai_setup/supabase/migrations/20261028120000_052_credit_ledger.sql) | Das Stundenkonto als Ledger, an das nur angehängt wird: Trigger verhindern nachträgliche Änderungen, geschrieben wird nur über `SECURITY DEFINER`-Funktionen. |
| Backend | [`hf_token.py`](robotis_ai_setup/cloud_training_api/app/routes/hf_token.py) mit [Test](robotis_ai_setup/cloud_training_api/app/tests/test_hf_token_route.py) | FastAPI-Route für den Hugging-Face-Token eines Schülers: beim Hub geprüft, mit AES-256-GCM verschlüsselt gespeichert und nie geloggt oder in Fehlermeldungen zurückgegeben. |
| CI | [`ci.yml`](.github/workflows/ci.yml) | Die 30 Prüfjobs: Tests, Linting, Secret-Scan mit gitleaks, Sicherheitsprüfung der Workflows mit zizmor. |

## Arbeitsweise

EduBotics entsteht KI-gestützt: Ich entwickle mit [Claude Code](https://claude.com/claude-code),
deshalb tragen die meisten Commits `Co-Authored-By: Claude`. Architektur, Entscheidungen und
Qualität verantworte ich selbst. Abgesichert wird das durch einen festen Ablauf:

- **Spezifikation vor dem Code:** Features, die mehrere Schichten betreffen, beginnen mit einer
  Spezifikation. Entscheidungen stehen in [`docs/decisions/`](docs/decisions/).
- **Pull Requests und CI:** Änderungen an `main` laufen über Pull Requests, und alle 30 Prüfjobs
  müssen grün sein.
- **Tests:** Änderungen kommen mit Tests, im Frontend wie im Backend.
- **Geprüfte Deploys:** Nach jedem Deploy prüft ein Health-Check, dass wirklich der neue Commit
  läuft, nicht nur, dass der Server antwortet.
- **Projektregeln:** Invarianten und Architekturentscheidungen stehen in [`CLAUDE.md`](CLAUDE.md).

## Herkunft und Lizenz

EduBotics baut auf [open_manipulator](https://github.com/ROBOTIS-GIT/open_manipulator) und
[physical_ai_tools](https://github.com/ROBOTIS-GIT/physical_ai_tools) von ROBOTIS auf
(Apache-2.0). Beide wurden als Verzeichnisse übernommen und stark erweitert.

Der eigene EduBotics-Code ist proprietär: Der Quellcode ist einsehbar, alle Rechte bleiben
vorbehalten. Details stehen in [LICENSE](LICENSE) und [NOTICE](NOTICE).

Entwickelt von Sven Danil Borodun.
