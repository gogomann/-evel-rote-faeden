"""KI-Aufrufe vollständig nachvollziehbar: gesendete Parameter, Überlegung (Reasoning), Teilantwort bei Abbruch, Zeiten."""

import json
import os
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class FakeDenker(BaseHTTPRequestHandler):
    """Streamt erst Überlegung, dann Antwort – oder bricht nach einem Stück Antwort mit Fehler ab."""
    abbruch = False

    def log_message(self, *a):
        pass

    def _send(self, payload):
        self.wfile.write(f"data: {json.dumps(payload)}\n\n".encode())
        self.wfile.flush()

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        time.sleep(0.2)
        if FakeDenker.abbruch:
            self._send({"choices": [{"delta": {"content": '{"titel": "Halb'}}]})
            self._send({"error": {"message": "request exceeds the available context size (8192 tokens)"}})
            return
        for piece in ("Ich überlege. ", "Fertig überlegt."):
            self._send({"choices": [{"delta": {"reasoning_content": piece}}]})
        self._send({"choices": [{"delta": {"content": '{"ok": true}'}}]})
        self._send({"choices": [{"delta": {}, "finish_reason": "stop"}]})
        self.wfile.write(b"data: [DONE]\n\n")


class AufrufTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = {k: os.environ.get(k) for k in ("STORY_WORLDS_DIR", "STORY_CONFIG")}
        os.environ.update({"STORY_WORLDS_DIR": self.tmp.name, "STORY_CONFIG": os.path.join(self.tmp.name, "c.json")})
        self.server = HTTPServer(("127.0.0.1", 0), FakeDenker)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.provider = {"id": "fake", "name": "Fake", "type": "openai", "api_key": "",
                         "base_url": f"http://127.0.0.1:{self.server.server_address[1]}/v1"}

    def tearDown(self):
        self.server.shutdown()
        for k, v in self.old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def _call(self, abbruch: bool):
        from story_world import providers, runs, worlds
        FakeDenker.abbruch = abbruch
        slug = worlds.create_world("Aufrufe", seed=False)
        with worlds.open_world(slug) as conn:
            run = runs.Run(conn, "Test", "Mitschnitt", "thema", "Auftrag")
            try:
                providers.complete([{"role": "system", "content": "Regeln"}, {"role": "user", "content": "Aufgabe"}],
                                   task="thema", chain=[(self.provider, "denker")], on_chunk=lambda piece: None,
                                   record=run.recorder("Thema", "thema"))
            except providers.ProviderError:
                pass
            run.finish("fertig")
            return runs.get_call(conn, run.last_call_id)

    def test_ueberlegung_parameter_und_zeiten(self):
        call = self._call(abbruch=False)
        self.assertEqual(call["response"], '{"ok": true}')
        self.assertEqual(call["denken"], "Ich überlege. Fertig überlegt.")
        p = call["parameter"]
        self.assertTrue(p["adresse"].endswith("/v1/chat/completions"))
        self.assertEqual((p["model"], p["response_format"]), ("denker", {"type": "json_object"}))
        self.assertEqual(p["ende"], "stop")
        z = p["zeiten"]
        self.assertGreaterEqual(z["erstes_zeichen_s"], 0.1)  # Prompt einlesen
        self.assertGreaterEqual(z["gesamt_s"], z["erster_antworttext_s"])

    def test_teilantwort_bei_abbruch(self):
        call = self._call(abbruch=True)
        self.assertEqual(call["ok"], 0)
        self.assertEqual(call["response"], '{"titel": "Halb')  # was bis zum Abbruch zurückkam
        self.assertIn("context size", call["error"])


if __name__ == "__main__":
    unittest.main()
