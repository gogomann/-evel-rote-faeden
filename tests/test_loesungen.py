"""Fehler-Lösungs-Speicher und Kontextfenster on the fly (ohne Netz, ohne echte KI)."""

import json
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("STORY_QUALITY", os.path.join(tempfile.mkdtemp(prefix="sw-qual-"), "q.sqlite3"))

from story_world import loesungen, lokalki  # noqa: E402


class LoesungenTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = os.environ.get("STORY_FEHLER")
        os.environ["STORY_FEHLER"] = os.path.join(self.tmp.name, "f.sqlite3")

    def tearDown(self):
        if self.saved is None:
            os.environ.pop("STORY_FEHLER", None)
        else:
            os.environ["STORY_FEHLER"] = self.saved
        self.tmp.cleanup()

    def test_erfolgreiche_loesung_rueckt_nach_vorn(self):
        calls = []

        def bad():
            calls.append("a")
            raise RuntimeError("hilft nicht")

        def good():
            calls.append("b")
            return "ok"
        self.assertEqual(loesungen.behandeln("t", "fehler", [("a", bad), ("b", good)], "m"), "ok")
        self.assertEqual(calls, ["a", "b"])              # erstes Mal: vorgegebene Reihenfolge
        calls.clear()
        self.assertEqual(loesungen.behandeln("t", "fehler", [("a", bad), ("b", good)], "m"), "ok")
        self.assertEqual(calls, ["b"])                   # jetzt zuerst, was geholfen hat
        bild = loesungen.uebersicht()[0]
        self.assertEqual((bild["art"], bild["schluessel"], bild["anzahl"]), ("fehler", "m", 2))
        quoten = {l["loesung"]: (l["erfolge"], l["versuche"]) for l in bild["loesungen"]}
        self.assertEqual(quoten, {"a": (0, 1), "b": (2, 2)})

    def test_alle_gescheitert_traegt_letzten_fehler(self):
        def boom():
            raise ValueError("kaputt")
        with self.assertRaises(loesungen.AlleGescheitert) as ctx:
            loesungen.behandeln("t", "x", [("eins", boom)])
        self.assertIsInstance(ctx.exception.last, ValueError)
        self.assertEqual(loesungen.uebersicht()[0]["loesungen"][0]["letzter_fehler"], "kaputt")


class KontextTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.orig = (lokalki.STATE_DIR, lokalki.KATALOG, lokalki.MODELS, lokalki.EIGENE)
        lokalki.STATE_DIR = Path(self.tmp.name) / "_update"
        lokalki.KATALOG = Path(self.tmp.name) / "modelle.json"
        lokalki.MODELS = Path(self.tmp.name) / "models"
        lokalki.EIGENE = Path(self.tmp.name) / "eigen.json"
        cat = {"stand": "1", "llama_cpp": {}, "modelle": [
            {"id": "f", "name": "Funk", "rolle": "funktion", "datei": "f.gguf", "kontext": 16384, "kontext_max": 40000}]}
        lokalki.KATALOG.write_text(json.dumps(cat), encoding="utf-8")
        lokalki.MODELS.mkdir(parents=True)
        (lokalki.MODELS / "f.gguf").write_bytes(b"x")

    def tearDown(self):
        lokalki.STATE_DIR, lokalki.KATALOG, lokalki.MODELS, lokalki.EIGENE = self.orig
        self.tmp.cleanup()

    def test_kontext_waechst_mit_dem_auftrag(self):
        prompt = lokalki.token_schaetzung([{"role": "user", "content": "x" * 46530}])
        self.assertGreater(prompt, 15000)                # 46.530 Zeichen passen nicht mit Antwort in 16.384
        self.assertFalse(lokalki.kontext_sicherstellen("funktion", 10000))
        self.assertTrue(lokalki.kontext_sicherstellen("funktion", prompt + 8192))
        self.assertEqual(lokalki.kontext("funktion") % 4096, 0)
        self.assertGreaterEqual(lokalki.kontext("funktion"), prompt + 8192)  # gemerkt
        self.assertTrue(lokalki.kontext_sicherstellen("funktion", 39000))
        self.assertEqual(lokalki.kontext("funktion"), 40000)                 # Obergrenze des Modells
        with self.assertRaises(lokalki.LokalError):
            lokalki.kontext_sicherstellen("funktion", 50000)


if __name__ == "__main__":
    unittest.main()
