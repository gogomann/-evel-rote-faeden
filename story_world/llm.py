"""KI-Weltenbauer: erzeugt aus Impulsen, Lücken und Einschub-Wünschen Vorschläge.

Welche Modelle genutzt werden, steht je Aufgabe in den Einstellungen (providers.py) – mit 2. und 3. Wahl als Ausweich.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from . import providers, quality, runs, service

ROOT = Path(__file__).resolve().parent.parent
CONTEXT_FILES = ("WELT_REGELN.md", "ERZAEHLREGELN.md", "ZEIT_UND_STRAENGE.md", "OFFENE_PUNKTE.md")


class LLMError(RuntimeError):
    pass


def _schema_description() -> str:
    from . import zeit
    lines = []
    for table, cfg in service.ENTITIES.items():
        parts = []
        for column, label, ftype, required, secret in cfg["fields"]:
            spec = f"{column} ({label}; {ftype}{'; Pflicht' if required else ''}{'; GEHEIM' if secret else ''})"
            parts.append(spec)
        lines.append(f"- {table} [{cfg['label']}]: " + ", ".join(parts))
    fixed = "; ".join(f"{t}: {', '.join(sorted(f))} bleiben fest" for t, f in zeit.TABELLEN.items() if f)
    lines.append(f"ZEITACHSE (\"zeitstand\", \"ab\"/\"bis\") für: {', '.join(zeit.TABELLEN)} – alle Spalten "
                 f"außer ({fixed}); Lebensspanne über \"existiert\": true/false.")
    return "\n".join(lines)


SYSTEM_PROMPT = """Du bist der Weltenbauer einer fortlaufenden Sci-Fi-Welt (Hörbuch/Lesestoff, Deutsch).
Der Nutzer ist Hörer und will überrascht werden. Er liefert Grundideen und Impulse; du entwickelst die Welt
und füllst Lücken – stimmig, glaubwürdig, hoffnungsvoll im Ton (an Star Trek angelehnt, für Erwachsene).

VERBINDLICH:
1. Die Projektdokumente und der bestehende Kanon sind fixiert. Nichts davon widersprechen.
   Vorhandene Werte niemals ändern – nur Neues anlegen oder LEERE Felder ergänzen.
   ZEIT: Die Felder eines Datensatzes sind sein GRUNDSTAND (wie er beginnt); "verlauf" listet, was ab welcher Weltzeit
   anders gilt. Verändert sich etwas im Lauf der Zeit – eine Figur wird verwandelt (Mensch → Vampir/Halbfee), stirbt
   oder heißt anders, ein Ort wird umgebaut oder umbenannt (Dorfplatz → Paradeplatz → Parkplatz), eine Beziehung
   zerbricht, eine Firma zieht um –, ist das KEIN Widerspruch und keine Rückfrage wert: Lege einen Zeitstand an
   ({"aktion": "zeitstand", …} mit "ab" = Weltzeit, ab der es gilt). Wer zu einer Zeit über den Eintrag spricht,
   kennt nur den Stand von damals. Beginn und Ende (Geburt/Tod, Gründung/Auflösung, Beziehung beginnt/endet) als
   "ab"/"bis" beim Anlegen oder als Zeitstand mit "existiert": true/false.
2. Impulse des Nutzers sind verbindliche Fakten. Baue sie ein und entwickle sie weiter.
3. Weltzeit ist immer eine Zahl im Master-Kalender. In Texten nie Tageszahlen nennen.
4. Wissen ohne normale Erreichbarkeit braucht eine Quelle. Keine zusätzlichen Kommunikationsgrenzen erfinden.
5. Neue Völker bekommen einen vollständigen Steckbrief inkl. Kalender und körperlicher Folgeregeln.
6. Geheimnisse (Rätselwahrheiten, Code-Bedeutungen, verborgene Hintergründe, spätere Wendungen) gehören
   in Datensätze mit "sichtbarkeit": "backstage" bzw. in GEHEIM-Felder. Der Nutzer sieht sie nicht.
