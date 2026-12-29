#!/usr/bin/env python3
"""Flugunfaelle je Tag aus Wikidata (CC0, oeffentlicher SPARQL-Endpunkt, ohne Schluessel).

Elemente mit P31/P279* = Q744913 (aviation accident), Datum P585 mit Tagesgenauigkeit,
Todesopfer P1120. Reihen: anzahl_alle (alle Flugunfaelle je Tag) und anzahl_ab_50_tote
(Unfaelle mit mindestens 50 Todesopfern). Tageszaehlung, 0 an Tagen ohne Eintrag,
vom ersten Tag bis gestern (UTC). Nichts geschaetzt.
"""
import datetime, gzip, io, json, os, tempfile, time, urllib.error, urllib.parse, urllib.request

ID = "wikidata_flugunfaelle"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
URL = "https://query.wikidata.org/sparql"
Q = """SELECT ?item ?t ?prec ?deaths WHERE {
  ?item wdt:P31/wdt:P279* wd:Q744913 .
  ?item p:P585/psv:P585 ?v . ?v wikibase:timeValue ?t ; wikibase:timePrecision ?prec .
  OPTIONAL { ?item wdt:P1120 ?deaths }
}"""
START = datetime.date(1920, 1, 1)


def abstand_halten():
    """Der Endpunkt laesst bei Stoerung nur 1 Anfrage je Minute zu; zwei Skripte fragen ihn im selben Lauf ab.
    Darum mindestens 65 s Abstand zur letzten Anfrage (gemeinsame Zeitmarke im Temp-Ordner)."""
    marke = os.path.join(tempfile.gettempdir(), "pruefstand_wdqs_letzte_anfrage")
    try:
        rest = 65 - (time.time() - os.path.getmtime(marke))
    except OSError:
        rest = 0
    if 0 < rest <= 65:
        time.sleep(rest)
    with open(marke, "w"):
        pass


def fetch():
    abstand_halten()
    u = URL + "?format=json&query=" + urllib.parse.quote(Q)
    for i in range(3):
        try:
            req = urllib.request.Request(u, headers={"User-Agent": UA, "Accept": "application/sparql-results+json"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)["results"]["bindings"]
        except urllib.error.HTTPError as e:
            if e.code in (403, 429) or i == 2:
                raise  # Sperre = Befund, nicht umgehen
            time.sleep(5 * (i + 1))
        except Exception:
            if i == 2:
                raise
            time.sleep(5 * (i + 1))


def write(path, rows):
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        gz.write(b"datum,wert\n")
        for d, v in rows:
            gz.write(("%s,%d\n" % (d.isoformat(), v)).encode())
    with open(path, "wb") as f:
        f.write(buf.getvalue())


def main():
    b = fetch()
    if len(b) < 1000:
        raise SystemExit("zu wenige Treffer: %d" % len(b))
    items = {}
    for x in b:
        if int(x["prec"]["value"]) < 11:
            continue
        t = x["t"]["value"]
        if t.startswith("-"):
            continue
        try:
            d = datetime.date.fromisoformat(t[:10])
        except ValueError:
            continue
        it = items.setdefault(x["item"]["value"], {"d": d, "tote": None})
        if d < it["d"]:
            it["d"] = d
        dv = x.get("deaths", {})
        if dv.get("type") == "literal":
            try:
                n = float(dv["value"])
                it["tote"] = n if it["tote"] is None else max(it["tote"], n)
            except ValueError:
                pass
    ende = datetime.datetime.now(datetime.timezone.utc).date() - datetime.timedelta(days=1)
    alle, gross = {}, {}
    for it in items.values():
        d = it["d"]
        if d < START or d > ende:
            continue
        alle[d] = alle.get(d, 0) + 1
        if it["tote"] is not None and it["tote"] >= 50:
            gross[d] = gross.get(d, 0) + 1
    os.makedirs(OUT, exist_ok=True)
    for name, cnt in (("anzahl_alle", alle), ("anzahl_ab_50_tote", gross)):
        erste = min(cnt)
        rows, d = [], erste
        while d <= ende:
            rows.append((d, cnt.get(d, 0)))
            d += datetime.timedelta(days=1)
        write(os.path.join(OUT, name + ".csv.gz"), rows)
    pub = ("verzoegert: Wikidata wird von Freiwilligen gepflegt; grosse Abstuerze sind am selben Tag in den Nachrichten "
           "und meist binnen 1-2 Tagen erfasst, kleinere Unfaelle werden teils Jahre spaeter nachgetragen (Bearbeitungshistorie Wikidata).")
    meta = {
        "anzahl_alle": {"einheit": "Anzahl Unfaelle", "beschreibung": "Flugunfaelle je Tag (Wikidata Q744913 inkl. Unterklassen, Datum P585 tagesgenau), 0 an Tagen ohne Eintrag",
                        "quelle_url": URL, "verdichtung": "Summe je Kalendertag (Unfalldatum)", "verfuegbar_nach_tagen": 2,
                        "publikation": pub, "revidiert": True, "status": "aktiv"},
        "anzahl_ab_50_tote": {"einheit": "Anzahl Unfaelle", "beschreibung": "Flugunfaelle mit mindestens 50 Todesopfern (P1120) je Tag, 0 an Tagen ohne Eintrag",
                              "quelle_url": URL, "verdichtung": "Summe je Kalendertag (Unfalldatum)", "verfuegbar_nach_tagen": 1,
                              "publikation": "taeglich: Abstuerze mit 50+ Toten sind am Unfalltag weltweit Nachricht (Kaplanski/Levy 2010 nutzen das Unfalldatum als Ereignistag); Wikidata-Eintrag meist binnen 1 Tag.",
                              "revidiert": True, "status": "aktiv"},
    }
    with open(os.path.join(OUT, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    print("Elemente", len(items), "Tage alle", len(alle), "gross", len(gross))


if __name__ == "__main__":
    main()
