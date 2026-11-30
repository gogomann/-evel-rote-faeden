"""Lokale KI (mitgeliefert): llama.cpp-Server und GGUF-Modelle, alles im Programmordner zusatz/llm.

Zwei Rollen, je ein eigener Server-Prozess (eigener Port):
- „funktion“: kleines, schnelles Modell für Thema, Planer, Prüfer, Archivar, Bewerter, Regie, Weltenbau …
- „text“:     größeres Modell (bis ca. 6 GB) für Autor und Lektor.

Welche Modelle es gibt, steht im Katalog modelle.json (im Programm mitgeliefert; beim Update-Check wird zusätzlich die
Fassung auf GitHub gelesen, die neuere gilt). Programm und Modelle werden erst auf Wunsch geladen – von GitHub
(ggml-org/llama.cpp) bzw. Hugging Face –, mit Prüfsumme. Alles liegt unter zusatz/llm/, das Programm lässt sich also
samt Modellen per ZIP auf einen anderen Rechner mitnehmen. Ein Update ersetzt nie bin/ oder models/; ein ersetztes
Modell wandert nach models/_old (nichts wird gelöscht).

Je Rolle wird beim ersten Aufruf gestartet; reicht der Arbeitsspeicher nicht für beide, läuft immer nur die gerade
gebrauchte Rolle. Scheitert ein Aufruf (z. B. Endlosschleife), lädt providers.complete das Modell einmal neu.
"""

from __future__ import annotations

import atexit
import hashlib
import json
import os
import platform
import shutil
import socket
import subprocess
import tarfile
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIR = ROOT / "zusatz" / "llm"
BIN = DIR / "bin"
MODELS = DIR / "models"
STATE_DIR = ROOT / "_update"
KATALOG = ROOT / "modelle.json"
KATALOG_URL = "https://raw.githubusercontent.com/gogomann/-evel-rote-faeden/main/modelle.json"
EIGENE = DIR / "modelle.eigen.json"  # selbst hinzugefügte Modelle (Hugging-Face-Adresse) – bleibt im Ordner
HOST = "127.0.0.1"
PORTS = {"funktion": 8090, "text": 8091}  # Wunsch-Ports; ist einer belegt, nimmt die Rolle den nächsten freien
PORT_RANGE = range(8090, 8200)
ROLLEN = {"funktion": "Funktionsmodell", "text": "Textmodell"}
# Aufgaben je Rolle (für „Aufgaben lokal zuordnen“)
AUFGABEN = {"text": ("autor", "lektor"),
            "funktion": ("standard", "weltenbau", "luecken", "einschuebe", "pruefer", "planer", "archivar", "profil",
                         "thema", "erwartung", "bewerter", "richter", "regie")}
START_TIMEOUT = 180
LOG_MAX = 5 * 1024 * 1024

_LOCK = threading.RLock()
_PROCS: dict = {}  # rolle -> Popen (nur von diesem Prozess gestartet)
_DOWNLOAD: dict = {}  # laufender Download: {"datei", "geladen", "gesamt", "auftrag"}
_AUFTRAG = threading.local()  # Auftrag (job_id) dieses Threads – Download-Fortschritt erscheint beim Auftrag
_ATEXIT = False


class LokalError(RuntimeError):
    pass


# ---------------------------------------------------------------- Zustand

def _state_file() -> Path:
    return STATE_DIR / "lokalki.json"


