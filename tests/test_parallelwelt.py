"""Parallelwelten: abzweigen, Bestand nach Regeltabelle als Vorschlag zurück, Geschichten mit Prüfer und Archivar
gegen die Urwelt, Freigabe zieht Strang und Rätsel nach. Ohne Netz, KI gefälscht."""

import json
import os
import sqlite3
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("STORY_QUALITY", os.path.join(tempfile.mkdtemp(prefix="sw-qual-"), "q.sqlite3"))

from story_world import episodes, parallelwelt, providers, regie, service, worlds  # noqa: E402

KEYS = ("STORY_WORLDS_DIR", "STORY_CONFIG")


class ParallelweltTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = {k: os.environ.get(k) for k in KEYS}
        os.environ["STORY_WORLDS_DIR"] = os.path.join(self.tmp.name, "welten")
        os.environ["STORY_CONFIG"] = os.path.join(self.tmp.name, "c.json")
        self.ur = worlds.create_world("Urwelt", seed=False)
        with worlds.open_world(self.ur) as c:
            self.mensch = service.create_row(c, "peoples", {"name": "Menschen"})
            self.sool = service.create_row(c, "locations", {"name": "Sool", "kind": "system"})
            self.erde = service.create_row(c, "locations", {"name": "Erde", "kind": "planet", "parent_id": self.sool})
            self.mond = service.create_row(c, "locations", {"name": "Altmond", "kind": "mond", "parent_id": self.erde})
            self.iva = service.create_row(c, "characters", {"first_name": "Iva", "last_name": "Morell",
                                                            "description": "Pilotin", "people_id": self.mensch})
            self.strang = service.create_row(c, "threads", {"title": "Heimkehr", "level": "mikro",
                                                            "world_time_cursor": 10})
            self.raetsel = service.create_row(c, "mysteries", {"description": "Das Signal", "status": "offen"})

    def tearDown(self):
        for k, v in self.old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def fork(self):
        return parallelwelt.abzweigen(self.ur, "Experiment")["slug"]

    def test_abzweigen_ist_kopie_und_urwelt_bleibt(self):
        with worlds.open_world(self.ur) as c:
            service.set_setting(c, "auto_folge", "1")
        slug = self.fork()
        with worlds.open_world(slug) as c:
            data = parallelwelt.info(c)
            self.assertEqual((data["von"], data["von_name"]), (self.ur, "Urwelt"))
            self.assertEqual(data["stand"]["characters"], self.iva)
            self.assertEqual(service.setting(c, "auto_folge"), "0")  # keine doppelten Tagesläufe
            self.assertEqual(service.meta(c)["name"], "Experiment")
            self.assertTrue(c.execute("SELECT 1 FROM characters WHERE id = ?", (self.iva,)).fetchone())
        with worlds.open_world(self.ur) as c:
            self.assertIsNone(parallelwelt.info(c))
            self.assertEqual(service.setting(c, "auto_folge"), "1")
        listed = {w["slug"]: w for w in worlds.list_worlds()}
        self.assertEqual(listed[slug]["parallel_von"]["slug"], self.ur)
        self.assertIsNone(listed[self.ur]["parallel_von"])
        self.assertNotEqual(self.fork(), slug)  # zweiter Abzweig mit gleichem Namen bekommt eigenen Slug

    def test_bestand_nach_regeln_als_vorschlag(self):
        slug = self.fork()
        with worlds.open_world(slug) as c:
            hafen = service.create_row(c, "locations", {"name": "Kraterhafen", "kind": "stadt", "parent_id": self.mond})
            werft = service.create_row(c, "organizations", {"name": "Mondwerft", "location_id": hafen})
            kael = service.create_row(c, "characters", {"first_name": "Kael", "last_name": "Duur", "location_id": hafen,
                                                        "people_id": self.mensch})
            service.create_row(c, "jobs", {"character_id": kael, "title": "Schweißer", "organization_id": werft})
            service.create_row(c, "character_relations", {"character_id": kael, "kind": "kind", "other_id": self.iva})
            service.create_row(c, "character_relations", {"character_id": kael, "kind": "rivale", "other_id": self.iva})
            service.create_row(c, "events", {"title": "Explosion", "world_time": 12})
            service.create_row(c, "locations", {"name": "Geheimlabor", "kind": "stadt", "parent_id": self.mond},
                               visibility="backstage")
            c.execute("UPDATE characters SET description = 'tot (Parallelwelt)' WHERE id = ?", (self.iva,))
        with worlds.open_world(self.ur) as c:  # in der Urwelt geht es weiter: Altmond gelöscht, id neu vergeben
            c.execute("DELETE FROM locations WHERE id = ?", (self.mond,))
            reused = service.create_row(c, "locations", {"name": "Neumond", "kind": "mond", "parent_id": self.erde})
            self.assertEqual(reused, self.mond)

        pre = parallelwelt.vorschau(slug)
        kats = {k["id"]: k for k in pre["kategorien"]}
        self.assertEqual((kats["characters"]["neu"], kats["familie"]["neu"], kats["beziehungen"]["neu"]), (1, 1, 1))
        self.assertTrue(kats["characters"]["gewaehlt"] and kats["familie"]["gewaehlt"])
        self.assertFalse(kats["beziehungen"]["gewaehlt"] or kats["events"]["gewaehlt"])
        self.assertEqual(kats["locations"]["verborgen"], 1)
        self.assertNotIn("Geheimlabor", kats["locations"]["beispiele"])

        standard = [k for k, v in kats.items() if v["gewaehlt"]]
        r = parallelwelt.uebernehmen(slug, standard)
        self.assertTrue(r["vorschlag"])
        self.assertTrue(any("Kraterhafen" in h and "Liegt in" in h for h in r["hinweise"]), r["hinweise"])
        self.assertFalse(any("Geheimlabor" in h for h in r["hinweise"]))  # Backstage bleibt verborgen
        with worlds.open_world(self.ur) as c:
            prop = c.execute("SELECT * FROM proposals WHERE id = ?", (r["vorschlag"],)).fetchone()
            self.assertEqual(prop["status"], "offen")  # nie automatisch übernommen
            ops = json.loads(prop["payload"])["operationen"]
            tables = [o["tabelle"] for o in ops]
            self.assertNotIn("events", tables)
            self.assertEqual(tables.count("character_relations"), 1)
            self.assertLess(tables.index("locations"), tables.index("characters"))  # Verweisziele zuerst
            report = service.apply_proposal(c, r["vorschlag"])
            self.assertEqual(report["fehlgeschlagen"], 0, report["hinweise"])
            kael = c.execute("SELECT * FROM characters WHERE first_name = 'Kael'").fetchone()
            hafen = c.execute("SELECT * FROM locations WHERE name = 'Kraterhafen'").fetchone()
            self.assertEqual(kael["location_id"], hafen["id"])
            self.assertEqual(kael["people_id"], self.mensch)
            self.assertIsNone(hafen["parent_id"])  # Altmond gibt es in der Urwelt nicht mehr – nicht auf Neumond gebogen
            job = c.execute("SELECT * FROM jobs WHERE character_id = ?", (kael["id"],)).fetchone()
            self.assertEqual(c.execute("SELECT name FROM organizations WHERE id = ?", (job["organization_id"],)).fetchone()[0],
                             "Mondwerft")
            rel = c.execute("SELECT kind, other_id FROM character_relations WHERE character_id = ?", (kael["id"],)).fetchall()
            self.assertEqual([tuple(x) for x in rel], [("kind", self.iva)])
            self.assertEqual(c.execute("SELECT description FROM characters WHERE id = ?", (self.iva,)).fetchone()[0],
                             "Pilotin")  # alter Bestand bleibt unberührt
            self.assertEqual(c.execute("SELECT visibility FROM locations WHERE name = 'Geheimlabor'").fetchone()[0],
                             "backstage")
            self.assertFalse(c.execute("SELECT 1 FROM events").fetchone())

        again = parallelwelt.uebernehmen(slug, standard)  # schon übergeben → nichts doppelt
        self.assertIsNone(again["vorschlag"])
        erneut = parallelwelt.uebernehmen(slug, standard, erneut=True)
        with worlds.open_world(self.ur) as c:
            service.apply_proposal(c, erneut["vorschlag"])
            self.assertEqual(c.execute("SELECT COUNT(*) FROM characters WHERE first_name = 'Kael'").fetchone()[0], 1)
        self.assertEqual(parallelwelt.vorschau(slug)["kategorien"][0]["schon"], 1)

    def _fake_ki(self, calls):
        answers = {
            "pruefer": {"widersprueche": [{"schwere": "hoch", "beschreibung": "Iva ist hier woanders",
                                           "stelle": "Kapitel 1", "loesung": "Ort ändern"}], "fazit": "Fast."},
            "archivar": {"folgen_zusammenfassung": "Kael findet das Signal.", "ende_uebergabe": "Kael wartet.",
                         "operationen": [{"aktion": "anlegen", "tabelle": "events", "ref": "fund",
                                          "felder": {"title": "Signalfund", "world_time": 15}},
                                         {"aktion": "anlegen", "tabelle": "threads", "ref": "s",
                                          "felder": {"title": "Kraterlicht", "level": "mikro", "world_time_cursor": 14}}],
                         "raetsel_status": [{"id": self.raetsel, "status": "angedeutet"}], "ripples": []},
        }

        def complete(messages, task="standard", chain=None, **kw):
            calls.append((task, messages))
            return json.dumps(answers[task], ensure_ascii=False), "Fake · m"
        return complete

    def test_geschichte_uebernehmen_und_freigeben(self):
        slug = self.fork()
        with worlds.open_world(slug) as c:
            kael = service.create_row(c, "characters", {"first_name": "Kael", "last_name": "Duur"})
            tid = service.create_row(c, "threads", {"title": "Kraterlicht", "level": "mikro", "world_time_cursor": 14,
                                                    "pov_id": kael})
            plan = {"titel": "Kraterlicht", "typ": "gegenwart", "welt_start": 14, "welt_ende": 16,
                    "strang": {"id": tid}, "figuren": [{"id": kael}, {"id": self.iva}], "einschuebe": [1],
                    "kapitel": [{"teil": "ganz", "titel": "x", "inhalt": "y"}]}
            c.execute("INSERT INTO episodes (release_nr, thread_id, world_start, world_end, type, text, title, summary, "
                      "status, plan, form, metrics, word_count) VALUES (1, ?, 14, 16, 'gegenwart', ?, 'Kraterlicht', "
                      "'alt', 'fertig', ?, 'geschichte', '{}', 3)",
                      (tid, "[Erzähler] Kael ist müde.", json.dumps(plan)))
            fid = c.execute("SELECT MAX(id) FROM episodes").fetchone()[0]
            service.set_meta(c, regie._key(fid), json.dumps({"segmente": [{"take": 2}]}))
            c.execute("INSERT INTO episode_ratings (episode_id, stars, comment) VALUES (?, 5, 'super')", (fid,))
        pre = parallelwelt.vorschau(slug)
        self.assertEqual([g["titel"] for g in pre["geschichten"]], ["Kraterlicht"])
        r = parallelwelt.uebernehmen(slug, ["threads"], [fid])
        self.assertEqual(r["geschichten"], [fid])
        self.assertIsNone(r["vorschlag"])  # Strang der Geschichte nicht doppelt als Bestand

        calls = []
        A = ({"id": "f", "name": "Fake"}, "m")
        with mock.patch.object(providers, "complete", self._fake_ki(calls)), \
                mock.patch.object(providers, "resolve_chain", lambda task, cfg=None: [A]):
            res = parallelwelt.geschichte_uebernehmen(slug, fid)
        self.assertEqual([t for t, _ in calls], ["pruefer", "archivar"])
        prompt = calls[0][1][1]["content"]
        self.assertIn("Iva Morell", prompt)  # Kanon der URWELT
        sent_plan = json.loads(prompt.split("PLAN:\n", 1)[1].split("\n\nGESCHICHTE:", 1)[0])
        self.assertIn({"id": self.iva}, sent_plan["figuren"])
        self.assertIn({"name": "Kael Duur", "neu": True}, sent_plan["figuren"])  # gibt es in der Urwelt noch nicht
        self.assertNotIn("einschuebe", sent_plan)

        with worlds.open_world(self.ur) as c:
            ep = c.execute("SELECT * FROM episodes WHERE id = ?", (res["folge"],)).fetchone()
            self.assertEqual((ep["status"], ep["form"], ep["summary"]), ("freigabe", "geschichte", "Kael findet das Signal."))
            thread = c.execute("SELECT * FROM threads WHERE id = ?", (ep["thread_id"],)).fetchone()
            self.assertEqual((thread["title"], thread["pov_id"]), ("Kraterlicht", None))
            self.assertEqual(c.execute("SELECT COUNT(*) FROM threads WHERE title = 'Kraterlicht'").fetchone()[0], 1)
            metrics = json.loads(ep["metrics"])
            self.assertIn("Parallelwelt", metrics["freigabe_gruende"][0])
            self.assertTrue(any("1 wichtige" in g for g in metrics["freigabe_gruende"]))
            self.assertFalse(any("Iva ist hier woanders" in g for g in metrics["freigabe_gruende"]))  # Spoilerschutz
            self.assertEqual(metrics["uebernahme"]["widersprueche"][0]["beschreibung"], "Iva ist hier woanders")
            public = episodes._public_metrics(ep["metrics"], False)["uebernahme"]
            self.assertEqual((public["widersprueche_anzahl"], "widersprueche" in public), (1, False))
            prop = c.execute("SELECT * FROM proposals WHERE id = ?", (res["vorschlag"],)).fetchone()
            ops = json.loads(prop["payload"])["operationen"]
            self.assertEqual([o["tabelle"] for o in ops], ["events"])  # Strang-Duplikat des Archivars rausgefiltert
            self.assertEqual(prop["status"], "offen")
            self.assertTrue(regie.lesen(c, res["folge"]) or c.execute(
                "SELECT 1 FROM world_meta WHERE key = ?", (regie._key(res["folge"]),)).fetchone())
            self.assertEqual(c.execute("SELECT stars FROM episode_ratings WHERE episode_id = ?",
                                       (res["folge"],)).fetchone()[0], 5)
            self.assertEqual(c.execute("SELECT status FROM mysteries WHERE id = ?", (self.raetsel,)).fetchone()[0],
                             "offen")  # erst mit Freigabe
            self.assertEqual(c.execute("SELECT world_time_cursor FROM threads WHERE id = ?",
                                       (ep["thread_id"],)).fetchone()[0], 14)
            self.assertNotIn(res["folge"], [e["id"] for e in episodes._episode_history(c)])
            run = c.execute("SELECT * FROM ai_runs WHERE id = ?", (ep["run_id"],)).fetchone()
            self.assertEqual((run["art"], run["status"]), ("Übernahme", "fertig"))

            c.execute("UPDATE episodes SET status = 'fertig' WHERE id = ?", (res["folge"],))
            done = parallelwelt.freigabe(c, res["folge"])
            self.assertEqual((done["strang"], done["raetsel"]), (True, 1))
            self.assertEqual(c.execute("SELECT status FROM mysteries WHERE id = ?", (self.raetsel,)).fetchone()[0],
                             "angedeutet")
            self.assertEqual(c.execute("SELECT world_time_cursor FROM threads WHERE id = ?",
                                       (ep["thread_id"],)).fetchone()[0], 16)
            self.assertIsNone(parallelwelt.freigabe(c, res["folge"]))  # nur einmal
            self.assertIsNone(parallelwelt.freigabe(c, 999))

        with worlds.open_world(slug) as c:
            data = parallelwelt.info(c)
            self.assertEqual(data["zuordnung"]["episodes"][str(fid)], res["folge"])
            self.assertIn(fid, data["uebergeben"]["episodes"])
        self.assertTrue(parallelwelt.vorschau(slug)["geschichten"][0]["uebergeben"])
        self.assertEqual(parallelwelt.uebernehmen(slug, [], [fid])["geschichten"], [])  # nicht doppelt
        self.assertEqual(parallelwelt.uebernehmen(slug, [], [fid])["schon_uebergeben"], ["Kraterlicht"])

    def test_ki_weg_nichts_halb_uebernommen(self):
        slug = self.fork()
        with worlds.open_world(slug) as c:
            c.execute("INSERT INTO episodes (release_nr, thread_id, world_start, world_end, type, text, title, status) "
                      "VALUES (1, ?, 10, 11, 'gegenwart', '[Erzähler] x', 'Leer', 'fertig')", (self.strang,))
            fid = c.execute("SELECT MAX(id) FROM episodes").fetchone()[0]

        def down(*a, **kw):
            raise providers.ProviderError("nicht erreichbar")
        A = ({"id": "f", "name": "Fake"}, "m")
        with mock.patch.object(providers, "complete", down), \
                mock.patch.object(providers, "resolve_chain", lambda task, cfg=None: [A]):
            with self.assertRaises(parallelwelt.ParallelweltError):
                parallelwelt.geschichte_uebernehmen(slug, fid)
        with worlds.open_world(self.ur) as c:
            self.assertFalse(c.execute("SELECT 1 FROM episodes").fetchone())
            self.assertEqual(c.execute("SELECT status FROM ai_runs ORDER BY id DESC LIMIT 1").fetchone()[0], "fehler")
        self.assertFalse(parallelwelt.vorschau(slug)["geschichten"][0]["uebergeben"])  # erneut versuchbar

    def test_keine_parallelwelt(self):
        with self.assertRaises(parallelwelt.ParallelweltError):
            parallelwelt.vorschau(self.ur)
        with self.assertRaises(parallelwelt.ParallelweltError):
            parallelwelt.uebernehmen(self.ur, ["characters"])

    def test_urwelt_fehlt(self):
        slug = self.fork()
        worlds.path_for(self.ur).rename(worlds.path_for(self.ur).with_suffix(".weg"))
        self.assertFalse(parallelwelt.vorschau(slug)["urwelt_da"])
        with self.assertRaises(parallelwelt.ParallelweltError):
            parallelwelt.uebernehmen(slug, ["characters"])


