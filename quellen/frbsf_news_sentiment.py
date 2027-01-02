#!/usr/bin/env python3
"""San Francisco Fed, Daily News Sentiment Index: Stimmung der Wirtschaftsmeldungen in 24 US-Zeitungen, ab 1980.
KANDIDAT: Nutzungsbedingungen und Revision offen (siehe katalog.json)."""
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

ID = "frbsf_news_sentiment"
URL = "https://www.frbsf.org/wp-content/uploads/news_sentiment_data.xlsx"


def main():
    blatt = zipfile.ZipFile(io.BytesIO(holen(URL))).read("xl/worksheets/sheet2.xml").decode()
    zellen = re.findall(r'<c r="A(\d+)"[^>]*><v>([\d.]+)</v></c><c r="B(\d+)"[^>]*><v>([-\d.Ee]+)</v>', blatt)
    null = datetime.date(1899, 12, 30)
    z = [((null + datetime.timedelta(int(a))).isoformat(), float(b)) for n, a, m, b in zellen if n == m and n != "1"]
    if len(z) < 17000 or z[0][0] != "1980-01-01" or any(a[0] >= b[0] for a, b in zip(z, z[1:])):
        raise SystemExit("unerwarteter Aufbau: %d Werte" % len(z))
    schreiben("stimmung", z, {
        "einheit": "Index", "quelle_url": URL, "verdichtung": "keine (Tageswert)",
        "beschreibung": "San Francisco Fed, Daily News Sentiment Index (nachlaufend gewichtetes Mittel); hoeher = besser",
        "verfuegbar_nach_tagen": 8, "revidiert": True, "status": "aktiv",
        "publikation": "woechentlich: laut Quelle woechentliche Nachfuehrung, am 28.12.2026 (Montag) bis 27.12.2026"})


if __name__ == "__main__":
    main()
