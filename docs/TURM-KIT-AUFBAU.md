# Turm-Kit — Aufbau und Inbetriebnahme

> **Für Lehrkräfte.** Diese Anleitung gilt ab **EduBotics 2.41.14** für den
> Windows-PC und den Orange Pi. Das Turm-Kit bringt die neue **Turm-Kamera**
> auf einem Kameraturm hinter dem Roboter, eine gedruckte **Szenen-Matte** und
> ein **Kalibrier-Ziel** zum Aufklipsen. Damit kalibriert sich Roboter Studio
> selbst: Es gibt kein „Tisch vermessen" und keine ChArUco-Tafel mehr.
> Zeitbedarf pro Station: etwa 20 Minuten beim ersten Mal.
>
> **Vor der ersten Stunde:** die Regeln unter
> [„Sicherheit im Unterricht“](../tools/classroom_kit_README.md#sicherheit-im-unterricht)
> mit der Klasse durchsprechen.

## Inhalt des Kits

| Teil | Hinweis |
|---|---|
| Grundplatte mit Kameraturm, fertig montiert (gedruckte Grundplatte mit Turm-Fuß, Aluminium-Profil, Kopf mit Turm-Kamera) | Die Grundplatte trägt den Turm und den Roboter. In zwei Mulden (35 × 35 mm) neben dem Turm liegen die Marker 480 und 481 – nicht abziehen, nicht überkleben. In die Platte sind vier Stifte gedruckt und vier M5-Muttern eingedruckt. Am Turm nichts lösen. |
| Roboter-Sockel (gedruckt): beim V1 der Sockel B (sein eigener Sockel), beim OMX der neue OMX-Sockel | Die vier runden Löcher des Sockels passen auf die vier Stifte der Grundplatte. Der V1 wird vor der Auslieferung auf Sockel B aufgebaut; V1 und Sockel bleiben ein Teil – nie voneinander trennen. |
| Vier Zylinderschrauben M5 × 16 (ISO 4762, Innensechskant 4 mm) mit vier Unterlegscheiben | Halten den Sockel auf der Grundplatte. Nur handfest anziehen (siehe „Umbau“, Schritt 3). |
| Innensechskantschlüssel 4 mm | Für die vier Schrauben. |
| Turm-Kamera (Innomaker U20CAM-1080P-S1) mit USB-Verlängerung | Die Verlängerung gehört nur an die Turm-Kamera. |
| Szenen-Matte (laminiert, passend zum Arm: V1 oder OMX) | Flach lagern, nicht rollen. |
| Vier ablösbare Klebepunkte | Für die Ecken der Matte. |
| Kalibrier-Ziel zum Aufklipsen (passend zum Arm) | Nur für den Arm-Check; danach wieder abnehmen. |

Selbst zu drucken: die **Kamera-Tafel** (`classroom_kit/kamera_tafel.pdf`, auch
in der Kalibrierung als „Kamera-Tafel drucken (PDF)", A4 quer, beliebige
Druckgröße) für den Schritt „Kamera mit der Tafel vermessen" – siehe unten.

## Wann das Kit montiert wird — die Reihenfolge ist wichtig

1. **Noch nichts umbauen.** Bis der Roboter die Version **2.41.14** oder eine
   neuere hat, bleibt die **alte Szenen-Kamera montiert** (beim OMX nimmt sie
   wie bisher auf).
2. **Zuerst das Update.** Den Turm erst montieren, wenn der Roboter **2.41.14
   oder neuer** hat: Eine ältere Version passt nicht zu dieser Grundplatte und
   lehnt ihre versetzten Marker ab. Woran man das erkennt: am Windows-PC steht im
   EduBotics-Fenster „Version 2.41.14“ (oder höher). Am Orange Pi nennt die
   Web-Oberfläche die laufende Version nur, solange ein Update angeboten wird
   („Neue Version: … (aktuell: …)“): dann „Jetzt aktualisieren“ drücken und
   warten, bis es fertig ist. Ist unklar, ob der Pi 2.41.14 oder neuer hat, bei
   EduBotics nachfragen. Zwischen Update und Umbau läuft Roboter Studio am echten Roboter
   nicht („Roboter Studio am echten Roboter braucht die Turm-Kamera (Turm-Kit)
   …“); der Simulator funktioniert, beim OMX auch Aufnahme, Training und
   Inferenz wie gewohnt.
3. **Dann umbauen** (nächster Abschnitt) und den **Arm-Check** fahren (einen je
   Robotertyp).

## Umbau

1. **Umgebung stoppen.**
2. **Die alte Szenen-Kamera und ihren Fuß abbauen.** Die Grundplatte des Kits
   trägt den Kameraturm und den Roboter.
3. **Den Roboter auf die Grundplatte setzen:** Die Grundplatte kommt mit dem
   Turm fertig montiert. Am Turm und an seinen Schrauben nichts lösen und
   **das Objektiv der Kamera nicht verdrehen** – es ist scharf gestellt und mit
   einer Markierung gesichert. Der V1 sitzt fest auf seinem Sockel B (Roboter
   und Sockel nie trennen); **der OMX braucht den neuen OMX-Sockel – wie der Arm
   darauf kommt, sagt EduBotics.** Den Roboter mit seinem Sockel **gerade** über
   die vier Stifte der Grundplatte halten und **gerade** aufsetzen, bis der Sockel
   flach aufliegt – nicht mit einem Ende zuerst. Verkantet er (ab etwa 5°
   Neigung, bei engen Kits schon ab etwa 2°), den Sockel gerade ausrichten, bis
   er von selbst rutscht – **nie mit Kraft** drücken: Das verbiegt einen Stift.
   Den Roboter nicht auf die Stifte fallen lassen und nicht drücken oder
   schlagen, solange er nicht verschraubt ist: Die Stifte sind aus gedrucktem
   Kunststoff. Gleich nach dem Aufsetzen auf jede der vier Schrauben M5 × 16
   eine Unterlegscheibe stecken, die Schrauben von Hand durch die vier
   Eckbohrungen des Sockels in die Muttern der Grundplatte drehen, bis sie
   greifen, und dann **über Kreuz nur handfest** anziehen: mit zwei Fingern am
   kurzen Schenkel des 4-mm-Schlüssels, und **aufhören, sobald die Schraube
   fest sitzt** – nicht weiterdrehen; den langen Schenkel nie als Hebel nehmen.
   Wer einen Drehmoment-Schraubendreher hat, stellt ihn auf 0,5 N·m, nie mehr.
   Warum so wenig: Die eingedruckten Muttern reißen schon ab etwa 0,8 N·m aus
   dem Kunststoff, und jede Schraube muss nur etwa 41 N halten. Nie eine
   Schraube anziehen, ohne dass der Roboter auf der Grundplatte sitzt. Die
   Lage bestimmen allein die Stifte; die Schrauben halten nur. Die Grundplatte
   liegt flach auf dem Tisch und wackelt nicht; den Turm danach nicht mehr
   verschieben. Zum Abnehmen den
   Sockel ebenso **gerade** abheben.
4. **Die Turm-Kamera an einen eigenen USB-Anschluss stecken** (siehe
   „USB-Anschlüsse" unten), mit der mitgelieferten Verlängerung. Eine
   Ersatz-Kamera gibt es nur von EduBotics, vermessen wie jede Kit-Kamera –
   nie eine anderswo gekaufte Kamera einbauen: Der Arm-Check bemerkt eine
   Linse außerhalb des Bereichs nicht zuverlässig.
5. **Die Szenen-Matte auflegen:** bis zum Anschlag an die Grundplatte
   schieben (der Ausschnitt der Matte umschließt die Platte), glatt auflegen
   und die Ecken mit den vier Klebepunkten fixieren. Die Matte darf keine
   Wellen werfen.
6. **„Turm-Kamera" auswählen:**
   - **Windows:** in der Einrichtung der EduBotics-App die Szenen-Kamera
     auswählen und **„Turm-Kamera (Turm-Kit)"** ankreuzen. Die App prüft die
     Kamera dabei kurz (1920 × 1080 Bildpunkte); passt sie nicht, wird das
     Häkchen wieder entfernt und die App sagt, warum.
   - **Orange Pi:** im System-Fenster bei der Kamera **„Turm-Kamera (Turm-Kit)"**
     ankreuzen. Das dürfen nur Lehrkräfte und Admins. Kann die Kamera das
     Turm-Format nicht liefern, lehnt „Umgebung starten" mit einer Meldung ab,
     die die Turm-Kamera nennt.
   - Die Einstellung gilt ab dem nächsten **„Umgebung starten"**.
7. **Nur OMX – vor „Umgebung starten“ den Arm nach vorne über die Matte legen**
   (mit Leader-Arm beide Arme). „Roboter aktivieren“ und „Grundstellung erneut
   anfahren“ auf der Startseite **prüfen den Kameraturm nicht**: Diese beiden
   Knöpfe nur drücken, wenn der Arm nach vorne über die Matte zeigt. Den
   Leader-Arm auch beim Führen nie nach hinten zur Kamera drehen –
   Teleoperation und „In der Cloud“ prüfen den Turm ebenfalls nicht. (Beim V1
   prüft der Roboter den Turm beim Aktivieren selbst, siehe „Nur V1“.)
8. **Umgebung starten**, die Web-Oberfläche öffnen, **Roboter Studio** wählen.
   **Nur „OMX – Voll“:** dort oben **„Leader abschalten (Roboter Studio)“**
   drücken, den Follower-Arm festhalten und **„Trotzdem abschalten“** wählen –
   solange der Leader-Arm verbunden ist, startet kein Arm-Check. Der
   Follower-Arm wird dabei kurz weich: Ihn so halten, dass er nach vorne über
   die Matte zeigt, bis er wieder fest ist.
9. **Den Arm-Check fahren** (nächster Abschnitt).

## Der Arm-Check (einmal je Robotertyp)

Beim Öffnen von Roboter Studio prüft der Roboter die Kalibrierung von selbst
(die **Matten-Prüfung**, ohne Bewegung, bei jedem Start). Beim ersten Mal meldet
er „Dieser Roboter ist noch nicht eingemessen. Bitte den Arm-Check starten."

**Jeder Robotertyp braucht seinen eigenen Arm-Check, und gespeichert ist immer
nur der zuletzt gefahrene.** „OMX – Voll“ und „OMX – Roboter Studio (nur
Follower)“ sind zwei Robotertypen: Nach dem Wechsel meldet der Roboter „Die
gespeicherte Kalibrierung passt nicht mehr zu dieser Version. Bitte den
Arm-Check starten.“ Wer dann neu einmisst und zurückwechselt, muss den
Arm-Check noch einmal fahren. Am besten bei einem Robotertyp bleiben – „Leader
abschalten (Roboter Studio)“ ändert ihn nicht.

Vor dem Arm-Check:

- **Zuerst den Arm in die Grundstellung fahren:** in der Kalibrierung
  **„Arm in die Grundstellung fahren"** drücken (der Arm fährt sofort los).
  Der Arm-Check startet nur aus der Grundstellung.
- **Erst dann das Kalibrier-Ziel auf den Greifer aufklipsen** – nie vorher.
  Ein Ziel, das schon in einer anderen Haltung am Greifer steckt, kann auf dem
  Weg in die Grundstellung den Kameraturm streifen: Der Roboter fährt dann
  nicht los, solange die Kamera das Ziel sieht („Am Greifer steckt noch das
  Kalibrier-Ziel. Bitte abnehmen.").
- **Tisch frei räumen.**
- **30 cm hinter dem Roboter frei lassen.**
- **Abstand halten – der Arm bewegt sich von selbst.**

Dann **„Arm-Check starten"**. Nach einem Countdown fährt der Arm seine
Messposen selbst an; „Stopp" bricht jederzeit ab (dann wird nichts
gespeichert). Am Ende fährt er in die Grundstellung und bittet:
„Bitte das Kalibrier-Ziel jetzt vom Greifer abnehmen." Das Ziel abnehmen und
**„Kalibrier-Ziel ist abgenommen"** drücken. Danach zeigt die Kalibrierung
„Kalibrierung in Ordnung." und der Editor öffnet sich.

Einen neuen Arm-Check braucht es nur, wenn der Roboter danach fragt – zum
Beispiel nachdem die Kamera oder der Turm verdreht wurde. Meldet der Roboter,
dass die Kamera nicht mehr an ihrem Platz sitzt, zuerst den Turm wieder richtig
hinstellen: Solange er verschoben ist, bewegt Roboter Studio den echten Arm
nicht.

**Ab Version 2.41.14: Wurde der Roboter von der Grundplatte genommen** (zum
Aufräumen, Transport oder Umbau), bitte einen neuen Arm-Check fahren. Die
Matten-Prüfung misst bei jedem Start die Kamera und die Marker, aber nicht den
Arm: Sitzt der Roboter nach dem Wiederaufsetzen ein paar Zehntelmillimeter
anders, rechnet der Schutzabstand zum Turm das zwar mit ein, der Arm-Check
misst es aber genau.

**Hinweis nach dem Arm-Check** (ab Version 2.41.14): Meldet die Kalibrierung
„Ein Teil des Arbeitsbereichs liegt außerhalb des Bildausschnitts, den eine
Aufnahme speichert. …", sitzt die Kamera so, dass der äußerste Rand des
Arbeitsbereichs in Aufnahmen abgeschnitten ist. Roboter Studio arbeitet normal
weiter; nur Würfel ganz am äußeren Rand sind in Aufnahmen teilweise zu sehen.
Abhilfe: Turm und Kamera prüfen (gerade, ganz zusammengesteckt) und den
Arm-Check wiederholen.

## Ohne Arm-Check fortfahren (Notlösung, ab Version 2.41.3)

Lässt sich der Arm-Check gerade nicht fahren, bietet die Kalibrierung
**„Ohne Arm-Check fortfahren …"** an. Dabei bewegt sich der Arm nicht: Nur die
Kamera wird an der Matte eingemessen. Dafür muss zuerst die Kamera mit der
Tafel vermessen sein (**„Kamera mit der Tafel vermessen"**, siehe unten – der
Arm bewegt sich dabei nicht). Dann die Risiken lesen, „Ich habe die
Risiken verstanden" ankreuzen und **„Ohne Arm-Check fortfahren"** drücken.

Was das kostet, weil der Arm selbst nicht vermessen ist:

- **Greifen ist ungenauer:** meist bis 1 cm daneben, im ungünstigen Fall bis
  etwa 2 cm – auch in der Höhe; der Greifer kann dabei auf die Matte drücken
  (mit Arm-Check etwa 2 mm).
- **Der Abstand zum Kameraturm ist schwächer abgesichert:** Die Schutzprüfung
  rechnet mit der Bauform des Arms statt mit seinen gemessenen Maßen. Ein Arm,
  der stärker davon abweicht, kann den Turm berühren.
- **Ein Arm, der stark durchhängt, wird nicht erkannt**, und die Feinkorrektur
  beim Greifen entfällt.
- Direkt neben dem Kameraturm lehnt der Roboter einige Bewegungen ab, die mit
  Arm-Check gingen.

Solange der Roboter ohne Arm-Check läuft, zeigt die Kalibrierung das gelb an,
und das Protokoll nennt es bei jedem Programmstart. Den Arm-Check jederzeit
nachholen: Er ersetzt die Notlösung. Die Startseite zeigt bei „Kalibrierung"
weiter „0 von 3", weil der Arm nicht eingemessen ist.

## Kamera mit der Tafel vermessen (Kamera-Tafel)

Den Linsenschritt braucht es nur, wenn der Roboter danach fragt: wenn der
Arm-Check die Kamera nicht genau genug vermessen konnte, oder vor
„Ohne Arm-Check fortfahren". Der Arm bewegt sich dabei nicht. Die Tafel bleibt
dabei **auf dem Tisch** – niemand muss sie in der Hand halten.

**Vorbereiten:**

- **Die Kamera-Tafel drucken (einmal pro Schule):** In der Kalibrierung steht
  neben dem Knopf der Link **„Kamera-Tafel drucken (PDF)"** (dieselbe Datei wie
  `classroom_kit/kamera_tafel.pdf`). Auf A4 quer ausdrucken – auf jedem Drucker,
  auch mit „An Seite anpassen": Die Druckgröße ist egal. Das Blatt ganz flach auf
  feste Pappe kleben (ohne Blasen, nicht gewellt). Eine Tafel reicht für beide
  Roboter (V1 und OMX). Am besten hält Schaumstoff-Pappe (Foam-Board) aus der
  Druckerei.
- **Ein Buch oder ein Mäppchen bereitlegen:** Damit wird die Tafel gestützt,
  wenn sie aufrecht steht.
- **Platz auf dem Tisch:** auf **beiden Seiten** des Roboters je 50 cm frei, 30 cm
  dahinter und 50 cm davor.
- Den Arm am besten in die Grundstellung fahren: Verdeckt er zu viele Plätze,
  sagt der Roboter das beim Start („Der Arm verdeckt zu viele Plätze für die
  Tafel …").

**So geht es:**

1. In der Kalibrierung **„Kamera mit der Tafel vermessen"** drücken. Es erscheint
   das Bild der Turm-Kamera – so gedreht, wie es vor dem Roboter stehend aussieht
   („Bild drehen" dreht es zurück) – mit einem **leuchtenden Rahmen**: Dorthin
   kommt die Tafel. Darunter steht, was zu tun ist, und die Liste der 8 Plätze mit
   einer kleinen Skizze für jeden.
2. **Flache Plätze:** die Tafel flach in den leuchtenden Rahmen legen, Marker
   nach oben („Lege die Tafel flach in den leuchtenden Rahmen, Marker nach oben.").
3. **Stehende Plätze:** die Tafel mit der langen Kante in den Rahmen stellen,
   Marker zur Kamera, leicht nach hinten gelehnt, und hinten abstützen – mit einem
   Buch, einem Mäppchen oder einem Finger oben am Rand.
4. Die Marker werden im Bild **orange** umrandet, sobald die Kamera die Tafel
   sieht, und **grün**, sobald sie richtig liegt („Passt! Das Foto kommt gleich …").
   „Fast – schiebe oder drehe die Tafel noch etwas …" heißt: ein kleines Stück
   nachrücken. Liegt die Tafel richtig, macht der Roboter das Foto selbst:
   „Foto 1 von 8 – gut! Platz 2 von 8 – …". Niemand muss etwas drücken.
5. Nach dem letzten Platz vermisst der Roboter die Kamera von selbst („Fertig
   fotografiert – die Kamera wird jetzt vermessen, bitte kurz warten …"). Am
   Ende steht **„Kamera vermessen (Qualität: sehr gut)."** (oder „gut",
   „ausreichend"). Dann wie verlangt den Arm-Check starten oder
   „Ohne Arm-Check fortfahren".

**Ein Platz klappt nicht?** **„Diesen Platz überspringen"** drücken: Der Roboter
nimmt dann, wenn möglich, einen Ersatzplatz auf derselben Seite. Es dürfen nicht
zu viele Plätze fehlen (mindestens 6 Fotos, davon 4 mit stehender Tafel);
sonst endet der Schritt mit „Es haben zu wenige Plätze geklappt …".

Tipps:

- Bei hellem, gleichmäßigem Licht arbeiten. Spiegelt die Deckenlampe auf der
  flachen Tafel, sagt der Roboter „Das Foto war nicht scharf …": die Tafel
  etwas verschieben oder den Platz überspringen.
- Kein Finger auf einem Marker: „Die Kamera sieht nur einen Teil der Tafel – …".
- „Das ist das Kalibrier-Ziel vom Greifer – …": Für diesen Schritt braucht es
  die gedruckte Kamera-Tafel, nicht das Kalibrier-Ziel.
- „Abbrechen" beendet den Schritt jederzeit; dann wird nichts gespeichert.

## Die Arbeitsfläche

- **Objekte nur in die markierte Greifzone der Matte legen.** Die Ecke neben
  dem Kameraturm ist **ausgespart**: Dort käme der Arm dem Turm zu nahe, und
  der Roboter würde das Greifen ablehnen.
- **30 cm hinter dem Roboter frei lassen**: Zwischen zwei Durchgängen einer
  „Solange sichtbar"-Schleife schwenkt der Arm in eine Beobachtungshaltung
  hinter sich, damit er der Kamera nicht im Bild steht.
- Fährt der Arm zu nah an den Turm, lehnt Roboter Studio die Bewegung auf
  Deutsch ab („Diese Bewegung käme dem Kameraturm zu nahe …"). Das ist
  gewollt. Beim OMX dreht sich das erste Gelenk in Roboter Studio nur noch bis
  100° nach jeder Seite.

## Nur V1: den Arm nach vorne legen

Die Grundstellung des V1 ist seit Version 2.41.0 **nach vorne geneigt** (wie beim
OMX). Liegt der Arm beim Start nach hinten zum Turm, würde ihn die Fahrt in die
Grundstellung zu nah an den Turm bringen. Dann ist „Roboter aktivieren“ auf der
Startseite gesperrt, und darüber steht eine kurze Animation mit dem Hinweis:
„Der Arm liegt so, dass er beim Aktivieren dem Kameraturm zu nahe käme.
Lockere ihn, lege ihn nach vorne und setze ihn wieder fest – dann geht's los."

So geht's: **„Arm lockern"** → **„Ich halte ihn"** (der Arm wird weich – mit
einer Hand halten) → den Arm **nach vorne legen** → **„Arm festsetzen"** → jetzt
**„Roboter aktivieren"**. Den V1 immer nach vorne legen, nie senkrecht
aufrichten.

**Beim Stoppen** wird der Arm weich. Würde der V1 dabei nach hinten zum Turm
fallen, fragt „Stoppen" vorher nach (am Windows-PC und im System-Fenster des
Pi): den Arm zuerst auf der Startseite mit „Grundstellung erneut anfahren“ in
die Grundstellung fahren oder ihn beim Stoppen festhalten, dann „Trotzdem
stoppen“. Am Windows-PC fragen ebenso das Schließen des EduBotics-Fensters und
„Arm scannen“ vorher nach, denn beide stoppen die Umgebung.

## Nur OMX mit Leader-Arm: wo der Leader steht

Die Turm-Kamera sieht mehr vom Tisch als die alte Szenen-Kamera, auch die
rechte Tischseite. Damit der Leader-Arm und die Hand nicht mit aufgenommen
werden, steht der **Leader-Arm rechts vom Roboter, weit genug weg**: Sein Fuß
steht – vom Drehpunkt des Follower-Arms aus gemessen – **40 cm dahinter und
60 cm rechts daneben** oder **80 cm direkt rechts daneben**, oder noch weiter
weg. Wer den Leader führt, steht **hinter oder neben dem Leader**, nicht vor dem
Tisch.

Der Leader-Arm des OMX bekommt seinen Strom über sein USB-Kabel. Das Netzteil im
Kit gehört zum Follower-Arm: **nie ein Netzteil an den Leader-Arm anschließen**,
es würde seine Motoren zerstören.

## USB-Anschlüsse

- **Turm-Kamera und Greifer-Kamera an getrennte USB-Anschlüsse direkt am
  Gerät**, die zu verschiedenen USB-Controllern gehören – **nie gemeinsam an
  einen USB-Hub**. Zwei Kameras an einem Hub können sich gegenseitig die
  Bandbreite nehmen.
- **Orange Pi:** prüfen mit
  ```bash
  lsusb -t
  ```
  Die beiden Kameras müssen an **verschiedenen Bussen** hängen (verschiedene
  „Bus"-Zeilen).
- Die USB-Verlängerung des Kits gehört an die Turm-Kamera, nirgends sonst.

## Belichtung

Die Belichtung und der Weißabgleich der Kamera bleiben **automatisch**. Bitte
nichts an der Kamera einstellen. Für gleichmäßiges Licht sorgen: diffuses Licht,
kein direktes Sonnen- oder Spotlicht auf Matte und Markern.

## Aufnahmen und Training nach dem Umbau

Gilt für „OMX – Voll“: Der V1 und „OMX – Roboter Studio (nur Follower)“ nehmen
nicht auf und trainieren nicht.

- **Nach dem Umbau neue Datensätze aufnehmen und neu trainieren.** Die
  Turm-Kamera filmt den Tisch aus einem anderen Blickwinkel; ein Modell, das
  mit Aufnahmen der alten Szenen-Kamera trainiert wurde, sieht bei der Inferenz
  ein anderes Bild.
- **Ein Datensatz der alten Kamera lässt sich mit der Turm-Kamera nicht
  fortsetzen.** Der Roboter lehnt das ab und nennt den Grund; bitte einen
  **neuen Datensatz** (neuer Aufgabenname) beginnen. Auch im Tab „Daten"
  lassen sich Datensätze der beiden Kameras nicht zusammenführen.
- **Wie gut Modelle mit dem Blickwinkel der Turm-Kamera lernen, ist noch nicht
  belegt.** Eine Vergleichsstudie (alte Kamera gegen Turm-Kamera) folgt nach
  dieser Version.

## Zurück zur alten Kamera

> Wird die Turm-Kamera abgeschaltet, während der Turm noch montiert ist, nimmt der Roboter weiter mit der Turm-Kamera auf – nur ohne Kennzeichnung. Dann einen NEUEN Datensatz beginnen und keinen Datensatz fortsetzen, der vor dem Turm aufgenommen wurde – oder die alte Szenen-Kamera wieder anbauen.

„Turm-Kamera" wird abgeschaltet, indem man das Häkchen bei
„Turm-Kamera (Turm-Kit)" entfernt (Windows: Einrichtung; Orange Pi:
System-Fenster). Dasselbe gilt, wenn der Roboter auf die Version vor 2.41.0
zurückgesetzt wird.

## Herstellung des Kits (für die Kit-Herstellung, ab Version 2.41.14)

Diese Regeln gelten für alle, die Grundplatte, Roboter-Sockel und Marker für
ein Turm-Kit herstellen. Sie sind Teil der Kalibrierung: Wer davon abweicht,
macht die Schutzabstände zum Turm ungültig.

**Grundplatte und Roboter-Sockel drucken**

- **Zwei Sockel:** Sockel B für den V1 und der neue **OMX-Sockel**. Der
  OMX-Sockel übernimmt die Schnittstelle von Sockel B – dieselben vier
  Stiftlöcher und vier M5-Schraubenlöcher an denselben Stellen, das erste Gelenk
  an derselben Stelle – und ist so hoch wie der Standard-Sockel des OMX: Die
  **Achse von Gelenk 2 (Schulter) liegt 97,5 mm über der Unterseite des
  Sockels** (mit dem Arm auf der Grundplatte also 104,7 mm über dem Tisch).
  Alles Folgende gilt für beide Sockel.
- **Nur PLA.** Das Druckbett muss mindestens **279 mm** lang sein (die
  Grundplatte ist 278,67 mm lang).
- **Grundplatte und Sockel eines Kits kommen vom selben Drucker**, mit
  demselben Filament und in derselben Lage auf dem Druckbett. Zwischen zwei
  verschiedenen Druckern passen die Stifte in etwa 2 von 100 Fällen nicht.
- **Muttern einlegen:** Der Druck der Grundplatte hält **vor Schicht 25
  (Z 5,0 mm)** an. Dann die vier M5-Sechskantmuttern (3 mm hoch) einlegen und
  **bündig eindrücken**, danach weiterdrucken.
- **Prüfen:** die vier Stifte der Grundplatte messen (etwa **Ø 5,60 mm**); die
  vier Löcher des Sockels mit Prüfstiften prüfen: **Ø 5,75 mm geht hinein,
  Ø 5,90 mm nicht**. Danach Grundplatte und Sockel einmal zusammenstecken
  (Paarprobe): Der Sockel sitzt ohne Kraft und ohne Wackeln.
- **Schrauben:** M5 × 16 mit Unterlegscheibe, nur handfest anziehen (zwei
  Finger am kurzen Schenkel des 4-mm-Schlüssels, aufhören, sobald die Schraube
  fest sitzt) oder mit dem Drehmoment-Schraubendreher auf **0,5 N·m** – nie
  fester: Die eingedruckte Mutter reißt ab etwa 0,8 N·m aus, und jede Schraube
  muss nur etwa 41 N halten.
- **Den V1 auf seinem Sockel B aufbauen,** bevor das Kit ausgeliefert wird:
  Sockel B ist der eigene Sockel des V1, Roboter und Sockel bleiben ein Teil.

**Den Roboter-Sockel aufsetzen und abnehmen**

- **Gerade abheben und gerade aufsetzen.** Wird der Sockel an einem Ende
  angehoben oder zuerst mit einem Ende aufgesetzt, verkantet er ab etwa 5°
  Neigung (bei engen Kits schon ab etwa 2°). Dann den Sockel **gerade
  ausrichten**, bis er von selbst rutscht – **nie mit Kraft** drücken: Das
  verbiegt einen Stift.

**Die Marker 480 und 481**

- Die beiden Marker-Etiketten kommen **aus der Druckerei**
  (`classroom_kit/fixture_tags.pdf`): Das schwarze Quadrat sitzt auf dem
  Etikett **auf 0,5 mm genau mittig**. Ein selbst gedrucktes Etikett mit
  verschobenem Quadrat versetzt den Turm in der Kalibrierung um mehrere
  Millimeter, ohne dass der Roboter es merkt.
- Die Etiketten in die beiden **35,00-mm-Mulden** der Grundplatte drücken
  (Nummer 481 näher am Roboter), flach und bis zum Grund.

**Jede Turm-Kamera einmal vermessen**

- Jede Kamera wird vor der Auslieferung scharf gestellt, das Objektiv
  gesichert (Markierung) und **einmal mit einer Kamera-Tafel aus der
  Druckerei vermessen** – auch jede Ersatz-Kamera. Diese Prüfung und die
  Kamera-Tafel sind die einzigen Stellen, die den Linsenbereich durchsetzen:
  Der Arm-Check nimmt seit Version 2.41.14 auch Linsen etwas außerhalb an.
- Sie wird nur ausgeliefert, wenn (a) ihre Linse im Bereich der Kalibrierung
  liegt (`LENS_BAND`: Brennweite 1150–1300 Bildpunkte, optische Mitte
  cx 919,5–1039,5 und cy 499,5–579,5, Seitenverhältnis 0,985–1,015,
  k1 −0,20 … −0,05, k2 −0,05 … 0,05), (b) beide Marker am Turm samt ihrem
  weißen Rand mindestens 60 Bildpunkte vom Rand des vollen Kamerabilds
  (1920 × 1080 Bildpunkte) entfernt sind und (c) der Arbeitsbereich beider
  Arme (bis Würfelhöhe) mindestens 30 Bildpunkte innerhalb des gespeicherten
  Bildausschnitts (1440 × 1080 Bildpunkte des vollen Kamerabilds) liegt.
  (b) und (c) gelten in der Sollhaltung der Kamera am Turm und zählen beide
  in Bildpunkten des vollen Kamerabilds; das Messwerkzeug misst beide.
- Ins **Kit-Protokoll** kommen: Seriennummer oder Bestellnummer der Kamera,
  die Kit-Nummer, die sechs Linsenwerte, der Messfehler (RMS), die beiden
  Abstände (b) und (c) und die Versionsangaben, die das Messwerkzeug
  ausgibt.

## Bei Problemen

| Meldung | Was tun |
|---|---|
| „Die Turm-Kamera liefert kein Bild. Bitte das USB-Kabel der Kamera prüfen." | Kabel und Anschluss prüfen (eigener Anschluss, kein Hub), dann „Erneut prüfen". |
| „Das Kamerabild ist zu dunkel. Bitte das Licht einschalten." | Licht an, dann „Erneut prüfen". |
| „Am Greifer steckt noch das Kalibrier-Ziel. Bitte abnehmen." | Ziel abnehmen, dann „Erneut prüfen" (vor dem Arm-Check: erneut „Arm in die Grundstellung fahren"). |
| „Der Arm-Check startet nur aus der Grundstellung. …" | Ein schon aufgeklipstes Ziel abnehmen, „Arm in die Grundstellung fahren" drücken, dann das Ziel aufklipsen und „Arm-Check starten". |
| „Die Kamera wurde verdreht. Bitte den Arm-Check starten." | Kamera und Turm in Ruhe lassen und den Arm-Check neu fahren. |
| „Die gespeicherte Kalibrierung passt nicht mehr zu dieser Version. Bitte den Arm-Check starten.“ | Kommt nach einem Wechsel des Robotertyps (siehe „Der Arm-Check“) und kann nach einem Update kommen: den Arm-Check neu fahren. |
| „Die Kamera sitzt nicht mehr an ihrem Platz am Turm oder ihr Objektiv wurde verdreht …" | Turm und Kopf prüfen und zurechtrücken; hilft das nicht, den Arm-Check fahren. |
| „Die beiden Marker neben dem Kameraturm liegen nicht wie vorgesehen …" | Prüfen, ob die Marker 480 und 481 flach und bis zum Grund in ihren beiden Mulden auf der Grundplatte neben dem Turm liegen und nichts sie verdeckt. |
| „Am Greifer steckt das Kalibrier-Ziel des anderen Roboters." | Das Ziel des richtigen Arms (V1 oder OMX) verwenden. |
| „Die Fotos waren nicht scharf genug. …" (beim Vermessen mit der Tafel) | Mehr Licht, keine Spiegelung auf der Tafel, „Kamera mit der Tafel vermessen" neu starten. |
| „Die Kamera-Tafel ist nicht flach genug. …" | Die Tafel flach auf festere Pappe kleben (nicht biegen), neu starten. |
| „Es haben zu wenige Plätze geklappt. …" | Platz auf beiden Seiten des Roboters schaffen, eine Stütze für die stehende Tafel bereitlegen, neu starten und möglichst keinen Platz überspringen. |
| „Der Arm verdeckt zu viele Plätze für die Tafel. …" | „Arm in die Grundstellung fahren", dann „Kamera mit der Tafel vermessen" neu starten. |
| „Die gemessenen Werte passen nicht zur Turm-Kamera. …" | Prüfen, ob wirklich die Turm-Kamera angeschlossen und ausgewählt ist, dann neu starten. |
| „Roboter Studio am echten Roboter braucht die Turm-Kamera (Turm-Kit) …" | „Turm-Kamera (Turm-Kit)" ankreuzen (nach dem Umbau) und die Umgebung neu starten. |
| Objekte werden nicht erkannt | Liegt das Objekt in der Greifzone? Ist der Marker oben gut sichtbar und nicht spiegelnd? |

Mehr zum Klassen-Kit (AprilTag-Bogen, Objekte, Erst-Test):
[`tools/classroom_kit_README.md`](../tools/classroom_kit_README.md).
Orange Pi: [`ORANGE_PI_TEACHER_RUNBOOK.md`](ORANGE_PI_TEACHER_RUNBOOK.md).
