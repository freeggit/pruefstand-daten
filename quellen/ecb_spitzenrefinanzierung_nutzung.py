#!/usr/bin/env python3
"""EZB Liquiditaetslage (Dataflow ILM, taeglich): Nutzung der Spitzenrefinanzierungsfazilitaet.

Uebernachtkredite, die Banken im Euroraum zum Strafzins beim Eurosystem aufnehmen; Tagesendstand in Mio. EUR.
Werte wie veroeffentlicht, nichts aufgefuellt. Nullwerte sind echte Meldungen (keine Nutzung).
"""
import csv
import datetime
import gzip
import io
import json
import os
import urllib.request

import vorfassung

ID = "ecb_spitzenrefinanzierung_nutzung"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
URL = "https://data-api.ecb.europa.eu/service/data/ILM/D.U2.C.A050500.U2.EUR"
MIN_ZEILEN = 7290      # Stand 2026-12-25: 7297


def main():
    req = urllib.request.Request(URL + "?format=csvdata&detail=dataonly", headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        text = r.read().decode("utf-8")
    werte = {}
    for x in csv.DictReader(io.StringIO(text)):
        d = datetime.date.fromisoformat(x["TIME_PERIOD"]).isoformat()
        if d in werte:
            raise SystemExit("Tag doppelt: " + d)
        if x["OBS_VALUE"] in ("", "NaN"):
            continue
        werte[d] = round(float(x["OBS_VALUE"]), 4)
        if werte[d] < 0:
            raise SystemExit("Negativer Bestand am " + d)
    zeilen = sorted(werte.items())
    if len(zeilen) < MIN_ZEILEN:
        raise SystemExit("Unvollstaendig: nur %d Werte" % len(zeilen))
    ziel = os.path.join(OUT_DIR, "spitzenrefinanzierung.csv.gz")
    vorfassung.pruefe(ziel, zeilen, ID + ":spitzenrefinanzierung", art="vorhanden")
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(ziel + ".tmp", "wb") as f:
        with gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0) as g:
            g.write(("datum,wert\n" + "".join("%s,%s\n" % p for p in zeilen)).encode("utf-8"))
    os.replace(ziel + ".tmp", ziel)
    meta = {"spitzenrefinanzierung": {
        "einheit": "Mio. EUR",
        "beschreibung": "Nutzung der Spitzenrefinanzierungsfazilitaet des Eurosystems durch Banken im Euroraum "
                        "(Uebernachtkredit zum Strafzins), Tagesendstand. EZB ILM A050500. Quelle: EZB.",
        "quelle_url": URL,
        "verdichtung": "keine (bereits taeglich, Montag bis Freitag)",
        "verfuegbar_nach_tagen": 1,
        "publikation": "taeglich: Die EZB weist die Liquiditaetslage am folgenden TARGET-Geschaeftstag aus (wie "
                       "ecb_einlagefazilitaet_nutzung_taeglich); der Freitagswert erscheint also erst am Montag, vor "
                       "Feiertagen spaeter.",
        "revidiert": False,
        "status": "aktiv"}}
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
