"""Übersicht „Zusatzprogramme“: alles, was Story World nutzt und kein Python ist – mit Version, Ort, Quelle und wo
Zugangsdaten liegen (nie die Schlüssel selbst). Nur lesen, nichts ändern.
"""

from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess

from . import libra, lokalki, providers, tts

_SEARCH = os.pathsep.join([os.environ.get("PATH", ""), "/opt/homebrew/bin", "/usr/local/bin", "/usr/bin"])


def _version(cmd: list, pattern: str = r"(\d+\.\d+(?:\.\d+)?)") -> str:
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return ""
    match = re.search(pattern, (out.stdout or "") + (out.stderr or ""))
    return match.group(1) if match else ""


def _tool(name: str, zweck: str, quelle: str, version_cmd: list | None = None) -> dict:
    path = shutil.which(name, path=_SEARCH)
    return {"name": name, "art": "Systemprogramm", "zweck": zweck, "vorhanden": bool(path), "ort": path or "",
            "version": _version([path] + (version_cmd or ["-version"])) if path and version_cmd is not None else "",
            "quelle": quelle, "zugang": "keine Zugangsdaten nötig"}


def _host(url: str) -> str:
    from urllib.parse import urlparse
    return urlparse(url or "").hostname or ""


def uebersicht() -> dict:
    items = [
        _tool("ffmpeg", "MP3-Export, Mastering, Audio-Prüfung", "https://ffmpeg.org", ["-version"]),
        _tool("lame", "MP3-Encoder (wenn kein ffmpeg)", "https://lame.sourceforge.io", ["--version"]),
    ]
    if platform.system() == "Darwin":
        items.append(_tool("say", "macOS-Vertonung („Hörbuch erzeugen“)", "macOS (Apple)"))
        items.append(_tool("afconvert", "M4A, wenn kein MP3-Encoder da ist", "macOS (Apple)"))
    lib = libra.status()
    items.append({"name": "Libra-TTS (mitgeliefert)", "art": "Mitgeliefert", "zweck": "Sprachserver für Hörspiele",
                  "vorhanden": lib.get("eingerichtet"), "ort": "zusatz/libra-tts",
                  "version": "", "laeuft": lib.get("laeuft"), "adresse": lib.get("adresse") or "",
                  "quelle": "https://huggingface.co/Ekam/Libra-TTS", "zugang": "keine Zugangsdaten nötig"})
    lok = lokalki.status()
    items.append({"name": "llama.cpp – llama-server (mitgeliefert)", "art": "Mitgeliefert",
                  "zweck": "Lokale KI ohne Internet", "vorhanden": lok["programm"]["vorhanden"],
                  "ort": lok["programm"]["pfad"] or "zusatz/llm/bin", "version": lok["programm"]["build"] or "",
                  "laeuft": any(lok["laeuft"].values()), "quelle": lok["programm"]["quelle"] or "",
                  "zugang": "keine Zugangsdaten nötig"})
    for m in lok["modelle"]:
        if m["vorhanden"]:
            items.append({"name": m["name"], "art": "Lokales Modell", "zweck": lokalki.ROLLEN.get(m["rolle"], m["rolle"]),
                          "vorhanden": True, "ort": m["pfad"], "version": m.get("datei", ""),
                          "laeuft": bool(m.get("laeuft")), "quelle": f"https://huggingface.co/{m['repo']}",
                          "lizenz": m.get("lizenz", ""), "zugang": "keine Zugangsdaten nötig"})
    cfg_path = str(providers.config_path())
    for p in providers.load()["providers"]:
        if p.get("lokal_rolle"):
            continue
        if p.get("type") == "chatgpt":
            zugang = "Anmeldung mit deinem ChatGPT-Konto (Token in " + cfg_path + ")"
        elif p.get("api_key"):
            zugang = "API-Schlüssel hinterlegt in " + cfg_path
        else:
            zugang = "ohne Schlüssel"
        preset = providers.PRESET_BY_ID.get(p.get("preset"), {})
        items.append({"name": p.get("name"), "art": "KI-Anbieter" + (" (lokal/eigenes Netz)" if providers.is_local(p)
                                                                    else " (Internet)"),
                      "zweck": f"{len(p.get('models') or [])} Modelle", "vorhanden": p.get("status") == "ok",
                      "ort": p.get("base_url"), "version": "", "quelle": preset.get("key_url") or "",
                      "zugang": zugang, "lokal": providers.is_local(p)})
    for s in tts.servers():
        if s.get("mitgeliefert"):
            continue
        items.append({"name": s.get("name"), "art": "TTS-Server", "zweck": "Vertonung", "vorhanden": s.get("status") == "ok",
                      "ort": s.get("base_url"), "version": s.get("modell") or "", "quelle": "",
                      "zugang": "API-Schlüssel hinterlegt in " + cfg_path if s.get("api_key") else "ohne Schlüssel",
                      "lokal": providers.is_local({"base_url": s.get("base_url")})})
    return {"programme": items, "nur_lokal": providers.only_local(), "konfiguration": cfg_path,
            "hinweis": "Schlüssel stehen nur in der Konfigurationsdatei (Rechte nur für dich) und werden hier nie gezeigt."}
