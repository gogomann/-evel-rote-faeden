# Änderungen

Jede Version hat einen Abschnitt `## X.Y.Z – Kurztitel`. Nach einem Update zeigt Evel • Rote Fäden die Abschnitte
seit der zuletzt genutzten Version als Hinweis an (auch nach manuellem ZIP-Entpacken).

## 0.9.0 – Parallelwelten: abzweigen, experimentieren, Gutes zurückholen
- Neu: Parallelwelt abzweigen – unter „+ Neue Welt“ (oder auf der Übersicht „⑂ Parallelwelt abzweigen“) entsteht eine Kopie der aktuellen Welt mit allem, was darin ist. Darin darfst du frei experimentieren, auch mit wilden Geschichten und Folgen, die nicht in den Kanon passen. Die Urwelt bleibt unberührt. In der Weltauswahl steht vor Parallelwelten ein ⑂, oben zeigt ein Hinweis, von welcher Welt sie stammt. Tägliche automatische Folgen sind in der Kopie aus.
- Neu: „In Urwelt übernehmen …“ (im Hinweis oben in der Parallelwelt). Übernommen wird nur, was nach dem Abzweigen neu entstanden ist – und nie automatisch: Alles landet als Vorschlag in der Urwelt, du entscheidest dort.
  - Bestand nach Regeltabelle zum Anhaken. Standard: Figuren, Orte, Jobs, Firmen, Technik, Familie (Eltern, Kinder, Partner, Geschwister …), Völker, Sprachen, Kalender, Entfernungen, Aussprache. Nicht standardmäßig: andere Beziehungen (Freunde, Rivalen …), Ereignisse, Wissen, Rätsel, Codes, Einschübe, Stränge, Weltregeln, Genres. Deine Auswahl wird an der Parallelwelt gemerkt.
  - Verweise werden auf die Urwelt umgebogen (z. B. „lebt in“, „Volk“, „Firma“). Gibt es das Ziel dort nicht mehr, fällt der Verweis weg und steht als Hinweis da.
  - Änderungen an altem Bestand fließen nie zurück: Stirbt eine Figur in der Parallelwelt, lebt sie in der Urwelt weiter.
  - Schon Übergebenes wird gemerkt und nicht doppelt angeboten (auf Wunsch „erneut anbieten“, z. B. nach einem verworfenen Vorschlag).
- Neu: Ganze Geschichten übernehmen. Ein Kanon-Prüfer prüft die Geschichte gegen die Urwelt (nur Widersprüche, nicht Stil), der Archivar trägt ihre Figuren, Ereignisse und ihr Wissen als Vorschlag ein. Die Folge landet in der Urwelt mit „wartet auf Freigabe“ – samt Regie, Bewertung und Hörbuch-Datei. Erst mit deiner Freigabe zählt sie zum Kanon: Dann rücken Zeit-Cursor des Strangs, Rätsel und Codes der Urwelt vor. Widerspruchs-Details sind nur ohne Spoilerschutz sichtbar. Läuft im Hintergrund als KI-Lauf der Urwelt („Übernahme“). Ist die KI gar nicht erreichbar, wird nichts halb übernommen – einfach später erneut versuchen.

## 0.8.6 – Programm-Aufträge in den KI-Läufen, Modellordner neu einlesen
- Fehler behoben: Fehlte in einer KI-Antwort am Ende die schließende Klammer, brach das Thema mit „kein gültiges JSON“ ab. Die JSON-Reparatur ergänzt fehlende Klammern am Ende jetzt selbst (nicht, wenn die Antwort mitten in einem Text abbricht).
- Fehler behoben: Legte der Planer den neuen Strang unter „vorbereitung“ ohne Felder an, brach die Folge mit „Operation 3: keine Felder“ ab – auch nach Korrekturrunde. Jetzt ergänzt der Code Titel, Ebene, Status, Zeitpunkt und Genre aus dem Plan selbst (steht im Lauf unter „JSON automatisch repariert“). Die Fehlermeldung nennt außerdem Tabelle, Kurzname und Pflichtfelder, damit auch die Korrekturrunde weiß, was fehlt.
- Neu: In jedem KI-Lauf steht unter „KI-Aufrufe“ jeder einzelne Aufruf als aufklappbare Zeile (Schritt, Modell, Uhrzeit, Dauer, Zeichen). Aufgeklappt zeigt er, was gesendet wurde und was zurückkam – jeweils einzeln auf- und zuklappbar und mit „Kopieren“:
  - Gesendet: Adresse, Modell und Parameter (z. B. Temperatur, Token-Budget, JSON-Modus, Wiederholungsstrafe), dazu Rolle & Regeln und die Frage – vollständig, nicht gekürzt.
  - Zurück: die Überlegung des Modells (bei Denk-Modellen), die Antwort – und bei einem Abbruch das, was bis dahin kam.
  - Zeiten: bis zum ersten Zeichen (Prompt einlesen), Überlegung, Antwort schreiben, gesamt, dazu der Ende-Grund. Daran sieht man, wo ein Aufruf Minuten verbringt.
  - Texte können Geheimnisse enthalten und sind deshalb nur ohne Spoilerschutz sichtbar; der Knopf „Spoilerschutz aus“ steht direkt dabei.
  - Parameter, Zeiten und Überlegung werden ab dieser Version gespeichert (Datenbank-Version 22; ältere Aufrufe zeigen Nachrichten und Antwort).
