"""Ende-zu-Ende über die Web-Schnittstelle (wie die Oberfläche): Spoilerschutz, Zeitreise-Abfragen, Kalender,
Reise- und Wissensregeln sowie Fehlerfälle (PLAN.md, Meilenstein 5). Ohne Netz, ohne echte KI."""

import json
import os
import re
import sqlite3
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

os.environ.setdefault("STORY_QUALITY", os.path.join(tempfile.mkdtemp(prefix="sw-qual-"), "q.sqlite3"))

CANARY = "KANARIE"  # steckt in jedem geheimen Inhalt – darf ohne Backstage nirgends auftauchen


class EndeZuEndeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.env = {"STORY_WORLDS_DIR": cls.tmp.name, "STORY_CONFIG": os.path.join(cls.tmp.name, "config.json"),
                   # KI zeigt auf einen Port, an dem niemand lauscht → jeder KI-Aufruf scheitert
                   "STORY_LLM_BASE_URL": "http://127.0.0.1:9/v1", "STORY_LLM_MODEL": "tot"}
        cls.saved = {k: os.environ.get(k) for k in cls.env}
        os.environ.update(cls.env)
        from story_world import web
        cls.server = web.make_server(0)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.slug = cls.call("POST", "/api/worlds", {"name": "Ende zu Ende", "startbestand": True})[1]["slug"]
        cls._build()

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

    @classmethod
    def call(cls, method, path, body=None, reveal=False, raw=None):
        headers = {"X-Story-World": "1", "Content-Type": "application/json"}
        if reveal:
            headers["X-Reveal"] = "1"
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        req = urllib.request.Request(f"http://127.0.0.1:{cls.port}{path}", method=method, headers=headers, data=data)
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    @classmethod
    def row(cls, table, reveal=False, **fields):
        code, data = cls.call("POST", f"/api/w/{cls.slug}/rows/{table}", fields, reveal=reveal)
        assert code == 200, (table, fields, data)
        return data["id"]

    @classmethod
    def _build(cls):
        r = cls.row
        cls.sool = r("locations", name="Sool", kind="system")
        cls.erde = r("locations", name="Erde", kind="planet", parent_id=cls.sool)
        cls.mars = r("locations", name="Mars", kind="planet", parent_id=cls.sool)
        cls.hh = r("locations", name="Hamburg", kind="stadt", parent_id=cls.erde)
        cls.basis = r("locations", reveal=True, visibility="backstage", name=f"{CANARY}-Basis", kind="stadt",
                      parent_id=cls.mars)
        r("distances", from_location_id=cls.erde, to_location_id=cls.mars, distance=200)
        r("technologies", name="Warpblase", kind="antrieb", speed=100, prep_time=1)
        r("technologies", reveal=True, visibility="backstage", name=f"{CANARY}-Sprungtor", kind="portal", speed=100000,
          prep_time=50)  # zählt für Reisezeiten mit (Kanon), ist hier aber langsamer als die Warpblase
        cls.tavi = r("characters", name="Tavi")
        cls.spion = r("characters", reveal=True, visibility="backstage", name=f"{CANARY}-Spion")
        r("events", title="Frühes Fest", world_time=5)
        r("events", title="Späte Landung", world_time=50)
        r("events", reveal=True, visibility="backstage", title=f"{CANARY}-Verrat", world_time=5)
        r("knowledge", character_id=cls.tavi, content="Der Mars hat zwei Monde", since_world_time=5,
          source="Bordrechner", status="wahr")
        r("knowledge", reveal=True, visibility="backstage", character_id=cls.tavi, content=f"{CANARY}-Wissen",
          since_world_time=5, source="Funkspruch", status="wahr")
        r("mysteries", reveal=True, description="Wer sendet das Signal?", status="offen", truth=f"{CANARY}-Wahrheit")
        # Aufenthalte und Lebensstatus (Zeitachse) schreibt sonst der Archivar
        db = sqlite3.connect(os.path.join(cls.tmp.name, f"{cls.slug}.sqlite3"))

        def stay(cid, place, start, end):
            ins = "INSERT INTO zeitstaende (tabelle, eintrag_id, ab, feld, wert) VALUES ('characters', ?, ?, 'location_id', ?)"
            db.execute(ins, (cid, start, json.dumps(place)))
            db.execute(ins, (cid, end, "null"))
        stay(cls.tavi, cls.hh, 0, 10)
        stay(cls.tavi, cls.mars, 11, 20)            # 1 Einheit, nötig sind 3 (Warpblase)
        stay(cls.tavi, cls.basis, 20.5, 30)         # geheimer Ort: darf in keinem Befund stehen
        stay(cls.spion, cls.basis, 0, 40)
        db.execute("INSERT INTO zeitstaende (tabelle, eintrag_id, ab, feld, wert) VALUES ('characters', ?, 25, 'status', ?)",
                   (cls.tavi, json.dumps("tot")))
        stay(cls.tavi, cls.erde, 31, 40)  # tot und zu schnell von der geheimen Basis zur Erde
        db.commit()
        db.close()

    def w(self, path):
        return f"/api/w/{self.slug}{path}"

    # ------------------------------------------------------------ Spoilerschutz

    def test_spoilerschutz_ueberall(self):
        paths = ["/overview", "/rows/locations", "/rows/characters", "/rows/events", "/rows/technologies",
                 "/rows/knowledge", "/rows/mysteries", "/gaps", "/search?q=" + CANARY, "/search?q=Signal",
                 "/zeit?t=30", "/konsistenz", f"/reise?von={self.hh}&nach={self.mars}",
                 f"/dossier/characters/{self.tavi}", f"/dossier/locations/{self.mars}", "/audit", "/episodes",
                 "/stories", "/runs"]
        for path in paths:
            code, data = self.call("GET", self.w(path))
            self.assertEqual(code, 200, (path, data))
            self.assertNotIn(CANARY, json.dumps(data, ensure_ascii=False), path)
        # mit Backstage ist alles da
        self.assertIn(f"{CANARY}-Wahrheit", json.dumps(self.call("GET", self.w("/rows/mysteries"), reveal=True)[1]))
        self.assertIn(f"{CANARY}-Verrat", json.dumps(self.call("GET", self.w("/zeit?t=30"), reveal=True)[1],
                                                       ensure_ascii=False))
        self.assertIn(f"{CANARY}-Spion", json.dumps(self.call("GET", self.w("/konsistenz"), reveal=True)[1],
                                                      ensure_ascii=False) + json.dumps(
            self.call("GET", self.w("/rows/characters"), reveal=True)[1], ensure_ascii=False))
        # Geheimes ist auch direkt nicht abrufbar, und ohne Backstage lässt sich nichts verstecken
        self.assertEqual(self.call("GET", self.w(f"/rows/characters/{self.spion}"))[0], 404)
        sichtbar = self.row("events", visibility="backstage", title="Versuch", world_time=999)
        self.assertEqual(self.call("GET", self.w(f"/rows/events/{sichtbar}"))[1]["visibility"], "offen")

    def test_geheime_orte_in_reise_und_konsistenz(self):
        code, data = self.call("GET", self.w(f"/reise?von={self.hh}&nach={self.basis}"))
        self.assertEqual(code, 404)                                  # Ziel ist geheim → gibt es nicht
        self.assertNotIn(CANARY, json.dumps(data, ensure_ascii=False))
        code, data = self.call("GET", self.w(f"/reise?von={self.hh}&nach={self.basis}"), reveal=True)
        self.assertEqual((code, data["nach"]), (200, f"{CANARY}-Basis"))
        texte = " ".join(p["text"] for p in self.call("GET", self.w("/konsistenz"))[1]["probleme"])
        self.assertIn("Hamburg", texte)                              # offener Befund bleibt sichtbar …
        self.assertIn("einem verborgenen Ort", texte)                # … ohne den geheimen Ort zu verraten
        self.assertNotIn(CANARY, texte)
        mit = " ".join(p["text"] for p in self.call("GET", self.w("/konsistenz"), reveal=True)[1]["probleme"])
        self.assertIn(f"{CANARY}-Basis", mit)

    # ------------------------------------------------------------ Zeitreise und Kalender

    def test_zeitreise_zeigt_nur_was_galt(self):
        frueh = self.call("GET", self.w("/zeit?t=10"))[1]["zustand"]
        self.assertEqual([e["titel"] for e in frueh["ereignisse"]], ["Frühes Fest"])
        spaet = self.call("GET", self.w("/zeit?t=60"))[1]["zustand"]
        self.assertEqual([e["titel"] for e in spaet["ereignisse"]], ["Frühes Fest", "Späte Landung"])
        tavi = lambda z: next(f for f in z["figuren"] if f["name"] == "Tavi")
        self.assertEqual(tavi(self.call("GET", self.w("/zeit?t=3"))[1]["zustand"])["wissen"], 0)
        self.assertEqual(tavi(frueh)["wissen"], 1)                   # ohne das geheime Wissen
        self.assertEqual(tavi(self.call("GET", self.w("/zeit?t=10"), reveal=True)[1]["zustand"])["wissen"], 2)
        acht = self.call("GET", self.w("/zeit?t=8"))[1]["zustand"]
        self.assertEqual((tavi(acht)["ort"], tavi(acht)["status"]), ("Hamburg", "unbekannt"))
        self.assertEqual(tavi(self.call("GET", self.w("/zeit?t=26"))[1]["zustand"])["status"], "tot")

    def test_kalender_nennt_namen_statt_tageszahlen(self):
        code, cals = self.call("GET", self.w("/rows/calendars"))
        cid = cals["rows"][0]["id"]
        self.assertEqual(self.call("PUT", self.w(f"/rows/calendars/{cid}"),
                                   {"epoch": 0, "year_length": 360, "cycles_per_year": 4,
                                    "year_names": "Eisfalke\nSonnenkranich", "cycle_names": ""})[0], 200)
        texte = [k["text"] for k in self.call("GET", self.w("/zeit?t=450"))[1]["zustand"]["kalender"] if k["text"]]
        self.assertIn("Sonnenkranich, zweiter Zyklus", texte)
        self.assertFalse(any(re.search(r"\d", t) for t in texte), texte)

    # ------------------------------------------------------------ Reise- und Wissensregeln

    def test_reise_und_wissensregeln(self):
        r = self.call("GET", self.w(f"/reise?von={self.hh}&nach={self.mars}"))[1]
        self.assertEqual((r["entfernung"], r["pfad"][0], r["pfad"][-1]), (200.0, "Hamburg", "Mars"))
        self.assertEqual([x["technik"] for x in r["reisezeiten"]], ["Warpblase"])  # geheimes Tor bleibt verborgen
        mit = self.call("GET", self.w(f"/reise?von={self.hh}&nach={self.mars}"), reveal=True)[1]
        self.assertEqual(len(mit["reisezeiten"]), 2)
        self.assertEqual(r["reisezeiten"][0]["dauer"], 3.0)
        probleme = self.call("GET", self.w("/konsistenz"))[1]["probleme"]
        self.assertEqual(sorted({p["art"] for p in probleme}), ["Reise", "Status"])
        # Wissen braucht eine Quelle und einen gültigen Status
        code, data = self.call("POST", self.w("/rows/knowledge"), {"character_id": self.tavi, "content": "x",
                                                                   "since_world_time": 1, "source": " ", "status": "wahr"})
        self.assertEqual(code, 400)
        self.assertIn("Quelle", data["fehler"])
        code, data = self.call("POST", self.w("/rows/knowledge"), {"character_id": self.tavi, "content": "x",
                                                                   "since_world_time": 1, "source": "a", "status": "magisch"})
        self.assertEqual(code, 400)
        code, data = self.call("POST", self.w("/rows/knowledge"), {"character_id": 999, "content": "x",
                                                                   "since_world_time": 1, "source": "a", "status": "wahr"})
        self.assertEqual(code, 400)

    # ------------------------------------------------------------ Fehlerfälle

    def test_fehlerfaelle_klar_und_ohne_absturz(self):
        cases = [
            ("GET", "/api/w/gibt-es-nicht/overview", None, None, 404),
            ("GET", "/api/w/../../etc/overview", None, None, 404),
            ("GET", self.w("/rows/unbekannt"), None, None, 400),
            ("GET", self.w("/rows/events/99999"), None, None, 404),
            ("GET", self.w("/reise"), None, None, 400),               # Angaben fehlen
            ("GET", self.w("/reise?von=abc&nach=1"), None, None, 400),
            ("GET", self.w("/zeit?t=morgen"), None, None, 400),
            ("POST", self.w("/rows/events"), None, b"{kaputt", 400),  # kein JSON
            ("POST", self.w("/rows/events"), None, b"[1, 2]", 400),    # kein Objekt
            ("POST", self.w("/rows/events"), {"title": "Ohne Zeit"}, None, 400),
            ("POST", self.w("/rows/events"), {"title": "Zeit", "world_time": "bald"}, None, 400),
            ("DELETE", self.w(f"/rows/locations/{self.sool}"), None, None, 400),  # andere Orte liegen darin
            ("POST", self.w("/episodes/ki"), {"woerter": 50}, None, 400),
        ]
        for method, path, body, raw, expected in cases:
            code, data = self.call(method, path, body, raw=raw)
            self.assertEqual(code, expected, (method, path, data))
            self.assertTrue(data.get("fehler"), (path, data))
            self.assertNotIn("Traceback", json.dumps(data))
        self.assertEqual(self.call("GET", self.w("/rows/locations"))[0], 200)  # Welt bleibt benutzbar

    def test_ki_faellt_aus_ohne_halbe_aenderungen(self):
        before = self.call("GET", self.w("/rows/locations"), reveal=True)[1]["rows"]
        code, data = self.call("POST", self.w("/impulses"), {"title": "Neue Station", "content": "Eine Station.",
                                                             "kind": "ort", "ki_sofort": True})
        self.assertEqual(code, 200, data)
        job = None
        for _ in range(200):
            job = next((j for j in self.call("GET", "/api/jobs")[1]["jobs"] if "Neue Station" in json.dumps(j)), None)
            if job and job["status"] != "laeuft":
                break
            time.sleep(0.05)
        self.assertIsNotNone(job)
        self.assertNotEqual(job["status"], "fertig", job)
        self.assertEqual(self.call("GET", self.w("/rows/locations"), reveal=True)[1]["rows"], before)
        imp = next(i for i in self.call("GET", self.w("/impulses"))[1]["impulse"] if i["title"] == "Neue Station")
        self.assertNotEqual(imp["status"], "eingearbeitet")
        lauf = self.call("GET", self.w("/runs"))[1]["laeufe"][0]
        self.assertEqual(lauf["status"], "fehler")
        self.assertEqual(self.call("GET", self.w("/overview"))[0], 200)

    def test_neuere_datenbank_wird_klar_abgelehnt(self):
        path = os.path.join(self.tmp.name, "zukunft.sqlite3")
        db = sqlite3.connect(path)
        db.execute("PRAGMA user_version = 999")
        db.execute("CREATE TABLE world_meta (key TEXT PRIMARY KEY, value TEXT)")
        db.commit()
        db.close()
        code, data = self.call("GET", "/api/w/zukunft/overview")
        self.assertEqual(code, 409, data)
        self.assertIn("aktualisieren", data["fehler"])
        listed = next(x for x in self.call("GET", "/api/worlds")[1]["welten"] if x["slug"] == "zukunft")
        self.assertIn("Schema-Version", listed["beschreibung"])


if __name__ == "__main__":
    unittest.main()