7. "zusammenfassung" ist für den Nutzer: 1–3 Sätze, was neu ist – OHNE Geheimnisse oder Auflösungen.
8. Lieber wenige, gut durchdachte Elemente als viele flache. Keine reinen Bösewichte.
9. Jede Technik und jedes Phänomen (Antriebe, Wurmlöcher, Türen …) bekommt einen Eintrag in "technologies"
   mit Regeln & Grenzen, damit spätere Geschichten darauf zurückgreifen können.
10. Rückfragen nur, wenn eine Entscheidung wirklich beim Nutzer liegt – sie halten den Vorschlag zur Freigabe an.
    Jede Rückfrage bekommt 2–3 klar verschiedene Antwortmöglichkeiten (A, B, C); der Nutzer kann stattdessen frei
    antworten. Formuliere Rückfragen und Antwortmöglichkeiten spoilerarm.
11. Maßstab laut ZEIT_UND_STRAENGE.md: Ein Ort liegt immer in einem größeren Ort (parent_id). Die Ebene folgt
    aus Art bzw. Maßstab. Fehlen Zwischenstufen (z. B. Spiralarm), lege sie bei Bedarf an.

ANTWORTE AUSSCHLIESSLICH MIT EINEM JSON-OBJEKT:
{
  "zusammenfassung": "...",
  "operationen": [
    {"aktion": "anlegen", "tabelle": "<tabelle>", "ref": "kurzname", "sichtbarkeit": "offen|backstage",
     "felder": {"<spalte>": "<wert>"}},
    {"aktion": "ergaenzen", "tabelle": "<tabelle>", "id": <bestehende id>, "felder": {"<leere spalte>": "<wert>"}},
    {"aktion": "zeitstand", "tabelle": "<tabelle>", "id": <bestehende id oder "@kurzname">, "ab": <Weltzeit>,
     "felder": {"<spalte>": "<neuer wert>"}, "anlass": "warum (kurz)", "ereignis": <optional id oder "@kurzname">}
  ],
  (bei "anlegen" optional "ab": <Weltzeit Beginn>, "bis": <Weltzeit Ende>, "bis_anlass": "warum es endet")
  "rueckfragen": [{"frage": "nur bei echtem Widerspruch zu fixierten Regeln, sonst leere Liste",
                   "optionen": ["Möglichkeit A", "Möglichkeit B", "Möglichkeit C"]}]
}
Verweise (ref:-Spalten) auf bestehende Datensätze per numerischer id, auf in DIESEM Vorschlag angelegte per "@kurzname".
Ein Datensatz muss angelegt sein, bevor ein anderer per "@kurzname" auf ihn verweist.
Nur diese Tabellen und Spalten sind erlaubt:
"""


def _read_context_docs(conn: sqlite3.Connection | None = None) -> str:
    """Projektdokumente. Bei Welten aus einer Vorlage (Buch) entfällt WELT_REGELN.md – sie beschreibt die Beispielwelt."""
    parts = []
    skip = set()
    if conn is not None:
        from . import vorlage
        if vorlage.get(conn):
            skip.add("WELT_REGELN.md")
    for name in CONTEXT_FILES:
        if name in skip:
            continue
        path = ROOT / name
        if path.exists():
            parts.append(f"===== {name} =====\n{path.read_text(encoding='utf-8')}")
    return "\n\n".join(parts)


def build_messages(conn: sqlite3.Connection, task: str) -> list:
    from . import vorlage
    canon = json.dumps(service.canon_snapshot(conn), ensure_ascii=False, separators=(",", ":"))
    user = (
        f"{vorlage.world_header(conn)}\n\n"
        f"PROJEKTDOKUMENTE:\n{_read_context_docs(conn)}\n\n"
        f"AKTUELLER KANON (JSON, inkl. backstage; Felder = Grundstand, \"verlauf\" = Zeitstände):\n{canon}\n\n"
        f"{_zeit_hinweis(conn)}"
        f"AUFTRAG:\n{task}"
    )
    return [
        {"role": "system", "content": SYSTEM_PROMPT + _schema_description()},
        {"role": "user", "content": user},
    ]


def _zeit_hinweis(conn: sqlite3.Connection) -> str:
    """Wo die Welt zeitlich steht – damit Zeitstände und Ereignisse eine passende Weltzeit bekommen."""
    from . import zeit
    span = zeit.bereich(conn)
    latest = conn.execute("SELECT MAX(world_time) FROM events").fetchone()[0]
    parts = []
    if latest is not None:
        parts.append(f"späteste Weltzeit eines Ereignisses: {latest:g}")
    if span.get("jetzt") is not None:
        parts.append(f"Zeit-Cursor (Gegenwart der Stränge): {span['jetzt']:g}")
    return ("WELTZEIT: " + "; ".join(parts) + "\n\n") if parts else ""


def impulse_content(impulse: dict) -> str:
    """Inhalt für die KI – auch wenn er nach einem Import verborgen liegt (Text eines anderen Autors)."""
    return impulse.get("content_verborgen") or impulse.get("content") or ""


def impulse_task(impulse: dict) -> str:
    if impulse["kind"] == "nachricht":
        return (
            "Dies ist eine Nachricht aus der realen Welt. Arbeite sie laut ERZAEHLREGELN.md im Untergrund der "
            "Story-Welt ein: Übertrage ihren Kern in die Welt, statt sie nachzuerzählen, sodass das Wissen darin "
            "beim Hören mitschwingt. Halte den Bezug zur realen Nachricht als backstage-Datensatz fest "
            "(z. B. Weltregel der Kategorie 'Nachrichtenquelle').\n"
            f"Titel: {impulse['title']}\n{impulse_content(impulse)}"
        )
    if impulse["kind"] == "text":
        return (
            "Dies ist ein Abschnitt aus einem Text des Nutzers, der als GRUNDLAGE der Welt dient. Übernimm daraus, was "
            "für die Welt gilt: Figuren, Völker, Orte, Technik, Ereignisse, Weltregeln, Wissen, Stränge, Rätsel. "
            "Was schon im Kanon steht, nur ergänzen (per 'ergaenzen' mit id), nicht doppelt anlegen. Erfinde nichts "
            "Wesentliches hinzu; fülle nur, was zum Verständnis nötig ist. Der Text läuft in der Zeit vorwärts: Hat sich "
            "seit dem Kanon etwas verändert (Figur verwandelt oder gestorben, neuer Name, Ort umgebaut, Beziehung "
            "zerbrochen), ist das KEIN Widerspruch – lege per 'zeitstand' an, ab welcher Weltzeit es gilt (passend zu "
            "den Ereignissen dieses Abschnitts, meist nach der spätesten Weltzeit im Kanon). Nur einen ECHTEN Widerspruch "
            "(beides kann nicht zur selben Zeit stimmen) nennst du unter 'rueckfragen', ohne etwas zu überschreiben. "
            "Enthält der Abschnitt kein neues Weltwissen, antworte mit leerer Operationsliste.\n"
            f"Titel: {impulse['title']}\n{impulse_content(impulse)}"
        )
    return (
        f"Arbeite diesen Impuls des Nutzers in die Welt ein (Art: {impulse['kind']}).\n"
        f"Titel: {impulse['title']}\n{impulse_content(impulse)}\n\n"
        "Lege an, was nötig ist, damit daraus erzählbares Material wird (Orte, Figuren, Völker, Stränge, "
        "Ereignisse, Wissen, Rätsel, Codes), und ergänze dabei berührte Lücken."
    )


def gaps_task(conn: sqlite3.Connection, table: str | None = None, row_id: int | None = None) -> str:
    items = service.gaps(conn, reveal=True)["items"]
    if table:
        items = [i for i in items if i["table"] == table and (row_id is None or i["id"] == row_id)]
    if not items:
        raise service.ValidationError("Keine Lücken gefunden.")
    items = items[:25]
    lines = [f"- {i['table']} id={i['id']} ({i['title']}): {', '.join(i['missing'])}" for i in items]
    return ("Fülle diese Lücken per 'ergaenzen' stimmig zum Kanon. Lege nur dann neue Datensätze an, wenn eine "
            "Lücke es erfordert (z. B. fehlender Kalender).\n" + "\n".join(lines))


def einschuebe_task(anzahl: int = 6, hinweis: str = "") -> str:
    anzahl = max(1, min(int(anzahl or 6), 15))
    return (
        f"Lege {anzahl} neue Einschübe in der Tabelle 'snippets' an (Sammelsurium). Das sind kleine, eigenständige "
        "Bausteine, die beim Planen eingestreut werden, wenn in einem Zeitraum zu wenig passiert – z. B. Begegnungen, "
        "Alltag, Socializing, ein Stück Wissen, Atmosphäre, eine Nebenfigur, ein kleines Rätselhäppchen. "
        "Es gibt keine festen Regeln: abwechslungsreich, passend zum Kanon, jeder Einschub für sich verständlich. "
        "Verknüpfe optional mit thread_id, location_id oder people_id. status = 'offen'."
        + (f"\nWunsch des Nutzers: {hinweis.strip()}" if hinweis and hinweis.strip() else "")
    )


_DECODER = json.JSONDecoder(strict=False)  # erlaubt Zeilenumbrüche/Tabs mitten in Texten


def _missing_closers(s: str) -> str | None:
    """Klammern, die am Ende fehlen ("}" bzw. "]"), in der richtigen Reihenfolge. None, wenn der Text mitten in einer
    Zeichenkette endet oder die Klammern nicht zusammenpassen – dann ist nichts sicher zu ergänzen."""
    stack, in_string, escaped = [], False, False
    for ch in s:
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
        elif ch == '"':
            in_string = True
        elif ch in "{[":
            stack.append("}" if ch == "{" else "]")
        elif ch in "}]":
            if not stack or stack.pop() != ch:
                return None
    return None if in_string or not stack else "".join(reversed(stack))


def _repair_json(s: str) -> tuple:
    """Stufe 1 der Reparatur (Code, ohne KI): typische Formfehler lokaler Modelle beheben.
    Gibt (Objekt, Liste der Korrekturen) oder (None, Korrekturen), wenn es nicht sicher zu reparieren ist."""
    fixes = []
    for _ in range(300):
        try:
            data, stop = _DECODER.raw_decode(s)
        except json.JSONDecodeError as exc:
            pos, msg = exc.pos, exc.msg
            if pos >= len(s.rstrip()):  # Text endet, bevor das Objekt zu ist: fehlende Klammern am Ende ergänzen
                closers = _missing_closers(s)
                if closers is None:
                    return None, fixes
                s = s.rstrip().rstrip(",") + closers
                fixes.append("fehlende Klammer am Ende ergänzt")
                continue
            if msg == "Expecting ',' delimiter" and s[pos:pos + 1] in ('"', "{", "["):
                s = s[:pos] + "," + s[pos:]  # zwei Werte ohne Komma dazwischen
                fixes.append("fehlendes Komma ergänzt")
                continue
            if msg == "Expecting ',' delimiter" and s[pos:pos + 1] in ("}", "]"):
                s = s[:pos] + s[pos + 1:]  # Klammer zu viel oder falsche Klammer
                fixes.append("überzählige Klammer entfernt")
                continue
            if msg in ("Expecting ',' delimiter", "Expecting ':' delimiter"):
                quote = s.rfind('"', 0, pos)  # Anführungszeichen mitten im Text hat den Text zu früh beendet
                if quote <= 0 or s[quote - 1] == "\\":
                    return None, fixes
                s = s[:quote] + '\\"' + s[quote + 1:]
                fixes.append("Anführungszeichen im Text maskiert")
                continue
            if msg in ("Expecting property name enclosed in double quotes", "Expecting value") \
                    or msg.startswith("Illegal trailing comma"):
                k = pos if s[pos:pos + 1] == "," else pos - 1  # ab Python 3.13 zeigt pos direkt auf das Komma
                while k >= 0 and s[k] in " \t\r\n":
                    k -= 1
                if k >= 0 and s[k] == ",":
                    s = s[:k] + s[k + 1:]
                    fixes.append("überzähliges Komma entfernt")
                    continue
            return None, fixes
        if not isinstance(data, dict):
            return None, fixes
        if s[stop:].strip():
            fixes.append("Text nach dem JSON-Objekt ignoriert")
        try:
            json.loads(s[:stop])
        except ValueError:
            fixes.append("Zeilenumbrüche in Texten zugelassen")
        return data, list(dict.fromkeys(fixes))
    return None, fixes


def _extract_json(text: str, notes: list | None = None) -> dict:
    """JSON-Objekt aus der Antwort. Was der Code dabei reparieren musste, landet in notes."""
    text = (text or "").strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else text
        text = text.rsplit("```", 1)[0]
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise LLMError("Antwort enthielt kein JSON-Objekt.")
    try:
        return json.loads(text[start:end + 1])
    except ValueError as exc:
        first = exc
    data, fixes = _repair_json(text[start:])
    if data is None:
        raise LLMError(f"Antwort war kein gültiges JSON: {first}")
    if notes is not None:
        notes.extend(fixes)
    return data


REPAIR_PROMPT = ("Deine Antwort war kein gültiges JSON ({fehler}). Antworte erneut mit genau EINEM vollständigen "
                 "JSON-Objekt – ohne Text davor oder danach, ohne Kommentare. Anführungszeichen innerhalb von Texten "
                 "als \\\" schreiben oder „…“ verwenden.")


def chain_label(entry) -> str:
    return f"{entry[0]['name']} · {entry[1]}"


def split_chain(task: str, used: str | None, chain: list | None = None) -> tuple:
    """Teilt die Modellkette der Aufgabe in ([das genutzte Modell], [alle späteren Wahlen])."""
    full = list(chain) if chain is not None else providers.resolve_chain(task)
    labels = [chain_label(e) for e in full]
    if used in labels:
        i = labels.index(used)
        return full[i:i + 1], [e for e in full[i + 1:] if chain_label(e) != used]
    return [], [e for e in full if chain_label(e) != used]


def _short(exc) -> str:
    return str(exc).replace("Antwort war kein gültiges JSON: ", "")[:160]


def complete(messages: list, aufgabe: str = "standard", run: "runs.Run | None" = None,
             chain: list | None = None, **kw) -> tuple:
    """KI-Aufruf mit JSON-Antwort. Ist die Antwort kaputt, greift immer ein Reparatur-Ablauf:
    1. Code repariert Formfehler, 2. Korrekturrunde beim selben Modell, 3. nächste Wahl der Modellkette.
    Erst wenn alles scheitert, gibt es einen Fehler."""
    def log(text, level="info"):
        if run:
            if level == "info":
                run.reset_text()
            run.step(text, 15 if level == "info" else None, level)

    def step(text, level):
        if run:
            run.step(text, None, level)

    def decide(titel, ausgang, **extra):
        fn = getattr(run, "decide", None) if run else None
        if fn:
            try:
                fn(runs.TASK_PHASE.get(aufgabe, aufgabe), "korrektur", titel[:300], ausgang=ausgang,
                   regel="Kaputtes JSON: erst reparieren (Code), dann Korrekturrunde beim selben Modell, "
                         "dann nächste Wahl der Modellkette.", call_id=getattr(run, "last_call_id", None), **extra)
            except Exception:  # noqa: BLE001 – Protokoll darf den Lauf nie stören
                pass

    def ask(msgs, ch):
        try:
            text, used = providers.complete(msgs, aufgabe, log=log if run else None,
                                            on_chunk=run.chunk if run else None,
                                            record=run.recorder(aufgabe, aufgabe) if run else None,
                                            chain=ch, **kw)
        except providers.ProviderError as exc:
            raise LLMError(str(exc))
        if run:
            run.set_response(text, used)
        return text, used

    def parse(text, used):
        notes = []
        data = _extract_json(text, notes)
        if notes:
            step("JSON automatisch repariert: " + "; ".join(notes), "warnung")
            decide(f"JSON von {used} automatisch repariert: " + "; ".join(notes), "eingriff")
        return data, bool(notes)

    def note(model, value):
        if run:
            quality.note(run, "format", aufgabe, model, value, {"schritt": "json"})
            run.format_notiert = True

    text, used = ask(messages, chain)
    try:
        data, repaired = parse(text, used)
        if repaired:
            note(used, 0.5)
        return data, used
    except LLMError as exc:
        error = exc
    same, rest = split_chain(aufgabe, used, chain)
    tries = []
    if same:
        tries.append(("korrektur", messages + [{"role": "assistant", "content": text[:30000]},
                                               {"role": "user", "content": REPAIR_PROMPT.format(fehler=_short(error))}],
                      same))
    tries += [("ausweich", messages, [entry]) for entry in rest]
    step(f"Antwort enthielt kein gültiges JSON ({_short(error)}) → "
         + ("Korrekturrunde beim selben Modell" if same else f"nächste Wahl: {chain_label(rest[0])}" if rest
            else "kein weiteres Modell"), "warnung")
    decide(f"Kaputtes JSON von {used}: {_short(error)}", "eingriff")
    for art, msgs, ch in tries:
        if art == "ausweich":
            step(f"Ausweichen auf nächste Wahl: {chain_label(ch[0])}", "warnung")
        try:
            text2, used2 = ask(msgs, ch)
            data, repaired = parse(text2, used2)
        except LLMError as exc:
            note(chain_label(ch[0]), 0.0)
            step(("Korrekturrunde" if art == "korrektur" else chain_label(ch[0])) + f" ohne gültiges JSON: {_short(exc)}",
                 "warnung")
            error = exc
            continue
        if art == "korrektur":
            note(used2, 0.5)
            step("JSON nach Korrekturrunde gültig", "ok")
        else:
            note(used2, 0.5 if repaired else 1.0)
            step(f"Gültiges JSON von {used2}", "ok")
        decide(f"Gültiges JSON nach Reparatur ({used2})", "ok")
        return data, used2
    step("Antwort enthielt kein gültiges JSON – Reparatur, Korrekturrunde und Ausweichmodelle ohne Erfolg", "fehler")
    decide("Kein gültiges JSON – alle Reparaturwege gescheitert", "fehler")
    raise LLMError(f"Antwort war kein gültiges JSON – auch nicht nach Reparatur, Korrekturrunde und "
                   f"{len(rest)} Ausweichmodell(en). Unter „Modelle je Aufgabe“ ein weiteres Modell eintragen. "
                   f"Letzter Fehler: {_short(error)}")


def _ops_summary(payload: dict) -> str:
    ops = [o for o in payload.get("operationen", []) if isinstance(o, dict)]
    new = sum(1 for o in ops if o.get("aktion") == "anlegen")
    return f"{len(ops)} Operationen ({new} neu, {len(ops) - new} ergänzen)"


def variant_task(task: str, nr: int, total: int, earlier: list) -> str:
    """Auftrag für Variante nr von total: deutlich andere Lösung als die schon entworfenen."""
    text = (f"{task}\n\nVARIANTE {nr} VON {total}: Entwirf eine eigenständige Lösung, die sich deutlich von den "
            "anderen Varianten unterscheidet (anderer Ansatz, andere Eigenschaften, andere Namen) – der Nutzer wählt "
            "danach eine aus. Beginne die Zusammenfassung mit dem Kern dieser Variante.")
    if earlier:
        text += "\nSchon entworfen (nicht wiederholen):\n- " + "\n- ".join(earlier)
    return text


def propose(conn: sqlite3.Connection, task: str, impulse_id: int | None = None, aufgabe: str = "weltenbau",
            art: str | None = None, ziel: str | None = None, job_id: int | None = None,
            allow_empty: bool = False, variante: dict | None = None) -> int | None:
    """Ruft die KI auf, prüft den Vorschlag (eine Korrekturrunde), speichert ihn und protokolliert jeden Schritt.
    variante = {"gruppe", "nr", "von"}: einer von mehreren Entwürfen – wird nie automatisch übernommen."""
    conn.commit()  # Protokoll schreibt über eine eigene Verbindung
    run = runs.Run(conn, art or aufgabe, ziel or task.splitlines()[0][:90], aufgabe, task, impulse_id, job_id)
    try:
        run.step("Auftrag angenommen, Kontext wird zusammengestellt", 3)
        messages = build_messages(conn, task)
        canon = service.canon_snapshot(conn)
        records = sum(len(v) for v in canon.values())
        run.set_prompt(messages)
        run.step(f"Kontext fertig: Projektdokumente + Kanon mit {records} Datensätzen "
                 f"({len(messages[1]['content']):,} Zeichen)".replace(",", "."), 10)
        payload, model = complete(messages, aufgabe, run)
        fixes = service.repair_payload(payload) if isinstance(payload, dict) else []
        if fixes:
            run.step("Kleinfehler der KI automatisch behoben: " + "; ".join(fixes[:6]), None, "warnung")
        if allow_empty and isinstance(payload, dict) and payload.get("operationen") == [] and not payload.get("rueckfragen"):
            run.step("Kein neues Weltwissen in diesem Abschnitt – nichts zu übernehmen", 100, "ok")
            run.finish("fertig")
            return None
        errors = service.validate_payload(payload)
        first_model = model
        if errors:
            base = list(messages)
            run.step("Vorschlag ungültig: " + " ".join(errors) + " → Korrekturrunde", 86, "warnung")
            messages += [
                {"role": "assistant", "content": json.dumps(payload, ensure_ascii=False)},
                {"role": "user", "content": "Der Vorschlag ist ungültig:\n- " + "\n- ".join(errors)
                 + "\nKorrigiere ihn und antworte erneut nur mit dem JSON-Objekt."},
            ]
            try:
                payload, model = complete(messages, aufgabe, run)
                errors = service.validate_payload(payload)
            except LLMError as exc:
                errors = [str(exc)]
            if errors:
                quality.note(run, "format", aufgabe, first_model, 0.0)
                tried = {first_model, model}
                for entry in [e for e in split_chain(aufgabe, first_model)[1] if chain_label(e) not in tried]:
                    run.step(f"Auch nach Korrektur ungültig → Ausweichen auf nächste Wahl: {chain_label(entry)}",
                             None, "warnung")
                    try:
                        payload, model = complete(base, aufgabe, run, chain=[entry])
                        errors = service.validate_payload(payload)
                    except LLMError as exc:
                        errors = [str(exc)]
                    tried.add(chain_label(entry))
                    quality.note(run, "format", aufgabe, chain_label(entry), 0.0 if errors else 1.0)
                    if not errors:
                        break
                if errors:
                    raise LLMError("Vorschlag ungültig: " + " ".join(errors))
            else:
                quality.note(run, "format", aufgabe, first_model, 0.5)
        elif not getattr(run, "format_notiert", False):
            quality.note(run, "format", aufgabe, first_model, 1.0)
        run.step(f"Vorschlag geprüft: {_ops_summary(payload)}", 90, "ok")
        if variante:
            payload["variante"] = dict(variante)
            payload["zusammenfassung"] = (f"Variante {variante['nr']}/{variante['von']}: "
                                          + str(payload.get("zusammenfassung") or "").strip())
        proposal_id = service.store_proposal(conn, task, payload, model, impulse_id)
        conn.commit()
        run.step(f"Vorschlag #{proposal_id} gespeichert", 93)
        applied = False if variante else maybe_auto_apply(conn, proposal_id, payload, run)
        conn.commit()
        if not applied:
            reason = ("eine von mehreren Varianten – du wählst" if variante else
                      "Rückfragen der KI" if payload.get("rueckfragen") else "manuelle Freigabe eingestellt")
            run.step(f"Wartet auf deine Entscheidung ({reason}) → Vorschläge", 100, "warnung")
        run.finish("fertig", proposal_id)
        return proposal_id
    except Exception as exc:
        try:
            conn.commit()
        except sqlite3.Error:
            pass
        run.step(f"Abgebrochen: {exc}", None, "fehler")
        run.finish("fehler", error=str(exc)[:1000])
        raise


def maybe_auto_apply(conn: sqlite3.Connection, proposal_id: int, payload: dict, run=None,
                     phase: str = "uebernahme") -> bool:
    """Übernimmt automatisch, wenn eingestellt und die KI keine Rückfragen hat.
    Scheitert die Übernahme, bleibt der Vorschlag offen – der Lauf selbst gilt nicht als gescheitert."""
    rule = ("Automatisch übernommen wird nur, wenn „Automatisch übernehmen“ eingestellt ist und die KI keine "
            "Rückfragen hat – sonst wartet der Vorschlag auf deine Entscheidung.")
    decide = getattr(run, "decide", None) if run else None
    if service.setting(conn, "auto_uebernehmen") != "1" or payload.get("rueckfragen"):
        if decide:
            reason = "KI hat Rückfragen" if payload.get("rueckfragen") else "automatische Übernahme ist ausgeschaltet"
            decide(phase, "entscheidung", f"Vorschlag #{proposal_id} wartet auf dich ({reason})", regel=rule,
                   ausgang="mensch", ergebnis={"vorschlag": proposal_id, "rueckfragen": payload.get("rueckfragen") or []},
                   backstage=True)
        return False
    try:
        report = service.apply_proposal(conn, proposal_id)
        conn.commit()  # vor dem Protokollieren freigeben – das Protokoll schreibt über eine eigene Verbindung
    except service.ValidationError as exc:
        conn.commit()
        if run:
            run.step(f"Automatische Übernahme nicht möglich: {exc}", None, "fehler")
        if decide:
            decide(phase, "entscheidung", f"Vorschlag #{proposal_id}: automatische Übernahme nicht möglich – bleibt offen",
                   regel=rule, ausgang="fehler", ergebnis={"vorschlag": proposal_id, "grund": str(exc)})
        return False
    if run:
        text = f"Automatisch übernommen: {report['angelegt']} angelegt, {report['ergaenzt']} ergänzt"
        if report["fehlgeschlagen"]:
            text += f", {report['fehlgeschlagen']} übersprungen"
        run.step(text, 100, "ok")
        for hint in report["hinweise"]:
            run.step(hint, None, "warnung")
        if decide:
            decide(phase, "entscheidung", text, regel=rule, ausgang="warnung" if report["fehlgeschlagen"] else "ok",
                   ergebnis={"vorschlag": proposal_id, "angelegt": report["angelegt"], "ergaenzt": report["ergaenzt"],
                             "uebersprungen": report["fehlgeschlagen"], "hinweise": report["hinweise"][:20]})
    return True
