#!/usr/bin/env python3
"""EIA Short-Term Energy Outlook (STEO): 1 am Tag der monatlichen Veroeffentlichung, sonst 0, ab 2005-01-01.

Quelle: Archivseite https://www.eia.gov/outlooks/steo/outlook.php (Ausgabe und «Release Date» je Monat ab 1997),
fuer das laufende Jahr zusaetzlich der amtliche Terminplan release_schedule.php; er hat Vorrang.
Beginn 2005: Ab dann folgen die Termine der veroeffentlichten Regel (Dienstag nach dem ersten Donnerstag, bei Feiertag
Mittwoch); vorher schwanken sie, eine Ankuendigung im Voraus ist nicht belegt (Zusatz 5).
"""
import datetime
import gzip
import io
import json
import os
import re
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vorfassung  # noqa: E402

ID = "eia_steo_veroeffentlichung_termine"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
ARCHIV = "https://www.eia.gov/outlooks/steo/outlook.php"
PLAN = "https://www.eia.gov/outlooks/steo/release_schedule.php"
BEGINN = datetime.date(2005, 1, 1)
MONATE = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]
# Belegte Fehler der Archivtabelle: Ausgabe -> (Tag in der Tabelle, richtiger Tag). Nur wenn die Tabelle noch
# den falschen Tag nennt, wird ersetzt.
D = datetime.date
KORREKTUR = {
    (2008, 11): (D(2008, 11, 15), D(2008, 11, 12)),  # Tabelle: Samstag. Bericht nov08.pdf: «November 12, 2008 Release»
    (2012, 1): (D(2012, 1, 11), D(2012, 1, 10)),     # Bericht jan12.pdf: «January 10, 2012 Release»
    (2017, 11): (D(2017, 11, 14), D(2017, 11, 7)),   # PDF erstellt 6.11.; EIA-Wochenbericht vom 8.11. zitiert ihn
    (2020, 5): (D(2020, 5, 11), D(2020, 5, 12)),     # PDF erstellt 12.5.; Meldungen S&P und ICIS vom 12.5.2020
    (2026, 12): (D(2026, 12, 7), D(2026, 12, 8)),    # Terminplan und Startseite: December 8, 2026
}


def hole(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def termine(text):
    """{(Jahr, Monat): Tag} aus den Tabellenzeilen «Monat Jahr | MM/TT/JJJJ»."""
    aus = {}
    muster = r"<td[^>]*>\s*(%s)\s+(\d{4})\s*</td>\s*<td[^>]*>\s*(\d{1,2})/(\d{1,2})/(\d{4})\b" % "|".join(MONATE)
    for name, jahr, m, t, j in re.findall(muster, text):
        k = (int(jahr), MONATE.index(name) + 1)
        d = D(int(j), int(m), int(t))
        if aus.get(k, d) != d:
            raise SystemExit("Abruffehler %s: zwei Termine fuer %d-%02d; bisherige Datei bleibt" % ((ID,) + k))
        aus[k] = d
    return aus


def main():
    heute = datetime.datetime.now(datetime.timezone.utc).date()
    tage = {k: d for k, d in termine(hole(ARCHIV)).items() if k[0] >= BEGINN.year}
    for k, (falsch, richtig) in KORREKTUR.items():
        if tage.get(k) == falsch:
            tage[k] = richtig
    plan = termine(hole(PLAN))
    if not plan:
        raise SystemExit("Abruffehler %s: Terminplan ohne Termine; bisherige Datei bleibt" % ID)
    tage.update({k: d for k, d in plan.items() if k[0] >= BEGINN.year})
    # Jeder Monat bis zum Vormonat muss genau einen Termin im eigenen Monat haben.
    j, m = BEGINN.year, 1
    while (j, m) < (heute.year, heute.month):
        d = tage.get((j, m))
        if d is None or (d.year, d.month) != (j, m) or d.weekday() > 4:
            raise SystemExit("Abruffehler %s: Termin %d-%02d fehlt oder unplausibel (%s); bisherige Datei bleibt"
                             % (ID, j, m, d))
        j, m = (j, m + 1) if m < 12 else (j + 1, 1)
    ereignis = {d for d in tage.values() if BEGINN <= d <= heute}
    zeilen = [(BEGINN + datetime.timedelta(i), 0) for i in range((heute - BEGINN).days + 1)]
    zeilen = [(d, 1 if d in ereignis else 0) for d, _ in zeilen]
    pfad = os.path.join(OUT_DIR, "steo.csv.gz")
    vorfassung.pruefe(pfad, zeilen, ID + ":steo")
    os.makedirs(OUT_DIR, exist_ok=True)
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        gz.write(("datum,wert\n" + "".join("%s,%d\n" % (d.isoformat(), v) for d, v in zeilen)).encode("utf-8"))
    with open(pfad, "wb") as f:
        f.write(buf.getvalue())
    meta = {"steo": {
        "einheit": "Indikator (0/1)",
        "beschreibung": "1 am Veroeffentlichungstag des monatlichen Short-Term Energy Outlook der EIA "
                        "(Prognosen zu Oel, Gas, Strom), sonst 0, je Kalendertag ab 2005-01-01",
        "quelle_url": ARCHIV + " und " + PLAN,
        "verdichtung": "keine (ein Termin je Monat)",
        "publikation": "taeglich (Terminplan der EIA im Voraus: Dienstag nach dem ersten Donnerstag, Ausgabe 12:00 bis "
                       "12:15 Uhr New Yorker Zeit, " + PLAN + ")",
        "verfuegbar_nach_tagen": 0,
        "revidiert": False,
    }}
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
