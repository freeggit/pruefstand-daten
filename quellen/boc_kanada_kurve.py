"""Bank of Canada (Valet-API): Zinskurve kanadischer Staatsanleihen, verdichtet nach Zusatz 3.

niveau    = Benchmark-Rendite 10 Jahre (BD.CDN.10YR.DQ.YLD)
steilheit = 10 Jahre minus 2 Jahre (BD.CDN.2YR.DQ.YLD), nur Tage mit beiden Werten
kurz      = Treasury Bill 3 Monate, Mittelkurs-Rendite (TB.CDN.90D.MID)
Offene API ohne Login/Schluessel, Bedingungen https://www.bankofcanada.ca/terms/.
Nur Standardbibliothek. Holt jedes Mal die ganze Historie.
"""
import csv
import gzip
import io
import json
import os
import urllib.request

ID = "boc_kanada_kurve"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
BASE = "https://www.bankofcanada.ca/valet/observations/%s/csv"
SERIEN = {"10": "BD.CDN.10YR.DQ.YLD", "2": "BD.CDN.2YR.DQ.YLD", "3m": "TB.CDN.90D.MID"}


def holen(sid):
    req = urllib.request.Request(BASE % sid, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        text = r.read().decode("utf-8-sig")
    teil = text.split('"OBSERVATIONS"', 1)[1]
    werte = {}
    for row in csv.reader(io.StringIO(teil.strip())):
        if len(row) < 2 or row[0] == "date":
            continue
        d, v = row[0].strip(), row[1].strip()
        if len(d) != 10 or not v:
            continue
        try:
            werte[d] = float(v)
        except ValueError:
            continue
    return werte


def gz_schreiben(pfad, zeilen):
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        gz.write(b"datum,wert\n")
        for d, v in zeilen:
            gz.write(("%s,%s\n" % (d, repr(round(v, 6)))).encode())
    with open(pfad, "wb") as f:
        f.write(buf.getvalue())


def main():
    s = {k: holen(v) for k, v in SERIEN.items()}
    niveau = sorted(s["10"].items())
    steil = [(d, s["10"][d] - s["2"][d]) for d in sorted(s["10"]) if d in s["2"]]
    kurz = sorted(s["3m"].items())
    reihen = {"niveau": niveau, "steilheit": steil, "kurz": kurz}
    os.makedirs(OUT_DIR, exist_ok=True)
    for name, z in reihen.items():
        if not z:
            raise SystemExit("keine Daten fuer " + name)
        gz_schreiben(os.path.join(OUT_DIR, name + ".csv.gz"), z)
    pub = ("taeglich: Die Bank of Canada veroeffentlicht die Benchmark-Renditen und T-Bill-Renditen "
           "werktaeglich in der Valet-API (Frequenz 'Business daily'), in der Regel am Abend des Handelstags "
           "bzw. am folgenden Morgen; darum 1 Tag.")
    q = "https://www.bankofcanada.ca/valet/observations/%s/csv"
    meta = {
        "niveau": {"einheit": "Prozent", "beschreibung": "Kanada, Rendite der 10-jaehrigen Benchmark-Staatsanleihe (Bank of Canada)",
                   "quelle_url": q % SERIEN["10"], "verdichtung": "keine (Tageswert)", "verfuegbar_nach_tagen": 1,
                   "publikation": pub, "revidiert": False, "status": "aktiv"},
        "steilheit": {"einheit": "Prozentpunkte", "beschreibung": "Kanada, Benchmark-Rendite 10 Jahre minus 2 Jahre (Bank of Canada)",
                      "quelle_url": q % SERIEN["2"], "verdichtung": "keine (Tageswert, Differenz gleicher Tag)", "verfuegbar_nach_tagen": 1,
                      "publikation": pub, "revidiert": False, "status": "aktiv"},
        "kurz": {"einheit": "Prozent", "beschreibung": "Kanada, Rendite Treasury Bill 3 Monate, Mittelkurs (Bank of Canada)",
                 "quelle_url": q % SERIEN["3m"], "verdichtung": "keine (Tageswert)", "verfuegbar_nach_tagen": 1,
                 "publikation": pub, "revidiert": False, "status": "aktiv"},
    }
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)
    for n, z in reihen.items():
        print(n, len(z), z[0], z[-1])


if __name__ == "__main__":
    main()
