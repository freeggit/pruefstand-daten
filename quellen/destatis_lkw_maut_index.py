#!/usr/bin/env python3
"""Destatis: taeglicher Lkw-Maut-Fahrleistungsindex Deutschland, unbereinigt, ab 2008-01-01.

Quelle: Statistischer Bericht 42191 (xlsx, woechentlich donnerstags), Blatt «csv-42191-b01». Nur die Zeilen
«unbereinigt»: die kalender- und saisonbereinigten Werte werden bei jeder Lieferung neu geschaetzt (K4).
Eine Anfrage je Lauf; robots.txt verlangt 30 s Abstand zwischen Anfragen.
"""
import datetime
import gzip
import io
import json
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vorfassung  # noqa: E402

UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
ID = "destatis_lkw_maut_index"
REIHE = "index_unbereinigt"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "data", "neu", ID)
SEITE = ("https://www.destatis.de/DE/Themen/Branchen-Unternehmen/Industrie-Verarbeitendes-Gewerbe/"
         "Publikationen/Downloads-Konjunktur/statistischer-bericht-lkw-maut-fahrleistungsindex-5421901")
BLATT = "csv-42191-b01"
BEGINN = datetime.date(2008, 1, 1)
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
RID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def lies_blatt(roh):
    z = zipfile.ZipFile(io.BytesIO(roh))
    texte = ["".join(t.text or "" for t in si.iter(NS + "t"))
             for si in ET.fromstring(z.read("xl/sharedStrings.xml")).iter(NS + "si")]
    rid = [s.get(RID) for s in ET.fromstring(z.read("xl/workbook.xml")).iter(NS + "sheet")
           if s.get("name") == BLATT]
    if len(rid) != 1:
        raise SystemExit("Abruffehler: Blatt %s fehlt" % BLATT)
    ziel = [r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels")) if r.get("Id") == rid[0]][0]
    for row in ET.fromstring(z.read("xl/" + ziel)).iter(NS + "row"):
        zeile = {}
        for c in row.iter(NS + "c"):
            v = c.find(NS + "v")
            if v is not None:
                sp = re.match("[A-Z]+", c.get("r")).group()
                zeile[sp] = texte[int(v.text)].strip() if c.get("t") == "s" else v.text
        yield zeile


def main():
    req = urllib.request.Request(SEITE + ".xlsx?__blob=publicationFile", headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        roh = r.read()
    blatt = list(lies_blatt(roh))
    kopf = blatt[0]
    if (kopf.get("C"), kopf.get("F"), kopf.get("G")) != ("Datum", "Saisonbereinigung", "Indexwert"):
        raise SystemExit("Abruffehler: unerwarteter Spaltenkopf %s" % kopf)
    werte = {}
    for z in blatt[1:]:
        if z.get("F") != "unbereinigt":
            continue
        tag = datetime.date(1899, 12, 30) + datetime.timedelta(days=int(float(z["C"])))
        if tag in werte:
            raise SystemExit("Abruffehler: Tag %s doppelt" % tag)
        werte[tag] = float(z["G"])  # Sonderzeichen statt Zahl = Abbruch, nichts schaetzen
    zeilen = [(d.isoformat(), repr(round(werte[d], 4))) for d in sorted(werte)]
    if not werte or min(werte) != BEGINN or len(werte) != (max(werte) - BEGINN).days + 1:
        raise SystemExit("Abruffehler: Tagesreihe unvollstaendig (%d Werte)" % len(werte))
    pfad = os.path.join(OUT_DIR, REIHE + ".csv.gz")
    vorfassung.pruefe(pfad, zeilen, ID + ":" + REIHE, art="vorhanden")
    os.makedirs(OUT_DIR, exist_ok=True)
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", fileobj=buf, mode="wb", mtime=0) as gz:
        gz.write(("datum,wert\n" + "".join("%s,%s\n" % z for z in zeilen)).encode())
    with open(pfad + ".tmp", "wb") as f:
        f.write(buf.getvalue())
    os.replace(pfad + ".tmp", pfad)
    meta = {REIHE: {
        "einheit": "Index (2021=100)",
        "beschreibung": "Taeglicher Lkw-Maut-Fahrleistungsindex Deutschland, unbereinigt: Fahrleistung grosser Lkw "
                        "(mindestens vier Achsen) auf Bundesautobahnen. Quelle: Statistisches Bundesamt (Destatis), "
                        "Deutsche Bundesbank, Bundesamt fuer Logistik und Mobilitaet (BALM)",
        "quelle_url": SEITE + ".html",
        "verdichtung": "keine (Tageswerte der Quelle)",
        "verfuegbar_nach_tagen": 13,
        "publikation": "woechentlich: laut Destatis jeweils donnerstags, mit fuenf- bis zwoelftaegigem Abstand; "
                       "13 Tage als Reserve fuer Feiertage. Den Index gibt es oeffentlich erst seit 2018 (taeglich "
                       "spaeter), aeltere Werte waren damals nicht abrufbar.",
        "revidiert": "unbereinigte Werte: keine Revisionsregel gefunden; Umbasierungen skalieren die ganze Reihe",
        "status": "aktiv"}}
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    print("%s:%s %d Zeilen, %s bis %s" % (ID, REIHE, len(zeilen), zeilen[0][0], zeilen[-1][0]))


if __name__ == "__main__":
    main()
