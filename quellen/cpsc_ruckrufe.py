#!/usr/bin/env python3
import datetime
import gzip
import io
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

ID = "cpsc_ruckrufe"
BASE = "https://www.saferproducts.gov/RestWebServices/Recall"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(__file__), "..", "data", "neu", ID)
FIRST_YEAR = 1973  # Gruendungsjahr der CPSC, erste Faelle im API-Bestand


def fetch(url, tries=4):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            # Der Dienst meldet Stoerungen mit HTTP 200 und einem Fehlersatz
            # (RecallID 0, Title "Error retrieving Recalls: ...").
            if any(str(r.get("Title") or "").startswith("Error retrieving") for r in data or []):
                raise RuntimeError("Fehlersatz statt Daten: %s" % url)
            return data
        except urllib.error.HTTPError:
            if i == tries - 1:
                raise
            time.sleep(2 * (i + 1))
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(2 * (i + 1))


def fetch_range(start, end, tries=4):
    return fetch(BASE + "?" + urllib.parse.urlencode(
        {"format": "json", "RecallDateStart": start.isoformat(), "RecallDateEnd": end.isoformat()}
    ), tries) or []


def fetch_year(start, end):
    try:
        return fetch_range(start, end, tries=2)
    except Exception:
        # Einzelne Jahresabfragen scheitern dauerhaft, Halbjahre gehen.
        mid = datetime.date(start.year, 6, 30)
        if end <= mid:
            return fetch_range(start, end)
        return fetch_range(start, mid) + fetch_range(mid + datetime.timedelta(days=1), end)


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
    today = datetime.datetime.now(datetime.timezone.utc).date()
    counts = {}
    for year in range(FIRST_YEAR, today.year + 1):
        end = min(datetime.date(year, 12, 31), today)
        # Scheitert ein Jahr endgueltig, bricht das Skript ab und die alte Datei
        # bleibt stehen; ein uebersprungenes Jahr ergaebe falsche Nullen.
        data = fetch_year(datetime.date(year, 1, 1), end)
        for rec in data or []:
            rd = rec.get("RecallDate")
            if not rd or len(rd) < 10:
                continue
            iso = rd[:10]
            try:
                datetime.date.fromisoformat(iso)
            except ValueError:
                continue
            counts[iso] = counts.get(iso, 0) + 1

    if not counts:
        raise RuntimeError("keine Ruckrufe gefunden")

    first_day = min(datetime.date.fromisoformat(k) for k in counts)
    last_event = max(datetime.date.fromisoformat(k) for k in counts)
    last_day = min(max(last_event, today), today)

    rows = []
    cur = first_day
    while cur <= last_day:
        iso = cur.isoformat()
        rows.append((iso, counts.get(iso, 0)))
        cur += datetime.timedelta(days=1)

    os.makedirs(OUT_DIR, exist_ok=True)
    gzip_write(os.path.join(OUT_DIR, "ruckrufe.csv.gz"), rows)

    meta = {
        "ruckrufe": {
            "einheit": "Anzahl Ruckrufe",
            "beschreibung": (
                "Taegliche Anzahl von Produktrueckrufen der US-Verbraucherschutzbehoerde "
                "CPSC (Consumer Product Safety Commission, SaferProducts.gov RestWebService), "
                "Datum = RecallDate (Tag der oeffentlichen Bekanntgabe), 0 an Tagen ohne "
                "Ruckruf. Umfasst alle Produktkategorien (u.a. Spielzeug, Haushaltsgeraete, "
                "Sportartikel, Kinderausstattung) -- Mechanismus zyklischer/nichtzyklischer "
                "Konsum (XLY, XLP) und Produkthaftungsrisiko."
            ),
            "quelle_url": "https://www.saferproducts.gov/RestWebServices/Recall",
            "verdichtung": "Anzahl Ruckrufe je Kalendertag (RecallDate)",
            "publikation": (
                "taeglich: CPSC veroeffentlicht Ruckrufe am Tag der Bekanntgabe auf "
                "cpsc.gov/Recalls, das RecallDate der API entspricht diesem Tag "
                "(beobachtet: juengste Eintraege im Abruf lagen wenige Tage zurueck)"
            ),
            "verfuegbar_nach_tagen": 2,
            "revidiert": False,
        }
    }
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
