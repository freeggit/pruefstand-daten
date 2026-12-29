"""Belgische Nationalbank (NBB.Stat, Datensatz IROLOBE2): Renditen belgischer Staatsanleihen (OLO), verdichtet
nach Zusatz 3.

niveau    = Referenzrendite 10 Jahre feste Restlaufzeit, ab 1993-12-01
steilheit = 10 Jahre minus 2 Jahre feste Restlaufzeit, nur Tage mit beiden Werten
Reihe «kurz» fehlt absichtlich: Die Schatzscheine (IRTRCERT, 3 Monate) haben seit 2018 viele Luecken.
Offene SDMX-Schnittstelle ohne Login/Schluessel. Nur Standardbibliothek. Holt jedes Mal die ganze Historie.
"""
import csv
import datetime
import gzip
import io
import json
import math
import os
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vorfassung  # noqa: E402

ID = "nbb_belgien_kurve"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
URL = "https://nsidisseminate-stat.nbb.be/rest/data/BE2,DF_IROLOBE2,1.0/D.10Y+2Y.F?detail=full"


def holen():
    req = urllib.request.Request(URL, headers={"User-Agent": UA, "Accept": "application/vnd.sdmx.data+csv"})
    with urllib.request.urlopen(req, timeout=30) as r:
        text = r.read().decode("utf-8-sig")
    s = {"10Y": {}, "2Y": {}}
    for z in csv.DictReader(io.StringIO(text)):
        if z["FREQ"] != "D" or z["IROLOBE2_TYPE"] != "F" or z["IROLOBE2_MATUR"] not in s:
            continue
        if z["OBS_STATUS"] != "A" or z["OBS_VALUE"] in ("", "NaN"):
            continue
        d = datetime.date.fromisoformat(z["TIME_PERIOD"]).isoformat()
        v = float(z["OBS_VALUE"])
        if not math.isfinite(v):
            continue
        if d in s[z["IROLOBE2_MATUR"]]:
            raise SystemExit("doppeltes Datum " + d)
        s[z["IROLOBE2_MATUR"]][d] = v
    return s


def gz_schreiben(pfad, zeilen):
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        gz.write(b"datum,wert\n")
        for d, v in zeilen:
            gz.write(("%s,%s\n" % (d, repr(round(v, 6)))).encode())
    with open(pfad, "wb") as f:
        f.write(buf.getvalue())


def main():
    s = holen()
    reihen = {
        "niveau": sorted(s["10Y"].items()),
        "steilheit": [(d, s["10Y"][d] - s["2Y"][d]) for d in sorted(s["10Y"]) if d in s["2Y"]],
    }
    for name, z in reihen.items():
        if len(z) < 8000:
            raise SystemExit("zu wenige Werte fuer %s: %d" % (name, len(z)))
        vorfassung.pruefe(os.path.join(OUT_DIR, name + ".csv.gz"), z, ID + ":" + name, art="vorhanden")
    os.makedirs(OUT_DIR, exist_ok=True)
    for name, z in reihen.items():
        gz_schreiben(os.path.join(OUT_DIR, name + ".csv.gz"), z)
    pub = ("taeglich: Die belgische Schuldenagentur haelt die Referenzpreise um etwa 14.30 Uhr fest und "
           "veroeffentlicht sie um etwa 15 Uhr (debtagency.be, Data & market info); die Nationalbank fuehrte am "
           "29.12.2026 abends bereits den Wert desselben Tages. 1 Tag als Reserve.")
    gemein = {"quelle_url": URL, "verfuegbar_nach_tagen": 1, "publikation": pub, "revidiert": False,
              "status": "aktiv"}
    meta = {
        "niveau": dict(gemein, einheit="Prozent", verdichtung="keine (Tageswert)",
                       beschreibung="Belgien, Referenzrendite der Staatsanleihen (OLO), 10 Jahre feste Restlaufzeit"),
        "steilheit": dict(gemein, einheit="Prozentpunkte", verdichtung="keine (Tageswert, Differenz gleicher Tag)",
                          beschreibung="Belgien, Staatsanleihen (OLO) 10 Jahre minus 2 Jahre feste Restlaufzeit"),
    }
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)
    for n, z in reihen.items():
        print(n, len(z), z[0], z[-1])


if __name__ == "__main__":
    main()
