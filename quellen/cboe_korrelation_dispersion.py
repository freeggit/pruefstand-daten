#!/usr/bin/env python3
"""Cboe implizite Korrelation (COR1M, COR3M) und Dispersion (DSPX), Tagesschlusswerte."""
import csv
import datetime
import gzip
import io
import json
import os
import urllib.request

ID = "cboe_korrelation_dispersion"
BASE = "https://cdn.cboe.com/api/global/us_indices/daily_prices/%s_History.csv"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(__file__), "..", "data", "neu", ID)
PUB = ("taeglich (Cboe veroeffentlicht Indexschlusswerte am selben Handelstagabend auf cboe.com; "
       "Werte vor Einfuehrung des Index sind von Cboe rueckgerechnet, nie revidiert)")

REIHEN = {
    "cor1m": ("COR1M", "Cboe 1-Month Implied Correlation Index (S&P 500, 50 groesste Titel), Tagesschluss; eingefuehrt 2021, Werte davor von Cboe aus historischen Optionspreisen rueckgerechnet"),
    "cor3m": ("COR3M", "Cboe 3-Month Implied Correlation Index (S&P 500, 50 groesste Titel), Tagesschluss; eingefuehrt 2021, Werte davor von Cboe aus historischen Optionspreisen rueckgerechnet"),
    "dspx": ("DSPX", "Cboe S&P 500 Dispersion Index (erwartete Streuung der Einzeltitel, 30 Tage), Tagesschluss; eingefuehrt 2023, Werte davor von Cboe rueckgerechnet"),
}


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8-sig")


def gzip_write(path, rows):
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        text = io.TextIOWrapper(gz, encoding="utf-8", newline="")
        w = csv.writer(text, lineterminator="\n")
        w.writerow(["datum", "wert"])
        for d, v in rows:
            w.writerow([d, repr(v)])
        text.flush()
    with open(path, "wb") as f:
        f.write(buf.getvalue())


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    meta = {}
    for reihe, (sym, beschr) in REIHEN.items():
        url = BASE % sym
        reader = csv.reader(io.StringIO(fetch(url)))
        next(reader, None)
        data = {}
        for r in reader:
            if len(r) < 2 or not r[0].strip():
                continue
            try:
                d = datetime.datetime.strptime(r[0].strip(), "%m/%d/%Y").date().isoformat()
                v = float(r[-1].strip())  # letzte Spalte = Schlusswert
            except ValueError:
                continue
            if v <= 0:  # Platzhalter 0 (z.B. DSPX 2018-02-08) ist kein Indexwert: weglassen, nicht ersetzen
                continue
            if d not in data:
                data[d] = v
        rows = sorted(data.items())
        if len(rows) < 100:
            raise RuntimeError("zu wenige Zeilen fuer %s" % sym)
        gzip_write(os.path.join(OUT_DIR, reihe + ".csv.gz"), rows)
        meta[reihe] = {
            "einheit": "Indexpunkte",
            "beschreibung": beschr,
            "quelle_url": url,
            "verdichtung": "keine (bereits taeglich)",
            "publikation": PUB,
            "verfuegbar_nach_tagen": 0,
            "revidiert": False,
        }
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
