#!/usr/bin/env python3
"""SIX Exchange Regulation: Offenlegung von Beteiligungen (Schwellenmeldungen Schweiz) je Tag.

Reihe:
  meldungen   Anzahl veroeffentlichter Offenlegungsmeldungen (Ueber- oder Unterschreiten
              der Schwellen 3/5/10/15/20/25/33 1/3/50/66 2/3 % der Stimmrechte nach
              Art. 120 FinfraG, frueher Art. 20 BEHG) je Kalendertag, ohne
              Korrekturmeldungen (correcteeId gesetzt) und ohne Loeschmeldungen (Kategorie D)

Datum = publicationDate der Offenlegungsstelle (Tag der Veroeffentlichung auf der
SER-Plattform). Die Daten tragen nur Dienstag bis Samstag; das Datum liegt damit
einen Kalendertag nach dem Geschaeftstag der Aufschaltung, ist also eher spaet als
frueh (keine Vorwegnahme). Beginn = erster Tag mit Meldung (Januar 1998).
0 an Tagen ohne Meldung; letzter Tag = gestern (UTC).
Offene JSON-Schnittstelle der SER-Webseite (www.ser-ag.com/sheldon/...), ohne Login,
ohne Schluessel; robots.txt sperrt /sheldon nicht.
"""
import concurrent.futures
import datetime
import gzip
import io
import json
import os
import time
import urllib.error
import urllib.request

ID = "six_offenlegung_beteiligungen"
API = "https://www.ser-ag.com/sheldon/significant_shareholders/v1/overview.json"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
SIZE = 1000
WORKERS = 4


def fetch_json(url, tries=3):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):
                raise
            last = e
        except Exception as e:  # noqa
            last = e
        time.sleep(2 * (i + 1))
    raise last


def gzip_write(path, rows):
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        t = io.TextIOWrapper(gz, encoding="utf-8", newline="")
        t.write("datum,wert\n")
        for d, v in rows:
            t.write("%s,%s\n" % (d, v))
        t.flush()
    with open(path, "wb") as f:
        f.write(buf.getvalue())


def page(n):
    return fetch_json("%s?pageSize=%d&pageNumber=%d" % (API, SIZE, n))


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    today = datetime.datetime.now(datetime.timezone.utc).date()
    last = today - datetime.timedelta(days=1)
    first_page = page(0)
    total = first_page["totalCount"]
    npages = (total + SIZE - 1) // SIZE
    items = list(first_page["itemList"])
    with concurrent.futures.ThreadPoolExecutor(WORKERS) as ex:
        for d in ex.map(page, range(1, npages)):
            items.extend(d["itemList"])
    pubs = {}
    for x in items:
        p = x["publication"]
        pubs[p["notificationId"]] = p
    if len(pubs) < total - 50:
        raise RuntimeError("nur %d von %d Meldungen geholt" % (len(pubs), total))
    cnt = {}
    for p in pubs.values():
        if p.get("category") == "D" or p.get("deletorId") or p.get("correcteeId"):
            continue
        s = str(p.get("publicationDate") or "")
        if len(s) != 8:
            continue
        d = "%s-%s-%s" % (s[:4], s[4:6], s[6:])
        if d > last.isoformat():
            continue
        cnt[d] = cnt.get(d, 0) + 1
    if sum(cnt.values()) < 20000:
        raise RuntimeError("zu wenige Meldungen: %d" % sum(cnt.values()))
    first = datetime.date.fromisoformat(min(cnt))
    days = []
    cur = first
    while cur <= last:
        days.append(cur.isoformat())
        cur += datetime.timedelta(days=1)
    gzip_write(os.path.join(OUT_DIR, "meldungen.csv.gz"), [(d, cnt.get(d, 0)) for d in days])
    meta = {
        "meldungen": {
            "einheit": "Anzahl Meldungen",
            "beschreibung": ("SIX Exchange Regulation, Offenlegungsstelle: Anzahl veroeffentlichter Meldungen "
                             "bedeutender Aktionaere (Schwellen nach Art. 120 FinfraG / frueher Art. 20 BEHG) "
                             "je Tag, ohne Korrektur- und Loeschmeldungen"),
            "quelle_url": "https://www.ser-ag.com/en/resources/notifications-market-participants/significant-shareholders.html",
            "verdichtung": ("Anzahl Meldungen je Kalendertag (Datum = publicationDate), 0 an Tagen ohne Meldung; "
                            "Korrekturen (correcteeId) und Loeschungen (Kategorie D) nicht gezaehlt"),
            "verfuegbar_nach_tagen": 1,
            "revidiert": False,
            "publikation": ("taeglich: die Offenlegungsstelle der SIX veroeffentlicht Meldungen bedeutender Aktionaere "
                            "laufend auf ihrer Plattform (Art. 120 FinfraG); jede Meldung traegt ihr Veroeffentlichungsdatum; "
                            "publicationDate liegt Di-Sa, also einen Tag nach dem "
                            "Geschaeftstag; Tageszaehlung erst am Folgetag vollstaendig, darum 1 Tag"),
        },
    }
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)
    print("%s: %d Meldungen, %d Tage ab %s" % (ID, sum(cnt.values()), len(days), days[0]))


if __name__ == "__main__":
    main()
