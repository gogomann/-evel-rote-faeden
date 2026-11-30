"""Reparatur-Ablauf bei kaputtem JSON: Code-Reparatur → Korrekturrunde → nächste Wahl der Modellkette."""

import json
import os
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("STORY_QUALITY", os.path.join(tempfile.mkdtemp(prefix="sw-qual-"), "q.sqlite3"))

from story_world import episodes, llm, providers  # noqa: E402

A = ({"id": "a", "name": "Lokal"}, "klein")
B = ({"id": "b", "name": "Cloud"}, "gross")


class FakeRun:
    """Minimaler Lauf: sammelt Schritte und Entscheidungen."""

    def __init__(self):
        self.steps, self.events, self.chains, self.models = [], [], {}, {}
        self.model_used = None

    def step(self, text, progress=None, level="info"):
        self.steps.append((level, text))

    def reset_text(self):
        pass

    def chunk(self, text):
        pass

    def recorder(self, *a):
        return None

    def set_response(self, *a):
        pass

    def set_range(self, *a):
        pass

    def decide(self, phase, art, titel, **kw):
        self.events.append((art, titel, kw.get("ausgang")))


def fake_complete(answers):
    """providers.complete-Ersatz: liefert je Modell die nächste Antwort aus answers[modell]."""
    calls = []

    def run(messages, task="standard", chain=None, **kw):
        entry = (chain or [A, B])[0]
        label = llm.chain_label(entry)
        calls.append((label, messages))
        queue = answers[label]
        if not queue:
            raise providers.ProviderError("keine Antwort mehr")
        return queue.pop(0), label
    return run, calls


class ExtractTests(unittest.TestCase):
    def test_gueltig_ohne_hinweis(self):
        notes = []
        self.assertEqual(llm._extract_json('{"a": 1}', notes), {"a": 1})
        self.assertEqual(notes, [])

    def test_text_nach_dem_objekt(self):  # „Extra data“ (LM Studio)
        notes = []
        data = llm._extract_json('{"a": 1, "b": [1, 2]}\n\n}\nNoch ein Satz.', notes)
        self.assertEqual(data, {"a": 1, "b": [1, 2]})
        self.assertIn("Text nach dem JSON-Objekt ignoriert", notes)

    def test_anfuehrungszeichen_im_text(self):  # „Expecting ',' delimiter“
        notes = []
        data = llm._extract_json('{"zusammenfassung": "Sie sagte "Hallo" und ging.", "operationen": []}', notes)
        self.assertEqual(data["zusammenfassung"], 'Sie sagte "Hallo" und ging.')
        self.assertEqual(data["operationen"], [])
        self.assertIn("Anführungszeichen im Text maskiert", notes)

    def test_fehlendes_und_ueberzaehliges_komma(self):
        notes = []
        data = llm._extract_json('{"a": "x" "b": [1, 2,], "c": {"d": 1,}}', notes)
        self.assertEqual(data, {"a": "x", "b": [1, 2], "c": {"d": 1}})
        self.assertIn("fehlendes Komma ergänzt", notes)
        self.assertIn("überzähliges Komma entfernt", notes)

    def test_ueberzaehlige_klammer(self):  # echter Fall aus LM Studio: „}}}“ mitten in der Operationsliste
        notes = []
        data = llm._extract_json('{"operationen": [{"a": {"b": 1}}}, {"a": 2}], "rueckfragen": [],}', notes)
        self.assertEqual(data, {"operationen": [{"a": {"b": 1}}, {"a": 2}], "rueckfragen": []})
        self.assertIn("überzählige Klammer entfernt", notes)

    def test_zeilenumbruch_im_text(self):
        notes = []
        self.assertEqual(llm._extract_json('{"t": "Zeile 1\nZeile 2"}', notes), {"t": "Zeile 1\nZeile 2"})
        self.assertIn("Zeilenumbrüche in Texten zugelassen", notes)

    def test_nicht_reparierbar(self):
        with self.assertRaises(llm.LLMError):
            llm._extract_json('{"a": [1, 2')

    def test_fehlende_klammer_am_ende(self):  # echter Fall (Thema, LM Studio): letzte „}“ fehlt
        notes = []
        data = llm._extract_json('{"strang": {"neu": "X"}, "beteiligte": {"characters": [8]}, "entree": ["Satz."]', notes)
        self.assertEqual(data, {"strang": {"neu": "X"}, "beteiligte": {"characters": [8]}, "entree": ["Satz."]})
        self.assertIn("fehlende Klammer am Ende ergänzt", notes)

    def test_endet_mitten_im_text_nicht_reparierbar(self):
        with self.assertRaises(llm.LLMError):
            llm._extract_json('{"a": {"b": 1}, "c": "abgeschnit')


