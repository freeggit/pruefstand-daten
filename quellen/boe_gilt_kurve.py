#!/usr/bin/env python3
"""Bank of England: Nominale Zinskurve britischer Staatsanleihen (GLC, Spot-/Nullkupon).

Verdichtet nach Zusatz 3 auf drei Reihen: niveau (10 J.), steilheit (10 J. minus 2 J.),
kurz (1 Jahr, da 3 Monate im Archiv nur lueckenhaft).
Quelle: Archiv glcnominalddata.zip (ab 2.1.1979) plus latest-yield-curve-data.zip
(laufender Monat). Nur Standardbibliothek.
"""
import datetime
import gzip
import io
import json
import os
import re
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

ID = "boe_gilt_kurve"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
BASE = "https://www.bankofengland.co.uk/-/media/boe/files/statistics/yield-curves/"
ARCHIV = BASE + "glcnominalddata.zip"
AKTUELL = BASE + "latest-yield-curve-data.zip"
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
RNS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def holen(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def spalte(ref):
    s = re.match(r"[A-Z]+", ref).group(0)
    n = 0
    for ch in s:
        n = n * 26 + (ord(ch) - 64)
    return n


def blatt_lesen(xz, name):
    """Liefert {datum: {laufzeit: wert}} fuer das Blatt mit diesem Namen."""
    wb = ET.fromstring(xz.read("xl/workbook.xml"))
    rels = ET.fromstring(xz.read("xl/_rels/workbook.xml.rels"))
    ziel = {r.get("Id"): r.get("Target") for r in rels}
    pfad = None
    for sh in wb.iter(NS + "sheet"):
        if sh.get("name", "").strip().lower().replace("nominal ", "") == name:
            t = ziel[sh.get(RNS + "id")]
            pfad = "xl/" + t.lstrip("/").replace("xl/", "", 1) if not t.startswith("/xl/") else t.lstrip("/")
    if pfad is None:
        return {}
    kopf = {}
    daten = {}
    for _, el in ET.iterparse(xz.open(pfad)):
        if el.tag != NS + "row":
            continue
        r = int(el.get("r"))
        zellen = {}
        for c in el.findall(NS + "c"):
            v = c.find(NS + "v")
            if v is None or c.get("t") in ("s", "str", "inlineStr"):
                continue
            try:
                zellen[spalte(c.get("r"))] = float(v.text)
            except (TypeError, ValueError):
                pass
        if r == 4:
            kopf = {k: v for k, v in zellen.items() if k > 1}
        elif r > 4 and 1 in zellen and kopf:
            d = (datetime.date(1899, 12, 30) + datetime.timedelta(days=int(zellen[1]))).isoformat()
            werte = {kopf[k]: v for k, v in zellen.items() if k in kopf}
            if werte:
                daten[d] = werte
        el.clear()
    return daten


def aus_zip(inhalt, muster):
    spot, kurz = {}, {}
    z = zipfile.ZipFile(io.BytesIO(inhalt))
    for n in sorted(z.namelist()):
        if not re.search(muster, n, re.I) or not n.lower().endswith(".xlsx"):
            continue
        xz = zipfile.ZipFile(io.BytesIO(z.read(n)))
        spot.update(blatt_lesen(xz, "4. spot curve"))
    return spot, kurz


def gz_schreiben(pfad, zeilen):
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        gz.write(b"datum,wert\n")
        for d, v in zeilen:
            gz.write(("%s,%s\n" % (d, repr(round(v, 6)))).encode())
    with open(pfad, "wb") as f:
        f.write(buf.getvalue())


def main():
    spot, kurz = aus_zip(holen(ARCHIV), r"nominal daily")
    s2, k2 = aus_zip(holen(AKTUELL), r"nominal daily")
    spot.update(s2)
    kurz.update(k2)
    niveau, steil, kz = [], [], []
    for d in sorted(spot):
        w = spot[d]
        if 10.0 in w:
            niveau.append((d, w[10.0]))
            if 2.0 in w:
                steil.append((d, w[10.0] - w[2.0]))
    # kurz: 3 Monate sind im Archiv nur lueckenhaft vorhanden (1979-1994 unter 6 % der Tage),
    # darum nach Zusatz 3 «sonst 1 Jahr»: Spotzins 1 Jahr aus dem Blatt «spot curve».
    for d in sorted(spot):
        if 1.0 in spot[d]:
            kz.append((d, spot[d][1.0]))
    os.makedirs(OUT_DIR, exist_ok=True)
    reihen = {"niveau": niveau, "steilheit": steil, "kurz_1j": kz}
    for name, z in reihen.items():
        if not z:
            raise SystemExit("keine Daten fuer " + name)
        gz_schreiben(os.path.join(OUT_DIR, name + ".csv.gz"), z)
    pub = ("taeglich: Die Bank of England aktualisiert die GLC-Zinskurven werktaeglich mit einem "
           "Werktag Verzug (latest-yield-curve-data.zip, Seite Statistics > Yield curves).")
    meta = {
        "niveau": {"einheit": "Prozent", "beschreibung": "UK-Staatsanleihen, Nullkupon-Spotzins 10 Jahre (BoE GLC nominal)",
                   "quelle_url": ARCHIV, "verdichtung": "keine (Tageswert)", "verfuegbar_nach_tagen": 1,
                   "publikation": pub, "revidiert": False, "status": "aktiv"},
        "steilheit": {"einheit": "Prozentpunkte", "beschreibung": "UK-Staatsanleihen, Spotzins 10 Jahre minus 2 Jahre (BoE GLC nominal)",
                      "quelle_url": ARCHIV, "verdichtung": "keine (Tageswert, Differenz gleicher Tag)", "verfuegbar_nach_tagen": 1,
                      "publikation": pub, "revidiert": False, "status": "aktiv"},
        "kurz_1j": {"einheit": "Prozent", "beschreibung": "UK-Staatsanleihen, Spotzins 1 Jahr (BoE GLC nominal; 3 Monate nur lueckenhaft verfuegbar)",
                    "quelle_url": ARCHIV, "verdichtung": "keine (Tageswert)", "verfuegbar_nach_tagen": 1,
                    "publikation": pub, "revidiert": False, "status": "aktiv"},
    }
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)
    for n, z in reihen.items():
        print(n, len(z), z[0], z[-1])


if __name__ == "__main__":
    main()
