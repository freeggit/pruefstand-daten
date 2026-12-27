#!/usr/bin/env python3
"""BSEE (US-Innenministerium): Anzahl genehmigter Bohrantraege (Application for Permit to Drill, APD) auf dem
US-Festlandsockel je Genehmigungstag, ab 2005.
Quelle: BSEE Data Center, APDRawData.zip, Tabelle mv_apd_main_all (eWell-Antraege, taeglich neu erstellt), ohne Login/Schluessel.
Datum = APD_STATUS_DT, Zeitpunkt der elektronischen Genehmigung. Nicht APD_APRV_DATE aus mv_apddata_all:
dort stehen teils muendliche Genehmigungen mit Datum vor der Einreichung (Rueckdatierung). Zaehlt Neubohrungen, Ablenkungen (Sidetrack) und Umgehungen (Bypass) mit Genehmigung,
keine geaenderten Antraege. Tage ohne Genehmigung = 0. Die Reihe endet am Tag vor dem Stand der Datei.
Beginn 2005, weil die eWell-Antraege erst seit April 2004 laufend online stehen (Punktgenauigkeit).
Ein Abruffehler erscheint nie als Daten: unvollstaendige Dateien brechen ab."""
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
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vorfassung  # noqa: E402

ID = "bsee_offshore_bohrgenehmigungen"
REIHE = "genehmigungen"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
URL = "https://www.data.bsee.gov/Well/Files/APDRawData.zip"
TABELLE = "mv_apd_main_all.txt"
D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
START = dt.date(2005, 1, 1)


def hole():
    for versuch in range(3):
        try:
            req = urllib.request.Request(URL, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        except urllib.error.HTTPError:
            raise
        except OSError:
            if versuch == 2:
                raise
            time.sleep(3)


def datum(s):
    m, d, y = s.split()[0].split("/")
    return dt.date(int(y), int(m), int(d))


def main():
    heute = dt.datetime.now(dt.timezone.utc).date()
    with zipfile.ZipFile(io.BytesIO(hole())) as z:
        info = [i for i in z.infolist() if i.filename.endswith(TABELLE)]
        if len(info) != 1:
            raise SystemExit("Abruffehler: Tabelle %s fehlt" % TABELLE)
        stand = dt.date(*info[0].date_time[:3])
        zeilen_roh = list(csv.DictReader(io.StringIO(z.read(info[0]).decode("latin-1"))))
    if len(zeilen_roh) < 20000 or not {"APD_STATUS_DT", "PERMIT_TYPE"} <= set(zeilen_roh[0]):
        raise SystemExit("Abruffehler: Tabelle unvollstaendig (%d Zeilen)" % len(zeilen_roh))
    ende = min(stand, heute) - dt.timedelta(days=1)
    zahl = {}
    for r in zeilen_roh:
        s = (r["APD_STATUS_DT"] or "").strip()
        if s and r["PERMIT_TYPE"] in ("New Well", "Sidetrack", "Bypass"):
            t = datum(s)
            zahl[t] = zahl.get(t, 0) + 1
    zeilen, t = [], START
    while t <= ende:
        zeilen.append((t.isoformat(), zahl.get(t, 0)))
        t += dt.timedelta(days=1)
    if sum(v for _, v in zeilen) < 6000:
        raise SystemExit("Abruffehler: zu wenige Genehmigungen")
    os.makedirs(D, exist_ok=True)
    pfad = os.path.join(D, REIHE + ".csv.gz")
    vorfassung.pruefe(pfad, zeilen, ID + ":" + REIHE, art="ereignis")
    with open(pfad, "wb") as f:
        f.write(gzip.compress(("datum,wert\n" + "".join("%s,%d\n" % z for z in zeilen)).encode(), mtime=0))
    meta = {REIHE: {
        "einheit": "Genehmigungen je Tag",
        "beschreibung": "Anzahl genehmigter Bohrantraege (APD: Neubohrung, Sidetrack, Bypass; ohne geaenderte Antraege) nach Zeitpunkt der elektronischen Genehmigung in eWell, auf dem US-Festlandsockel, fast nur Golf; 0 an Tagen ohne Genehmigung. Quelle: BSEE Data Center.",
        "quelle_url": URL,
        "verdichtung": "Summe je Genehmigungstag",
        "verfuegbar_nach_tagen": 2,
        "publikation": "taeglich: das BSEE Data Center (Seite Main/RawData.aspx) kennzeichnet die Datei als «Updated Daily», Neuaufbau rund 04:30 Ortszeit; 1 Tag plus 1 Tag Reserve. Beginn 2005, weil eWell-Antraege seit April 2004 online erfasst werden (Datensatzbeschreibung auf catalog.data.gov).",
        "revidiert": False}}
    with open(os.path.join(D, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