- Fehler behoben: Aufträge der lokalen KI (Programm einrichten, Modell laden, Modell starten) und von Libra-TTS liefen nur oben in der Leiste, tauchten unter „KI-Läufe“ aber nicht auf. Sie stehen jetzt dort im Abschnitt „Programm-Aufträge – Lokale KI, TTS-Server …“ mit Status, Fortschritt und Meldung (gilt für alle Welten; ein Klick führt zur Seite „Lokale KI“).
- Fehler behoben: Beim Laden eines Modells stand der Auftrag immer auf 0 %. Jetzt zeigt er den echten Download-Fortschritt (z. B. „1,62 von 4,38 GB“).
- Fehler behoben: Die Seite „Lokale KI“ baute sich während eines laufenden Auftrags alle 4 Sekunden komplett neu auf – Eingaben (z. B. Hugging-Face-Adresse, Testchat) gingen dabei verloren. Jetzt wird nur die Download-Zeile aktualisiert und die Seite einmal neu aufgebaut, wenn der Auftrag fertig ist.
- Fehler behoben: „Starten“ unter Lokale KI → Rollen startete immer das zuletzt gespeicherte Modell der Rolle, nicht das gerade ausgewählte – ohne vorheriges „Rollen speichern“ lief also das alte Modell. Jetzt übernimmt „Starten“ die Auswahl (Modell und Kontext) und startet genau dieses Modell.
- Fehler behoben: Nach einem Modellwechsel in einer Rolle stand unter „Modelle je Aufgabe“ weiter das alte Modell; Läufe, Prüfstand und Fehler-Lösungs-Speicher führten die Antworten damit unter dem falschen Namen. Jetzt wird das neue Modell der Rolle überall eingetragen.
- Geändert: Unter Lokale KI → Rollen kann jedes geladene Modell jede Rolle übernehmen (z. B. ein Textmodell als Funktionsmodell). Die für die Rolle vorgesehenen Modelle stehen oben, die übrigen sind mit „vorgesehen als …“ markiert.
- Neu: Knopf „Modellordner neu einlesen“ unter Einstellungen → Lokale KI → Modelle. Er gleicht die selbst hinzugefügten Modelle mit dem Inhalt von `zusatz/llm/models` ab – der Ordner gilt:
  - Von Hand gelöschte oder verschobene Dateien verschwinden aus der Liste. Ihr Eintrag wird nicht gelöscht, sondern nach `zusatz/llm/_old/modelle.eigen.json` gelegt.
  - Von Hand hineingelegte GGUF-Dateien erscheinen in der Liste. Lag ihr Eintrag in der Ablage, kommt er mit allen Angaben (Quelle, Prüfsumme, Rolle) zurück; sonst Rolle nach Größe (bis 3,5 GB Funktionsmodell, sonst Textmodell).
  - Der mitgelieferte Katalog bleibt als Angebot zum Laden stehen. `models/_old`, halbe Downloads und Hilfsdateien (mmproj …) werden übergangen; ein Modell, das gerade lädt, bleibt in der Liste.

## 0.8.5 – Regie-Editor auch im einfachen Modus
- Fehler behoben: Das Aufklapp-Dreieck „Regie ansehen & ändern“ (Sprechblasen je Absatz mit Person, Stil und Tempo) war nur im Experten-Modus zu sehen. Im Modus „🎛 Einfach“ fehlte es unter der Regie-Zeile ganz. Jetzt steht es immer da.

## 0.8.4 – Kontext on the fly und Fehler-Lösungs-Speicher
- Fehler behoben: Bei langen Aufträgen (z. B. Planer mit vollem Kanon) brach die lokale KI mit „Antwort abgeschnitten – Token-Budget zu klein“ ab, auch nach Versuchen mit 32.000 und 64.000 Token. Ursache war nicht das Antwort-Budget, sondern das Kontextfenster des lokalen Modells (Auftrag + Antwort müssen hineinpassen). Jetzt schätzt Story World vor jedem Aufruf, wie viel Platz Auftrag und Antwort brauchen, und vergrößert das Fenster on the fly (auf volle 4.096er-Schritte, höchstens 65.536 Token bzw. was das Modell kann). Der neue Wert wird gemerkt und steht auf der Seite „Lokale KI“. Die sinnlosen Budget-Vervierfachungen entfallen bei der lokalen KI.
- Die lokale KI braucht für dasselbe Kontextfenster nur noch etwa halb so viel Speicher (Kontext-Speicher in 8 Bit) und bedient einen Auftrag nach dem anderen mit dem ganzen Fenster.
- Neu: Fehler-Lösungs-Speicher. Jeder Fehler der lokalen KI wird mit Häufigkeit gesichert (Art, Modell, zuerst, zuletzt, Beispiel). Zu jedem Fehlerbild gibt es Lösungen (z. B. Kontext vergrößern, Modell neu laden, Wiederholungsstrafe gegen Schleifen); sie laufen nach ihrer bisherigen Erfolgsquote – was oft geholfen hat, zuerst – und jeder Versuch wird bewertet. Hilft keine, springt wie bisher die nächste Wahl der Modellkette ein. Übersicht auf der Seite „Lokale KI“ unter „Fehler & Lösungen“; gespeichert in `story_world.fehler.sqlite3` (nur auf diesem Rechner).

