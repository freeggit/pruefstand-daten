#!/usr/bin/env python3
"""Austin, Texas: erteilte Baugenehmigungen fuer neue Wohngebaeude je Tag.

Quelle: City of Austin Open Data, «Issued Construction Permits» (3syk-w9eu), gemeinfrei, ohne Schluessel.
Gezaehlt: permittype BP (Building Permit), permit_class_mapped Residential, work_class New, nach issue_date
(Tag der Erteilung). Die Verdichtung je Tag macht die Schnittstelle; eine zweite Abfrage liefert die
Gesamtzahl, Abweichung = Abruffehler.
"""
import datetime
import gzip
import io
import json
import os
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vorfassung  # noqa: E402

UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
ID = "austin_baugenehmigungen_neubau"
REIHE = "neubau_wohnen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "data", "neu", ID)
API = "https://data.austintexas.gov/resource/3syk-w9eu.json"
SEITE = "https://data.austintexas.gov/Building-and-Development/Issued-Construction-Permits/3syk-w9eu"
# 1980 ist das Register erst im Aufbau (1821 Genehmigungen gegenueber 3181 im Jahr 1981).
BEGINN = datetime.date(1981, 1, 1)
LIMIT = 50000


def hole(params):
    url = API + "?" + urllib.parse.urlencode(params)
    last = None
    for versuch in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except Exception as e:  # noqa
            last = e
            if getattr(e, "code", None) in (403, 429):
                raise
            time.sleep(3)
    raise RuntimeError("Abruf fehlgeschlagen: %s" % last)


def main():
    heute = datetime.datetime.now(datetime.timezone.utc).date()
    basis = "issue_date >= '%sT00:00:00' and issue_date < '%sT00:00:00'" % (BEGINN, heute)
    wo = basis + " and permittype='BP' and permit_class_mapped='Residential' and work_class='New'"
    tage = hole({"$select": "date_trunc_ymd(issue_date) as d,count(*) as n", "$where": wo,
                 "$group": "d", "$order": "d", "$limit": LIMIT})
    gesamt = int(hole({"$select": "count(*) as n", "$where": wo})[0]["n"])
    # Stand des Registers: letzter Tag mit irgendeiner Genehmigung; danach keine Nullen schreiben.
    stand = datetime.date.fromisoformat(
        hole({"$select": "max(issue_date) as m", "$where": basis})[0]["m"][:10])
    zahl = {datetime.date.fromisoformat(r["d"][:10]): int(r["n"]) for r in tage}
    if len(tage) >= LIMIT or sum(zahl.values()) != gesamt or gesamt < 140000:
        raise SystemExit("Abruffehler: %d Genehmigungen in %d Tagen, gemeldet %d"
                         % (sum(zahl.values()), len(tage), gesamt))
    zeilen, d = [], BEGINN
    while d <= stand:
        zeilen.append((d.isoformat(), zahl.get(d, 0)))
        d += datetime.timedelta(days=1)
    pfad = os.path.join(OUT_DIR, REIHE + ".csv.gz")
    # Das Register wird laufend gepflegt (Hinweis der Stadt): einzelne Korrekturen erlaubt, Verlust ueber 1% nicht.
    vorfassung.pruefe(pfad, zeilen, ID + ":" + REIHE, art="summe")
    os.makedirs(OUT_DIR, exist_ok=True)
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", fileobj=buf, mode="wb", mtime=0) as gz:
        gz.write(("datum,wert\n" + "".join("%s,%d\n" % z for z in zeilen)).encode())
    with open(pfad + ".tmp", "wb") as f:
        f.write(buf.getvalue())
    os.replace(pfad + ".tmp", pfad)
    meta = {REIHE: {
        "einheit": "Anzahl Genehmigungen",
        "beschreibung": "Erteilte Baugenehmigungen fuer neue Wohngebaeude in Austin, Texas, je Tag der Erteilung "
                        "(Building Permit, Residential, New); 0 an Tagen ohne Genehmigung. Quelle: City of "
                        "Austin, Austin Development Services, Open Data Portal",
        "quelle_url": SEITE,
        "verdichtung": "Anzahl je Kalendertag (Ortsdatum Austin)",
        "verfuegbar_nach_tagen": 2,
        "publikation": "taeglich: Das Portal laedt den Datensatz morgens neu; der Stand vom 30.12.2026, 12:22 UTC, "
                       "enthielt die Genehmigungen bis 29.12. (Feld :created_at). 2 Tage als Reserve, weil am "
                       "1.1.2027 die Ladung vom 31.12. noch fehlte. Gilt fuer das heutige Portal; fuer fruehere "
                       "Jahrzehnte ist die Abrufbarkeit am Folgetag nicht belegt.",
        "revidiert": "Register wird laufend gepflegt; einzelne Eintraege koennen sich nachtraeglich aendern",
        "status": "aktiv"}}
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    print("%s:%s %d Zeilen, %s bis %s, %d Genehmigungen"
          % (ID, REIHE, len(zeilen), zeilen[0][0], zeilen[-1][0], gesamt))


if __name__ == "__main__":
    main()
