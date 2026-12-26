#!/usr/bin/env python3
"""ESMA European Rating Platform: Firmen mit Herab- oder Heraufstufung je Tag, ab 2015-07-01.

Gezaehlt werden je UTC-Tag die verschiedenen Emittenten (LEI, sonst Name) mit mindestens einer Ratingaktion der
Art Downgrade (DG) oder Upgrade (UP) auf ein langfristiges Emittentenrating, ueber alle Agenturen. Branchen nach
industryTypeCode: CO = Unternehmen, FI = Finanzinstitute, IN = Versicherer. 0 = keine Aktion an diesem Tag.
Die letzten 5 Tage bleiben weg, weil die Agenturen die Aktionen mit Verzug ins Register melden.
"""
import collections
import concurrent.futures
import datetime
import gzip
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

import vorfassung

ID = "esma_ratingaktionen"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
BASIS = "https://registers.esma.europa.eu/solr/esma_registers_radar/select?"
START = datetime.date(2015, 7, 1)
VERZUG = 5
SEITE = 15000
REIHEN = {
    "herabstufungen_firmen": ("DG", ("CO",), "Herabstufung, Unternehmen ohne Finanzinstitute und Versicherer"),
    "herabstufungen_finanz": ("DG", ("FI", "IN"), "Herabstufung, Finanzinstitute und Versicherer"),
    "heraufstufungen_firmen": ("UP", ("CO",), "Heraufstufung, Unternehmen ohne Finanzinstitute und Versicherer"),
}


def seite(params):
    url = BASIS + urllib.parse.urlencode(params)
    for versuch in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            # Nur Serverfehler wiederholen; 403 und 429 sind ein Befund.
            if e.code not in (500, 502, 503, 504) or versuch == 2:
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if versuch == 2:
                raise
        time.sleep(5)


def alle(params):
    docs, marke = [], "*"
    while True:
        r = seite(dict(params, rows=SEITE, wt="json", sort="id asc", cursorMark=marke))
        docs += r["response"]["docs"]
        gesamt = r["response"]["numFound"]
        if len(docs) >= gesamt or r["nextCursorMark"] == marke:
            break
        marke = r["nextCursorMark"]
    if not docs or len(docs) != gesamt:
        raise SystemExit("Abruffehler %s: %d von %d" % (params["q"], len(docs), gesamt))
    return docs


def main():
    heute = datetime.datetime.now(datetime.timezone.utc).date()
    abfragen = {}
    for art in ("DG", "UP"):
        abfragen["ratings", art] = {
            "q": '{!parent which="type_s:parent"}actionsActionType:%s' % art, "fq": "ratedObjectCode:ISR",
            "fl": "id,issuerLeiCode,issuerName,industryTypeCode,timeHorizonType"}
        abfragen["aktionen", art] = {
            "q": "actionsActionType:%s" % art,
            "fq": '{!child of="type_s:parent"}type_s:parent AND ratedObjectCode:ISR',
            "fl": "id,parent_id,actionsRacValidityDatetime"}
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        ergebnis = dict(zip(abfragen, pool.map(alle, abfragen.values())))

    fertig, meta = {}, {}
    ende = heute - datetime.timedelta(days=VERZUG)
    for reihe, (art, branchen, text) in REIHEN.items():
        ratings = {d["id"]: d for d in ergebnis["ratings", art]}
        firmen = collections.defaultdict(set)
        for a in ergebnis["aktionen", art]:
            r = ratings.get(a["parent_id"])
            if r is None:
                raise SystemExit("Abruffehler: Aktion %s ohne Rating" % a["id"])
            if r.get("timeHorizonType") == "L" and r.get("industryTypeCode") in branchen:
                firmen[a["actionsRacValidityDatetime"][:10]].add(r.get("issuerLeiCode") or r["issuerName"])
        if (heute - datetime.date.fromisoformat(max(firmen))).days > 21:
            raise SystemExit("Veraltet: %s endet %s" % (reihe, max(firmen)))
        werte, d = [], START
        while d <= ende:
            werte.append((d.isoformat(), len(firmen.get(d.isoformat(), ()))))
            d += datetime.timedelta(days=1)
        vorfassung.pruefe(os.path.join(OUT_DIR, reihe + ".csv.gz"), werte, "%s:%s" % (ID, reihe), art="summe")
        fertig[reihe] = werte
        meta[reihe] = {
            "einheit": "Anzahl Emittenten je Tag",
            "beschreibung": "Verschiedene Emittenten mit Ratingaktion je Tag, langfristiges Emittentenrating, alle "
                            "Agenturen im Register, weltweit: %s; 0 = keine. Quelle: ESMA, European Rating "
                            "Platform; vom Scout zu Tageszahlen umgerechnet, von ESMA weder geprueft noch "
                            "gebilligt." % text,
            "quelle_url": BASIS + "q=actionsActionType:" + art,
            "verdichtung": "Anzahl verschiedener Emittenten je UTC-Kalendertag",
            "verfuegbar_nach_tagen": VERZUG,
            "publikation": "verzoegert: Registereintrag im Median 1 bis 2 Tage nach der Aktion, 90% binnen 4 Tagen, "
                           "95% binnen 6 Tagen (1450 Aktionen ab 11.11.2026, Feld timestamp, Stand 26.12.2026). "
                           "Das Register selbst ist erst seit Dezember 2016 oeffentlich.",
            "revidiert": True,
            "status": "aktiv"}
    os.makedirs(OUT_DIR, exist_ok=True)
    for reihe, werte in fertig.items():
        ziel = os.path.join(OUT_DIR, reihe + ".csv.gz")
        with open(ziel + ".tmp", "wb") as f:
            with gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0) as g:
                g.write(("datum,wert\n" + "".join("%s,%d\n" % p for p in werte)).encode("utf-8"))
        os.replace(ziel + ".tmp", ziel)
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