## 0.8.3 – Lokales Modell per Hugging-Face-Adresse
- Neu: Einstellungen → Lokale KI → „Modell von Hugging Face hinzufügen“. Adresse der Modellseite einfügen (z. B. `https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF`), „Dateien anzeigen“ – Story World zeigt die GGUF-Dateien mit Größe, Lizenz und ob das Modell unzensiert ist, schlägt eine passende Datei vor (Funktionsmodell bis 3,5 GB, Textmodell bis 6 GB, bevorzugt Q4_K_M) und lädt sie mit „Hinzufügen und laden“ samt Prüfsumme nach `zusatz/llm/models`. Danach steht das Modell in der Liste („selbst hinzugefügt“), ist der Rolle zugeordnet, falls dort noch keins war, und erscheint unter KI-Anbieter.
  - Selbst hinzugefügte Modelle stehen in `zusatz/llm/modelle.eigen.json` – reisen per ZIP mit und werden von Updates nie überschrieben.
- Funktions- und Textmodell laufen jetzt öfter gleichzeitig: Die Speicherregel rechnet realistischer (Modelle plus Kontext bis etwa 70 % des Arbeitsspeichers). Auf einem Mac mit 16 GB passen z. B. Qwen3 4B und Gemma 4 E4B zusammen – es wird nicht mehr bei jedem Wechsel zwischen den Rollen neu geladen.

## 0.8.2 – Lokale KI räumt nach einem Neustart auf
- Fehler behoben: Nach einem Neustart von Story World (z. B. nach einem Update) lief ein zuvor gestartetes lokales Modell unbemerkt weiter – es belegte Arbeitsspeicher und seinen Port, das nächste Modell musste auf einen anderen Port ausweichen. Jetzt beendet Story World beim Start und vor jedem Modellstart solche übrig gebliebenen llama-server aus `zusatz/llm`.

## 0.8.1 – Lokale KI: eigener Port, kein Gedankentext
- Fehler behoben: Beim Wechsel zwischen Funktions- und Textmodell meldete die lokale KI „llama-server hat sich beendet“ bzw. „Port 8091 ist belegt“. Jede Rolle sucht sich jetzt selbst einen freien Port (zuerst den bisherigen, sonst den nächsten freien ab 8090), merkt ihn und trägt ihn unter Einstellungen → KI-Anbieter („Lokal · …“) automatisch richtig ein. Der Port steht auf der Seite „Lokale KI“ bei jeder Rolle.
- Beendet sich der Server beim Laden (z. B. weil der Speicher des vorigen Modells noch nicht frei war), startet er einmal von selbst neu.
- Gemma-Modelle schrieben ihren „Gedankengang“ („Thinking Process …“) in die Antwort. Der Denk-Modus ist jetzt beim Start ganz abgeschaltet – es kommt nur die Antwort.

## 0.8.0 – Lokale KI mitgeliefert und Seitenmenü
> **Neu: KI ganz ohne Internet (optional)** – Einstellungen → Lokale KI → „Einrichten“ lädt einmalig das Programm llama.cpp (ca. 15–40 MB, von GitHub: ggml-org/llama.cpp), danach wählst du Modelle (je ca. 2,5–5 GB, von Hugging Face). Nichts wird ohne deinen Klick geladen.
- Lokale KI (mitgeliefert, `zusatz/llm`): Programm und Modelle liegen im Programmordner – mit dem Ordner per ZIP auf einen anderen Rechner mitnehmbar. Updates ersetzen nie Programm oder Modelle; ein beiseitegelegtes Modell wandert nach `zusatz/llm/models/_old` (nichts wird gelöscht).
  - Zwei Rollen: ein kleines, schnelles **Funktionsmodell** für Thema, Planer, Prüfer, Archivar, Bewerter, Regie, Weltenbau … und ein **Textmodell** (bis ca. 6 GB) für Autor und Lektor. Reicht der Arbeitsspeicher, laufen beide gleichzeitig, sonst nacheinander.
  - Die Modelle starten beim ersten Aufruf von selbst, ohne endloses „Nachdenken“. Hängt ein Modell in einer Schleife oder stürzt ab, wird es einmal neu geladen und noch einmal gefragt.
  - „Aufgaben lokal zuordnen“ trägt die lokalen Modelle unter „Modelle je Aufgabe“ als 1. Wahl ein; bisherige Modelle bleiben dahinter.
  - Testchat auf der Seite: eigene Fragen direkt an das lokale Modell, mit Antwortzeit und Token pro Sekunde.
  - Modellkatalog `modelle.json` (auf GitHub): Welche Modelle es gibt, mit Größe, Lizenz und Prüfsumme. Die App holt den Katalog beim Start; neue oder bessere Modelle erscheinen ohne Programm-Update. Zum Start: Qwen3 4B Instruct und Gemma 4 E2B (Funktion), Gemma 4 E4B (Text).
- „Nur lokal“ (Einstellungen → Lokale KI): Kein Text verlässt deinen Rechner bzw. dein Heimnetz – auch nicht als Ausweichmodell. Erlaubt sind dann nur die mitgelieferte KI und Anbieter mit Adresse auf diesem Rechner oder im eigenen Netz (z. B. LM Studio, Ollama). Fehlt für eine Aufgabe ein lokales Modell, bricht der Lauf mit einem klaren Hinweis ab.
- Neue Seite Einstellungen → Zusatzprogramme: alles, was Story World außer Python nutzt (ffmpeg, lame, macOS-Stimmen, Libra-TTS, llama.cpp, lokale Modelle, KI-Anbieter, TTS-Server) – mit Version, Ort bzw. Adresse, Quelle (GitHub, Hugging Face …), ob es lokal oder im Internet läuft und wo Zugangsdaten liegen. Schlüssel selbst werden nie angezeigt.
- Seitenmenü: Die Seiten-Knöpfe stehen jetzt links untereinander und scrollen nicht mehr weg. Der ☰-Knopf oben links klappt das Menü auf und zu (wird gemerkt).

