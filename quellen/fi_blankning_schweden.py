#!/usr/bin/env python3
"""Finansinspektionen (Schweden): oeffentliche Netto-Leerverkaufspositionen (EU-Verordnung 236/2012), Tageszaehlung.

Zwei Anfragen: Dateien «Historiska positioner» (GetHistFile) und «Aktuella positioner» (GetAktuellFile),
beide OpenDocument-Tabellen (.ods), offen ohne Login auf
https://www.fi.se/sv/vara-register/fis-marknadsregister/blankning/register/
Datum = Positionsdatum (Tag, an dem die Schwelle beruehrt wurde). Die Meldung an FI ist bis 15:30 Uhr
des folgenden Handelstags faellig und wird dann veroeffentlicht (Art. 9 Abs. 2 SSR); darum
verfuegbar_nach_tagen 4 (deckt Freitag -> Montag und den Aktualisierungsstand der Datei ab).
Beginn 2012-11-01 (Inkrafttreten der SSR); vier Einzelmeldungen davor (2010, 2012) ausgelassen.
Reihen:
- meldungen: Anzahl oeffentlicher Meldungen je Positionsdatum (alle Schwellen 0,5 % und je 0,1 % darueber,
  inklusive Unterschreiten von 0,5 %, Angabe «<0,5»).
- neue_positionen: Anzahl Meldungen, mit denen ein Halter (Name) in einem Emittenten (ISIN) erstmals oder nach
  einem Unterschreiten von 0,5 % wieder mindestens 0,5 % meldet.
0 an Kalendertagen ohne Meldung, bis hoechstens gestern (UTC). Nur Standardbibliothek.
"""
import datetime
import gzip
import io
import json
import os
import sys
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vorfassung  # noqa: E402

ID = "fi_blankning_schweden"
SEITE = "https://www.fi.se/sv/vara-register/fis-marknadsregister/blankning/register/"
DATEIEN = ["https://www.fi.se/BlankningsRegister/GetHistFile",
           "https://www.fi.se/BlankningsRegister/GetAktuellFile"]
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
BEGINN = datetime.date(2012, 11, 1)
T = "{urn:oasis:names:tc:opendocument:xmlns:table:1.0}"


def hole(url):
    # Der FI-Server leitet Anfragen mit «Accept-Encoding: identity» (urllib-Vorgabe) auf /sv/404/ um;
    # darum gzip anbieten und selbst entpacken.
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*", "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=30) as r:
        daten = r.read()
        if r.headers.get("Content-Encoding", "") == "gzip":
            daten = gzip.decompress(daten)
        return daten


def zeilen_ods(daten):
    root = ET.fromstring(zipfile.ZipFile(io.BytesIO(daten)).read("content.xml"))
    out = []
    for tr in root.iter(T + "table-row"):
        c = []
        for tc in tr.findall(T + "table-cell"):
            n = int(tc.get(T + "number-columns-repeated", "1"))
            c += ["".join(tc.itertext()).strip()] * min(n, 8)
            if len(c) >= 8:
                break
        if len(c) >= 5 and len(c[4]) == 10 and c[4][4] == "-" and c[4][7] == "-":
            out.append(c[:5])
    return out


def wert(p):
    p = p.replace(",", ".").replace(" ", "")
    if p.startswith("<"):
        return 0.0
    return float(p)


def gzip_write(path, rows):
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, mtime=0) as g:
        g.write(b"datum,wert\n")
        for d, v in rows:
            g.write(("%s,%d\n" % (d, v)).encode())
    with open(path, "wb") as f:
        f.write(buf.getvalue())


def main():
    meldungen = set()
    for url in DATEIEN:
        for halter, emittent, isin, p, d in zeilen_ods(hole(url)):
            d = datetime.date.fromisoformat(d)
            if d < BEGINN:
                continue
            meldungen.add((d, halter.lower(), isin, wert(p)))
    if len(meldungen) < 10000:
        raise SystemExit("zu wenige Meldungen (%d), Abruf unvollstaendig" % len(meldungen))

    zaehl, neu, letzte_p = {}, {}, {}
    for d, h, i, p in sorted(meldungen):
        zaehl[d] = zaehl.get(d, 0) + 1
        vor = letzte_p.get((h, i))
        if p >= 0.5 and (vor is None or vor < 0.5):
            neu[d] = neu.get(d, 0) + 1
        letzte_p[(h, i)] = p

    gestern = datetime.datetime.now(datetime.timezone.utc).date() - datetime.timedelta(days=1)
    letzte = min(max(zaehl), gestern)
    r_meld, r_neu = [], []
    d = BEGINN
    while d <= letzte:
        r_meld.append((d.isoformat(), zaehl.get(d, 0)))
        r_neu.append((d.isoformat(), neu.get(d, 0)))
        d += datetime.timedelta(days=1)

    os.makedirs(OUT_DIR, exist_ok=True)
    p_meld = os.path.join(OUT_DIR, "meldungen.csv.gz")
    p_neu = os.path.join(OUT_DIR, "neue_positionen.csv.gz")
    vorfassung.pruefe(p_meld, r_meld, ID + ":meldungen")
    vorfassung.pruefe(p_neu, r_neu, ID + ":neue_positionen")
    gzip_write(p_meld, r_meld)
    gzip_write(p_neu, r_neu)

    gemein = {
        "einheit": "Anzahl Meldungen",
        "quelle_url": SEITE,
        "verfuegbar_nach_tagen": 4,
        "publikation": "taeglich: Meldepflicht bis 15:30 Uhr des folgenden Handelstags nach Positionsdatum, "
                       "FI veroeffentlicht die Meldungen danach im Blankningsregister (Art. 9 Abs. 2 VO (EU) 236/2012); "
                       "4 Tage decken Wochenende und Aktualisierungsstand ab",
        "revidiert": "nein: Meldungen sind Einzelangaben mit Positionsdatum; Korrekturen stehen als Kommentar, "
                     "Emittenten nach Delisting bleiben im Register (geprueft: Oriflame, Nobina, Recipharm, SAS). "
                     "Verspaetete Meldungen koennen einen vergangenen Tag nachtraeglich erhoehen.",
    }
    meta = {
        "meldungen": dict(gemein, beschreibung="Anzahl oeffentlicher Netto-Leerverkaufsmeldungen in schwedischen Aktien "
                          "je Positionsdatum (Schwellen 0,5 % und je 0,1 % darueber sowie Unterschreiten von 0,5 %), "
                          "Dateien Historiska und Aktuella positioner, Doppel entfernt",
                          verdichtung="Anzahl Meldungen je Kalendertag (Positionsdatum), 0 an Tagen ohne Meldung"),
        "neue_positionen": dict(gemein, beschreibung="Anzahl Meldungen, mit denen ein Halter in einer schwedischen Aktie "
                                "erstmals oder nach Unterschreiten wieder 0,5 % netto leer verkauft ist",
                                verdichtung="Anzahl neuer Positionen je Kalendertag (Positionsdatum), 0 an Tagen ohne"),
    }
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)
    print("%s: %d Meldungen, %s bis %s" % (ID, len(meldungen), BEGINN, letzte))


if __name__ == "__main__":
    main()
