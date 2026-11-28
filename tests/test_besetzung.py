"""Lauf #35 (Welt hfy-import): Planer legte neue Figuren per „ergaetzen“ mit erfundenen ids an → 0 Figuren besetzt,
Autor schrieb ohne Figurenliste (sechs Figuren statt zwei), alle Rede im Erzähler-Absatz, Archivar schrieb die
Vorbereitung ab (doppelter Strang). Diese Tests halten fest, dass jede Stufe das jetzt selbst auffängt."""

import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

os.environ.setdefault("STORY_QUALITY", os.path.join(tempfile.mkdtemp(prefix="sw-qual-"), "q.sqlite3"))

from story_world import episodes, regie, service  # noqa: E402
from story_world.database import connect  # noqa: E402
from story_world.migrations import migrate  # noqa: E402


def fresh():
    conn = connect(":memory:")
    migrate(conn)
    return conn


# Vorbereitung wie in Lauf #35 – neue Figuren als „ergaetzen“ mit erfundenen ids, Jobs per @Name
PREP = [
    {"aktion": "anlegen", "tabelle": "threads", "ref": "neuer_strang",
     "felder": {"title": "Zwei Linien", "level": "mikro", "world_time_cursor": 10}},
    {"aktion": "ergaetzen", "tabelle": "characters", "id": 7, "felder": {"first_name": "Iva", "name": "Iva",
                                                                         "gender": "weiblich"}},
    {"aktion": "ergaetzen", "tabelle": "characters", "id": 8, "felder": {"first_name": "Sarn", "name": "Sarn",
                                                                         "gender": "männlich"}},
    {"aktion": "ergaetzen", "tabelle": "jobs", "id": 4, "felder": {"character_id": "@Iva", "title": "Sensorik"}},
    {"aktion": "ergaetzen", "tabelle": "jobs", "id": 5, "felder": {"character_id": 8, "title": "Stabilisation"}},
]


def plan(**kw):
    p = {"titel": "Der Riss", "strang": {"ref": "neuer_strang"}, "typ": "gegenwart", "welt_start": 10, "welt_ende": 11,
         "figuren": [{"id": 7}, {"id": 8}],
         "einstieg": {"figur": "Iva", "wer": "27, Rekrutin", "gefuehl": "unruhig", "lage": "Dienstwechsel", "ort": "Band"},
         "kapitel": [{"teil": "anfang", "titel": "Eins", "inhalt": "Iva trifft Sarn.", "woerter": 300},
                     {"teil": "mitte", "titel": "Zwei", "inhalt": "Sie finden zueinander.", "woerter": 300}],
         "einschuebe": [], "andeutungen": "", "ende_abschluss": "Iva kehrt in ihre Kabine zurück.",
         "ende_uebergabe": None, "vorbereitung": json.loads(json.dumps(PREP))}
    p.update(kw)
    return p


