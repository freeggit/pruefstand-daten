#!/usr/bin/env python3
"""Bank of Japan: Umsatz im Kassahandel USD/JPY am Markt Tokio je Geschaeftstag.

Beginn 4.1.2007: Seit diesem Tag veroeffentlicht die Bank die Tagesstatistik auf ihrer Webseite. Die Datenbank
reicht bis 1999 zurueck; fuer die Jahre davor ist die taegliche Bekanntgabe nicht belegt, darum fehlen sie hier.
"""
import datetime
import gzip
import io
import json
import os
import urllib.request

import vorfassung

ID = "boj_usdjpy_umsatz"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
SERIE = "FXERD06"
URL = "https://www.stat-search.boj.or.jp/api/v1/getDataCode?format=json&lang=en&db=FM08&code=%s&startDate=200701" % SERIE
BEGINN = "2007-01-04"


def main():
    req = urllib.request.Request(URL, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        j = json.loads(r.read().decode("utf-8"))
    if j.get("STATUS") != 200 or j.get("NEXTPOSITION") or len(j["RESULTSET"]) != 1:
        raise SystemExit("Abruffehler %s: Antwort unvollstaendig (%s)" % (ID, j.get("MESSAGE")))
    s = j["RESULTSET"][0]
    if s["SERIES_CODE"] != SERIE or s["UNIT"] != "Million U.S. Dollars" or "Turnover of Spot" not in s["NAME_OF_TIME_SERIES"]:
        raise SystemExit("Abruffehler %s: Reihe geaendert (%s, %s)" % (ID, s["NAME_OF_TIME_SERIES"], s["UNIT"]))
    tage, zahlen = s["VALUES"]["SURVEY_DATES"], s["VALUES"]["VALUES"]
    if len(tage) != len(zahlen):
        raise SystemExit("Abruffehler %s: Zahl der Tage und Werte verschieden" % ID)
    werte = {}
    for t, v in zip(tage, zahlen):
        if v is None:  # Wochenende oder japanischer Feiertag
            continue
        d = datetime.datetime.strptime(str(t), "%Y%m%d").date().isoformat()
        if d in werte:
            raise SystemExit("Abruffehler %s: doppelter Tag %s" % (ID, d))
        if d >= BEGINN:
            werte[d] = float(v)
    if len(werte) < 4800:
        raise SystemExit("Abruffehler %s: nur %d Werte" % (ID, len(werte)))
    zeilen = sorted(werte.items())
    pfad = os.path.join(OUT_DIR, "umsatz_spot.csv.gz")
    vorfassung.pruefe(pfad, zeilen, ID + ":umsatz_spot", "vorhanden")
    os.makedirs(OUT_DIR, exist_ok=True)
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        gz.write(("datum,wert\n" + "".join("%s,%g\n" % z for z in zeilen)).encode("utf-8"))
    with open(pfad, "wb") as f:
        f.write(buf.getvalue())
    meta = {"umsatz_spot": {
        "einheit": "Millionen USD",
        "beschreibung": "Umsatz im Kassahandel US-Dollar gegen Yen am Markt Tokio je japanischem Geschaeftstag, "
                        "Angaben von Marktteilnehmern (Bank of Japan, Foreign Exchange Rates (Daily), Reihe FXERD06)",
        "quelle_url": URL,
        "verdichtung": "keine (bereits taeglich)",
        "publikation": "taeglich (Bank of Japan, Foreign Exchange Rates (Daily): jeden Geschaeftstag um 17:25 Uhr "
                       "japanischer Zeit mit dem Umsatz des vorigen Geschaeftstags, auf der Webseite seit 4.1.2007; "
                       "4 Kalendertage decken Wochenende und einen japanischen Feiertag am Montag ab)",
        "verfuegbar_nach_tagen": 4,
        "revidiert": False,
    }}
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
