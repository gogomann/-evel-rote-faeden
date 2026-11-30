# Datenmodell (SQLite)

SQLite ersetzt PostgreSQL auf Wunsch des Nutzers. Basisschema in `story_world/schema.sql` (Version 1), Erweiterungen in `story_world/migrations.py` (Version 2, über `PRAGMA user_version`).

- `peoples`: id, name, herkunft, koerper_regeln, kultur, kalender_id, status
- `calendars`: id, volk_id, name, umrechnung_zu_master, jahres_zyklus_namen
- `characters`: id, name, volk_id, status (lebt\/tot\/unbekannt), ort, stimme_id
- `locations`: id, name, ebene, entfernung_zu_anderen
- `threads`: id, ebene (makro\/meso\/mikro), ort_id, pov_id, cursor_weltzeit
- `episodes`: id, release_nr, thread_id, welt_start, welt_ende, typ, text, ende_uebergabe
- `events`: id, weltzeit, ort_id, beteiligte, ergebnis, skala, ursache_event_id
- `knowledge`: id, figur_id, inhalt, seit_weltzeit, quelle, status (wahr|geglaubt|geruecht|irrtum)
- `mysteries`: id, beschreibung, wahrheit (verborgen), status (offen|angedeutet|bestaetigt|aufgeloest), saat_folge, max_folgen
- `codes`: id, volk_id, art, bedeutung, erscheinungen (Liste), aufgeloest
- `ripples`: id, quell_event_id, zielstrang_id, fruehestens_weltzeit, wirkung, erledigt
- `world_rules`: id, regel, kategorie

## Ergänzungen Version 2
- Alle Kanontabellen: `created_by` (nutzer|ki|system), `visibility` (offen|backstage)
- `peoples`: + signs, goals, relations, development (vollständiger Steckbrief laut WELT_REGELN.md)
- `characters`: + role, description · `locations`: + kind, parent_id, description · `threads`: + title, premise, status · `events`: + title, description, important
- `languages`: id, name, people_id, description, sound, script
- `impulses`: Eingaben des Nutzers (Grundideen, Informationsstränge, Wünsche) mit Status
- `proposals`: KI-Vorschläge als JSON-Operationen (anlegen | ergaenzen), Status offen|uebernommen|verworfen
- `audit_log`: Änderungsprotokoll (wer, was, backstage-markiert)
- `world_meta`: Name und Beschreibung der Welt

## Ergänzungen Version 3
- `technologies`: id, name, kind, description, rules (Regeln & Grenzen), cost (Preis/Risiko), people_id, location_id, first_world_time
- `episodes`: type zusätzlich `vorausblick`; + title, perspective_of_episode_id (dieselbe Geschichte aus anderem Blickwinkel)
- `world_meta` `setting.auto_uebernehmen`: KI-Vorschläge automatisch übernehmen (Standard: ja)

## Ergänzungen Version 6
- Maßstab Atom … Galaxie (`service.MASSSTAB`, Beschreibung in ZEIT_UND_STRAENGE.md)
- `locations.kind`: räumliche Maßstab-Stufen ab Wohnung + mond, dorf, station, schiff, sonstiges; `level` folgt aus `kind`;
  `parent_id` muss auf einen größeren Ort zeigen (keine Kreise)
- `threads`, `events`: + massstab (Ebene bzw. Skala folgt daraus)
- Migration: Regionen direkt in einem System → `systembereich` (makro), protokolliert im audit_log

## Ergänzungen Version 7
- `organizations` (Firmen & Organisationen): name, kind, location_id (Sitz), people_id, description
- `jobs` (Jobs & Laufbahn): character_id, title, organization_id, location_id, from_world_time, to_world_time, description
- `character_relations` (Familie & Beziehungen): „character_id ist kind von other_id“, since_world_time, description
- `characters`: + location_id (Lebt in) · `peoples`: + home_location_id (Heimat)
- Ansichten: Ort-Dossier (alles im Ort und seinen Unterorten), Figur-Dossier (Laufbahn, Familie, Firmen, Stränge, Erwähnungen, Wissen)

