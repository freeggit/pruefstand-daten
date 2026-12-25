"""Norges Bank (offene SDMX-API): Nullkupon-Zinskurve norwegischer Staatspapiere, verdichtet nach Zusatz 3.

niveau    = 10 Jahre, ab 2015
steilheit = 10 Jahre minus 2 Jahre, nur Tage mit beiden Werten
kurz      = 3 Monate fehlt in der Kurve, darum 12 Monate (Regel Zusatz 3: sonst 1 Jahr)
Bedingungen: Kopieren mit Quellenangabe erlaubt (norges-bank.no/en/disclaimer/).
Nur Standardbibliothek. Holt jedes Mal die ganze Historie in einer Anfrage.
"""
import csv
import gzip
import io
import json
import os
import urllib.request

ID = "norges_bank_kurve"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
URL = "https://data.norges-bank.no/api/data/GOVT_ZEROCOUPON/B.10Y+2Y+12M.?startPeriod=1980-01-01&format=csv&locale=en"


def holen():
    req = urllib.request.Request(URL, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        text = r.read().decode("utf-8-sig")
    s = {"10Y": {}, "2Y": {}, "12M": {}}
    for z in csv.DictReader(io.StringIO(text), delimiter=";"):
        if z["OBS_VALUE"]:
            s[z["TENOR"]][z["TIME_PERIOD"]] = float(z["OBS_VALUE"])
    return s


def gz_schreiben(pfad, zeilen):
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        gz.write(b"datum,wert\n")
        for d, v in zeilen:
            gz.write(("%s,%s\n" % (d, repr(round(v, 6)))).encode())
    with open(pfad, "wb") as f:
        f.write(buf.getvalue())


def main():
    s = holen()
    reihen = {
        "niveau": sorted(s["10Y"].items()),
        "steilheit": [(d, s["10Y"][d] - s["2Y"][d]) for d in sorted(s["10Y"]) if d in s["2Y"]],
        "kurz": sorted(s["12M"].items()),
    }
    for name, z in reihen.items():
        if len(z) < 500:
            raise SystemExit("zu wenig Daten fuer " + name)
    os.makedirs(OUT_DIR, exist_ok=True)
    for name, z in reihen.items():
        gz_schreiben(os.path.join(OUT_DIR, name + ".csv.gz"), z)
    pub = ("taeglich: 'Data is published daily after 9.00 a.m.' (norges-bank.no, Zero coupon yields), "
           "also am Morgen des folgenden Bankwerktags; darum 1 Tag.")
    text = {
        "niveau": ("Prozent", "Norwegen, Nullkupon-Rendite Staatspapiere 10 Jahre (Norges Bank, Schaetzung Nelson-Siegel-Svensson)", "keine (Tageswert)"),
        "steilheit": ("Prozentpunkte", "Norwegen, Nullkupon-Rendite 10 Jahre minus 2 Jahre", "keine (Tageswert, Differenz gleicher Tag)"),
        "kurz": ("Prozent", "Norwegen, Nullkupon-Rendite 12 Monate (3 Monate nicht vorhanden)", "keine (Tageswert)"),
    }
    meta = {n: {"einheit": e, "beschreibung": b, "quelle_url": URL, "verdichtung": v, "verfuegbar_nach_tagen": 1,
                "publikation": pub, "revidiert": False, "status": "aktiv"} for n, (e, b, v) in text.items()}
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)
    for n, z in reihen.items():
        print(n, len(z), z[0][0], z[-1][0])


if __name__ == "__main__":
    main()
