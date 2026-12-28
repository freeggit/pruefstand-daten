#!/usr/bin/env python3
"""FOMC-Ueberraschung aus der 2-jaehrigen Treasury-Rendite (Fed Board H.15,
gemeinfrei). Bauregel (Empfehlung K2, Auftrag Reto 21.11.2026), unveraendert:
an jedem FOMC-Entscheidtag (kalender_ereignisse:fomc_sitzung) Rendite Schluss
Entscheidtag minus Schluss Vortag; dovish = 1, wenn die Aenderung unter -1
Standardabweichung der Aenderungen an den vorangehenden 24 FOMC-Tagen liegt,
hawkish = 1, wenn sie ueber +1 Standardabweichung liegt; sonst 0.
Festlegungen: Standardabweichung der Stichprobe (n-1), Vergleich strikt,
Vortag = letzter Handelstag mit Wert. FOMC-Tage ohne H.15-Wert erhalten keine
Zeile und zaehlen nicht zu den 24. Die Reihe endet am letzten H.15-Tag, damit
ein Entscheidtag ohne veroeffentlichten Wert nie als 0 erscheint."""
import csv
import datetime
import gzip
import io
import json
import os
import statistics
import urllib.request

ID = "fomc_ueberraschung_dgs2"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
BASIS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu")
OUT_DIR = os.path.join(BASIS, ID)
FOMC = os.path.join(BASIS, "kalender_ereignisse", "fomc_sitzung.csv.gz")
URL = ("https://www.federalreserve.gov/datadownload/Output.aspx?rel=H15"
       "&series=bf17364827e38702b42a58cf8eaa3f78&lastobs=&from=&to="
       "&filetype=csv&label=include&layout=seriescolumn&type=package")
SPALTE = "RIFLGFCY02_N.B"
N = 24


def lade_rendite():
    req = urllib.request.Request(URL, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        zeilen = list(csv.reader(io.StringIO(r.read().decode("utf-8-sig"))))
    kopf = next(i for i, z in enumerate(zeilen) if z and z[0] == "Time Period")
    sp = zeilen[kopf].index(SPALTE)
    aus = []
    for z in zeilen[kopf + 1:]:
        if len(z) <= sp:
            continue
        try:
            # Basispunkte als ganze Zahl, damit keine Rundungsfehler entstehen
            aus.append((datetime.date.fromisoformat(z[0]), round(float(z[sp]) * 100)))
        except ValueError:
            continue  # ND = kein Wert
    aus.sort()
    if len(aus) < 12000:
        raise SystemExit("H.15 unvollstaendig: nur %d Werte" % len(aus))
    return aus


def lade_fomc():
    with gzip.open(FOMC, "rt", encoding="utf-8") as f:
        paare = [(z["datum"], z["wert"]) for z in csv.DictReader(f)]
    if not paare:
        raise SystemExit("fomc_sitzung leer")
    tage = {datetime.date.fromisoformat(d) for d, w in paare if float(w) == 1}
    return tage, datetime.date.fromisoformat(paare[-1][0])


def berechne(rendite, fomc, fomc_ende):
    aend = {rendite[i][0]: rendite[i][1] - rendite[i - 1][1] for i in range(1, len(rendite))}
    ende = min(rendite[-1][0], fomc_ende)
    signal, frueher, start = {}, [], None
    fehlt = set()
    for t in sorted(d for d in fomc if rendite[0][0] < d <= ende):
        if t not in aend:
            fehlt.add(t)
            continue
        if len(frueher) >= N:
            s = statistics.stdev(frueher[-N:])
            signal[t] = (int(aend[t] < -s), int(aend[t] > s))
            start = start or t
        frueher.append(aend[t])
    if start is None:
        raise SystemExit("zu wenige FOMC-Tage")
    dov, haw, t = [], [], start
    while t <= ende:
        if t not in fehlt:
            a, b = signal.get(t, (0, 0))
            dov.append((t.isoformat(), a))
            haw.append((t.isoformat(), b))
        t += datetime.timedelta(days=1)
    return dov, haw


def schreibe(name, reihe):
    os.makedirs(OUT_DIR, exist_ok=True)
    text = "datum,wert\n" + "".join("%s,%d\n" % z for z in reihe)
    pfad = os.path.join(OUT_DIR, name + ".csv.gz")
    with open(pfad + ".tmp", "wb") as f:
        f.write(gzip.compress(text.encode("utf-8"), mtime=0))
    os.replace(pfad + ".tmp", pfad)


def main():
    fomc, fomc_ende = lade_fomc()
    dov, haw = berechne(lade_rendite(), fomc, fomc_ende)
    meta = {}
    for name, reihe, regel in (
            ("fomc_ueberraschung_dovish_stand", dov, "unter -1"),
            ("fomc_ueberraschung_hawkish_stand", haw, "ueber +1")):
        schreibe(name, reihe)
        meta[name] = {
            "einheit": "Indikator (0/1)",
            "beschreibung": "1 an FOMC-Entscheidtagen, an denen die Aenderung der 2-jaehrigen Treasury-Rendite "
                            "(H.15, Schluss gegen Vortag) %s Standardabweichung der Aenderungen an den vorangehenden "
                            "24 FOMC-Tagen liegt, sonst 0. Vor dem 4.2.1994 gab die Fed den Entscheid nicht am "
                            "Sitzungstag bekannt; die Reihe misst dort nur die Marktbewegung am Sitzungstag." % regel,
            "quelle_url": "https://www.federalreserve.gov/releases/h15/",
            "verdichtung": "keine (Regel auf Tageswerten; Termine aus kalender_ereignisse:fomc_sitzung)",
            "verfuegbar_nach_tagen": 1,
            "publikation": "taeglich (Fed Board H.15 erscheint jeden Geschaeftstag mit den Werten des Vortags, "
                           "https://www.federalreserve.gov/releases/h15/)",
            "revidiert": False,
        }
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