## 0.7.3 – Hörbuch-Klang, Weltenbau-Varianten und dichterer Spoilerschutz
- Hörbuch-Klang (neu, für beide Vertonungen – macOS-Stimmen und TTS-Server): Vor dem Speichern als MP3 wird jede Folge automatisch gemastert – alle Folgen sind gleich laut (−18 LUFS), Spitzen bleiben unter −1,5 dBTP, Brummen und Trittschall werden herausgefiltert. Die unbearbeitete Aufnahme liegt wie bisher in `_wav`.
  - Rückblenden (Folgentyp „Rückblende“) bekommen ein eigenes, leicht entrücktes Klangbild.
  - Leitmotive: Eine Musikdatei (.mp3, .wav, .m4a, .flac, .ogg, .aiff) unter `welten/audio/<welt>/_leitmotive/` mit dem Namen `strang-<Nr>`, `volk-<Nr>` (Volk der POV-Figur) oder `welt` läuft leise vor dem Titel und nach dem letzten Satz, ein- und ausgeblendet (höchstens 12 Sekunden).
  - Abschaltbar je Welt: Welt → Einstellungen → „Hörbuch-Klang“. Braucht ffmpeg; ohne ffmpeg bleibt alles wie bisher (Hinweis im Lauf).
- Audio-Prüfung nach jeder Vertonung: Lautheit, Spitzen, übersteuerte Stellen (Knackser), lange Stille über 4 Sekunden mit Zeitstelle (abgebrochenes Stück?) und Sprechtempo gegen die Textlänge (fehlen Stücke oder sind welche doppelt?). Auffälliges steht als Warnung im KI-Lauf und im JSON neben der MP3 (`klang`).
- Weltenbau-Varianten (neu): Welt → Einstellungen → „Weltenbau-Varianten“. Bei 2 oder 3 entwirft die KI aus einem Impuls (z. B. „neues Volk“) entsprechend viele deutlich verschiedene Vorschläge („Variante 1/2 …“). Varianten werden nie automatisch übernommen – du wählst unter „Vorschläge“ eine aus, die anderen derselben Runde gelten dann als verworfen (sie bleiben im Verlauf sichtbar). Scheitert eine Variante, kommen die übrigen trotzdem.
- Spoilerschutz: „Zeit & Reisen“ verriet den Namen eines geheimen (Backstage-)Orts, wenn er Start, Ziel oder Zwischenstation einer Reise war, und die Konsistenzprüfung nannte ihn in ihren Befunden. Jetzt gibt es einen geheimen Ort ohne Backstage schlicht nicht, in Befunden heißt er „einem verborgenen Ort“.
- Klarere Fehlermeldungen: Reise ohne Start oder Ziel → „Bitte Start und Ziel angeben“ statt „nicht gefunden“. Eine Welt aus einer neueren Evel-Version meldet „Bitte Story World aktualisieren (Einstellungen → Update)“ statt „Interner Fehler“.
- Qualität der Modelle: drei Warngrenzen nach echten Läufen nachgeschärft – Fallen für den Prüfer ab unter 8 (statt 6) von 10, Archivar-Genauigkeit ab unter 7 (statt 6), Konkretheit ab unter 5 (statt 4).
- Neue automatische Tests: Ende-zu-Ende über die Oberfläche (Spoilerschutz auf allen Seiten, Zeitreise, Kalendernamen, Reise- und Wissensregeln, Fehlerfälle, Ausfall der KI ohne halbe Änderungen), Hörbuch-Klang und Weltenbau-Varianten.

## 0.7.2 – Figuren einer Geschichte gehen nicht mehr verloren
- Fehler behoben: Legte der Planer neue Figuren falsch an (z. B. „ergänzen“ mit einer ausgedachten Nummer statt „anlegen“ – passiert vor allem bei kleinen lokalen Modellen), wurden sie stillschweigend übersprungen. Der Autor schrieb dann ohne Figurenliste („0 Figuren besetzt“), holte sich Figuren aus anderen Geschichten dazu (aus einer Geschichte zwischen zwei Personen wurden sechs) und schrieb alles als Erzähler.
  - Jetzt legt Evel solche Figuren, Orte und Jobs selbst richtig an; Verweise wie `@Iva` oder die ausgedachte Nummer zeigen danach auf den richtigen Eintrag. Gehört eine Nummer zu einem anderen Eintrag (z. B. Mara statt Iva), wird dieser nicht überschrieben.
  - Lässt sich eine Figur trotzdem nicht zuordnen, bekommt der Planer eine Korrekturrunde. Bleibt danach niemand übrig, wird die Einstiegsfigur besetzt – die Geschichte bricht nicht ab.
  - Der Autor bekommt die Besetzung samt Geschlecht und die Vorgabe, dass nur diese Figuren handeln und sprechen. In eigenständigen Geschichten sind ältere Folgen nur noch Hintergrundwissen, ihre Figuren treten nicht auf.
