#!/usr/bin/env python3
# Dauerhafte Offenmarktgeschaefte der NY Fed in Staatspapieren (POMO), Ergebnis je Operationstag.
import datetime
import gzip
import io
import json
import os
import urllib.request

ID = "nyfed_wertpapierkaeufe"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
BASIS = "https://markets.newyorkfed.org/api/tsy/all/results/summary/search.json"
BEGINN = datetime.date(2005, 8, 25)  # erste Operation im Archiv
MIN_OPERATIONEN = 1900  # Stand 23.12.2026: 1918; weniger = unvollstaendige Antwort
PAPIERE = {
    "Outright Coupon": "laufzeit_netto",
    "Outright TIPS": "laufzeit_netto",
    "Outright Bill": "bills_netto",
}
# Nicht gezaehlt: FRN (Kleinstmengen) und Agency Debt (keine Staatspapiere).
IGNORIERT = {"Outright FRN", "Outright Agency Debt"}


def fetch(ende):
    url = "%s?startDate=2000-01-01&endDate=%s" % (BASIS, ende.isoformat())
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))["treasury"]["auctions"]


def gzip_write(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    text = "datum,wert\n" + "".join("%s,%s\n" % r for r in rows)
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        gz.write(text.encode("utf-8"))
    with open(path, "wb") as f:
        f.write(buf.getvalue())


def main():
    # Bis zum Vortag (UTC): an diesem Tag sind alle Operationen (bis ca. 14 Uhr New York) beendet.
    ende = datetime.datetime.now(datetime.timezone.utc).date() - datetime.timedelta(days=1)
    ops = fetch(ende)
    if len(ops) < MIN_OPERATIONEN:
        raise SystemExit("nur %d Operationen, erwartet mindestens %d" % (len(ops), MIN_OPERATIONEN))
    summen = {"laufzeit_netto": {}, "bills_netto": {}}
    gesehen = set()
    for o in ops:
        if o["auctionStatus"] != "Results":
            raise SystemExit("Operation ohne Ergebnis: %s" % o["operationId"])
        schluessel = (o["operationId"], o["operationDate"])
        if schluessel in gesehen:
            raise SystemExit("Doppelte Operation: %s" % (schluessel,))
        gesehen.add(schluessel)
        papier = o["operationType"].rsplit(" ", 1)[0]
        if papier in IGNORIERT:
            continue
        if papier not in PAPIERE or o["operationDirection"] not in ("P", "S"):
            raise SystemExit("Unbekannte Operationsart: %s" % o["operationType"])
        tag = datetime.date.fromisoformat(o["operationDate"])
        if tag < BEGINN:
            raise SystemExit("Operation vor bekanntem Archivbeginn: %s" % tag)
        betrag = int(o["totalParAmtAccepted"])
        if o["operationDirection"] == "S":
            betrag = -betrag
        reihe = summen[PAPIERE[papier]]
        reihe[tag] = reihe.get(tag, 0) + betrag

    texte = {
        "laufzeit_netto": "Coupon-Papiere und TIPS",
        "bills_netto": "Treasury Bills",
    }
    meta = {}
    for reihe, werte in summen.items():
        rows = []
        tag = BEGINN
        while tag <= ende:
            rows.append((tag.isoformat(), "%g" % round(werte.get(tag, 0) / 1e9, 6)))
            tag += datetime.timedelta(days=1)
        gzip_write(os.path.join(OUT_DIR, reihe + ".csv.gz"), rows)
        meta[reihe] = {
            "einheit": "Milliarden USD Nennwert",
            "beschreibung": "Dauerhafte Offenmarktgeschaefte der New York Fed in %s: angenommene Kaeufe minus Verkaeufe am Operationstag; 0 = keine Operation. Enthaelt kleine Testoperationen (meist 25 bis 75 Mio USD). Quelle: Federal Reserve Bank of New York, Nutzung nach deren Terms of Use." % texte[reihe],
            "quelle_url": BASIS,
            "verdichtung": "Summe der Operationen je Kalendertag (New York)",
            "publikation": "taeglich (Ergebnis wird unmittelbar nach Schluss der Operation am selben Tag auf newyorkfed.org veroeffentlicht; Feld lastUpdated aktueller Operationen liegt Sekunden nach closeTime)",
            "verfuegbar_nach_tagen": 0,
            "revidiert": False,
        }
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
