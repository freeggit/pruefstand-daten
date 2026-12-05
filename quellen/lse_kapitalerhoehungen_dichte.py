#!/usr/bin/env python3
"""London Stock Exchange: Folgeemissionen (Further Issues) bereits notierter Firmen je Tag, ab 1996.
Quelle: offizielle LSE-Excel-Liste «Further issues», monatlich aktualisiert. Gezaehlt werden Zulassungen
neuer Aktien mit Mittelzufluss (Money Raised > 0), unabhaengig von der ab Aug. 2026 geaenderten
Bezeichnung der Transaktionsart. Hilfsfunktionen aus lse_neuzulassungen_dichte.py (gleiche Dateistruktur)."""
import datetime
import io
import json
import os
import re
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vorfassung  # noqa: E402
from lse_neuzulassungen_dichte import EPOCH, UA, blatt, get, gz, zahl  # noqa: E402,F401

ID = "lse_kapitalerhoehungen_dichte"
LISTE = "https://docs.londonstockexchange.com/reports/further-issues/latest.json"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)


def main():
    info = json.loads(get(LISTE))
    link = [d for d in info["Data"] if d.get("fileType") == "xlsx"][0]["downloadLink"]
    z = zipfile.ZipFile(io.BytesIO(get(link)))
    rows = blatt(z, "Further Issues")
    stand = None
    for r in rows[:5]:
        m = re.search(r"At (\d{1,2} \w+ \d{4})", r.get(0, ""))
        if m:
            stand = datetime.datetime.strptime(m.group(1), "%d %B %Y").date()
    if stand is None:
        raise SystemExit("Standdatum fehlt")
    kopf = next((i for i, r in enumerate(rows) if r.get(0) == "Market" and r.get(1) == "Date"), None)
    if kopf is None:
        raise SystemExit("Kopfzeile fehlt")
    h = {re.sub(r"[^a-z]", "", v.lower()): k for k, v in rows[kopf].items()}
    k_geld = h["moneyraisedm"]
    soll = None
    for r in rows[:kopf]:
        if r.get(0, "").isdigit():
            soll = int(r[0])
    anz, kap = {}, {}
    n = 0
    for r in rows[kopf + 1:]:
        if not r.get(0):
            continue
        d = zahl(r.get(1))
        if d is not None:
            tag = EPOCH + datetime.timedelta(days=int(d))
        else:
            try:
                tag = datetime.datetime.strptime(r.get(1, ""), "%d/%m/%Y").date()
            except ValueError:
                raise SystemExit("Datum unlesbar: %r" % r.get(1))
        if tag > stand:
            continue
        n += 1
        g = zahl(r.get(k_geld)) or 0.0
        if g > 0:
            anz[tag] = anz.get(tag, 0) + 1
            kap[tag] = kap.get(tag, 0.0) + g
    if soll is not None and n < soll:
        raise SystemExit("nur %d von %d Zeilen gelesen" % (n, soll))
    erste = min(anz)
    tage = [erste + datetime.timedelta(days=i) for i in range((stand - erste).days + 1)]
    reihen = {
        "anzahl_kapitalaufnahmen": [(t.isoformat(), anz.get(t, 0)) for t in tage],
        "kapital_mio_gbp": [(t.isoformat(), round(kap.get(t, 0.0), 4)) for t in tage],
    }
    os.makedirs(OUT, exist_ok=True)
    vorfassung.pruefe(os.path.join(OUT, "anzahl_kapitalaufnahmen.csv.gz"), reihen["anzahl_kapitalaufnahmen"],
                      ID + ":anzahl_kapitalaufnahmen", art="ereignis")
    vorfassung.pruefe(os.path.join(OUT, "kapital_mio_gbp.csv.gz"), reihen["kapital_mio_gbp"],
                      ID + ":kapital_mio_gbp", art="summe")
    for name, z_ in reihen.items():
        gz(os.path.join(OUT, name + ".csv.gz"), z_)
    pub = ("verzoegert: Zulassung der neuen Aktien ist am Zulassungstag oeffentlich (RNS, Handelsbeginn), "
           "die Sammelliste der LSE wird aber nur monatlich (Stand Monatsende, Anfang Folgemonat) aktualisiert; "
           "Beleg: Feld publishedDate in %s" % LISTE)
    gemein = {"quelle_url": link, "verfuegbar_nach_tagen": 0, "revidiert": False, "publikation": pub}
    meta = {
        "anzahl_kapitalaufnahmen": dict(gemein, einheit="Anzahl Emissionen",
            beschreibung="Anzahl Folgeemissionen mit Mittelzufluss (Platzierungen, Bezugsrechts- und Zeichnungsangebote, "
                         "Options-/Warrantausuebung mit Geldzufluss) bereits notierter Firmen an LSE Main Market und AIM "
                         "je Tag; Datum = Zulassungstag der neuen Aktien",
            verdichtung="Summe der Emissionen mit Money Raised > 0 je Kalendertag (0 an Tagen ohne)"),
        "kapital_mio_gbp": dict(gemein, einheit="Mio. GBP",
            beschreibung="Summe des durch Folgeemissionen aufgenommenen Kapitals (Money Raised) je Tag",
            verdichtung="Summe je Kalendertag (0 an Tagen ohne)"),
    }
    with open(os.path.join(OUT, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)
    print(ID, "Stand", stand, "Zeilen", n, "Soll", soll, {k: round(sum(v for _, v in z_), 1) for k, z_ in reihen.items()})


if __name__ == "__main__":
    main()
