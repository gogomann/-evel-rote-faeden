"""Welt-Tresor: eine Welt mit Passwort verschlüsseln (Datenbank, Hörbücher/Audio, Sicherungen).

Zustände je Welt:
- ungeschützt: keine Datei welten/<slug>.tresor.json
- gesperrt: Tresor da, Datenbank nur als welten/<slug>.sqlite3.swt – die Welt lässt sich nicht öffnen
- entsperrt: Tresor da, Datenbank im Klartext, Schlüssel im Speicher – Story World sperrt beim Beenden
- offen ohne Schlüssel: Tresor da, Klartext liegt noch da, aber Story World wurde ohne Sperren beendet
  (Absturz, hartes Beenden) – mit dem Passwort entsperren, dann sperren

Kryptografie (Paket „cryptography“, liegt per pip --target in zusatz/py, damit alles im App-Ordner bleibt):
- Passwort → scrypt (n=2^15, r=8, p=1, 16 Byte Salz) → Schlüssel-Schlüssel (KEK)
- zufälliger Datenschlüssel (DEK, 256 bit), mit AES-256-GCM unter dem KEK abgelegt → Passwort ändern ohne Neuverschlüsselung
- jede Datei: AES-256-GCM in Stücken zu 1 MiB; Nonce = 8 Byte zufällig + Stücknummer; die Zusatzdaten enthalten
  Kopf, Stücknummer und „letztes Stück“ – Vertauschen, Kürzen oder Ändern fällt beim Entschlüsseln auf.

Verschlüsselte Dateien tragen die Endung .swt neben dem Originalnamen. Der Name der Welt steht im Klartext in der
Tresor-Datei, damit die Weltenliste sie auch gesperrt zeigen kann. Ohne Passwort gibt es keinen Weg zurück.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import shutil
import sqlite3
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG_DIR = ROOT / "zusatz" / "py"
if PKG_DIR.is_dir() and str(PKG_DIR) not in sys.path:
    sys.path.insert(0, str(PKG_DIR))

SUFFIX = ".swt"
MAGIC = b"SWT1"
CHUNK = 1 << 20
TAG = 16
KDF = {"name": "scrypt", "n": 1 << 15, "r": 8, "p": 1}
MIN_LEN = 8
PAKET = "cryptography>=42"

_KEYS: dict = {}  # slug → Datenschlüssel, solange entsperrt
_LOCK = threading.RLock()


class TresorError(RuntimeError):
    pass


# ---------------------------------------------------------------- Paket

def verfuegbar() -> bool:
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # noqa: F401
        return True
    except ImportError:
        return False


def einrichten(echo=print) -> bool:
    """„cryptography“ in zusatz/py installieren (bleibt im App-Ordner, kein Eingriff ins System-Python)."""
    if verfuegbar():
        return True
    PKG_DIR.mkdir(parents=True, exist_ok=True)
    echo("  Installiere die Verschlüsselung (Paket „cryptography“, ca. 5 MB, von pypi.org) …")
    cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--upgrade",
           "--target", str(PKG_DIR), PAKET]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    except (OSError, subprocess.SubprocessError) as exc:
        raise TresorError(f"Installation nicht möglich: {exc}")
    if result.returncode != 0:
        raise TresorError("Installation fehlgeschlagen: " + (result.stderr or result.stdout or "")[-600:])
    if str(PKG_DIR) not in sys.path:
        sys.path.insert(0, str(PKG_DIR))
    import importlib
    importlib.invalidate_caches()
    if not verfuegbar():
        raise TresorError("Paket installiert, lässt sich aber nicht laden – Story World bitte neu starten.")
    echo("  ✓ Verschlüsselung eingerichtet.")
    return True


def _aes(key: bytes):
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError:
        raise TresorError("Verschlüsselung ist nicht eingerichtet (Einstellungen → Diese Welt → „Verschlüsselung einrichten“).")
    return AESGCM(key)


# ---------------------------------------------------------------- Pfade

def _dir() -> Path:
    from . import worlds
    return worlds.worlds_dir()


def tresor_file(slug: str) -> Path:
    from . import worlds
    worlds.path_for(slug)  # prüft den Kurznamen
    return _dir() / f"{slug}.tresor.json"


def _db(slug: str) -> Path:
    from . import worlds
    return worlds.path_for(slug)


def _enc(path: Path) -> Path:
    return path.with_name(path.name + SUFFIX)


def _plain(path: Path) -> Path:
    return path.with_name(path.name[: -len(SUFFIX)])


def _scope(slug: str) -> list:
    """Alle Dateien der Welt außer der Datenbank (Klartext oder .swt): Audio-Ordner und Sicherungen."""
    from . import worlds
    files = []
    audio = _dir() / "audio" / slug
    if audio.is_dir():
        files += [p for p in audio.rglob("*") if p.is_file() and p.name != ".DS_Store"]
    files += worlds._backups_of(slug, mit_tresor=True)
    return files


# ---------------------------------------------------------------- Tresor-Datei

def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.b64decode(text.encode("ascii"))


def _kek(password: str, kdf: dict) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=_unb64(kdf["salt"]), n=kdf["n"], r=kdf["r"], p=kdf["p"],
                          maxmem=128 * 1024 * 1024, dklen=32)


def _aad(slug: str) -> bytes:
    return b"story-world-tresor-v1|" + slug.encode("utf-8")


def _read(slug: str) -> dict | None:
    path = tresor_file(slug)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise TresorError(f"Tresor-Datei von „{slug}“ ist nicht lesbar: {exc}")
    return data if isinstance(data, dict) else None


def _write(slug: str, data: dict) -> None:
    path = tresor_file(slug)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def _wrap(slug: str, password: str, dek: bytes) -> dict:
    kdf = dict(KDF, salt=_b64(secrets.token_bytes(16)))
    nonce = secrets.token_bytes(12)
    return {"kdf": kdf, "nonce": _b64(nonce), "dek": _b64(_aes(_kek(password, kdf)).encrypt(nonce, dek, _aad(slug)))}


def _unwrap(slug: str, password: str, data: dict) -> bytes:
    from cryptography.exceptions import InvalidTag
    try:
        return _aes(_kek(password, data["kdf"])).decrypt(_unb64(data["nonce"]), _unb64(data["dek"]), _aad(slug))
    except InvalidTag:
        raise TresorError("Falsches Passwort.")
    except (KeyError, ValueError, TypeError) as exc:
        raise TresorError(f"Tresor-Datei beschädigt: {exc}")


def _check_password(password: str) -> str:
    password = password or ""
    if len(password) < MIN_LEN:
        raise TresorError(f"Passwort bitte mindestens {MIN_LEN} Zeichen.")
    return password


# ---------------------------------------------------------------- Dateien ver-/entschlüsseln

def encrypt_file(src: Path, dst: Path, key: bytes) -> str:
    """src → dst (atomar über .tmp). Liefert SHA-256 des Klartexts."""
    aes = _aes(key)
    prefix = secrets.token_bytes(8)
    head = MAGIC + prefix
    digest = hashlib.sha256()
    tmp = dst.with_name(dst.name + ".tmp")
    with open(src, "rb") as fin, open(tmp, "wb") as fout:
        fout.write(head)
        index, block = 0, fin.read(CHUNK)
        while True:
            following = fin.read(CHUNK) if len(block) == CHUNK else b""
            last = not following
            digest.update(block)
            aad = head + struct.pack(">IB", index, 1 if last else 0)
            fout.write(aes.encrypt(prefix + struct.pack(">I", index), block, aad))
            if last:
                break
            index, block = index + 1, following
        fout.flush()
        os.fsync(fout.fileno())
    os.replace(tmp, dst)
    return digest.hexdigest()


def decrypt_file(src: Path, dst: Path | None, key: bytes) -> str:
    """src (.swt) → dst (atomar). dst=None: nur prüfen. Liefert SHA-256 des Klartexts."""
    from cryptography.exceptions import InvalidTag
    aes = _aes(key)
    digest = hashlib.sha256()
    tmp = dst.with_name(dst.name + ".tmp") if dst else None
    fout = open(tmp, "wb") if tmp else None
    try:
        with open(src, "rb") as fin:
            head = fin.read(len(MAGIC) + 8)
            if head[:len(MAGIC)] != MAGIC or len(head) != len(MAGIC) + 8:
                raise TresorError(f"{src.name}: keine Tresor-Datei.")
            prefix = head[len(MAGIC):]
            index, block = 0, fin.read(CHUNK + TAG)
            while True:
                following = fin.read(CHUNK + TAG) if len(block) == CHUNK + TAG else b""
                last = not following
                aad = head + struct.pack(">IB", index, 1 if last else 0)
                try:
                    plain = aes.decrypt(prefix + struct.pack(">I", index), block, aad)
                except InvalidTag:
                    raise TresorError(f"{src.name}: falscher Schlüssel oder Datei beschädigt.")
                digest.update(plain)
                if fout:
                    fout.write(plain)
                if last:
                    break
                index, block = index + 1, following
        if fout:
            fout.flush()
            os.fsync(fout.fileno())
            fout.close()
            fout = None
            os.replace(tmp, dst)
    finally:
        if fout:
            fout.close()
            tmp.unlink(missing_ok=True)
    return digest.hexdigest()


# ---------------------------------------------------------------- Zustand

def zustand(slug: str) -> str:
    data = _read(slug)
    if data is None:
        return "ungeschuetzt"
    if _db(slug).exists():
        return "entsperrt" if slug in _KEYS else "offen_ohne_schluessel"
    return "gesperrt" if _enc(_db(slug)).exists() else "fehlt"


def status(slug: str) -> dict:
    data = _read(slug) or {}
    state = zustand(slug)
    out = {"zustand": state, "geschuetzt": state != "ungeschuetzt", "verfuegbar": verfuegbar(),
           "seit": data.get("seit"), "gesperrt_am": data.get("gesperrt_am"), "entsperrt_am": data.get("entsperrt_am")}
    if state in ("entsperrt", "offen_ohne_schluessel"):
        out["klartext_dateien"] = 1 + sum(1 for p in _scope(slug) if not p.name.endswith(SUFFIX))
    elif state == "gesperrt":
        out["klartext_reste"] = sum(1 for p in _scope(slug) if not p.name.endswith(SUFFIX))
    return out


def gesperrte_welten() -> list:
    """Gesperrte Welten für die Weltenliste: [{slug, name}] (Name aus der Tresor-Datei)."""
    from . import worlds
    out = []
    for path in sorted(_dir().glob("*.tresor.json")):
        slug = path.name[: -len(".tresor.json")]
        if not worlds.SLUG_RE.match(slug) or _db(slug).exists():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        out.append({"slug": slug, "name": data.get("name") or slug, "beschreibung": "", "parallel_von": None,
                    "gesperrt": True})
    return out


def _name_of(slug: str) -> str:
    from . import worlds
    with worlds.open_world(slug) as conn:
        from . import service
        return service.meta(conn).get("name", slug)


def name_aktualisieren(slug: str, name: str) -> None:
    """Nach dem Umbenennen: Name in der Tresor-Datei nachziehen (für die Liste gesperrter Welten)."""
    with _LOCK:
        data = _read(slug)
        if data is not None:
            data["name"] = name
            _write(slug, data)


# ---------------------------------------------------------------- Aktionen

def schuetzen(slug: str, password: str) -> dict:
    """Passwort vergeben. Die Welt bleibt entsperrt, bis „Sperren“ gedrückt oder Story World beendet wird."""
    with _LOCK:
        if _read(slug) is not None:
            raise TresorError("Diese Welt hat schon ein Passwort.")
        if not _db(slug).exists():
            raise LookupError("Welt nicht gefunden.")
        password = _check_password(password)
        dek = secrets.token_bytes(32)
        data = _wrap(slug, password, dek)
        data.update(version=1, name=_name_of(slug), seit=time.strftime("%Y-%m-%d %H:%M"))
        _write(slug, data)
        _KEYS[slug] = dek
        return status(slug)


def _checkpoint(db: Path) -> None:
    """Sicherstellen, dass gerade niemand schreibt (exklusive Sperre), offene WAL-Inhalte zurückschreiben."""
    conn = sqlite3.connect(str(db), timeout=10, isolation_level=None)
    try:
        if conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal":
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.execute("BEGIN EXCLUSIVE")
        conn.execute("ROLLBACK")
    except sqlite3.OperationalError as exc:
        raise TresorError(f"Die Welt ist gerade in Benutzung ({exc}) – bitte laufende Aufträge abwarten.")
    finally:
        conn.close()
    if db.with_name(db.name + "-journal").exists() or (db.with_name(db.name + "-wal").exists()
                                                       and db.with_name(db.name + "-wal").stat().st_size):
        raise TresorError("Die Welt ist gerade in Benutzung – bitte laufende Aufträge abwarten.")


def sperren(slug: str, echo=None) -> dict:
    """Alles verschlüsseln, Klartext entfernen, Schlüssel vergessen."""
    with _LOCK:
        if _read(slug) is None:
            raise TresorError("Diese Welt hat kein Passwort.")
        key = _KEYS.get(slug)
        if key is None:
            raise TresorError("Zum Sperren bitte erst das Passwort eingeben (Welt entsperren).")
        db = _db(slug)
        if db.exists():
            _checkpoint(db)
            target = _enc(db)
            plain_hash = encrypt_file(db, target, key)
            if decrypt_file(target, None, key) != plain_hash:
                raise TresorError("Prüfung nach dem Verschlüsseln fehlgeschlagen – Klartext bleibt erhalten.")
            db.unlink()
            for extra in ("-wal", "-shm"):
                db.with_name(db.name + extra).unlink(missing_ok=True)
        count = 0
        for path in _scope(slug):
            if path.name.endswith(SUFFIX) or path.name.endswith(".tmp"):
                continue
            encrypt_file(path, _enc(path), key)
            path.unlink()
            count += 1
            if echo and count % 50 == 0:
                echo(f"  {slug}: {count} Dateien verschlüsselt …")
        data = _read(slug)
        data["gesperrt_am"] = time.strftime("%Y-%m-%d %H:%M")
        _write(slug, data)
        _KEYS.pop(slug, None)
        return status(slug)


def entsperren(slug: str, password: str) -> dict:
    """Passwort prüfen, alles entschlüsseln (Klartext, der schon da ist, hat Vorrang), Schlüssel merken."""
    with _LOCK:
        data = _read(slug)
        if data is None:
            raise TresorError("Diese Welt hat kein Passwort.")
        key = _unwrap(slug, password or "", data)
        db = _db(slug)
        if _enc(db).exists() and not db.exists():  # Datenbank zuerst: scheitert sie, bleibt alles verschlüsselt
            decrypt_file(_enc(db), db, key)
            _enc(db).unlink()
        files = ([_enc(db)] if _enc(db).exists() else []) + [p for p in _scope(slug) if p.name.endswith(SUFFIX)]
        stale, damaged = [], []
        for enc in files:
            plain = _plain(enc)
            if plain.exists():  # z. B. nach hartem Beenden: der Klartext ist der neuere Stand
                stale.append(enc)
                continue
            try:
                decrypt_file(enc, plain, key)
            except TresorError:  # eine beschädigte Datei hält die Welt nicht auf; sie bleibt verschlüsselt liegen
                damaged.append(enc.name)
                continue
            enc.unlink()
        if stale:
            old = _dir() / "_old" / "tresor" / time.strftime("%Y%m%d-%H%M%S")
            old.mkdir(parents=True, exist_ok=True)
            for enc in stale:
                shutil.move(str(enc), str(old / f"{slug}--{enc.name}"))
        _KEYS[slug] = key
        data["entsperrt_am"] = time.strftime("%Y-%m-%d %H:%M")
        _write(slug, data)
        return dict(status(slug), beschaedigt=damaged)


def passwort_aendern(slug: str, alt: str, neu: str) -> dict:
    with _LOCK:
        data = _read(slug)
        if data is None:
            raise TresorError("Diese Welt hat kein Passwort.")
        dek = _unwrap(slug, alt or "", data)
        data.update(_wrap(slug, _check_password(neu), dek))
        data["passwort_geaendert_am"] = time.strftime("%Y-%m-%d %H:%M")
        _write(slug, data)
        return status(slug)


def aufheben(slug: str, password: str) -> dict:
    """Passwort entfernen: entschlüsseln (falls gesperrt), Tresor-Datei nach welten/_old/tresor verschieben."""
    with _LOCK:
        data = _read(slug)
        if data is None:
            raise TresorError("Diese Welt hat kein Passwort.")
        _unwrap(slug, password or "", data)
        entsperren(slug, password)
        old = _dir() / "_old" / "tresor"
        old.mkdir(parents=True, exist_ok=True)
        shutil.move(str(tresor_file(slug)), str(old / f"{slug}.tresor-{time.strftime('%Y%m%d-%H%M%S')}.json"))
        _KEYS.pop(slug, None)
        return status(slug)


def alle_sperren(echo=print) -> None:
    """Beim Beenden: jede entsperrte Welt wieder sperren (Datenbank zuerst, dann Sicherungen, dann Audio)."""
    for slug in list(_KEYS):
        try:
            echo(f"Sperre Welt „{slug}“ …")
            sperren(slug, echo)
            echo(f"  ✓ „{slug}“ gesperrt.")
        except Exception as exc:  # noqa: BLE001 – die anderen Welten trotzdem sperren
            echo(f"  ✗ „{slug}“ nicht gesperrt: {exc}")


def offen_ohne_schluessel() -> list:
    from . import worlds
    out = []
    for path in sorted(_dir().glob("*.tresor.json")):
        slug = path.name[: -len(".tresor.json")]
        if worlds.SLUG_RE.match(slug) and zustand(slug) == "offen_ohne_schluessel":
            out.append(slug)
    return out