def _load() -> dict:
    try:
        return json.loads(_state_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(**changes) -> dict:
    with _LOCK:
        state = _load()
        state.update(changes)
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = _state_file().with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(_state_file())
        return state


# ---------------------------------------------------------------- Katalog

def _read_catalog(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and isinstance(data.get("modelle"), list) else None


def katalog() -> dict:
    """Mitgelieferter Katalog oder – falls neuer – der zuletzt von GitHub geholte (_update/modelle.json),
    dazu die selbst hinzugefügten Modelle (zusatz/llm/modelle.eigen.json)."""
    own = _read_catalog(KATALOG) or {"stand": "", "modelle": [], "llama_cpp": {}}
    remote = _read_catalog(STATE_DIR / "modelle.json")
    cat = dict(remote if remote and str(remote.get("stand", "")) > str(own.get("stand", "")) else own)
    eigene = (_read_catalog(EIGENE) or {}).get("modelle") or []
    known = {m.get("id") for m in cat["modelle"]}
    cat["modelle"] = list(cat["modelle"]) + [dict(m, eigen=True) for m in eigene if m.get("id") not in known]
    return cat


# ---------------------------------------------------------------- Modelle von Hugging Face (Adresse eingeben)

_SKIP = ("mmproj", "mtp-", "-mtp", "imatrix", "vocab")


def hf_repo(url: str) -> str:
    """„https://huggingface.co/owner/repo/blob/main/x.gguf“, „hf.co/owner/repo“ oder „owner/repo“ → owner/repo."""
    import re
    text = (url or "").strip()
    text = re.sub(r"^https?://", "", text)
    text = re.sub(r"^(www\.)?(huggingface\.co|hf\.co)/", "", text)
    parts = [p for p in text.split("?")[0].split("/") if p]
    if len(parts) < 2 or not re.fullmatch(r"[\w.-]+", parts[0]) or not re.fullmatch(r"[\w.-]+", parts[1]):
        raise LokalError("Bitte eine Hugging-Face-Adresse eingeben, z. B. https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF")
    return f"{parts[0]}/{parts[1]}"


def _hf_json(path: str):
    request = urllib.request.Request(f"https://huggingface.co/api/{path}", headers={"User-Agent": "EvelRoteFaeden"})
    try:
        with urllib.request.urlopen(request, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except OSError as exc:
        raise LokalError(f"Hugging Face nicht erreichbar oder Modell nicht gefunden: {exc}")


def _vorschlag(files: list, rolle: str) -> str | None:
    """Sinnvolle Datei: Funktion bis 3,5 GB, Text bis 6 GB – bevorzugt Q4_K_M, sonst die größte, die passt."""
    limit = 3.5 if rolle == "funktion" else 6.0
    fits = [f for f in files if f["groesse_gb"] <= limit]
    for wish in ("Q4_K_M", "Q4_K_S", "Q4_0", "Q5_K_M", "IQ4_XS"):
        hit = next((f for f in fits if wish.lower() in f["datei"].lower()), None)
        if hit:
            return hit["datei"]
    return max(fits, key=lambda f: f["groesse_gb"])["datei"] if fits else None


def hf_dateien(url: str) -> dict:
    """GGUF-Dateien eines Hugging-Face-Modells mit Größe und Prüfsumme, dazu Lizenz und Vorschlag je Rolle."""
    repo = hf_repo(url)
    info = _hf_json(f"models/{repo}") or {}
    tree = _hf_json(f"models/{repo}/tree/main?recursive=true") or []
    files = []
    for f in tree:
        path = f.get("path") or ""
        if not path.lower().endswith(".gguf") or any(k in path.lower() for k in _SKIP):
            continue
        if "-of-0" in path:  # in Teile zerlegte Riesenmodelle passen nicht in den Rahmen
            continue
        size = f.get("size") or (f.get("lfs") or {}).get("size") or 0
        files.append({"datei": path, "groesse_gb": round(size / 1e9, 2), "sha256": (f.get("lfs") or {}).get("oid")})
    files.sort(key=lambda f: f["groesse_gb"])
    tags = info.get("tags") or []
    license_ = (info.get("cardData") or {}).get("license") or next((t.split(":", 1)[1] for t in tags
                                                                    if t.startswith("license:")), "")
    uncensored = any(k in (repo + " " + " ".join(tags)).lower() for k in ("uncensored", "abliterated", "heretic", "decensored"))
    if not files:
        raise LokalError(f"Unter {repo} gibt es keine passende GGUF-Datei (llama.cpp braucht das GGUF-Format).")
    return {"repo": repo, "lizenz": license_, "unzensiert": uncensored, "dateien": files,
            "vorschlag": {r: _vorschlag(files, r) for r in ROLLEN}, "link": f"https://huggingface.co/{repo}"}


def eigenes_modell(repo: str, datei: str, rolle: str, unzensiert: bool | None = None, name: str | None = None) -> dict:
    """Modell aus einer Hugging-Face-Adresse in den eigenen Katalog (zusatz/llm/modelle.eigen.json) aufnehmen."""
    import re
    if rolle not in ROLLEN:
        raise LokalError("Rolle wählen: Funktionsmodell oder Textmodell.")
    found = hf_dateien(repo)
    f = next((x for x in found["dateien"] if x["datei"] == datei), None)
    if f is None:
        raise LokalError(f"{datei} gibt es unter {found['repo']} nicht.")
    mid = "eigen-" + re.sub(r"[^a-z0-9._-]+", "-", Path(datei).stem.lower()).strip("-")[:80]
    entry = {"id": mid, "name": name or Path(datei).stem, "rolle": rolle, "repo": found["repo"], "datei": datei,
             "groesse_gb": f["groesse_gb"], "sha256": f["sha256"], "lizenz": found["lizenz"],
             "unzensiert": found["unzensiert"] if unzensiert is None else bool(unzensiert), "denken": False,
             "kontext": 16384, "ram_gb": 8 if f["groesse_gb"] <= 3.5 else 16, "status": "verfuegbar",
             "info": f"Selbst hinzugefügt am {time.strftime('%d.%m.%Y')} von {found['link']}"}
    with _LOCK:
        data = _read_catalog(EIGENE) or {"stand": "", "modelle": []}
        data["modelle"] = [m for m in data["modelle"] if m.get("id") != mid] + [entry]
        data["stand"] = time.strftime("%Y-%m-%d %H:%M")
        EIGENE.parent.mkdir(parents=True, exist_ok=True)
        tmp = EIGENE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(EIGENE)
    return entry


def katalog_pruefen(timeout: int = 15) -> dict:
    """Katalog von GitHub holen (beim Update-Check). Fehler sind still – dann gilt der mitgelieferte."""
    try:
        request = urllib.request.Request(KATALOG_URL, headers={"User-Agent": "EvelRoteFaeden (Modellkatalog)"})
        with urllib.request.urlopen(request, timeout=timeout) as resp:
            data = json.loads(resp.read(2_000_000).decode("utf-8"))
        if isinstance(data, dict) and isinstance(data.get("modelle"), list):
            STATE_DIR.mkdir(parents=True, exist_ok=True)
            (STATE_DIR / "modelle.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    except (OSError, ValueError):
        pass
    return katalog()


_UNZENSIERT = ("uncensored", "abliterated", "heretic", "decensored")


def _eigene_ablage() -> Path:
    """Ablage für Einträge, deren Datei nicht mehr im Modellordner liegt – nichts geht verloren."""
    return EIGENE.parent / "_old" / EIGENE.name


def _katalog_schreiben(path: Path, data: dict) -> None:
    data["stand"] = time.strftime("%Y-%m-%d %H:%M")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def ordner_einlesen() -> dict:
    """Modellordner zusatz/llm/models mit dem eigenen Katalog (modelle.eigen.json) abgleichen – der Ordner gilt:
    - Eigene Einträge, deren Datei fehlt, wandern nach zusatz/llm/_old/modelle.eigen.json (nicht gelöscht).
    - GGUF-Dateien ohne Eintrag werden aufgenommen; lag ihr Eintrag in der Ablage, kommt er mit allen Angaben
      (Quelle, Prüfsumme, Rolle) zurück, sonst neu: Rolle nach Größe (bis 3,5 GB Funktionsmodell, sonst Textmodell).
    Der mitgelieferte Katalog bleibt unverändert (das ist das Angebot zum Laden). models/_old, versteckte Ordner,
    halbe Downloads (.teil) und Hilfsdateien (mmproj …) zählen nicht; ein Modell, das gerade lädt, bleibt stehen."""
    import re
    out = {"neu": [], "wiederhergestellt": [], "entfernt": []}
    with _LOCK:
        data = _read_catalog(EIGENE) or {"stand": "", "modelle": []}
        ablage = _read_catalog(_eigene_ablage()) or {"stand": "", "modelle": []}
        loading = (_DOWNLOAD.get("datei") or "") if _DOWNLOAD else ""

        # 1. Einträge ohne Datei in die Ablage
        keep = []
        for m in data["modelle"]:
            path = MODELS / str(m.get("datei") or "")
            busy = m.get("name") == loading or path.with_name(path.name + ".teil").exists()
            if m.get("datei") and (path.is_file() or busy):
                keep.append(m)
                continue
            ablage["modelle"] = [x for x in ablage["modelle"] if x.get("id") != m.get("id")]
            ablage["modelle"].append(dict(m, entfernt_am=time.strftime("%Y-%m-%d %H:%M")))
            out["entfernt"].append(m)
        data["modelle"] = keep

        # 2. Dateien ohne Eintrag aufnehmen (zuerst aus der Ablage)
        own = _read_catalog(KATALOG) or {"modelle": []}
        remote = _read_catalog(STATE_DIR / "modelle.json") or {"modelle": []}
        fixed = own["modelle"] + remote["modelle"]
        known_files = {m.get("datei") for m in fixed + keep}
        known_ids = {m.get("id") for m in fixed + keep}
        if MODELS.is_dir():
            for path in sorted(MODELS.rglob("*.gguf")):
                rel = path.relative_to(MODELS).as_posix()
                low = rel.lower()
                if (rel in known_files or rel.split("/")[0] == "_old" or any(p.startswith(".") for p in rel.split("/"))
                        or any(k in low for k in _SKIP) or "-of-0" in low or not path.is_file()):
                    continue
                size = round(path.stat().st_size / 1e9, 2)
                old = next((x for x in reversed(ablage["modelle"])
                            if Path(str(x.get("datei") or "")).name == path.name and x.get("id") not in known_ids), None)
                if old is not None:
                    ablage["modelle"] = [x for x in ablage["modelle"] if x is not old]
                    entry = {k: v for k, v in old.items() if k != "entfernt_am"}
                    entry.update(datei=rel, groesse_gb=size)
                    out["wiederhergestellt"].append(entry)
                else:
                    base = "eigen-" + re.sub(r"[^a-z0-9._-]+", "-", path.stem.lower()).strip("-")[:80]
                    mid, n = base, 2
                    while mid in known_ids:
                        mid, n = f"{base[:76]}-{n}", n + 1
                    entry = {"id": mid, "name": path.stem, "rolle": "funktion" if size <= 3.5 else "text", "repo": "",
                             "datei": rel, "groesse_gb": size, "sha256": None, "lizenz": "",
                             "unzensiert": any(k in low for k in _UNZENSIERT), "denken": False, "kontext": 16384,
                             "ram_gb": 8 if size <= 3.5 else 16, "status": "verfuegbar", "quelle": "ordner",
                             "info": f"Aus dem Modellordner übernommen am {time.strftime('%d.%m.%Y')}"}
                    out["neu"].append(entry)
                data["modelle"].append(entry)
                known_ids.add(entry["id"])
                known_files.add(rel)

        if out["entfernt"] or out["neu"] or out["wiederhergestellt"]:
            _katalog_schreiben(EIGENE, data)
        if out["entfernt"] or out["wiederhergestellt"]:
            _katalog_schreiben(_eigene_ablage(), ablage)

    # Rollen, die auf ein entferntes Modell zeigten, freigeben (wie beim Beiseitelegen)
    gone = {m.get("id") for m in out["entfernt"]}
    if gone:
        for mid in gone:
            stoppen_wenn(mid)
        zuordnung = _load().get("rollen") or {}
        _save(rollen={r: x for r, x in zuordnung.items() if x not in gone})
    return out


def modell(mid: str) -> dict:
    found = next((m for m in katalog()["modelle"] if m.get("id") == mid), None)
    if found is None:
        raise LokalError(f"Modell „{mid}“ steht nicht im Katalog.")
    return found


def modell_pfad(m: dict) -> Path:
    return MODELS / m["datei"]


def vorhanden(m: dict) -> bool:
    return modell_pfad(m).is_file()


# ---------------------------------------------------------------- System

def plattform() -> str:
    system = platform.system().lower()
    machine = platform.machine().lower()
    arch = "arm64" if machine in ("arm64", "aarch64") else "x64"
    return {"darwin": "macos", "windows": "windows"}.get(system, system) + "-" + arch


def arbeitsspeicher_gb() -> float | None:
    try:
        if platform.system() == "Darwin":
            out = subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True, timeout=5).stdout
            return int(out.strip()) / 1e9
        if os.name == "nt":
            import ctypes

            class _Mem(ctypes.Structure):
                _fields_ = [("len", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong),
                            ("avail", ctypes.c_ulonglong), ("tp", ctypes.c_ulonglong), ("ap", ctypes.c_ulonglong),
                            ("tv", ctypes.c_ulonglong), ("av", ctypes.c_ulonglong), ("ae", ctypes.c_ulonglong)]
            mem = _Mem()
            mem.len = ctypes.sizeof(_Mem)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem))
            return mem.total / 1e9
        with open("/proc/meminfo", encoding="ascii") as fh:
            return int(fh.readline().split()[1]) * 1024 / 1e9
    except Exception:  # noqa: BLE001 – nur eine Schätzung
        return None


def server_exe() -> Path | None:
    name = "llama-server.exe" if os.name == "nt" else "llama-server"
    found = sorted(BIN.rglob(name)) if BIN.is_dir() else []
    return found[0] if found else None


def programm_version() -> str:
    return _load().get("build") or ""


def auftrag_binden(job_id: int | None) -> None:
    """Dieser Thread arbeitet für den Auftrag job_id – sein Download-Fortschritt wird dem Auftrag zugeordnet."""
    _AUFTRAG.id = job_id


def download_stand() -> dict | None:
    return dict(_DOWNLOAD) or None


# ---------------------------------------------------------------- Herunterladen

def _download(url: str, target: Path, sha256: str | None = None, label: str = "", progress=None) -> Path:
    """Datei laden (…teil, dann umbenennen), optional mit Prüfsumme. Ein abgebrochener Download beginnt neu."""
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".teil")
    digest = hashlib.sha256()
    request = urllib.request.Request(url, headers={"User-Agent": "EvelRoteFaeden (Lokale KI)"})
    _DOWNLOAD.update({"datei": label or target.name, "geladen": 0, "gesamt": 0, "auftrag": getattr(_AUFTRAG, "id", None)})
    try:
        with urllib.request.urlopen(request, timeout=60) as resp, open(partial, "wb") as out:
            total = int(resp.headers.get("Content-Length") or 0)
            _DOWNLOAD["gesamt"] = total
            done, last = 0, 0.0
            while True:
                chunk = resp.read(1 << 20)
                if not chunk:
                    break
                out.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                _DOWNLOAD["geladen"] = done
                if progress and time.time() - last > 2:
                    last = time.time()
                    progress(done, total)
        if sha256 and digest.hexdigest() != sha256.lower():
            raise LokalError(f"Prüfsumme von {target.name} stimmt nicht – Download verworfen.")
        partial.replace(target)
        return target
    finally:
        _DOWNLOAD.clear()
        if partial.exists():
            partial.unlink()  # unvollständiges Zwischenergebnis dieses Downloads


