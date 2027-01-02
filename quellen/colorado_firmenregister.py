#!/usr/bin/env python3
"""Colorado: Firmengruendungen und freiwillige Aufloesungen je Tag (Handelsregister des Bundesstaats).

Quelle: Colorado Information Marketplace, «Business Entity Transaction History» (casm-dbbj), in den
Metadaten als Public Domain bezeichnet, ohne Schluessel.
Gezaehlt nach receiveddate (Eingang beim Register), NICHT nach effectivedate oder entityformdate: diese
duerfen in der Zukunft liegen (Haeufung am 1. Januar) und waeren kein Bekanntgabetag.
Gezaehlt werden verschiedene transactionid (das Register fuehrt einzelne Vorgaenge doppelt).
Eine weitere Abfrage liefert die Gesamtzahl der Registerzeilen; Abweichung = Abruffehler.
Tage, an denen keine der vier Vorgangsarten vorkommt (z.B. 2014-12-31), gelten als Luecken der Quelle und erhalten keine Zeile statt einer falschen 0.
"""
import datetime
import gzip
import io
import json
import os
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vorfassung  # noqa: E402

UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
ID = "colorado_firmenregister"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "data", "neu", ID)
API = "https://data.colorado.gov/resource/casm-dbbj.json"
SEITE = "https://data.colorado.gov/d/casm-dbbj"
# Die heutigen Vorgangsarten gelten erst seit 2004 (Umstellung Mitte Jahr); 2005 ist das erste volle Jahr.
BEGINN = datetime.date(2005, 1, 1)
LIMIT = 50000
REIHEN = {
    "gruendungen": (["Form a Limited Liability Company (LLC)", "Form a Profit Corporation"], 1500000,
                    "Neu eingereichte Gruendungen von LLC und gewinnorientierten Aktiengesellschaften in Colorado"),
    "aufloesungen": (["Dissolve a Limited Liability Company", "Dissolve a Profit Corporation"], 540000,
                     "Eingereichte freiwillige Aufloesungen von LLC und gewinnorientierten Aktiengesellschaften "
                     "in Colorado (ohne Verzug oder Loeschung von Amtes wegen)"),
}
# Von den Nutzungsbedingungen (data.colorado.gov/terms) woertlich verlangter Hinweis.
HINWEIS = ("The data made available here has been modified for use from its original source, which is the State of "
           "Colorado. THE STATE OF COLORADO MAKES NO REPRESENTATIONS OR WARRANTY AS TO THE COMPLETENESS, ACCURACY, "
           "TIMELINESS, OR CONTENT OF ANY DATA MADE AVAILABLE THROUGH THIS SITE. THE STATE OF COLORADO EXPRESSLY "
           "DISCLAIMS ALL WARRANTIES, WHETHER EXPRESS OR IMPLIED, INCLUDING ANY IMPLIED WARRANTIES OF "
           "MERCHANTABILITY, OR FITNESS FOR A PARTICULAR PURPOSE. The data is subject to change as modifications "
           "and updates are complete. It is understood that the information contained in the Web feed is being used "
           "at one's own risk.")


def hole(params):
    url = API + "?" + urllib.parse.urlencode(params)
    last = None
    for versuch in range(3):
        try:
            time.sleep(1)  # robots.txt: Crawl-delay 1
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except Exception as e:  # noqa
            last = e
            if getattr(e, "code", None) in (403, 429):
                raise
            time.sleep(3)
    raise RuntimeError("Abruf fehlgeschlagen: %s" % last)