class PlanReparaturTests(unittest.TestCase):
    def test_neuer_strang_ohne_felder(self):  # echter Fall (Planer): Strang per ref angelegt, aber ohne „felder“
        plan = {"titel": "Die Woche der Stille", "strang": {"id": None, "ref": "mareas_strang"}, "welt_start": 31105.2,
                "genre_id": 11, "vorbereitung": [{"aktion": "anlegen", "tabelle": "threads", "ref": "mareas_strang"}]}
        episodes._repair_plan(plan)
        self.assertEqual(plan["vorbereitung"][0]["felder"], {"title": "Die Woche der Stille", "status": "aktiv",
                                                             "world_time_cursor": 31105.2, "genre_id": 11, "level": "mikro"})

    def test_vorhandene_felder_bleiben(self):
        plan = {"titel": "T", "strang": {"ref": "s"}, "welt_start": 5,
                "vorbereitung": [{"aktion": "anlegen", "tabelle": "threads", "ref": "s",
                                  "felder": {"title": "Eigener Titel", "massstab": "familie"}}]}
        episodes._repair_plan(plan)
        felder = plan["vorbereitung"][0]["felder"]
        self.assertEqual((felder["title"], felder["world_time_cursor"]), ("Eigener Titel", 5))
        self.assertNotIn("level", felder)  # mit Maßstab leitet der Code die Ebene ab

    def test_meldung_nennt_pflichtfelder(self):
        from story_world import service
        errors = service.validate_payload({"operationen": [{"aktion": "anlegen", "tabelle": "threads", "ref": "x"}]})
        self.assertEqual(errors, ['Operation 1 (anlegen threads „x“): "felder" fehlt – Pflichtfelder: title, level, '
                                  'world_time_cursor.'])


class CompleteTests(unittest.TestCase):
    def _complete(self, answers, chain=None):
        fake, calls = fake_complete(answers)
        run = FakeRun()
        with mock.patch.object(providers, "complete", fake), \
                mock.patch.object(providers, "resolve_chain", lambda task, cfg=None: [A, B]):
            try:
                result = llm.complete([{"role": "user", "content": "x"}], "weltenbau", run, chain=chain)
            except llm.LLMError as exc:
                result = exc
        return result, calls, run

    def test_korrekturrunde_beim_selben_modell(self):
        result, calls, run = self._complete({"Lokal · klein": ['{"a": [1', '{"a": 2}'], "Cloud · gross": []})
        self.assertEqual(result, ({"a": 2}, "Lokal · klein"))
        self.assertEqual([c[0] for c in calls], ["Lokal · klein", "Lokal · klein"])
        self.assertIn("kein gültiges JSON", calls[1][1][-1]["content"])
        self.assertTrue(any("Korrekturrunde" in t for _, t in run.steps))

    def test_naechste_wahl_springt_ein(self):
        result, calls, run = self._complete({"Lokal · klein": ['{"a": [1', 'kaputt'], "Cloud · gross": ['{"b": 3}']})
        self.assertEqual(result, ({"b": 3}, "Cloud · gross"))
        self.assertEqual([c[0] for c in calls], ["Lokal · klein", "Lokal · klein", "Cloud · gross"])
        self.assertEqual(len(calls[2][1]), 1)  # Ausweichmodell bekommt den ursprünglichen Auftrag
        self.assertTrue(any("Ausweichen auf nächste Wahl: Cloud · gross" in t for _, t in run.steps))

    def test_alles_scheitert(self):
        result, calls, run = self._complete({"Lokal · klein": ['{"a": [1', 'x'], "Cloud · gross": ['y']})
        self.assertIsInstance(result, llm.LLMError)
        self.assertIn("Modelle je Aufgabe", str(result))
        self.assertEqual(run.steps[-1][0], "fehler")

    def test_fester_modell_nur_korrektur(self):  # Prüfstand: nur ein Modell, kein Ausweichen
        result, calls, _ = self._complete({"Lokal · klein": ['{"a": [1', 'x'], "Cloud · gross": ['{"b": 3}']},
                                          chain=[A])
        self.assertIsInstance(result, llm.LLMError)
        self.assertEqual([c[0] for c in calls], ["Lokal · klein", "Lokal · klein"])

    def test_code_reparatur_ohne_neue_anfrage(self):
        result, calls, run = self._complete({"Lokal · klein": ['{"a": 1}\n{"b": 2}'], "Cloud · gross": []})
        self.assertEqual(result, ({"a": 1}, "Lokal · klein"))
        self.assertEqual(len(calls), 1)
        self.assertTrue(any("JSON automatisch repariert" in t for _, t in run.steps))


class AskJsonTests(unittest.TestCase):
    def test_ausweichen_nach_gescheiterter_korrektur(self):
        fake, calls = fake_complete({"Lokal · klein": ['{"titel": ', '{"falsch": 1}'],
                                     "Cloud · gross": ['{"titel": "Gut"}']})
        run = FakeRun()

        def validate(d):
            return [] if isinstance(d, dict) and d.get("titel") else ["titel fehlt"]

        with mock.patch.object(providers, "complete", fake), \
                mock.patch.object(providers, "resolve_chain", lambda task, cfg=None: [A, B]):
            data = episodes._ask_json(run, [{"role": "user", "content": "x"}], "planer", 0, 10, 100, "Planer",
                                      validate)
        self.assertEqual(data, {"titel": "Gut"})
        self.assertEqual([c[0] for c in calls], ["Lokal · klein", "Lokal · klein", "Cloud · gross"])
        self.assertTrue(any("Ausweichen auf nächste Wahl" in t for _, t in run.steps))


if __name__ == "__main__":
    unittest.main()
