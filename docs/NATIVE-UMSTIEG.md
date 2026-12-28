# Umstieg auf die neue EduBotics-App

Für Lehrkräfte.

> **Das Wichtigste:** Die neue App übernimmt nichts aus der früheren Version. Datensätze, die nur auf dem PC liegen, müssen zuerst zu
> Hugging Face hochgeladen werden. **Erst danach darf die frühere Version deinstalliert werden.**

**So unterscheidest du die beiden:** Die neue App heißt auf dem PC **„EduBotics V1“**, auf dem Desktop, im Startmenü und unter
„Installierte Apps“. Die frühere Version heißt nur „EduBotics“, ihr Symbol „EduBotics starten“.

## Passt die neue App zu eurem Roboterarm?

| Euer Roboterarm | Was tun? |
|---|---|
| **V1**, den EduBotics für die neue App eingerichtet hat | Umsteigen, wie unten beschrieben. Bist du nicht sicher, frag bei EduBotics nach. |
| **OMX** | **Nicht umsteigen.** Die neue App arbeitet nicht mit dem OMX. Behaltet die frühere Version. |
| Beide | Beide Versionen dürfen auf demselben PC bleiben. Öffne immer nur eine: Schließe die andere vorher. |

## Was kommt mit und was nicht?

| | Kommt mit? | Was tun? |
|---|---|---|
| Datensätze auf dem PC | nein | hochladen, **bevor** die frühere Version deinstalliert wird (Schritt 1) |
| Kalibrierung | nein | den Arm-Check in der neuen App einmal neu machen (Schritt 3) |
| Zuordnung der Kameras | nein | in der neuen App einmal neu zuordnen (Schritt 3) |
| Anmeldung, gespeicherte Programme aus Roboter Studio, Trainings | ja | nichts: Das liegt nicht auf dem PC, sondern im Internet beim EduBotics-Konto. Ein Programm, das noch nicht gespeichert ist, vorher speichern. |

## Schritt 1: Datensätze hochladen, in der früheren Version

Das machen **alle, die an diesem PC aufgenommen haben**, jede Person mit ihrem eigenen EduBotics-Konto. Gibt es am PC mehrere
Windows-Konten, dann unter **jedem Windows-Konto**, das EduBotics genutzt hat: Jedes hat seine eigenen Datensätze.

1. Melde dich unter dem Windows-Konto an, mit dem aufgenommen wurde.
2. Öffne die frühere Version: das Symbol „EduBotics starten“ auf dem Desktop. Bei „Robotertyp“ muss **„OMX – Voll“** stehen.
   Schließe **beide Arme des OMX** an, wie zum Aufnehmen, klicke „Arme scannen“ und dann „Umgebung starten“. Ohne die beiden Arme gibt es den Tab „Daten“ nicht.
3. Melde dich mit deinem EduBotics-Konto an und öffne den Tab **„Daten“**. Er zeigt deine Datensätze und die deiner Gruppe, nicht die der
   ganzen Klasse. Hochladen kannst du nur deine eigenen.
4. Schau bei jedem deiner Datensätze, was auf der Karte steht:

| Auf der Karte steht | Was tun? |
|---|---|
| „Aktuell“, „Nur online“ oder „Online neuer“ | Nichts. Der Datensatz ist auf Hugging Face. |
| „Noch keine Episode.“ | Nichts. Es ist noch nichts darin. |
| „Nur hier“ | „Hochladen“ klicken. |
| „Hier geändert – nicht hochgeladen“ | „Jetzt hochladen“ klicken. |
| „Hier und online verschieden“ | „Beide behalten“ klicken und danach hochladen. |
| „Online-Stand unbekannt“ | Oben „Aktualisieren“ klicken. |
| „Reparieren“ | Erst „Reparieren“ klicken, dann hochladen. |
| etwas anderes, zum Beispiel „Altes Format“ | Noch nicht deinstallieren. Frag bei EduBotics nach. |

5. **Fertig bist du, wenn bei allen deinen Datensätzen „Aktuell“, „Nur online“ oder „Online neuer“ steht.** Warte, bis das Hochladen zu
   Ende ist, bevor du das Fenster schließt.

Vor dem Hochladen steht im Fenster, ob der Datensatz öffentlich oder privat angelegt wird. Steht auf der Seite, dass dein
Hugging-Face-Token nicht aktiv ist, trage es auf der Startseite ein.

## Schritt 2: Die neue App installieren

Installiere sie mit der Datei, die du von EduBotics bekommen hast. Danach gibt es auf dem PC das Symbol „EduBotics V1“. Die frühere
Version bleibt dabei, wie sie ist.

Solange die frühere Version noch da ist, erinnert dich die neue App daran: Im Tab „System“ steht oben die Karte „Frühere
EduBotics-Version“. Sie verschwindet, sobald jemand unter diesem Windows-Konto „Verstanden“ klickt. Bitte klicke erst, wenn Schritt 1
erledigt ist. Wird die frühere Version später deinstalliert, kommt sie mit einem anderen Text noch einmal.

