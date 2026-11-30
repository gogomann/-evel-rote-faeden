"""Parallelwelten (Vorgabe Ralf 2026-11-30).

Abzweigen = Kopie der aktuellen Welt, in der man frei experimentieren kann. Die Urwelt bleibt unberührt.
Was in der Parallelwelt gut wird, geht auf Knopfdruck als VORSCHLAG zurück in die Urwelt – nie automatisch:

- Bestand nach Regeltabelle (KATEGORIEN): Standard sind Figuren, Orte, Jobs, Firmen, Technik und Familie; Geschehen
  (Ereignisse, Wissen, Rätsel …) und andere Beziehungen nicht. Die Auswahl wird an der Parallelwelt gemerkt.
- Auf Wunsch ganze Geschichten: Kanon-Prüfer und Archivar laufen neu gegen die Urwelt. Die Folge landet dort mit
  Status „freigabe“, ihre Kanon-Einträge als Vorschlag. Erst mit deiner Freigabe rücken Zeit-Cursor, Rätsel und Codes
  der Urwelt vor (freigabe()).

Übernommen wird nur, was nach dem Abzweigen NEU entstanden ist. Änderungen am alten Bestand (z. B. eine Figur stirbt in
der Parallelwelt) fließen nie zurück. Bereits übergebene Datensätze werden gemerkt und nicht doppelt angeboten.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import time
from typing import Any

from . import episodes, kontext, regie, runs, service, worlds

META_KEY = "abzweig"

# Regeltabelle: (id, Bezeichnung, Tabelle, Gruppe, Standard). Gruppe „bestand“ = was es gibt, „geschehen“ = was passiert.
KATEGORIEN = (
    ("characters", "Figuren", "characters", "bestand", True),
    ("locations", "Orte & Welten", "locations", "bestand", True),
    ("jobs", "Jobs & Laufbahn", "jobs", "bestand", True),
    ("organizations", "Firmen & Organisationen", "organizations", "bestand", True),
    ("technologies", "Technik & Phänomene", "technologies", "bestand", True),
    ("familie", "Familie (Eltern, Kinder, Partner, Geschwister …)", "character_relations", "bestand", True),
    ("peoples", "Völker", "peoples", "bestand", True),
    ("languages", "Sprachen", "languages", "bestand", True),
    ("calendars", "Kalender", "calendars", "bestand", True),
    ("distances", "Entfernungen", "distances", "bestand", True),
    ("pronunciations", "Aussprache-Lexikon", "pronunciations", "bestand", True),
    ("beziehungen", "Andere Beziehungen (Freunde, Kollegen, Rivalen …)", "character_relations", "geschehen", False),
    ("world_rules", "Weltregeln", "world_rules", "geschehen", False),
    ("genres", "Genres", "genres", "geschehen", False),
    ("threads", "Stränge", "threads", "geschehen", False),
    ("events", "Ereignisse & Termine", "events", "geschehen", False),
    ("knowledge", "Wissen", "knowledge", "geschehen", False),
    ("mysteries", "Rätsel", "mysteries", "geschehen", False),
    ("codes", "Codes & Zeichen", "codes", "geschehen", False),
    ("snippets", "Einschübe", "snippets", "geschehen", False),
)
KAT = {k[0]: {"id": k[0], "label": k[1], "tabelle": k[2], "gruppe": k[3], "standard": k[4]} for k in KATEGORIEN}
GESCHICHTEN_STATUS = ("fertig", "freigabe")


class ParallelweltError(service.ValidationError):
    pass


# ---------------------------------------------------------------- Herkunft

def info(conn: sqlite3.Connection) -> dict | None:
    """Herkunft der Parallelwelt (None = keine Parallelwelt)."""
    row = conn.execute("SELECT value FROM world_meta WHERE key = ?", (META_KEY,)).fetchone()
    if not row:
        return None
    try:
        data = json.loads(row[0])
    except (TypeError, ValueError):
        return None
    if not isinstance(data, dict) or not data.get("von"):
        return None
    data.setdefault("stand", {})
    data.setdefault("uebergeben", {})
    data.setdefault("zuordnung", {})
    return data


def _save(conn: sqlite3.Connection, data: dict) -> None:
    service.set_meta(conn, META_KEY, json.dumps(data, ensure_ascii=False))


def _stand(conn: sqlite3.Connection) -> dict:
    """Höchste id je Tabelle beim Abzweigen – alles darüber ist in der Parallelwelt neu entstanden."""
    return {table: conn.execute(f"SELECT COALESCE(MAX(id), 0) FROM {table}").fetchone()[0]
            for table in (*service.ENTITIES, "episodes")}


def _free_slug(name: str) -> str:
    base = worlds.slugify(name)[:40] or "parallelwelt"
    slug, n = base, 2
    while worlds.belegt(slug):
        slug, n = f"{base}-{n}", n + 1
    return slug


def abzweigen(slug: str, name: str = "") -> dict:
    """Kopiert die Welt als Parallelwelt. Die Urwelt bleibt unverändert (bis auf einen Eintrag im Protokoll)."""
    source = worlds.path_for(slug)
    if not source.exists():
        raise LookupError("Welt nicht gefunden.")
    with worlds.open_world(slug) as conn:
        ur_name = service.meta(conn).get("name", slug)
    name = (name or "").strip()[:120] or f"{ur_name} – Parallelwelt"
    new = _free_slug(name)
    target = worlds.path_for(new)
    src = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)  # konsistente Kopie, auch wenn die Urwelt gerade offen ist
    finally:
        src.close()
        dst.close()
    try:
        with worlds.open_world(new) as conn:
            service.set_meta(conn, "name", name)
            service.set_setting(conn, "auto_folge", "0")  # keine doppelten Tagesläufe aus der Kopie
            _save(conn, {"von": slug, "von_name": ur_name, "am": time.strftime("%Y-%m-%d %H:%M"),
                         "stand": _stand(conn), "uebergeben": {}, "zuordnung": {}})
            service.audit(conn, "nutzer", "abgezweigt", detail=f"Parallelwelt von „{ur_name}“ ({slug})")
    except Exception:
        target.unlink(missing_ok=True)
        raise
    with worlds.open_world(slug) as conn:
        service.audit(conn, "nutzer", "abzweig", detail=f"Parallelwelt „{name}“ ({new}) angelegt")
    _copy_files(slug, new)
    return {"slug": new, "name": name, "von": slug, "von_name": ur_name}


def _copy_files(slug: str, new: str) -> None:
    """Vorlage-Text und Leitmotive mitnehmen. Vertonte Folgen bleiben, wo sie sind (beide Welten lesen dieselbe Datei;
    neue Vertonungen der Parallelwelt landen in ihrem eigenen Ordner)."""
    from . import klang, vorlage
    text = vorlage.text_path(slug)
    if text.exists() and not vorlage.text_path(new).exists():
        shutil.copy2(text, vorlage.text_path(new))
    motive = klang.leitmotiv_ordner(slug)
    if motive.is_dir() and not klang.leitmotiv_ordner(new).exists():
        shutil.copytree(motive, klang.leitmotiv_ordner(new))


# ---------------------------------------------------------------- Zuordnung Parallelwelt → Urwelt

def _title(table: str, row) -> str:
    if row is None:
        return ""
    if table == "characters":
        return str(row["name"] or service.compose_name(row["first_name"], row["last_name"]) or "").strip()
    value = row[service.ENTITIES[table]["title"]] if table in service.ENTITIES else row["title"]
    return str(value or "").strip()


class _Map:
    """Biegt Verweise der Parallelwelt auf die Urwelt um:
    - alter Bestand (id ≤ Stand beim Abzweigen): dieselbe id, wenn es dort noch denselben Datensatz gibt,
    - in dieser Übernahme mit angelegt: „@ref“,
    - sonst gleichnamiger Datensatz der Urwelt (nur benannte Dinge) – oder None (Verweis fällt weg)."""

    def __init__(self, fork: sqlite3.Connection, ur: sqlite3.Connection, data: dict):
        self.fork, self.ur, self.data = fork, ur, data
        self.stand = data.get("stand") or {}
        self.refs: dict = {}  # (tabelle, fork-id) → ref, sobald die Operation steht

    def row(self, conn, table: str, row_id):
        return conn.execute(f"SELECT * FROM {table} WHERE id = ?", (row_id,)).fetchone()

    def __call__(self, table: str, fork_id) -> Any:
        if not isinstance(fork_id, int) or isinstance(fork_id, bool):
            return None
        if (table, fork_id) in self.refs:
            return "@" + self.refs[(table, fork_id)]
        known = (self.data.get("zuordnung") or {}).get(table, {}).get(str(fork_id))
        if isinstance(known, int) and self.row(self.ur, table, known) is not None:
            return known
        fork_row = self.row(self.fork, table, fork_id)
        if fork_row is None:
            return None
        title = _title(table, fork_row)
        if fork_id <= int(self.stand.get(table) or 0):
            ur_row = self.row(self.ur, table, fork_id)
            if ur_row is not None and service._key(_title(table, ur_row)) == service._key(title):
                return fork_id
        if title and table in service.BENANNT:
            return service.find_by_title(self.ur, table, title)
        return None


# ---------------------------------------------------------------- Vorschau

def _rows(conn: sqlite3.Connection, kat: dict, stand: dict) -> list:
    table = kat["tabelle"]
    rows = conn.execute(f"SELECT * FROM {table} WHERE id > ? ORDER BY id", (int(stand.get(table) or 0),)).fetchall()
    if table == "character_relations":
        family = kat["id"] == "familie"
        rows = [r for r in rows if (r["kind"] in service.FAMILY_KINDS) == family]
    return rows


def _new_stories(conn: sqlite3.Connection, data: dict) -> list:
    return conn.execute("SELECT id, release_nr, title, form, status, word_count, thread_id, created_at FROM episodes "
                        "WHERE id > ? AND status IN ('fertig', 'freigabe') ORDER BY release_nr",
                        (int((data.get("stand") or {}).get("episodes") or 0),)).fetchall()


def vorschau(slug: str, reveal: bool = False) -> dict:
    """Was ist seit dem Abzweigen neu – je Kategorie der Regeltabelle und an Geschichten."""
    with worlds.open_world(slug) as conn:
        data = info(conn)
        if not data:
            raise ParallelweltError("Diese Welt ist keine Parallelwelt.")
        stand, done = data["stand"], data["uebergeben"]
        chosen = set(data.get("regeln") or [k for k, v in KAT.items() if v["standard"]])
        kats = []
        for kid, kat in KAT.items():
            rows = _rows(conn, kat, stand)
            given = set(done.get(kat["tabelle"]) or [])
            hidden = sum(1 for r in rows if r["visibility"] != "offen") if not reveal else 0
            kats.append({**kat, "gewaehlt": kid in chosen, "neu": sum(1 for r in rows if r["id"] not in given),
                         "schon": sum(1 for r in rows if r["id"] in given), "verborgen": hidden,
                         "beispiele": [_title(kat["tabelle"], r) for r in rows
                                       if r["id"] not in given and (reveal or r["visibility"] == "offen")][:4]})
        given_eps = set(done.get("episodes") or [])
        stories = [{"id": r["id"], "nr": r["release_nr"], "titel": r["title"], "form": r["form"], "status": r["status"],
                    "woerter": r["word_count"], "uebergeben": r["id"] in given_eps,
                    "urwelt_folge": (data["zuordnung"].get("episodes") or {}).get(str(r["id"]))}
                   for r in _new_stories(conn, data)]
    return {"von": data["von"], "von_name": data.get("von_name"), "am": data.get("am"),
            "urwelt_da": worlds.path_for(data["von"]).exists(), "kategorien": kats, "geschichten": stories}


# ---------------------------------------------------------------- Bestand übernehmen

def _bestand_ops(m: _Map, kategorien: list, erneut: bool, ausser: dict) -> tuple:
    """Operationen „anlegen“ für den neuen Bestand – in einer Reihenfolge, in der jeder Verweis schon steht."""
    data, nodes = m.data, {}
    for kid in kategorien:
        kat = KAT[kid]
        table = kat["tabelle"]
        given = set((data["uebergeben"].get(table) or [])) if not erneut else set()
        for row in _rows(m.fork, kat, data["stand"]):
            if row["id"] in given or row["id"] in ausser.get(table, ()):
                continue
            nodes[(table, row["id"])] = row
    order, state = [], {}

    from . import zeit

    def deps(key):
        table, row = key[0], nodes[key]
        specs = service._field_map(table)
        for column, _label, typ, *_ in service.ENTITIES[table]["fields"]:
            if typ.startswith("ref:") and column in row.keys():
                target = (typ.split(":", 1)[1], row[column])
                if target in nodes and target != key:
                    yield target
        for c in zeit.staende(m.fork, table, row["id"]) if zeit.zeitfaehig(table) else []:  # Verweise im Verlauf
            spec = specs.get(c["feld"])
            if spec and spec[2].startswith("ref:") and c["wert"] is not None:
                target = (spec[2].split(":", 1)[1], c["wert"])
                if target in nodes and target != key:
                    yield target

    for start in nodes:  # Tiefensuche: Verweisziele zuerst
        if start in state:
            continue
        stack = [(start, iter(deps(start)))]
        state[start] = "offen"
        while stack:
            key, it = stack[-1]
            nxt = next(it, None)
            if nxt is None:
                stack.pop()
                state[key] = "fertig"
                order.append(key)
            elif nxt not in state:
                state[nxt] = "offen"
                stack.append((nxt, iter(deps(nxt))))
    ops, notes, ids = [], [], {}
    for key in order:
        table, row = key[0], nodes[key]
        entity = service.ENTITIES[table]
        label = (f"{entity['singular']} „{_title(table, row) or '#' + str(row['id'])}“" if row["visibility"] == "offen"
                 else f"{entity['singular']} (verborgen)")  # Hinweise sieht man auch mit Spoilerschutz
        felder, missing = {}, []
        for column, field_label, typ, required, _secret in entity["fields"]:
            value = row[column] if column in row.keys() else None
            if not service._empty(value) and typ.startswith("ref:"):
                mapped = m(typ.split(":", 1)[1], value)
                if mapped is None:
                    notes.append(f"{label}: Verweis „{field_label}“ gibt es in der Urwelt nicht – weggelassen.")
                value = mapped
            if service._empty(value):
                if required:
                    missing.append(field_label)
                continue
            felder[column] = value
        if missing:
            notes.append(f"{label}: nicht übernommen – es fehlt {', '.join(missing)}.")
            continue
        ref = f"{table}:{row['id']}"
        m.refs[key] = ref
        op = {"aktion": "anlegen", "tabelle": table, "ref": ref, "sichtbarkeit": row["visibility"], "felder": felder}
        verlauf = _zeitstaende_ops(m, table, row["id"], label, notes)
        if verlauf:
            op["zeitstaende"] = verlauf
        ops.append(op)
        ids.setdefault(table, []).append(row["id"])
    return ops, notes, ids


def _zeitstaende_ops(m: "_Map", table: str, row_id: int, label: str, notes: list) -> list:
    """Zeitachse des neuen Datensatzes mitnehmen (Verweise wie bei den Feldern auf die Urwelt umgebogen)."""
    from . import zeit
    if not zeit.zeitfaehig(table):
        return []
    specs = service._field_map(table)
    grouped: dict = {}
    for c in zeit.staende(m.fork, table, row_id):
        value = c["wert"]
        feld = "existiert" if c["feld"] == zeit.EXISTENZ else c["feld"]
        spec = specs.get(c["feld"])
        if spec and spec[2].startswith("ref:") and value is not None:
            value = m(spec[2].split(":", 1)[1], value)
            if value is None:
                notes.append(f"{label}: Zeitstand ab {c['ab']:g} – Verweis „{spec[1]}“ gibt es in der Urwelt nicht, weggelassen.")
                continue
        key = (c["ab"], c["anlass"] or "", c["visibility"])
        grouped.setdefault(key, {})[feld] = value
    return [{"ab": ab, "felder": felder, **({"anlass": anlass} if anlass else {}), "sichtbarkeit": vis}
            for (ab, anlass, vis), felder in sorted(grouped.items(), key=lambda x: x[0][0])]


def _store(ur: sqlite3.Connection, task: str, payload: dict) -> int:
    """Vorschlag in der Urwelt ablegen – nie automatisch übernehmen, du entscheidest."""
    cur = ur.execute("INSERT INTO proposals (task, model, summary, payload) VALUES (?, ?, ?, ?)",
                     (task, None, str(payload.get("zusammenfassung") or task), json.dumps(payload, ensure_ascii=False)))
    service.audit(ur, "system", "vorschlag", "proposals", cur.lastrowid, detail=task)
    return cur.lastrowid


def _count_text(ops: list) -> str:
    counts: dict = {}
    for op in ops:
        label = service.ENTITIES[op["tabelle"]]["label"]
        counts[label] = counts.get(label, 0) + 1
    return ", ".join(f"{n} × {label}" for label, n in counts.items())


def uebernehmen(slug: str, kategorien: list | None, geschichten: list | None = None, erneut: bool = False) -> dict:
    """Bestand als Vorschlag in die Urwelt legen und die gewählten Geschichten für die Übernahme vormerken
    (die laufen danach als KI-Auftrag: geschichte_uebernehmen)."""
    kategorien = [k for k in (kategorien or []) if k in KAT]
    wanted = {int(x) for x in (geschichten or []) if str(x).isdigit()}
    with worlds.open_world(slug) as fork:
        data = info(fork)
        if not data:
            raise ParallelweltError("Diese Welt ist keine Parallelwelt.")
        if not worlds.path_for(data["von"]).exists():
            raise ParallelweltError(f"Die Urwelt „{data.get('von_name') or data['von']}“ gibt es nicht mehr.")
        stories = [r for r in _new_stories(fork, data) if r["id"] in wanted]
        given_eps = set(data["uebergeben"].get("episodes") or [])
        skipped = [r["title"] for r in stories if r["id"] in given_eps and not erneut]
        stories = [r for r in stories if erneut or r["id"] not in given_eps]
        # Stränge der gewählten Geschichten legt die Geschichten-Übernahme selbst an – nicht doppelt als Bestand
        ausser = {"threads": {r["thread_id"] for r in stories}}
        pid, ops, notes, ids = None, [], [], {}
        if kategorien:
            with worlds.open_world(data["von"]) as ur:
                m = _Map(fork, ur, data)
                ops, notes, ids = _bestand_ops(m, kategorien, erneut, ausser)
                if ops:
                    name = service.meta(fork).get("name", slug)
                    payload = {"zusammenfassung": f"Bestand aus der Parallelwelt „{name}“: {_count_text(ops)}",
                               "operationen": ops, "herkunft": {"parallelwelt": slug, "name": name},
                               "hinweise": notes[:50]}
                    pid = _store(ur, f"Parallelwelt „{name}“: Bestand übernehmen", payload)
        data["regeln"] = kategorien
        for table, new_ids in ids.items():
            data["uebergeben"][table] = sorted(set(data["uebergeben"].get(table) or []) | set(new_ids))
        _save(fork, data)
        service.audit(fork, "nutzer", "uebergabe", detail=f"an „{data.get('von_name')}“: {len(ops)} Bestand, "
                                                          f"{len(stories)} Geschichte(n)")
    return {"urwelt": data["von"], "urwelt_name": data.get("von_name"), "vorschlag": pid, "anzahl": len(ops),
            "inhalt": _count_text(ops), "hinweise": notes, "geschichten": [r["id"] for r in stories],
            "geschichten_titel": [r["title"] for r in stories], "schon_uebergeben": skipped}


# ---------------------------------------------------------------- Geschichten übernehmen

MERGE_CHECK_PROMPT = """Du bist Kanon-Prüfer einer fortlaufenden Hörbuchreihe. Die folgende Geschichte wurde in einer
PARALLELWELT geschrieben – einer Kopie dieser Welt, die sich seit dem Abzweigen eigenständig entwickelt hat. Sie soll jetzt
in den Kanon DIESER Welt übernommen werden.
Prüfe NUR, ob sie dem Kanon widerspricht: Figuren, die hier tot sind oder woanders sind; Ereignisse, die hier anders
verlaufen sind; Beziehungen, Jobs, Wissen ohne Quelle; Weltregeln, Technik, Reisezeiten; Zeitpunkte und Kalender;
verratene Geheimnisse und Rätselwahrheiten.
KEIN Widerspruch: Figuren, Orte und Dinge, die der Kanon noch nicht kennt (die bringt die Geschichte mit). Stil, Länge und
Dramaturgie sind nicht deine Aufgabe.
Antworte NUR mit JSON: {"widersprueche": [{"schwere": "hoch|mittel|niedrig", "beschreibung": "...",
"stelle": "kurzes Zitat oder Kapitel", "loesung": "wie man es auflösen könnte"}], "fazit": "ein Satz"}.
Keine Widersprüche → leere Liste."""


def _merge_check(ur, run, plan: dict, text: str) -> dict:
    if episodes._cascade(run):
        ids = kontext.merge_ids(kontext.mentioned(ur, text))
        context = episodes._context_cascade(ur, ids, until=float(plan.get("welt_ende") or plan.get("welt_start") or 0))
    else:
        context = episodes._context(ur)
    messages = [{"role": "system", "content": MERGE_CHECK_PROMPT},
                {"role": "user", "content": context + f"\n\nPLAN:\n{json.dumps(episodes._plan_public(plan), ensure_ascii=False)}"
                 + f"\n\nGESCHICHTE:\n{text}"}]

    def validate(data):
        return [] if isinstance(data, dict) and isinstance(data.get("widersprueche"), list) else ["widersprueche fehlt"]

    data = episodes._ask_json(run, messages, "pruefer", 20, 45, 2000, "Kanon-Prüfer", validate)
    data["widersprueche"] = [w for w in data["widersprueche"] if isinstance(w, dict) and w.get("beschreibung")]
    return data


def _ur_plan(m: _Map, plan: dict, ur_thread: int | None, genre_id) -> dict:
    """Plan der Parallelwelt mit Verweisen der Urwelt (für Prüfer und Archivar). Was es dort nicht gibt, bleibt als Name."""
    out = {k: v for k, v in plan.items()
           if k not in ("vorbereitung", "einschuebe", "ripples_erledigt", "perspektive_von_folge", "strang", "_thread_id")}
    figures = []
    prep = {str(op.get("ref")): service._op_title("characters", op.get("felder") or {})
            for op in plan.get("vorbereitung") or []
            if isinstance(op, dict) and op.get("tabelle") == "characters" and op.get("ref")}
    for entry in plan.get("figuren") or []:
        fid = entry.get("id") if isinstance(entry, dict) else entry if isinstance(entry, int) else None
        ref = entry.get("ref") if isinstance(entry, dict) else None
        if fid is None and ref:  # in der Vorbereitung angelegte Figur: über ihren Namen in der Parallelwelt finden
            fid = service.find_by_title(m.fork, "characters", prep.get(str(ref)) or str(ref).replace("_", " "))
        mapped = m("characters", fid) if isinstance(fid, int) else None
        if isinstance(mapped, int):
            figures.append({"id": mapped})
        else:
            name = _title("characters", m.row(m.fork, "characters", fid)) if isinstance(fid, int) else (
                entry.get("name") or entry.get("ref") if isinstance(entry, dict) else str(entry))
            if name:
                figures.append({"name": name, "neu": True})
    out["figuren"] = figures
    out["genre_id"] = genre_id
    if ur_thread:
        out["strang"] = {"id": ur_thread}
        out["_thread_id"] = ur_thread
    return out


def _thread(m: _Map, fork_tid: int) -> tuple:
    """(id des Strangs in der Urwelt oder None, Felder zum Anlegen)."""
    found = m("threads", fork_tid)
    row = m.row(m.fork, "threads", fork_tid)
    if isinstance(found, int) or row is None:
        return (found if isinstance(found, int) else None), None
    felder = {}
    for column, _label, typ, _req, _secret in service.ENTITIES["threads"]["fields"]:
        value = row[column]
        if not service._empty(value) and typ.startswith("ref:"):
            value = m(typ.split(":", 1)[1], value)
            value = value if isinstance(value, int) else None
        if not service._empty(value):
            felder[column] = value
    return None, {"felder": felder, "sichtbarkeit": row["visibility"],
                  "stimme_id": row["stimme_id"] if "stimme_id" in row.keys() else None}


def _copy_audio(fork_slug: str, ur_slug: str, rel: str | None) -> str | None:
    if not rel:
        return None
    base = worlds.worlds_dir().resolve()
    source = (base / rel).resolve()
    if base not in source.parents or not source.is_file():
        return None
    folder = base / "audio" / ur_slug
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / source.name
    if target.exists():
        target = folder / f"parallel-{fork_slug}-{source.name}"
    if not target.exists():
        shutil.copy2(source, target)
    return str(target.relative_to(base))


def _insert_episode(ur, fork_slug: str, ur_slug: str, ep: dict, thread_id: int, values: dict) -> int:
    columns = {r[1] for r in ur.execute("PRAGMA table_info(episodes)")}
    skip = {"id", "release_nr", "thread_id", "status", "run_id", "scenario_set_id", "perspective_of_episode_id",
            "audio_path", "genre_id"}
    row = {k: v for k, v in ep.items() if k in columns and k not in skip}
    row.update({k: v for k, v in values.items() if k in columns})
    row["release_nr"] = ur.execute("SELECT COALESCE(MAX(release_nr), 0) + 1 FROM episodes").fetchone()[0]
    row["thread_id"] = thread_id
    row["status"] = "freigabe"
    row["audio_path"] = _copy_audio(fork_slug, ur_slug, ep.get("audio_path"))
    names = list(row)
    cur = ur.execute(f"INSERT INTO episodes ({', '.join(names)}) VALUES ({', '.join('?' for _ in names)})",
                     tuple(row[n] for n in names))
    return cur.lastrowid


def geschichte_uebernehmen(slug: str, episode_id: int, job_id: int | None = None) -> dict:
    """Eine Geschichte der Parallelwelt in die Urwelt übernehmen: Kanon-Prüfer und Archivar laufen gegen die Urwelt.
    Die Folge wartet dort auf deine Freigabe, ihre Kanon-Einträge liegen als Vorschlag bereit."""
    with worlds.open_world(slug) as fork:
        data = info(fork)
        if not data:
            raise ParallelweltError("Diese Welt ist keine Parallelwelt.")
        row = fork.execute("SELECT * FROM episodes WHERE id = ?", (int(episode_id),)).fetchone()
        if row is None:
            raise LookupError("Geschichte nicht gefunden.")
        ep = dict(row)
        fork_name = service.meta(fork).get("name", slug)
        regie_raw = fork.execute("SELECT value FROM world_meta WHERE key = ?", (regie._key(ep["id"]),)).fetchone()
        rating = fork.execute("SELECT * FROM episode_ratings WHERE episode_id = ?", (ep["id"],)).fetchone()
        genre = fork.execute("SELECT name FROM genres WHERE id = ?", (ep.get("genre_id"),)).fetchone() \
            if ep.get("genre_id") else None
        try:
            plan = json.loads(ep.get("plan") or "{}") or {}
        except ValueError:
            plan = {}
        ur_slug = data["von"]
        if not worlds.path_for(ur_slug).exists():
            raise ParallelweltError(f"Die Urwelt „{data.get('von_name') or ur_slug}“ gibt es nicht mehr.")
        with worlds.open_world(ur_slug) as ur:
            m = _Map(fork, ur, data)
            ur_thread, new_thread = _thread(m, ep["thread_id"])
            genre_id = None
            if genre:
                g = ur.execute("SELECT id FROM genres WHERE name = ?", (genre[0],)).fetchone()
                genre_id = g[0] if g else None
            uplan = _ur_plan(m, plan, ur_thread, genre_id)
            uplan.setdefault("titel", ep.get("title"))
            uplan.setdefault("typ", ep.get("type"))
            uplan.setdefault("welt_start", ep.get("world_start"))
            uplan.setdefault("welt_ende", ep.get("world_end"))
            ur.commit()  # das Protokoll schreibt über eine eigene Verbindung
            title = ep.get("title") or f"Folge {ep['release_nr']}"
            run = runs.Run(ur, "Übernahme", f"{title} (aus „{fork_name}“)", "archivar",
                           f"Geschichte „{title}“ aus der Parallelwelt „{fork_name}“ in diese Welt übernehmen",
                           job_id=job_id)
            run.form, run.models, run.qa, run.model_used = ep.get("form") or "folge", {}, [], None
            run.kontext = service.setting(ur, "kontext_modus")
            run.step(f"Übernahme aus der Parallelwelt „{fork_name}“: „{title}“", 2)
            episodes._ev(run, "uebernahme", "gewichtung", f"Geschichte „{title}“ aus „{fork_name}“ übernehmen",
                         ausgang="info", eingaben={"parallelwelt": slug, "folge": ep["id"], "nr": ep["release_nr"],
                                                   "strang": ur_thread or "neu"},
                         regel="Kanon-Prüfer und Archivar laufen gegen DIESE Welt. Die Folge wartet auf deine Freigabe, "
                               "ihre Kanon-Einträge liegen als Vorschlag bereit – nichts wird automatisch übernommen.")
            try:
                new_id, pid, conflicts, ur_thread = _merge_story(
                    ur, run, m, slug, ur_slug, fork_name, ep, uplan, ur_thread, new_thread, genre_id, title, regie_raw,
                    rating)
            except runs.Gestoppt:
                run.finish("abgebrochen")
                raise
            except Exception as exc:
                try:
                    ur.rollback()
                except sqlite3.Error:
                    pass
                run.step(f"Abgebrochen: {exc}", None, "fehler")
                episodes._ev(run, "abbruch", "fehler", f"Abgebrochen: {exc}"[:300], ausgang="fehler")
                run.finish("fehler", error=str(exc)[:1000])
                raise
        zuordnung = data.setdefault("zuordnung", {})
        zuordnung.setdefault("episodes", {})[str(ep["id"])] = new_id
        zuordnung.setdefault("threads", {})[str(ep["thread_id"])] = ur_thread
        data["uebergeben"]["episodes"] = sorted(set(data["uebergeben"].get("episodes") or []) | {ep["id"]})
        if ep["thread_id"] > int(data["stand"].get("threads") or 0):
            data["uebergeben"]["threads"] = sorted(set(data["uebergeben"].get("threads") or []) | {ep["thread_id"]})
        _save(fork, data)
    return {"folge": new_id, "vorschlag": pid, "widersprueche": len(conflicts), "titel": title}


def _merge_story(ur, run, m: _Map, slug: str, ur_slug: str, fork_name: str, ep: dict, uplan: dict, ur_thread,
                 new_thread, genre_id, title: str, regie_raw, rating) -> tuple:
    """Prüfer und Archivar gegen die Urwelt, danach Strang, Folge (Status „freigabe“) und Vorschlag anlegen."""
    text = ep.get("text") or ""
    check, archive = None, None
    try:
        check = _merge_check(ur, run, uplan, text)
        serious = [w for w in check["widersprueche"] if w.get("schwere") in ("hoch", "mittel")]
        run.step(f"Kanon-Prüfer: {len(check['widersprueche'])} Widerspruch/Widersprüche, davon {len(serious)} wichtig",
                 45, "warnung" if serious else "ok")
        episodes._ev(run, "pruefer", "pruefung", f"Kanon-Prüfer: {len(serious)} wichtige Widersprüche",
                     ausgang="warnung" if serious else "ok", ergebnis=check,
                     call_id=getattr(run, "last_call_id", None))
    except (episodes.EpisodeError, service.ValidationError) as exc:
        ur.commit()
        run.step(f"Kanon-Prüfer übersprungen: {exc}", None, "warnung")
        episodes._ev(run, "pruefer", "warnung", "Kanon-Prüfer übersprungen – bitte selbst prüfen",
                     ausgang="warnung", ergebnis={"grund": str(exc)[:300]})
    try:
        archive = episodes._archive(ur, run, uplan, text)
        run.step(f"Archivar: {len(archive.get('operationen') or [])} Kanon-Einträge", 85, "ok")
    except (episodes.EpisodeError, service.ValidationError) as exc:
        ur.commit()
        run.step(f"Archivar übersprungen: {exc} – Folge wird trotzdem übernommen", None, "warnung")
        episodes._ev(run, "archivar", "warnung", "Archivar übersprungen – keine Kanon-Einträge vorgeschlagen",
                     ausgang="warnung", ergebnis={"grund": str(exc)[:300]})
    if check is None and archive is None:  # KI gar nicht erreichbar: nichts halb übernehmen – später erneut versuchen
        raise ParallelweltError("Kanon-Prüfer und Archivar liefen nicht (KI nicht erreichbar?) – nichts übernommen. "
                                "Bitte später erneut übernehmen.")
    # ab hier wird geschrieben
    if new_thread is not None:
        ur_thread = service.create_row(ur, "threads", new_thread["felder"], actor="system",
                                       visibility=new_thread["sichtbarkeit"])
        if new_thread["stimme_id"]:
            ur.execute("UPDATE threads SET stimme_id = ? WHERE id = ?", (new_thread["stimme_id"], ur_thread))
        uplan["strang"], uplan["_thread_id"] = {"id": ur_thread}, ur_thread
    thread_title = _title("threads", ur.execute("SELECT * FROM threads WHERE id = ?", (ur_thread,)).fetchone())
    ops = [op for op in (archive or {}).get("operationen") or []
           if not (op.get("tabelle") == "threads" and op.get("aktion") == "anlegen"
                   and service._key((op.get("felder") or {}).get("title")) == service._key(thread_title))]
    pid = None
    if ops:
        pid = _store(ur, f"Übernahme: Geschichte „{title}“ aus „{fork_name}“",
                     {"zusammenfassung": f"Kanon-Einträge der Geschichte „{title}“ (aus der Parallelwelt "
                                         f"„{fork_name}“): {_count_text(ops)}",
                      "operationen": ops, "rueckfragen": (archive or {}).get("rueckfragen") or [],
                      "herkunft": {"parallelwelt": slug, "name": fork_name, "folge": ep["id"]}})
    conflicts = (check or {}).get("widersprueche") or []
    try:
        metrics = json.loads(ep.get("metrics") or "{}") or {}
    except ValueError:
        metrics = {}
    reasons = [f"Aus der Parallelwelt „{fork_name}“ übernommen – zählt erst mit deiner Freigabe zum Kanon"]
    serious = [w for w in conflicts if w.get("schwere") in ("hoch", "mittel")]
    if serious:  # Details können Handlung verraten – sie stehen in „uebernahme“ (nur mit Backstage sichtbar)
        reasons.append(f"Kanon-Prüfer: {len(serious)} wichtige(r) Widerspruch/Widersprüche zu dieser Welt")
    if check is None:
        reasons.append("Kanon-Prüfer lief nicht – bitte selbst auf Widersprüche achten")
    if archive is None:
        reasons.append("Archivar lief nicht – Figuren, Ereignisse und Wissen dieser Geschichte sind nicht eingetragen")
    metrics["freigabe_gruende"] = reasons
    metrics["uebernahme"] = {
        "von": slug, "von_name": fork_name, "folge": ep["id"], "nr": ep["release_nr"], "vorschlag": pid,
        "widersprueche": conflicts, "fazit": (check or {}).get("fazit"), "geprueft": check is not None,
        "offen": {"strang": ur_thread, "typ": ep.get("type"), "welt_ende": ep.get("world_end"),
                  "raetsel_status": (archive or {}).get("raetsel_status") or [],
                  "codes_verwendet": (archive or {}).get("codes_verwendet") or [],
                  "ripples": [r for r in (archive or {}).get("ripples") or []
                              if isinstance(r, dict) and isinstance(r.get("quelle_ereignis"), int)]}}
    uplan["_parallelwelt"] = {"welt": slug, "name": fork_name, "folge": ep["id"]}
    new_id = _insert_episode(ur, slug, ur_slug, ep, ur_thread, {
        "summary": (archive or {}).get("folgen_zusammenfassung") or ep.get("summary"),
        "end_handoff": (archive or {}).get("ende_uebergabe") or ep.get("end_handoff"),
        "plan": json.dumps(uplan, ensure_ascii=False), "metrics": json.dumps(metrics, ensure_ascii=False),
        "run_id": run.id or None, "genre_id": genre_id})
    if regie_raw:
        service.set_meta(ur, regie._key(new_id), regie_raw[0])
    if rating:
        r = dict(rating)
        r.pop("id", None)
        r["episode_id"] = new_id
        ur.execute(f"INSERT INTO episode_ratings ({', '.join(r)}) VALUES ({', '.join('?' for _ in r)})",
                   tuple(r.values()))
    service.audit(ur, "system", "uebernahme", "episodes", new_id,
                  detail=f"aus Parallelwelt „{fork_name}“ ({slug}), Folge #{ep['id']}")
    ur.commit()
    episodes._ev(run, "speichern", "entscheidung", f"Folge #{new_id} wartet auf deine Freigabe",
                 ausgang="mensch", ergebnis={"folge": new_id, "vorschlag": pid, "widersprueche": len(conflicts)},
                 regel="Übernommene Geschichten zählen erst mit deiner Freigabe; Kanon-Einträge als Vorschlag.")
    run.step(f"Folge #{new_id} angelegt – wartet auf deine Freigabe"
             + (f", Vorschlag #{pid} mit {len(ops)} Kanon-Einträgen" if pid else ""), 100, "ok")
    run.finish("fertig", proposal_id=pid)
    return new_id, pid, conflicts, ur_thread


# ---------------------------------------------------------------- Freigabe in der Urwelt

def freigabe(conn: sqlite3.Connection, episode_id: int) -> dict | None:
    """Beim Freigeben einer übernommenen Geschichte: Zeit-Cursor, Rätsel, Codes und Ripples der Urwelt nachziehen –
    so wie es der Archivar bei einer eigenen Folge sofort täte. Andere Folgen: None."""
    row = conn.execute("SELECT metrics, release_nr FROM episodes WHERE id = ?", (int(episode_id),)).fetchone()
    try:
        metrics = json.loads(row[0] or "{}") if row else {}
    except ValueError:
        return None
    take = (metrics.get("uebernahme") or {}) if isinstance(metrics, dict) else {}
    todo = take.get("offen")
    if not isinstance(todo, dict):
        return None
    done = {"strang": False, "raetsel": 0, "codes": 0, "ripples": 0}
    thread = todo.get("strang")
    try:
        end = float(todo.get("welt_ende"))
    except (TypeError, ValueError):
        end = None
    if isinstance(thread, int) and end is not None and todo.get("typ") in ("gegenwart", "parallel"):
        conn.execute("UPDATE threads SET world_time_cursor = MAX(world_time_cursor, ?), "
                     "status = CASE WHEN status IN ('geplant', 'ruhend') OR status IS NULL THEN 'aktiv' ELSE status END "
                     "WHERE id = ?", (end, thread))
        done["strang"] = True
    order = episodes.MYSTERY_ORDER
    for item in todo.get("raetsel_status") or []:
        if not isinstance(item, dict) or item.get("status") not in order:
            continue
        current = conn.execute("SELECT status FROM mysteries WHERE id = ?", (item.get("id"),)).fetchone()
        if current and order.index(item["status"]) > order.index(current[0]):
            conn.execute("UPDATE mysteries SET status = ?, seed_episode_id = COALESCE(seed_episode_id, ?) WHERE id = ?",
                         (item["status"], int(episode_id), item["id"]))
            done["raetsel"] += 1
    for code in {c for c in todo.get("codes_verwendet") or [] if isinstance(c, int)}:
        current = conn.execute("SELECT appearances FROM codes WHERE id = ?", (code,)).fetchone()
        entry = f"Folge {row[1]}"
        if current is not None and entry not in (current[0] or "").split("\n"):
            conn.execute("UPDATE codes SET appearances = ? WHERE id = ?", (((current[0] or "") + "\n" + entry).strip(), code))
            done["codes"] += 1
    for ripple in todo.get("ripples") or []:
        try:
            source, target = ripple.get("quelle_ereignis"), ripple.get("ziel_strang_id")
            if conn.execute("SELECT 1 FROM events WHERE id = ?", (source,)).fetchone() \
                    and conn.execute("SELECT 1 FROM threads WHERE id = ?", (target,)).fetchone():
                conn.execute("INSERT INTO ripples (source_event_id, target_thread_id, earliest_world_time, effect) "
                             "VALUES (?, ?, ?, ?)", (source, target, float(ripple.get("fruehestens_weltzeit") or 0),
                                                     str(ripple.get("wirkung") or "")[:2000]))
                done["ripples"] += 1
        except (TypeError, ValueError, sqlite3.Error):
            continue
    take.pop("offen", None)
    take["angewendet"] = dict(done, am=time.strftime("%Y-%m-%d %H:%M"))
    metrics["uebernahme"] = take
    conn.execute("UPDATE episodes SET metrics = ? WHERE id = ?", (json.dumps(metrics, ensure_ascii=False), int(episode_id)))
    service.audit(conn, "system", "uebernahme_freigabe", "episodes", int(episode_id),
                  detail=f"Strang {'nachgezogen' if done['strang'] else 'unverändert'}, {done['raetsel']} Rätsel, "
                         f"{done['codes']} Codes, {done['ripples']} Ripples")
    return done
