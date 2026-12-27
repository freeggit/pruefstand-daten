#!/usr/bin/env python3
"""EU-Fusionskontrolle: taegliche Anzahl im Amtsblatt (Reihe C) bekanntgemachter Anmeldungen von Zusammenschluessen.
Quelle: Cellar-SPARQL des Amts fuer Veroeffentlichungen, https://publications.europa.eu/webapi/rdf/sparql
(ohne Login/Schluessel; Metadaten frei weiterverwendbar, Beschluss 2011/833/EU).
Gezaehlt: Werke mit englischem Titel '... notification of a (proposed) concentration ...', ohne Berichtigungen;
gleicher Titel am gleichen Tag zaehlt einmal. datum = Dokumentdatum = Erscheinungstag des Amtsblatts
(geprueft 27.12.2026 an allen Werken 1990-2025: eine einzige Abweichung, 2007).
Jeder Kalendertag ab 1990-09-21 (Geltungsbeginn der Verordnung 4064/89) bis gestern (UTC), 0 = keine Anmeldung.
Cache je abgeschlossenes Jahr (cache/<jahr>.json); laufendes Jahr und bis Ende Maerz auch das Vorjahr je Lauf neu."""
import collections
import concurrent.futures as cf
import datetime as dt
import gzip
import json
import os
import re
import time
import urllib.parse
import urllib.request

ID = "eu_fusionsanmeldungen_amtsblatt"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
EP = "https://publications.europa.eu/webapi/rdf/sparql"
D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
C = os.path.join(D, "cache")
START = dt.date(1990, 9, 21)
Q = """PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
SELECT DISTINCT ?w ?d ?t WHERE { ?w cdm:work_date_document ?d .
FILTER(?d >= "%s"^^xsd:date && ?d <= "%s"^^xsd:date)
?e cdm:expression_belongs_to_work ?w ; cdm:expression_uses_language <http://publications.europa.eu/resource/authority/language/ENG> ;
 cdm:expression_title ?t . FILTER(REGEX(STR(?t),"notification of a (proposed )?concentration","i")) }"""
AUS = re.compile(r"corrigend", re.I)


def abfrage(von, bis):
    body = urllib.parse.urlencode({"query": Q % (von, bis)}).encode()
    req = urllib.request.Request(EP, data=body, headers={"User-Agent": UA, "Accept": "application/sparql-results+json"})
    for versuch in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)["results"]["bindings"]
        except Exception:  # noqa: BLE001
            if versuch == 2:
                raise
            time.sleep(2 + 3 * versuch)


def jahr_holen(jahr):
    funde = set()
    for von, bis in (("01-01", "06-30"), ("07-01", "12-31")):
        for b in abfrage("%d-%s" % (jahr, von), "%d-%s" % (jahr, bis)):
            titel = " ".join(b["t"]["value"].split())
            if not AUS.search(titel):
                funde.add((b["d"]["value"][:10], titel))
    return dict(sorted(collections.Counter(d for d, _ in funde).items()))


def jahr_laden(jahr, heute):
    pfad = os.path.join(C, "%d.json" % jahr)
    offen = jahr == heute.year or (jahr == heute.year - 1 and heute.month <= 3)
    if not offen and os.path.isfile(pfad):
        with open(pfad, encoding="utf-8") as f:
            return json.load(f)
    werte = jahr_holen(jahr)
    if jahr < heute.year and not werte:
        raise SystemExit("Jahr %d ohne Treffer" % jahr)
    if not offen:
        with open(pfad, "w", encoding="utf-8") as f:
            json.dump(werte, f)
    return werte


def main():
    heute = dt.datetime.now(dt.timezone.utc).date()
    os.makedirs(C, exist_ok=True)
    zahl = {}
    with cf.ThreadPoolExecutor(3) as ex:
        for w in ex.map(lambda j: jahr_laden(j, heute), range(START.year, heute.year + 1)):
            zahl.update(w)
    letzter_fund = max(zahl)
    if (heute - dt.date.fromisoformat(letzter_fund)).days > 30:
        raise SystemExit("keine Anmeldung seit " + letzter_fund)
    zeilen, d = ["datum,wert"], START
    while d < heute:
        zeilen.append("%s,%d" % (d, zahl.get(d.isoformat(), 0)))
        d += dt.timedelta(days=1)
    with open(os.path.join(D, "anmeldungen.csv.gz"), "wb") as f:
        f.write(gzip.compress(("\n".join(zeilen) + "\n").encode(), mtime=0))
    meta = {"anmeldungen": {
        "einheit": "Anzahl je Tag",
        "beschreibung": "Bekanntmachungen «Prior notification of a concentration» der EU-Fusionskontrolle im Amtsblatt, Reihe C; 0 = keine an diesem Tag. Das Amtsblatt erscheint rund eine Woche nach der Anmeldung bei der Kommission.",
        "quelle_url": EP,
        "verdichtung": "Anzahl je Kalendertag",
        "verfuegbar_nach_tagen": 0,
        "publikation": "taeglich: datum = Erscheinungstag des Amtsblatts; Art. 4 Abs. 3 der Verordnung 139/2004 (vorher 4064/89) verlangt die Veroeffentlichung der Anmeldung.",
        "revidiert": False}}
    with open(os.path.join(D, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
