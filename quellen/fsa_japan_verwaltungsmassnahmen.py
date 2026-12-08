#!/usr/bin/env python3
"""Japan Financial Services Agency (金融庁, FSA): Anzahl Pressemitteilungen ueber
Verwaltungsmassnahmen (行政処分: Geschaeftsverbote, Geschaeftsverbesserungsanordnungen,
Lizenzentzuege) gegen Banken, Wertpapierhaeuser, Versicherer und andere Finanzfirmen je Tag.
Quelle: Pressemitteilungs-Archiv je Geschaeftsjahr (https://www.fsa.go.jp/news/index.html,
Jahreslisten /news/<jahr>_news_menu.html ab Heisei 12 = Juli 2000). Datum = news-date der
Pressemitteilung (Veroeffentlichungstag, japanische Zeit). Gezaehlt: Eintraege, deren Titel
«行政処分» enthaelt. Nutzung nach Public Data License 1.0 (PDL1.0, Nutzungsbedingungen
https://www.fsa.go.jp/rules/index.html); Quelle: 金融庁ウェブサイト, von pruefstand-daten zu
Tageszaehlungen verarbeitet.
Reihe: jeder Kalendertag ab 2000-07-01 bis heute (UTC), 0 = keine Meldung."""
import datetime as dt
import gzip
import io
import json
import os
import re
import time
import urllib.error
import urllib.request

ID = "fsa_japan_verwaltungsmassnahmen"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
BASIS = "https://www.fsa.go.jp"
D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
START = dt.date(2000, 7, 1)
ERA = {"平成": 1988, "令和": 2018}
ZEN = str.maketrans("０１２３４５６７８９", "0123456789")


def hole(pfad):
    req = urllib.request.Request(BASIS + pfad, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        raise SystemExit("HTTP %d %s" % (e.code, pfad))


def datum(txt):
    t = txt.translate(ZEN).replace(" ", "")
    m = re.search(r"(平成|令和)(元|\d+)年(\d+)月(\d+)日", t)
    if not m:
        return None
    j = 1 if m.group(2) == "元" else int(m.group(2))
    return dt.date(ERA[m.group(1)] + j, int(m.group(3)), int(m.group(4)))


def schreibe(name, rows):
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        t = io.TextIOWrapper(gz, encoding="utf-8", newline="")
        t.write("datum,wert\n")
        for k, v in rows:
            t.write("%s,%d\n" % (k, v))
        t.flush()
    with open(os.path.join(D, name + ".csv.gz"), "wb") as fh:
        fh.write(buf.getvalue())


def main():
    os.makedirs(D, exist_ok=True)
    index = hole("/news/index.html")
    menues = sorted(set(re.findall(r'href="(/news/(?:\d+|r\d+)_news_menu\.html)"', index)))
    if len(menues) < 25:
        raise SystemExit("zu wenige Jahreslisten: %d" % len(menues))
    gesehen, zaehl, n_items = set(), {}, 0
    for p in menues:
        s = hole(p)
        for it in s.split('<li class="news-item"')[1:]:
            dm = re.search(r'<p class="news-date">(.*?)</p>', it, re.S)
            am = re.search(r'<p class="news-title">\s*<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', it, re.S)
            if not dm or not am:
                continue
            tag = datum(dm.group(1))
            if tag is None:
                continue
            n_items += 1
            titel = re.sub(r"<[^>]+>|\s", "", am.group(2))
            if "行政処分" not in titel:
                continue
            key = (am.group(1), tag)
            if key in gesehen:
                continue
            gesehen.add(key)
            zaehl[tag] = zaehl.get(tag, 0) + 1
        time.sleep(0.3)
    if n_items < 5000 or len(gesehen) < 500:
        raise SystemExit("zu wenige Eintraege: %d / %d" % (n_items, len(gesehen)))
    heute = dt.datetime.now(dt.timezone.utc).date()
    rows, t = [], START
    while t <= heute:
        rows.append((t.isoformat(), zaehl.get(t, 0)))
        t += dt.timedelta(days=1)
    schreibe("anzahl_massnahmen", rows)
    meta = {"anzahl_massnahmen": {
        "einheit": "Anzahl Pressemitteilungen",
        "beschreibung": ("Taegliche Anzahl FSA-Pressemitteilungen (Japan) ueber Verwaltungsmassnahmen "
                         "(Titel enthaelt 行政処分) gegen Finanzinstitute, nach Veroeffentlichungstag; "
                         "0 an Tagen ohne Meldung; ab 2000-07-01 (Gruendung FSA). Nur FSA-Zentrale, "
                         "ohne Massnahmen der regionalen Finanzbueros. Quelle: 金融庁ウェブサイト "
                         "(PDL1.0), verarbeitet."),
        "quelle_url": "https://www.fsa.go.jp/news/index.html",
        "verdichtung": "Zaehlung der Pressemitteilungen je Kalendertag (news-date, japanische Ortszeit)",
        "verfuegbar_nach_tagen": 1,
        "publikation": ("taeglich: die FSA veroeffentlicht jede Verwaltungsmassnahme als datierte "
                        "Pressemitteilung am Tag der Massnahme (Pressemitteilungsliste fsa.go.jp/news, "
                        "Datum im Listeneintrag und in der URL); japanische Ortszeit liegt vor dem "
                        "US-Handel, wegen Zeitzone konservativ 1 Tag"),
        "revidiert": False,
        "status": "aktiv",
    }}
    with open(os.path.join(D, "meta.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