def programm_einrichten(echo=print) -> Path:
    """llama-server für dieses System von GitHub (ggml-org/llama.cpp, Build aus dem Katalog) nach zusatz/llm/bin."""
    info = katalog().get("llama_cpp") or {}
    build, files = info.get("build"), info.get("dateien") or {}
    pattern = files.get(plattform())
    if not build or not pattern:
        raise LokalError(f"Für dieses System ({plattform()}) gibt es im Katalog kein llama.cpp-Paket.")
    name = pattern.format(build=build)
    url = f"{info.get('quelle', 'https://github.com/ggml-org/llama.cpp').rstrip('/')}/releases/download/{build}/{name}"
    echo(f"Lade llama.cpp {build} ({name}) von GitHub …")
    archive = _download(url, STATE_DIR / "downloads" / name, label=name)
    target = BIN / build
    if BIN.is_dir():  # älteres Programm nicht löschen, sondern beiseitelegen
        for old in [p for p in BIN.iterdir() if p.is_dir() and p.name != build and not p.name.startswith("_")]:
            (BIN / "_old").mkdir(exist_ok=True)
            shutil.move(str(old), str(BIN / "_old" / f"{old.name}-{int(time.time())}"))
    target.mkdir(parents=True, exist_ok=True)
    if name.endswith(".zip"):
        with zipfile.ZipFile(archive) as z:
            z.extractall(target)
    else:
        with tarfile.open(archive) as t:
            if hasattr(tarfile, "data_filter"):
                t.extractall(target, filter="data")
            else:
                t.extractall(target)
    exe = server_exe()
    if exe is None:
        raise LokalError("Im Paket fehlt llama-server.")
    if os.name != "nt":
        for path in exe.parent.iterdir():
            if path.is_file():
                path.chmod(path.stat().st_mode | 0o111)
        if platform.system() == "Darwin":
            subprocess.run(["xattr", "-dr", "com.apple.quarantine", str(target)], capture_output=True, timeout=60)
    _save(build=build, programm_am=time.strftime("%Y-%m-%d %H:%M"))
    echo(f"llama-server bereit: {exe.relative_to(ROOT)}")
    return exe


