#!/usr/bin/env python3
"""Nasdaq Trader: Handelsunterbrueche (Trade Halts) je Handelstag.

Quelle: https://www.nasdaqtrader.com/rss.aspx?feed=tradehalts&haltdate=MMDDYYYY
(oeffentlicher RSS-Feed ohne Login und Schluessel; Abfrage je Halt-Datum).
Etappenweise: cache.json (Datum -> {Grundcode: Anzahl}); die CSV-Dateien werden
erst geschrieben, wenn der Bestand ab START lueckenlos ist. Die letzten 10 Tage
werden bei jedem Lauf neu geholt (Wiederaufnahmen aendern den Grundcode T1 -> T3).
Nur Werktage (Mo-Fr) werden abgefragt; an Feiertagen liefert der Feed 0 Eintraege.
Reihen:
  nachrichten_halts  = Codes T1, T2, T3 (News pending / dissemination / resumption)
  volatilitaets_pausen = Codes LUDP, LUDS, M (Limit-Up-Limit-Down- und Volatilitaetspausen),
                         erst ab dem ersten Tag mit einem solchen Code (LULD-Einfuehrung 2013)
"""
import datetime
import gzip
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

ID = "nasdaq_handelsaussetzungen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D = os.path.join(ROOT, "data", "neu", ID)
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
URL = "https://www.nasdaqtrader.com/rss.aspx?feed=tradehalts&haltdate=%s"
START = datetime.date(2003, 1, 1)
BUDGET = 150
NEU_TAGE = 10
NEWS = ("T1", "T2", "T3")
VOLA = ("LUDP", "LUDS", "M")


def hole(tag):
    url = URL % tag.strftime("%m%d%Y")
    for versuch in range(3):
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=30) as r:
            txt = r.read().decode("utf-8", "replace")
        n = re.search(r"<ndaq:numItems>(\d+)<", txt)
        if "<rss" in txt and n and txt.rstrip().endswith("</rss>"):
            break
        time.sleep(2)
    else:
        raise RuntimeError("unerwartete Antwort fuer %s: %r" % (tag, txt[:200]))
    codes = {}
    for item in re.findall(r"<item>(.*?)</item>", txt, re.S):
        hd = re.search(r"<ndaq:HaltDate>([^<]*)", item)
        if hd and hd.group(1).strip() != tag.strftime("%m/%d/%Y"):
            continue
        m = re.search(r"<ndaq:ReasonCode>([^<]*)", item)
        c = (m.group(1).strip() if m else "") or "?"
        codes[c] = codes.get(c, 0) + 1
    if sum(codes.values()) != int(n.group(1)):
        raise RuntimeError("numItems %s ungleich Zaehlung %d fuer %s" % (n.group(1), sum(codes.values()), tag))
    return tag.isoformat(), codes


def schreibe(path, rows):
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, mtime=0) as g:
        g.write(("datum,wert\n" + "".join("%s,%d\n" % r for r in rows)).encode())
    with open(path + ".tmp", "wb") as f:
        f.write(buf.getvalue())
    os.replace(path + ".tmp", path)


def main():
    t0 = time.time()
    os.makedirs(D, exist_ok=True)
    cp = os.path.join(D, "cache.json")
    cache = {}
    if os.path.exists(cp):
        with open(cp) as f:
            cache = json.load(f)
    heute = datetime.datetime.now(datetime.timezone.utc).date()
    ende = heute - datetime.timedelta(days=1)
    frisch = ende - datetime.timedelta(days=NEU_TAGE)
    tage = []
    d = START
    while d <= ende:
        if d.weekday() < 5 and (d.isoformat() not in cache or d > frisch):
            tage.append(d)
        d += datetime.timedelta(days=1)
    # zuerst die frischen Tage, dann die Historie von hinten nach vorn
    tage.sort(key=lambda x: (x <= frisch, -x.toordinal()))
    fehler = None
    with ThreadPoolExecutor(4) as ex:
        i = 0
        while i < len(tage) and time.time() - t0 < BUDGET:
            block = tage[i:i + 40]
            i += 40
            try:
                for k, v in ex.map(hole, block):
                    cache[k] = v
            except urllib.error.HTTPError as e:
                fehler = "HTTP %d" % e.code
                break
    with open(cp + ".tmp", "w") as f:
        json.dump(cache, f, sort_keys=True, separators=(",", ":"))
    os.replace(cp + ".tmp", cp)
    offen = [t for t in tage if t.isoformat() not in cache]
    if fehler:
        raise SystemExit("Abbruch: %s (Cache gesichert, %d Tage offen)" % (fehler, len(offen)))
    if offen:
        print("Aufbau: %d Tage offen, Cache %d Tage" % (len(offen), len(cache)))
        return
    keys = sorted(cache)
    news = [(k, sum(cache[k].get(c, 0) for c in NEWS)) for k in keys]
    erst = next(i for i, r in enumerate(news) if r[1] > 0)
    news = news[erst:]
    vola = [(k, sum(cache[k].get(c, 0) for c in VOLA)) for k in keys]
    erst = next(i for i, r in enumerate(vola) if r[1] > 0)
    vola = vola[erst:]
    schreibe(os.path.join(D, "nachrichten_halts.csv.gz"), news)
    schreibe(os.path.join(D, "volatilitaets_pausen.csv.gz"), vola)
    pub = ("taeglich: Nasdaq Trader veroeffentlicht Handelsunterbrueche laufend im RSS-Feed "
           "(Trade Halts, nasdaqtrader.com); Tagessumme nach Handelsschluss vollstaendig")
    meta = {
        "nachrichten_halts": {
            "einheit": "Anzahl Handelsunterbrueche je Handelstag",
            "beschreibung": "Nachrichtenbedingte Handelsunterbrueche (Codes T1 News Pending, T2, T3 News and Resumption) "
                            "an US-Boersen laut Nasdaq-Trader-Archiv, je Halt-Datum (US-Handelstag, Mo-Fr).",
            "quelle_url": "https://www.nasdaqtrader.com/rss.aspx?feed=tradehalts&haltdate=MMDDYYYY",
            "verdichtung": "Anzahl je Halt-Datum (Zaehlung der Eintraege), nur Werktage; Feiertage 0",
            "verfuegbar_nach_tagen": 0,
            "revidiert": False,
            "publikation": pub,
            "status": "aktiv",
        },
        "volatilitaets_pausen": {
            "einheit": "Anzahl Handelspausen je Handelstag",
            "beschreibung": "Volatilitaetspausen (Codes LUDP, LUDS Limit Up-Limit Down, M Volatility Trading Pause) "
                            "laut Nasdaq-Trader-Archiv, je Halt-Datum, ab dem ersten Tag mit solchem Code.",
            "quelle_url": "https://www.nasdaqtrader.com/rss.aspx?feed=tradehalts&haltdate=MMDDYYYY",
            "verdichtung": "Anzahl je Halt-Datum (Zaehlung der Eintraege), nur Werktage; Feiertage 0",
            "verfuegbar_nach_tagen": 0,
            "revidiert": False,
            "publikation": pub,
            "status": "aktiv",
        },
    }
    with open(os.path.join(D, "meta.json"), "w") as f:
        json.dump(meta, f, indent=1, ensure_ascii=False)
    print("OK news %d Zeilen ab %s, vola %d Zeilen ab %s" % (len(news), news[0][0], len(vola), vola[0][0]))


if __name__ == "__main__":
    main()