- Nichts doppelt: Schlägt eine KI eine Figur, einen Ort, ein Volk, eine Organisation, eine Technik, ein Genre, einen Kalender oder eine Sprache vor, die es schon gibt, werden die Lücken des vorhandenen Eintrags gefüllt statt ein zweiter angelegt (Orte mit anderem übergeordnetem Ort zählen als andere Orte).
- Der Archivar bekommt die Vorbereitung des Planers nicht mehr zu sehen – er hatte sie abgeschrieben und so z. B. einen Strang doppelt angelegt. Strang und Figuren der Folge stehen als „gibt es schon“ dabei.
- Wörtliche Rede im Erzähler-Absatz (z. B. „Sarn lächelt und sagt: „Du vergisst die zweite Lage.““): Nennt der Satz davor oder danach die Figur mit einem Redeverb („sagt Sarn“, „Iva antwortet:“), wird die Rede ein eigener Absatz dieser Figur – beim Schreiben einer neuen Folge und beim Erstellen der Hörspiel-Regie (dort als eigene Sprechblase). Ist die Figur nicht eindeutig, liest weiter der Erzähler. Schon gespeicherte Folgentexte bleiben unverändert; für eine vorhandene Folge in der Regie „Neu erstellen“ (die vorige Regie wird aufgehoben).
- Der Wunsch beim Erzeugen ist jetzt verbindlich für Handlung, Figuren und Ton (vorher nur „frei“). Der Prüfer kennt den Wunsch und meldet, wenn die Folge ihn verfehlt.
- Eigenständige Geschichte: Der Planer plant ausdrücklich eine Geschichte ohne Überleitung; das geplante Schlussbild kommt beim Autor an (vorher stand dort „None“). Das letzte Kapitel heißt immer „ende“.
- Regie-Editor: Eine Rede als eigene Sprechblase gilt nicht mehr als „für das Hörspiel umformuliert“.

## 0.7.1 – KI-Fehler werden repariert statt abzubrechen
- Fehler behoben: Schrieb ein Modell wörtliche Rede mitten in einen Erzähler-Absatz (z. B. „… Neben ihm steht Lena. [Lena] „Trennt eure Quellen.“ Andy nickte …“), wurde daraus keine eigene Sprechblase – der Erzähler las Lenas Satz mit bzw. Lena den Erzähltext. Jetzt wird jeder Sprecher-Tag mit Rede zu einem eigenen Absatz; Erzähltext davor, dazwischen („sagte sie“) und danach geht an den Erzähler. Gilt sofort auch für schon gespeicherte Folgen (Anzeige, Vorlesen, Vertonung, Regie, Export). Sauber formatierte Folgen bleiben unverändert. Hatte eine betroffene Folge schon eine Hörspiel-Regie, bitte die Regie neu erstellen.
- Regie-Editor mit Sprechblasen: Jeder Absatz besteht im Hörspiel aus Sprechblasen – je Blase eine Zeile mit Person, Stil und Sprechtext. Im Text stehen nur noch Geräusche (`<sigh>` …), keine eckigen Klammern. Steht doch eine Klammer im Text (`[warm]`, `[Lena]` – getippt oder von der KI-Regie), macht Evel daraus beim Speichern ohne KI eine neue Sprechblase dazwischen, mit eingetragener Person bzw. eingetragenem Stil. Bestehende Regien werden beim Öffnen genauso umgebaut – keine neue KI-Regie nötig.
  - Stil- und Personen-Leiste: Klick teilt die Sprechblase an der Cursorposition, die neue Blase bekommt diesen Stil bzw. diese Person. „＋ Sprechblase“ teilt ohne Änderung, „⤒ zusammenführen“ hängt eine Blase an die davor. „＋ neue Person …“ in der Personen-Auswahl legt einen Namen an, der noch nicht in der Folge vorkommt.
  - Die Hörspielfassung darf vom Lesetext abweichen; der Folgentext bleibt unverändert. Anhören, Takes und Zusammenfügen bleiben je Absatz.
- Neue Sprechblasen im Hörspiel: Steht im Sprechtext des Regie-Editors ein Sprecher-Tag (z. B. `[Lena] „Licht aus!“` oder `[Mara] Ja.`), wird das im Hörspiel eine eigene Sprechblase mit der Stimme dieses Sprechers – auch für Namen, die im Folgentext gar nicht vorkommen. `[Erzähler]` schaltet zurück; Erzähltext nach der Rede in Anführungszeichen spricht automatisch der Erzähler. Der lesbare Folgentext bleibt unverändert.
  - Neue Sprecher erscheinen unter „Vertonung über TTS-Server“ in der Besetzung (Stimme wählbar, sonst automatisch) und im Regie-Editor in der Spalte „Sprecher“ („+ Lena“). Neue Leiste „Sprecher“ im Editor fügt Tags per Klick ein. Stilwechsel bleiben klein geschrieben (`[warm]`), Sprecher groß.
  - Gilt beim Zusammenfügen, beim Anhören einzelner Absätze und bei neuen Takes. Im JSON-Export und im JSON neben der MP3 ist jede neue Sprechblase ein eigenes Segment mit Sprecher und Stimme (`hoerspiel_eigen`, `absatz` = Nummer des Absatzes im Folgentext).
- Fehler behoben: Lieferte ein Modell kaputtes JSON (häufig bei lokalen Modellen in LM Studio, z. B. „Extra data“ oder „Expecting ',' delimiter“), brach der KI-Lauf sofort ab – ohne Korrekturrunde und ohne dass die 2./3. Wahl einsprang.
- Jetzt gibt es bei jeder KI-Antwort immer einen Reparatur-Ablauf, Schritt für Schritt:
  1. **Evel repariert selbst** (ohne KI): Text nach dem JSON, Anführungszeichen mitten im Text, fehlende oder überzählige Kommas und Klammern, Zeilenumbrüche in Texten.
  2. **Korrekturrunde:** Klappt das nicht, bekommt dasselbe Modell die Fehlermeldung und soll sauberes JSON liefern.
  3. **Nächste Wahl:** Bleibt es kaputt, übernimmt die 2. bzw. 3. Wahl aus „Modelle je Aufgabe“ den ursprünglichen Auftrag.
