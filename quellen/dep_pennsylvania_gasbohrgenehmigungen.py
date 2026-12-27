#!/usr/bin/env python3
"""Pennsylvania DEP (Umweltbehoerde): Anzahl neuer Bohrgenehmigungen fuer unkonventionelle Gasbohrungen
(Marcellus, Utica) je Genehmigungstag, ab 2008.
Quelle: oeffentlicher Bericht «Permits Issued Detail» (SSRS), CSV-Ausgabe, ohne Login/Schluessel. Der Server bietet nur http.
Zaehlt je AUTHORIZATION_ID einmal: APPLICATION_TYPE NEW, UNCONVENTIONAL, Genehmigungsart «Drill & Operate Well Permit»
(ohne Vertiefung, Umbau, Neubohrung, Verlaengerung, Aenderung). Tage ohne Genehmigung = 0.
Die Reihe endet 3 Tage vor dem Abruf (Erfassungsverzug), damit keine vorlaeufigen Nullen entstehen.
Ein Abruffehler erscheint nie als Daten: unvollstaendige Antworten brechen ab."""
import csv
import datetime as dt
import gzip
import io
import json
import os
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vorfassung  # noqa: E402

ID = "dep_pennsylvania_gasbohrgenehmigungen"
REIHE = "genehmigungen_unkonventionell"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
URL = ("http://cedatareporting.pa.gov/ReportServer?/Public/DEP/OG/SSRS/Permits_Issued_Detail"
       "&rs:Command=Render&rs:Format=CSV&P_START_DATE=%s&P_END_DATE=%s")
SEITE = "https://www.pa.gov/agencies/dep/data-and-tools/reports/oil-and-gas-reports"
ARTEN = {"Drill & Operate Well Permit", "Drill & Operate Well Permit (Unconventional)"}
FELDER = {"PERMIT_ISSUED_DATE", "APPLICATION_TYPE", "AUTH_TYPE_DESCRIPTION", "UNCONVENTIONAL", "AUTHORIZATION_ID"}
D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
START = dt.date(2008, 1, 1)
VERZUG = 3


def datum(s):
    m, d, y = s.split()[0].split("/")
    return dt.date(int(y), int(m), int(d))


def hole(von, bis):
    url = URL % (von.strftime("%m/%d/%Y"), bis.strftime("%m/%d/%Y"))
    for versuch in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                text = r.read().decode("utf-8-sig")
            break
        except urllib.error.HTTPError:
            raise
        except OSError:
            if versuch == 2:
                raise
            time.sleep(3)
    zeilen = list(csv.DictReader(io.StringIO(text, newline="")))
    if not zeilen or not FELDER <= set(zeilen[0]):
        raise SystemExit("Abruffehler: Bericht %s bis %s leer oder ohne Felder" % (von, bis))
    for z in zeilen:
        if not z["AUTHORIZATION_ID"] or not von <= datum(z["PERMIT_ISSUED_DATE"]) <= bis:
            raise SystemExit("Abruffehler: Bericht %s bis %s unvollstaendig" % (von, bis))
    return zeilen


def main():
    ende = dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=VERZUG)
    # Zeitraeume zu zwei Jahren, hoechstens zwei Anfragen gleichzeitig
    spannen = [(dt.date(j, 1, 1), min(dt.date(j + 1, 12, 31), ende)) for j in range(START.year, ende.year + 1, 2)]
    with ThreadPoolExecutor(2) as pool:
        teile = list(pool.map(lambda s: hole(*s), spannen))
    tage = {}
    for z in (z for teil in teile for z in teil):
        if (z["APPLICATION_TYPE"] == "NEW" and z["UNCONVENTIONAL"] == "Unconventional"
                and z["AUTH_TYPE_DESCRIPTION"] in ARTEN):
            t = datum(z["PERMIT_ISSUED_DATE"])
            i = z["AUTHORIZATION_ID"]
            tage[i] = min(t, tage.get(i, t))
    if len(tage) < 24000:
        raise SystemExit("Abruffehler: zu wenige Genehmigungen (%d)" % len(tage))
    zahl = {}
    for t in tage.values():
        zahl[t] = zahl.get(t, 0) + 1
    zeilen, t = [], START
    while t <= ende:
        zeilen.append((t.isoformat(), zahl.get(t, 0)))
        t += dt.timedelta(days=1)
    os.makedirs(D, exist_ok=True)
    pfad = os.path.join(D, REIHE + ".csv.gz")
    vorfassung.pruefe(pfad, zeilen, ID + ":" + REIHE, art="ereignis")
    with open(pfad, "wb") as f:
        f.write(gzip.compress(("datum,wert\n" + "".join("%s,%d\n" % z for z in zeilen)).encode(), mtime=0))
    meta = {REIHE: {
        "einheit": "Genehmigungen je Tag",
        "beschreibung": "Anzahl neuer Bohrgenehmigungen fuer unkonventionelle Bohrungen (fast nur Schiefergas, Marcellus und Utica) in Pennsylvania nach Genehmigungstag; ohne Verlaengerungen, Aenderungen, Vertiefungen und Umbauten; 0 an Tagen ohne Genehmigung. Quelle: Pennsylvania Department of Environmental Protection, Bericht Permits Issued Detail.",
        "quelle_url": SEITE,
        "verdichtung": "Summe je Genehmigungstag",
        "verfuegbar_nach_tagen": VERZUG,
        "publikation": "taeglich: interaktiver Bericht der Behoerde direkt aus deren Datenbank; SkyTruth (frack.skytruth.org) beschreibt die taegliche Uebernahme aus demselben Bericht. Die Behoerde nennt keinen Verzug; 3 Tage sind eine Reserve fuer die Erfassung, keine belegte Frist.",
        "revidiert": False}}
    with open(os.path.join(D, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
