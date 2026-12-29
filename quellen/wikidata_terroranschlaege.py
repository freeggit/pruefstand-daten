#!/usr/bin/env python3
"""Terroranschlaege je Tag aus Wikidata (CC0, oeffentlicher SPARQL-Endpunkt, ohne Schluessel).

Elemente mit P31/P279* = Q2223653 (terrorist attack), Datum P585 mit Tagesgenauigkeit,
Todesopfer P1120, Land P17. Reihen:
  anzahl_alle            alle Anschlaege je Tag
  anzahl_ab_10_tote      Anschlaege mit mindestens 10 Todesopfern je Tag
  anzahl_industrielaender Anschlaege in G7, Westeuropa, Australien, Neuseeland (Liste LAENDER)
Tageszaehlung, 0 an Tagen ohne Eintrag, ab 1970-01-01 bis gestern (UTC). Nichts geschaetzt.
"""
import datetime, gzip, io, json, os, tempfile, time, urllib.error, urllib.parse, urllib.request

ID = "wikidata_terroranschlaege"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
URL = "https://query.wikidata.org/sparql"
Q = """SELECT ?item ?t ?prec ?deaths ?land WHERE {
  ?item wdt:P31/wdt:P279* wd:Q2223653 .
  ?item p:P585/psv:P585 ?v . ?v wikibase:timeValue ?t ; wikibase:timePrecision ?prec .
  OPTIONAL { ?item wdt:P1120 ?deaths }
  OPTIONAL { ?item wdt:P17 ?land }
}"""
START = datetime.date(1970, 1, 1)
# G7 + Westeuropa + AU/NZ (inkl. Bundesrepublik Deutschland vor 1990, Q713750)
LAENDER = {
    "Q30": "USA", "Q16": "Kanada", "Q17": "Japan", "Q142": "Frankreich", "Q183": "Deutschland",
    "Q713750": "BRD bis 1990", "Q145": "Vereinigtes Koenigreich", "Q38": "Italien", "Q29": "Spanien",
    "Q45": "Portugal", "Q31": "Belgien", "Q55": "Niederlande", "Q32": "Luxemburg", "Q39": "Schweiz",
    "Q40": "Oesterreich", "Q34": "Schweden", "Q20": "Norwegen", "Q35": "Daenemark", "Q33": "Finnland",
    "Q27": "Irland", "Q408": "Australien", "Q664": "Neuseeland",
}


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
    if len(b) < 1500:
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
        it = items.setdefault(x["item"]["value"], {"d": d, "tote": None, "land": set()})
        if d < it["d"]:
            it["d"] = d
        if "land" in x:
            it["land"].add(x["land"]["value"].rsplit("/", 1)[-1])
        dv = x.get("deaths", {})
        if dv.get("type") == "literal":
            try:
                n = float(dv["value"])
                it["tote"] = n if it["tote"] is None else max(it["tote"], n)
            except ValueError:
                pass
    ende = datetime.datetime.now(datetime.timezone.utc).date() - datetime.timedelta(days=1)
    reihen = {"anzahl_alle": {}, "anzahl_ab_10_tote": {}, "anzahl_industrielaender": {}}
    for it in items.values():
        d = it["d"]
        if d < START or d > ende:
            continue
        reihen["anzahl_alle"][d] = reihen["anzahl_alle"].get(d, 0) + 1
        if it["tote"] is not None and it["tote"] >= 10:
            reihen["anzahl_ab_10_tote"][d] = reihen["anzahl_ab_10_tote"].get(d, 0) + 1
        if it["land"] & set(LAENDER):
            reihen["anzahl_industrielaender"][d] = reihen["anzahl_industrielaender"].get(d, 0) + 1
    os.makedirs(OUT, exist_ok=True)
    for name, cnt in reihen.items():
        rows, d = [], START
        while d <= ende:
            rows.append((d, cnt.get(d, 0)))
            d += datetime.timedelta(days=1)
        write(os.path.join(OUT, name + ".csv.gz"), rows)
    pub_klein = ("verzoegert: Wikidata wird von Freiwilligen gepflegt; Anschlaege sind am Tattag in den Nachrichten, "
                 "der Wikidata-Eintrag folgt meist binnen Tagen, kleinere Anschlaege werden teils Jahre spaeter nachgetragen "
                 "(Bearbeitungshistorie Wikidata); Erfassungsdichte steigt ab etwa 2001 stark.")
    pub_gross = ("taeglich: Anschlaege mit 10+ Toten bzw. in Industrielaendern sind am Tattag weltweit Nachricht "
                 "(Chesney/Reshetar/Karaman 2011 nutzen den Anschlagstag als Ereignistag); Wikidata-Eintrag meist binnen 1-2 Tagen.")
    gemein = {"einheit": "Anzahl Anschlaege", "quelle_url": URL, "verdichtung": "Summe je Kalendertag (Anschlagsdatum P585)",
              "revidiert": True, "status": "aktiv"}
    meta = {
        "anzahl_alle": dict(gemein, beschreibung="Terroranschlaege weltweit je Tag (Wikidata Q2223653 inkl. Unterklassen, Datum P585 tagesgenau), 0 an Tagen ohne Eintrag",
                            verfuegbar_nach_tagen=2, publikation=pub_klein),
        "anzahl_ab_10_tote": dict(gemein, beschreibung="Terroranschlaege mit mindestens 10 Todesopfern (P1120) je Tag weltweit, 0 an Tagen ohne Eintrag",
                                  verfuegbar_nach_tagen=1, publikation=pub_gross),
        "anzahl_industrielaender": dict(gemein, beschreibung="Terroranschlaege in G7, Westeuropa, Australien, Neuseeland (Land P17: " + ", ".join(sorted(set(LAENDER.values()))) + ") je Tag, 0 an Tagen ohne Eintrag",
                                        verfuegbar_nach_tagen=1, publikation=pub_gross),
    }
    with open(os.path.join(OUT, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    print("Elemente", len(items), {k: (len(v), sum(v.values())) for k, v in reihen.items()})


if __name__ == "__main__":
    main()
