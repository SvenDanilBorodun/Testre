# Klassen-Kit für Roboter Studio

Material und Anleitung für die Lehrkraft, um eine Station (OMX-F oder V1) für das
Roboter-Studio-Modul vorzubereiten. Aufbauzeit: ~15 Minuten.

## Inhalt des Kits

| Komponente | Quelle | Anzahl |
|---|---|---|
| **Turm-Kit** (Kameraturm mit Turm-Kamera, Szenen-Matte, Kalibrier-Ziel, Turm-Marker) | fertig geliefert (Druckdateien: Abschnitt „Turm-Kit“ unten) | 1 |
| AprilTag-Bogen (tag36h11, **exakt die Katalog-IDs**, 24 mm) | `tools/generate_apriltags.py` → PDF (liest den festen Objekt-Katalog) | 1 |
| Aushang „Sicherheit an der Roboterstation“ (A3, Abschnitt „Sicherheit im Unterricht“ unten) | fertig geliefert, laminiert, 1 pro Station (Druckdatei `classroom_kit/sicherheit_im_unterricht.pdf`, Abschnitt „Turm-Kit“ unten); an jeder Station gut sichtbar aufhängen | 1 pro Station |
| Kamera-Tafel (A4 quer, 24 Marker, für „Kamera mit der Tafel vermessen“, beide Roboter) | `classroom_kit/kamera_tafel.pdf` selbst drucken (auch in der Kalibrierung: „Kamera-Tafel drucken (PDF)“), beliebige Druckgröße, flach auf feste Pappe kleben (empfohlen: Schaumstoff-Pappe aus der Druckerei) | 1 pro Schule |
| Katalog-Objekte (aktuell: Würfel ~30 mm, je 1 Tag oben aufgeklebt) | Bastelladen oder 3D-Druck | je Tag-ID 1 |
| Eimer/Schüsseln zum Sortieren | Klassenraum | 2–3 |

