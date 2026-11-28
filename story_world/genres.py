"""Genres: Vorlagen mit Regeln, die Planer, Autor, Lektor und Prüfer kennen.

Ein Genre legt sich über die Welt: Ein Krimi oder ein Grusel für Kinder spielt in derselben Sci-Fi-Welt, folgt aber
eigenen Konventionen. Vorlagen dürfen geändert und ergänzt werden (Welt → Genres).
"""

from __future__ import annotations

import sqlite3

AGE_RATINGS = ("alle", "ab 6", "ab 12", "ab 16", "ab 18")

PRESETS = [
    {"name": "Science-Fiction", "age_rating": "ab 12",
     "description": "Die Grundfarbe der Welt: Technik, fremde Völker, Aufbruch – hoffnungsvoll, an Star Trek angelehnt.",
     "rules": "Technik und Phänomene folgen ihren festgehaltenen Regeln; Staunen und Neugier tragen die Handlung; "
              "Konflikte werden eher durch Verständigung als durch Gewalt gelöst.",
     "tension": "Ruhiger Aufbau, eine Entdeckung oder Frage in der Mitte, versöhnlicher oder offener Ausklang.",
     "taboos": "Zynismus als Grundton; Technik, die ohne Regeln alles löst.",
     "tone": "Neugierig, warm, nachdenklich."},
    {"name": "Krimi", "age_rating": "ab 12",
     "description": "Ein Rätsel um eine Tat, das Schritt für Schritt aufgeklärt wird.",
     "rules": "Faire Hinweise: Alles, was zur Lösung nötig ist, kommt vorher vor. Ermittelnde Figur mit eigener Methode. "
              "Verdächtige mit nachvollziehbaren Motiven. Wissen braucht Quellen.",
     "tension": "Fall – Spuren – falsche Fährte – Wendung – Auflösung oder Cliffhanger zur nächsten Folge.",
     "taboos": "Lösung aus dem Nichts; Gewalt als Selbstzweck; Täter ohne Motiv.",
     "tone": "Aufmerksam, trocken, mit Raum für Atmosphäre."},
    {"name": "Horror", "age_rating": "ab 16",
     "description": "Unheimliches, das in die vertraute Welt einbricht.",
     "rules": "Das Unheimliche wirkt durch Andeutung stärker als durch Zeigen. Regeln des Bedrohlichen bleiben konsistent. "
              "Figuren handeln nachvollziehbar.",
     "tension": "Langsamer Aufbau, wachsendes Unbehagen, Höhepunkt, ein Rest Unsicherheit am Ende.",
     "taboos": "Splatter und ausgewalzte Grausamkeit; Gewalt gegen Kinder; Abwertung von Gruppen.",
     "tone": "Atmosphärisch, leise, beklemmend."},
    {"name": "Grusel für Kinder", "age_rating": "ab 6",
     "description": "Wohliger Grusel, der am Ende sicher auflöst – zum Einschlafen geeignet.",
     "rules": "Die Angst ist spielerisch und wird aufgelöst; das Unheimliche entpuppt sich als harmlos oder wird gemeinsam "
              "überwunden. Kinderfiguren handeln mutig und klug, Erwachsene sind verlässlich. Einfache Sprache, kurze Sätze.",
     "tension": "Neugier – leichtes Kribbeln – Mut – Auflösung – geborgenes Ende.",
     "taboos": "Tod, Verletzungen oder Gewalt im Detail; echte Bedrohung von Kindern oder Tieren; Albträume ohne Auflösung; "
               "Verlassenwerden; Erwachsene, die Kindern schaden.",
     "tone": "Behaglich, verschmitzt, beruhigend am Schluss."},
    {"name": "Grusel", "age_rating": "ab 16",
     "description": "Wohliger Schauer für Erwachsene: Das Unheimliche kriecht leise ins Vertraute – ohne Schockeffekte, "
                    "zum Mitgruseln und trotzdem Einschlafen.",
     "rules": "Das Unheimliche bleibt lange mehrdeutig: Erklärung oder echtes Phänomen? Atmosphäre, Geräusche, Licht und "
              "kleine Unstimmigkeiten tragen die Spannung. Erwachsene Figuren mit erwachsenen Ängsten (Verlust, Einsamkeit, "
              "Kontrolle, Vergangenheit). Phänomene folgen festen Regeln. Am Ende bleibt ein leiser Rest Unsicherheit, aber "
              "kein Albdruck – die Figuren und der Hörer kommen zur Ruhe.",
     "tension": "Vertrauter Alltag – erste Unstimmigkeit – wachsendes Unbehagen – Begegnung mit dem Unheimlichen – "
                "ruhiges Schlussbild mit leisem Nachhall.",
     "taboos": "Splatter, Folter und ausgewalzte Grausamkeit; Jump-Scares als Selbstzweck; Gewalt gegen Kinder; "
               "hoffnungsloses, verstörendes Ende; Abwertung von Gruppen.",
     "tone": "Atmosphärisch, leise, wohlig-unheimlich."},
    {"name": "Abenteuer", "age_rating": "alle",
     "description": "Aufbruch, Reise, Bewährung.",
     "rules": "Klares Ziel, Hindernisse auf dem Weg, Gefährten mit Stärken und Schwächen; Reisezeiten werden eingehalten.",
     "tension": "Aufbruch – Prüfungen – Tiefpunkt – Durchbruch – Heimkehr oder neuer Horizont.",
     "taboos": "Ziellosigkeit; Rettung ohne eigenes Zutun.",
     "tone": "Lebendig, mutig, mit Weite."},
    {"name": "Drama", "age_rating": "ab 12",
     "description": "Menschen (und andere Wesen) in Entscheidungen und Beziehungen.",
     "rules": "Innere Konflikte stehen im Mittelpunkt; keine reinen Bösewichte; Entscheidungen haben Folgen.",
     "tension": "Ausgangslage – Riss – Zuspitzung – Entscheidung – Nachklang.",
     "taboos": "Rührseligkeit ohne Grund; Konflikte, die sich von selbst lösen.",
     "tone": "Ernsthaft, nah, ehrlich."},
    {"name": "Komödie", "age_rating": "alle",
     "description": "Missverständnisse, Eigenheiten, Situationskomik.",
     "rules": "Humor entsteht aus Figuren und Situationen, nicht aus Spott über Gruppen; Running Gags dürfen wiederkehren.",
     "tension": "Kleines Problem – wachsendes Chaos – Höhepunkt – Auflösung mit Pointe.",
     "taboos": "Witze auf Kosten von Schwächeren; Zynismus.",
     "tone": "Leicht, verschmitzt, herzlich."},
    {"name": "Märchen", "age_rating": "alle",
     "description": "Zeitlose Erzählform mit Prüfungen, Wandlungen und klarer Moral – auch im All.",
     "rules": "Wiederholungen und Dreierstrukturen sind erlaubt; Gutes wird belohnt, Klugheit schlägt Stärke; "
              "Magie bzw. Phänomene folgen festen Regeln.",
     "tension": "Mangel – Aufbruch – drei Prüfungen – Wandlung – glückliches Ende.",
     "taboos": "Grausame Strafen im Detail; offenes, beunruhigendes Ende.",
     "tone": "Ruhig, bildhaft, ein wenig feierlich."},
    {"name": "Liebe", "age_rating": "ab 12",
     "description": "Treffen, flirten, kennenlernen, verlieben.",
     "rules": "Die Beziehung wächst aus freiwilliger Nähe, gemeinsamen Entscheidungen und erkennbarer gegenseitiger Achtung. "
              "Unterschiede in Herkunft, Körper, Kultur, Sprache oder Lebensplanung dürfen Konflikte schaffen, werden aber "
              "weder exotisiert noch als unüberwindbares Hindernis behandelt. Gefühle ersetzen keine Zustimmung: Nähe, Bindung "
              "und gemeinsame Zukunftsschritte werden offen ausgehandelt. Konflikte entstehen aus nachvollziehbaren Bedürfnissen, "
              "Verpflichtungen oder Ängsten und werden durch Zuhören, Handlung und gegebenenfalls ehrliche Trennung bearbeitet.",
     "tension": "Begegnung – Funke – Annäherung – Hindernis oder Zweifel – Entscheidung füreinander oder ehrlicher Abschied.",
     "taboos": "Künstlich zurückgehaltene Informationen und vermeidbare Missverständnisse als Hauptkonflikt; Besitzdenken "
               "oder Kontrolle als Liebesbeweis; Liebe, die eine Figur rettet, ohne dass sie selbst handelt.",
     "tone": "Herzlich, zugänglich, kompromissbereit."},
    {"name": "Erotik", "age_rating": "ab 18",
     "description": "Begehren, Anziehung und Intimität zwischen Erwachsenen – sinnlich, ehrlich und mit Gewicht für die Figuren "
                    "und ihre Beziehung.",
     "rules": "Alle Beteiligten sind eindeutig erwachsen. Nähe ist freiwillig; Zustimmung wird erkennbar gegeben und kann "
              "jederzeit zurückgenommen werden. Spannung entsteht aus Blicken, Berührungen, Gesprächen, Zögern und Vertrauen. "
              "Intime Szenen werden sinnlich angedeutet; die eigentliche Sexszene wird ausgeblendet oder per Schnitt "
              "übersprungen, nicht explizit ausgeschrieben. Körperliche Besonderheiten anderer Völker dürfen Teil der "
              "Anziehung sein, werden aber nicht exotisiert. Nähe hat Folgen für die Beziehung und die weitere Handlung.",
     "tension": "Begegnung – Anziehung – Annäherung und Zögern – Nähe (ausgeblendet) – Nachklang und Folgen.",
     "taboos": "Minderjährige oder kindlich wirkende Figuren; fehlende, erzwungene oder erschlichene Zustimmung; "
               "sexualisierte Gewalt; explizite, pornografische Beschreibungen von Sex und Geschlechtsteilen; "
               "Abwertung von Körpern oder Gruppen.",
     "tone": "Sinnlich, warm, erwachsen."},
]


