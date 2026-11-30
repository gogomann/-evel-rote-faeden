"""SQLite-Zugriff und zeitbezogene, explizit begrenzte Kanonabfragen."""

from __future__ import annotations

import sqlite3
from pathlib import Path


def connect(path: str | Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize(connection: sqlite3.Connection) -> None:
    schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
    connection.executescript(schema)


def character_at(connection: sqlite3.Connection, character_id: int, world_time: float) -> dict:
    """Return only recorded status, place and knowledge valid at world_time (Zeitachse: zeitstaende).

    Absence of a recorded status or location means unknown, not dead or absent.
    This is not a complete world snapshot or an authorization boundary.
    """
    from .zeit import aufloesen, staende
    character = connection.execute("SELECT * FROM characters WHERE id = ?", (character_id,)).fetchone()
    if character is None:
        raise ValueError(f"Unbekannte Figur: {character_id}")
    state = aufloesen(dict(character), staende(connection, "characters", character_id), world_time) or {}
    place = state.get("location_id")
    locations = connection.execute("SELECT id, name FROM locations WHERE id = ?", (place,)).fetchall() if place else []
    knowledge = connection.execute(
        "SELECT content, since_world_time, source, status FROM knowledge "
        "WHERE character_id = ? AND since_world_time <= ? ORDER BY since_world_time, id",
        (character_id, world_time),
    ).fetchall()
    return {
        "character": {"id": character["id"], "name": state.get("name", character["name"]),
                      "people_id": state.get("people_id", character["people_id"])},
        "existiert": bool(state),
        "status": state.get("status") or "unbekannt",
        "locations": [dict(row) for row in locations],
        "knowledge": [dict(row) for row in knowledge],
    }


def eligible_ripples(connection: sqlite3.Connection, thread_id: int, world_time: float) -> list[dict]:
    rows = connection.execute(
        "SELECT id, source_event_id, earliest_world_time, effect FROM ripples "
        "WHERE target_thread_id = ? AND done = 0 AND earliest_world_time <= ? "
        "ORDER BY earliest_world_time, id", (thread_id, world_time)
    ).fetchall()
    return [dict(row) for row in rows]