- Gilt für Weltenbau, Lücken füllen, Impulse, Rückfragen, Vorlagen-Analyse, Hörspiel-Regie, Stil-Steckbrief und alle JSON-Schritte beim Erzeugen einer Folge (Planer, Prüfer, Archivar …). Auch ein Vorschlag, der nach der Korrekturrunde noch ungültig ist, geht jetzt an die nächste Wahl.
- Jeder Reparaturschritt steht im KI-Lauf und im Nachvollzug; die Format-Treue des Modells wird dabei mitgemessen. Erst wenn alle Wege scheitern, endet der Lauf mit Fehler – mit dem Hinweis, unter „Modelle je Aufgabe“ ein weiteres Modell einzutragen.

## 0.7.0 – Libra-TTS und Hörspiel-Regie
> **Wichtig – neue Zusatzfunktion mit größerem Download (optional, einmalig)**
> Evel bringt jetzt einen eigenen Sprach-Server für Hörspiele mit: **Libra-TTS** – Stimmen mit Sprechstilen und Geräuschen, offline auf deinem Rechner.
> Das Update selbst ist klein. Wer Libra einrichtet, lädt **einmalig ca. 1,3 GB auf einem Mac mit Apple-Chip, ca. 2 GB auf Windows/Intel-Mac (Prozessor), mit NVIDIA-Grafikkarte bis ca. 4 GB**.
> Quelle: Sprachmodell von Hugging Face (huggingface.co/Ekam/Libra-TTS), Python-Pakete von pypi.org (mit NVIDIA-Grafikkarte zusätzlich PyTorch von download.pytorch.org).
> Der Download startet erst, wenn du zustimmst: beim nächsten Start im Startfenster („J“) oder später unter **Einstellungen → TTS-Server → „Einrichten“**. Spätere Updates laden das nicht erneut.
> Danach ist Libra automatisch eingebunden: startet mit Evel, beendet sich mit Evel, steht unter TTS-Server bereit. Braucht Python 3.10 oder neuer. Evel funktioniert auch ohne.
- Evel bringt einen eigenen Sprach-Server mit: **Libra-TTS** (Ordner `zusatz/libra-tts`) – 8 Stimmen, Sprechstile wie „warm“, „sad“ oder „whispering“ und Geräusche wie `<sigh>`, `<laugh>` oder `<short pause>`. Läuft offline auf deinem Rechner.
- Einrichten: Beim ersten Start fragt das Startfenster, ob Libra eingerichtet werden soll (einmaliger Download, Größe und Quelle siehe oben; braucht Python 3.10 oder neuer). Alternativ Einstellungen → TTS-Server → „Einrichten“ oder `python3 -m story_world libra einrichten`. Wer ablehnt, wird nicht bei jedem Update erneut gefragt.
- Danach startet Libra automatisch mit Evel, beendet sich mit ihm und steht unter TTS-Server als „Libra-TTS (mitgeliefert)“ bereit. Archiviert man ihn dort, startet er nicht mehr.
- **Hörspiel-Regie:** Beim Vertonen über Libra legt die KI je Absatz Sprechstil und passende Geräusche fest – der Folgentext selbst bleibt unverändert. Stufe je Folge: aus, dezent (Standard) oder lebendig. Im Expertenmodus lässt sich die Regie ansehen und je Absatz ändern (Tags per Klick einfügen). Welches Modell die Regie macht, steht unter „Modelle je Aufgabe → Hörspiel-Regie“; ohne KI wird neutral vertont.
- Atmen: Evel setzt beim Erstellen der Regie selbst regelmäßig Atmer (`<breath>`), vor langen Sätzen und nach längeren Passagen – damit die Stimmen wie Menschen klingen. Bei Angst oder Aufregung einmal schweres Atmen.
- Stilwechsel mitten im Absatz: Die Regie wechselt die Sprechweise mit dem Inhalt – z. B. herzlich bei der Begrüßung, dokumentarisch bei Zahlen und Erklärungen, danach wieder herzlich. Im Editor per Klick auf `[documentary]`, `[warm]` … einfügbar.
- Sprechtext umformulieren: Im Regie-Editor dürfen Wörter angepasst oder Sätze umgebaut werden, damit es gesprochen gut klingt. Das gilt nur fürs Hörspiel – der lesbare Folgentext bleibt im Original. „↺ Original“ holt den Folgentext zurück.
- Tempo: Die KI setzt kein Tempo mehr, der Stil bringt sein Tempo mit. Wer im Editor selbst „slow“ oder „fast“ wählt, bekommt es genau so.
- Regie-Editor: Geräusche, Stilwechsel, Filter und „neu vertonen“ bleiben oben stehen, nur die Absätze scrollen. Jeder Sprechtext ist direkt änderbar. Jede Änderung wird sofort gespeichert.
- Einzelne Absätze anhören und neu aufnehmen: Im Regie-Editor hat jeder Absatz ▶ (anhören), 🔁 (neuer Take) und eine Take-Auswahl. Gesprochen wird nur dieser Absatz; alle Takes bleiben erhalten und lassen sich tauschen. Erst „Hörspiel zusammenfügen (MP3)“ setzt die gewählten Takes zur MP3 zusammen – ohne Bereits-Gesprochenes neu zu sprechen.
- Updates: Programm-Updates erneuern Libra mit; Python-Umgebung, Sprachmodell und `server.conf` bleiben unangetastet. Braucht eine neue Version zusätzliche Pakete, installiert der nächste Start sie nach.
- JSON-Export und das JSON neben der MP3 enthalten je Segment den Text mit den Geräusch-Tags (so wie gesprochen) sowie `stil` und bei Stilwechseln `teile`. In der Anzeige der Folge erscheinen die Tags nicht.
- Schon eingetragene eigene Server (z. B. ein selbst gestarteter Libra) werden automatisch auf Stile und Geräusche geprüft – kein erneutes „Prüfen“ nötig.

