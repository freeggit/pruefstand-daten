#!/usr/bin/env python3
# Hong Kong Monetary Authority: taeglicher Schlussstand des Aggregate Balance (Guthaben der Banken bei der HKMA).
import datetime
import gzip
import io
import json
import os
import time
import urllib.request

ID = "hkma_bankenliquiditaet"
REIHE = "aggregate_balance"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
BASIS = ("https://api.hkma.gov.hk/public/market-data-and-statistics/daily-monetary-statistics/"
         "daily-figures-interbank-liquidity")
SEITE = 1000
MIN_TAGE = 6000


def seite(offset):
    url = ("%s?pagesize=%d&offset=%d&sortby=end_of_date&sortorder=asc"
           "&fields=end_of_date,opening_balance,closing_balance" % (BASIS, SEITE, offset))
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as resp:
        d = json.loads(resp.read().decode("utf-8"))
    if not d["header"]["success"]:
        raise SystemExit("API-Fehler: %s" % d["header"]["err_msg"])
    return d["result"]["records"]


def main():
    # Bis zum Vortag (UTC): dessen Schlussstand ist sicher endgueltig.
    ende = (datetime.datetime.now(datetime.timezone.utc).date() - datetime.timedelta(days=1)).isoformat()
    werte = {}
    offset = 0
    while True:
        teil = seite(offset)
        for r in teil:
            d, v = r["end_of_date"], r["closing_balance"]
            datetime.date.fromisoformat(d)
            if v is None or d > ende:
                continue
            if werte.get(d, v) != v:
                raise SystemExit("Widerspruechliche Werte am %s" % d)
            werte[d] = v
        if len(teil) < SEITE:
            break
        offset += SEITE
        time.sleep(1)
    if len(werte) < MIN_TAGE:
        raise SystemExit("Unvollstaendige Antwort: nur %d Tage" % len(werte))
    puffer = io.StringIO()
    puffer.write("datum,wert\n")
    for d in sorted(werte):
        puffer.write("%s,%s\n" % (d, werte[d]))
    os.makedirs(OUT_DIR, exist_ok=True)
    ziel = os.path.join(OUT_DIR, REIHE + ".csv.gz")
    with open(ziel + ".tmp", "wb") as f:
        with gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0) as g:
            g.write(puffer.getvalue().encode("utf-8"))
    os.replace(ziel + ".tmp", ziel)
    meta = {REIHE: {
        "einheit": "Millionen HKD",
        "beschreibung": "Schlussstand des Aggregate Balance: Summe der Verrechnungsguthaben der Banken bei der Hong Kong "
                        "Monetary Authority; nur Geschaeftstage. Quelle: Hong Kong Monetary Authority (HKMA).",
        "quelle_url": BASIS,
        "verdichtung": "keine (Tagesschlussstand)",
        "verfuegbar_nach_tagen": 0,
        "publikation": "taeglich (HKMA Daily Monetary Statistics; der Schlussstand steht am Abend desselben Tages in "
                       "Hongkong in der API, beobachtet am 2026-12-23 um 12:08 UTC)",
        "revidiert": False,
    }}
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