## Ergänzungen Version 8
- `episodes`: + summary, status (fertig|entwurf), word_count, plan (backstage), check_report (backstage), run_id, created_at
- Text im Format `[Sprecher] Text` je Absatz; Segmente werden beim Lesen daraus erzeugt

## Ergänzungen Version 9
- `calendars`: + epoch, year_length, cycles_per_year, year_names (Umrechnung Master-Weltzeit → Jahres-/Zyklusnamen)
- `technologies`: + speed (Entfernungseinheiten je Weltzeit-Einheit), prep_time
- `distances` (pflegbar, ersetzt die alte, weiter vorhandene `location_distances`): from/to, distance, note
- `pronunciations` (Aussprache-Lexikon): term, spoken, note
- `episodes`: + metrics (Kanon-Score, Erzähler-Hinweise, Code-Wiederholungen), audio_path; Status zusätzlich `freigabe`
- `news_sources`, `news_items` (RSS/Atom, Dubletten über guid)

## Ergänzungen Version 10
- `genres`: name, description, rules, tension, taboos, tone, age_rating (Vorlagen: Science-Fiction, Krimi, Horror,
  Grusel für Kinder, Abenteuer, Drama, Komödie, Märchen); `threads.genre_id`, `episodes.genre_id`
- Einstellung `standard_genre`; `world_meta.nutzer_id` = Mensch, der die Welt zuletzt genutzt hat
- Erzählprofile liegen außerhalb der Welten in `story_world.profiles.json` (Interviewantworten, Nachfragen, Profilfelder)

## Ergänzungen Version 11
- `episodes.age_rating`: vom Autor beim Erstellen festgelegte Altersfreigabe
- `episodes.metrics.warnungen` / `warn_arten`: Tabu- und Altersfreigabe-Warnungen des Prüfers (blockieren nichts;
  Details nur mit reveal, sonst nur `warn_anzahl`)

## Ergänzungen Version 13 (Nachvollzug)
- `run_events`: Entscheidungsprotokoll je KI-Lauf – run_id, call_id (→ `ai_calls`, die gestellte Frage), phase
  (auftrag, szenario, planer, vorbereitung, autor, pruefer, lektor, speichern, archivar, bewertung, freigabe,
  weltentwicklung, uebernahme, abbruch), art (gewichtung, frage, bewertung, pruefung, eingriff, weiterleitung,
  korrektur, ersatzmodell, entscheidung, warnung, fehler), titel, eingaben/ergebnis (JSON), regel, ausgang
  (info, ok = weitergeleitet, warnung, eingriff, mensch = wartet auf/kam von dir, fehler), backstage, sekunden
- `audit_log.run_id`: aus welchem Lauf eine Änderung an der Welt kam
- Läufe von vor Version 13 werden beim Ansehen aus `steps`, `scenario_sets`, `episodes.check_report`/`metrics` und
  `ai_calls` zusammengesetzt (`nachvollzug.modus = "rekonstruiert"`, Lücken in `nachvollzug.fehlt`)

## Ergänzungen Version 14 (Stimmen)
- `threads.stimme_id`, `episodes.stimme_id`: Stimme (virtueller Autor) je Geschichte bzw. mit der die Folge geschrieben wurde
- Einstellung `stimme`: Welt-Standard; Vorrang Folge > Geschichte > Welt
- Stimmen liegen außerhalb der Welten in `story_world.stimmen.json` (0600): name, art (autor · mensch · frei), vorbild,
  profil_id + texte (eigene Texte als Basis), steckbrief, regler (-2 … +2), hinweise, probe (+ freigegeben), messwerte
  (Satzlänge, Dialoganteil, Wortlänge, Absatzlänge aus eigenen Texten oder freigegebener Probe), proben_archiv