## 0.6.2 – Stil-Abgleich mit fremdsprachigem Vorbild
- Fehler behoben: Stammt das Vorbild aus einem Buch in einer anderen Sprache (z. B. die englische Ausgabe von „The Three-Body Problem“), wurde eine deutsche Folge trotzdem an Wortlänge, Wortvielfalt, Kommas und den deutschen „kleinen Wörtern“ gemessen. Das ergab unsinnige Abweichungen („‚die‘ häufiger“, Autorensignatur 20,99) und eine viel zu schlechte Stil-Treue.
- Evel erkennt jetzt die Sprache von Vorbild und Folge (auch bei schon gespeicherten Fingerabdrücken). Bei unterschiedlicher Sprache werden nur Satzbau, Rhythmus, Dialoganteil und Satzzeichen verglichen; der Abgleich sagt dazu, was nicht vergleichbar ist. „Auffällig oft benutzt“ entfällt dann.
- Auch die Stilziele für Planer, Autor und Lektor übernehmen aus einem fremdsprachigen Vorbild keine Wortlänge und Kommasetzung mehr.
- Bereits gemessene Folgen: unter „Stil-Abgleich“ über „vergleichen mit“ neu messen.

## 0.6.1 – Vertonung nicht doppelt starten
- Fehler behoben: Wurde „Neu vertonen“ zweimal kurz hintereinander gestartet (z. B. Doppelklick), liefen zwei Vertonungen derselben Folge gleichzeitig, schoben sich gegenseitig die Datei weg und brachen mit „No such file or directory“ ab.
- Jetzt läuft je Folge höchstens eine Vertonung; ein zweiter Start bekommt sofort den Hinweis „wird gerade schon vertont“. Der Knopf ist nach dem Klick gesperrt.

## 0.6.0 – Systemprüfung beim Start
- Beim ersten Start nach dem Entpacken (und nach jedem Update) prüft Evel, ob die Zusatzprogramme da sind: MP3-Encoder (lame oder ffmpeg) und auf dem Mac die Systemstimmen.
- Fehlt der MP3-Encoder, fragt das Startfenster, ob er automatisch installiert werden soll – Enter genügt. Mac: über Homebrew (`lame`), Windows: über winget (FFmpeg). Geht das nicht, steht im Fenster, was zu tun ist.
- Gefragt wird nur einmal je Version; danach erscheint nur ein kurzer Hinweis. Erneut prüfen und installieren: `python3 -m story_world system`.
- Mac-Startdatei prüft jetzt auch, ob Python 3.9 oder neuer vorhanden ist (wie schon unter Windows).
- Die Prüfung hält den Start nie auf: Ohne Encoder läuft alles wie gehabt, Vertonungen kommen dann als WAV/M4A.

## 0.5.0 – Vertonung als MP3
- Vertonungen (TTS-Server und macOS-Stimmen) werden als MP3 gespeichert – mit ausgefüllten ID3-Tags: Titel („Folge 3: …“), Album (Welt – Strang), Album-Interpret (Welt), Interpret (Stimmen), Tracknummer (Folgennummer), Jahr, Genre (Hörspiel/Hörbuch), Gruppierung (Genre der Folge), Sprache, Länge und Zusammenfassung als Kommentar. So sortieren Musik-Apps, Plex & Co. die Folgen richtig ein.
- Braucht `lame` oder `ffmpeg` auf dem Rechner (Mac: `brew install lame`). Fehlt beides, bleibt es wie bisher bei WAV bzw. M4A.
- Die WAV-Datei bleibt erhalten und liegt danach im Unterordner `_wav`; ältere MP3s wandern nach `_alt`.
- An der Folge heißt der Knopf jetzt „MP3 herunterladen“.

## 0.4.0 – Stil-Fingerabdruck
- Schreibstil: Eine Stimme „wie ein Autor“ kann jetzt ein Buch dieses Autors als Referenz bekommen (unter „👤 Mensch → Texte als Basis“ einfügen, als „fremd“ markieren, dann an der Stimme anhaken). Evel misst daraus den Stil-Fingerabdruck: Satzlänge, Rhythmus, sehr kurze und lange Sätze, Verschachtelung, Dialoganteil, Wortlänge, Wortvielfalt, Erzählzeit, Perspektive, Satzzeichen und die „kleinen Wörter“ (und, doch, noch …), an denen man Autoren erkennt – jeweils mit der Spanne, in der der Autor selbst schwankt. Gemessen wird per Code, ohne KI; der Buchtext geht nie an die Schreib-KI.
- Auch eigene Texte („wie Ralf“) und freigegebene Proben liefern einen Fingerabdruck (aus einer kurzen Probe nur geschätzt – das steht dann dabei).
- Planer, Autor und Lektor bekommen den Fingerabdruck als messbare Stilziele („im Schnitt 9 Wörter je Satz, Präteritum, dritte Person …“), der Prüfer ebenso.
- Jede neue Folge wird danach Merkmal für Merkmal mit dem Vorbild verglichen: an der Folge unter „Stil-Abgleich“ (Folge gegen Vorbild, normale Spanne, was abweicht, auffällig oft benutzte Wörter) und im KI-Lauf. Weicht sie deutlich ab, wartet sie auf deine Freigabe – abschaltbar unter Einstellungen → Diese Welt → Stil-Abgleich.
- Ältere Folgen lassen sich nachträglich messen, auch gegen eine andere Stimme („vergleichen mit“).
- „Wessen Stil ist das?“ auf der Seite Schreibstil: Text einfügen, Evel zeigt, welcher Stimme er am nächsten kommt.

