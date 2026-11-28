"""Hörbuch-Klang: automatisches Mastering, Klangbild für Rückblenden, Leitmotive und Audio-Prüfung (mit ffmpeg).

Wird von beiden Vertonungen (macOS in audio.py, TTS-Server in tts.py) aufgerufen, bevor die MP3 entsteht:

- Mastering: Trittschall-Filter (Hochpass) und Lautheit nach EBU R128 in zwei Durchgängen (Messen, dann linear
  angleichen) auf ZIEL – alle Folgen klingen gleich laut, Spitzen bleiben unter dem True-Peak-Grenzwert.
- Klangbild: Folgen vom Typ „rueckblende“ bekommen ein eigenes, leicht entrücktes Klangbild (KLANGBILD).
- Leitmotiv: Liegt unter welten/audio/<welt>/_leitmotive/ eine Datei strang-<id>, volk-<id> (Volk der POV-Figur
  des Strangs) oder welt (in dieser Reihenfolge; .wav .mp3 .m4a .flac .ogg .aiff), läuft sie leiser als die Stimme
  vor dem Titel und nach dem letzten Satz, jeweils mit Ein- und Ausblendung.
- Prüfung: Lautheit, True Peak, übersteuerte Samples, lange Stille und Sprechtempo der fertigen Datei; Abweichungen
  erscheinen als Warnung im Lauf und stehen im Begleit-JSON („klang“).

Ohne ffmpeg oder bei ausgeschaltetem Mastering (Welt-Einstellung „mastering“) bleibt die Vertonung wie bisher – die
Prüfung läuft dann nur, soweit sie ohne ffmpeg geht. Die ungemasterte WAV wird nie verändert: Das Ergebnis ist eine
neue Datei daneben.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import wave
from array import array
from pathlib import Path

ZIEL = {"lufs": -18.0, "true_peak": -1.5, "lra": 11.0}  # Sprache, ruhige Einschlaf-Folgen; mono
LEITMOTIV_LUFS = -26.0  # Musik deutlich unter der Stimme
LEITMOTIV_SEKUNDEN = 12.0  # höchstens so viel vom Motiv, vorn und hinten
LEITMOTIV_ENDUNGEN = (".wav", ".mp3", ".m4a", ".flac", ".ogg", ".aiff", ".aif")
HOCHPASS_HZ = 70
KLANGBILD = {
    # Erinnerung: etwas schmaler im Frequenzband, mit leichtem Raum
    "rueckblende": "highpass=f=180,lowpass=f=5500,aecho=0.85:0.6:60|120:0.22|0.12",
}
GRENZEN = {
    "lufs_toleranz": 1.5,  # LU um das Ziel
    "true_peak_max": -1.0,  # dBTP
    "stille_sekunden": 4.0,  # länger ohne Ton = Lücke (Pausen zwischen Absätzen sind < 2 s)
    "stille_db": -50,
    "tempo_min": 90, "tempo_max": 200,  # Wörter pro Minute, grobe Plausibilität (fehlende/doppelte Stücke)
}
_EXTRA_PATHS = ("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin")


class KlangError(RuntimeError):
    pass


def ffmpeg() -> str | None:
    from . import mp3  # gleiche Suche wie beim MP3-Encoder (Homebrew, winget)
    found = shutil.which("ffmpeg", path=_search_path())
    if found:
        return found
    enc = mp3.encoder()
    return enc[1] if enc and enc[0] == "ffmpeg" else None


def _search_path() -> str:
    import os
    extra = list(_EXTRA_PATHS)
    if os.environ.get("LOCALAPPDATA"):
        extra.append(os.path.join(os.environ["LOCALAPPDATA"], "Microsoft", "WinGet", "Links"))
    return os.pathsep.join([os.environ.get("PATH", ""), *extra])


def _run(cmd: list, timeout: int = 1800) -> subprocess.CompletedProcess:
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if result.returncode != 0:
        raise KlangError("ffmpeg meldet einen Fehler: " + (result.stderr or "").strip()[-400:])
    return result


def _loudnorm_json(stderr: str) -> dict:
    """Letzten JSON-Block der loudnorm-Ausgabe lesen."""
    start = stderr.rfind("{")
    end = stderr.rfind("}")
    if start < 0 or end < start:
        raise KlangError("Lautheitsmessung lieferte kein Ergebnis.")
    data = json.loads(stderr[start:end + 1])
    return {k: float(v) for k, v in data.items() if k.startswith(("input_", "output_", "target_"))
            and re.fullmatch(r"-?(inf|\d+(\.\d+)?)", str(v).strip())}


def _wav_info(path: Path) -> tuple:
    with wave.open(str(path), "rb") as w:
        return w.getframerate(), w.getnchannels(), w.getnframes()


# ---------------------------------------------------------------- Leitmotiv

def leitmotiv_ordner(slug: str) -> Path:
    from . import worlds
    return worlds.worlds_dir() / "audio" / slug / "_leitmotive"


def leitmotiv(conn, slug: str, ep: dict) -> Path | None:
    """Motiv für diese Folge: Strang → Volk der POV-Figur → Welt."""
    folder = leitmotiv_ordner(slug)
    if not folder.is_dir():
        return None
    names = []
    if ep.get("thread_id"):
        names.append(f"strang-{int(ep['thread_id'])}")
        row = conn.execute("SELECT c.people_id FROM threads t JOIN characters c ON c.id = t.pov_id WHERE t.id = ?",
                           (ep["thread_id"],)).fetchone()
        if row and row[0]:
            names.append(f"volk-{int(row[0])}")
    names.append("welt")
    for name in names:
        for ending in LEITMOTIV_ENDUNGEN:
            path = folder / f"{name}{ending}"
            if path.is_file():
                return path
    return None


def _dauer(exe: str, path: Path) -> float:
    out = subprocess.run([exe, "-nostdin", "-hide_banner", "-i", str(path), "-f", "null", "-"],
                         capture_output=True, text=True, timeout=600).stderr
    times = re.findall(r"time=(\d+):(\d+):(\d+(?:\.\d+)?)", out)
    if not times:
        match = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", out)
        if not match:
            raise KlangError(f"Länge von {path.name} nicht lesbar.")
        times = [match.groups()]
    h, m, s = times[-1]
    return int(h) * 3600 + int(m) * 60 + float(s)


# ---------------------------------------------------------------- Mastering

def mastern(wav: Path, target: Path, klangbild: str | None = None, motiv: Path | None = None) -> dict:
    """WAV mastern (neue Datei target, mono, 16 bit, gleiche Abtastrate). Gibt die Messwerte zurück."""
    exe = ffmpeg()
    if exe is None:
        raise KlangError("Für das Mastering wird ffmpeg gebraucht (z. B. brew install ffmpeg).")
    rate, _, _ = _wav_info(wav)
    chain = [f"highpass=f={HOCHPASS_HZ}"]
    if klangbild:
        chain.append(KLANGBILD[klangbild])
    pre = ",".join(chain)
    norm = f"loudnorm=I={ZIEL['lufs']}:TP={ZIEL['true_peak']}:LRA={ZIEL['lra']}"
    measured = _loudnorm_json(_run([exe, "-nostdin", "-hide_banner", "-i", str(wav), "-af",
                                    f"{pre},{norm}:print_format=json", "-f", "null", "-"]).stderr)
    second = (f"{norm}:measured_I={measured['input_i']}:measured_TP={measured['input_tp']}"
              f":measured_LRA={measured['input_lra']}:measured_thresh={measured['input_thresh']}"
              f":offset={measured.get('target_offset', 0.0)}:linear=true")
    speech = f"[0:a]{pre},{second},aresample={rate},aformat=sample_fmts=s16:channel_layouts=mono[s]"
    cmd = [exe, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", str(wav)]
    info = {"mastering": True, "ziel_lufs": ZIEL["lufs"], "vorher_lufs": round(measured["input_i"], 1),
            "klangbild": klangbild or "", "leitmotiv": motiv.name if motiv else ""}
    if motiv is None:
        graph = speech.replace("[s]", "[out]")
    else:
        length = min(LEITMOTIV_SEKUNDEN, _dauer(exe, motiv))
        fade = min(3.0, length / 3)
        cmd += ["-i", str(motiv)]
        base = (f"[1:a]atrim=0:{length:.2f},asetpts=PTS-STARTPTS,aresample={rate},"
                f"aformat=sample_fmts=s16:channel_layouts=mono,loudnorm=I={LEITMOTIV_LUFS}:TP=-3,aresample={rate},"
                f"aformat=sample_fmts=s16:channel_layouts=mono,asplit=2[m1][m2]")
        intro = f"[m1]afade=t=in:d=0.5,afade=t=out:st={length - fade:.2f}:d={fade:.2f}[mi]"
        outro = f"[m2]afade=t=in:d=1.0,afade=t=out:st={length - fade:.2f}:d={fade:.2f}[mo]"
        gaps = (f"anullsrc=r={rate}:cl=mono,atrim=0:0.6,aformat=sample_fmts=s16:channel_layouts=mono[g1];"
                f"anullsrc=r={rate}:cl=mono,atrim=0:1.2,aformat=sample_fmts=s16:channel_layouts=mono[g2]")
        graph = ";".join([speech, base, intro, outro, gaps, "[mi][g1][s][g2][mo]concat=n=5:v=0:a=1[out]"])
        info["leitmotiv_sekunden"] = round(length, 1)
        info["sprache_ab_s"] = round(length + 0.6, 2)  # Prüfung misst nur die Stimme
        info["sprache_bis_s"] = round(length + 0.6 + _wav_info(wav)[2] / rate, 2)
    partial = target.with_name(target.stem + ".teil.wav")
    cmd += ["-filter_complex", graph, "-map", "[out]", "-c:a", "pcm_s16le", str(partial)]
    try:
        _run(cmd)
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)
    return info


# ---------------------------------------------------------------- Prüfung

def _uebersteuert(path: Path) -> int:
    """Samples am Vollausschlag (16 bit) – Übersteuerung."""
    count = 0
    with wave.open(str(path), "rb") as w:
        if w.getsampwidth() != 2:
            return 0
        while True:
            frames = w.readframes(1 << 20)
            if not frames:
                break
            samples = array("h", frames)
            if sys.byteorder == "big":
                samples.byteswap()
            count += samples.count(32767) + samples.count(-32768)
    return count


def pruefen(path: Path, woerter: int | None = None, gemastert: bool = True, ab: float | None = None,
            bis: float | None = None) -> dict:
    """Audio-Prüfung einer WAV: {"werte": {...}, "warnungen": [...]}. ab/bis: nur dieser Bereich ist Stimme
    (vor und nach dem Leitmotiv) – Lautheit, Stille und Tempo werden dort gemessen, Übersteuerung überall."""
    rate, _, frames = _wav_info(path)
    seconds = (bis if bis is not None else frames / (rate or 1)) - (ab or 0.0)
    werte = {"dauer_s": round(seconds, 1), "uebersteuert": _uebersteuert(path)}
    warnungen = []
    if werte["uebersteuert"]:
        warnungen.append(f"{werte['uebersteuert']} übersteuerte Samples (Vollausschlag) – Knackser möglich.")
    if woerter and seconds > 30:
        tempo = round(woerter / (seconds / 60))
        werte["woerter_pro_minute"] = tempo
        if not GRENZEN["tempo_min"] <= tempo <= GRENZEN["tempo_max"]:
            warnungen.append(f"Sprechtempo {tempo} Wörter/Minute passt nicht zur Textlänge ({woerter} Wörter) – "
                             "fehlen Stücke oder sind welche doppelt?")
    exe = ffmpeg()
    if exe is None:
        werte["hinweis"] = "ohne ffmpeg: Lautheit und Stille nicht gemessen"
        return {"werte": werte, "warnungen": warnungen}
    window = (["-ss", f"{ab:.2f}"] if ab else []) + (["-to", f"{bis:.2f}"] if bis is not None else [])
    err = _run([exe, "-nostdin", "-hide_banner", *window, "-i", str(path), "-af",
                f"silencedetect=n={GRENZEN['stille_db']}dB:d={GRENZEN['stille_sekunden']},"
                f"loudnorm=I={ZIEL['lufs']}:TP={ZIEL['true_peak']}:LRA={ZIEL['lra']}:print_format=json",
                "-f", "null", "-"]).stderr
    loud = _loudnorm_json(err)
    werte.update({"lufs": round(loud["input_i"], 1), "true_peak": round(loud["input_tp"], 1),
                  "lra": round(loud["input_lra"], 1)})
    stille = [(float(end) - float(dur) + (ab or 0.0), float(dur)) for end, dur in
              re.findall(r"silence_end: (-?\d+(?:\.\d+)?) \| silence_duration: (\d+(?:\.\d+)?)", err)]
    werte["stille"] = [{"ab_s": round(start, 1), "dauer_s": round(dur, 1)} for start, dur in stille[:20]]
    if gemastert and abs(loud["input_i"] - ZIEL["lufs"]) > GRENZEN["lufs_toleranz"]:
        warnungen.append(f"Lautheit {loud['input_i']:.1f} LUFS statt {ZIEL['lufs']:.0f} LUFS.")
    if loud["input_tp"] > GRENZEN["true_peak_max"]:
        warnungen.append(f"True Peak {loud['input_tp']:.1f} dBTP – über {GRENZEN['true_peak_max']:.0f} dBTP, "
                         "auf manchen Geräten verzerrt.")
    if stille:
        stellen = ", ".join(f"{int(round(s) // 60)}:{int(round(s) % 60):02d} ({d:.0f} s)" for s, d in stille[:5])
        warnungen.append(f"{len(stille)} lange Stille(n) über {GRENZEN['stille_sekunden']:.0f} s: {stellen}"
                         + (" …" if len(stille) > 5 else "") + " – abgebrochenes Stück?")
    return {"werte": werte, "warnungen": warnungen}


# ---------------------------------------------------------------- für die Vertonungen

def bearbeiten(conn, slug: str, episode_id: int, wav: Path, log=None) -> tuple:
    """Mastering (falls eingeschaltet und ffmpeg da) und Prüfung. Gibt (zu kodierende WAV, Bericht) zurück.
    Die zurückgegebene WAV ist entweder wav selbst oder eine neue Datei <stem>.master.wav daneben."""
    from . import episodes, service

    log = log or (lambda *a, **k: None)
    ep = episodes.get_episode(conn, episode_id)
    bericht = {"mastering": False}
    source = wav
    if service.setting(conn, "mastering") == "1":
        if ffmpeg() is None:
            log("Mastering übersprungen: ffmpeg fehlt (brew install ffmpeg) – Lautstärke bleibt unbearbeitet", None, "warnung")
        else:
            klangbild = ep.get("type") if ep.get("type") in KLANGBILD else None
            motiv = leitmotiv(conn, slug, ep)
            target = wav.with_name(wav.stem + ".master.wav")
            try:
                bericht = mastern(wav, target, klangbild, motiv)
                source = target
                log(f"Mastering: {bericht['vorher_lufs']} → {ZIEL['lufs']:.0f} LUFS"
                    + (", Klangbild Rückblende" if klangbild else "")
                    + (f", Leitmotiv {motiv.name}" if motiv else ""), None, "ok")
            except (KlangError, OSError, subprocess.TimeoutExpired, KeyError, ValueError) as exc:
                log(f"Mastering übersprungen: {exc}", None, "warnung")  # Vertonung nicht verlieren
    try:
        bericht["pruefung"] = pruefen(source, ep.get("word_count"), gemastert=bericht.get("mastering", False),
                                      ab=bericht.get("sprache_ab_s"), bis=bericht.get("sprache_bis_s"))
        for text in bericht["pruefung"]["warnungen"]:
            log("Audio-Prüfung: " + text, None, "warnung")
        if not bericht["pruefung"]["warnungen"]:
            werte = bericht["pruefung"]["werte"]
            log("Audio-Prüfung ohne Befund" + (f" ({werte['lufs']} LUFS, {werte['true_peak']} dBTP)"
                                               if "lufs" in werte else ""), None, "ok")
    except (KlangError, OSError, subprocess.TimeoutExpired, wave.Error, ValueError) as exc:
        log(f"Audio-Prüfung nicht möglich: {exc}", None, "warnung")
    return source, bericht