class HeilungTests(unittest.TestCase):
    def test_erfundene_ids_werden_neu_angelegt(self):
        conn = fresh()
        ops = json.loads(json.dumps(PREP))
        self.assertEqual(service.validate_payload({"operationen": ops}), [])  # „ergaetzen“ → „ergaenzen“
        report = service._apply_operations(conn, ops)
        self.assertEqual(report["fehlgeschlagen"], 0, report["hinweise"])
        names = [r[0] for r in conn.execute("SELECT name FROM characters ORDER BY id")]
        self.assertEqual(names, ["Iva", "Sarn"])
        sarn = conn.execute("SELECT id FROM characters WHERE name = 'Sarn'").fetchone()[0]
        iva = conn.execute("SELECT id FROM characters WHERE name = 'Iva'").fetchone()[0]
        jobs = dict(conn.execute("SELECT title, character_id FROM jobs").fetchall())
        self.assertEqual(jobs, {"Sensorik": iva, "Stabilisation": sarn})  # @Iva und erfundene id 8 aufgelöst
        self.assertEqual(report["ersetzt"]["characters:8"], "@Sarn")

    def test_id_eines_anderen_datensatzes_wird_nicht_ueberschrieben(self):
        conn = fresh()
        mara = service.create_row(conn, "characters", {"name": "Mara", "role": "Pilotin"})
        report = service._apply_operations(conn, [{"aktion": "ergaenzen", "tabelle": "characters", "id": mara,
                                                   "felder": {"name": "Iva", "description": "neu"}}])
        self.assertIn("neu angelegt", " ".join(report["hinweise"]))
        self.assertIsNone(conn.execute("SELECT description FROM characters WHERE id = ?", (mara,)).fetchone()[0])
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM characters").fetchone()[0], 2)

    def test_gleiche_figur_mit_nachname_wird_ergaenzt(self):
        conn = fresh()
        mara = service.create_row(conn, "characters", {"first_name": "Mara"})
        service._apply_operations(conn, [{"aktion": "ergaenzen", "tabelle": "characters", "id": mara,
                                          "felder": {"first_name": "Mara", "last_name": "Kess", "role": "Pilotin"}}])
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM characters").fetchone()[0], 1)
        self.assertEqual(conn.execute("SELECT role FROM characters").fetchone()[0], "Pilotin")

    def test_nichts_doppelt_anlegen(self):
        conn = fresh()
        iva = service.create_row(conn, "characters", {"name": "Iva"})
        erde = service.create_row(conn, "locations", {"name": "Erde", "kind": "planet"})
        mars = service.create_row(conn, "locations", {"name": "Mars", "kind": "planet"})
        service.create_row(conn, "locations", {"name": "Hafen", "kind": "stadt", "parent_id": erde})
        report = service._apply_operations(conn, [
            {"aktion": "anlegen", "tabelle": "characters", "ref": "iva", "felder": {"name": "iva", "role": "Rekrutin"}},
            {"aktion": "anlegen", "tabelle": "jobs", "felder": {"character_id": "@iva", "title": "Schicht"}},
            {"aktion": "anlegen", "tabelle": "locations", "felder": {"name": "Hafen", "kind": "stadt", "parent_id": mars}}])
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM characters").fetchone()[0], 1)
        self.assertEqual(conn.execute("SELECT role FROM characters").fetchone()[0], "Rekrutin")
        self.assertEqual(conn.execute("SELECT character_id FROM jobs").fetchone()[0], iva)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM locations WHERE name = 'Hafen'").fetchone()[0], 2)
        self.assertIn("gibt es schon", " ".join(report["hinweise"]))

    def test_probelauf_aendert_die_operationen_nicht(self):
        conn = fresh()
        ops = json.loads(json.dumps(PREP))
        service.check_operations(conn, ops)
        self.assertEqual(ops[1]["id"], 7)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM characters").fetchone()[0], 0)


