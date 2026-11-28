"""Fehler-Lösungs-Speicher (Service-Framework): Fehler sichern, Häufigkeit messen, Lösungen bewerten und wiederverwenden.

Ablauf (wie im Entwurf „Job → Prozess-Fehler → Fehler in DB suchen und deren Lösungen → Lösungen laufen → ok raus /
mit Fehler zurück → Lösungsversuche mit Bewertung → DB der Fehler“):

1. Ein Job meldet einen Fehler: Bereich (z. B. „lokalki“), Art (z. B. „kontext_zu_klein“) und ein Schlüssel
   (z. B. das Modell) bilden das Fehlerbild. Jedes Auftreten wird gezählt (Häufigkeit, zuerst, zuletzt, Beispiel).
2. Die möglichen Lösungen dieses Fehlerbilds werden nach ihrer bisherigen Erfolgsquote geordnet – was oft geholfen
   hat, kommt zuerst; neue Lösungen behalten die vom Aufrufer vorgegebene Reihenfolge.
3. Die Lösungen laufen nacheinander. Jeder Versuch wird mit Ergebnis gespeichert (Bewertung = Erfolgsquote).
4. Klappt eine, geht ihr Ergebnis zurück in den Job (die Warteschlange läuft weiter). Scheitern alle, geht der
   letzte Fehler weiter an den Aufrufer (z. B. nächste Wahl der Modellkette).

Gespeichert wird in story_world.fehler.sqlite3 im Programmordner (nur auf diesem Rechner, nicht im Repo).
"""

from __future__ import annotations

import os
import sqlite3
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_LOCK = threading.Lock()
SCHEMA = """
CREATE TABLE IF NOT EXISTS fehlerbilder (
    sig TEXT PRIMARY KEY, bereich TEXT NOT NULL, art TEXT NOT NULL, schluessel TEXT NOT NULL DEFAULT '',
    beispiel TEXT, anzahl INTEGER NOT NULL DEFAULT 0, zuerst TEXT, zuletzt TEXT);
CREATE TABLE IF NOT EXISTS loesungen (
    sig TEXT NOT NULL, loesung TEXT NOT NULL, versuche INTEGER NOT NULL DEFAULT 0, erfolge INTEGER NOT NULL DEFAULT 0,
    zuletzt TEXT, letzter_fehler TEXT, sekunden REAL NOT NULL DEFAULT 0, PRIMARY KEY (sig, loesung));
"""


class AlleGescheitert(RuntimeError):
    """Keine Lösung hat geholfen – trägt den letzten Fehler."""

    def __init__(self, message: str, last: BaseException | None = None):
        super().__init__(message)
        self.last = last


def db_path() -> Path:
    return Path(os.environ.get("STORY_FEHLER", ROOT / "story_world.fehler.sqlite3"))


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path()), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def signatur(bereich: str, art: str, schluessel: str = "") -> str:
    return f"{bereich}|{art}|{schluessel}"


def melden(bereich: str, art: str, schluessel: str = "", beispiel: str = "") -> str:
    """Auftreten eines Fehlerbilds zählen."""
    sig = signatur(bereich, art, schluessel)
    with _LOCK:
        conn = _connect()
        try:
            conn.execute("INSERT INTO fehlerbilder (sig, bereich, art, schluessel, beispiel, anzahl, zuerst, zuletzt) "
                         "VALUES (?, ?, ?, ?, ?, 1, ?, ?) ON CONFLICT(sig) DO UPDATE SET anzahl = anzahl + 1, "
                         "zuletzt = excluded.zuletzt, beispiel = excluded.beispiel",
                         (sig, bereich, art, schluessel, (beispiel or "")[:500], _now(), _now()))
            conn.commit()
        finally:
            conn.close()
    return sig


def _score(row) -> float:
    return ((row["erfolge"] if row else 0) + 1) / ((row["versuche"] if row else 0) + 2)


def ordnen(sig: str, namen: list) -> list:
    """Lösungsnamen nach Erfolgsquote (Laplace-geglättet), bei Gleichstand in der vorgegebenen Reihenfolge."""
    with _LOCK:
        conn = _connect()
        try:
            rows = {r["loesung"]: r for r in conn.execute("SELECT * FROM loesungen WHERE sig = ?", (sig,))}
        finally:
            conn.close()
    return sorted(namen, key=lambda n: (-_score(rows.get(n)), namen.index(n)))


def bewerten(sig: str, loesung: str, ok: bool, fehler: str = "", sekunden: float = 0.0) -> None:
    with _LOCK:
        conn = _connect()
        try:
            conn.execute("INSERT INTO loesungen (sig, loesung, versuche, erfolge, zuletzt, letzter_fehler, sekunden) "
                         "VALUES (?, ?, 1, ?, ?, ?, ?) ON CONFLICT(sig, loesung) DO UPDATE SET "
                         "versuche = versuche + 1, erfolge = erfolge + excluded.erfolge, zuletzt = excluded.zuletzt, "
                         "letzter_fehler = CASE WHEN excluded.erfolge = 1 THEN letzter_fehler ELSE excluded.letzter_fehler END, "
                         "sekunden = sekunden + excluded.sekunden",
                         (sig, loesung, 1 if ok else 0, _now(), None if ok else (fehler or "")[:500], round(sekunden, 1)))
            conn.commit()
        finally:
            conn.close()


def behandeln(bereich: str, art: str, loesungen: list, schluessel: str = "", beispiel: str = "", log=None):
    """Fehlerbild melden, Lösungen (Liste von (Name, Funktion ohne Argumente)) nach Erfolg geordnet ausprobieren,
    jeden Versuch bewerten. Gibt das Ergebnis der ersten erfolgreichen Lösung; sonst AlleGescheitert."""
    sig = melden(bereich, art, schluessel, beispiel)
    funcs = dict(loesungen)
    last = None
    for name in ordnen(sig, [n for n, _ in loesungen]):
        started = time.time()
        if log:
            log(f"Bekannter Fehler „{art}“ – Lösung „{name}“ wird versucht", "warnung")
        try:
            result = funcs[name]()
        except Exception as exc:  # noqa: BLE001 – jede gescheiterte Lösung wird bewertet, dann die nächste
            bewerten(sig, name, False, str(exc), time.time() - started)
            last = exc
            continue
        bewerten(sig, name, True, sekunden=time.time() - started)
        if log:
            log(f"Lösung „{name}“ hat geholfen", "ok")
        return result
    raise AlleGescheitert(f"Keine Lösung für „{art}“ hat geholfen: {last}", last)


def uebersicht(limit: int = 100) -> list:
    """Fehlerbilder mit Häufigkeit und ihren Lösungen samt Erfolgsquote – für die Oberfläche."""
    with _LOCK:
        conn = _connect()
        try:
            bilder = [dict(r) for r in conn.execute("SELECT * FROM fehlerbilder ORDER BY zuletzt DESC LIMIT ?", (limit,))]
            for b in bilder:
                b["loesungen"] = [dict(r, quote=round(100 * r["erfolge"] / r["versuche"]) if r["versuche"] else None)
                                  for r in conn.execute("SELECT * FROM loesungen WHERE sig = ? ORDER BY "
                                                        "CAST(erfolge AS REAL) / MAX(versuche, 1) DESC", (b["sig"],))]
        finally:
            conn.close()
    return bilder
