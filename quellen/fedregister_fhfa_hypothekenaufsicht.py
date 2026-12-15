#!/usr/bin/env python3
"""Federal Register: taegliche Anzahl Rules, Proposed Rules und Notices (federal-housing-finance-agency).

Mechanismus: Regeln und Bekanntmachungen der FHFA (Aufsicht und Konservator von Fannie Mae, Freddie Mac und den Federal Home Loan Banks: Eigenkapitalregeln, Kreditlimiten, Gebuehren) veraendern die Bedingungen der US-Hypothekenfinanzierung und treffen Banken und Immobilien (XLF, XLRE) kurzfristig gegenueber dem Weltindex.
"""
import datetime
import gzip
import io
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fr_inkrementell  # noqa: E402  (13.10.2026: nur Vorjahr und laufendes Jahr abfragen)

ID = "fedregister_fhfa_hypothekenaufsicht"
BASE = "https://www.federalregister.gov/api/v1/documents.json"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(__file__), "..", "data", "neu", ID)
START_YEAR = 2008
START_DAY = datetime.date(2008, 7, 30)  # Gruendung FHFA (Housing and Economic Recovery Act, 30.7.2008)
AGENCIES = ['federal-housing-finance-agency']
TYPES = ['RULE', 'PRORULE', 'NOTICE']


def fetch_json(url, retries=3):
    fr_inkrementell.pause()
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and attempt < retries - 1:
                time.sleep(2 * (attempt + 1))
                continue
            raise
    raise RuntimeError("unreachable")


def fetch_year_counts(year, counts):
    for typ in TYPES:
        _fetch(year, counts, typ)


def _fetch(year, counts, typ):
    page = 1
    per_page = 1000
    while True:
        params = [("conditions[agencies][]", a) for a in AGENCIES]
        params += [
            ("conditions[type][]", typ),
            ("conditions[publication_date][year]", str(year)),
            ("per_page", str(per_page)),
            ("page", str(page)),
            ("fields[]", "publication_date"),
            ("order", "oldest"),
        ]
        url = BASE + "?" + urllib.parse.urlencode(params)
        data = fetch_json(url)
        results = data.get("results", [])
        for r in results:
            d = r.get("publication_date")
            if not d:
                continue
            counts[d] = counts.get(d, 0) + 1
        total_pages = data.get("total_pages", 1)
        if not results and page < total_pages:
            # Vorschlaege 17/20 (Reto, 7.11.2026): leere Seite vor der letzten = Abruffehler, nicht Ende
            raise SystemExit("Abruffehler %s: leere Seite %d von %d; bisherige Datei bleibt" % (ID, page, total_pages))
        if page >= total_pages or not results:
            break
        page += 1


def gzip_write(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        text = io.TextIOWrapper(gz, encoding="utf-8", newline="")
        text.write("datum,wert\n")
        for d, v in rows:
            text.write("%s,%s\n" % (d, v))
        text.flush()
    with open(path, "wb") as f:
        f.write(buf.getvalue())


def main():
    current_year = datetime.date.today().year
    alt, jahre = fr_inkrementell.plan(os.path.join(OUT_DIR, "anzahl.csv.gz"), START_YEAR, current_year)
    counts = dict(alt)
    for year in jahre:
        fetch_year_counts(year, counts)

    if not counts:
        raise RuntimeError("keine Dokumente gefunden")

    first_day = START_DAY
    # Zaehlreihe bis gestern (UTC): Tage ohne FHFA-Dokument sind echte Nullen; der laufende Tag
    # erst, wenn ein Dokument vorliegt (Ausgabe erscheint ~06:00 ET), keine Zeilen in der Zukunft
    gestern = datetime.datetime.now(datetime.timezone.utc).date() - datetime.timedelta(days=1)
    last_day = max(max(datetime.date.fromisoformat(d) for d in counts), gestern)
    rows = []
    d = first_day
    while d <= last_day:
        iso = d.isoformat()
        rows.append((iso, counts.get(iso, 0)))
        d += datetime.timedelta(days=1)

    os.makedirs(OUT_DIR, exist_ok=True)
    gzip_write(os.path.join(OUT_DIR, "anzahl.csv.gz"), rows)

    meta = {
        "anzahl": {
            "einheit": "Anzahl Dokumente",
            "beschreibung": "Taegliche Anzahl im Federal Register veroeffentlichter Dokumente (RULE,PRORULE,NOTICE) von der Federal Housing Finance Agency, 0 an Tagen ohne Veroeffentlichung. Beginn 2008-07-30 (Gruendung der FHFA).",
            "quelle_url": "https://www.federalregister.gov/api/v1/documents.json?conditions%5Bagencies%5D%5B%5D=federal-housing-finance-agency",
            "verdichtung": "Anzahl Treffer je Kalendertag (Publikationsdatum)",
            "publikation": (
                "taeglich (Federal Register erscheint an jedem US-Bankarbeitstag; "
                "Dokument gilt an seinem gedruckten Publikationsdatum als oeffentlich)"
            ),
            "verfuegbar_nach_tagen": 0,
            "revidiert": False,
        }
    }
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
