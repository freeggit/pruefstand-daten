"""Boersenfeiertage Tokio: volle Schliesstage der Tokioter Boerse an Wochentagen ab 1990.

schliesstage = 1 an einem Montag bis Freitag, an dem die Boerse geschlossen ist: gesetzlicher Feiertag oder
Ersatzfeiertag laut amtlicher Liste des Kabinettsbueros (syukujitsu.csv, inkl. einmaliger Feiertage) oder
2. Januar, 3. Januar, 31. Dezember (Regel der Boerse, jpx.co.jp Market Holidays). Sonst 0, auch an Wochenenden.
Beginn 1990-01-01: ab da gilt die Regel 31.12. bis 3.1.; frueher schloss die Boerse um Neujahr laenger, das genaue
Jahr des Wechsels ist nicht belegt. Ungeplante Ausfaelle (z.B. 1.10.2020) zaehlen nicht, sie waren nicht bekannt.
Nur Standardbibliothek, eine Anfrage.
"""
import csv
import datetime
import gzip
import io
import json
import os
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vorfassung  # noqa: E402

ID = "japan_boersenfeiertage"
REIHE = "schliesstage"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
URL = "https://www8.cao.go.jp/chosei/shukujitsu/syukujitsu.csv"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
START = datetime.date(1990, 1, 1)
TAG = datetime.timedelta(days=1)


def main():
    heute = datetime.datetime.now(datetime.timezone.utc).date()
    req = urllib.request.Request(URL, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        text = r.read().decode("cp932")
    frei = set()
    for z in list(csv.reader(io.StringIO(text)))[1:]:
        if z:
            frei.add(datetime.datetime.strptime(z[0], "%Y/%m/%d").date())
    for jahr in range(START.year, heute.year + 1):
        n = sum(1 for d in frei if d.year == jahr)
        if not 13 <= n <= 25:
            raise SystemExit("Abruffehler: Jahr %d mit %d Feiertagen" % (jahr, n))
    reihe, d = [], START
    while d <= heute:
        zu = d in frei or (d.month, d.day) in ((1, 2), (1, 3), (12, 31))
        reihe.append((d.isoformat(), 1 if zu and d.weekday() < 5 else 0))
        d += TAG
    pfad = os.path.join(OUT_DIR, REIHE + ".csv.gz")
    vorfassung.pruefe(pfad, reihe, ID + ":" + REIHE, art="ereignis")
    os.makedirs(OUT_DIR, exist_ok=True)
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        gz.write(b"datum,wert\n")
        for t, v in reihe:
            gz.write(("%s,%d\n" % (t, v)).encode())
    with open(pfad, "wb") as f:
        f.write(buf.getvalue())
    meta = {REIHE: {
        "einheit": "0/1",
        "beschreibung": "1 = Tokioter Boerse an einem Wochentag wegen Feiertag oder Jahreswechsel geschlossen; sonst 0",
        "quelle_url": URL,
        "verdichtung": "keine (Kalender)",
        "verfuegbar_nach_tagen": 0,
        "publikation": "taeglich: Termine im Voraus bekannt; das Kabinettsbuero fuehrt die Feiertage des Folgejahrs "
                       "in der Liste, einmalige Feiertage werden vorab per Gesetz bestimmt.",
        "revidiert": False,
        "status": "aktiv",
    }}
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)
    print(REIHE, len(reihe), reihe[0], reihe[-1], "Schliesstage", sum(v for _, v in reihe))


if __name__ == "__main__":
    main()
