#!/usr/bin/env python3
"""Banco Central do Brasil, Umfrage Focus (Sistema Expectativas de Mercado): Median der erwarteten Inflation IPCA
der naechsten 12 Monate, geglaettet (Suavizada = S), je Arbeitstag ab 2001-12-12.
Quelle: Olinda-Schnittstelle, eine Anfrage, ohne Login/Schluessel, Lizenz ODbL.
baseCalculo 0 = Erwartungen der letzten 30 Tage (die im Focus-Bericht genannte Zaehlung).
Ein Abruffehler erscheint nie als Daten: unvollstaendige Antworten brechen ab."""
import datetime as dt
import gzip
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vorfassung  # noqa: E402

ID = "bcb_focus_inflationserwartung"
REIHE = "ipca_12m_median"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
BASIS = "https://olinda.bcb.gov.br/olinda/servico/Expectativas/versao/v1/odata/ExpectativasMercadoInflacao12Meses"
SEITE = "https://dadosabertos.bcb.gov.br/dataset/expectativas-mercado"
D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
HOECHSTZAHL = 100000


def hole():
    q = urllib.parse.urlencode({
        "$top": HOECHSTZAHL,
        "$filter": "Indicador eq 'IPCA' and Suavizada eq 'S' and baseCalculo eq 0",
        "$orderby": "Data",
        "$select": "Indicador,Data,Suavizada,Mediana,baseCalculo",
        "$format": "json"}, quote_via=urllib.parse.quote, safe="$,'")
    for versuch in range(3):
        try:
            req = urllib.request.Request(BASIS + "?" + q, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))["value"]
        except urllib.error.HTTPError as e:
            if e.code < 500 or versuch == 2:
                raise
        except OSError:
            if versuch == 2:
                raise
        time.sleep(3)


def main():
    werte = {}
    satz = hole()
    for z in satz:
        if z["Indicador"] != "IPCA" or z["Suavizada"] != "S" or z["baseCalculo"] != 0:
            raise SystemExit("Abruffehler: Filter nicht angewandt")
        t = dt.date.fromisoformat(z["Data"][:10]).isoformat()
        if t in werte:
            raise SystemExit("Abruffehler: doppelter Tag %s" % t)
        if z["Mediana"] is not None:
            werte[t] = z["Mediana"]
    if len(satz) >= HOECHSTZAHL or len(werte) < 6200 or min(werte) != "2001-12-12":
        raise SystemExit("Abruffehler: Reihe unvollstaendig (%d Werte)" % len(werte))
    zeilen = sorted(werte.items())
    os.makedirs(D, exist_ok=True)
    pfad = os.path.join(D, REIHE + ".csv.gz")
    vorfassung.pruefe(pfad, zeilen, ID + ":" + REIHE, art="vorhanden")
    with open(pfad, "wb") as f:
        f.write(gzip.compress(("datum,wert\n" + "".join("%s,%s\n" % z for z in zeilen)).encode(), mtime=0))
    meta = {REIHE: {
        "einheit": "Prozent",
        "beschreibung": "Median der Markterwartungen fuer die brasilianische Inflation (IPCA) der naechsten 12 Monate, geglaettet, aus der Umfrage Focus bei Banken, Fonds und Beratern; Stand je Arbeitstag 17 Uhr Brasilia, Erwartungen der letzten 30 Tage. Quelle: Banco Central do Brasil, Sistema Expectativas de Mercado, Lizenz ODbL.",
        "quelle_url": SEITE,
        "verdichtung": "keine (ein Wert je Arbeitstag)",
        "verfuegbar_nach_tagen": 8,
        "publikation": "woechentlich: laut FAQ 13 der Zentralbank erscheinen Bericht und Tagesreihen montags um 8.30 Uhr mit den Daten bis zum Freitag davor, laut Datenportal am ersten Arbeitstag der Woche. 8 Tage decken einen Feiertag am Montag; in der Karnevalswoche kann der Montagswert erst nach 9 Tagen vorliegen.",
        "revidiert": False}}
    with open(os.path.join(D, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