## Ergänzungen Version 15 (Herkunft eingelesener Texte)
- `impulses.besitzer` (Profil-ID), `impulses.quelle_text` (Text-id), `impulses.fremd` (Text eines anderen Autors),
  `impulses.content_verborgen`: Inhalt nach Import von einem fremden Profil – die KI nutzt ihn, die Oberfläche zeigt ihn nicht
- Profil-Text: `fremd`, `autor` (fremder Text ist nie Stilprobe und nie Basis einer Stimme – ab 0.4.0 aber als Referenz eines Vorbilds messbar)
- Stimme: `basis` {owner, owner_name, anker, referenz, verborgen, quelle} – Stilanker und Maßstab-Auszug aus einem Welt-Export

## Ergänzungen Version 16 (Form)
- `episodes.form`: `folge` (Folge der Reihe) oder `geschichte` (eigenständig, für Hörer ohne Vorwissen; trotzdem Kanon)

## Ergänzungen Version 17 (Figuren & Beziehungen)
- `characters`: + first_name (Vorname), last_name (Nachname), gender (weiblich|männlich|divers|anderes).
  `name` bleibt der Anzeige-/Rufname, den Prompts und Erwähnungen nutzen; leer = „Vorname Nachname“. War er genau
  „Vorname Nachname“, zieht er bei Änderungen durch den Nutzer mit (nicht beim Lückenfüllen der KI).
  Migration: bestehende Namen → erstes Wort Vorname, Rest Nachname.
- `character_relations`: + reason (Grund der Verbindung), ended_world_time (Bruch seit, leer = besteht), break_reason (Grund des Bruchs)
- Verweise auf Figuren zeigen „Vorname Nachname“.

## Ergänzungen Version 18 (Aussprache-Lexikon)
- `pronunciations`: + variants (Schreibvarianten, je Zeile/Komma), ignore_case (0/1), language (z. B. en, en-GB),
  ipa (Lautschrift). Im Lesetext bleibt immer die Originalschreibweise; ersetzt wird nur beim Vertonen.
  macOS und TTS-Server ohne SSML: term/Varianten → spoken. Azure/Google: mit IPA `<phoneme>`, mit Sprache `<lang>`
  (Azure nur bei Multilingual-Stimmen, sonst IPA bzw. spoken). Der JSON-Export enthält alle Felder unter `aussprache`.

## Ergänzungen Version 23 (Zeitachse – zeit.py)
- `zeitstaende`: id, tabelle, eintrag_id, ab (Master-Weltzeit), feld, wert (JSON), anlass, event_id, visibility, created_by,
  created_at; eindeutig je (tabelle, eintrag_id, feld, ab). „Ab Weltzeit X gilt Feld = Wert.“ Die Spalten eines Datensatzes
  sind sein Grundstand. Lebensspanne über feld `_existiert` (true = beginnt, false = endet; ohne Eintrag: gab es schon immer).
- Mit Zeitachse: characters, character_relations (Figur/Bezugsfigur fest), jobs (Figur fest), locations, peoples,
  organizations, technologies, languages, mysteries, codes.
- `characters`: + status (Zustand: lebt | verschollen | tot | unbekannt).
- Überführt (und nicht mehr gelesen): jobs.from/to_world_time, character_relations.since/ended_world_time + break_reason,
  technologies.first_world_time → Lebensspanne; character_status_history → Zeitstand „status“, character_presence →
  Zeitstand „location_id“ (Ende = Ort leer). Alte Tabellen bleiben als alt_v22_character_status_history /
  alt_v22_character_presence, alte Spalten unverändert erhalten.
- KI-Operation `zeitstand` (tabelle, id oder "@ref", ab, felder, anlass, ereignis); `anlegen` darf "ab"/"bis"/"bis_anlass" tragen.

