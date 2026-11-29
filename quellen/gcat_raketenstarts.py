#!/usr/bin/env python3
"""GCAT (Jonathan McDowell, planet4589.org, CC-BY 4.0): orbitale Startversuche und
Fehlstarts je UTC-Kalendertag ab 4.10.1957. Nur Standardbibliothek."""
import datetime
import gzip
import io
import json
import os
import re
import urllib.request

ID = "gcat_raketenstarts"
URL = "https://planet4589.org/space/gcat/tsv/launch/launch.tsv"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
MON = {m: i + 1 for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())}


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", errors="replace")


def gzip_write(path, rows):
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        gz.write(("datum,wert\n" + "".join("%s,%s\n" % r for r in rows)).encode())
    with open(path, "wb") as f:
        f.write(buf.getvalue())


def parse_date(s):
    m = re.match(r"\s*(\d{4})\s+([A-Z][a-z]{2})\s+(\d{1,2})\b", s)
    if not m or m.group(2) not in MON:
        return None
    return datetime.date(int(m.group(1)), MON[m.group(2)], int(m.group(3)))


def main():
    text = fetch(URL)
    lines = text.splitlines()
    header = lines[0].lstrip("#").split("\t")
    i_date = header.index("Launch_Date")
    i_code = header.index("LaunchCode")
    upd = None
    starts, fails = {}, {}
    for l in lines[1:]:
        if l.startswith("#"):
            m = re.search(r"Updated\s+(\d{4})\s+([A-Z][a-z]{2})\s+(\d{1,2})", l)
            if m:
                upd = datetime.date(int(m.group(1)), MON[m.group(2)], int(m.group(3)))
            continue
        f = l.split("\t")
        if len(f) <= max(i_date, i_code):
            continue
        code = f[i_code].strip()
        if not code.startswith("O"):  # nur orbitale Startversuche
            continue
        d = parse_date(f[i_date])
        if d is None:
            continue
        starts[d] = starts.get(d, 0) + 1
        if code.startswith("OF"):
            fails[d] = fails.get(d, 0) + 1
    if upd is None or len(starts) < 1000:
        raise RuntimeError("GCAT: Kopf ohne Aktualisierungsdatum oder zu wenige Starts")
    today = datetime.datetime.now(datetime.timezone.utc).date()
    last = min(upd, today) - datetime.timedelta(days=1)  # nur vollstaendige Tage
    first = min(starts)
    os.makedirs(OUT_DIR, exist_ok=True)
    for name, cnt in (("orbitalstarts", starts), ("fehlstarts", fails)):
        rows, d = [], first
        while d <= last:
            rows.append((d.isoformat(), cnt.get(d, 0)))
            d += datetime.timedelta(days=1)
        gzip_write(os.path.join(OUT_DIR, name + ".csv.gz"), rows)
    pub = ("taeglich: Raketenstarts und ihr Ausgang sind oeffentliche Ereignisse, am Starttag "
           "gemeldet; GCAT wird laufend nachgefuehrt (Kopfzeile 'Updated', beim Test am "
           "29.11.2026 vom selben Tag). Zeitangaben in UTC; wegen spaeter UTC-Starts 1 Tag.")
    rev = ("selten: GCAT korrigiert Einzelangaben (z.B. Startzeit, Fehlstartcode) nachtraeglich; "
           "Starttag und Zahl der Starts sind Zaehlungen, keine Wirtschaftsstatistik")
    meta = {
        "orbitalstarts": {
            "einheit": "Anzahl Startversuche",
            "beschreibung": "Weltweite Anzahl orbitaler Startversuche je UTC-Tag (GCAT launch.tsv, LaunchCode beginnt mit 'O'), 0 an Tagen ohne Start",
            "quelle_url": URL, "verdichtung": "Summe je UTC-Kalendertag (Launch_Date)",
            "verfuegbar_nach_tagen": 1, "publikation": pub, "revidiert": rev,
            "lizenz": "CC-BY 4.0, Quelle: Jonathan C. McDowell, General Catalog of Artificial Space Objects (GCAT), planet4589.org/space/gcat"},
        "fehlstarts": {
            "einheit": "Anzahl Fehlstarts",
            "beschreibung": "Weltweite Anzahl orbitaler Fehlstarts je UTC-Tag (GCAT launch.tsv, LaunchCode beginnt mit 'OF'), Teilmenge von orbitalstarts, 0 an Tagen ohne Fehlstart",
            "quelle_url": URL, "verdichtung": "Summe je UTC-Kalendertag (Launch_Date)",
            "verfuegbar_nach_tagen": 1, "publikation": pub, "revidiert": rev,
            "lizenz": "CC-BY 4.0, Quelle: Jonathan C. McDowell, GCAT, planet4589.org/space/gcat"},
    }
    with open(os.path.join(OUT_DIR, "meta.json"), "w") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