def modell_laden(mid: str, echo=print) -> Path:
    """GGUF von Hugging Face nach zusatz/llm/models (mit Prüfsumme)."""
    m = modell(mid)
    target = modell_pfad(m)
    if target.is_file():
        return target
    url = f"https://huggingface.co/{m['repo']}/resolve/main/{m['datei']}"
    echo(f"Lade {m['name']} ({m.get('groesse_gb', '?')} GB) von Hugging Face ({m['repo']}) …")

    def progress(done, total):
        echo(f"{m['name']}: {done / 1e9:.1f} von {total / 1e9:.1f} GB")
    _download(url, target, m.get("sha256"), m["name"], progress)
    echo(f"{m['name']} geladen.")
    return target


def modell_beiseite(mid: str) -> None:
    """Modell nicht mehr nutzen: Datei nach models/_old (nicht löschen)."""
    m = modell(mid)
    path = modell_pfad(m)
    if path.is_file():
        stoppen_wenn(mid)
        (MODELS / "_old").mkdir(parents=True, exist_ok=True)
        path.replace(MODELS / "_old" / path.name)
    zuordnung = _load().get("rollen") or {}
    _save(rollen={r: x for r, x in zuordnung.items() if x != mid})


# ---------------------------------------------------------------- Rollen und Server

