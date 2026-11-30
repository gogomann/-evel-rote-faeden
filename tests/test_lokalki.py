"""Lokale KI: „Nur lokal“, Erkennung lokaler Adressen, Modellkatalog, Anbieter-Einträge, Zusatzprogramme (ohne Netz)."""

import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

os.environ.setdefault("STORY_QUALITY", os.path.join(tempfile.mkdtemp(prefix="sw-qual-"), "q.sqlite3"))

from story_world import lokalki, programme, providers  # noqa: E402


class FakeLocal(BaseHTTPRequestHandler):
    calls = 0

    def log_message(self, *a):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        FakeLocal.calls += 1
        out = json.dumps({"choices": [{"message": {"content": '{"ok": true}'}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


class LokalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = {k: os.environ.get(k) for k in ("STORY_CONFIG", "STORY_LLM_BASE_URL")}
        os.environ["STORY_CONFIG"] = os.path.join(self.tmp.name, "c.json")
        os.environ.pop("STORY_LLM_BASE_URL", None)
        self.orig = (lokalki.STATE_DIR, lokalki.KATALOG, lokalki.MODELS)
        lokalki.STATE_DIR = Path(self.tmp.name) / "_update"
        lokalki.KATALOG = Path(self.tmp.name) / "modelle.json"
        lokalki.MODELS = Path(self.tmp.name) / "models"

    def tearDown(self):
        lokalki.STATE_DIR, lokalki.KATALOG, lokalki.MODELS = self.orig
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def test_lokale_adressen(self):
        local = ["http://127.0.0.1:1234/v1", "http://localhost:11434/v1", "http://192.168.1.21:1234/v1",
                 "http://10.0.0.5/v1", "http://nas.local:8080/v1"]
        remote = ["https://api.deepseek.com/v1", "https://openrouter.ai/api/v1", "http://8.8.8.8/v1"]
        for url in local:
            self.assertTrue(providers.is_local({"type": "openai", "base_url": url}), url)
        for url in remote:
            self.assertFalse(providers.is_local({"type": "openai", "base_url": url}), url)
        self.assertFalse(providers.is_local({"type": "chatgpt", "base_url": "http://127.0.0.1"}))
        self.assertTrue(providers.is_local({"lokal_rolle": "text", "base_url": "https://irgendwo.example"}))

    def test_nur_lokal_ohne_ausweichen_ins_internet(self):
        server = HTTPServer(("127.0.0.1", 0), FakeLocal)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            remote = providers.add_provider({"preset": "deepseek", "api_key": "geheim-123"})
            local = providers.add_provider({"preset": "custom", "base_url": f"http://127.0.0.1:{server.server_address[1]}/v1"})
            providers.set_chain("thema", [{"provider": remote, "model": "deepseek-v4-pro"}, {"provider": local, "model": "x"}])
            providers.set_only_local(True)
            text, used = providers.complete([{"role": "user", "content": "hi"}], "thema", max_tokens=20, timeout=10)
            self.assertIn("Eigenes Gateway", used)
            self.assertNotIn("DeepSeek", used)
            self.assertEqual(FakeLocal.calls, 1)
            providers.set_chain("autor", [{"provider": remote, "model": "deepseek-v4-pro"}])
            with self.assertRaises(providers.ProviderError) as ctx:
                providers.complete([{"role": "user", "content": "hi"}], "autor", max_tokens=20, timeout=10)
            self.assertIn("Nur lokal", str(ctx.exception))
            self.assertTrue(providers.public_settings()["nur_lokal"])
        finally:
            server.shutdown()
            server.server_close()

    def test_katalog_neuere_fassung_gilt(self):
        base = {"stand": "2026-11-01", "llama_cpp": {}, "modelle": [{"id": "a", "rolle": "funktion", "datei": "a.gguf"}]}
        lokalki.KATALOG.write_text(json.dumps(base), encoding="utf-8")
        self.assertEqual(lokalki.katalog()["stand"], "2026-11-01")
        lokalki.STATE_DIR.mkdir(parents=True)
        newer = dict(base, stand="2026-12-01", modelle=base["modelle"] + [{"id": "b", "rolle": "text", "datei": "b.gguf"}])
        (lokalki.STATE_DIR / "modelle.json").write_text(json.dumps(newer), encoding="utf-8")
        self.assertEqual([m["id"] for m in lokalki.katalog()["modelle"]], ["a", "b"])
        (lokalki.STATE_DIR / "modelle.json").write_text(json.dumps(dict(base, stand="2026-10-01")), encoding="utf-8")
        self.assertEqual(lokalki.katalog()["stand"], "2026-11-01")  # älter: mitgelieferter gilt

    def test_rollen_eintrag_und_beiseite(self):
        cat = {"stand": "1", "llama_cpp": {}, "modelle": [
            {"id": "f", "name": "Funk", "rolle": "funktion", "datei": "f.gguf", "groesse_gb": 1},
            {"id": "t", "name": "Text", "rolle": "text", "datei": "t.gguf", "groesse_gb": 2}]}
        lokalki.KATALOG.write_text(json.dumps(cat), encoding="utf-8")
        self.assertEqual(lokalki.rollen(), {"funktion": None, "text": None})
        lokalki.MODELS.mkdir(parents=True)
        (lokalki.MODELS / "f.gguf").write_bytes(b"x")
        (lokalki.MODELS / "t.gguf").write_bytes(b"y")
        self.assertEqual(lokalki.rollen(), {"funktion": "f", "text": "t"})
        ids = lokalki.eintragen()
        self.assertEqual(sorted(ids), ["p_lokal_funktion", "p_lokal_text"])
        done = lokalki.aufgaben_zuordnen()
        self.assertEqual(done["autor"], "Lokal · Textmodell")
        self.assertEqual(done["planer"], "Lokal · Funktionsmodell")
        self.assertEqual(providers.load()["tasks"]["autor"][0]["provider"], "p_lokal_text")
        lokalki.modell_beiseite("t")
        self.assertTrue((lokalki.MODELS / "_old" / "t.gguf").exists())  # nicht gelöscht
        self.assertIsNone(lokalki.rollen()["text"])

    def test_rollenwechsel_aendert_modelle_je_aufgabe(self):
        cat = {"stand": "1", "llama_cpp": {}, "modelle": [
            {"id": "f1", "name": "Funk Eins", "rolle": "funktion", "datei": "f1.gguf"},
            {"id": "f2", "name": "Funk Zwei", "rolle": "funktion", "datei": "f2.gguf"}]}
        lokalki.KATALOG.write_text(json.dumps(cat), encoding="utf-8")
        lokalki.MODELS.mkdir(parents=True)
        (lokalki.MODELS / "f1.gguf").write_bytes(b"x")
        (lokalki.MODELS / "f2.gguf").write_bytes(b"y")
        lokalki.eintragen()
        lokalki.aufgaben_zuordnen()
        self.assertEqual(providers.load()["tasks"]["planer"][0]["model"], "Funk Eins")
        lokalki.rolle_setzen("funktion", "f2")
        tasks = providers.load()["tasks"]
        self.assertEqual(tasks["planer"][0], {"provider": "p_lokal_funktion", "model": "Funk Zwei"})
        self.assertEqual(providers.resolve_chain("planer")[0][1], "Funk Zwei")

    def test_eigener_freier_port_und_anbieter_adresse(self):
        import socket
        busy = socket.socket()
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        taken = busy.getsockname()[1]
        orig = (dict(lokalki.PORTS), lokalki.PORT_RANGE)
        try:
            lokalki.PORTS["text"] = taken
            lokalki.PORT_RANGE = range(taken, taken + 20)
            chosen = lokalki._choose_port("text")
            self.assertNotEqual(chosen, taken)                      # belegter Port wird übersprungen
            self.assertEqual(lokalki.port("text"), chosen)          # gemerkt …
            cat = {"stand": "1", "llama_cpp": {}, "modelle": [{"id": "t", "name": "Text", "rolle": "text", "datei": "t.gguf"}]}
            lokalki.KATALOG.write_text(json.dumps(cat), encoding="utf-8")
            lokalki.MODELS.mkdir(parents=True)
            (lokalki.MODELS / "t.gguf").write_bytes(b"x")
            lokalki.eintragen()
            entry = next(p for p in providers.load()["providers"] if p.get("lokal_rolle") == "text")
            self.assertEqual(entry["base_url"], f"http://127.0.0.1:{chosen}/v1")  # … und unter KI-Anbieter eingetragen
            self.assertEqual(lokalki.status()["ports"]["text"], chosen)
        finally:
            busy.close()
            lokalki.PORTS.clear()
            lokalki.PORTS.update(orig[0])
            lokalki.PORT_RANGE = orig[1]

    def test_modell_per_hugging_face_adresse(self):
        self.assertEqual(lokalki.hf_repo("https://huggingface.co/a/b-GGUF/blob/main/x.gguf?download=1"), "a/b-GGUF")
        self.assertEqual(lokalki.hf_repo("hf.co/a/b"), "a/b")
        with self.assertRaises(lokalki.LokalError):
            lokalki.hf_repo("https://example.com")
        tree = [{"path": "m-Q8_0.gguf", "size": 8_100_000_000, "lfs": {"oid": "a" * 64}},
                {"path": "m-Q4_K_M.gguf", "size": 4_900_000_000, "lfs": {"oid": "b" * 64}},
                {"path": "m-Q3_K_S.gguf", "size": 3_100_000_000, "lfs": {"oid": "c" * 64}},
                {"path": "mmproj-m.gguf", "size": 900_000_000}, {"path": "README.md", "size": 10}]
        orig = lokalki._hf_json
        lokalki._hf_json = lambda path: tree if "/tree/" in path else {"tags": ["license:apache-2.0", "uncensored"]}
        lokalki.EIGENE = Path(self.tmp.name) / "eigen.json"
        try:
            d = lokalki.hf_dateien("https://huggingface.co/x/m-GGUF")
            self.assertEqual([f["datei"] for f in d["dateien"]], ["m-Q3_K_S.gguf", "m-Q4_K_M.gguf", "m-Q8_0.gguf"])
            self.assertEqual(d["vorschlag"], {"funktion": "m-Q3_K_S.gguf", "text": "m-Q4_K_M.gguf"})
            self.assertTrue(d["unzensiert"])
            self.assertEqual(d["lizenz"], "apache-2.0")
            m = lokalki.eigenes_modell("x/m-GGUF", "m-Q4_K_M.gguf", "text")
            self.assertEqual((m["sha256"], m["rolle"], m["unzensiert"]), ("b" * 64, "text", True))
            self.assertIn(m["id"], [x["id"] for x in lokalki.katalog()["modelle"]])  # steht jetzt im Katalog
            self.assertTrue(next(x for x in lokalki.katalog()["modelle"] if x["id"] == m["id"])["eigen"])
        finally:
            lokalki._hf_json = orig
            lokalki.EIGENE = lokalki.DIR / "modelle.eigen.json"

    def test_modellordner_neu_einlesen(self):
        cat = {"stand": "1", "llama_cpp": {}, "modelle": [{"id": "k", "name": "Kat", "rolle": "funktion", "datei": "kat.gguf"}]}
        lokalki.KATALOG.write_text(json.dumps(cat), encoding="utf-8")
        lokalki.EIGENE = Path(self.tmp.name) / "llm" / "modelle.eigen.json"
        lokalki.EIGENE.parent.mkdir(parents=True)
        hf = {"id": "eigen-weg", "name": "Weg", "rolle": "text", "repo": "x/weg-GGUF", "datei": "Weg-Q4.gguf",
              "groesse_gb": 4.4, "sha256": "a" * 64, "lizenz": "mit", "unzensiert": True}
        lokalki.EIGENE.write_text(json.dumps({"stand": "1", "modelle": [hf]}), encoding="utf-8")
        try:
            for rel, size in (("Klein-Q4_K_M.gguf", 1_500_000_000), ("sub/Gross-abliterated-Q5.gguf", 5_000_000_000),
                              ("x-mmproj.gguf", 10), ("_old/Alt.gguf", 10), (".versteckt/V.gguf", 10), ("Halb.gguf.teil", 10)):
                path = lokalki.MODELS / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                with open(path, "wb") as fh:
                    fh.truncate(size)
            r = lokalki.ordner_einlesen()
            neu = {m["datei"]: m for m in r["neu"]}
            self.assertEqual(sorted(neu), ["Klein-Q4_K_M.gguf", "sub/Gross-abliterated-Q5.gguf"])
            self.assertEqual(neu["Klein-Q4_K_M.gguf"]["rolle"], "funktion")       # bis 3,5 GB
            self.assertEqual(neu["sub/Gross-abliterated-Q5.gguf"]["rolle"], "text")
            self.assertTrue(neu["sub/Gross-abliterated-Q5.gguf"]["unzensiert"])
            self.assertEqual([m["id"] for m in r["entfernt"]], ["eigen-weg"])        # Datei fehlt → aus der Liste …
            ablage = json.loads((lokalki.EIGENE.parent / "_old" / "modelle.eigen.json").read_text(encoding="utf-8"))
            self.assertEqual([m["id"] for m in ablage["modelle"]], ["eigen-weg"])    # … aber nicht gelöscht
            ids = [m["id"] for m in lokalki.katalog()["modelle"]]
            self.assertNotIn("eigen-weg", ids)
            self.assertIn("k", ids)                                                  # mitgelieferter Katalog bleibt
            self.assertEqual(lokalki.ordner_einlesen(), {"neu": [], "wiederhergestellt": [], "entfernt": []})
            (lokalki.MODELS / "Weg-Q4.gguf").write_bytes(b"x")                       # Datei wieder da
            r = lokalki.ordner_einlesen()
            self.assertEqual([m["id"] for m in r["wiederhergestellt"]], ["eigen-weg"])
            back = next(m for m in lokalki.katalog()["modelle"] if m["id"] == "eigen-weg")
            self.assertEqual((back["repo"], back["sha256"], back["rolle"]), ("x/weg-GGUF", "a" * 64, "text"))
            self.assertTrue(back["vorhanden"] if "vorhanden" in back else lokalki.vorhanden(back))
        finally:
            lokalki.EIGENE = lokalki.DIR / "modelle.eigen.json"

    def test_zusatzprogramme_ohne_schluessel(self):
        providers.add_provider({"preset": "deepseek", "api_key": "sk-ganz-geheim-999"})
        data = programme.uebersicht()
        text = json.dumps(data, ensure_ascii=False)
        self.assertNotIn("sk-ganz-geheim-999", text)
        names = [p["name"] for p in data["programme"]]
        self.assertIn("ffmpeg", names)
        self.assertTrue(any("llama.cpp" in n for n in names))
        deep = next(p for p in data["programme"] if p["name"] == "DeepSeek")
        self.assertIn("API-Schlüssel hinterlegt", deep["zugang"])
        self.assertFalse(deep["lokal"])


if __name__ == "__main__":
    unittest.main()
