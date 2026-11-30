"""Zeitachse (Vorgabe Ralf 2026-11-30): Einträge der Welt verändern sich über die Weltzeit.

Ein Datensatz (Figur, Ort, Firma, Beziehung …) hält in seinen Spalten den GRUNDSTAND – so, wie er beginnt.
Jede spätere Veränderung ist ein Zeitstand in der Tabelle `zeitstaende`: „ab Weltzeit X gilt Feld = Wert“.
Beispiele: Tom ist Mensch, ab 2028 Vampir (characters.people_id); der Platz heißt Dorfplatz, ab 1925 Paradeplatz,
ab 1968 Parkplatz (locations.name). Wer zu einem Zeitpunkt über den Eintrag spricht, kennt nur den Stand von damals.

Lebensspanne: das besondere Feld „_existiert“ (true ab Geburt/Gründung/Beginn, false ab Tod/Abriss/Ende/Bruch).
Ohne Einträge gab es den Datensatz schon immer. Ist der früheste Eintrag „true“, gibt es ihn davor noch nicht.

Werte liegen als JSON im Feld `wert` (Zahl, Text, Verweis-id oder null). Zeit ist die Master-Weltzeit (Zahl) – die
Kalender rechnen sie nur in Namen um, deshalb braucht die Zeitachse keinen Kalender.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from . import service

# Bereiche mit Zeitachse und Felder, die sich NICHT über die Zeit ändern (Identität des Eintrags)
TABELLEN = {
    "characters": set(),
    "character_relations": {"character_id", "other_id"},
    "jobs": {"character_id"},
    "locations": set(),
    "peoples": set(),
    "organizations": set(),
    "technologies": set(),
    "languages": set(),
    "mysteries": set(),
    "codes": set(),
}
EXISTENZ = "_existiert"
EXISTENZ_LABEL = {"characters": ("geboren / taucht auf", "stirbt / verschwindet"),
                  "character_relations": ("beginnt", "endet (Bruch)"),
                  "jobs": ("beginnt", "endet"),
                  "locations": ("entsteht", "vergeht / wird abgerissen"),
                  "organizations": ("gegründet", "aufgelöst"),
                  "technologies": ("erstes Auftreten", "verschwindet"),
                  "peoples": ("tritt auf", "verschwindet"),
                  "languages": ("entsteht", "stirbt aus"),
                  "mysteries": ("entsteht", "endet"),
                  "codes": ("taucht auf", "verschwindet")}

SCHEMA = """
CREATE TABLE IF NOT EXISTS zeitstaende (
    id INTEGER PRIMARY KEY,
    tabelle TEXT NOT NULL,
    eintrag_id INTEGER NOT NULL,
    ab REAL NOT NULL,
    feld TEXT NOT NULL,
    wert TEXT,
    anlass TEXT,
    event_id INTEGER REFERENCES events(id) ON DELETE SET NULL,
    visibility TEXT NOT NULL DEFAULT 'offen' CHECK (visibility IN ('offen', 'backstage')),
    created_by TEXT NOT NULL DEFAULT 'nutzer' CHECK (created_by IN ('nutzer', 'ki', 'system')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (tabelle, eintrag_id, feld, ab)
);
CREATE INDEX IF NOT EXISTS idx_zeitstaende_eintrag ON zeitstaende(tabelle, eintrag_id, ab);
"""


def zeitfaehig(table: str) -> bool:
    return table in TABELLEN


def felder(table: str) -> list:
    """Felder mit Zeitachse: [(spalte, label, typ, geheim)]."""
    if table not in TABELLEN:
        return []
    return [(f[0], f[1], f[2], f[4]) for f in service.ENTITIES[table]["fields"] if f[0] not in TABELLEN[table]]


def _check_table(table: str) -> None:
    if table not in TABELLEN:
        raise service.ValidationError(f"„{service.ENTITIES.get(table, {}).get('label', table)}“ hat keine Zeitachse.")


def _load_value(raw: Any) -> Any:
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return raw


# ---------------------------------------------------------------- Lesen

def _row(r) -> dict:
    return {"id": r["id"], "tabelle": r["tabelle"], "eintrag_id": r["eintrag_id"], "ab": r["ab"], "feld": r["feld"],
            "wert": _load_value(r["wert"]), "anlass": r["anlass"], "event_id": r["event_id"],
            "visibility": r["visibility"], "created_by": r["created_by"]}


def staende(conn: sqlite3.Connection, table: str, row_id: int) -> list:
    """Alle Zeitstände eines Eintrags, nach Zeit sortiert."""
    return [_row(r) for r in conn.execute(
        "SELECT * FROM zeitstaende WHERE tabelle = ? AND eintrag_id = ? ORDER BY ab, id", (table, int(row_id)))]


def laden(conn: sqlite3.Connection, table: str) -> dict:
    """Alle Zeitstände eines Bereichs: {eintrag_id: [stände nach Zeit]}."""
    out: dict = {}
    if table not in TABELLEN:
        return out
    for r in conn.execute("SELECT * FROM zeitstaende WHERE tabelle = ? ORDER BY eintrag_id, ab, id", (table,)):
        out.setdefault(r["eintrag_id"], []).append(_row(r))
    return out


def lebensspanne(changes: list) -> dict:
    """{ab, bis, bis_anlass} aus den _existiert-Einträgen (None = offen)."""
    life = [c for c in changes if c["feld"] == EXISTENZ]
    ab = next((c["ab"] for c in life if c["wert"]), None)
    end = next((c for c in reversed(life) if not c["wert"]), None)
    return {"ab": ab, "bis": end["ab"] if end else None, "bis_anlass": end["anlass"] if end else None}


def existiert(changes: list, t: float) -> bool:
    life = [c for c in changes if c["feld"] == EXISTENZ]
    if not life:
        return True
    past = [c for c in life if c["ab"] <= t]
    if past:
        return bool(past[-1]["wert"])
    return not life[0]["wert"]  # frühester Eintrag „endet“ → gab es schon vorher


def aufloesen(row: dict, changes: list, t: float | None, reveal: bool = True) -> dict | None:
    """Stand eines Datensatzes zur Weltzeit t (None = Grundstand). None, wenn es ihn zu t nicht gibt.
    Ergänzt "__zeit": Lebensspanne, frühere Werte (frueher) und wie viele Änderungen später noch kommen."""
    if not reveal:
        changes = [c for c in changes if c["visibility"] == "offen"]
    out = dict(row)
    info = {"anzahl": len([c for c in changes if c["feld"] != EXISTENZ]), **lebensspanne(changes),
            "frueher": {}, "spaeter": 0, "t": t, "geaendert": {}}
    if t is not None:
        if not existiert(changes, float(t)):
            return None
        for c in changes:
            if c["feld"] == EXISTENZ:
                continue
            if c["ab"] <= float(t):
                previous = out.get(c["feld"])
                if previous != c["wert"] and not service._empty(previous):
                    info["frueher"].setdefault(c["feld"], []).append(previous)
                out[c["feld"]] = c["wert"]
                info["geaendert"][c["feld"]] = c["ab"]
            else:
                info["spaeter"] += 1
    out["__zeit"] = info
    return out


def rows_at(conn: sqlite3.Connection, table: str, t: float | None, reveal: bool = True, where: str = "",
            params: tuple = ()) -> list:
    """Rohe Zeilen (dict) eines Bereichs zum Zeitpunkt t; Einträge, die es zu t nicht gibt, fehlen."""
    rows = [dict(r) for r in conn.execute(f"SELECT * FROM {table} {where} ORDER BY id", params)]
    if table not in TABELLEN:
        return rows
    changes = laden(conn, table)
    out = []
    for r in rows:
        resolved = aufloesen(r, changes.get(r["id"], []), t, reveal)
        if resolved is not None:
            out.append(resolved)
    return out


def name_varianten(conn: sqlite3.Connection, table: str) -> dict:
    """Alle Namen je Eintrag über die Zeit (Grundstand zuerst): {id: [namen]} – für Suche und Namensverzeichnis."""
    if table not in TABELLEN:
        return {}
    title = service.ENTITIES[table]["title"]
    out: dict = {}
    for r in conn.execute("SELECT eintrag_id, wert FROM zeitstaende WHERE tabelle = ? AND feld = ? ORDER BY ab",
                          (table, title)):
        value = _load_value(r["wert"])
        if not service._empty(value):
            out.setdefault(r["eintrag_id"], []).append(str(value))
    return out


def bereich(conn: sqlite3.Connection) -> dict:
    """Spanne der bekannten Weltzeit (Ereignisse, Folgen, Zeitstände, Zeit-Cursor, Wissen) für den Schieberegler."""
    values = []
    for sql in ("SELECT MIN(world_time), MAX(world_time) FROM events",
                "SELECT MIN(world_start), MAX(world_end) FROM episodes",
                "SELECT MIN(ab), MAX(ab) FROM zeitstaende",
                "SELECT MIN(world_time_cursor), MAX(world_time_cursor) FROM threads",
                "SELECT MIN(since_world_time), MAX(since_world_time) FROM knowledge"):
        try:
            values += [v for v in conn.execute(sql).fetchone() if v is not None]
        except sqlite3.OperationalError:
            continue
    jetzt = conn.execute("SELECT MAX(world_time_cursor) FROM threads").fetchone()[0]
    if not values:
        return {"min": 0.0, "max": 100.0, "jetzt": jetzt}
    low, high = float(min(values)), float(max(values))
    if high - low < 1e-9:
        low, high = low - 10, high + 10
    return {"min": low, "max": high, "jetzt": jetzt}


def jetzt(conn: sqlite3.Connection) -> float | None:
    """„Gegenwart“ der Welt: der späteste Zeit-Cursor der Stränge (None = keine Stränge)."""
    return conn.execute("SELECT MAX(world_time_cursor) FROM threads").fetchone()[0]


# ---------------------------------------------------------------- Schreiben

def _coerce(conn: sqlite3.Connection, table: str, column: str, value: Any) -> Any:
    if column == EXISTENZ:
        return value in (True, 1, "1", "true", "ja", "on")
    allowed = {f[0] for f in felder(table)}
    if column not in allowed:
        label = service._field_map(table)[column][1] if column in service._field_map(table) else column
        raise service.ValidationError(f"„{label}“ ändert sich nicht über die Zeit.")
    coerced = service._coerce(table, column, value)
    service._check_ref(conn, table, column, coerced)
    return coerced


def setzen(conn: sqlite3.Connection, table: str, row_id: int, ab, werte: dict, anlass: str | None = None,
           event_id: int | None = None, actor: str = "nutzer", visibility: str | None = None) -> list:
    """Zeitstände anlegen: ab Weltzeit `ab` gelten `werte` ({spalte: wert}, Lebensspanne über "existiert": bool).
    Gleiches Feld zur gleichen Zeit wird ersetzt. Abgeleitete Felder (Ebene aus Art, Name aus Vor-/Nachname) ziehen mit."""
    _check_table(table)
    current = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (int(row_id),)).fetchone()
    if current is None:
        raise LookupError("Datensatz nicht gefunden.")
    try:
        ab = float(ab)
    except (TypeError, ValueError):
        raise service.ValidationError("„Ab Weltzeit“ muss eine Zahl sein.")
    werte = dict(werte or {})
    if "existiert" in werte:
        werte[EXISTENZ] = werte.pop("existiert")
    if not werte:
        raise service.ValidationError("Keine Änderung angegeben.")
    if visibility not in service.VIS:
        visibility = current["visibility"]
    # abgeleitete Felder wie beim normalen Speichern
    state = aufloesen(dict(current), staende(conn, table, row_id), ab) or dict(current)
    extra = {k: v for k, v in service._derive_level(table, {k: v for k, v in werte.items() if k != EXISTENZ},
                                                     state).items() if k not in werte}
    if table == "characters" and ({"first_name", "last_name"} & set(werte)) and "name" not in werte:
        old = service.compose_name(state.get("first_name"), state.get("last_name"))
        if state.get("name") == old or service._empty(state.get("name")):
            new = service.compose_name(werte.get("first_name", state.get("first_name")),
                                       werte.get("last_name", state.get("last_name")))
            if new:
                extra["name"] = new
    werte.update(extra)
    ids = []
    for column, value in werte.items():
        coerced = _coerce(conn, table, column, value)
        conn.execute(
            "INSERT INTO zeitstaende (tabelle, eintrag_id, ab, feld, wert, anlass, event_id, visibility, created_by) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(tabelle, eintrag_id, feld, ab) DO UPDATE SET "
            "wert = excluded.wert, anlass = COALESCE(excluded.anlass, anlass), event_id = COALESCE(excluded.event_id, event_id), "
            "visibility = excluded.visibility",
            (table, int(row_id), ab, column, json.dumps(coerced, ensure_ascii=False), (anlass or "").strip() or None,
             event_id, visibility, actor))
        ids.append(conn.execute("SELECT id FROM zeitstaende WHERE tabelle = ? AND eintrag_id = ? AND feld = ? AND ab = ?",
                                (table, int(row_id), column, ab)).fetchone()[0])
    labels = {f[0]: f[1] for f in service.ENTITIES[table]["fields"]}
    service.audit(conn, actor, "zeitstand", table, int(row_id),
                  detail=f"ab {ab:g}: " + ", ".join("Lebensspanne" if c == EXISTENZ else labels.get(c, c) for c in werte),
                  backstage=visibility == "backstage")
    return ids


def lebensspanne_setzen(conn: sqlite3.Connection, table: str, row_id: int, ab, bis, anlass_bis: str | None = None,
                        actor: str = "nutzer") -> dict:
    """Lebensspanne festlegen (leer = offen). Vorhandene _existiert-Einträge werden ersetzt."""
    _check_table(table)
    if conn.execute(f"SELECT 1 FROM {table} WHERE id = ?", (int(row_id),)).fetchone() is None:
        raise LookupError("Datensatz nicht gefunden.")

    def num(value, label):
        if value in (None, ""):
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            raise service.ValidationError(f"„{label}“ muss eine Zahl sein.")

    ab, bis = num(ab, "Ab"), num(bis, "Bis")
    if ab is not None and bis is not None and bis <= ab:
        raise service.ValidationError("„Bis“ muss nach „Ab“ liegen.")
    conn.execute("DELETE FROM zeitstaende WHERE tabelle = ? AND eintrag_id = ? AND feld = ?", (table, int(row_id), EXISTENZ))
    if ab is not None:
        setzen(conn, table, row_id, ab, {EXISTENZ: True}, actor=actor)
    if bis is not None:
        setzen(conn, table, row_id, bis, {EXISTENZ: False}, anlass=anlass_bis, actor=actor)
    if ab is None and bis is None:
        service.audit(conn, actor, "zeitstand", table, int(row_id), detail="Lebensspanne offen")
    return lebensspanne(staende(conn, table, row_id))


def entfernen(conn: sqlite3.Connection, zid: int, actor: str = "nutzer") -> None:
    row = conn.execute("SELECT * FROM zeitstaende WHERE id = ?", (int(zid),)).fetchone()
    if row is None:
        raise LookupError("Zeitstand nicht gefunden.")
    conn.execute("DELETE FROM zeitstaende WHERE id = ?", (int(zid),))
    service.audit(conn, actor, "zeitstand_entfernt", row["tabelle"], row["eintrag_id"],
                  detail=f"ab {row['ab']:g}: {row['feld']}")


def eintrag_entfernt(conn: sqlite3.Connection, table: str, row_id: int) -> None:
    """Beim Löschen eines Datensatzes: seine Zeitstände gehören mit dazu."""
    if table in TABELLEN:
        conn.execute("DELETE FROM zeitstaende WHERE tabelle = ? AND eintrag_id = ?", (table, int(row_id)))


# ---------------------------------------------------------------- Für die KI

def verlauf_fuer_ki(changes: list) -> list:
    """Kompakt: [{ab, feld, wert, anlass}] (Lebensspanne als feld „existiert“)."""
    out = []
    for c in changes:
        item = {"ab": c["ab"], "feld": "existiert" if c["feld"] == EXISTENZ else c["feld"], "wert": c["wert"]}
        if c.get("anlass"):
            item["anlass"] = c["anlass"]
        out.append(item)
    return out


def snapshot_rows(conn: sqlite3.Connection, table: str, columns: list, at: float | None = None,
                  where: str = "", params: tuple = ()) -> list:
    """Zeilen für den KI-Kontext. at=None: Grundstand + kompletter „verlauf“.
    at=T: Stand zu T; Einträge, die es zu T noch nicht (oder nicht mehr) gibt, fehlen bzw. tragen „endete_ab“;
    frühere Werte stehen unter „frueher“, Späteres wird nicht verraten."""
    rows = [dict(r) for r in conn.execute(f"SELECT {', '.join(columns)} FROM {table} {where} ORDER BY id", params)]
    changes = laden(conn, table) if table in TABELLEN else {}
    out = []
    for r in rows:
        mine = changes.get(r["id"], [])
        if at is None:
            item = {k: v for k, v in r.items() if not service._empty(v)}
            if mine:
                item["verlauf"] = verlauf_fuer_ki(mine)
            out.append(item)
            continue
        resolved = aufloesen(r, mine, float(at))
        if resolved is None:
            life = lebensspanne(mine)
            if life["bis"] is not None and life["bis"] <= float(at):  # schon vergangen: kurz erwähnen
                item = {k: v for k, v in aufloesen(r, [c for c in mine if c["feld"] != EXISTENZ], life["bis"]).items()
                        if k in columns and not service._empty(v)}
                item["endete_ab"] = life["bis"]
                if life["bis_anlass"]:
                    item["endete_weil"] = life["bis_anlass"]
                out.append(item)
            continue
        zeit = resolved.pop("__zeit")
        item = {k: v for k, v in resolved.items() if k in columns and not service._empty(v)}
        if zeit["frueher"]:
            item["frueher"] = zeit["frueher"]
        if zeit["ab"] is not None:
            item["seit"] = zeit["ab"]
        out.append(item)
    return out
