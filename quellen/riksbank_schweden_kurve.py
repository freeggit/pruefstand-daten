"""Sveriges Riksbank (SWEA-API): Zinskurve schwedischer Staatspapiere, verdichtet nach Zusatz 3.

niveau    = Staatsanleihe 10 Jahre (SEGVB10YC), ab 1987
steilheit = 10 Jahre minus 2 Jahre (SEGVB2YC), nur Tage mit beiden Werten
kurz      = Staatsschatzwechsel 3 Monate (SETB3MBENCH), ab 1983
Offene API ohne Login/Schluessel (anonym, Ratenlimit), https://developer.api.riksbank.se.
Nur Standardbibliothek. Holt jedes Mal die ganze Historie.
"""
import gzip
import io
import json
import os
import time
import urllib.request

ID = "riksbank_schweden_kurve"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
BASE = "https://api.riksbank.se/swea/v1/Observations/%s/1980-01-01"
SERIEN = {"10": "SEGVB10YC", "2": "SEGVB2YC", "3m": "SETB3MBENCH"}


def holen(sid):
    req = urllib.request.Request(BASE % sid, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        daten = json.loads(r.read().decode("utf-8"))
    werte = {}
    for o in daten:
        d, v = o.get("date"), o.get("value")
        if not d or v is None or len(d) < 10:
            continue
        werte[d[:10]] = float(v)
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
    s = {}
    for k, v in SERIEN.items():
        s[k] = holen(v)
        time.sleep(2)
    niveau = sorted(s["10"].items())
    steil = [(d, s["10"][d] - s["2"][d]) for d in sorted(s["10"]) if d in s["2"]]
    kurz = sorted(s["3m"].items())
    reihen = {"niveau": niveau, "steilheit": steil, "kurz": kurz}
    os.makedirs(OUT_DIR, exist_ok=True)
    for name, z in reihen.items():
        if not z:
            raise SystemExit("keine Daten fuer " + name)
        gz_schreiben(os.path.join(OUT_DIR, name + ".csv.gz"), z)
    pub = ("taeglich: Die Riksbank veroeffentlicht die Marktzinsen (Staatsanleihen, Staatsschatzwechsel) "
           "bankwerktaeglich in der SWEA-Datenbank, in der Regel am Abend des Handelstags bzw. am folgenden "
           "Morgen (riksbank.se, Interest rates and exchange rates, 'published daily'); darum 1 Tag.")
    q = BASE
    meta = {
        "niveau": {"einheit": "Prozent", "beschreibung": "Schweden, Rendite der 10-jaehrigen Staatsanleihe (Riksbank SEGVB10YC)",
                   "quelle_url": q % SERIEN["10"], "verdichtung": "keine (Tageswert)", "verfuegbar_nach_tagen": 1,
                   "publikation": pub, "revidiert": False, "status": "aktiv"},
        "steilheit": {"einheit": "Prozentpunkte", "beschreibung": "Schweden, Staatsanleihe 10 Jahre minus 2 Jahre (Riksbank SEGVB10YC - SEGVB2YC)",
                      "quelle_url": q % SERIEN["2"], "verdichtung": "keine (Tageswert, Differenz gleicher Tag)", "verfuegbar_nach_tagen": 1,
                      "publikation": pub, "revidiert": False, "status": "aktiv"},
        "kurz": {"einheit": "Prozent", "beschreibung": "Schweden, Rendite Staatsschatzwechsel 3 Monate (Riksbank SETB3MBENCH)",
                 "quelle_url": q % SERIEN["3m"], "verdichtung": "keine (Tageswert)", "verfuegbar_nach_tagen": 1,
                 "publikation": pub, "revidiert": False, "status": "aktiv"},
    }
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)
    for n, z in reihen.items():
        print(n, len(z), z[0][0], z[-1][0])


if __name__ == "__main__":
    main()
