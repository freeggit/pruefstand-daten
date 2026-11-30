#!/usr/bin/env python3
"""Finanssivalvonta (FIN-FSA, Finnland): oeffentliche Netto-Leerverkaufspositionen (VO (EU) 236/2012), Tageszaehlung.

Quelle: Tabelle «Historic net short positions»
https://www.finanssivalvonta.fi/en/financial-market-participants/capital-markets/issuers-and-investors/short-positions/Historic-net-short-positions/
Die Seite laedt die Daten offen ohne Login ueber ihre DataTables-Schnittstelle
POST /api/shortselling/datatable/all (serverseitiges Blaettern). Das Skript fragt genau so an wie die Seite
(Spaltenangaben, start, length), in Seiten zu 1000 Zeilen.
Datum = Positionsdatum. Meldung bis 15:30 Uhr des folgenden Handelstags faellig, FIN-FSA aktualisiert die
Tabelle taeglich nach 10 und nach 17 Uhr; darum verfuegbar_nach_tagen 4 (Wochenende, wie fi_blankning_schweden).
Beginn 2012-11-01 (Inkrafttreten SSR); fruehere Einzelzeilen ausgelassen.
Reihen:
- meldungen: Anzahl oeffentlicher Meldungen je Positionsdatum (0,5 % und je 0,1 % darueber sowie Unterschreiten von 0,5 %).
- neue_positionen: Meldungen, mit denen ein Halter in einem Emittenten (ISIN) erstmals oder nach Unterschreiten
  wieder mindestens 0,5 % meldet.
0 an Kalendertagen ohne Meldung, bis hoechstens gestern (UTC). Nur Standardbibliothek.
"""
import datetime
import gzip
import io
import json
import os
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vorfassung  # noqa: E402

ID = "finfsa_shortselling_finnland"
SEITE = ("https://www.finanssivalvonta.fi/en/financial-market-participants/capital-markets/"
         "issuers-and-investors/short-positions/Historic-net-short-positions/")
API = "https://www.finanssivalvonta.fi/api/shortselling/datatable/all"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
BEGINN = datetime.date(2012, 11, 1)
SPALTEN = ["positionHolder", "issuerName", "isinCode", "netShortPositionInPercent", "positionDate"]
SEITE_N = 1000


def seite(start, draw):
    p = [("draw", str(draw))]
    for i, s in enumerate(SPALTEN):
        p.append(("columns[%d][data]" % i, s))
    p += [("start", str(start)), ("length", str(SEITE_N)), ("search[value]", ""),
          ("search[regex]", "false"), ("lang", "en")]
    body = urllib.parse.urlencode(p).encode()
    req = urllib.request.Request(API, data=body, headers={
        "User-Agent": UA, "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8"})
    with urllib.request.urlopen(req, timeout=30) as r:
        roh = r.read()
    try:
        return json.loads(roh)
    except ValueError:
        raise SystemExit("keine JSON-Antwort (Sperrseite der Web-Firewall?) bei start=%d" % start)


def gzip_write(path, rows):
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, mtime=0) as g:
        g.write(b"datum,wert\n")
        for d, v in rows:
            g.write(("%s,%d\n" % (d, v)).encode())
    with open(path, "wb") as f:
        f.write(buf.getvalue())


def main():
    erste = seite(0, 1)
    total = int(erste["recordsTotal"])
    daten = list(erste["data"])
    start, draw = SEITE_N, 2
    while start < total:
        time.sleep(1)
        daten += seite(start, draw)["data"]
        start += SEITE_N
        draw += 1
    if len(daten) < total or total < 8000:
        raise SystemExit("Abruf unvollstaendig: %d von %d" % (len(daten), total))

    meldungen = set()
    for x in daten:
        d = datetime.date.fromisoformat(x["positionDate"][:10])
        if d < BEGINN:
            continue
        p = x["netShortPositionInPercent"]
        p = 0.0 if p is None else float(p)
        meldungen.add((d, (x["positionHolder"] or "").strip().lower(), (x["isinCode"] or "").strip(), p))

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
        "publikation": "taeglich: Meldepflicht bis 15:30 Uhr des folgenden Handelstags nach Positionsdatum "
                       "(Art. 9 Abs. 2 VO (EU) 236/2012); FIN-FSA aktualisiert die Tabelle laut Seite taeglich nach "
                       "10 und nach 17 Uhr; 4 Tage decken Wochenende und Aktualisierungsstand ab",
        "revidiert": "nein: Einzelmeldungen mit Positionsdatum; verspaetete Meldungen koennen einen vergangenen "
                     "Tag nachtraeglich erhoehen.",
    }
    meta = {
        "meldungen": dict(gemein, beschreibung="Anzahl oeffentlicher Netto-Leerverkaufsmeldungen in finnischen Aktien "
                          "je Positionsdatum (Schwellen 0,5 % und je 0,1 % darueber sowie Unterschreiten von 0,5 %), "
                          "FIN-FSA Historic net short positions, Doppel entfernt",
                          verdichtung="Anzahl Meldungen je Kalendertag (Positionsdatum), 0 an Tagen ohne Meldung"),
        "neue_positionen": dict(gemein, beschreibung="Anzahl Meldungen, mit denen ein Halter in einer finnischen Aktie "
                                "erstmals oder nach Unterschreiten wieder 0,5 % netto leer verkauft ist",
                                verdichtung="Anzahl neuer Positionen je Kalendertag (Positionsdatum), 0 an Tagen ohne"),
    }
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)
    print("%s: %d Zeilen, %d Meldungen, %s bis %s" % (ID, total, len(meldungen), BEGINN, letzte))


if __name__ == "__main__":
    main()