class PlanTests(unittest.TestCase):
    def test_plan_mit_erfundenen_ids_besetzt_beide_figuren(self):
        conn = fresh()
        p = plan()
        self.assertEqual(episodes.plan_check(conn, p), [])
        self.assertEqual(episodes.figure_hints(conn, p), [])
        self.assertEqual([k["teil"] for k in p["kapitel"]], ["anfang", "ende"])

        class Run:
            def step(self, *a, **k):
                pass
        episodes.settle_figures(conn, Run(), p)
        refs, thread = episodes._apply_preparation(conn, Run(), p)
        cast = episodes._cast(conn, p, refs)
        self.assertEqual([c["name"] for c in cast], ["Iva", "Sarn"])
        self.assertEqual(p["figuren"], [{"id": c["id"]} for c in cast])
        self.assertEqual(conn.execute("SELECT title FROM threads WHERE id = ?", (thread,)).fetchone()[0], "Zwei Linien")

    def test_unbekannte_figur_gibt_hinweis_und_code_besetzt_einstieg(self):
        conn = fresh()
        p = plan(figuren=[{"id": 42}], vorbereitung=PREP[:1])
        self.assertEqual(episodes.plan_check(conn, p), [])  # kein Abbruchgrund …
        self.assertTrue(episodes.figure_hints(conn, p))      # … aber Korrekturrunde

        class Run:
            steps = []

            def step(self, text, *a, **k):
                self.steps.append(text)
        run = Run()
        episodes.settle_figures(conn, run, p)
        self.assertEqual(p["figuren"], [{"ref": "Iva"}])
        self.assertIn("Einstiegsfigur „Iva“ neu angelegt", " ".join(run.steps))

    def test_plan_fuer_pruefer_und_archivar_ohne_vorbereitung(self):
        p = plan(_thread_id=3)
        public = episodes._plan_public(p)
        self.assertNotIn("vorbereitung", public)
        self.assertNotIn("_thread_id", public)
        self.assertEqual(episodes._plan_text(p, "ende_abschluss", "ende_uebergabe"), "Iva kehrt in ihre Kabine zurück.")
        self.assertEqual(episodes._plan_text({"ende_uebergabe": None}, "ende_uebergabe"), "")


class RedeTests(unittest.TestCase):
    names = {"Iva": "Iva", "Sarn": "Sarn", "Lena": "Lena", "Andy": "Andy"}

    def segs(self, text):
        out, _, _ = episodes.attribute_speech(text, self.names)
        return [(s["sprecher"], s["text"]) for s in episodes.parse_segments(out)]

    def test_rede_im_erzaehlerabsatz_bekommt_figur(self):
        self.assertEqual(self.segs("[Erzähler] Sarn lächelt und sagt: „Du vergisst die zweite Lage.“ Iva antwortet "
                                   "kurz, etwas genervt: „Die Anzeige ist mein Freund.“ Sarn nickte still."),
                         [("Erzähler", "Sarn lächelt und sagt:"), ("Sarn", "Du vergisst die zweite Lage."),
                          ("Erzähler", "Iva antwortet kurz, etwas genervt:"), ("Iva", "Die Anzeige ist mein Freund."),
                          ("Erzähler", "Sarn nickte still.")])

    def test_begleitsatz_danach_und_fortsetzung(self):
        self.assertEqual(self.segs("[Erzähler] „Und wenn ihr es spürt,“ sagte Lena leise, „dann lest ihr den Raum.“"),
                         [("Lena", "Und wenn ihr es spürt,"), ("Erzähler", "sagte Lena leise,"),
                          ("Lena", "dann lest ihr den Raum.")])

    def test_unklare_rede_bleibt_beim_erzaehler(self):
        for text in ("[Erzähler] Auf dem Display stand: „Sektor C.“",
                     "[Erzähler] Sie gab sich selbst den Befehl: „Los.“",
                     "[Erzähler] Lena hob den Kopf. „Komm,“ sagte sie."):
            self.assertEqual(self.segs(text), [("Erzähler", text[len("[Erzähler] "):])])

    def test_andere_figur_danach_wird_nicht_verschluckt(self):
        segs = self.segs("[Erzähler] „Nach rechts,“ sagt Sarn über Funk. Seine Stimme klingt weich; sie antwortet: „Gut.“")
        self.assertEqual(segs[0], ("Sarn", "Nach rechts,"))
        self.assertEqual(segs[-1][0], "Erzähler")
        self.assertIn("„Gut.“", segs[-1][1])

    def test_saubere_absaetze_bleiben_unveraendert(self):
        text = "[Erzähler] Sie kam herein.\n\n[Lena] „Du bist spät.“\n\n[Erzähler] Andy sagte: [Andy] „Ich weiß.“"
        self.assertEqual(episodes.attribute_speech(text, self.names)[:2], (text, 0))

    def test_regie_vorlauf_gehoert_zur_rede(self):
        text = "<breath> Sarn sagt: [Sarn] <breath> [calm] „Du hast recht.“ Iva schweigt."
        self.assertEqual(regie.blasen_aus_text(text, None, "Erzähler"),
                         [{"sprecher": "Erzähler", "stil": None, "text": "<breath> Sarn sagt:"},
                          {"sprecher": "Sarn", "stil": None, "text": "<breath>"},
                          {"sprecher": "Sarn", "stil": "calm", "text": "Du hast recht."},
                          {"sprecher": "Erzähler", "stil": None, "text": "Iva schweigt."}])
        self.assertFalse(regie.umformuliert("Sarn sagt: [Sarn] Du hast recht.", "Sarn sagt: „Du hast recht.“"))


