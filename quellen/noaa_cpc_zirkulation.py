#!/usr/bin/env python3
"""NOAA Climate Prediction Center: taegliche Zirkulationsindizes AO (Arktische Oszillation) und PNA
(Pazifik-Nordamerika-Muster), ab 1950-01-01.

Ein Wert je Tag (00 UTC), dimensionslos, standardisiert. Leere Werte der Quelle (AO 2003-04-30, PNA 2006-10-26
und 2007-01-26) bleiben weg, nichts wird aufgefuellt. Rundung auf 3 Stellen wie in der ASCII-Fassung der Quelle.
"""
import csv
import datetime
import gzip
import json
import os
import urllib.request

import vorfassung

ID = "noaa_cpc_zirkulation"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
BASIS = "https://ftp.cpc.ncep.noaa.gov/cwlinks/norm.daily.%s.19500101_current.csv"
START = datetime.date(1950, 1, 1)
MAX_LEER = 10          # Stand 2026-12-26: 1 leerer Tag (AO), 2 leere Tage (PNA)
MAX_ALTER_TAGE = 10
REIHEN = {
    "ao": ("ao.cdas.z1000", "ao_index_cdas",
           "Arktische Oszillation (AO): negativ = schwacher Polarwirbel, Kaltluft stroemt eher in die USA und "
           "nach Europa; positiv = Kaltluft bleibt in der Arktis."),
    "pna": ("pna.cdas.z500", "pna_index_cdas",
            "Pazifik-Nordamerika-Muster (PNA): positiv = im Westen Nordamerikas eher mild, im Suedosten der USA "
            "eher kalt; negativ umgekehrt."),
}


def fetch(datei, spalte):
    req = urllib.request.Request(BASIS % datei, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        zeilen = list(csv.DictReader(r.read().decode("ascii").splitlines()))
    heute = datetime.datetime.now(datetime.timezone.utc).date()
    werte, erwartet = [], START
    for z in zeilen:
        d = datetime.date(int(z["year"]), int(z["month"]), int(z["day"]))
        if d != erwartet:
            raise SystemExit("Abruffehler %s: %s statt %s" % (datei, d, erwartet))
        erwartet = d + datetime.timedelta(days=1)
        if z[spalte]:
            w = float(z[spalte])
            if not abs(w) < 15:
                raise SystemExit("Unplausibler Wert %s: %s %s" % (datei, d, w))
            werte.append((d.isoformat(), w))
    if len(zeilen) - len(werte) > MAX_LEER:
        raise SystemExit("Abruffehler %s: %d leere Tage" % (datei, len(zeilen) - len(werte)))
    if not werte or (heute - datetime.date.fromisoformat(werte[-1][0])).days > MAX_ALTER_TAGE:
        raise SystemExit("Veraltet %s" % datei)
    return werte


def main():
    daten = {}
    for reihe, (datei, spalte, _) in REIHEN.items():
        daten[reihe] = fetch(datei, spalte)
        vorfassung.pruefe(os.path.join(OUT_DIR, reihe + ".csv.gz"), daten[reihe], "%s:%s" % (ID, reihe),
                          art="vorhanden")
    os.makedirs(OUT_DIR, exist_ok=True)
    meta = {}
    for reihe, (datei, _, text) in REIHEN.items():
        ziel = os.path.join(OUT_DIR, reihe + ".csv.gz")
        with open(ziel + ".tmp", "wb") as f:
            with gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0) as g:
                g.write(("datum,wert\n" + "".join("%s,%.3f\n" % p for p in daten[reihe])).encode("utf-8"))
        os.replace(ziel + ".tmp", ziel)
        meta[reihe] = {
            "einheit": "Index (standardisiert, dimensionslos)",
            "beschreibung": text + " Quelle: NOAA Climate Prediction Center (gemeinfrei).",
            "quelle_url": BASIS % datei,
            "verdichtung": "keine (ein Wert je Tag, 00 UTC)",
            "verfuegbar_nach_tagen": 5,
            "publikation": "taeglich: Datei taeglich neu, am 25.12.2026 13:55 UTC mit Werten bis 23.12.2026; "
                           "Berechnung aus NCEP-Reanalyse (CDAS), darum Frist 5 Tage (Zusatz 5).",
            "revidiert": False,
            "status": "aktiv"}
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
