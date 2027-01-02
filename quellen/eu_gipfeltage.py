#!/usr/bin/env python3
"""Ordentliche Gipfel des Europaeischen Rats: 1 an jedem Sitzungstag, sonst 0,
fuer jeden Kalendertag ab 1975-01-01 bis heute.
Quelle: Terminliste der englischen Wikipedia (CC BY-SA), eine Anfrage an die API.
Gezaehlt werden nur ordentliche Sitzungen (Zusatz 5: Termin damals vorab
bekannt): Typ «Scheduled» (ab 2010) bzw. ohne Typvermerk «―» (bis 2009).
Ausgeschlossen: «Extraordinary», «Informal», Videokonferenzen, Euro-Gipfel,
Sozialgipfel. Keine Zeilen in der Zukunft.
Schutz vor Aenderungen der Wikipedia-Seite: weicht ein schon gespeicherter
Termin, der ueber 60 Tage zurueckliegt, ab, bricht das Skript ab."""
import datetime, gzip, io, json, os, re, urllib.request

ID = "eu_gipfeltage"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
SEITE = "https://en.wikipedia.org/wiki/List_of_European_Council_meetings"
API = ("https://en.wikipedia.org/w/api.php?action=parse&page=List_of_European_Council_meetings"
       "&prop=wikitext&format=json&formatversion=2&redirects=1")
START = datetime.date(1975, 1, 1)
MON = {m: i + 1 for i, m in enumerate(["January", "February", "March", "April", "May", "June", "July",
       "August", "September", "October", "November", "December"])}
MRX = "(" + "|".join(MON) + ")"
DATUM = re.compile(r"^(\d{1,2})(?:\s*" + MRX + r")?(?:\s*-\s*(\d{1,2}))?\s*" + MRX + r"(?:,.*)?$|^(\d{1,2})\s*" + MRX + r"(?:,.*)?$")


def zelle(z):
    z = z.strip().lstrip("!|").strip()
    z = re.sub(r"<span[^>]*></span>", "", z)
    if "|" in z and re.match(r"(?:rowspan|colspan|style|valign|background)", z):
        z = z.split("|", 1)[1]
    z = re.sub(r"'{2,}|\[\[|\]\]", "", z)
    z = re.sub("[\u2010-\u2015\u2212]", "-", z)
    return re.sub(r"\s+", " ", z).strip()


def sitzungen(t):
    t = re.sub(r"(?s)<ref[^>/]*/>|<ref.*?</ref>|<!--.*?-->", "", t)
    t = t[t.index("===1970s==="):]
    t = t[:re.search(r"\n==[^=]", t).start()]
    jahr, out = None, []
    for tab in re.findall(r"(?s)\{\|(.*?)\n\|\}", t):
        for zeile in re.split(r"\n\|-[^\n]*", tab)[1:]:
            z = [zelle(x) for x in zeile.split("\n") if x.strip()]
            if not z:
                continue
            for i, c in enumerate(z):
                if re.fullmatch(r"(19|20)\d\d", c):
                    jahr = int(c)
                m = DATUM.match(c)
                if not m:
                    continue
                if m.group(5):
                    d1 = d2 = int(m.group(5)); m1 = m2 = m.group(6)
                else:
                    d1, m2 = int(m.group(1)), m.group(4)
                    m1, d2 = m.group(2) or m2, int(m.group(3) or d1)
                a, b = datetime.date(jahr, MON[m1], d1), datetime.date(jahr, MON[m2], d2)
                if not 0 <= (b - a).days <= 5:
                    raise SystemExit("unplausibler Zeitraum %s %s" % (a, b))
                typ = z[i + 1] if i + 1 < len(z) else ""
                if not re.match(r"-$|Scheduled|Extraordinary|Informal|Euro [Ss]ummit|Tripartite", typ):
                    raise SystemExit("unbekannter Sitzungstyp am %s: %r" % (a, typ[:60]))
                if typ == "-" and a.year > 2009:
                    raise SystemExit("Sitzung ohne Typ nach 2009: %s" % a)
                out.append((a, b, typ))
                break
            else:
                raise SystemExit("Zeile ohne Datum: %r" % z[:4])
    return out