class FakeStory(BaseHTTPRequestHandler):
    """Verhält sich wie das kleine Modell aus Lauf #35."""
    users = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        system, user = body["messages"][0]["content"], body["messages"][-1]["content"]
        FakeStory.users.append((system[:40], user))
        if "Planer" in system:
            content = json.dumps(plan())
        elif "Kontinuitätsprüfer" in system:
            content = json.dumps({"probleme": []})
        elif "Archivar" in system:  # schreibt die Vorbereitung ab, wenn sie im Plan steht
            seen = "vorbereitung" in user
            content = json.dumps({"folgen_zusammenfassung": "Iva trifft Sarn.", "ende_uebergabe": "Ruhe.",
                                  "operationen": PREP if seen else [
                                      {"aktion": "anlegen", "tabelle": "characters", "felder": {"name": "Sarn"}}]})
        elif "Lektor" in system:
            content = user.split("\n\nKAPITEL:\n", 1)[1]
        else:
            content = ("[Erzähler] Iva ist 27 und unruhig. " + "Das Band dreht sich. " * 60
                       + "Sarn lächelt und sagt: „Du vergisst die zweite Lage.“ Iva antwortet kurz: „Mag sein.“")
        out = json.dumps({"choices": [{"message": {"content": content}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


class GeschichteEndeZuEndeTests(unittest.TestCase):
    def test_zwei_personen_bleiben_zwei_personen(self):
        from story_world import worlds
        server = HTTPServer(("127.0.0.1", 0), FakeStory)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        tmp = tempfile.TemporaryDirectory()
        env = {"STORY_WORLDS_DIR": tmp.name, "STORY_CONFIG": os.path.join(tmp.name, "c.json"),
               "STORY_LLM_BASE_URL": f"http://127.0.0.1:{server.server_address[1]}/v1", "STORY_LLM_MODEL": "klein"}
        old = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        try:
            slug = worlds.create_world("Zwei")
            with worlds.open_world(slug) as conn:
                eid = episodes.produce(conn, "Zwei Unbekannte verlieben sich.", words=600, form="geschichte")
                ep = episodes.get_episode(conn, eid, reveal=True)
                self.assertEqual([r[0] for r in conn.execute("SELECT name FROM characters ORDER BY id")], ["Iva", "Sarn"])
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM threads WHERE title = 'Zwei Linien'").fetchone()[0], 1)
                speakers = [s["sprecher"] for s in ep["segmente"]]
                self.assertIn("Sarn", speakers)
                self.assertIn("Iva", speakers)
                author = next(u for s, u in FakeStory.users if "SCHREIBE JETZT" in u)
                self.assertIn('"name": "Sarn"', author)
                self.assertIn("SCHLUSSBILD: Iva kehrt in ihre Kabine zurück.", author)
                self.assertNotIn("None", author.split("GESCHICHTE:", 1)[1].split("ZEITANGABE", 1)[0])
                checker = next(u for s, u in FakeStory.users if "Kontinuitätsprüfer" in s)
                self.assertIn("WUNSCH DES HÖRERS", checker)
                self.assertNotIn('"vorbereitung"', checker)
                self.assertEqual(len(ep["plan"]["figuren"]), 2)
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            server.shutdown()
            server.server_close()
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
