"""EZB (offene SDMX-API): Nullkupon-Zinskurve aller Staatsanleihen des Euroraums, verdichtet nach Zusatz 3.

niveau    = 10 Jahre
steilheit = 10 Jahre minus 2 Jahre, nur Tage mit beiden Werten
kurz      = 3 Monate
Erst ab 2007-07-09: die EZB veroeffentlicht die Kurven seit 2007-07-10 (Pressemitteilung);
fruehere Werte wurden nachtraeglich berechnet und waren damals nicht oeffentlich.
Bedingungen: freie Weiterverwendung der ESZB-Statistik mit Quellenangabe. Quelle: EZB.
Nur Standardbibliothek. Holt jedes Mal die ganze Historie in einer Anfrage.
"""
import csv
import gzip
import io
import json
import os
import urllib.request

ID = "ecb_kurve_euroraum"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
URL = ("https://data-api.ecb.europa.eu/service/data/YC/B.U2.EUR.4F.G_N_C.SV_C_YM.SR_10Y+SR_2Y+SR_3M"
       "?startPeriod=2007-07-09&format=csvdata&detail=dataonly")
START = "2007-07-09"


def holen():
    req = urllib.request.Request(URL, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        text = r.read().decode("utf-8-sig")
    s = {"SR_10Y": {}, "SR_2Y": {}, "SR_3M": {}}
    for z in csv.DictReader(io.StringIO(text)):
        if z["OBS_VALUE"] and z["TIME_PERIOD"] >= START:
            s[z["KEY"].rsplit(".", 1)[1]][z["TIME_PERIOD"]] = float(z["OBS_VALUE"])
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
        "niveau": sorted(s["SR_10Y"].items()),
        "steilheit": [(d, s["SR_10Y"][d] - s["SR_2Y"][d]) for d in sorted(s["SR_10Y"]) if d in s["SR_2Y"]],
        "kurz": sorted(s["SR_3M"].items()),
    }
    for name, z in reihen.items():
        if len(z) < 500:
            raise SystemExit("zu wenig Daten fuer " + name)
    os.makedirs(OUT_DIR, exist_ok=True)
    for name, z in reihen.items():
        gz_schreiben(os.path.join(OUT_DIR, name + ".csv.gz"), z)
    pub = ("taeglich: 'published on the ECB's website every TARGET working day at 12 noon', auf Basis der "
           "Schlusspreise des Vortags (EZB-Pressemitteilung 10.7.2007), also am folgenden Bankwerktag; darum 1 Tag.")
    basis = "Euroraum, alle Staatsanleihen (alle Ratings), Nullkupon-Rendite "
    text = {
        "niveau": ("Prozent", basis + "10 Jahre (EZB, Svensson-Modell)", "keine (Tageswert)"),
        "steilheit": ("Prozentpunkte", basis + "10 Jahre minus 2 Jahre", "keine (Tageswert, Differenz gleicher Tag)"),
        "kurz": ("Prozent", basis + "3 Monate", "keine (Tageswert)"),
    }
    meta = {n: {"einheit": e, "beschreibung": b, "quelle_url": URL, "verdichtung": v, "verfuegbar_nach_tagen": 1,
                "publikation": pub, "revidiert": False, "status": "aktiv"} for n, (e, b, v) in text.items()}
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)
    for n, z in reihen.items():
        print(n, len(z), z[0][0], z[-1][0])


if __name__ == "__main__":
    main()
