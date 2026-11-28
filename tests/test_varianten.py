"""Weltenbau-Varianten: ein Impuls → mehrere deutlich verschiedene Vorschläge, du wählst einen, die übrigen gelten als
verworfen (simulierte KI, ohne Netz)."""

import json
import os
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

os.environ.setdefault("STORY_QUALITY", os.path.join(tempfile.mkdtemp(prefix="sw-qual-"), "q.sqlite3"))


class FakeVariants(BaseHTTPRequestHandler):
    prompts = []

    def log_message(self, *a):
        pass

    def _send(self, content: str, stream: bool):
        if stream:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.wfile.write(f"data: {json.dumps({'choices': [{'delta': {'content': content}}]})}\n\ndata: [DONE]\n\n".encode())
            return
        out = json.dumps({"model": "fake", "choices": [{"message": {"content": content}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def do_GET(self):
        out = json.dumps({"data": [{"id": "fake"}]}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        last = body["messages"][-1]["content"]
        FakeVariants.prompts.append(last)
        nr = "2" if "VARIANTE 2 VON" in last else "1"
        name = {"1": "Volk der Gezeitensänger", "2": "Volk der Glasweber"}[nr]
        payload = {"zusammenfassung": f"{name}.", "rueckfragen": [],
                   "operationen": [{"aktion": "anlegen", "tabelle": "peoples", "felder": {"name": name}}]}
        self._send(json.dumps(payload), bool(body.get("stream")))


class VariantenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.fake = HTTPServer(("127.0.0.1", 0), FakeVariants)
        threading.Thread(target=cls.fake.serve_forever, daemon=True).start()
        cls.env = {"STORY_WORLDS_DIR": cls.tmp.name, "STORY_CONFIG": os.path.join(cls.tmp.name, "config.json"),
                   "STORY_LLM_BASE_URL": f"http://127.0.0.1:{cls.fake.server_address[1]}/v1", "STORY_LLM_MODEL": "fake"}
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
        cls.fake.shutdown()
        cls.fake.server_close()
        cls.tmp.cleanup()
        for k, v in cls.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def call(self, method, path, body=None):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", method=method,
                                     headers={"X-Story-World": "1", "Content-Type": "application/json"},
                                     data=json.dumps(body).encode() if body is not None else None)
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def _wait(self, job_id):
        for _ in range(200):
            job = next(j for j in self.call("GET", "/api/jobs")[1]["jobs"] if j["id"] == job_id)
            if job["status"] != "laeuft":
                return job
            time.sleep(0.05)
        self.fail("Job läuft zu lange")

    def test_zwei_varianten_waehlen(self):
        slug = self.call("POST", "/api/worlds", {"name": "Varianten", "startbestand": False})[1]["slug"]
        w = lambda p: f"/api/w/{slug}{p}"
        self.assertEqual(self.call("POST", w("/settings"), {"weltenbau_varianten": 9})[0], 400)
        self.assertEqual(self.call("POST", w("/settings"), {"weltenbau_varianten": 2, "auto_uebernehmen": True})[0], 200)
        code, data = self.call("POST", w("/impulses"), {"title": "Neues Volk", "content": "Ein Volk am Meer.",
                                                        "kind": "volk", "ki_sofort": True})
        self.assertEqual(code, 200, data)
        job = self._wait(data["job"]["id"])
        self.assertEqual(job["status"], "fertig", job)
        self.assertIn("2 Varianten", job["meldung"])
        self.assertIn("Schon entworfen", FakeVariants.prompts[-1])          # zweite Variante kennt die erste
        self.assertIn("Gezeitensänger", FakeVariants.prompts[-1])
        props = sorted(self.call("GET", w("/proposals"))[1]["vorschlaege"], key=lambda p: p["id"])
        self.assertEqual([p["status"] for p in props], ["offen", "offen"])  # trotz „automatisch übernehmen“
        self.assertTrue(props[0]["summary"].startswith("Variante 1/2"))
        self.assertTrue(props[1]["summary"].startswith("Variante 2/2"))
        self.assertEqual(self.call("GET", w("/rows/peoples"))[1]["rows"], [])
        code, rep = self.call("POST", w(f"/proposals/{props[1]['id']}/uebernehmen"), {})
        self.assertEqual((code, rep["varianten_verworfen"]), (200, [props[0]["id"]]))
        props = {p["id"]: p["status"] for p in self.call("GET", w("/proposals"))[1]["vorschlaege"]}
        self.assertEqual(sorted(props.values()), ["uebernommen", "verworfen"])
        self.assertEqual([r["name"] for r in self.call("GET", w("/rows/peoples"))[1]["rows"]], ["Volk der Glasweber"])
        imp = self.call("GET", w("/impulses"))[1]["impulse"][0]
        self.assertEqual(imp["status"], "eingearbeitet")


if __name__ == "__main__":
    unittest.main()
