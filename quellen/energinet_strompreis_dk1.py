#!/usr/bin/env python3
"""Energinet Energi Data Service: Day-Ahead-Strompreis Westdaenemark (DK1), Tagesmittel in UTC.

Zwei Datensaetze desselben Herausgebers schliessen aneinander an:
- Elspotprices (Stundenwerte, 1999-07-01 bis 2025-09-30, eingestellt, aendert sich nicht mehr)
- DayAheadPrices (Viertelstundenwerte, ab 2025-10-01)
Der API-Leitfaden bittet, unveraenderte Daten nicht wiederholt abzurufen. Darum wird der
abgeschlossene Datensatz Elspotprices nur geholt, wenn sein Teil in der eigenen CSV fehlt.
Voller Neuabruf: Umgebungsvariable VOLLABRUF=1.
Nur vollstaendige UTC-Tage (24 Stunden bzw. 96 Viertelstunden); nichts wird aufgefuellt.
"""
import csv
import datetime
import gzip
import io
import json
import os
import time
import urllib.parse
import urllib.request

UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
BASIS = "https://api.energidataservice.dk/dataset/"
ID = "energinet_strompreis_dk1"
REIHE = "dk1_tagesmittel_eur"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ZIEL = os.path.join(ROOT, "data", "neu", ID)
CSV = os.path.join(ZIEL, REIHE + ".csv.gz")
# Letzter UTC-Tag, der ganz in Elspotprices liegt (Ende 2025-09-30 24:00 daenischer Zeit = 22 Uhr UTC)
ALT_ENDE = "2025-09-29"


def hole(datensatz, zeitspalte, preisspalte, start, ende):
    q = urllib.parse.urlencode({
        "start": start, "end": ende, "limit": 0,
        "columns": zeitspalte + "," + preisspalte,
        "filter": json.dumps({"PriceArea": ["DK1"]}),
    })
    req = urllib.request.Request(BASIS + datensatz + "?" + q, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        d = json.load(r)
    if d["total"] != len(d["records"]):
        raise RuntimeError("Antwort unvollstaendig: %s %s" % (datensatz, start))
    return [(x[zeitspalte], x[preisspalte]) for x in d["records"]]


def sammle(ziel, zeilen):
    for t, v in zeilen:
        if v is None:
            continue
        if t in ziel and ziel[t] != v:
            raise RuntimeError("Widerspruechliche Werte fuer %s" % t)
        ziel[t] = float(v)


def tagesmittel(werte):
    """Zeitstempel -> Tagesmittel; Uebergangstag darf Stunden und Viertelstunden mischen."""
    tage = {}
    for (t, dauer), v in werte.items():
        tage.setdefault(t[:10], []).append((dauer, v))
    aus = {}
    for d, l in tage.items():
        if sum(x for x, _ in l) == 1440:
            aus[d] = sum(x * v for x, v in l) / 1440
    return aus


def main():
    heute = datetime.datetime.now(datetime.timezone.utc).date()
    alt = {}
    if os.path.isfile(CSV) and os.environ.get("VOLLABRUF") != "1":
        with gzip.open(CSV, "rt", encoding="utf-8", newline="") as f:
            alt = {r["datum"]: r["wert"] for r in csv.DictReader(f) if r["datum"] <= ALT_ENDE}
    werte = {}
    if not alt or max(alt) != ALT_ENDE:
        alt = {}
        roh = {}
        # Eine einzige Anfrage: Jahresanfragen in kurzer Folge ergaben am 2026-12-23 HTTP 429.
        sammle(roh, hole("Elspotprices", "HourUTC", "SpotPriceEUR", "1999-07-01", "2025-10-01"))
    else:
        roh = {}
        sammle(roh, hole("Elspotprices", "HourUTC", "SpotPriceEUR", "2025-09-30", "2025-10-01"))
    for t, v in roh.items():
        werte[(t, 60)] = v
    neu = {}
    time.sleep(1)
    ende = heute + datetime.timedelta(days=2)
    sammle(neu, hole("DayAheadPrices", "TimeUTC", "DayAheadPriceEUR", "2025-10-01", ende.isoformat()))
    for t, v in neu.items():
        werte[(t, 15)] = v
    tage = {d: "%.4f" % v for d, v in tagesmittel(werte).items()}
    tage.update(alt)
    zeilen = [(d, tage[d]) for d in sorted(tage) if d <= heute.isoformat()]
    if len(zeilen) < 9000:
        raise RuntimeError("Zu wenige Tage: %d" % len(zeilen))
    puffer = io.StringIO()
    puffer.write("datum,wert\n")
    for d, v in zeilen:
        puffer.write("%s,%s\n" % (d, v))
    os.makedirs(ZIEL, exist_ok=True)
    with open(CSV + ".tmp", "wb") as f:
        with gzip.GzipFile(filename="", fileobj=f, mode="wb", mtime=0) as g:
            g.write(puffer.getvalue().encode("utf-8"))
    os.replace(CSV + ".tmp", CSV)
    meta = {REIHE: {
        "einheit": "EUR je MWh",
        "beschreibung": "Day-Ahead-Strompreis im Marktgebiet DK1 (Westdaenemark, Netzverbund mit Deutschland "
                        "und Norwegen). Quelle: Energinet (www.energidataservice.dk), Lizenz CC BY 4.0",
        "quelle_url": "https://www.energidataservice.dk/tso-electricity/DayAheadPrices "
                      "(bis 2025-09-30: /tso-electricity/Elspotprices)",
        "verdichtung": "Mittel der Stundenwerte (ab 2025-10-01 der Viertelstundenwerte) je UTC-Tag; "
                       "unvollstaendige Tage weggelassen",
        "verfuegbar_nach_tagen": 0,
        "publikation": "taeglich: Auktion am Vortag, Preise fuer den Folgetag erscheinen zwischen 13 und 14 Uhr "
                       "MEZ (Beschreibung des Datensatzes DayAheadPrices); die letzte UTC-Stunde des Tages stammt "
                       "aus der Auktion am selben Mittag",
        "revidiert": False,
    }}
    with open(os.path.join(ZIEL, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
