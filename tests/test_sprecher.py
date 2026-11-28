"""Sprecher-Tags mitten im Absatz werden zu eigenen Sprechblasen."""

import os
import tempfile
import unittest

os.environ.setdefault("STORY_QUALITY", os.path.join(tempfile.mkdtemp(prefix="sw-qual-"), "q.sqlite3"))

from story_world import episodes  # noqa: E402


def segs(text):
    return [(s["sprecher"], s["text"]) for s in episodes.parse_segments(text)]


class SprecherTests(unittest.TestCase):
    def test_sauberes_format_bleibt(self):
        text = "[Erzähler] Sie kam herein.\n\n[Lena] Du bist spät.\n\n[Andy] „Ich weiß.“"
        self.assertEqual(segs(text), [("Erzähler", "Sie kam herein."), ("Lena", "Du bist spät."),
                                      ("Andy", "„Ich weiß.“")])

    def test_sprecher_mitten_im_erzaehlerabsatz(self):
        text = ('[Erzähler] Neben ihm steht Lena. [Lena] „Trennt eure Quellen.“ Andy nickte; Lena sah ihn an.')
        self.assertEqual(segs(text), [("Erzähler", "Neben ihm steht Lena."), ("Lena", "Trennt eure Quellen."),
                                      ("Erzähler", "Andy nickte; Lena sah ihn an.")])

    def test_zwei_sprecher_hintereinander_mit_ascii_schluss(self):
        text = '[Erzähler] Er sah Lena an: [Andy] „Was sagt er mir?" [Lena] „Wie gut alles passt."'
        self.assertEqual(segs(text), [("Erzähler", "Er sah Lena an:"), ("Andy", "Was sagt er mir?"),
                                      ("Lena", "Wie gut alles passt.")])

    def test_figurenzeile_mit_erzaehltext_danach(self):
        text = '[Lena] „Und wenn ihr es spürt,“ sagte sie leise, „dann lest ihr den Raum.“ Andy nickte.'
        self.assertEqual(segs(text), [("Lena", "Und wenn ihr es spürt,"), ("Erzähler", "sagte sie leise,"),
                                      ("Lena", "dann lest ihr den Raum."), ("Erzähler", "Andy nickte.")])

    def test_klammern_ohne_rede_bleiben_text(self):
        text = "[Erzähler] Auf dem Schild stand [Sektor 7] und darunter [warm] in kleiner Schrift."
        self.assertEqual(segs(text), [("Erzähler", "Auf dem Schild stand [Sektor 7] und darunter [warm] in kleiner Schrift.")])

    def test_normalize_schreibt_eigene_absaetze(self):
        out = episodes.normalize('[Erzähler] Kalen trat näher. [Kalen] „Dreimal um sich selbst.“')
        self.assertEqual(out, "[Erzähler] Kalen trat näher.\n\n[Kalen] Dreimal um sich selbst.")


if __name__ == "__main__":
    unittest.main()