## 0.3.0 – Mit ChatGPT-Abo anmelden
- Neuer KI-Anbieter „ChatGPT-Abo (Plus/Pro)“: Einstellungen → KI-Anbieter → „+ Anbieter hinzufügen“ → „Continue with ChatGPT“. Anmeldung im Browser, kein API-Schlüssel nötig; die Modelle werden danach automatisch geladen.
- Die KI-Anfragen zählen auf das Kontingent deines ChatGPT-Abos. Wie viel diese App nutzen darf, stellst du in ChatGPT ein (Einstellungen → Nutzung). Ist das Limit erreicht, springt die 2./3. Wahl der Aufgabe ein.
- Die Anmeldung erneuert sich selbst; „Abmelden“ beendet sie auch bei OpenAI. Die Zugangsdaten bleiben auf deinem Rechner.
- Neue README.

## 0.2.0 – Update abgesichert
- Wird ein Update hart unterbrochen (z. B. Stromausfall), stellt der nächste Start den vorherigen Stand automatisch wieder her und zeigt einen Hinweis.
- Braucht eine neue Version ein neueres Python, wird sie nicht installiert – mit verständlichem Hinweis statt eines kaputten Programms.
- Notfall-Rückweg: `python3 -m story_world update --zurueck` holt den Stand vor dem letzten Update zurück und nennt die passenden Welt-Sicherungen.
- Listen: Klick auf einen Spaltenkopf sortiert (auf-, absteigend, aus); Filterfeld über jeder Bereichsliste und über längeren Tabellen.
- Figuren: Vorname, Nachname und Geschlecht; die Liste zeigt Vorname, Nachname, Geschlecht und Volk. Bestehende Namen werden beim ersten Öffnen aufgeteilt (mit Sicherung).
- Familie & Beziehungen: Liste mit „Vorname Nachname → Vorname Nachname“, neue Felder Grund der Verbindung, Bruch (Weltzeit) und Grund des Bruchs; das Formular zeigt oben im Klartext, wer mit wem verbunden wird.
- Beziehungsnetz: In „Figuren“ und „Familie & Beziehungen“ per „◉ Netz“ umschalten. Familien liegen je in einem Kreis, weitere Beziehungen verbinden quer (gebrochene rot gepunktet). Bubbles mit Vor- und Nachname, Farbe = Volk; Klick öffnet Figur bzw. Beziehung, Ziehen verschiebt, Mausrad zoomt. Auf der Figurenseite zeigt „◉ Im Netz“ die Figur mit ihren Verbindungen.
- Schreibstil: Jede Stimme lässt sich einzeln exportieren („⇩ Exportieren“ an der Stimme) und über „⇧ Schreibstil importieren“ wieder einlesen – auch auf einem anderen Rechner. Vorhandene Stimmen werden nie überschrieben: Ist der Name schon vergeben, bekommt die importierte Stimme eine Ziffer („Leise 2“). Probe-Audio gehört zum Rechner und wird dort neu erzeugt.
- Geschichte wählen: Oben steht der Creator (Grundlage wählen: Planer, bestehende Geschichte oder neues Genre, dann Einstellungen und „Folge erzeugen“). Darunter die Geschichten als sortier- und filterbare Liste; ein Klick öffnet ein Fenster mit Inhalt, Figuren, Orten, letzter Folge und „So geht es weiter“ – und „Davon eine weitere Folge“. Genres ebenfalls als Liste darunter.
- Neue Welt aus einem Buch oder einer Geschichte (Datei): wählbar „Welt damit starten“ (Welt darf wachsen) oder „Fortsetzung“ (Welt bleibt beim Buch, Folgen setzen am Ende an) und „im Genre bleiben“ oder „Genre frei“. Die KI liest die Vorlage abschnittsweise ein und erstellt einen Steckbrief (Genre, Zusammenfassung, Stand am Ende, offene Fäden, Haupthandlung). Modus und Genre gelten in jedem KI-Aufruf der Welt; bei festem Genre ist es im Creator gesperrt.

## 0.1.0 – Update-Knopf
- Einstellungen → Update: neue Versionen direkt von Codeberg laden und installieren.
- Nur Programmdateien werden ersetzt; Welten, Einstellungen, Profile, Stimmen, Texte und Exporte bleiben unberührt.
- Alte Programmdateien landen in `_old/update-…`, nichts wird gelöscht. Bei einem Fehler wird der alte Stand wiederhergestellt.
- Nach dem Neustart: Hinweis, was neu ist und welche Welten auf ein neues Datenbankschema gebracht wurden (mit Sicherung).
