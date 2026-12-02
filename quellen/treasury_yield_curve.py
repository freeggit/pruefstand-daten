#!/usr/bin/env python3
import csv
import gzip
import io
import json
import os
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date

ID = "treasury_yield_curve"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(__file__), "..", "data", "neu", ID)
# Seit Ende Nov. 2026 liefert home.treasury.gov den alten CSV-Pfad nicht mehr (404,
# Website-Umbau). Gleiche Werte (H.15/CMT aus der Treasury-Par-Kurve) ueber FRED.
BASE = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=%s"
TENOR_TO_FRED = {
    "1 Mo": "DGS1MO", "3 Mo": "DGS3MO", "6 Mo": "DGS6MO", "1 Yr": "DGS1",
    "2 Yr": "DGS2", "3 Yr": "DGS3", "5 Yr": "DGS5", "7 Yr": "DGS7",
    "10 Yr": "DGS10", "20 Yr": "DGS20", "30 Yr": "DGS30",
}
QUELLE_URL = "https://fred.stlouisfed.org/series/DGS1MO (Treasury Par Yield Curve via FRED/H.15)"

# "10 Yr" wird als eigene Reihe ausgeschlossen (Dublette zu FRED DGS10, bereits im
# Indikatorraum U2), bleibt aber intern fuer die Berechnung von "niveau"/"steilheit" erhalten.
EXCLUDE_TENORS = {"10 Yr"}

TENOR_TO_ID = {
    "1 Mo": "m1", "1.5 Month": "m1_5", "2 Mo": "m2", "3 Mo": "m3",
    "4 Mo": "m4", "6 Mo": "m6", "1 Yr": "y1", "2 Yr": "y2",
    "3 Yr": "y3", "5 Yr": "y5", "7 Yr": "y7", "10 Yr": "y10",
    "20 Yr": "y20", "30 Yr": "y30",
}

# Zusatz 3 (Redundanz begrenzen): Zinskurve auf 3 Reihen verdichten. Bei der
# US-Kurve liegen "niveau" (10J, DGS10) und "steilheit" (10J-2J, T10Y2Y) schon
# im Spiegel main (K6) -- daher bleibt dort nur "kurz" aktiv, der Rest ruhend.
KURZ_TENOR = "1 Mo"
NIVEAU_TENOR = "10 Yr"
STEIL_KURZ_TENOR = "2 Yr"


def fetch_tenor(fred_id, attempts=3):
    req = urllib.request.Request(BASE % fred_id, headers={"User-Agent": UA})
    last_exc = None
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                text = resp.read().decode("utf-8-sig")
            break
        except Exception as exc:
            last_exc = exc
            if attempt < attempts - 1:
                time.sleep(2 * (attempt + 1))
    else:
        raise RuntimeError("%s nach %d Versuchen fehlgeschlagen: %s" % (fred_id, attempts, last_exc))
    rows = list(csv.reader(io.StringIO(text)))
    out = {}
    for r in rows[1:]:
        if len(r) < 2 or not r[0]:
            continue
        v = r[1].strip()
        if v in ("", "."):
            continue
        if r[0] < "1990-01-01":
            continue
        if fred_id == "DGS30" and "2002-02-19" <= r[0] <= "2006-02-08":
            # Treasury publizierte die 30J-Rendite in dieser Zeit nicht;
            # FRED-Werte dort nicht uebernehmen (wie bisherige Treasury-Quelle).
            continue
        out[r[0]] = float(v)
    if not out:
        raise RuntimeError("%s: keine Werte" % fred_id)
    return out


def fetch_all():
    combined = {}
    failed = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(fetch_tenor, f): t for t, f in TENOR_TO_FRED.items()}
        for fut in as_completed(futures):
            tenor = futures[fut]
            try:
                combined[tenor] = fut.result()
            except Exception as exc:
                failed.append((tenor, exc))
    if failed:
        # Kein Teilergebnis schreiben: bestehende Dateien bleiben unveraendert.
        raise RuntimeError(
            "Abruf unvollstaendig, %d Laufzeit(en) fehlgeschlagen: %s"
            % (len(failed), ", ".join("%s (%s)" % (t, e) for t, e in failed))
        )
    return combined


