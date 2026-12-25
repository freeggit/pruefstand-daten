#!/usr/bin/env python3
"""NY Fed: ausstehende Repo-Geschaefte der Fed (befristete Kredite an Primaerhaendler, spaeter auch SRF) je Tag.

Wert am Tag d = Summe der zugeteilten Betraege aller Repo-Operationen mit Valuta <= d < Faelligkeit, in Mrd. USD.
Umrechnung veroeffentlichter Vertragsdaten, keine Schaetzung. Montag bis Freitag, bis gestern.
Das Archiv beginnt am 2000-07-07. Aeltere, noch laufende Geschaefte fehlen dort; darum beginnt die Reihe erst
nach mehr als 90 Tagen (laengste Laufzeit im Archiv: 85 Tage).
"""
import datetime
import gzip
import json
import os
import urllib.request

import vorfassung

ID = "nyfed_repo"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
BASIS = "https://markets.newyorkfed.org/api/rp/results/search.json"
ERSTES_JAHR = 2000
START = datetime.date(2000, 10, 9)
MIN_OPS = 4885         # Stand 2026-12-25: 4889
MAX_PAUSE_TAGE = 7     # seit 2021 an jedem Geschaeftstag mindestens eine Operation
tag = datetime.date.fromisoformat


def fetch(start, ende):
    url = "%s?startDate=%s&endDate=%s&operationTypes=Repo" % (BASIS, start, ende)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))["repo"]["operations"]


def main():
    gestern = datetime.datetime.now(datetime.timezone.utc).date() - datetime.timedelta(days=1)
    ops, letzte = {}, None
    for jahr in range(ERSTES_JAHR, gestern.year + 1):
        for o in fetch(datetime.date(jahr, 1, 1), min(datetime.date(jahr, 12, 31), gestern)):
            if o["operationType"] != "Repo" or o["auctionStatus"] != "Results":
                raise SystemExit("Unerwartete Operation: %s" % o["operationId"])
            op, von, bis = tag(o["operationDate"]), tag(o["settlementDate"]), tag(o["maturityDate"])
            if not op <= von < bis:
                raise SystemExit("Unplausible Daten: %s" % o["operationId"])
            if (op, o["operationId"]) in ops:
                raise SystemExit("Doppelte Operation: %s" % o["operationId"])
            ops[(op, o["operationId"])] = (von, bis, int(o["totalAmtAccepted"]))
            letzte = max(letzte or op, op)
    if len(ops) < MIN_OPS:
        raise SystemExit("Unvollstaendig: nur %d Operationen" % len(ops))
    if (gestern - letzte).days > MAX_PAUSE_TAGE:
        raise SystemExit("Letzte Operation %s: Archiv vermutlich veraltet" % letzte)
    stand = {}
    for von, bis, betrag in ops.values():
        d = von
        while d < bis:
            stand[d] = stand.get(d, 0) + betrag
            d += datetime.timedelta(days=1)
    zeilen = []
    for i in range((gestern - START).days + 1):
        d = START + datetime.timedelta(days=i)
        if d.weekday() < 5:
            zeilen.append((d.isoformat(), round(stand.get(d, 0) / 1e9, 6)))
    ziel = os.path.join(OUT_DIR, "repo_ausstehend.csv.gz")
    vorfassung.pruefe(ziel, zeilen, ID + ":repo_ausstehend")
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(ziel + ".tmp", "wb") as f:
        with gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0) as g:
            g.write(("datum,wert\n" + "".join("%s,%s\n" % (d, ("%.6f" % v).rstrip("0").rstrip("."))
                                             for d, v in zeilen)).encode("utf-8"))
    os.replace(ziel + ".tmp", ziel)
    meta = {"repo_ausstehend": {
        "einheit": "Milliarden USD",
        "beschreibung": "Ausstehende Repo-Geschaefte der Fed (Kredit gegen Wertpapiere, einschliesslich Standing Repo "
                        "Facility), Bestand am Tagesende. Quelle: Federal Reserve Bank of New York, Nutzung nach deren "
                        "Terms of Use.",
        "quelle_url": BASIS,
        "verdichtung": "Summe der Zuteilungen mit Valuta <= Tag < Faelligkeit, Montag bis Freitag",
        "verfuegbar_nach_tagen": 0,
        "publikation": "taeglich: Die New York Fed veroeffentlicht das Ergebnis jeder Operation kurz nach deren Schluss "
                       "(Feld lastUpdated Sekunden bis Minuten nach closeTime, z.B. 31.12.2019: Schluss 08:00, "
                       "Ergebnis 08:00:45), also am oder vor dem Valutatag.",
        "revidiert": False,
        "status": "aktiv"}}
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