> **Wichtig:**
> - Roboter Studio läuft **nur mit dem Follower-Arm**. In der Web-Oberfläche
>   schaltest du den **Leader-Arm ab** („Leader abschalten") — der Arm-Container
>   startet kurz neu (~15–20 s), dann steuert Roboter Studio den Follower allein.
>   Zum Aufnehmen/Teleoperieren später „Leader verbinden".
> - Kalibriert wird **mit dem Turm-Kit**: Beim Öffnen von Roboter Studio prüft
>   der Roboter die Kalibrierung von selbst, den **Arm-Check** startet man einmal
>   je Robotertyp (Roboter Studio → Kalibrierung; gespeichert bleibt nur der
>   zuletzt gefahrene). Die ChArUco-Tafel, die alten Arbeits-Matten und der
>   Schritt „Tisch vermessen“ sind entfallen.
> - Es wird **nur die Szenen-Kamera** verwendet (die Turm-Kamera).
> - Objekte werden **über AprilTags erkannt** (fester Objekt-Katalog) — es gibt
>   **kein Farbprofil** mehr; farbige Würfel ohne Tag werden nicht erkannt.

## Sicherheit im Unterricht

Die Regeln unten hängen als Aushang an jeder Roboterstation:
`classroom_kit/sicherheit_im_unterricht.pdf` (eine A3-Seite, von der Druckerei
gedruckt und laminiert, mit dem Kit geliefert; erzeugt aus dem Abschnitt
„Sicherheit an der Roboterstation“ mit `python3 tools/generate_safety_page.py`).
Die Überschriften der Regeln sind auf 1,5 m lesbar, die Erklärungen an der
Station. Geht ein Aushang verloren, druckt die Schule dieselbe Datei auf A4
nach (an die Seite angepasst, auch dann lesbar). Sprich die Regeln in der ersten
Stunde mit der Klasse durch, bevor Schülerinnen und Schüler mit dem Arm
arbeiten.

### Sicherheit an der Roboterstation

Der Roboterarm bewegt sich mit Kraft: Seine Motoren können einen Finger
einklemmen. Ohne Kraft fällt er in sich zusammen.

- **Vor jedem Start den Bereich frei machen:** keine Hand, kein Gegenstand und
  kein Kabel im Bewegungsbereich des Arms.
- **Abstand, solange sich der Arm bewegen kann:** Hände und Gesicht aus dem
  Bewegungsbereich, während ein Programm in Roboter Studio läuft, eine Bewegung
  abgespielt wird, jemand den Arm unter „Steuern“ im Tippbetrieb bewegt und
  während „In der Cloud“ ein KI-Modell den Arm steuert. Nicht in den Greifer
  fassen, solange der Arm aktiviert ist.
- **Der Follower-Arm macht den Leader-Arm nach:** Nach „Roboter aktivieren“
  fährt er in die Grundstellung, dann in die Stellung des Leader-Arms und folgt
  ab dann jeder Bewegung des Leader-Arms, auch ohne Aufnahme. Nur den
  Leader-Arm in die Hand nehmen, nie den Follower-Arm.
- **Der Arm fährt auch von selbst:** beim Arm-Check durch mehrere Stellungen,
  in die Grundstellung nach „Arm festsetzen“, mit „Grundstellung erneut
  anfahren“ und nach einem Zusammenstoß mit „Follower in Grundstellung
  fahren“. Vorher die Hände wegnehmen.
- **Mit der Hand führen nur den freigegebenen Arm:** „Arm frei“ (Taste F beim
  Vormachen), „Arm freischalten“ unter „Steuern“ oder „Arm lockern“ (Hinweis
  zum Kameraturm). Freigegeben hat er keine Kraft und fällt: Ihn vorher mit
  einer Hand festhalten, keine Hand darunter.
- **Alles, was die Roboter-Umgebung stoppt oder neu startet, schaltet die
  Motoren ab: Der Arm fällt.** Das sind „Stoppen“ (im EduBotics-Fenster, auf
  dem Orange Pi unter „System“), „Umgebung starten“ und „Daten zurücksetzen“,
  solange noch ein Teil der Umgebung läuft, „Leader abschalten (Roboter
  Studio)“ und „Leader verbinden“, „Arme scannen“, „Arm scannen“,
  „Vollständig neu scannen“, „Erneut scannen“ und „Arme freigeben
  (Administrator)“, „Jetzt aktualisieren“ auf dem Orange Pi, das Schließen
  oder erneute Öffnen des EduBotics-Fensters, das Ausschalten des PCs, des
  Orange Pi oder des Netzteils und eine Umgebung, die von selbst stoppt. Den
  Arm vorher festhalten oder ablegen, keine Hand darunter.
- **Das Netzteil in Reichweite:** Das 12-V-Netzteil des Arms (oder die
  Steckdosenleiste mit Schalter, an der es hängt) steht so, dass die Lehrkraft
  und alle an der Station es jederzeit erreichen. Ausgeschaltet sind die
  Motoren sofort kraftlos.
- **Bei Verletzung oder unerwarteter Bewegung:** sofort das Netzteil
  ausschalten und die Lehrkraft holen. Sie leistet Erste Hilfe und meldet den
  Unfall; der Arm bleibt aus, bis sie die Ursache kennt.
- **Ein beschädigter Arm bleibt aus:** bei losen Schrauben, gebrochenen Teilen
  oder offenen Kabeln das Netzteil ausschalten und die Lehrkraft holen.
- **Einen eingeschalteten Arm nie allein lassen:** nach der Stunde „Stoppen“ und
  das Netzteil ausschalten.
- **Lange Haare zusammenbinden:** Schals, Bänder und weite Ärmel vom Arm
  fernhalten.
- **Eine erwachsene Person an jeder Station:** bei den ersten Durchläufen, bis
  die Klasse die Regeln sicher beherrscht.

### Einen Datensatz nachträglich privat machen

Aufnahmen werden standardmäßig öffentlich auf Hugging Face hochgeladen (die
Sichtbarkeit lässt sich vor dem Start unter „Erweitert“ ändern). Einen schon
hochgeladenen Datensatz macht die Schülerin oder der Schüler so privat: auf
huggingface.co anmelden, den Datensatz öffnen und in seinen „Settings“ die
Sichtbarkeit auf privat stellen. Ein privater Datensatz kann in EduBotics noch
nicht trainiert werden.

## Aufbau

### 1. Turm-Kit aufbauen und kalibrieren

Die ausführliche Anleitung mit Reihenfolge, USB-Anschlüssen und Fehlerbehebung
steht in [`docs/TURM-KIT-AUFBAU.md`](../docs/TURM-KIT-AUFBAU.md). Kurz:

- **Erst das Update, dann der Umbau:** Bis der Roboter Version 2.41.14 (oder
  neuer) hat, bleibt die alte Szenen-Kamera montiert; eine ältere Version lehnt
  die versetzten Marker der neuen Grundplatte ab.
- Roboter, Kameraturm und Szenen-Matte aufbauen (die alte Szenen-Kamera samt Fuß
  abbauen; die Grundplatte des Kits kommt mit dem fertig montierten Turm; den
  Roboter mit seinem Sockel – beim V1 Sockel B; der OMX braucht den neuen
  OMX-Sockel, wie der Arm darauf kommt, sagt EduBotics – gerade auf die vier
  Stifte setzen und die vier Schrauben M5 × 16 nur handfest anziehen, nie
  fester): die Matte bis zum Anschlag an die Grundplatte schieben, glatt
  auflegen und die Ecken mit den vier Klebepunkten fixieren. Die Turm-Kamera an
  einen eigenen USB-Anschluss, nie gemeinsam mit der Greifer-Kamera an einen
  Hub.
- In der Einrichtung die Turm-Kamera als Szenen-Kamera auswählen und
  **„Turm-Kamera (Turm-Kit)“** ankreuzen (am Orange Pi im System-Fenster).
- **Nur OMX:** „Roboter aktivieren“ und „Grundstellung erneut anfahren“ prüfen
  den Kameraturm nicht. Den Arm (mit Leader-Arm beide) schon vor „Umgebung
  starten“ nach vorne über die Matte legen und diese Knöpfe erst dann drücken;
  den Leader-Arm auch beim Führen nie nach hinten zur Kamera drehen.
- Roboter Studio öffnen: Die Kalibrierung wird von selbst geprüft. Bei „OMX –
  Voll“ dort zuerst „Leader abschalten (Roboter Studio)“ drücken (den
  Follower-Arm festhalten, er wird kurz weich), sonst startet der Arm-Check
  nicht. Beim ersten Mal **„Arm in die Grundstellung fahren“**, erst dann das
  Kalibrier-Ziel auf den Greifer klipsen, den Tisch frei räumen, 30 cm hinter dem
  Roboter frei lassen, Abstand halten und **„Arm-Check starten“** — der Arm
  fährt seine Posen selbst an. Danach das Kalibrier-Ziel abnehmen und bestätigen.
- Wurde die Kamera verdreht, verlangt diese Prüfung einen neuen Arm-Check.
- Jeder Robotertyp („OMX – Voll“ und „OMX – Roboter Studio (nur Follower)“
  zählen getrennt) braucht seinen eigenen Arm-Check.
- Notlösung, wenn der Arm-Check gerade nicht geht: **„Ohne Arm-Check fortfahren …“**.
  Der Arm bewegt sich nicht; nur die Kamera wird eingemessen (vorher „Kamera mit
  der Tafel vermessen“: die Kamera-Tafel nacheinander auf die Plätze legen oder
  stellen, die der leuchtende Rahmen im Bild zeigt, die Fotos macht der Roboter
  selbst; auf beiden Seiten des Roboters je 50 cm Tisch frei lassen). Greifen geht dann meist bis 1 cm, im ungünstigen Fall bis etwa
  2 cm daneben, und der Abstand zum Kameraturm ist weniger gut abgesichert. Den
  Arm-Check bald nachholen (`docs/TURM-KIT-AUFBAU.md`, „Ohne Arm-Check fortfahren“).
- Die Ecke der Greifzone neben dem Kameraturm ist auf der Matte ausgespart:
  dort keine Objekte hinlegen.
- **Nach dem Umbau neue Datensätze aufnehmen und neu trainieren** (nur
  „OMX – Voll“): Die Turm-Kamera filmt aus einem anderen Blickwinkel, ein
  Datensatz der alten Kamera lässt sich mit ihr nicht fortsetzen, und wie gut
  Modelle mit diesem Blickwinkel lernen, ist noch nicht belegt.

### 2. AprilTags drucken und aufkleben

```bash
cd Testre
python tools/generate_apriltags.py --out classroom_kit/apriltags.pdf
```

Der Bogen enthält **genau die Tag-IDs des festen Objekt-Katalogs** in der
richtigen Größe (Standard **24 mm**; per `EDUBOTICS_TAG_SIZE_M` änderbar —
Bogen und Rig-Einstellung müssen übereinstimmen). Mit „Tatsächliche Größe"
drucken und **nachmessen**.

Die Tag-IDs **400 bis 586** gehören der Kalibrierung (Matten, Turm-Marker,
Kalibrier-Ziele); `generate_apriltags.py` verweigert sie in jedem Modus, auch mit
`--allow-reserved`. Ihre Druckvorlagen stehen im Abschnitt „Turm-Kit:
Druckdateien“ unten.

- Beim Ausschneiden den **weißen Rand um das schwarze Quadrat stehen lassen**
  (die Erkennung braucht ihn).
- Jeden Tag **flach auf die OBERSEITE** des passenden Objekts kleben (nicht
  seitlich, nicht gewölbt).
- Bei nicht-runden/nicht-würfelförmigen Objekten: den Tag auf **jeder Kopie
  gleich ausgerichtet** aufkleben — der Greifer richtet sich nach dem Tag aus.

### 3. Beleuchtung

Kalibrierung und Marker-Erkennung sind beleuchtungsempfindlich:

- **Diffuses Licht**, KEIN direktes Sonnen-/Spotlicht (Reflexionen auf der
  Matte oder den Tags stören die Erkennung).

### 4. Erst-Test mit der Lehrkraft

Bevor die Klasse startet:

1. „Umgebung starten“ klicken, dann den Tab **„Roboter Studio“** öffnen.
2. Nur bei „OMX – Voll“: **„Leader abschalten (Roboter Studio)“** klicken — der
   Arm-Container startet kurz neu; den Follower-Arm dabei festhalten, nach vorne
   über die Matte gerichtet.
3. Die Kalibrierung prüfen: Roboter Studio meldet „Kalibrierung in Ordnung.“ —
   sonst den Arm-Check starten (Schritt 1).
4. **Greifzone prüfen:** ein Katalog-Objekt an den Innen- und Außenrand der
   markierten Greifzone legen und greifen lassen. Einen bekannten Punkt pinnen
   und mit dem Maßband prüfen, dass der Arm wirklich dorthin fährt (sonst den
   Arm-Check wiederholen).
5. Mini-Workflow `Greife Würfel → lege ab bei A` testen — dabei einmal den
   Würfel **gedreht** hinlegen und prüfen, dass der Greifer die Drehung
   mitmacht.

Wenn etwas hakt, vor der Stunde lösen — nicht während 24 Schülerinnen zuschauen.

## Bei Problemen

- **„… nicht erreichbar / zu nah / zu weit"**: Objekt außerhalb der Greifzone.
  In die markierte Greifzone der Matte legen.
- **Objekte werden an der falschen Stelle gegriffen**: meist wurde die Kamera
  oder der Turm bewegt. Den Arm-Check wiederholen.
- **Objekte werden nicht erkannt**: Tag verdeckt/spiegelnd, weißer Rand beim
  Ausschneiden entfernt, oder falsche Tag-ID (der Bogen muss die Katalog-IDs
  enthalten — Bogen mit `tools/generate_apriltags.py` neu drucken).
- **„Ausrichtung konnte nicht bestimmt werden"**: Tag nicht flach auf der
  Oberseite, gewölbt, oder die gedruckte Tag-Größe passt nicht zur
  Rig-Einstellung (`EDUBOTICS_TAG_SIZE_M`) — Tag neu drucken/aufkleben.

Issues über das EduBotics-Repository melden.

## Turm-Kit: Druckdateien und Bestelltext (für die Kit-Herstellung)

Die Turm-Kits werden mit fertig gedruckten Matten und Etiketten ausgeliefert;
Schulen drucken davon nichts selbst, und ein gekachelter Druck auf
Büro-Druckern ist kein vorgesehener Weg. Alle Maße kommen aus dem
Fixture-Vertrag (`physical_ai_server/workflow/scene_fixture.py`); die Dateien
liegen in `classroom_kit/`:

| Datei | Inhalt | erzeugt mit |
|---|---|---|
| `scene_mat_v1.pdf` | Szenen-Matte V1, Seite = Blatt 470 × 830 mm | `python3 tools/generate_scene_mat.py --arm v1` |
| `scene_mat_omx.pdf` | Szenen-Matte OMX, Seite = Blatt 380 × 660 mm | `python3 tools/generate_scene_mat.py --arm omx` |
| `calibration_target_v1.pdf` | Etikett des Kalibrier-Ziels V1 (80 × 80 mm, Tags 500–508), A4 | `python3 tools/generate_calibration_target.py --arm v1` |
| `calibration_target_omx.pdf` | Etikett des Kalibrier-Ziels OMX (80 × 80 mm, Tags 520–528), A4 | `python3 tools/generate_calibration_target.py --arm omx` |
| `fixture_tags.pdf` | Turm-Marker 480 und 481 (je 35 × 35 mm, Maß der 35,00-mm-Taschen in der Grundplatte), A4 | `python3 tools/generate_calibration_target.py --fixture-tags` |
| `sicherheit_im_unterricht.pdf` | Aushang „Sicherheit an der Roboterstation“, A3 hoch, Schriften eingebettet | `python3 tools/generate_safety_page.py` |

Jedes Blatt außer dem Aushang nennt die Kit-Kennung `tower_v1` und die ersten
8 Zeichen der Prüfsumme des Vertrags. Ändert sich der Vertrag (zum Beispiel,
wenn der gemessene OMX-Fingerspitzen-Versatz eingetragen wird), diese fünf
Dateien neu erzeugen; den Aushang, wenn sich die Regeln ändern. **Ab Version
2.41.14** (Turm auf der echten Linse: die Marker 480/481 an ihren neuen Plätzen,
die echte Linse, der größere Bildausschnitt, die näheren Marker 404–406 der
V1-Matte) gelten nur noch Blätter mit der Prüfsumme von 2.41.14; ältere Blätter
nicht mehr verwenden. Die Druckerei bekommt die Dateien erst mit der
freigegebenen Version (die Prüfsumme auf Papier ist dann endgültig).

Nicht für die Druckerei: die **Kamera-Tafel** `kamera_tafel.pdf` (A4 quer,
6 × 4 Marker 540–563 zu 30 mm, eine Tafel für beide Arme; erzeugt mit
`python3 tools/generate_kamera_tafel.py`; dieselbe Datei liefert die
Kalibrierung unter „Kamera-Tafel drucken (PDF)“ aus). Die Schule druckt sie
selbst auf jedem Drucker und in jeder Größe – die Vermessung misst den Maßstab
nicht und braucht ihn nicht – und klebt sie flach auf feste Pappe; am
haltbarsten ist Schaumstoff-Pappe (Foam-Board, 3 mm) aus der Druckerei, die
künftige Kits gleich so mitliefern könnten. Für „Kamera mit der Tafel
vermessen“ bleibt die Tafel auf dem Tisch. Sie steht nicht im
Vertrag (ihre Maße liegen in `scene_fixture.HANDHELD_BOARD` unterhalb davon),
trägt deshalb keine Prüfsumme und muss nach einer Vertragsänderung nicht neu
gedruckt werden. Die Matten werden erst nach der Freigabe der Probedrucke (Rig-Gate
RG-MAT) in Auftrag gegeben: Der ausgesparte Turm-Bereich der Arbeitsfläche darf
bis dahin nur noch wachsen.

**Bestelltext für die Druckerei – Matten** (je Kit eine Matte des passenden Arms):

> Plott der beiliegenden PDF-Datei im Maßstab 100 % – die Seitengröße ist das
> Endformat (V1 470 × 830 mm, OMX 380 × 660 mm); nicht skalieren, nicht
> kacheln. Papier 160–200 g/m², beidseitig matt laminiert, 2 × 125 µm
> (Gesamtdicke 0,45 mm ± 0,05 mm). Auf die Außenkontur zuschneiden,
> einschließlich des rechteckigen Ausschnitts für die Grundplatte entlang der
> gedruckten Schnittlinie. Vor der Auslieferung die beiden 100-mm-Marken (eine
> waagerecht, eine senkrecht) mit dem Lineal nachmessen: je 100 mm ± 0,3 mm.
> Flach lagern und versenden, nicht rollen.

**Bestelltext für die Druckerei – Etiketten** (je Kit ein Kalibrier-Ziel des
passenden Arms und ein Satz Turm-Marker):

> Druck der beiliegenden PDF-Dateien im Maßstab 100 % auf mattes
> Etikettenmaterial (nicht glänzend), etwa 0,3 mm dick (die Taschen in der
> Grundplatte sind 0,3 mm tief). Entlang der gedruckten Schnittlinien
> ausschneiden. Die beiden 100-mm-Marken je Blatt mit dem Lineal nachmessen:
> je 100 mm ± 0,3 mm. Bei den Turm-Markern 480 und 481 sitzt das schwarze
> Quadrat auf 0,5 mm genau in der Mitte des Etiketts (nachmessen: der weiße
> Rand ist auf allen vier Seiten gleich breit, ± 0,5 mm).

**Bestelltext für die Druckerei – Aushang** (je Kit einer pro Station):

> Druck der beiliegenden PDF-Datei im Maßstab 100 % auf DIN A3 hoch (die
> Schriften sind eingebettet), Papier 160–200 g/m², beidseitig matt laminiert.
> Nicht skalieren.

Beim Zusammenbau: das Ziel-Etikett so auf die Platte kleben, dass die Kante mit
dem kurzen Balken zur Klammer zeigt; die Turm-Marker so in ihre Taschen kleben,
dass der kurze Balken nach vorn zeigt (in die Blickrichtung des Roboters, zur
Matte) – ab Version 2.41.14 Marker 481 in die Tasche näher am Roboter, 480 in
die Tasche näher am Turm-Profil (vor 2.41.14 war es umgekehrt).

**Jede Turm-Kamera vor der Auslieferung vermessen** (ab Version 2.41.14): scharf
stellen, das Objektiv sichern (Markierung) und mit einer Kamera-Tafel aus der
Druckerei vermessen. Ausgeliefert wird eine Kamera nur, wenn ihre Linse im
Bereich `LENS_BAND` des Vertrags liegt, beide Turm-Marker samt weißem Rand
mindestens 60 Bildpunkte vom Rand des vollen Kamerabilds (1920 × 1080) entfernt
sind und der Arbeitsbereich beider Arme (bis Würfelhöhe) mindestens 30
Bildpunkte des vollen Kamerabilds innerhalb des gespeicherten Bildausschnitts
liegt. Kamera, Kit-Nummer, die sechs Linsenwerte, der Messfehler und die beiden
Abstände kommen ins Kit-Protokoll. Die Regeln für Grundplatte, Sockel,
Muttern und Schrauben stehen in `docs/TURM-KIT-AUFBAU.md` („Herstellung des
Kits“).
