#!/usr/bin/env python3
# Taegliche Wertpapierleihe der NY Fed (SOMA Securities Lending): zugeteilter Betrag je Operationstag.
import datetime
import gzip
import io
import json
import os
import urllib.request

ID = "nyfed_wertpapierleihe"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
BASIS = "https://markets.newyorkfed.org/api/seclending/all/results/summary/search.json"
ERSTES_JAHR = 1999  # erste Operation im Archiv: 29.4.1999; laengere Zeitraeume je Anfrage liefern HTTP 400
MIN_TAGE = 6850  # Stand 23.12.2026: 6857; weniger = unvollstaendige Antwort


def fetch(start, ende):
    url = "%s?startDate=%s&endDate=%s" % (BASIS, start.isoformat(), ende.isoformat())
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))["seclending"]["operations"]


def main():
    # Bis zum Vortag (UTC): dessen Operation (12:00 bis 12:15 New York) ist sicher beendet.
    ende = datetime.datetime.now(datetime.timezone.utc).date() - datetime.timedelta(days=1)
    summe = {}
    gesehen = set()
    for jahr in range(ERSTES_JAHR, ende.year + 1):
        bis = min(datetime.date(jahr, 12, 31), ende)
        for o in fetch(datetime.date(jahr, 1, 1), bis):
            if o["operationType"] == "Extensions":
                continue  # Verlaengerungen nicht zurueckgegebener Papiere, kein neues Angebot
            if o["operationType"] != "Securities Lending":
                raise SystemExit("Unbekannte Operationsart: %s" % o["operationType"])
            if o["auctionStatus"] != "Results":
                raise SystemExit("Operation ohne Ergebnis: %s" % o["operationId"])
            tag = datetime.date.fromisoformat(o["operationDate"])
            schluessel = (o["operationId"], tag)
            if schluessel in gesehen:
                raise SystemExit("Doppelte Operation: %s" % (schluessel,))
            gesehen.add(schluessel)
            summe[tag] = summe.get(tag, 0) + int(o["totalParAmtAccepted"])
    if len(summe) < MIN_TAGE:
        raise SystemExit("nur %d Tage, erwartet mindestens %d" % (len(summe), MIN_TAGE))

    os.makedirs(OUT_DIR, exist_ok=True)
    text = "datum,wert\n" + "".join("%s,%g\n" % (t.isoformat(), round(summe[t] / 1e9, 3)) for t in sorted(summe))
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        gz.write(text.encode("utf-8"))
    with open(os.path.join(OUT_DIR, "verliehen.csv.gz"), "wb") as f:
        f.write(buf.getvalue())
    meta = {"verliehen": {
        "einheit": "Milliarden USD Nennwert",
        "beschreibung": "Von der New York Fed ueber Nacht aus dem SOMA-Bestand verliehene Staatspapiere (zugeteilter Betrag der taeglichen Auktion), ohne Verlaengerungen; nur Operationstage. Quelle: Federal Reserve Bank of New York, Nutzung nach deren Terms of Use.",
        "quelle_url": BASIS,
        "verdichtung": "Summe der Operationen je Tag (New York), fast immer genau eine",
        "publikation": "taeglich (Ergebnis wird unmittelbar nach Auktionsschluss um 12:15 New York auf newyorkfed.org veroeffentlicht; Feld lastUpdated aktueller Operationen liegt Sekunden bis Minuten nach closeTime)",
        "verfuegbar_nach_tagen": 0,
        "revidiert": False,
    }}
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
