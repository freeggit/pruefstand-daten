#!/usr/bin/env python3
"""Brasilien, Renditen festverzinslicher Staatspapiere aus dem Tesouro Direto (Tesouro Prefixado mit und ohne
Halbjahreskupon), Kaufsatz am Morgen, je Handelstag. Eine CSV-Datei, ohne Login/Schluessel, Lizenz ODbL.
Je Tag wird das Papier genommen, dessen Restlaufzeit dem Ziel am naechsten liegt; nichts wird interpoliert.
Liegt kein Papier im Fenster, entfaellt der Tag."""
import csv
import datetime as dt
import gzip
import io
import json
import os
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vorfassung  # noqa: E402

ID = "tesouro_direto_kurve"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
SEITE = "https://www.tesourotransparente.gov.br/ckan/dataset/taxas-dos-titulos-ofertados-pelo-tesouro-direto"
URL = ("https://www.tesourotransparente.gov.br/ckan/dataset/df56aa42-484a-4a59-8184-7676580c81e3/resource/"
       "796d2059-14e9-44e3-80c9-2d9e30b405c1/download/precotaxatesourodireto.csv")
D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
TYPEN = ("Tesouro Prefixado", "Tesouro Prefixado com Juros Semestrais")
ZIEL = {"10": (10.0, 8.0, 12.0), "2": (2.0, 1.25, 2.75), "1": (1.0, 0.5, 1.5)}


def hole():
    for versuch in range(3):
        try:
            req = urllib.request.Request(URL, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                roh = r.read()
                soll = r.headers.get("Content-Length")
            if soll and int(soll) != len(roh):
                raise OSError("unvollstaendige Antwort")
            return roh.decode("latin-1")
        except urllib.error.HTTPError as e:
            if e.code < 500 or versuch == 2:
                raise
        except OSError:
            if versuch == 2:
                raise
        time.sleep(3)


def datum(s):
    return dt.datetime.strptime(s, "%d/%m/%Y").date()


def main():
    tage = {}
    for z in csv.DictReader(io.StringIO(hole()), delimiter=";"):
        if z["Tipo Titulo"] not in TYPEN or not z["Taxa Compra Manha"].strip():
            continue
        t, v = datum(z["Data Base"]), datum(z["Data Vencimento"])
        satz = float(z["Taxa Compra Manha"].replace(".", "").replace(",", "."))
        if satz <= 0:   # 0,00 = kein Kaufsatz gestellt
            continue
        # zweites Feld: bei gleicher Laufzeit das Papier ohne Kupon
        tage.setdefault(t, []).append(((v - t).days / 365.25, TYPEN.index(z["Tipo Titulo"]), satz))
    reihen = {"niveau": [], "steilheit": [], "kurz": []}
    for t in sorted(tage):
        w = {}
        for name, (ziel, von, bis) in ZIEL.items():
            k = [(abs(l - ziel), typ, satz) for l, typ, satz in tage[t] if von <= l <= bis]
            if k:
                w[name] = min(k)[2]
        if "10" in w:
            reihen["niveau"].append((t.isoformat(), "%.2f" % w["10"]))
            if "2" in w:
                reihen["steilheit"].append((t.isoformat(), "%.2f" % (w["10"] - w["2"])))
        if "1" in w:
            reihen["kurz"].append((t.isoformat(), "%.2f" % w["1"]))
    if len(tage) < 5480 or min(tage).isoformat() != "2004-12-31" or any(len(v) < 2000 for v in reihen.values()):
        raise SystemExit("Abruffehler: Reihe unvollstaendig (%d Tage)" % len(tage))
    os.makedirs(D, exist_ok=True)
    for r, zeilen in reihen.items():
        vorfassung.pruefe(os.path.join(D, r + ".csv.gz"), zeilen, ID + ":" + r, art="vorhanden")
    for r, zeilen in reihen.items():
        with open(os.path.join(D, r + ".csv.gz"), "wb") as f:
            f.write(gzip.compress(("datum,wert\n" + "".join("%s,%s\n" % z for z in zeilen)).encode(), mtime=0))
    texte = {
        "niveau": ("Prozent", "Brasilien, Rendite des festverzinslichen Staatspapiers mit Restlaufzeit am naechsten bei 10 Jahren (Fenster 8 bis 12 Jahre)"),
        "steilheit": ("Prozentpunkte", "Brasilien, Rendite rund 10 Jahre (Fenster 8 bis 12) minus rund 2 Jahre (Fenster 1,25 bis 2,75), gleicher Tag"),
        "kurz": ("Prozent", "Brasilien, Rendite des festverzinslichen Staatspapiers mit Restlaufzeit am naechsten bei 1 Jahr (Fenster 0,5 bis 1,5 Jahre; 3 Monate nicht durchgehend vorhanden)")}
    meta = {}
    for r, (einheit, text) in texte.items():
        meta[r] = {
            "einheit": einheit,
            "beschreibung": text + ". Kaufsatz am Morgen im Tesouro Direto; beim Wechsel des naechstgelegenen Papiers sind Spruenge moeglich (steilheit bis rund 1,2 Prozentpunkte). Quelle: Tesouro Nacional, Tesouro Transparente, Lizenz ODbL.",
            "quelle_url": SEITE,
            "verdichtung": "keine (Tageswert; ein Papier je Tag und Laufzeit, keine Interpolation)",
            "verfuegbar_nach_tagen": 1,
            "publikation": "taeglich: laut Metadaten (taxa.pdf, Tempestividade) 'Divulgacao no primeiro dia util apos o fechamento do mercado secundario', also am folgenden Werktag; darum 1 Tag.",
            "revidiert": False,
            "status": "aktiv"}
    with open(os.path.join(D, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
