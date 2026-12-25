#!/usr/bin/env python3
"""EZB, Historie der Offenmarktgeschaefte: ausstehende Dollar-Liquiditaet der Banken im Euroraum je Tag.

Wert am Tag d = Summe der zugeteilten Betraege (Mio. USD) aller liquiditaetszufuehrenden Dollar-Geschaefte
(Repo und Devisenswap) mit Valuta <= d < Faelligkeit, abgesagte Geschaefte ausgenommen. Das ist eine Umrechnung
veroeffentlichter Vertragsdaten, keine Schaetzung: Zuteilung, Valuta und Faelligkeit stehen am Zuteilungstag fest.
Beginn 2007-12-17 = Tag der ersten Zuteilung der Datei. Montag bis Freitag, bis gestern.
"""
import csv
import datetime
import gzip
import io
import json
import os
import urllib.request
import zipfile

import vorfassung

ID = "ecb_usd_tender"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
URL = "https://www.ecb.europa.eu/mopo/implement/omo/html/tops.zip"
START = datetime.date(2007, 12, 17)
MIN_USD = 1180         # Stand 2026-12-25: 1188 Dollar-Geschaefte
MAX_PAUSE_TAGE = 20    # die EZB teilt woechentlich zu, zum Jahreswechsel bis 21 Tage Laufzeit
tag = datetime.date.fromisoformat


def main():
    req = urllib.request.Request(URL, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        z = zipfile.ZipFile(io.BytesIO(r.read()))
    text = z.read([n for n in z.namelist() if n.endswith("tops.csv")][0]).decode("utf-8-sig")
    gestern = datetime.datetime.now(datetime.timezone.utc).date() - datetime.timedelta(days=1)
    geschaefte, refs, letzte = [], set(), None
    for x in csv.DictReader(io.StringIO(text)):
        if not x["t_allot_dt"] or x["t_is_canceled"] == "1":
            continue
        zuteilung = tag(x["t_allot_dt"][:10])
        letzte = max(letzte or zuteilung, zuteilung)
        if x["t_operation_currency"] != "USD" or x["t_ope_type"] != "LIQUIDITY_PROVIDING":
            continue
        if x["t_ref"] in refs:
            raise SystemExit("Geschaeft doppelt: " + x["t_ref"])
        refs.add(x["t_ref"])
        if not x["t_alloted_amount"]:
            if zuteilung <= gestern:
                raise SystemExit("Zuteilung fehlt: " + x["t_ref"])
            continue
        von, bis = tag(x["t_settlement_dt"]), tag(x["t_maturity_dt"])
        if not zuteilung <= von < bis:
            raise SystemExit("Unplausible Daten: " + x["t_ref"])
        geschaefte.append((von, bis, float(x["t_alloted_amount"])))
    if len(geschaefte) < MIN_USD:
        raise SystemExit("Unvollstaendige Datei: nur %d Dollar-Geschaefte" % len(geschaefte))
    if (gestern - letzte).days > MAX_PAUSE_TAGE:
        raise SystemExit("Letztes Geschaeft %s: Datei vermutlich veraltet" % letzte)
    zeilen = []
    for i in range((gestern - START).days + 1):
        d = START + datetime.timedelta(days=i)
        if d.weekday() < 5:
            zeilen.append((d.isoformat(), round(sum(b for v, f, b in geschaefte if v <= d < f), 2)))
    ziel = os.path.join(OUT_DIR, "usd_ausstehend.csv.gz")
    vorfassung.pruefe(ziel, zeilen, ID + ":usd_ausstehend")
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(ziel + ".tmp", "wb") as f:
        with gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0) as g:
            g.write(("datum,wert\n" + "".join("%s,%s\n" % p for p in zeilen)).encode("utf-8"))
    os.replace(ziel + ".tmp", ziel)
    meta = {"usd_ausstehend": {
        "einheit": "Mio. USD",
        "beschreibung": "Ausstehende Dollar-Kredite der EZB an Banken im Euroraum (Repo und Devisenswap ueber die "
                        "Fed-Swaplinie), Bestand am Tagesende. Quelle: EZB.",
        "quelle_url": URL,
        "verdichtung": "Summe der Zuteilungen mit Valuta <= Tag < Faelligkeit, Montag bis Freitag",
        "verfuegbar_nach_tagen": 0,
        "publikation": "taeglich: Die EZB gibt jede Zuteilung am Zuteilungstag bekannt (Feld t_allot_pub_time, heute "
                       "10:50), also an oder vor dem Valutatag; der Bestand steht damit am selben Tag fest.",
        "revidiert": False,
        "status": "aktiv"}}
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
