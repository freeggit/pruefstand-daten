#!/usr/bin/env python3
"""CMS: Medicare Advantage, Tage der Vorankuendigung (Advance Notice) und der endgueltigen Tarife (Announcement).

Reihe tarif_termin: 1 am Tag der Veroeffentlichung, sonst 0, je Kalendertag ab 2004-01-01 bis heute.
Quelle ist die amtliche Dokumentliste der CMS. Sie nennt fuer zweiteilige Vorankuendigungen nur einen Tag;
der andere Teil steht mit Beleg in TEILE. Vor 2004 wirken Listendaten wie Solldaten (Samstag 2000-01-15), darum
nicht verwendet. Nicht gezaehlt: Early Preview (nur Wachstumsraten) und Merkblaetter. Nur Standardbibliothek.
"""
import datetime
import gzip
import html
import io
import json
import os
import re
import time
import urllib.error
import urllib.request

ID = "cms_medicare_advantage_tarife"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
URL = "https://www.cms.gov/medicare/payment/medicare-advantage-rates-statistics/announcements-and-documents"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
START = datetime.date(2004, 1, 1)
# Tarifjahr -> Tag des in der Liste fehlenden Teils (Datum auf dem Dokument, cms.gov/files/document/...)
TEILE = {2019: "2018-02-01", 2020: "2019-01-30", 2021: "2020-02-05", 2022: "2020-09-14"}
MINDESTENS = 45  # Listeneintraege ab 2004 am 2026-12-31: 46; weniger = Seite unvollstaendig


def lade():
    for versuch in range(3):
        try:
            req = urllib.request.Request(URL, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError:
            raise  # Sperre ist ein Befund, kein neuer Versuch
        except OSError:
            if versuch == 2:
                raise
            time.sleep(3)


def termine(seite):
    tage, n = set(), 0
    for zeile in re.findall(r"<tr.*?</tr>", seite, re.S):
        text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", zeile))).strip()
        m = re.match(r"(\d{4}) (.*?) (\d{4}-\d\d-\d\d)$", text)
        if not m:
            continue
        jahr, titel, tag = int(m[1]), m[2], datetime.date.fromisoformat(m[3])
        if tag < START or not re.search(r"Advance Notice|Announcement", titel):
            continue
        if "Advance Notices" in titel and jahr not in TEILE:
            raise SystemExit("zweiteilige Vorankuendigung %d ohne belegten zweiten Tag" % jahr)
        n += 1
        tage.add(tag)
    if n < MINDESTENS:
        raise SystemExit("nur %d Eintraege, erwartet mindestens %d" % (n, MINDESTENS))
    return tage | {datetime.date.fromisoformat(t) for t in TEILE.values()}


def main():
    heute = datetime.datetime.now(datetime.timezone.utc).date()
    tage = termine(lade())
    zeilen = [START + datetime.timedelta(days=i) for i in range((heute - START).days + 1)]
    os.makedirs(OUT, exist_ok=True)
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        gz.write(("datum,wert\n" + "".join("%s,%d\n" % (t, t in tage) for t in zeilen)).encode())
    with open(os.path.join(OUT, "tarif_termin.csv.gz"), "wb") as f:
        f.write(buf.getvalue())
    meta = {"tarif_termin": {
        "einheit": "Indikator (0/1)",
        "beschreibung": "1 am Tag, an dem die CMS die Vorankuendigung (Advance Notice, auch Teil I und II) oder die "
                        "endgueltigen Verguetungssaetze (Announcement) fuer Medicare Advantage veroeffentlicht, sonst 0",
        "quelle_url": URL,
        "verdichtung": "Termine je Kalendertag",
        "verfuegbar_nach_tagen": 1,
        "publikation": "taeglich: Datum = Tag der Veroeffentlichung laut CMS-Liste und Dokument; teils erst nach "
                       "Boersenschluss, darum 1 Tag.",
        "revidiert": False,
        "status": "aktiv",
    }}
    with open(os.path.join(OUT, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)
    print(len(zeilen), len(tage), sum(t.year <= 2020 for t in tage), [str(t) for t in tage if t.weekday() > 4])


if __name__ == "__main__":
    main()