def rules_text(conn: sqlite3.Connection, genre_id: int | None) -> str:
    if not genre_id:
        return ""
    row = conn.execute("SELECT * FROM genres WHERE id = ?", (genre_id,)).fetchone()
    if row is None:
        return ""
    parts = [f"GENRE: {row['name']} (Vorgabe Altersfreigabe: {row['age_rating'] or 'nicht festgelegt'})"]
    for key, label in (("description", "Kern"), ("rules", "Regeln"), ("tension", "Spannungsbogen"),
                       ("tone", "Ton"), ("taboos", "Tabus – möglichst vermeiden")):
        if row[key]:
            parts.append(f"- {label}: {row[key]}")
    return "\n".join(parts)


def resolve(conn: sqlite3.Connection, requested: int | None, thread_id: int | None) -> int | None:
    """Folge > Strang > Welt-Standard. Welt aus einer Vorlage mit „Genre fest“: immer das Genre der Vorlage."""
    from . import vorlage
    fixed = vorlage.fixed_genre(conn)
    if fixed:
        return fixed
    thread = conn.execute("SELECT genre_id FROM threads WHERE id = ?", (thread_id,)).fetchone() if thread_id else None
    for candidate in (requested, thread[0] if thread else None):
        if candidate and conn.execute("SELECT 1 FROM genres WHERE id = ?", (candidate,)).fetchone():
            return int(candidate)
    from . import service
    default = service.setting(conn, "standard_genre")
    if default and default.isdigit() and conn.execute("SELECT 1 FROM genres WHERE id = ?", (int(default),)).fetchone():
        return int(default)
    return None