## Schritt 3: Einmal neu einrichten

1. Schließe die frühere Version.
2. Öffne „EduBotics V1“ und dort den Tab „System“: „Arme verbinden“, dann „Kameras suchen“ und die Kameras zuordnen, dann „Umgebung starten“.
3. Öffne „Roboter Studio“ und mache dort unter „Kalibrierung“ den **Arm-Check**.

## Schritt 4: Die frühere Version deinstallieren

Du musst sie nicht deinstallieren. **Ist sie älter als 2.41.18, kann das Deinstallieren Datensätze löschen, ohne danach zu
fragen.** Wenn du sie deinstallierst, dann in dieser Reihenfolge. Du brauchst dafür Administratorrechte (oder die IT).

1. **Alle haben hochgeladen** (Schritt 1). Das siehst du nicht selbst, denn der Tab „Daten“ zeigt dir nur deine Datensätze und die deiner
   Gruppe: **Jede Schülerin und jeder Schüler lädt mit dem eigenen EduBotics-Konto hoch.** Frag alle, die an diesem PC aufgenommen haben.
2. **Die frühere Version ist 2.41.18 oder neuer.** Öffne sie: Die Nummer steht oben im Fenster unter „EduBotics“. (2.41.9 und 2.41.12 sind
   älter.) Ist sie zu alt, kommt beim Öffnen das Fenster „Ein Update ist verfügbar!“: Klicke „Jetzt aktualisieren“. Kommt es nicht oder steht
   danach noch eine ältere Nummer da, deinstalliere noch nicht und frag bei EduBotics nach.
3. Windows-Einstellungen → Apps → Installierte Apps → der Eintrag **„EduBotics“ mit einer Versionsnummer, die mit 2 beginnt**.
   Nicht „EduBotics V1“: Das ist die neue App.
4. „Deinstallieren“ klicken. Das Fenster fragt: „Sind Sie sicher, dass Sie EduBotics und alle zugehörigen Komponenten entfernen möchten?“
   Klicke **„Ja“**. Vorausgewählt ist „Nein“; dann passiert nichts.
5. Dann kommt die wichtige Frage: **„Sollen auch alle EduBotics-Daten des Windows-Kontos … gelöscht werden?“** Klicke **„Nein“**.
   Versionen vor 2.41.18 stellen sie schon beim Installieren und Aktualisieren. Klicke auch dort „Nein“.

| Antwort auf die wichtige Frage | Was passiert |
|---|---|
| **Nein** (ist vorausgewählt) | **Ab Version 2.41.18** bleiben die EduBotics-Daten auf der Festplatte und sind wieder da, wenn die frühere Version noch einmal installiert wird. **Bei einer älteren Version können sie trotzdem gelöscht werden: Verlass dich nicht darauf.** |
| **Ja** | EduBotics-Daten werden **endgültig gelöscht**: aufgenommene Datensätze, heruntergeladene Modelle, die Kalibrierung. Andere Dateien sind nicht betroffen, und was auf Hugging Face ist, bleibt dort. |

Haben andere Windows-Konten an diesem PC noch EduBotics-Daten, kommen sie danach nur noch daran, wenn die frühere Version noch einmal
installiert wird.

## Schon deinstalliert, und es fehlt ein Datensatz?

Vielleicht ist er noch auf dem PC:

1. Installiere die frühere Version noch einmal, 2.41.18 oder neuer. Die Installationsdatei bekommst du von EduBotics. Fragt sie, ob die
   Umgebung neu aufgebaut oder ob die EduBotics-Daten gelöscht werden sollen, antworte beide Male **„Nein“**.
2. Öffne sie unter dem Windows-Konto, mit dem aufgenommen wurde. Wer den Datensatz aufgenommen hat, meldet sich mit dem eigenen
   EduBotics-Konto an und lädt ihn hoch (Schritt 1).

Steht er dort nicht mehr im Tab „Daten“, wurde er beim Deinstallieren gelöscht. Bei einer Version vor 2.41.18 kann das passiert sein, ohne
dass jemand etwas falsch gemacht hat. Dann gibt es ihn nur noch, wenn er auf Hugging Face liegt.

## Wozu sind OMX-Datensätze noch gut?

Mit der früheren Version konnte nur der OMX aufnehmen. Diese Datensätze bleiben auf Hugging Face, auch nach dem Umstieg. Die neue App
öffnet sie aber nicht, und ein Modell, das damit trainiert wurde, läuft auf einem OMX und **nicht auf einem V1**. Für den V1 nehmt ihr
neu auf.

## Eigene Programme in Python und Java

- Die fertigen Beispiele laufen wie bisher. In eigenen Programmen verhalten sich einige Befehle anders, zum Beispiel beim Schreiben von
  CSV-Dateien und beim Löschen einer Datei, die noch offen ist.
- Ein Python- oder Java-Programm kann Dateien auf einem normalen USB-Stick lesen, ändern und löschen. Lass deshalb keinen Stick mit
  wichtigen Dateien im PC, während Programme von Schülerinnen und Schülern laufen.
