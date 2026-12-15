#!/usr/bin/env python3
"""G7- und G20-Gipfeltage: 1 an jedem Tag eines planmaessigen Gipfeltreffens
der Staats- und Regierungschefs, sonst 0, fuer jeden Kalendertag bis heute.
Quelle: Gipfellisten der G7 Research Group bzw. G20 Research Group,
Universitaet Toronto (oeffentlich, ohne Login; robots.txt sperrt nur
/web_archives/).
Nur planmaessige Praesenz- bzw. Jahresgipfel, deren Termin vorab oeffentlich
angekuendigt war (Zusatz 5): ausgeschlossen sind virtuelle Treffen,
Videokonferenzen, ausserordentliche Gipfel (z.B. Ukraine, Afghanistan,
COVID-19), Treffen am Rande anderer Gipfel, der Moskauer Nuklear-
Sicherheitsgipfel 1996, der ausgesetzte Gipfel Sotschi 2014 und der
abgesagte US-Gipfel 2020. Der G7-Ersatzgipfel Bruessel 4.-5.6.2014 (am
24.3.2014 angekuendigt) und der planmaessige G20-Gipfel Riad 2020 (virtuell,
Termin vorab fest) sind enthalten. Verschobene Gipfel (Elmau 2015, Camp
David 2012) zaehlen am tatsaechlichen, vorab angekuendigten Termin.
Keine Zeilen in der Zukunft."""
import datetime, gzip, html, io, json, os, re, urllib.request

ID = "g7_g20_gipfeltage"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
URL_G7 = "https://www.g7.utoronto.ca/summit/index.htm"
URL_G20 = "https://www.g20.utoronto.ca/summits/index.html"
MON = {m: i + 1 for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july",
       "august", "september", "october", "november", "december"])}
MRX = "(" + "|".join(m.capitalize() for m in MON) + ")"
# Formen: "June 15-17, 2026" | "June 20-22 1997" | "November 30-December 1, 2018" | "15-17 June 1995" | "December 13, 2024"
P1 = re.compile(MRX + r"\.? ?(\d{1,2})(?:\s*[-–]\s*(?:" + MRX + r"\s+)?(\d{1,2}))?,?\s+(\d{4})")
P2 = re.compile(r"(\d{1,2})(?:\s*[-–]\s*(\d{1,2}))?\s+" + MRX + r",?\s+(\d{4})")
AUSSCHLUSS = ["virtual", "videoconference", "extraordinary", "nuclear safety", "nato", "to discuss",
              "postponed", "respond to covid", "scheduled to be held"]


