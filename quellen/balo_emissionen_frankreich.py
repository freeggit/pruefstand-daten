#!/usr/bin/env python3
"""BALO (Bulletin des annonces legales obligatoires, Frankreich): Anzahl Anzeigen je Tag in der Rubrik
«Emissions et cotations - Valeurs francaises» (Kapitalerhoehungen, Boersenzulassungen, Bezugs- und
Umtauschrechte, Fondsanteile), ab 2006.
Quelle: DILA, Datensatz «balo» (Licence Ouverte 2.0), ohne Login/Schluessel. Datum = Erscheinungstag des
Bulletins. Tage ohne Anzeige oder ohne Bulletin = 0. Bulletins mit Datum nach heute (UTC) werden weggelassen.
Beginn 2006, weil die Rubrik bis September 2005 teilweise nicht nach franzoesisch/auslaendisch getrennt war.
Ein Abruffehler erscheint nie als Daten: Summe und Gesamtzahl der Quelle muessen uebereinstimmen."""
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

ID = "balo_emissionen_frankreich"
REIHE = "emissionen"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
B = "https://journal-officiel-datadila.opendatasoft.com/api/explore/v2.1/catalog/datasets/balo/"
D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
START = dt.date(2006, 1, 1)


def hole(pfad, **q):
    url = B + pfad + "?" + urllib.parse.urlencode(q)
    for versuch in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError:
            raise
        except OSError:
            if versuch == 2:
                raise
            time.sleep(3)


def main():
    heute = dt.datetime.now(dt.timezone.utc).date()
    wo = "dateparution>=date'%s'" % START
    alle = hole("exports/json", select="count(*) as n", where=wo, group_by="dateparution,facette_categorie_libelle")
    soll = hole("records", where=wo, limit=0)["total_count"]
    if not alle or sum(z["n"] for z in alle) != soll:
        raise SystemExit("Abruffehler: Summe der Gruppen ungleich Gesamtzahl %s" % soll)
    bulletins, zahl = set(), {}
    for z in alle:
        d = z["dateparution"][:10]
        bulletins.add(d)
        if (z["facette_categorie_libelle"] or "") == "EMISSIONS ET COTATIONS##Valeurs françaises":
            zahl[d] = zahl.get(d, 0) + z["n"]
    if sum(zahl.values()) < 3000 or len(bulletins) < 3000:
        raise SystemExit("Abruffehler: Antwort unvollstaendig (%d Anzeigen, %d Bulletins)" % (sum(zahl.values()), len(bulletins)))
    ende = min(heute, dt.date.fromisoformat(max(bulletins)))
    zeilen, t = [], START
    while t <= ende:
        zeilen.append((t.isoformat(), zahl.get(t.isoformat(), 0)))
        t += dt.timedelta(days=1)
    os.makedirs(D, exist_ok=True)
    pfad = os.path.join(D, REIHE + ".csv.gz")
    vorfassung.pruefe(pfad, zeilen, ID + ":" + REIHE, art="ereignis")
    with open(pfad, "wb") as f:
        f.write(gzip.compress(("datum,wert\n" + "".join("%s,%d\n" % z for z in zeilen)).encode(), mtime=0))
    meta = {REIHE: {
        "einheit": "Anzeigen je Tag",
        "beschreibung": "Anzahl Pflichtanzeigen franzoesischer Emittenten im BALO, Rubrik «Emissions et cotations - Valeurs francaises» (Kapitalerhoehungen, Zulassungen, Bezugsrechte, auch Anteile geschlossener Immobilienfonds); 0 an Tagen ohne Anzeige oder ohne Bulletin. Quelle: DILA, Licence Ouverte 2.0.",
        "quelle_url": B + "records",
        "verdichtung": "Summe je Erscheinungstag",
        "verfuegbar_nach_tagen": 0,
        "publikation": "taeglich: datum ist der Erscheinungstag des amtlichen Bulletins, das montags, mittwochs und freitags erscheint (seit 1.7.2005 nur elektronisch, maire-info.com vom 27.6.2005; Rhythmus in den Daten nachgeprueft).",
        "revidiert": False}}
    with open(os.path.join(D, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
