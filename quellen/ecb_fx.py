#!/usr/bin/env python3
import csv
import gzip
import io
import json
import os
import time
import urllib.error
import urllib.request

ID = "ecb_fx"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(__file__), "..", "data", "neu", ID)
# Eine Abfrage fuer alle Waehrungen, nur Werte (dataonly): drei Vollabfragen brauchten je ueber 20 s und liefen
# wiederholt ins Zeitlimit (Lernrunde 2026-12-23)
BASE = ("https://data-api.ecb.europa.eu/service/data/EXR/D.%s.EUR.SP00.A"
        "?format=csvdata&detail=dataonly&startPeriod=1999-01-01")

PAIRS = {
    "eurchf": "CHF",
    "eurjpy": "JPY",
    "eurcny": "CNY",
}


def fetch(currencies, versuche=3):
    req = urllib.request.Request(BASE % "+".join(currencies), headers={"User-Agent": UA})
    for i in range(versuche):
        try:
            with urllib.request.urlopen(req, timeout=50) as resp:
                return resp.read().decode("utf-8")
        except urllib.error.HTTPError:
            raise
        except (TimeoutError, urllib.error.URLError, ConnectionError):
            if i == versuche - 1:
                raise
            time.sleep(3)


def parse(text):
    """{Waehrung: [(Datum, Wert), ...]}"""
    out = {}
    for z in csv.DictReader(io.StringIO(text)):
        try:
            fv = float(z["OBS_VALUE"])
        except ValueError:
            continue
        if fv == fv:
            out.setdefault(z["CURRENCY"], {})[z["TIME_PERIOD"]] = fv
    return {w: sorted(r.items()) for w, r in out.items()}


def gzip_write(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        t = io.TextIOWrapper(gz, encoding="utf-8", newline="")
        t.write("datum,wert\n")
        for d, v in rows:
            t.write("%s,%s\n" % (d, v))
        t.flush()
    with open(path, "wb") as f:
        f.write(buf.getvalue())


def main():
    meta = {}
    daten = parse(fetch(PAIRS.values()))
    for currency in PAIRS.values():   # zuerst alles pruefen, dann schreiben
        if not daten.get(currency):
            raise SystemExit("keine Daten fuer %s" % currency)
    for reihe, currency in PAIRS.items():
        rows = daten[currency]
        gzip_write(os.path.join(OUT_DIR, reihe + ".csv.gz"), rows)
        meta[reihe] = {
            "einheit": "%s je EUR" % currency,
            "beschreibung": "EZB Referenzkurs %s/EUR, 14:15 MEZ" % currency,
            "quelle_url": "https://data-api.ecb.europa.eu/service/data/EXR/D.%s.EUR.SP00.A" % currency,
            "verdichtung": "keine (bereits taeglich)",
            "publikation": 'taeglich (EZB veroeffentlicht Referenzkurse an jedem TARGET-Handelstag gegen 16:00 CET am selben Tag)',
            "verfuegbar_nach_tagen": 0,
            "revidiert": False,
        }

    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