def main():
    os.makedirs(OUT, exist_ok=True)
    heute = datetime.datetime.now(datetime.timezone.utc).date()
    req = urllib.request.Request(API, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        alle = sitzungen(json.load(r)["parse"]["wikitext"])
    if [a for a, _, _ in alle] != sorted(a for a, _, _ in alle):
        print("Hinweis: Liste nicht streng nach Datum sortiert")
    gut = sorted({(a.isoformat(), b.isoformat()) for a, b, t in alle
                  if (t == "-" or t.startswith("Scheduled")) and "video" not in t.lower()
                  and a <= heute})
    if len(gut) < 170:
        raise SystemExit("zu wenige Sitzungen (%d)" % len(gut))
    if (heute - datetime.date.fromisoformat(gut[-1][0])).days > 150:
        raise SystemExit("Liste nicht nachgefuehrt, letzte Sitzung %s" % gut[-1][0])
    mp = os.path.join(OUT, "meta.json")
    if os.path.exists(mp):
        alt = json.load(open(mp, encoding="utf-8"))["ordentliche_gipfel"]["sitzungen"]
        grenze = (heute - datetime.timedelta(days=60)).isoformat()
        x = {tuple(s) for s in alt if s[0] < grenze}
        y = {s for s in gut if s[0] < grenze}
        bekannt = max(s[0] for s in map(tuple, alt))
        if x - y or {s for s in y - x if s[0] < bekannt}:
            raise SystemExit("alte Termine auf der Quellenseite geaendert: %s" % sorted(x ^ y)[:5])
    tage = set()
    for a, b in gut:
        d = datetime.date.fromisoformat(a)
        while d <= min(heute, datetime.date.fromisoformat(b)):
            tage.add(d)
            d += datetime.timedelta(days=1)
    buf = io.StringIO()
    buf.write("datum,wert\n")
    d = START
    while d <= heute:
        buf.write("%s,%d\n" % (d.isoformat(), d in tage))
        d += datetime.timedelta(days=1)
    pfad = os.path.join(OUT, "ordentliche_gipfel.csv.gz")
    with open(pfad + ".tmp", "wb") as f:
        with gzip.GzipFile(fileobj=f, mode="wb", mtime=0, filename="") as g:
            g.write(buf.getvalue().encode())
    os.replace(pfad + ".tmp", pfad)
    meta = {"ordentliche_gipfel": {
        "einheit": "Indikator (0/1)",
        "beschreibung": "1 an jedem Tag einer ordentlichen Sitzung des Europaeischen Rats (EU-Gipfel), sonst 0, je Kalendertag ab 1975-01-01. Ohne ausserordentliche und informelle Treffen, Videokonferenzen und Euro-Gipfel. Bis 2009 zaehlen Sitzungen ohne Typvermerk in der Quelle.",
        "quelle_url": SEITE, "lizenz": "CC BY-SA 4.0, Wikipedia-Autoren", "verdichtung": "keine (Ereignistage)",
        "verfuegbar_nach_tagen": 0, "revidiert": False,
        "publikation": "taeglich (Termine ordentlicher Sitzungen stehen vorab fest: laut Quellenseite wurden sie 2011 bis 2020 mindestens ein Jahr voraus angesetzt, spaeter vor Semesterbeginn; seit dem Pariser Gipfel vom Dezember 1974 drei Treffen je Jahr beschlossen. Der Ankuendigungstag je Termin vor 2011 ist nicht einzeln belegt.)",
        "sitzungen": [list(s) for s in gut]}}
    with open(mp + ".tmp", "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    os.replace(mp + ".tmp", mp)
    print("Sitzungen gesamt", len(alle), "ordentlich", len(gut), "Ereignistage", len(tage), "letzte", gut[-1])


if __name__ == "__main__":
    main()
