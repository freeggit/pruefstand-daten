#!/usr/bin/env python3
"""US-Treasury, Daily Treasury Statement, Tabelle II: Einkommenssteuer-Rueckzahlungen an Privatpersonen je Tag."""
import gzip
import io
import json
import os
import urllib.parse
import urllib.request

ID = "treasury_dts_steuerrueckzahlungen"
BASE = "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting/dts/deposits_withdrawals_operating_cash"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
# Reine Umbenennungen derselben Zeile, ohne Ueberschneidung (Wechsel am 14.02.2023).
NAMEN = [
    "IRS Tax Refunds Individual (EFT)",
    "Taxes - Individual Tax Refunds (EFT)",
]
# Vor Oktober 2012 steht die Zeile nur an einzelnen Tagen (meist freitags) unter "Other Withdrawals"; nicht lueckenlos taeglich.
BEGINN = "2012-10-01"


def hole(name):
    params = {
        "filter": "transaction_type:eq:Withdrawals,record_date:gte:%s,transaction_catg:eq:%s" % (BEGINN, name),
        "sort": "record_date",
        "page[size]": "10000",
    }
    req = urllib.request.Request(BASE + "?" + urllib.parse.urlencode(params), headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        j = json.loads(r.read().decode("utf-8"))
    if int(j["meta"]["total-pages"]) > 1 or not j["data"]:
        raise SystemExit("Abruffehler %s: %s liefert %s Seiten, %d Zeilen; bisherige Datei bleibt"
                         % (ID, name, j["meta"]["total-pages"], len(j["data"])))
    return j["data"]


def main():
    werte = {}
    for name in NAMEN:
        for z in hole(name):
            d = z["record_date"]
            if d in werte:
                raise SystemExit("Abruffehler %s: doppelter Tag %s; bisherige Datei bleibt" % (ID, d))
            v = z["transaction_today_amt"]
            if v in (None, "", "null"):
                continue
            werte[d] = float(v)
    os.makedirs(OUT_DIR, exist_ok=True)
    text = "datum,wert\n" + "".join("%s,%g\n" % (d, werte[d]) for d in sorted(werte))
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        gz.write(text.encode("utf-8"))
    with open(os.path.join(OUT_DIR, "privatpersonen.csv.gz"), "wb") as f:
        f.write(buf.getvalue())
    meta = {"privatpersonen": {
        "einheit": "Millionen USD",
        "beschreibung": "Elektronisch ausbezahlte Einkommenssteuer-Rueckzahlungen des US-Bundes an Privatpersonen je Geschaeftstag (netto, Ruecklaeufer negativ; enthaelt 2020 und 2021 Pandemie-Direktzahlungen), Daily Treasury Statement, Tabelle II",
        "quelle_url": BASE,
        "verdichtung": "keine (bereits taeglich)",
        "publikation": "taeglich (US-Finanzministerium, Cash and Debt Forecasting: DTS bis 16 Uhr ET am folgenden Geschaeftstag; ueber Wochenenden und Feiertage entsprechend spaeter)",
        "verfuegbar_nach_tagen": 1,
        "revidiert": False,
    }}
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
