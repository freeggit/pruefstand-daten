#!/usr/bin/env python3
# USDA FGIS: zur Ausfuhr geprueftes Getreide (Export Grain Inspection), Tonnen je Pruefscheintag ab 1983.
# Eine CSV je Jahr des Scheins (CY1983.csv ...), je Zeile ein Pruefschein: "Thursday" = Ende der Berichtswoche,
# "Cert Date" = Tag des Scheins. Abgeschlossene Jahre aendern sich kaum; darum fragt das Skript jedes Jahr mit
# If-Modified-Since an (304 = unveraendert, dann gilt die Tagessumme aus jahre.json.gz).
# Gezaehlt werden nur Scheine, deren Tag in der Berichtswoche liegt (0 bis 6 Tage vor dem Donnerstag):
# spaeter nachgereichte Scheine waren beim ersten Wochenbericht noch nicht oeffentlich.
import concurrent.futures
import csv
import datetime
import gzip
import io
import json
import os
import time
import urllib.error
import urllib.request

import vorfassung

ID = "usda_fgis_getreideexporte"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
STAND = os.path.join(OUT_DIR, "jahre.json.gz")
URL = "https://fgisonline.ams.usda.gov/ExportGrainReport/CY%d.csv"
ERSTES_JAHR = 1983
ARTEN = {"CORN": ("mais", "Mais"), "SOYBEANS": ("sojabohnen", "Sojabohnen"), "WHEAT": ("weizen", "Weizen")}


def tag(s):
    return datetime.datetime.strptime(s.strip(), "%Y%m%d").date()


def lies_stand():
    try:
        with gzip.open(STAND, "rt", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, EOFError, ValueError):
        return {}


def hole(jahr, seit):
    """(Text, Last-Modified); (None, seit) bei 304; (None, None) bei 404."""
    kopf = {"User-Agent": UA}
    if seit:
        kopf["If-Modified-Since"] = seit
    for versuch in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(URL % jahr, headers=kopf), timeout=30) as r:
                return r.read().decode("latin-1"), r.headers.get("Last-Modified")
        except urllib.error.HTTPError as e:
            if e.code == 304:
                return None, seit
            if e.code == 404:
                return None, None
            if e.code < 500 or versuch == 2:   # 403 und 429 sind Befunde, kein neuer Versuch
                raise
        except OSError:
            if versuch == 2:
                raise
        time.sleep(3)


def verdichte(text, jahr):
    wochen, summen, alle, spaet = set(), {a: {} for a in ARTEN}, 0.0, 0.0
    for z in csv.DictReader(io.StringIO(text)):
        do, schein = tag(z["Thursday"]), tag(z["Cert Date"])
        if schein.year != jahr:
            raise SystemExit("CY%d: Schein vom %s" % (jahr, schein))
        if do.weekday() != 3 or not datetime.date(jahr, 1, 1) <= do <= datetime.date(jahr + 1, 1, 31):
            raise SystemExit("CY%d: unerwartetes Wochenende %s" % (jahr, do))
        wochen.add(do.isoformat())
        if z["Grain"].strip() not in ARTEN:
            continue
        t = float(z["Metric Ton"] or 0)
        alle += t
        if not 0 <= (do - schein).days <= 6:
            spaet += t
            continue
        s = summen[z["Grain"].strip()]
        s[schein.isoformat()] = s.get(schein.isoformat(), 0.0) + t
    if not wochen:
        raise SystemExit("CY%d: keine Zeilen" % jahr)
    return {"wochen": sorted(wochen), "summen": summen, "tonnen": alle, "ausserhalb": spaet}


def schreibe_gz(pfad, text):
    with open(pfad, "wb") as f:
        with gzip.GzipFile(filename="", fileobj=f, mode="wb", mtime=0) as g:
            g.write(text.encode("utf-8"))


def main():
    heute = datetime.datetime.now(datetime.timezone.utc).date()
    stand = lies_stand()
    jahre = range(ERSTES_JAHR, heute.year + 1)
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        antworten = list(pool.map(lambda j: hole(j, stand.get(str(j), {}).get("last_modified")), jahre))
    for jahr, (text, lm) in zip(jahre, antworten):
        if text is None and lm is None:
            if jahr == heute.year and heute < datetime.date(jahr, 1, 20):
                continue      # erste Datei des Jahres erscheint mit dem ersten Wochenbericht
            raise SystemExit("CY%d: HTTP 404" % jahr)
        if text is not None:
            stand[str(jahr)] = dict(verdichte(text, jahr), last_modified=lm)
    wochen = sorted({w for j in stand.values() for w in j["wochen"]})
    letzte = datetime.date.fromisoformat(wochen[-1])
    if (heute - letzte).days > 14:
        raise SystemExit("nicht mehr fortgeschrieben: letzte Berichtswoche endet %s" % letzte)
    tage = []
    for w in wochen:          # Wochen ohne Datei-Zeilen bleiben Luecke, innerhalb einer Woche gilt 0
        do = datetime.date.fromisoformat(w)
        tage += [(do - datetime.timedelta(days=i)).isoformat() for i in range(6, -1, -1)]
    # Die Woche ueber den Jahreswechsel steht in zwei Dateien; Tage ohne Jahresdatei sind unbekannt, nicht 0.
    tage = [d for d in tage if d[:4] in stand]
    os.makedirs(OUT_DIR, exist_ok=True)
    meta, ausgabe = {}, {}
    for art, (reihe, name) in ARTEN.items():
        werte = {}
        for j in stand.values():
            for d, t in j["summen"][art].items():
                werte[d] = werte.get(d, 0.0) + t
        zeilen = [(d, round(werte.get(d, 0.0))) for d in tage]
        pfad = os.path.join(OUT_DIR, reihe + ".csv.gz")
        vorfassung.pruefe(pfad, zeilen, ID + ":" + reihe, art="summe")
        ausgabe[pfad] = "datum,wert\n" + "".join("%s,%d\n" % z for z in zeilen)
        meta[reihe] = {
            "einheit": "Tonnen je Tag",
            "beschreibung": "%s: in den USA zur Ausfuhr geprueftes und gewogenes Getreide, Tonnen nach Tag des "
                            "Pruefscheins, 0 an Tagen ohne Schein. Nur Scheine aus der laufenden Berichtswoche "
                            "(Freitag bis Donnerstag); spaeter gemeldete Scheine fehlen." % name,
            "quelle_url": "https://fgisonline.ams.usda.gov/ExportGrainReport/default.aspx",
            "verdichtung": "Summe je Tag",
            "verfuegbar_nach_tagen": 11,
            "publikation": "woechentlich (USDA-Bericht WA_GR101 «Grains Inspected and/or Weighed for Export» jeweils "
                           "montags fuer die Woche bis Donnerstag; Freitagswert also nach 10 Tagen, bei Feiertag am "
                           "Montag nach 11)",
            "revidiert": False,
        }
    for pfad, text in ausgabe.items():
        schreibe_gz(pfad, text)
    schreibe_gz(STAND, json.dumps(stand, sort_keys=True))
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
