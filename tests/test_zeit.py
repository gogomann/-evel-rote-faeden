"""Zeitachse (zeit.py): Zeitstände, Lebensspanne, KI-Operation, Kontext, Migration der alten Zeitfelder."""

import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from story_world import kontext, service, timeline, worlds, zeit  # noqa: E402
from story_world.database import connect, initialize  # noqa: E402
from story_world.migrations import migrate  # noqa: E402


class ZeitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["STORY_WORLDS_DIR"] = self.tmp.name
        self.slug = worlds.create_world("Zeitwelt", seed=False)
        self.ctx = worlds.open_world(self.slug)
        self.db = self.ctx.__enter__()
        c = lambda t, **d: service.create_row(self.db, t, d)  # noqa: E731
        self.mensch, self.vampir = c("peoples", name="Menschen"), c("peoples", name="Vampire")
        self.platz = c("locations", name="Dorfplatz", kind="sonstiges")
        self.tom = c("characters", name="Tom", people_id=self.mensch)
        self.ana = c("characters", name="Ana", people_id=self.mensch)

    def tearDown(self):
        self.ctx.__exit__(None, None, None)
        os.environ.pop("STORY_WORLDS_DIR", None)
        self.tmp.cleanup()

    def test_tom_wird_vampir_und_platz_wird_parkplatz(self):
        zeit.setzen(self.db, "characters", self.tom, 2028, {"people_id": self.vampir}, anlass="gebissen")
        zeit.setzen(self.db, "locations", self.platz, 1925, {"name": "Paradeplatz"})
        zeit.setzen(self.db, "locations", self.platz, 1968, {"name": "Parkplatz"})
        self.assertEqual(service.get_row(self.db, "characters", self.tom, at=2026)["people_id"], self.mensch)
        tom = service.get_row(self.db, "characters", self.tom, at=2028)
        self.assertEqual((tom["people_id__name"], tom["__zeit"]["geaendert"]), ("Vampire", {"people_id": 2028.0}))
        self.assertEqual(service.get_row(self.db, "characters", self.tom)["people_id"], self.mensch)  # Grundstand
        names = [service.get_row(self.db, "locations", self.platz, at=t)["name"] for t in (1850, 1930, 2000)]
        self.assertEqual(names, ["Dorfplatz", "Paradeplatz", "Parkplatz"])
        # KI zu 2000: nur der Parkplatz, frühere Namen als „frueher“, nichts aus der Zukunft
        snap = service.canon_snapshot(self.db, at=2000)["locations"][0]
        self.assertEqual((snap["name"], snap["frueher"]["name"]), ("Parkplatz", ["Dorfplatz", "Paradeplatz"]))
        self.assertNotIn("verlauf", snap)
        self.assertIn("verlauf", service.canon_snapshot(self.db)["characters"][0])
        # alte Namen werden erkannt und gefunden
        self.assertIn(self.platz, kontext.mentioned(self.db, "Treffen am Parkplatz")["locations"])
        self.assertIn("Dorfplatz / Paradeplatz / Parkplatz", json.dumps(kontext.name_index(self.db), ensure_ascii=False))
        self.assertEqual(service.search(self.db, "Parkplatz")[0]["id"], self.platz)

    def test_lebensspanne_und_weltzustand(self):
        rel = service.create_row(self.db, "character_relations", {"character_id": self.tom, "kind": "partner",
                                                                  "other_id": self.ana})
        zeit.lebensspanne_setzen(self.db, "character_relations", rel, 2020, 2027, "Streit")
        zeit.lebensspanne_setzen(self.db, "characters", self.ana, None, 2030, "Unfall")
        self.assertEqual(len(timeline.world_state(self.db, 2025)["beziehungen"]), 1)
        self.assertEqual(timeline.world_state(self.db, 2028)["beziehungen"], [])
        self.assertEqual([f["name"] for f in timeline.world_state(self.db, 2031)["figuren"]], ["Tom"])
        self.assertIsNone(zeit.aufloesen(dict(self.db.execute("SELECT * FROM character_relations").fetchone()),
                                         zeit.staende(self.db, "character_relations", rel), 2019))
        d = service.character_dossier(self.db, self.ana)
        self.assertEqual((d["familie"][0]["seit"], d["familie"][0]["bruch"], d["familie"][0]["bruch_grund"]),
                         (2020.0, 2027.0, "Streit"))
        with self.assertRaises(service.ValidationError):  # Figur der Beziehung bleibt fest
            zeit.setzen(self.db, "character_relations", rel, 2025, {"other_id": self.tom})

    def test_ki_legt_zeitstand_an_statt_zu_fragen(self):
        payload = {"zusammenfassung": "x", "operationen": [
            {"aktion": "anlegen", "tabelle": "peoples", "ref": "halbfeen", "felder": {"name": "Halbfeen"}},
            {"aktion": "zeitstand", "tabelle": "characters", "id": self.tom, "weltzeit": 51,
             "felder": {"people_id": "@halbfeen"}, "anlass": "Ritual in Kapitel 51"},
            {"aktion": "anlegen", "tabelle": "characters", "ref": "lio", "ab": 10, "bis": 60, "bis_anlass": "fällt",
             "felder": {"name": "Lio"}},
            {"aktion": "zeitstand", "tabelle": "characters", "id": "@lio", "ab": 30, "felder": {"role": "Hauptmann"}},
        ]}
        self.assertEqual(service.validate_payload(payload), [])
        pid = service.store_proposal(self.db, "test", payload, None)
        report = service.apply_proposal(self.db, pid)
        self.assertEqual((report["angelegt"], report["zeitstaende"], report["fehlgeschlagen"]), (2, 4, 0))
        halbfee = service.find_by_title(self.db, "peoples", "Halbfeen")
        self.assertEqual(service.get_row(self.db, "characters", self.tom, at=51)["people_id"], halbfee)
        lio = service.find_by_title(self.db, "characters", "Lio")
        self.assertEqual(zeit.lebensspanne(zeit.staende(self.db, "characters", lio)),
                         {"ab": 10.0, "bis": 60.0, "bis_anlass": "fällt"})
        bad = service.validate_payload({"operationen": [{"aktion": "zeitstand", "tabelle": "events", "id": 1,
                                                          "ab": 1, "felder": {"title": "x"}}]})
        self.assertTrue(bad)
        shown = [o for p in service.list_proposals(self.db) for o in p["operationen"] if o["aktion"] == "zeitstand"]
        self.assertTrue(shown[0]["felder"][0]["wert"].startswith("ab Weltzeit 51"))

    def test_loeschen_nimmt_zeitstaende_mit(self):
        zeit.setzen(self.db, "characters", self.ana, 5, {"role": "Ärztin"})
        service.delete_row(self.db, "characters", self.ana)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM zeitstaende WHERE eintrag_id = ? AND tabelle = 'characters'",
                                         (self.ana,)).fetchone()[0], 0)


