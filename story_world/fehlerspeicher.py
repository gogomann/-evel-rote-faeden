"""Fehlerspeicher: merkt sich je Aufgabe, Anbieter und Modell, was schiefging – damit der nächste Aufruf den Fehler umgeht.

- Wiederholte Fehler (Endlosschleife, Zeitüberschreitung, kein gültiges JSON, leere Antwort …) stellen das Modell für diese
  Aufgabe eine Weile ans Ende der Modellkette: die nächste Wahl kommt sofort dran, statt erst wieder zu scheitern.
  Ein Erfolg setzt die Serie zurück. Ist kein anderes Modell da, wird das gesperrte trotzdem benutzt.
- Gelerntes je Anbieter und Modell (größeres Token-Budget, abgelehnte Parameter, Mittel gegen Schleifen) bleibt über einen
  Neustart erhalten, damit nicht jeder Lauf erst denselben Fehlversuch macht.

Liegt app-weit in der Qualitäts-Datenbank (nicht im Git). Fehler hier dürfen nie einen Lauf gefährden.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time

from . import quality

# art: (Fehler in Folge bis zur Sperre, Pause in Stunden – verdoppelt sich mit jedem weiteren Fehler, höchstens 72 h)
ARTEN = {
    "schleife": (1, 12),     # Modell wiederholt sich endlos
    "zeit": (2, 6),          # keine/zu langsame Antwort
    "budget": (2, 6),        # Token-Budget auch nach Vergrößerung verbraucht
    "leer": (2, 6),          # leere Antwort
    "json": (2, 12),         # auch nach Korrekturrunde kein gültiges JSON
    "verbindung": (3, 1),    # Anbieter nicht erreichbar
    "anbieter": (3, 1),      # HTTP-Fehler, Kontingent …
    "sonstig": (3, 1),
}
TEXT = {"schleife": "wiederholt sich endlos", "zeit": "antwortet zu langsam", "budget": "verbraucht das Token-Budget",
        "leer": "liefert leere Antworten", "json": "liefert kein gültiges JSON", "verbindung": "nicht erreichbar",
        "anbieter": "Anbieter meldet Fehler", "sonstig": "Fehler"}
TRANSPORT = tuple(a for a in ARTEN if a != "json")  # was ein erfolgreicher Aufruf zurücksetzt

SCHEMA = """
CREATE TABLE IF NOT EXISTS modell_fehler (
    aufgabe TEXT NOT NULL,
    modell TEXT NOT NULL,
    art TEXT NOT NULL,
    serie INTEGER NOT NULL DEFAULT 0,
    anzahl INTEGER NOT NULL DEFAULT 0,
    zuletzt REAL,
    gesperrt_bis REAL NOT NULL DEFAULT 0,
    text TEXT,
    PRIMARY KEY (aufgabe, modell, art)
);
CREATE TABLE IF NOT EXISTS modell_gelernt (
    schluessel TEXT PRIMARY KEY,
    wert TEXT NOT NULL,
    zeit TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime'))
);
"""
_LOCK = threading.Lock()
_READY: set = set()


def _connect() -> sqlite3.Connection:
    conn = quality.connect()
    key = str(quality.path())
    if key not in _READY:
        conn.executescript(SCHEMA)
        _READY.add(key)
    return conn


def art_von(error: str) -> str:
    low = (error or "").lower()
    if "schleife" in low or "wiederholt sich" in low:
        return "schleife"
    if "token-budget" in low or "abgeschnitten" in low:
        return "budget"
    if "timed out" in low or "timeout" in low or "zeitüberschreitung" in low or "zu langsam" in low:
        return "zeit"
    if "leere antwort" in low:
        return "leer"
    if "json" in low:
        return "json"
    if "nicht erreichbar" in low or "connection" in low or "verbindung" in low or "urlopen" in low:
        return "verbindung"
    if "http " in low or "kontingent" in low or "quota" in low or "rate limit" in low or "429" in low:
        return "anbieter"
    return "sonstig"


def fehler(aufgabe: str, modell: str, art: str, text: str = "") -> None:
    """Fehlschlag merken; ab der Schwelle wird das Modell für diese Aufgabe eine Weile ans Ende gestellt."""
    if not aufgabe or not modell:
        return
    art = art if art in ARTEN else "sonstig"
    limit, hours = ARTEN[art]
    now = time.time()
    try:
        with _LOCK:
            conn = _connect()
            try:
                row = conn.execute("SELECT serie, anzahl FROM modell_fehler WHERE aufgabe = ? AND modell = ? AND art = ?",
                                   (aufgabe, modell, art)).fetchone()
                serie, anzahl = (row[0] + 1, row[1] + 1) if row else (1, 1)
                until = now + min(72.0, hours * 2 ** (serie - limit)) * 3600 if serie >= limit else 0
                conn.execute("INSERT OR REPLACE INTO modell_fehler (aufgabe, modell, art, serie, anzahl, zuletzt, "
                             "gesperrt_bis, text) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                             (aufgabe, modell, art, serie, anzahl, now, until, (text or "")[:300]))
                conn.commit()
            finally:
                conn.close()
    except sqlite3.Error:
        pass


def erfolg(aufgabe: str, modell: str, arten: tuple = TRANSPORT) -> None:
    """Erfolg setzt die Fehlerserie zurück und hebt die Sperre auf (Anzahl bleibt als Verlauf)."""
    if not aufgabe or not modell:
        return
    try:
        with _LOCK:
            conn = _connect()
            try:
                conn.execute(f"UPDATE modell_fehler SET serie = 0, gesperrt_bis = 0 WHERE aufgabe = ? AND modell = ? "
                             f"AND art IN ({','.join('?' * len(arten))}) AND (serie > 0 OR gesperrt_bis > 0)",
                             (aufgabe, modell, *arten))
                conn.commit()
            finally:
                conn.close()
    except sqlite3.Error:
        pass


def sperren(aufgabe: str) -> dict:
    """{modell: {art, bis, text}} – alle derzeit gesperrten Modelle einer Aufgabe."""
    try:
        with _LOCK:
            conn = _connect()
            try:
                rows = conn.execute("SELECT modell, art, gesperrt_bis, text FROM modell_fehler WHERE aufgabe = ? "
                                    "AND gesperrt_bis > ? ORDER BY gesperrt_bis DESC", (aufgabe, time.time())).fetchall()
            finally:
                conn.close()
    except sqlite3.Error:
        return {}
    out: dict = {}
    for r in rows:
        out.setdefault(r[0], {"art": r[1], "bis": r[2], "text": r[3], "grund": TEXT.get(r[1], r[1])})
    return out


def ordnen(aufgabe: str, chain: list, label) -> tuple:
    """(Kette, übersprungen): gesperrte Modelle wandern ans Ende – als letzte Rettung bleiben sie drin."""
    if len(chain) < 2:
        return chain, []
    blocked = sperren(aufgabe)
    if not blocked:
        return chain, []
    free = [e for e in chain if label(e) not in blocked]
    if not free:
        return chain, []
    back = [e for e in chain if label(e) in blocked]
    return free + back, [(label(e), blocked[label(e)]) for e in back]


def liste() -> list:
    try:
        with _LOCK:
            conn = _connect()
            try:
                rows = conn.execute("SELECT * FROM modell_fehler ORDER BY gesperrt_bis DESC, zuletzt DESC").fetchall()
            finally:
                conn.close()
    except sqlite3.Error:
        return []
    now = time.time()
    out = []
    for r in rows:
        d = dict(r)
        d["gesperrt"] = d["gesperrt_bis"] > now
        d["bis_text"] = time.strftime("%d.%m. %H:%M", time.localtime(d["gesperrt_bis"])) if d["gesperrt"] else ""
        d["zuletzt_text"] = time.strftime("%d.%m. %H:%M", time.localtime(d["zuletzt"])) if d.get("zuletzt") else ""
        d["grund"] = TEXT.get(d["art"], d["art"])
        out.append(d)
    return out


def freigeben(aufgabe: str | None = None, modell: str | None = None) -> int:
    """Sperren von Hand aufheben (alle, je Aufgabe oder je Modell)."""
    sql, params = "UPDATE modell_fehler SET serie = 0, gesperrt_bis = 0 WHERE 1 = 1", []
    if aufgabe:
        sql += " AND aufgabe = ?"
        params.append(aufgabe)
    if modell:
        sql += " AND modell = ?"
        params.append(modell)
    with _LOCK:
        conn = _connect()
        try:
            n = conn.execute(sql, params).rowcount
            conn.commit()
        finally:
            conn.close()
    return n


# ---------------------------------------------------------------- Gelerntes je Anbieter und Modell

def gelernt_laden() -> dict:
    try:
        with _LOCK:
            conn = _connect()
            try:
                return {r[0]: json.loads(r[1]) for r in conn.execute("SELECT schluessel, wert FROM modell_gelernt")}
            finally:
                conn.close()
    except (sqlite3.Error, ValueError):
        return {}


def gelernt_speichern(schluessel: str, wert) -> None:
    try:
        with _LOCK:
            conn = _connect()
            try:
                if wert is None:
                    conn.execute("DELETE FROM modell_gelernt WHERE schluessel = ?", (schluessel,))
                else:
                    conn.execute("INSERT OR REPLACE INTO modell_gelernt (schluessel, wert) VALUES (?, ?)",
                                 (schluessel, json.dumps(wert, ensure_ascii=False)))
                conn.commit()
            finally:
                conn.close()
    except sqlite3.Error:
        pass