def rollen() -> dict:
    """rolle -> Modell-id (gewählt; sonst das erste geladene empfohlene Modell der Rolle)."""
    chosen = dict(_load().get("rollen") or {})
    for rolle in ROLLEN:
        if chosen.get(rolle) and any(m["id"] == chosen[rolle] and vorhanden(m) for m in katalog()["modelle"]):
            continue
        chosen[rolle] = next((m["id"] for m in katalog()["modelle"] if m.get("rolle") == rolle and vorhanden(m)
                              and m.get("status") != "zurueckgezogen"), None)
    return chosen


def rolle_setzen(rolle: str, mid: str | None, kontext: int | None = None) -> dict:
    if rolle not in ROLLEN:
        raise LokalError("Unbekannte Rolle.")
    if mid:
        m = modell(mid)
        if not vorhanden(m):
            raise LokalError(f"{m['name']} ist noch nicht geladen.")
    state = _load()
    zuordnung = dict(state.get("rollen") or {})
    zuordnung[rolle] = mid
    kontexte = dict(state.get("kontext") or {})
    if kontext:
        kontexte[rolle] = max(2048, min(262144, int(kontext)))
    _save(rollen=zuordnung, kontext=kontexte)
    stoppen(rolle)  # beim nächsten Aufruf mit dem neuen Modell
    eintragen()
    return status()


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        if os.name != "nt":  # wie der Server selbst: alte Verbindungen (TIME_WAIT) blockieren den Port nicht
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((HOST, port))
            return True
        except OSError:
            return False


