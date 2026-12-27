#!/usr/bin/env python3
"""ESMA-Prospektregister (EWR): gebilligte Aktienprospekte je Tag, ab 2014-01-01.

Gezaehlt werden verschiedene Dokumente der Art STDA (Einzelprospekt) und SECN (Wertpapierbeschreibung) mit
Wertpapierart SHRS (Aktien) nach Billigungsdatum der nationalen Aufsicht. 0 = kein Dokument an diesem Tag.
Beginn 2014: davor wurde das Register erst befuellt (2012/2013 lueckenhaft nachgetragen).
Die letzten 5 Tage bleiben weg, weil die Aufsichten die Dokumente mit Verzug melden.
"""
import collections
import datetime
import gzip
import http.client
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

import vorfassung

ID = "esma_aktienprospekte"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
BASIS = "https://registers.esma.europa.eu/solr/esma_registers_priii_documents/select?"
START = datetime.date(2014, 1, 1)
VERZUG = 5
MAX_ZEILEN = 20000
REIHE = "aktienprospekte"


def fetch(art):
    url = BASIS + urllib.parse.urlencode({
        "q": "ifii_docType:%s AND ifii_securitiesType:SHRS" % art, "rows": MAX_ZEILEN, "wt": "json",
        "fl": "id,ifii_docVersionDbId,ifii_approvalFilingDate"})
    for versuch in range(3):
        try:
            # Komprimiert: weniger Daten bei langsamem Server (Lernrunde 27.12.2026).
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=30) as r:
                roh = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    roh = gzip.decompress(roh)
                antwort = json.loads(roh)["response"]
            break
        except urllib.error.HTTPError as e:
            # Nur Serverfehler wiederholen; 403 und 429 sind ein Befund.
            if e.code not in (500, 502, 503, 504) or versuch == 2:
                raise
            time.sleep(5)
        except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ConnectionError):
            if versuch == 2:
                raise
            time.sleep(5)
    if not antwort["docs"] or len(antwort["docs"]) != antwort["numFound"]:
        raise SystemExit("Abruffehler %s: %d von %d" % (art, len(antwort["docs"]), antwort["numFound"]))
    return antwort["docs"]


def main():
    heute = datetime.datetime.now(datetime.timezone.utc).date()
    dokumente = {}
    for art in ("STDA", "SECN"):
        for d in fetch(art):
            dokumente[d["ifii_docVersionDbId"]] = d["ifii_approvalFilingDate"][:10]
    if (heute - datetime.date.fromisoformat(max(dokumente.values()))).days > 30:
        raise SystemExit("Veraltet: letztes Dokument %s" % max(dokumente.values()))
    anzahl = collections.Counter(dokumente.values())
    werte, d = [], START
    while d <= heute - datetime.timedelta(days=VERZUG):
        werte.append((d.isoformat(), anzahl[d.isoformat()]))
        d += datetime.timedelta(days=1)
    ziel = os.path.join(OUT_DIR, REIHE + ".csv.gz")
    vorfassung.pruefe(ziel, werte, "%s:%s" % (ID, REIHE), art="summe")
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(ziel + ".tmp", "wb") as f:
        with gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0) as g:
            g.write(("datum,wert\n" + "".join("%s,%d\n" % p for p in werte)).encode("utf-8"))
    os.replace(ziel + ".tmp", ziel)
    meta = {REIHE: {
        "einheit": "Anzahl Dokumente je Tag",
        "beschreibung": "Gebilligte Aktienprospekte im EWR (Einzelprospekte und Wertpapierbeschreibungen fuer "
                        "Aktien) nach Billigungsdatum; 0 = keiner. Quelle: ESMA, Prospektregister; vom Scout zu "
                        "Tageszahlen umgerechnet, von ESMA weder geprueft noch gebilligt.",
        "quelle_url": BASIS + "q=ifii_docType:STDA+AND+ifii_securitiesType:SHRS (ebenso SECN)",
        "verdichtung": "Anzahl verschiedener Dokumente je Kalendertag",
        "verfuegbar_nach_tagen": VERZUG,
        "publikation": "verzoegert: Median 1 Tag, 80% binnen 4 Tagen, 90% binnen 11 Tagen zwischen Billigung und "
                       "Registereintrag (1829 unveraenderte Eintraege ab 2021, Feld doc_last_update_date, "
                       "Stand 26.12.2026).",
        "revidiert": True,
        "status": "aktiv"}}
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