class ParallelweltZeitTests(unittest.TestCase):
    def test_neue_figur_nimmt_ihren_verlauf_mit(self):
        from story_world import parallelwelt
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["STORY_WORLDS_DIR"] = tmp
            try:
                ur = worlds.create_world("Urwelt", seed=False)
                with worlds.open_world(ur) as conn:
                    mensch = service.create_row(conn, "peoples", {"name": "Menschen"})
                fork = parallelwelt.abzweigen(ur, "Experiment")["slug"]
                with worlds.open_world(fork) as conn:
                    vamp = service.create_row(conn, "peoples", {"name": "Vampire"})
                    tom = service.create_row(conn, "characters", {"name": "Tom", "people_id": mensch})
                    zeit.setzen(conn, "characters", tom, 2028, {"people_id": vamp}, anlass="gebissen")
                    zeit.lebensspanne_setzen(conn, "characters", tom, 2000, None)
                parallelwelt.uebernehmen(fork, ["characters", "peoples"])
                with worlds.open_world(ur) as conn:
                    pid = conn.execute("SELECT id FROM proposals ORDER BY id DESC").fetchone()[0]
                    service.apply_proposal(conn, pid)
                    tom = service.find_by_title(conn, "characters", "Tom")
                    vamp = service.find_by_title(conn, "peoples", "Vampire")
                    self.assertEqual(service.get_row(conn, "characters", tom, at=2030)["people_id"], vamp)
                    self.assertEqual(zeit.lebensspanne(zeit.staende(conn, "characters", tom))["ab"], 2000.0)
            finally:
                os.environ.pop("STORY_WORLDS_DIR", None)


class MigrationTests(unittest.TestCase):
    def test_alte_zeitfelder_werden_ueberfuehrt(self):
        conn = connect(":memory:")
        initialize(conn)
        conn.executescript("""
            CREATE TABLE character_presence (id INTEGER PRIMARY KEY, character_id INTEGER, location_id INTEGER,
                                             world_start REAL, world_end REAL);
            CREATE TABLE character_status_history (id INTEGER PRIMARY KEY, character_id INTEGER, world_time REAL,
                                                   status TEXT);
            INSERT INTO characters (id, name) VALUES (1, 'Tavi');
            INSERT INTO locations (id, name) VALUES (1, 'A'), (2, 'B');
            INSERT INTO character_presence (character_id, location_id, world_start, world_end) VALUES (1, 1, 0, 10), (1, 2, 12, NULL);
            INSERT INTO character_status_history (character_id, world_time, status) VALUES (1, 20, 'tot');
        """)
        conn.execute("PRAGMA user_version = 1")
        migrate(conn)  # Version 7/9 legen jobs, Beziehungen und Technik an; Version 23 überführt
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM alt_v22_character_presence").fetchone()[0], 2)
        changes = zeit.staende(conn, "characters", 1)
        self.assertEqual([(c["ab"], c["feld"], c["wert"]) for c in changes],
                         [(0.0, "location_id", 1), (10.0, "location_id", None), (12.0, "location_id", 2),
                          (20.0, "status", "tot")])
        conn.execute("INSERT INTO jobs (id, character_id, title, from_world_time, to_world_time) VALUES (1, 1, 'Pilot', 3, 8)")
        conn.execute("PRAGMA user_version = 22")
        conn.execute("DELETE FROM zeitstaende")
        migrate(conn)
        self.assertEqual(zeit.lebensspanne(zeit.staende(conn, "jobs", 1)), {"ab": 3.0, "bis": 8.0, "bis_anlass": None})
        self.assertEqual(conn.execute("SELECT from_world_time FROM jobs").fetchone()[0], 3)  # Altwert bleibt erhalten


if __name__ == "__main__":
    unittest.main()
