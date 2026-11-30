"""Welt-Tresor (Passwort/Verschlüsselung) und Steckbrief/Umbenennen."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from story_world import migrations, service, tresor, worlds  # noqa: E402


@unittest.skipUnless(tresor.verfuegbar(), "Paket cryptography fehlt")
class TresorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["STORY_WORLDS_DIR"] = self.tmp.name
        tresor._KEYS.clear()
        self.dir = Path(self.tmp.name)
        self.slug = worlds.create_world("Geheim", "x")
        self.audio = self.dir / "audio" / self.slug
        (self.audio / "_tts_cache").mkdir(parents=True)
        self.files = {self.audio / "Folge_001.mp3": os.urandom(tresor.CHUNK * 2 + 7),
                      self.audio / "genau.bin": os.urandom(tresor.CHUNK),
                      self.audio / "_tts_cache" / "leer.wav": b""}
        for path, data in self.files.items():
            path.write_bytes(data)
        with worlds.open_world(self.slug) as conn:
            migrations.backup(conn, worlds.path_for(self.slug), "manuell")
        self.db = worlds.path_for(self.slug).read_bytes()

    def tearDown(self):
        tresor._KEYS.clear()
        os.environ.pop("STORY_WORLDS_DIR", None)
        self.tmp.cleanup()

    def test_roundtrip_lock_unlock(self):
        tresor.schuetzen(self.slug, "geheim123")
        self.assertEqual(tresor.sperren(self.slug)["zustand"], "gesperrt")
        self.assertFalse(worlds.path_for(self.slug).exists())
        self.assertFalse(any(p.exists() for p in self.files))
        self.assertEqual(list((self.dir / "backups").glob("*.sqlite3")), [])
        with self.assertRaises(LookupError):
            with worlds.open_world(self.slug):
                pass
        locked = [w for w in worlds.list_worlds() if w.get("gesperrt")]
        self.assertEqual([w["name"] for w in locked], ["Geheim"])
        with self.assertRaises(tresor.TresorError):
            tresor.entsperren(self.slug, "falsch123")
        result = tresor.entsperren(self.slug, "geheim123")
        self.assertEqual((result["zustand"], result["beschaedigt"]), ("entsperrt", []))
        self.assertEqual(worlds.path_for(self.slug).read_bytes(), self.db)
        for path, data in self.files.items():
            self.assertEqual(path.read_bytes(), data)
        self.assertEqual(list(self.dir.rglob("*" + tresor.SUFFIX)), [])

    def test_name_taken_while_locked(self):
        tresor.schuetzen(self.slug, "geheim123")
        tresor.sperren(self.slug)
        self.assertTrue(worlds.belegt(self.slug))
        with self.assertRaises(service.ValidationError):
            worlds.create_world("Geheim")

    def test_change_password_and_remove(self):
        tresor.schuetzen(self.slug, "geheim123")
        tresor.sperren(self.slug)
        tresor.passwort_aendern(self.slug, "geheim123", "anders456")
        with self.assertRaises(tresor.TresorError):
            tresor.entsperren(self.slug, "geheim123")
        self.assertEqual(tresor.aufheben(self.slug, "anders456")["zustand"], "ungeschuetzt")
        self.assertTrue(worlds.path_for(self.slug).exists())
        self.assertTrue(list((self.dir / "_old" / "tresor").glob(f"{self.slug}.tresor-*.json")))

    def test_tampering_detected_and_isolated(self):
        tresor.schuetzen(self.slug, "geheim123")
        tresor.sperren(self.slug)
        enc = self.audio / ("Folge_001.mp3" + tresor.SUFFIX)
        data = bytearray(enc.read_bytes())
        data[200] ^= 1
        enc.write_bytes(bytes(data))
        result = tresor.entsperren(self.slug, "geheim123")
        self.assertEqual(result["beschaedigt"], [enc.name])
        self.assertTrue(worlds.path_for(self.slug).exists())
        tresor.sperren(self.slug)
        enc.write_bytes(enc.read_bytes()[: 12 + tresor.CHUNK + tresor.TAG])  # an Stückgrenze gekürzt
        self.assertEqual(tresor.entsperren(self.slug, "geheim123")["beschaedigt"], [enc.name])

    def test_lost_key_needs_password_to_lock(self):
        tresor.schuetzen(self.slug, "geheim123")
        tresor._KEYS.clear()  # wie nach hartem Beenden
        self.assertEqual(tresor.zustand(self.slug), "offen_ohne_schluessel")
        with self.assertRaises(tresor.TresorError):
            tresor.sperren(self.slug)
        tresor.entsperren(self.slug, "geheim123")
        self.assertEqual(tresor.sperren(self.slug)["zustand"], "gesperrt")

    def test_short_password_rejected(self):
        with self.assertRaises(tresor.TresorError):
            tresor.schuetzen(self.slug, "kurz")


class SteckbriefTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["STORY_WORLDS_DIR"] = self.tmp.name
        self.slug = worlds.create_world("Sool", "Beschreibung")

    def tearDown(self):
        os.environ.pop("STORY_WORLDS_DIR", None)
        self.tmp.cleanup()

    def test_rename_keeps_slug(self):
        worlds.umbenennen(self.slug, "Kinder des Sool", "neu")
        info = worlds.steckbrief(self.slug)
        self.assertEqual((info["slug"], info["name"], info["beschreibung"]), ("sool", "Kinder des Sool", "neu"))
        with worlds.open_world(self.slug) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'welt_umbenannt'").fetchone()[0], 1)
        with self.assertRaises(service.ValidationError):
            worlds.umbenennen(self.slug, "  ")

    def test_facts(self):
        info = worlds.steckbrief(self.slug)
        self.assertTrue(info["angelegt"])
        self.assertGreater(info["groesse"]["datenbank"], 0)
        self.assertEqual(info["folgen"]["anzahl"], 0)
        self.assertIn("luecken", info["offen"])
        self.assertEqual(info["tresor"]["zustand"], "ungeschuetzt")


if __name__ == "__main__":
    unittest.main()
