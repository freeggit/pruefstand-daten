#!/usr/bin/env python3
"""AMF (Frankreich): oeffentliche Netto-Leerverkaufspositionen (EU-Verordnung 236/2012), Tageszaehlung.

Quelle: data.gouv.fr, Datensatz «Historique des positions courtes nettes sur actions rendues publiques depuis
le 1er Novembre 2012» (Licence Ouverte 2.0). Die Datensatz-API nennt die aktuelle CSV-Datei (Dateiname mit
Zeitstempel, darum jedes Mal ueber die API aufloesen). Eine Anfrage fuer die API, eine fuer die CSV.
Spalten: Halter; LEI; Emittent; Ratio; ISIN; Date de debut position; Date de debut de publication position;
Date de fin de publication position.

Datum = «Date de debut de publication position» (Tag, an dem die AMF die Position veroeffentlicht hat), nicht
das Positionsdatum; damit ist der Wert am Datum oeffentlich (verfuegbar_nach_tagen 1 fuer den Abendstand).
Reihen:
- meldungen: Anzahl veroeffentlichter Positionsmeldungen je Publikationstag (alle Schwellen, inklusive
  Unterschreiten von 0,5 %), exakte Doppelzeilen entfernt.
- neue_positionen: Anzahl Meldungen, mit denen ein Halter (LEI, sonst Name) in einem Emittenten (ISIN) erstmals
  oder nach Unterschreiten von 0,5 % wieder mindestens 0,5 % erreicht (Reihenfolge Publikationstag, dann
  Positionsdatum).
0 an Kalendertagen ohne Meldung, vom ersten bis zum letzten Publikationstag. Nur Standardbibliothek.
"""
import csv
import datetime
import gzip
import io
import json
import os
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vorfassung  # noqa: E402

ID = "amf_positions_courtes_frankreich"
API = "https://www.data.gouv.fr/api/1/datasets/62738e33f1be79935d3e5553/"
SEITE = "https://www.data.gouv.fr/datasets/62738e33f1be79935d3e5553"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)


def hole(url):
    """Bis zu drei Versuche bei abgebrochener Verbindung (data.gouv.fr ist von hier zeitweise unstabil);
    HTTP-Fehler wie 403 oder 429 werden nicht wiederholt."""
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for versuch in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        except urllib.error.HTTPError:
            raise
        except (urllib.error.URLError, ConnectionError, TimeoutError):
            if versuch == 2:
                raise
            time.sleep(10)


def gzip_write(path, rows):
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, mtime=0) as g:
        g.write(b"datum,wert\n")
        for d, v in rows:
            g.write(("%s,%d\n" % (d, v)).encode())
    with open(path, "wb") as f:
        f.write(buf.getvalue())


def main():
    ds = json.loads(hole(API).decode("utf-8"))
    csvs = [r for r in ds.get("resources", []) if (r.get("format") or "").lower() == "csv"]
    if not csvs:
        raise SystemExit("keine CSV-Ressource im Datensatz gefunden")
    url = csvs[0]["url"]
    roh = hole(url).decode("utf-8-sig")
    zeilen = list(csv.reader(io.StringIO(roh), delimiter=";"))
    kopf = [k.strip().lower() for k in zeilen[0]]
    if len(kopf) < 8 or "ratio" not in kopf[3] or "publication" not in kopf[6]:
        raise SystemExit("unerwarteter Kopf: %r" % zeilen[0])
    eintraege = set()
    for z in zeilen[1:]:
        if len(z) < 8:
            continue
        try:
            dpub = datetime.date.fromisoformat(z[6].strip())
            dpos = datetime.date.fromisoformat(z[5].strip())
            p = float(z[3].replace(",", "."))
        except ValueError:
            continue
        halter = z[1].strip() or z[0].strip()
        eintraege.add((dpub, dpos, halter, z[4].strip(), p))
    if len(eintraege) < 10000:
        raise SystemExit("zu wenige Meldungen (%d), Abruf unvollstaendig" % len(eintraege))

    zaehl, neu, letzte_p = {}, {}, {}
    for dpub, dpos, h, i, p in sorted(eintraege):
        zaehl[dpub] = zaehl.get(dpub, 0) + 1
        vor = letzte_p.get((h, i))
        if p >= 0.5 and (vor is None or vor < 0.5):
            neu[dpub] = neu.get(dpub, 0) + 1
        letzte_p[(h, i)] = p

    heute = datetime.datetime.now(datetime.timezone.utc).date()
    erste = min(zaehl)
    letzte = min(max(zaehl), heute)
    r_meld, r_neu = [], []
    d = erste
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
        "verfuegbar_nach_tagen": 1,
        "publikation": "taeglich: Datum ist der Publikationstag der AMF (Spalte 'Date de debut de publication "
                       "position'); Meldepflicht bis 15:30 Uhr des folgenden Handelstags (Art. 9 Abs. 2 VO (EU) "
                       "236/2012), die AMF veroeffentlicht am selben Tag; die Datei auf data.gouv.fr wird "
                       "werktaeglich neu erzeugt (Dateiname mit Zeitstempel). 1 Tag deckt den Dateistand ab.",
        "revidiert": "nein: Einzelmeldungen mit festem Publikationstag; neue Meldungen kommen hinzu. Exakte "
                     "Doppelzeilen werden entfernt.",
    }
    meta = {
        "meldungen": dict(gemein, beschreibung="Anzahl von der AMF veroeffentlichter Netto-Leerverkaufsmeldungen "
                          "in franzoesischen Aktien je Publikationstag (Schwellen 0,5 % und je 0,1 % darueber sowie "
                          "Unterschreiten von 0,5 %), Doppel entfernt",
                          verdichtung="Anzahl Meldungen je Kalendertag (Publikationstag), 0 an Tagen ohne Meldung"),
        "neue_positionen": dict(gemein, beschreibung="Anzahl veroeffentlichter Meldungen, mit denen ein Halter in "
                                "einer franzoesischen Aktie erstmals oder nach Unterschreiten wieder 0,5 % netto "
                                "leer verkauft ist",
                                verdichtung="Anzahl neuer Positionen je Kalendertag (Publikationstag), 0 an Tagen ohne"),
    }
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)
    print("%s: %d Meldungen, %s bis %s (%s)" % (ID, len(eintraege), erste, letzte, url))


if __name__ == "__main__":
    main()