def write_csv(reihe_id, series):
    dates = sorted(series.keys())
    if len(dates) < 500 or dates[0] > "2015-12-31":
        return None
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, "%s.csv.gz" % reihe_id)
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        w = io.TextIOWrapper(gz, encoding="utf-8")
        w.write("datum,wert\n")
        for d in dates:
            w.write("%s,%s\n" % (d, series[d]))
        w.flush()
    with open(path, "wb") as f:
        f.write(buf.getvalue())
    return dates[0], dates[-1], len(dates)


def diff_series(a, b):
    common = sorted(set(a) & set(b))
    return {d: a[d] - b[d] for d in common}


def main():
    combined = fetch_all()
    os.makedirs(OUT_DIR, exist_ok=True)
    written = {}
    meta = {}

    for tenor, series in combined.items():
        reihe_id = TENOR_TO_ID.get(tenor)
        if reihe_id is None or tenor in EXCLUDE_TENORS:
            continue
        result = write_csv(reihe_id, series)
        if result is None:
            continue
        first, last, n = result
        written[reihe_id] = (tenor, first, last, n)
        meta[reihe_id] = {
            "einheit": "Prozent p.a.",
            "beschreibung": "US-Treasury Par-Zinsstrukturkurve, Laufzeit %s (CMT, taeglicher Schlusswert)" % tenor,
            "quelle_url": QUELLE_URL,
            "verdichtung": "keine (bereits taeglicher Einzelwert)",
            "publikation": 'taeglich (Daily Treasury Par Yield Curve Rates, Veroeffentlichung am selben Geschaeftstagabend; Abruf ueber FRED am Folgetag)',
            "verfuegbar_nach_tagen": 1,
            "revidiert": False,
            "status": "ruhend",
        }

    # Zusatz 3: verdichtete 3 Reihen. "niveau" und "steilheit" sind bei der
    # US-Kurve Dubletten zu main (DGS10, T10Y2Y) -> ruhend; nur "kurz" aktiv.
    niveau = combined.get(NIVEAU_TENOR, {})
    kurz_basis = combined.get(KURZ_TENOR, {})
    steil = diff_series(niveau, combined.get(STEIL_KURZ_TENOR, {}))

    for reihe_id, series, status, beschr in (
        ("niveau", niveau, "ruhend",
         "US-Treasury Zinsniveau, 10 Jahre (Dublette FRED DGS10 in main, hier ruhend)"),
        ("steilheit", steil, "ruhend",
         "US-Treasury Zinskurve Steilheit, 10J minus 2J (Dublette FRED T10Y2Y in main, hier ruhend)"),
        ("kurz", kurz_basis, "aktiv",
         "US-Treasury kurzes Ende der Zinskurve, Laufzeit 1 Mo (CMT, taeglicher Schlusswert)"),
    ):
        result = write_csv(reihe_id, series)
        if result is None:
            continue
        first, last, n = result
        written[reihe_id] = (reihe_id, first, last, n)
        meta[reihe_id] = {
            "einheit": "Prozent p.a." if reihe_id != "steilheit" else "Prozentpunkte",
            "beschreibung": beschr,
            "quelle_url": QUELLE_URL,
            "verdichtung": "keine (Differenz zweier taeglicher Einzelwerte)" if reihe_id == "steilheit" else "keine (bereits taeglicher Einzelwert)",
            "publikation": 'taeglich (Daily Treasury Par Yield Curve Rates, Veroeffentlichung am selben Geschaeftstagabend; Abruf ueber FRED am Folgetag)',
            "verfuegbar_nach_tagen": 1,
            "revidiert": False,
            "status": status,
        }

    with open(os.path.join(OUT_DIR, "meta.json"), "w") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False, sort_keys=True)
    for reihe_id, (tenor, first, last, n) in sorted(written.items()):
        print("OK %s (%s): %s..%s, %d Werte [%s]" % (reihe_id, tenor, first, last, n, meta[reihe_id]["status"]))


if __name__ == "__main__":
    main()
