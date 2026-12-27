#!/usr/bin/env python3
"""Kolumbien: amtlicher Dollarkurs TRM (Tasa de Cambio Representativa del Mercado), COP je USD, ab 1991-12-02.
Quelle: Superintendencia Financiera de Colombia ueber datos.gov.co (Datensatz 32sa-8pi3, CC BY-SA 4.0),
ohne Login/Schluessel. datum = vigenciadesde (erster Gueltigkeitstag); der Kurs entsteht aus den Geschaeften
des vorangehenden Bankarbeitstags und ist am Vorabend bekannt. Folgetage derselben Gueltigkeit (Wochenende,
Feiertage) werden NICHT aufgefuellt. Kurse mit Gueltigkeit nach heute (UTC) werden weggelassen."""
import csv
import datetime as dt
import gzip
import io
import json
import os
import urllib.request

ID = "kolumbien_trm_usd_cop"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
URL = "https://www.datos.gov.co/resource/32sa-8pi3.csv?$limit=50000&$order=vigenciadesde"
D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)


def main():
    req = urllib.request.Request(URL, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        text = r.read().decode("utf-8")
    heute = dt.datetime.now(dt.timezone.utc).date().isoformat()
    werte = {}
    for z in csv.DictReader(io.StringIO(text)):
        d = dt.date.fromisoformat(z["vigenciadesde"][:10]).isoformat()
        if z["unidad"] != "COP" or d > heute:
            continue
        v = float(z["valor"])
        if d in werte and werte[d] != v:
            raise SystemExit("widerspruechliche Doppel am " + d)
        werte[d] = v
    if len(werte) < 8000 or min(werte) > "1991-12-31" or not all(100 < v < 20000 for v in werte.values()):
        raise SystemExit("Antwort unvollstaendig oder unplausibel: %d Werte" % len(werte))
    os.makedirs(D, exist_ok=True)
    out = "datum,wert\n" + "".join("%s,%s\n" % (d, werte[d]) for d in sorted(werte))
    with open(os.path.join(D, "usdcop.csv.gz"), "wb") as f:
        f.write(gzip.compress(out.encode(), mtime=0))
    meta = {"usdcop": {
        "einheit": "COP je USD",
        "beschreibung": "Amtlicher Dollarkurs Kolumbiens (TRM): volumengewichtetes Mittel der Kassageschaefte des vorangehenden Bankarbeitstags; datum = erster Gueltigkeitstag. Quelle: Superintendencia Financiera de Colombia, datos.gov.co, CC BY-SA 4.0.",
        "quelle_url": "https://www.datos.gov.co/d/32sa-8pi3",
        "verdichtung": "keine (Tageswert)",
        "verfuegbar_nach_tagen": 0,
        "publikation": "taeglich: der Kurs wird aus den Geschaeften des Vortags berechnet und vor dem Gueltigkeitstag bekanntgegeben (Banco de la Republica, Circular DOAM-146 vom 4.11.2020: Berechnung aus den Geschaeften des Tages, gueltig ab dem Folgetag).",
        "revidiert": False}}
    with open(os.path.join(D, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