## Vorlage (world_meta `vorlage`, JSON)
- titel, autor, modus (`start`|`fortsetzung`), genre_modus (`fest`|`frei`), genre_id, datei, zeichen, status
  (`liest`|`fertig`|`analyse_fehlt`|`fehler`), zusammenfassung, ton, ende, offene_faeden, strang_id, importiert
- `vorlage.prompt_block` geht in jeden KI-Aufruf der Welt; `genres.resolve` erzwingt bei `fest` das Genre der Vorlage.

## Texte als Basis (außerhalb der Welten)
- Profil-Eintrag `texte` / `texte_archiv`: id, titel, quelle, zeichen, woerter, erstellt, stil (Stilprobe ja/nein),
  eingelesen [{welt, am, teile}]; der Text selbst liegt in `profile_texte/<profil-id>/<text-id>.txt` (0600)
- Beim Einlesen entsteht je Abschnitt ein Impuls der Art `text` in der Welt

## Hinweise
- Weltzeit immer als Zahl. Darstellung in Volkskalender-Namen nur bei Ausgabe.
- Backstage-Tabellen (mysteries.wahrheit) nicht an den Nutzer ausgeben, außer auf Wunsch.
- Vektor-DB speichert Folgen-Zusammenfassungen und Fakten für Retrieval.

## Ergänzungen 0.9.0 (Parallelwelten, kein neues Datenbankschema – parallelwelt.py)
- Parallelwelt = Kopie der Welt-Datei. `world_meta` `abzweig` (JSON, nur in der Kopie): von (Slug der Urwelt), von_name, am,
  stand {tabelle: höchste id beim Abzweigen – alles darüber ist neu}, regeln [gewählte Kategorien], uebergeben {tabelle: [ids]},
  zuordnung {threads|episodes: {id hier: id in der Urwelt}}
- Übernahme Bestand: ein Vorschlag (proposals) in der Urwelt mit „anlegen“-Operationen (ref „tabelle:id“), payload.herkunft
- Übernahme Geschichte: Folge in der Urwelt mit status „freigabe“; `metrics.uebernahme` {von, von_name, folge, nr, vorschlag,
  widersprueche (nur mit Backstage), geprueft, offen {strang, typ, welt_ende, raetsel_status, codes_verwendet, ripples}} –
  „offen“ wird bei der Freigabe angewendet und durch „angewendet“ ersetzt; plan._parallelwelt nennt die Herkunft

## Ergänzungen 0.4.0 (Stil-Fingerabdruck, kein neues Datenbankschema)
- Stimme: `referenz_texte` (nur art „autor“): Texte des Profils – auch fremde, z. B. ein eingelesenes Buch des Vorbilds –,
  die nur gemessen werden. Sie gehen nie als Vorlage an die Schreib-KI; für den Steckbrief höchstens kurze Analyse-Auszüge.
- Stimme: `fingerabdruck` {version, quelle, titel, woerter, abschnitte, erstellt, werte {merkmal: {mittel, streuung}},
  funktionswoerter {wort: {mittel, streuung}}, delta {mittel, streuung}, wortschatz {wort: je 1000}} – nur Kennzahlen.
  Quelle in dieser Reihenfolge: eigene Texte → Referenztexte → freigegebene Probe → mitgebrachter Maßstab (Import).
  Stimmen von vorher werden beim ersten Laden einmal nachgemessen.
- `episodes.metrics.stilbericht` {wert 0–100, urteil passt · auffaellig · stark · zu_kurz, satz, merkmale [{id, label, folge,
  vorbild, spanne_text, z, urteil, satz}], auffaellige_woerter, quelle, stimme}; `episodes.metrics.freigabe_gruende` [Text]
- Qualitätstest `stil_treue` (0–100, höher ist besser, Grenze 50)
- Welt-Einstellung `stil_anhalten`: `stark` (Folge mit deutlicher Stil-Abweichung wartet auf Freigabe) · `nie` (nur anzeigen)
