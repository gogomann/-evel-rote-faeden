"""Mehrere Welten: jede Welt ist eine eigene SQLite-Datei im Ordner welten/."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import unicodedata
from contextlib import contextmanager
from pathlib import Path

from . import service
from .database import connect
from .migrations import migrate
from .seed import seed_from_rules

ROOT = Path(__file__).resolve().parent.parent
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")


def worlds_dir() -> Path:
    path = Path(os.environ.get("STORY_WORLDS_DIR", ROOT / "welten"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def slugify(name: str) -> str:
    text = name.lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text[:48] or "welt"


def path_for(slug: str) -> Path:
    if not SLUG_RE.match(slug):
        raise service.ValidationError("Ungültiger Weltname.")
    return worlds_dir() / f"{slug}.sqlite3"


@contextmanager
def open_world(slug: str):
    path = path_for(slug)
    if not path.exists():
        if (worlds_dir() / f"{slug}.tresor.json").exists():
            raise LookupError("Diese Welt ist gesperrt – bitte erst mit dem Passwort entsperren.")
        raise LookupError("Welt nicht gefunden.")
    conn = connect(path)
    conn.execute("PRAGMA busy_timeout = 5000")
    try:
        migrate(conn, path)
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def list_worlds() -> list:
    out = []
    for path in sorted(worlds_dir().glob("*.sqlite3")):
        slug = path.stem
        if not SLUG_RE.match(slug):
            continue
        name, description, parallel = slug, "", None
        try:
            with open_world(slug) as conn:
                m = service.meta(conn)
                name = m.get("name", slug)
                description = m.get("beschreibung", "")
                parallel = _parallel_von(m.get("abzweig"))
        except (sqlite3.DatabaseError, RuntimeError) as exc:
            description = f"Fehler beim Öffnen: {exc}"
        out.append({"slug": slug, "name": name, "beschreibung": description, "parallel_von": parallel,
                    "geschuetzt": (worlds_dir() / f"{slug}.tresor.json").exists()})
    from . import tresor
    out += tresor.gesperrte_welten()
    return sorted(out, key=lambda w: w["slug"])


def belegt(slug: str) -> bool:
    """Kurzname vergeben (auch von einer gesperrten Welt)?"""
    return path_for(slug).exists() or (worlds_dir() / f"{slug}.tresor.json").exists()


def _parallel_von(raw) -> dict | None:
    """Parallelwelt? → {slug, name, am} der Urwelt (siehe parallelwelt.py)."""
    try:
        data = json.loads(raw) if raw else None
    except (TypeError, ValueError):
        return None
    if not isinstance(data, dict) or not data.get("von"):
        return None
    return {"slug": data["von"], "name": data.get("von_name") or data["von"], "am": data.get("am")}


def create_world(name: str, description: str = "", seed: bool = True) -> str:
    if not name or not name.strip():
        raise service.ValidationError("Name der Welt fehlt.")
    slug = slugify(name)
    path = path_for(slug)
    if belegt(slug):
        raise service.ValidationError(f"Eine Welt „{slug}“ existiert bereits.")
    conn = connect(path)
    try:
        migrate(conn, path)
        service.set_meta(conn, "name", name.strip())
        service.set_meta(conn, "beschreibung", (description or "").strip())
        if seed:
            seed_from_rules(conn)
        service.audit(conn, "nutzer", "welt_angelegt", detail=name.strip())
        conn.commit()
    except Exception:
        conn.close()
        path.unlink(missing_ok=True)
        raise
    conn.close()
    return slug


# ---------------------------------------------------------------- Sicherungen

def list_backups() -> list:
    folder = worlds_dir() / "backups"
    if not folder.exists():
        return []
    out = []
    for path in sorted(folder.glob("*.sqlite3"), key=lambda p: p.stat().st_mtime, reverse=True):
        stat = path.stat()
        out.append({"datei": path.name, "groesse": stat.st_size,
                    "zeit": __import__("time").strftime("%Y-%m-%d %H:%M", __import__("time").localtime(stat.st_mtime))})
    return out


def restore_backup(filename: str) -> str:
    """Stellt eine Sicherung als NEUE Welt wieder her – das Original und die Sicherung bleiben unverändert."""
    folder = (worlds_dir() / "backups").resolve()
    source = (folder / filename).resolve()
    if source.parent != folder or source.suffix != ".sqlite3" or not source.exists():
        raise service.ValidationError("Sicherung nicht gefunden.")
    import time as _time
    base = slugify(source.stem)[:30]
    slug = slugify(f"{base}-wiederhergestellt-{_time.strftime('%Y%m%d-%H%M%S')}")
    target = path_for(slug)
    src = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)
        check = dst.execute("PRAGMA integrity_check").fetchone()[0]
        if check != "ok":
            raise service.ValidationError(f"Sicherung ist beschädigt: {check}")
    finally:
        src.close()
        dst.close()
    with open_world(slug) as conn:
        problems = conn.execute("PRAGMA foreign_key_check").fetchall()
        name = service.meta(conn).get("name", base)
        service.set_meta(conn, "name", f"{name} (wiederhergestellt {_time.strftime('%d.%m. %H:%M')})")
        service.audit(conn, "nutzer", "wiederherstellung", detail=f"{filename}; Fremdschlüsselprobleme: {len(problems)}")
    return slug


# ---------------------------------------------------------------- Steckbrief (Einstellungen → Diese Welt)

def _size(path: Path) -> tuple:
    """(Bytes, Dateien) einer Datei oder eines Ordners (rekursiv)."""
    if path.is_file():
        return path.stat().st_size, 1
    total = count = 0
    if path.is_dir():
        for item in path.rglob("*"):
            if item.is_file():
                total += item.stat().st_size
                count += 1
    return total, count


def _backups_of(slug: str, mit_tresor: bool = False) -> list:
    """Sicherungen dieser Welt (Dateiname <slug>-<anlass>-<zeit>.sqlite3, verschlüsselt mit .swt dahinter);
    längere Namen anderer Welten zählen nicht mit."""
    folder = worlds_dir() / "backups"
    if not folder.exists():
        return []
    others = {p.name.split(".", 1)[0] for p in list(worlds_dir().glob("*.sqlite3")) + list(worlds_dir().glob("*.tresor.json"))}
    others = [o for o in others if o != slug and o.startswith(slug + "-")]
    stamp = re.compile(r"-\d{8}-\d{6}-\d{6}$")
    patterns = [f"{slug}-*.sqlite3"] + ([f"{slug}-*.sqlite3.swt"] if mit_tresor else [])
    found = [p for pattern in patterns for p in folder.glob(pattern)]
    return [p for p in found if stamp.search(p.name.split(".", 1)[0])
            and not any(p.name.startswith(o + "-") for o in others)]


def _one(conn: sqlite3.Connection, sql: str, args: tuple = ()):
    try:
        row = conn.execute(sql, args).fetchone()
    except sqlite3.OperationalError:  # ältere Datenbank ohne diese Tabelle/Spalte
        return None
    return row[0] if row else None


def _local(ts):
    """SQLite-CURRENT_TIMESTAMP (UTC) → Ortszeit „JJJJ-MM-TT HH:MM“."""
    import calendar
    import time as _time
    try:
        return _time.strftime("%Y-%m-%d %H:%M", _time.localtime(calendar.timegm(_time.strptime(str(ts)[:19], "%Y-%m-%d %H:%M:%S"))))
    except (TypeError, ValueError):
        return ts


def steckbrief(slug: str, reveal: bool = False) -> dict:
    """Alle Eckdaten einer Welt: Name, seit wann, Größe auf der Platte, Bestand, Folgen, Hörbücher, KI-Nutzung, Offenes."""
    import time as _time
    path = path_for(slug)
    with open_world(slug) as conn:
        m = service.meta(conn)
        stats = service.stats(conn)
        gaps = service.gaps(conn, reveal)
        angelegt = _local(_one(conn, "SELECT MIN(ts) FROM audit_log WHERE action = 'welt_angelegt'")
                          or _one(conn, "SELECT MIN(ts) FROM audit_log"))
        geaendert = _local(_one(conn, "SELECT MAX(ts) FROM audit_log"))
        folgen = {
            "anzahl": _one(conn, "SELECT COUNT(*) FROM episodes WHERE COALESCE(form, 'folge') <> 'geschichte'") or 0,
            "geschichten": _one(conn, "SELECT COUNT(*) FROM episodes WHERE form = 'geschichte'") or 0,
            "woerter": _one(conn, "SELECT COALESCE(SUM(word_count), 0) FROM episodes") or 0,
            "erste": _one(conn, "SELECT MIN(created_at) FROM episodes"),
            "letzte": _one(conn, "SELECT title FROM episodes ORDER BY COALESCE(created_at, '') DESC, id DESC LIMIT 1"),
            "letzte_am": _one(conn, "SELECT MAX(created_at) FROM episodes"),
            "nicht_fertig": _one(conn, "SELECT COUNT(*) FROM episodes WHERE status <> 'fertig'") or 0,
        }
        weltzeit = {"bis": _one(conn, "SELECT MAX(world_end) FROM episodes"),
                    "von": _one(conn, "SELECT MIN(world_start) FROM episodes"),
                    "straenge_aktiv": _one(conn, "SELECT COUNT(*) FROM threads WHERE status = 'aktiv'") or 0}
        ki = {"laeufe": _one(conn, "SELECT COUNT(*) FROM ai_runs") or 0,
              "laeufe_fehler": _one(conn, "SELECT COUNT(*) FROM ai_runs WHERE status = 'fehler'") or 0,
              "aufrufe": _one(conn, "SELECT COUNT(*) FROM ai_calls") or 0,
              "zeichen": _one(conn, "SELECT COALESCE(SUM(prompt_chars), 0) + COALESCE(SUM(response_chars), 0) FROM ai_calls") or 0,
              "modelle": [r[0] for r in conn.execute("SELECT model, COUNT(*) n FROM ai_calls WHERE model IS NOT NULL "
                                                     "GROUP BY model ORDER BY n DESC LIMIT 8")]
              if _one(conn, "SELECT COUNT(*) FROM ai_calls") else [],
              "letzter_lauf": _local(_one(conn, "SELECT MAX(started_at) FROM ai_runs"))}
        offen = {"luecken": len(gaps["items"]) + gaps["hidden"],
                 "vorschlaege": _one(conn, "SELECT COUNT(*) FROM proposals WHERE status = 'offen'") or 0,
                 "impulse": _one(conn, "SELECT COUNT(*) FROM impulses WHERE status = 'offen'") or 0,
                 "raetsel": _one(conn, "SELECT COUNT(*) FROM mysteries WHERE status <> 'aufgeloest'") or 0,
                 "codes": _one(conn, "SELECT COUNT(*) FROM codes WHERE COALESCE(resolved, 0) = 0") or 0}
        schema = _one(conn, "PRAGMA user_version")
        aenderungen = _one(conn, "SELECT COUNT(*) FROM audit_log") or 0
    from . import tresor
    db = sum(_size(p)[0] for p in (path, path.with_name(path.name + "-wal"), path.with_name(path.name + "-shm")))
    audio, audio_files = _size(worlds_dir() / "audio" / slug)
    hoerbuecher = len(list((worlds_dir() / "audio" / slug).glob("*.mp3"))) if (worlds_dir() / "audio" / slug).is_dir() else 0
    backups = _backups_of(slug, mit_tresor=True)
    backup_bytes = sum(p.stat().st_size for p in backups)
    return {
        "slug": slug, "name": m.get("name", slug), "beschreibung": m.get("beschreibung", ""),
        "datei": str(path), "parallel_von": _parallel_von(m.get("abzweig")),
        "angelegt": angelegt, "geaendert": geaendert or _time.strftime("%Y-%m-%d %H:%M", _time.localtime(path.stat().st_mtime)),
        "groesse": {"datenbank": db, "audio": audio, "audio_dateien": audio_files, "hoerbuecher": hoerbuecher,
                    "sicherungen": backup_bytes, "sicherungen_anzahl": len(backups), "gesamt": db + audio + backup_bytes},
        "bestand": stats, "folgen": folgen, "weltzeit": weltzeit, "ki": ki, "offen": offen,
        "aenderungen": aenderungen, "schema": schema, "tresor": tresor.status(slug),
    }


def umbenennen(slug: str, name: str, beschreibung: str | None = None) -> dict:
    """Anzeigename (und Beschreibung) ändern. Datei und Ordner behalten ihren Kurznamen, damit Hörbücher, Exporte,
    Sicherungen und Parallelwelten ihre Verweise behalten."""
    name = (name or "").strip()
    if not name:
        raise service.ValidationError("Name der Welt fehlt.")
    if len(name) > 120:
        raise service.ValidationError("Name bitte höchstens 120 Zeichen.")
    with open_world(slug) as conn:
        old = service.meta(conn).get("name", slug)
        service.set_meta(conn, "name", name)
        if beschreibung is not None:
            service.set_meta(conn, "beschreibung", beschreibung.strip()[:2000])
        if old != name:
            service.audit(conn, "nutzer", "welt_umbenannt", detail=f"{old} → {name}")
    from . import tresor
    tresor.name_aktualisieren(slug, name)
    return {"slug": slug, "name": name}
