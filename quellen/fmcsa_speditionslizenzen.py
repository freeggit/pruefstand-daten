#!/usr/bin/env python3
# FMCSA (US-Verkehrsministerium): neu erteilte Betriebsbewilligungen fuer den gewerblichen Gueterverkehr
# auf der Strasse, Anzahl je Tag ab 2000. Zwei amtliche Datensaetze aneinandergesetzt:
#   9mw4-x3tu  AuthHist - All With History: Altsystem, seit Mai 2026 eingefroren
#   yu5v-wbh6  Motus AuthHist - All With History: Nachfolger, taeglich erneuert
# Gezaehlt werden verschiedene Bewilligungsnummern (docket_number), vom Server summiert.
import datetime
import gzip
import io
import json
import os
import time
import urllib.parse
import urllib.request

import vorfassung

ID = "fmcsa_speditionslizenzen"
REIHE = "neue_lizenzen"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
BASIS = "https://data.transportation.gov/resource/%s.json?%s"
START = datetime.date(2000, 1, 1)          # Gruendung der FMCSA
ALT_ENDE = datetime.date(2026, 5, 15)      # letzter voller Tag im Altsystem
ALT_MIN = 1060000                          # Summe 2000 bis Ende Altsystem am 2027-01-01: 1063269 (eingefroren)


def hole(satz, **k):
    url = BASIS % (satz, urllib.parse.urlencode({"$" + a: b for a, b in k.items()}))
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=30) as r:
        return json.load(r)


def main():
    alt = {}
    for x in hole("9mw4-x3tu", select="orig_served_date as d, count(distinct docket_number) as n",
                  where="original_action_desc='GRANTED' AND mod_col_1 in"
                        "('MOTOR PROPERTY COMMON CARRIER','MOTOR PROPERTY CONTRACT CARRIER')",
                  group="d", limit=50000):
        if x.get("d"):  # aeltere Bewilligungen ohne Datum lassen sich keinem Tag zuordnen
            alt[datetime.datetime.strptime(x["d"], "%m/%d/%Y").date()] = int(x["n"])
    time.sleep(1)
    neu = {}
    for x in hole("yu5v-wbh6", select="status_change_date as d, count(distinct docket_number) as n",
                  where="upper(reason)='GRANTED' AND status_change_date>'%s' AND "
                        "op_auth_type='Motor Carrier of Property (Except Household Goods)'"
                        % ALT_ENDE.strftime("%Y%m%d"),
                  group="d", limit=50000):
        neu[datetime.datetime.strptime(x["d"], "%Y%m%d").date()] = int(x["n"])
    werte = {d: n for d, n in alt.items() if START <= d <= ALT_ENDE}
    if sum(werte.values()) < ALT_MIN:
        raise SystemExit("Altsystem unvollstaendig: %d" % sum(werte.values()))
    if not neu:
        raise SystemExit("Motus: keine Bewilligungen")
    heute = datetime.datetime.now(datetime.timezone.utc).date()
    # Der juengste Tag im Datensatz ist noch nicht abgeschlossen.
    ende = min(heute, max(neu)) - datetime.timedelta(days=1)
    if (heute - ende).days > 10:
        raise SystemExit("Motus nicht mehr fortgeschrieben: letzter Tag %s" % ende)
    werte.update({d: n for d, n in neu.items() if d <= ende})

    zeilen = [(START + datetime.timedelta(days=i),) for i in range((ende - START).days + 1)]
    zeilen = [(d, werte.get(d, 0)) for d, in zeilen]
    pfad = os.path.join(OUT_DIR, REIHE + ".csv.gz")
    vorfassung.pruefe(pfad, zeilen, ID + ":" + REIHE, art="ereignis")
    puffer = io.StringIO()
    puffer.write("datum,wert\n")
    for d, n in zeilen:
        puffer.write("%s,%d\n" % (d.isoformat(), n))
    os.makedirs(OUT_DIR, exist_ok=True)
    meta = {REIHE: {
        "einheit": "Anzahl Bewilligungen je Tag",
        "beschreibung": "Neu erteilte Betriebsbewilligungen (operating authority) fuer gewerblichen Gueterverkehr auf "
                        "der Strasse in den USA, verschiedene Bewilligungsnummern je Tag, 0 an Tagen ohne Erteilung. "
                        "Ohne Umzugsgut, Personenverkehr, Vermittler und Wiedererteilungen. STRUKTURBRUCH: bis "
                        "2026-05-15 Altsystem, danach Motus; Mai bis August 2026 Umstellung mit Stau und Nachholtagen "
                        "(2026-08-22, 2026-10-02, 2026-10-09), seither auch Wochenendwerte.",
        "quelle_url": "https://data.transportation.gov/d/yu5v-wbh6 (bis 2026-05-15: https://data.transportation.gov/d/9mw4-x3tu)",
        "verdichtung": "Anzahl je Tag (Tag der Zustellung des Entscheids; Motus: Tag der Statusaenderung)",
        "verfuegbar_nach_tagen": 1,
        "publikation": "taeglich (FMCSA Open Data, Motus-Datensatz jeden Morgen erneuert, am 2027-01-01 um 09:08 UTC; "
                       "Entscheide frueher im FMCSA Register bekanntgegeben)",
        "revidiert": False,
    }}
    with open(pfad, "wb") as f:
        with gzip.GzipFile(filename="", fileobj=f, mode="wb", mtime=0) as g:
            g.write(puffer.getvalue().encode("utf-8"))
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
