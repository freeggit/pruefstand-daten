#!/usr/bin/env python3
"""USDA WASDE (World Agricultural Supply and Demand Estimates) Veroeffentlichungs-
tage: 1 am Tag der monatlichen Berichtsveroeffentlichung, sonst 0. usda.gov selbst
ist aus dieser Umgebung mit HTTP 403 gesperrt; die vollstaendige Terminliste seit
1973 kommt stattdessen vom amtlichen Nachfolgeportal der National Agricultural
Library, https://esmis.nal.usda.gov/publication/world-agricultural-supply-and-
demand-estimates (Economics, Statistics and Market Information System, andere
Domain als usda.gov, oeffentlich, kein Login, kein Schluessel; listet jeden
tatsaechlich erschienenen Bericht mit Datum, paginiert 10 je Seite). Die
Jahrestermine werden von USDA/OCE im Voraus als offizieller Freigabekalender
veroeffentlicht (siehe z.B. cmegroup.com-Uebersicht der 2026-Termine); die hier
verwendete ESMIS-Archivliste der tatsaechlichen Erscheinungstage ist die amtliche
Aufzeichnung dieser im Voraus bekannten Termine (Zusatz 5: keine Termine ohne
Beleg). Start 1973-09-17 (fruehester in ESMIS gelisteter WASDE-Bericht)."""
import datetime
import gzip
import io
import json
import os
import re
import time
import urllib.request

import sys  # noqa: E402
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vorfassung  # noqa: E402  (Vorschlaege 17/20 (Reto, 7.11.2026): Vorfassungspruefung bis 2020)

ID = "usda_wasde_veroeffentlichung"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(__file__), "..", "data", "neu", ID)
BASE_URL = "https://esmis.nal.usda.gov/publication/world-agricultural-supply-and-demand-estimates"
ROW_PAT = re.compile(
    r'headers="view-release-date-table-column" class="views-field views-field-release-date">'
    r'<time datetime="(\d{4}-\d{2}-\d{2})T'
)
MAX_PAGES = 90
WARTEN = (1, 3, 8, 15, 25)  # Sekunden zwischen den Versuchen je Seite
ERSTER = datetime.date(1973, 9, 17)  # fruehester in ESMIS gelisteter Bericht = Ende der Liste
# Korrektur 2.10.2026 (Datenaudit): Neuauflage eines schon erschienenen Berichts, kein eigener Termin.
# https://usda.gov/oce/commodity-markets/wasde/historical-revisions: "On December 14 2018, the December
# WASDE report ... was reposted to correct the forecast exports"; regulaerer Bericht am 11.12.2018.
KEIN_TERMIN = {datetime.date(2018, 12, 14)}


def daterange(start, end):
    d = start
    one = datetime.timedelta(days=1)
    while d <= end:
        yield d
        d += one


def fetch_page(page, versuch=0):
    url = BASE_URL if page == 0 else "%s?page=%d" % (BASE_URL, page)
    if versuch >= 2:  # Lernrunde 26.12.2026: eigene Adresse, damit nicht dieselbe zwischengespeicherte Antwort kommt
        url += "%sversuch=%d" % ("&" if page else "?", versuch)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8", "replace")


def fetch_all_dates():
    # Lernrunde 24.12.2026: Statt der verlangten Seite liefert das Archiv manchmal eine ohne neuen Termin (leer oder
    # nur der neuste Bericht); dann fehlte eine ganze Seite. Dieselbe Antwort kommt nach dem Listenende. Darum: Schluss
    # erst, wenn der frueheste Bericht (ERSTER) erreicht ist; vorher mehrere Versuche, dann Abruffehler.
    # Lernrunde 26.12.2026: sechs statt drei Versuche (WARTEN), weil 1 bis 3 s Abstand oft nicht reichten.
    dates = set()
    for page in range(MAX_PAGES):
        for versuch in range(len(WARTEN) + 1):
            found = {datetime.date.fromisoformat(s) for s in ROW_PAT.findall(fetch_page(page, versuch))}
            if found - dates:
                break
            if versuch < len(WARTEN):
                time.sleep(WARTEN[versuch])
        else:
            raise SystemExit("Abruffehler %s: Seite %d ohne neuen Termin vor dem Listenende; "
                             "bisherige Datei bleibt" % (ID, page))
        dates |= found
        if min(dates) <= ERSTER:
            return dates
        time.sleep(0.1)
    raise SystemExit("Abruffehler %s: Listenende nicht erreicht; bisherige Datei bleibt" % ID)


def gzip_write(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        t = io.TextIOWrapper(gz, encoding="utf-8", newline="")
        t.write("datum,wert\n")
        for d, v in rows:
            t.write("%s,%d\n" % (d.isoformat(), v))
        t.flush()
    with open(path, "wb") as f:
        f.write(buf.getvalue())


def main():
    end = datetime.datetime.now(datetime.timezone.utc).date()
    all_dates = fetch_all_dates() - KEIN_TERMIN
    start = min(all_dates)
    rows = [(d, 1 if d in all_dates else 0) for d in daterange(start, end)]
    vorfassung.pruefe(os.path.join(OUT_DIR, "wasde.csv.gz"), rows, ID + ":wasde")
    gzip_write(os.path.join(OUT_DIR, "wasde.csv.gz"), rows)

    meta = {
        "wasde": {
            "einheit": "Indikator (0/1)",
            "beschreibung": "1 am Veroeffentlichungstag des monatlichen USDA-WASDE-Berichts (World Agricultural Supply and Demand Estimates), sonst 0, fuer jeden Kalendertag ab %s bis heute. Termine aus der amtlichen ESMIS-Archivliste (National Agricultural Library) der tatsaechlich erschienenen Berichte." % start.isoformat(),
            "quelle_url": "https://esmis.nal.usda.gov/publication/world-agricultural-supply-and-demand-estimates (amtliches Archiv, National Agricultural Library) und https://www.usda.gov/oce/commodity/wasde/ (Urheber-Release, aus dieser Umgebung mit HTTP 403 gesperrt)",
            "verdichtung": "keine (ein Termin je Kalendertag, aus amtlichem Archiv uebernommen)",
            "publikation": "taeglich (Freigabekalender von USDA/OCE im Voraus je Jahr veroeffentlicht, z.B. https://www.cmegroup.com/articles/2026/understanding-major-usda-reports-in-2026.html; ESMIS-Archiv zeichnet die tatsaechlichen Erscheinungstage dieser im Voraus bekannten Termine auf)",
            "verfuegbar_nach_tagen": 0,
            "revidiert": False,
        },
    }
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
