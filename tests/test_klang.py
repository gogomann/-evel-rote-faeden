"""Hörbuch-Klang: Mastering, Klangbild Rückblende, Leitmotiv, Audio-Prüfung (klang.py; Mastering nur mit ffmpeg)."""

import math
import os
import sqlite3
import sys
import tempfile
import unittest
import wave
from array import array
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from story_world import klang  # noqa: E402


def _ton(path: Path, seconds: float = 20.0, rate: int = 24000, amplitude: float = 0.02, stille: tuple = ()) -> Path:
    """Sinus 220 Hz (leise, wie unbearbeitete Sprache); stille = (ab_s, dauer_s) wird mit Nullen gefüllt."""
    samples = array("h", (max(-32768, min(32767, int(32767 * amplitude * math.sin(2 * math.pi * 220 * i / rate))))
                          for i in range(int(rate * seconds))))
    for start, length in stille:
        for i in range(int(start * rate), int((start + length) * rate)):
            samples[i] = 0
    if sys.byteorder == "big":
        samples.byteswap()
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(samples.tobytes())
    return path


class TestPruefungOhneFfmpeg(unittest.TestCase):
    def test_uebersteuert_und_tempo(self):
        with tempfile.TemporaryDirectory() as tmp:
            laut = _ton(Path(tmp) / "laut.wav", seconds=40, amplitude=1.5)  # über Vollausschlag → gekappt
            self.assertGreater(klang._uebersteuert(laut), 0)
            leise = _ton(Path(tmp) / "leise.wav", seconds=40)
            self.assertEqual(klang._uebersteuert(leise), 0)
            bericht = klang.pruefen(leise, woerter=20, gemastert=False)
            self.assertEqual(bericht["werte"]["woerter_pro_minute"], 30)
            self.assertTrue(any("Sprechtempo" in w for w in bericht["warnungen"]))
            self.assertFalse(any("Sprechtempo" in w for w in klang.pruefen(leise, woerter=90, gemastert=False)["warnungen"]))

    def test_leitmotiv_reihenfolge(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = os.environ.get("STORY_WORLDS_DIR")
            os.environ["STORY_WORLDS_DIR"] = tmp
            try:
                conn = sqlite3.connect(":memory:")
                conn.execute("CREATE TABLE threads (id INTEGER PRIMARY KEY, pov_id INTEGER)")
                conn.execute("CREATE TABLE characters (id INTEGER PRIMARY KEY, people_id INTEGER)")
                conn.execute("INSERT INTO characters VALUES (5, 3)")
                conn.execute("INSERT INTO threads VALUES (2, 5)")
                ep = {"thread_id": 2}
                self.assertIsNone(klang.leitmotiv(conn, "w", ep))
                folder = klang.leitmotiv_ordner("w")
                folder.mkdir(parents=True)
                (folder / "welt.mp3").write_bytes(b"x")
                self.assertEqual(klang.leitmotiv(conn, "w", ep).name, "welt.mp3")
                (folder / "volk-3.wav").write_bytes(b"x")
                self.assertEqual(klang.leitmotiv(conn, "w", ep).name, "volk-3.wav")
                (folder / "strang-2.ogg").write_bytes(b"x")
                self.assertEqual(klang.leitmotiv(conn, "w", ep).name, "strang-2.ogg")
                self.assertEqual(klang.leitmotiv(conn, "w", {"thread_id": 9}).name, "welt.mp3")
            finally:
                if old is None:
                    os.environ.pop("STORY_WORLDS_DIR", None)
                else:
                    os.environ["STORY_WORLDS_DIR"] = old


@unittest.skipUnless(klang.ffmpeg(), "ffmpeg nicht installiert")
class TestMastering(unittest.TestCase):
    def test_lautheit_und_pruefung(self):
        with tempfile.TemporaryDirectory() as tmp:
            roh = _ton(Path(tmp) / "roh.wav")
            before = roh.read_bytes()
            info = klang.mastern(roh, Path(tmp) / "roh.master.wav")
            self.assertEqual(roh.read_bytes(), before)  # Original bleibt unverändert
            self.assertLess(info["vorher_lufs"], -30)
            bericht = klang.pruefen(Path(tmp) / "roh.master.wav")
            self.assertAlmostEqual(bericht["werte"]["lufs"], klang.ZIEL["lufs"], delta=1.0)
            self.assertLessEqual(bericht["werte"]["true_peak"], klang.GRENZEN["true_peak_max"])
            self.assertEqual(bericht["warnungen"], [])
            with wave.open(str(Path(tmp) / "roh.master.wav"), "rb") as w:
                self.assertEqual((w.getnchannels(), w.getsampwidth(), w.getframerate()), (1, 2, 24000))
            self.assertFalse(list(Path(tmp).glob("*.teil.wav")))

    def test_rueckblende_und_leitmotiv(self):
        with tempfile.TemporaryDirectory() as tmp:
            roh = _ton(Path(tmp) / "roh.wav", seconds=10)
            motiv = _ton(Path(tmp) / "motiv.wav", seconds=30, rate=44100, amplitude=0.3)
            info = klang.mastern(roh, Path(tmp) / "m.wav", "rueckblende", motiv)
            self.assertEqual(info["klangbild"], "rueckblende")
            self.assertEqual(info["leitmotiv_sekunden"], klang.LEITMOTIV_SEKUNDEN)  # auf Höchstlänge gekürzt
            dauer = klang.pruefen(Path(tmp) / "m.wav")["werte"]["dauer_s"]
            self.assertAlmostEqual(dauer, 10 + 2 * klang.LEITMOTIV_SEKUNDEN + 1.8, delta=0.3)
            bericht = klang.pruefen(Path(tmp) / "m.wav", ab=info["sprache_ab_s"], bis=info["sprache_bis_s"])
            self.assertAlmostEqual(bericht["werte"]["lufs"], klang.ZIEL["lufs"], delta=1.5)
            self.assertAlmostEqual(bericht["werte"]["dauer_s"], 10, delta=0.2)

    def test_lange_stille(self):
        with tempfile.TemporaryDirectory() as tmp:
            roh = _ton(Path(tmp) / "luecke.wav", seconds=20, stille=((6, 7),))
            bericht = klang.pruefen(roh, gemastert=False)
            self.assertEqual(len(bericht["werte"]["stille"]), 1)
            self.assertAlmostEqual(bericht["werte"]["stille"][0]["ab_s"], 6, delta=0.3)
            self.assertTrue(any("Stille" in w and "0:06" in w for w in bericht["warnungen"]))


if __name__ == "__main__":
    unittest.main()