def _health(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://{HOST}:{port}/health", timeout=2) as resp:
            return json.loads(resp.read(2000).decode("utf-8")).get("status") == "ok"
    except (OSError, ValueError):
        return False


def _alive(rolle: str) -> bool:
    proc = _PROCS.get(rolle)
    return proc is not None and proc.poll() is None


def port(rolle: str) -> int:
    """Aktueller Port der Rolle (zuletzt benutzt, sonst Wunsch-Port)."""
    return int((_load().get("ports") or {}).get(rolle) or PORTS[rolle])


def _choose_port(rolle: str) -> int:
    """Eigenen freien Port wählen: bisheriger → Wunsch-Port → nächster freie; nie den Port der anderen Rolle."""
    others = {int(p) for r, p in (_load().get("ports") or {}).items() if r != rolle and _alive(r)}
    for candidate in [port(rolle), PORTS[rolle], *PORT_RANGE]:
        if candidate not in others and _port_free(candidate):
            ports = dict(_load().get("ports") or {})
            ports[rolle] = candidate
            _save(ports=ports)
            return candidate
    raise LokalError(f"Kein freier Port zwischen {PORT_RANGE[0]} und {PORT_RANGE[-1]} für die lokale KI.")


def _kontext(rolle: str, m: dict) -> int:
    return int((_load().get("kontext") or {}).get(rolle) or m.get("kontext") or 16384)


KONTEXT_MAX = 65536  # Obergrenze ohne Eintrag „kontext_max“ im Katalog (Speicher!)


def token_schaetzung(messages: list) -> int:
    """Grobe Tokenzahl eines Prompts (Deutsch/JSON ≈ 3 Zeichen je Token, eher zu hoch als zu niedrig)."""
    return int(sum(len(str(m.get("content") or "")) for m in messages) / 3.0) + 64 * len(messages)


def kontext(rolle: str) -> int:
    mid = rollen().get(rolle)
    return _kontext(rolle, modell(mid)) if mid else 16384


def kontext_sicherstellen(rolle: str, benoetigt: int) -> bool:
    """Reicht das Kontextfenster der Rolle für Prompt + Antwort? Sonst on the fly vergrößern (auf volle 4096,
    höchstens kontext_max des Modells) und gemerkt neu laden. True = Kontext wurde vergrößert."""
    mid = rollen().get(rolle)
    if not mid:
        return False
    m = modell(mid)
    current = _kontext(rolle, m)
    if benoetigt <= current:
        return False
    limit = int(m.get("kontext_max") or KONTEXT_MAX)
    if current >= limit:
        raise LokalError(f"Der Auftrag braucht etwa {benoetigt:,} Token, {m['name']} kann höchstens {limit:,} – "
                         "Kontext „Kaskade“ wählen oder ein Modell mit größerem Kontext.".replace(",", "."))
    new = min(limit, ((benoetigt + 4095) // 4096) * 4096)
    kontexte = dict(_load().get("kontext") or {})
    kontexte[rolle] = new
    _save(kontext=kontexte)
    stoppen(rolle)  # nächster Aufruf startet mit dem größeren Fenster
    return True


def _args(m: dict, rolle: str, port: int) -> list:
    args = [str(server_exe()), "-m", str(modell_pfad(m)), "--host", HOST, "--port", str(port),
            "-c", str(_kontext(rolle, m)), "-ngl", "999", "--jinja", "-np", "1",
            "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0"]  # ein Auftrag zur Zeit, Kontext-Speicher halbiert
    if not m.get("denken"):  # kein „Nachdenken“: die Antwort kommt sofort und ohne Gedankentext
        args += ["--reasoning", "off", "--reasoning-budget", "0"]
    return args + [str(a) for a in m.get("server_argumente") or []]


def _log_handle():
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    log = STATE_DIR / "lokalki.log"
    if log.exists() and log.stat().st_size > LOG_MAX:
        os.replace(log, log.with_suffix(".log.1"))
    return open(log, "ab")


def log_tail(lines: int = 8) -> str:
    try:
        text = (STATE_DIR / "lokalki.log").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return " | ".join(line.strip() for line in text.strip().splitlines()[-lines:] if line.strip())


def _beide_passen() -> bool:
    """Passen beide Modelle samt Kontext gleichzeitig in den Speicher? Auf Apple-Chips darf die Grafik etwa 70 % des
    Arbeitsspeichers nutzen; je Modell rechnen wir den Kontext-Speicher mit etwa 1,75 GB dazu."""
    ram = arbeitsspeicher_gb()
    sizes = [modell(mid).get("groesse_gb") or 0 for mid in rollen().values() if mid]
    return ram is None or len(sizes) < 2 or sum(sizes) + 1.75 * len(sizes) <= 0.7 * ram


def _fremde_server() -> list:
    """Prozessnummern von llama-servern aus zusatz/llm, die nicht dieser Prozess gestartet hat (z. B. nach einem
    Neustart von Story World übrig geblieben) – sie belegen sonst Arbeitsspeicher und Ports."""
    own = {p.pid for p in _PROCS.values() if p.poll() is None}
    pids = set()
    if os.name == "nt":
        pids = {int(x) for x in (_load().get("pids") or {}).values() if x}
    else:
        try:
            out = subprocess.run(["ps", "-ax", "-o", "pid=,command="], capture_output=True, text=True, timeout=10).stdout
        except (OSError, subprocess.SubprocessError):
            out = ""
        for line in out.splitlines():
            pid, _, command = line.strip().partition(" ")
            if str(BIN) in command and "llama-server" in command and pid.isdigit():
                pids.add(int(pid))
    return sorted(pids - own - {os.getpid()})


def aufraeumen() -> int:
    """Übrig gebliebene eigene llama-server beenden (beim Start von Story World und vor jedem Modellstart)."""
    count = 0
    for pid in _fremde_server():
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=30)
            else:
                import signal
                os.kill(pid, signal.SIGTERM)
                for _ in range(40):
                    time.sleep(0.25)
                    try:
                        os.kill(pid, 0)
                    except OSError:
                        break
                else:
                    os.kill(pid, signal.SIGKILL)
            count += 1
        except OSError:
            pass
    if count:
        _save(laeuft={r: m for r, m in (_load().get("laeuft") or {}).items() if _alive(r)})
    return count


def starten(rolle: str) -> int:
    """Server der Rolle starten (falls nicht schon). Gibt den Port."""
    global _ATEXIT
    with _LOCK:
        mid = rollen().get(rolle)
        if not mid:
            raise LokalError(f"Für „{ROLLEN[rolle]}“ ist kein Modell geladen (Einstellungen → Lokale KI).")
        if server_exe() is None:
            raise LokalError("llama-server ist noch nicht eingerichtet (Einstellungen → Lokale KI).")
        if _alive(rolle) and _load().get("laeuft", {}).get(rolle) == mid:
            return port(rolle)
        stoppen(rolle)
        aufraeumen()
        if not _beide_passen():
            for other in ROLLEN:
                if other != rolle and stoppen(other):  # zu wenig Arbeitsspeicher für beide: nacheinander
                    time.sleep(1.5)  # Speicher des anderen Modells erst freigeben lassen
        port_ = _choose_port(rolle)
        m = modell(mid)
        with _log_handle() as log:
            log.write(f"==== Start {time.strftime('%Y-%m-%d %H:%M:%S')} {rolle} {m['datei']} Port {port_}\n".encode())
            log.flush()
            _PROCS[rolle] = subprocess.Popen(_args(m, rolle, port_), cwd=str(server_exe().parent), stdout=log,
                                             stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        laeuft = dict(_load().get("laeuft") or {})
        laeuft[rolle] = mid
        pids = dict(_load().get("pids") or {})
        pids[rolle] = _PROCS[rolle].pid
        _save(laeuft=laeuft, pids=pids)
        if not _ATEXIT:
            atexit.register(alle_stoppen)
            _ATEXIT = True
        try:
            eintragen()  # KI-Anbieter zeigt immer den tatsächlichen Port
        except Exception:  # noqa: BLE001 – Start nicht daran scheitern lassen
            pass
        return port_


def bereit(rolle: str, timeout: float = START_TIMEOUT) -> str:
    """Rolle starten, falls nötig, und warten, bis das Modell geladen ist. Gibt die Adresse (…/v1).
    Beendet sich der Server beim Laden (z. B. weil der Speicher des vorigen Modells noch nicht frei war), wird
    einmal neu gestartet."""
    for attempt in (1, 2):
        port_ = starten(rolle)
        deadline = time.time() + timeout
        while time.time() < deadline:
            if _health(port_):
                return f"http://{HOST}:{port_}/v1"
            if not _alive(rolle):
                break
            time.sleep(0.5)
        else:
            raise LokalError(f"Lokale KI antwortet nach {int(timeout)} s nicht. Log: {log_tail()}")
        proc = _PROCS.get(rolle)
        code = proc.returncode if proc is not None else None
        stoppen(rolle)
        if attempt == 2:
            raise LokalError(f"llama-server hat sich beim Laden beendet (Code {code}). Log: {log_tail()}")
        time.sleep(2)
    raise LokalError("Lokale KI startet nicht.")


def stoppen(rolle: str) -> bool:
    with _LOCK:
        proc = _PROCS.pop(rolle, None)
        laeuft = dict(_load().get("laeuft") or {})
        laeuft.pop(rolle, None)
        _save(laeuft=laeuft)
        if proc is None or proc.poll() is not None:
            return False
        proc.terminate()
        try:
            proc.wait(15)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(5)
        return True


def stoppen_wenn(mid: str) -> None:
    for rolle, current in (_load().get("laeuft") or {}).items():
        if current == mid:
            stoppen(rolle)


def neu_laden(rolle: str) -> str:
    """Modell entladen und frisch laden (nach Endlosschleife oder Absturz)."""
    stoppen(rolle)
    return bereit(rolle)


def alle_stoppen() -> None:
    for rolle in list(_PROCS):
        try:
            stoppen(rolle)
        except Exception:  # noqa: BLE001 – beim Beenden nie hängen bleiben
            pass


# ---------------------------------------------------------------- Anbieter-Einträge

def eintragen() -> list:
    """Je Rolle mit geladenem Modell ein Anbieter „Lokal · …“ (Einstellungen → KI-Anbieter); Adresse fest je Rolle."""
    from . import providers
    out = []
    with providers._LOCK:
        cfg = providers.load()
        for rolle, mid in rollen().items():
            entry = next((p for p in cfg["providers"] if p.get("lokal_rolle") == rolle), None)
            if not mid:
                continue
            fields = {"name": f"Lokal · {ROLLEN[rolle]}", "base_url": f"http://{HOST}:{port(rolle)}/v1",
                      "models": [modell(mid)["name"]], "status": "ok", "lokal_rolle": rolle, "mitgeliefert": True,
                      "type": "openai", "preset": "lokal", "api_key": ""}
            if entry is None:
                entry = {"id": f"p_lokal_{rolle}", **fields}
                cfg["providers"].append(entry)
            else:
                entry.update(fields)
            for chain in (cfg.get("tasks") or {}).values():  # „Modelle je Aufgabe“: neues Modell der Rolle eintragen
                for step in chain:
                    if step.get("provider") == entry["id"]:
                        step["model"] = fields["models"][0]
            out.append(entry["id"])
        if out:
            providers.save(cfg)
    return out


def aufgaben_zuordnen() -> dict:
    """Lokale Modelle als 1. Wahl je Aufgabe eintragen (Textmodell: Autor, Lektor; sonst Funktionsmodell)."""
    from . import providers
    ids = {p.get("lokal_rolle"): p for p in providers.load()["providers"] if p.get("lokal_rolle")}
    done = {}
    for rolle, tasks in AUFGABEN.items():
        p = ids.get(rolle) or ids.get("funktion") or ids.get("text")
        if not p:
            continue
        for task in tasks:
            cfg = providers.load()
            old = [e for e in cfg["tasks"].get(task, []) if e.get("provider") != p["id"]]
            providers.set_chain(task, ([{"provider": p["id"], "model": p["models"][0]}] + old)[:providers.MAX_CHAIN])
            done[task] = p["name"]
    return done


def chat(rolle: str, messages: list, max_tokens: int = 800, temperature: float = 0.7) -> dict:
    """Testchat auf der Konfigurationsseite: direkte Frage an das Modell der Rolle."""
    address = bereit(rolle)
    body = json.dumps({"messages": messages, "max_tokens": max_tokens, "temperature": temperature,
                       "stream": False}).encode("utf-8")
    started = time.time()
    request = urllib.request.Request(f"{address}/chat/completions", data=body,
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=600) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except OSError as exc:
        raise LokalError(f"Lokale KI antwortet nicht: {exc}")
    choice = (data.get("choices") or [{}])[0]
    usage = data.get("usage") or {}
    seconds = time.time() - started
    return {"antwort": (choice.get("message") or {}).get("content") or "", "sekunden": round(seconds, 1),
            "token": usage.get("completion_tokens"),
            "token_pro_s": round((usage.get("completion_tokens") or 0) / seconds, 1) if seconds else None}


# ---------------------------------------------------------------- Übersicht

def status() -> dict:
    cat = katalog()
    zuordnung = rollen()
    laeuft = _load().get("laeuft") or {}
    models = []
    for m in cat["modelle"]:
        path = modell_pfad(m)
        models.append(dict(m, vorhanden=vorhanden(m), pfad=str(path.relative_to(ROOT) if path.is_relative_to(ROOT) else path),
                           rolle_aktiv=[r for r, x in zuordnung.items() if x == m["id"]],
                           laeuft=[r for r, x in laeuft.items() if x == m["id"] and _alive(r)]))
    return {"programm": {"vorhanden": server_exe() is not None, "build": programm_version(),
                         "katalog_build": (cat.get("llama_cpp") or {}).get("build"),
                         "pfad": str(server_exe().relative_to(ROOT)) if server_exe() else None,
                         "quelle": (cat.get("llama_cpp") or {}).get("quelle")},
            "plattform": plattform(), "arbeitsspeicher_gb": round(arbeitsspeicher_gb() or 0, 1) or None,
            "katalog_stand": cat.get("stand"), "modelle": models, "rollen": zuordnung,
            "kontext": {r: _kontext(r, modell(mid)) for r, mid in zuordnung.items() if mid},
            "laeuft": {r: _alive(r) for r in ROLLEN}, "ports": {r: port(r) for r in ROLLEN},
            "beide_gleichzeitig": _beide_passen(),
            "download": dict(_DOWNLOAD) or None, "log": log_tail(4)}