def main():
    stand_utc = datetime.datetime.now(datetime.timezone.utc)
    # Nur abgeschlossene Ortstage: um 8 Uhr UTC ist es in Denver 1 oder 2 Uhr.
    ende = (stand_utc - datetime.timedelta(hours=8)).date()
    arten = {a: reihe for reihe, (liste, _, _) in REIHEN.items() for a in liste}
    filt = "historydes in (%s)" % ",".join("'%s'" % a for a in arten)
    alle, zeilenzahl = {reihe: {} for reihe in REIHEN}, 0
    # Bloecke von hoechstens 4 Jahren: die Abfrage ueber alle Jahre laeuft beim Server ins Zeitlimit.
    for jahr in range(BEGINN.year, ende.year + 1, 4):
        bis = min(datetime.date(jahr + 4, 1, 1), ende)
        von = datetime.date(jahr, 1, 1)
        if von >= bis:
            break
        block = hole({"$select": "date_trunc_ymd(receiveddate) as d,historydes as h,"
                                 "count(distinct transactionid) as u,count(*) as n",
                      "$where": "%s and receiveddate >= '%sT00:00:00' and receiveddate < '%sT00:00:00'"
                                % (filt, von, bis),
                      "$group": "d,h", "$order": "d,h", "$limit": LIMIT})
        if len(block) >= LIMIT:
            raise SystemExit("Abruffehler: Block ab %d abgeschnitten" % jahr)
        for r in block:
            zahl, d = alle[arten[r["h"]]], datetime.date.fromisoformat(r["d"][:10])
            zahl[d] = zahl.get(d, 0) + int(r["u"])
            zeilenzahl += int(r["n"])
    gesamt = int(hole({"$select": "count(*) as n",
                       "$where": "%s and receiveddate >= '%sT00:00:00' and receiveddate < '%sT00:00:00'"
                                 % (filt, BEGINN, ende)})[0]["n"])
    if zeilenzahl != gesamt:
        raise SystemExit("Abruffehler: %d Registerzeilen geholt, gemeldet %d" % (zeilenzahl, gesamt))
    for reihe, zahl in alle.items():
        if sum(zahl.values()) < REIHEN[reihe][1]:
            raise SystemExit("Abruffehler %s: nur %d Vorgaenge" % (reihe, sum(zahl.values())))
    belegt = set().union(*alle.values())
    if len(belegt) < 0.99 * (max(belegt) - BEGINN).days:
        raise SystemExit("Abruffehler: nur %d Tage belegt" % len(belegt))
    os.makedirs(OUT_DIR, exist_ok=True)
    fertig, meta = [], {}
    for reihe, zahl in alle.items():
        zeilen = [(d.isoformat(), zahl.get(d, 0)) for d in sorted(belegt)]
        pfad = os.path.join(OUT_DIR, reihe + ".csv.gz")
        vorfassung.pruefe(pfad, zeilen, ID + ":" + reihe, art="summe")
        fertig.append((pfad, zeilen))
        meta[reihe] = {
            "einheit": "Anzahl Einreichungen",
            "beschreibung": REIHEN[reihe][2] + ", je Tag des Eingangs; 0 an Tagen ohne Einreichung, keine Zeile an Tagen, an denen weder Gruendungen noch Aufloesungen verzeichnet sind (Luecke der Quelle). Quelle: "
                            "Colorado Department of State, Colorado Information Marketplace",
            "quelle_url": SEITE,
            "verdichtung": "Anzahl je Kalendertag (Ortsdatum Colorado)",
            "verfuegbar_nach_tagen": 1,
            "publikation": "taeglich: Laut Metadaten des Portals wird der Datensatz jeden Tag nach Mitternacht "
                           "erneuert; der Stand vom 2.1.2027, 0:30 UTC, enthielt Eingaenge bis 31.12.2026, 23:31 "
                           "Uhr Ortszeit. Gilt fuer das heutige Portal; fuer fruehere Jahre ist die Abrufbarkeit "
                           "der Tageszahl am Folgetag nicht belegt.",
            "revidiert": "Vorgangsregister; nachtraegliche Aenderungen laut Portal moeglich, nicht beobachtet",
            "hinweis": HINWEIS,
            "status": "aktiv"}
    for pfad, zeilen in fertig:
        buf = io.BytesIO()
        with gzip.GzipFile(filename="", fileobj=buf, mode="wb", mtime=0) as gz:
            gz.write(("datum,wert\n" + "".join("%s,%d\n" % z for z in zeilen)).encode())
        with open(pfad + ".tmp", "wb") as f:
            f.write(buf.getvalue())
        os.replace(pfad + ".tmp", pfad)
        print("%s %d Zeilen, %s bis %s" % (os.path.basename(pfad), len(zeilen), zeilen[0][0], zeilen[-1][0]))
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