def text(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        t = r.read().decode("utf-8", "replace")
    t = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", t)
    t = re.sub(r"<[^>]+>", " ", t)
    t = html.unescape(t).replace("Ju.ne", "June")
    return re.sub(r"\s+", " ", t)


def termine(t):
    treffer = []
    for m in P1.finditer(t):
        m1, d1, m2, d2, y = m.groups()
        a = datetime.date(int(y), MON[m1.lower()], int(d1))
        b = datetime.date(int(y), MON[(m2 or m1).lower()], int(d2 or d1))
        treffer.append((m.start(), m.end(), a, b))
    for m in P2.finditer(t):
        d1, d2, m1, y = m.groups()
        a = datetime.date(int(y), MON[m1.lower()], int(d1))
        b = datetime.date(int(y), MON[m1.lower()], int(d2 or d1))
        if not any(s <= m.start() < e for s, e, _, _ in treffer):
            treffer.append((m.start(), m.end(), a, b))
    treffer.sort()
    out, prev = [], 0
    for s, e, a, b in treffer:
        label = t[prev:s]
        nach = t[e:e + 160]
        prev = e
        if b < a or (b - a).days > 4:
            raise SystemExit("unplausibler Zeitraum %s %s" % (a, b))
        out.append((label.strip(), nach, a, b))
    return out


def gipfeltage(url, fruehestes, minimum):
    heute = datetime.datetime.now(datetime.timezone.utc).date()
    t = text(url)
    tage, liste = set(), []
    for label, nach, a, b in termine(t):
        lab = label[-160:].lower()
        nachl = nach.lower()
        kurz = label.strip().lower()
        if kurz.startswith("(formerly") or kurz.startswith("(originally"):
            continue  # alter Termin eines verschobenen Gipfels
        if "changed on" in lab[-30:] or "last updated" in lab[-30:] or "[suspended]" in nachl[:30]:
            continue  # Aenderungsvermerk, Seitenstand, ausgesetzter Gipfel
        if any(w in lab[-120:] for w in AUSSCHLUSS) or any(w in nachl[:60] for w in ["held virtually due", "postponed"]) and "riyadh" not in lab[-40:]:
            continue
        if any(w in lab[-120:].split("summit")[-1] for w in ["virtual"]):
            continue
        if a < fruehestes:
            continue
        if a > heute:
            continue  # keine Zukunft
        liste.append((a.isoformat(), b.isoformat(), label[-60:].strip()))
        d = a
        while d <= b:
            tage.add(d)
            d += datetime.timedelta(days=1)
    if len(liste) < minimum:
        raise SystemExit("zu wenige Gipfel gefunden (%d) in %s" % (len(liste), url))
    return tage, liste


def schreibe(name, start, tage, heute):
    buf = io.StringIO()
    buf.write("datum,wert\n")
    d = start
    while d <= heute:
        buf.write("%s,%d\n" % (d.isoformat(), 1 if d in tage else 0))
        d += datetime.timedelta(days=1)
    pfad = os.path.join(OUT, name + ".csv.gz")
    with open(pfad + ".tmp", "wb") as f:
        with gzip.GzipFile(fileobj=f, mode="wb", mtime=0, filename="") as g:
            g.write(buf.getvalue().encode())
    os.replace(pfad + ".tmp", pfad)


def main():
    os.makedirs(OUT, exist_ok=True)
    heute = datetime.datetime.now(datetime.timezone.utc).date()
    g7, l7 = gipfeltage(URL_G7, datetime.date(1975, 1, 1), 50)
    g20, l20 = gipfeltage(URL_G20, datetime.date(2008, 1, 1), 20)
    schreibe("g7_gipfel", datetime.date(1975, 1, 1), g7, heute)
    schreibe("g20_gipfel", datetime.date(2008, 1, 1), g20, heute)
    pub = ("taeglich (Gipfeltermine werden Monate im Voraus von der jeweiligen Praesidentschaft angekuendigt; "
           "Liste der G7/G20 Research Group, Universitaet Toronto)")
    meta = {
        "g7_gipfel": {"einheit": "Indikator (0/1)",
                      "beschreibung": "1 an jedem Tag eines planmaessigen G7/G8-Gipfels der Staats- und Regierungschefs (ab Rambouillet 1975), sonst 0, je Kalendertag ab 1975-01-01 bis heute. Ohne virtuelle und ausserordentliche Treffen.",
                      "quelle_url": URL_G7, "verdichtung": "keine (Ereignistage)", "verfuegbar_nach_tagen": 0,
                      "revidiert": False, "publikation": pub, "gipfel": l7},
        "g20_gipfel": {"einheit": "Indikator (0/1)",
                       "beschreibung": "1 an jedem Tag eines planmaessigen G20-Gipfels der Staats- und Regierungschefs (ab Washington 2008), sonst 0, je Kalendertag ab 2008-01-01 bis heute. Ohne ausserordentliche Gipfel (2020 COVID-19, 2021 Afghanistan).",
                       "quelle_url": URL_G20, "verdichtung": "keine (Ereignistage)", "verfuegbar_nach_tagen": 0,
                       "revidiert": False, "publikation": pub, "gipfel": l20},
    }
    with open(os.path.join(OUT, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    print("G7 Gipfel", len(l7), "Tage", len(g7), "| G20 Gipfel", len(l20), "Tage", len(g20))


if __name__ == "__main__":
    main()