class ParallelweltWebTests(unittest.TestCase):
    """Wie die Oberfläche: abzweigen, Vorschau, Bestand übergeben, Vorschlag in der Urwelt, Freigabe-Rückmeldung."""

    @classmethod
    def setUpClass(cls):
        import threading
        cls.tmp = tempfile.TemporaryDirectory()
        cls.env = {"STORY_WORLDS_DIR": os.path.join(cls.tmp.name, "welten"), "STORY_CONFIG": os.path.join(cls.tmp.name, "c.json"),
                   "STORY_LLM_BASE_URL": "http://127.0.0.1:9/v1", "STORY_LLM_MODEL": "tot"}
        cls.saved = {k: os.environ.get(k) for k in cls.env}
        os.environ.update(cls.env)
        from story_world import web
        cls.server = web.make_server(0)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp.cleanup()
        for k, v in cls.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def call(self, method, path, body=None):
        import urllib.error
        import urllib.request
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", method=method,
                                     headers={"X-Story-World": "1", "Content-Type": "application/json"},
                                     data=json.dumps(body).encode() if body is not None else None)
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def test_ablauf(self):
        ur = self.call("POST", "/api/worlds", {"name": "Hauptwelt", "startbestand": False})[1]["slug"]
        code, fork = self.call("POST", f"/api/w/{ur}/abzweigen", {})
        self.assertEqual(code, 200, fork)
        self.assertEqual(fork["name"], "Hauptwelt – Parallelwelt")
        worlds_list = {w["slug"]: w for w in self.call("GET", "/api/worlds")[1]["welten"]}
        self.assertEqual(worlds_list[fork["slug"]]["parallel_von"]["name"], "Hauptwelt")
        code, _ = self.call("POST", f"/api/w/{fork['slug']}/rows/characters", {"name": "Neo"})
        self.assertEqual(code, 200)
        code, pre = self.call("GET", f"/api/w/{fork['slug']}/parallelwelt")
        self.assertEqual(code, 200, pre)
        self.assertEqual(next(k for k in pre["kategorien"] if k["id"] == "characters")["beispiele"], ["Neo"])
        code, r = self.call("POST", f"/api/w/{fork['slug']}/parallelwelt/uebernehmen", {"kategorien": ["characters"]})
        self.assertEqual(code, 200, r)
        self.assertNotIn("job", r)
        props = self.call("GET", f"/api/w/{ur}/proposals")[1]
        props = props.get("vorschlaege", props) if isinstance(props, dict) else props
        self.assertTrue(any(p["id"] == r["vorschlag"] and p["status"] == "offen" for p in props))
        self.assertEqual(self.call("GET", f"/api/w/{ur}/parallelwelt")[0], 400)  # Urwelt ist keine Parallelwelt
        code, _ = self.call("POST", f"/api/w/{ur}/proposals/{r['vorschlag']}/uebernehmen", {})
        self.assertEqual(code, 200)
        with worlds.open_world(ur) as c:
            self.assertTrue(c.execute("SELECT 1 FROM characters WHERE name = 'Neo'").fetchone())
            tid = service.create_row(c, "threads", {"title": "S", "level": "mikro", "world_time_cursor": 1})
            c.execute("INSERT INTO episodes (release_nr, thread_id, world_start, world_end, type, text, status, metrics) "
                      "VALUES (1, ?, 1, 2, 'gegenwart', 'x', 'freigabe', ?)",
                      (tid, json.dumps({"uebernahme": {"von": fork["slug"], "offen": {"strang": tid, "typ": "gegenwart",
                                                                                      "welt_ende": 2}}})))
            eid = c.execute("SELECT MAX(id) FROM episodes").fetchone()[0]
        code, rel = self.call("POST", f"/api/w/{ur}/episodes/{eid}/freigeben", {})
        self.assertEqual((code, rel["uebernahme"]["strang"]), (200, True))


if __name__ == "__main__":
    unittest.main()
