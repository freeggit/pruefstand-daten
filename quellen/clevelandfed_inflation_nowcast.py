#!/usr/bin/env python3
"""Cleveland Fed, Inflation Nowcasting: Schaetzung der US-Teuerung (CPI, Veraenderung zum Vormonat)
fuer den laufenden Kalendermonat, je Geschaeftstag. KANDIDAT: Nutzungsbedingungen offen (siehe katalog.json).

Je Zielmonat eine Grafik mit allen Tagesschaetzungen; genommen werden nur Tage, die im Zielmonat selbst liegen.
Beginn 2014-04-01: auf der Webseite steht die Schaetzung laut Economic Commentary 2023-06 erst seit Anfang 2014.
"""
import datetime
import gzip
import io
import json
import os
import re
import sys
import urllib.request
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vorfassung  # noqa: E402

UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"


def holen(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=30) as r:
        return r.read()


def schreiben(reihe, z, meta):
    """z = aufsteigende Liste (datum, wert). Datenordner fuer Tests ueber SCOUT_TESTORDNER umlenkbar."""
    ordner = os.environ.get("SCOUT_TESTORDNER") or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
    pfad = os.path.join(ordner, reihe + ".csv.gz")
    vorfassung.pruefe(pfad, z, ID + ":" + reihe, art="vorhanden")
    os.makedirs(ordner, exist_ok=True)
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        gz.write(b"datum,wert\n")
        for d, v in z:
            gz.write(("%s,%s\n" % (d, repr(round(v, 6)))).encode())
    with open(pfad, "wb") as f:
        f.write(buf.getvalue())
    with open(os.path.join(ordner, "meta.json"), "w", encoding="utf-8") as f:
        json.dump({reihe: meta}, f, ensure_ascii=False, indent=2, sort_keys=True)
    print(reihe, len(z), z[0], z[-1])

ID = "clevelandfed_inflation_nowcast"
URL = "https://www.clevelandfed.org/-/media/files/webcharts/inflationnowcasting/nowcast_month.json"
BEGINN = "2014-04-01"


def main():
    o = {}
    for x in json.loads(holen(URL)):
        jahr, monat = map(int, x["chart"]["subcaption"].split("-"))
        tage = [k["label"] for k in x["categories"][0]["category"] if k.get("vline") != "true"]
        werte = {k["seriesname"]: k["data"] for k in x["dataset"]}["CPI Inflation"]
        if len(tage) != len(werte):
            raise SystemExit("Tage und Werte passen nicht: %d-%02d" % (jahr, monat))
        for t, w in zip(tage, werte):
            if t not in w["tooltext"]:
                raise SystemExit("Tag %s passt nicht zum Wert" % t)
            if int(t[:2]) == monat and w["value"] != "":
                d = datetime.date(jahr, monat, int(t[3:])).isoformat()
                if d >= BEGINN:
                    o[d] = float(w["value"])
    z = sorted(o.items())
    if len(z) < 3000:
        raise SystemExit("zu wenige Werte: %d" % len(z))
    schreiben("cpi_laufender_monat", z, {
        "einheit": "Prozent zum Vormonat", "quelle_url": URL, "verdichtung": "keine (Tageswert)",
        "beschreibung": "Cleveland Fed, taegliche Schaetzung der US-Konsumentenpreise (CPI) fuer den laufenden Monat; "
                        "springt am Monatswechsel, weil der Zielmonat wechselt",
        "verfuegbar_nach_tagen": 0, "revidiert": False, "status": "aktiv",
        "publikation": "taeglich: laut Quelle jeden Geschaeftstag um etwa 10 Uhr Ostkuestenzeit"})


if __name__ == "__main__":
    main()
