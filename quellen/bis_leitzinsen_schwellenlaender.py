#!/usr/bin/env python3
"""BIS-Leitzinsen (WS_CBPOL): Anzahl Leitzinssenkungen und -erhoehungen in 13 Schwellenlaendern je Tag.

Gezaehlt wird am ersten Tag, an dem der neue Satz gilt (nie vor der Bekanntgabe). Jedes Land zaehlt erst ab dem Tag,
ab dem laut BIS-Dokumentation ein amtlicher Leitzins (kein Marktsatz) vorliegt. Technische Wechsel des Leitzinses
sind ausgenommen. Die Reihe endet am letzten Tag, bis zu dem ALLE Laender gemeldet sind (keine unvollstaendigen Tage).
Brasilien und Indien fehlen, weil sie eigene Quellen haben (brasilien_selic_entscheide, indien_rbi_repo_entscheide).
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

ID = "bis_leitzinsen_schwellenlaender"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
URL = "https://data.bis.org/static/bulk/WS_CBPOL_csv_flat.zip"
START = datetime.date(2001, 8, 10)
# Land -> erster Tag mit amtlichem Leitzins; Aenderungen zaehlen nur, wenn der Vorwert schon in diese Zeit faellt.
AB = {
    "CL": "2001-08-09", "CO": "2001-01-01", "CZ": "1998-01-01", "ID": "2005-07-05", "MX": "2008-01-21",
    "MY": "2004-04-26", "PE": "2003-09-05", "PH": "2001-01-01", "PL": "1998-02-26", "RO": "2003-01-06",
    "TH": "2000-05-23", "TR": "2002-02-20", "ZA": "2001-01-01",
}
# Wechsel des massgebenden Satzes, keine Zinsentscheide (BIS-Dokumentation).
TECHNISCH = {("ID", "2016-08-19"), ("TR", "2010-05-20")}
MINDEST = 0.1  # Prozentpunkte
MAX_ALTER = 21


def lade():
    req = urllib.request.Request(URL, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        z = zipfile.ZipFile(io.BytesIO(r.read()))
    saetze = {land: {} for land in AB}
    with z.open("WS_CBPOL_csv_flat.csv") as f:
        for d in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8")):
            land, wert = d["REF_AREA:Reference area"][:2], d["OBS_VALUE:Observation Value"]
            tag = d["TIME_PERIOD:Time period or range"]
            if land in AB and d["FREQ:Frequency"].startswith("D") and wert not in ("", "NaN") and tag >= AB[land]:
                saetze[land][tag] = float(wert)
    return saetze


def main():
    saetze = lade()
    fehlt = [land for land, m in saetze.items() if not m]
    if fehlt:
        raise SystemExit("Abruffehler: keine Werte fuer %s" % ", ".join(fehlt))
    land_alt, ende = min(((land, max(m)) for land, m in saetze.items()), key=lambda p: p[1])
    ende = datetime.date.fromisoformat(ende)
    if (datetime.datetime.now(datetime.timezone.utc).date() - ende).days > MAX_ALTER:
        raise SystemExit("Veraltet: %s nur bis %s gemeldet" % (land_alt, ende))
    zahl = {"senkungen": {}, "erhoehungen": {}}
    for land, m in saetze.items():
        tage = sorted(m)
        for vor, tag in zip(tage, tage[1:]):
            diff = m[tag] - m[vor]
            if abs(diff) >= MINDEST and (land, tag) not in TECHNISCH:
                ziel = zahl["senkungen" if diff < 0 else "erhoehungen"]
                ziel[tag] = ziel.get(tag, 0) + 1
    os.makedirs(OUT_DIR, exist_ok=True)
    meta, reihen = {}, {}
    alle_tage = [(START + datetime.timedelta(days=i)).isoformat() for i in range((ende - START).days + 1)]
    for reihe, je_tag in zahl.items():
        reihen[reihe] = [(tag, je_tag.get(tag, 0)) for tag in alle_tage]
        vorfassung.pruefe(os.path.join(OUT_DIR, reihe + ".csv.gz"), reihen[reihe], "%s:%s" % (ID, reihe))
    for reihe, werte in reihen.items():
        pfad = os.path.join(OUT_DIR, reihe + ".csv.gz")
        with open(pfad + ".tmp", "wb") as f:
            with gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0) as g:
                g.write(("datum,wert\n" + "".join("%s,%d\n" % p for p in werte)).encode("utf-8"))
        os.replace(pfad + ".tmp", pfad)
        meta[reihe] = {
            "einheit": "Anzahl Laender je Tag",
            "beschreibung": "Leitzins%s in 13 Schwellenlaendern (%s) am ersten Tag der Gueltigkeit; 0 = keine. "
                            "Laender treten ab Beginn ihres amtlichen Leitzinses ein: Tuerkei 2002, Rumaenien und "
                            "Peru 2003, Malaysia 2004, Indonesien 2005, Mexiko 2008. Quelle: BIS, central bank "
                            "policy rates, nach Angaben der nationalen Zentralbanken; Zaehlung durch den Scout, "
                            "nicht von der BIS geprueft." % (reihe, ", ".join(sorted(AB))),
            "quelle_url": URL,
            "verdichtung": "Anzahl Laender mit Aenderung ab 0.1 Prozentpunkten je Kalendertag",
            "verfuegbar_nach_tagen": 8,
            "publikation": "woechentlich: laut BIS-Dokumentation erscheinen die Tageswerte jeweils um die "
                           "Wochenmitte (bis.org/statistics/cbpol/cbpol_doc.pdf); die einzelnen Entscheide geben "
                           "die Zentralbanken selbst spaetestens am Tag der Gueltigkeit bekannt.",
            "revidiert": False,
            "status": "aktiv",
        }
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
