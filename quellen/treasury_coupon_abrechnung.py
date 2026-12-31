#!/usr/bin/env python3
"""Abrechnungsvolumen neuer US-Treasury-Coupons (Notes, Bonds, TIPS, FRN) je Kalendertag.

coupon_abrechnung_mrd = Summe der zugeteilten Betraege (grand_total_par_awarded) aller Auktionen von Notes und Bonds,
deren Ausgabetag (issue_date, Tag der Bezahlung) auf den Tag faellt, in Mrd. USD; 0 an Tagen ohne Ausgabe.
Bills zaehlen nicht mit. Betrag und Tag stehen mit dem Auktionsergebnis fest, also vor dem Ausgabetag;
eine Auktion, die nicht vor dem Ausgabetag lag, bricht den Lauf ab. Nur Standardbibliothek, ganze Historie.
"""
import datetime
import gzip
import io
import json
import os
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vorfassung  # noqa: E402

ID = "treasury_coupon_abrechnung"
REIHE = "coupon_abrechnung_mrd"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
BASIS = "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting/od/treasury_securities_auctions_v2"
START = datetime.date(1980, 1, 1)  # erstes volles Jahr der Quelle (Beginn November 1979)
TAG = datetime.timedelta(days=1)


def holen():
    zeilen, seite = [], 1
    while True:
        url = (BASIS + "?fields=cusip,issue_date,comp_auction_close_date,security_type,grand_total_par_awarded"
               "&filter=security_type:in:(Note,Bond)&sort=issue_date,cusip,comp_auction_close_date"
               "&page[number]=%d&page[size]=1000" % seite)
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=30) as r:
            p = json.loads(r.read().decode("utf-8"))
        zeilen.extend(p["data"])
        if not p["data"] and seite < p["meta"]["total-pages"]:
            raise SystemExit("Abruffehler: leere Seite %d" % seite)
        if seite >= p["meta"]["total-pages"]:
            break
        seite += 1
    if len(zeilen) != p["meta"]["total-count"]:
        raise SystemExit("Abruffehler: %d von %d Datensaetzen" % (len(zeilen), p["meta"]["total-count"]))
    return zeilen


def main():
    heute = datetime.datetime.now(datetime.timezone.utc).date()
    summe, gesehen = {}, set()
    for z in holen():
        tag = datetime.date.fromisoformat(z["issue_date"])
        if tag < START or tag > heute:
            continue
        schluessel = (z["cusip"], z["issue_date"], z["comp_auction_close_date"])
        if schluessel in gesehen:
            raise SystemExit("Doppelter Datensatz %s" % (schluessel,))
        gesehen.add(schluessel)
        if z["comp_auction_close_date"] >= z["issue_date"]:
            raise SystemExit("Auktion nicht vor dem Ausgabetag: %s" % (schluessel,))
        if z["grand_total_par_awarded"] in (None, "", "null"):
            raise SystemExit("Betrag fehlt: %s" % (schluessel,))
        summe[tag] = summe.get(tag, 0.0) + float(z["grand_total_par_awarded"]) / 1e9
    reihe, d = [], START
    while d <= heute:
        reihe.append((d.isoformat(), round(summe.get(d, 0.0), 4)))
        d += TAG
    pfad = os.path.join(OUT_DIR, REIHE + ".csv.gz")
    vorfassung.pruefe(pfad, reihe, ID + ":" + REIHE, art="ereignis")
    os.makedirs(OUT_DIR, exist_ok=True)
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        gz.write(b"datum,wert\n")
        for t, v in reihe:
            gz.write(("%s,%s\n" % (t, v)).encode())
    with open(pfad, "wb") as f:
        f.write(buf.getvalue())
    meta = {REIHE: {
        "einheit": "Mrd. USD",
        "beschreibung": "Zugeteilter Betrag neuer US-Treasury-Coupons (Notes, Bonds, inkl. TIPS und FRN, ohne Bills), "
                        "die an diesem Tag ausgegeben und bezahlt werden; 0 ohne Ausgabe. Brutto, Rueckzahlungen "
                        "faelliger Papiere sind nicht abgezogen",
        "quelle_url": BASIS,
        "verdichtung": "Summe je Ausgabetag (issue_date)",
        "verfuegbar_nach_tagen": 0,
        "publikation": "taeglich: Betrag und Ausgabetag nennt das Auktionsergebnis am Auktionstag; im Datensatz liegt "
                       "jede Auktion vor dem Ausgabetag (Skript prueft das), der Wert ist am Ausgabetag also bekannt.",
        "revidiert": False,
        "status": "aktiv",
    }}
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)
    print(REIHE, len(reihe), reihe[0], reihe[-1], "Ausgabetage", len(summe))


if __name__ == "__main__":
    main()
