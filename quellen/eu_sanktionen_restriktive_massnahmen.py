#!/usr/bin/env python3
"""EU-Sanktionen: taegliche Anzahl Rechtsakte zu restriktiven Massnahmen (Sanktionen) im Amtsblatt der EU.
Quelle: Cellar-SPARQL-Endpunkt des Amts fuer Veroeffentlichungen, https://publications.europa.eu/webapi/rdf/sparql
(offen, ohne Login/Schluessel; Metadaten frei weiterverwendbar, Beschluss 2011/833/EU).
Datum = Veroeffentlichungstag im Amtsblatt (cdm:official-journal-act_date_publication, sonst Datum der
Amtsblatt-Ausgabe). Akte ohne Veroeffentlichungsdatum (Vorschlaege, Doppel ohne Amtsblatt) werden nicht gezaehlt.
Gezaehlt wird ein Werk, wenn ein englischer Titel mit '(Council|Commission) [Implementing|Delegated] Regulation|Decision'
beginnt und 'restrictive measures' enthaelt (Beschluesse GASP und Verordnungen, auch Aenderungen und Listen-
nachtraege); Berichtigungen ausgeschlossen.
Reihen: akte_alle; russland_ukraine (Titel nennt Russia/Russian/Ukraine/Crimea/Sevastopol); iran (Titel nennt Iran).
Jeder Kalendertag ab 2002-01-01 (vorher Begriff 'restrictive measures' kaum verwendet) bis gestern (UTC), 0 = kein Akt.
Cache je Jahr (cache/<jahr>.json, Abfrage je Monat, bei Zeitlimit halbiert); laufendes Jahr (im Januar auch Vorjahr) wird je Lauf neu geholt."""
import concurrent.futures as cf
import datetime as dt
import gzip
import io
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

ID = "eu_sanktionen_restriktive_massnahmen"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
EP = "https://publications.europa.eu/webapi/rdf/sparql"
D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
C = os.path.join(D, "cache")
START_JAHR = 1990
BUDGET = 150
REIHE_AB = dt.date(2002, 1, 1)
Q = """PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
SELECT DISTINCT ?w ?pa ?po ?t WHERE { ?w cdm:work_date_document ?d .
FILTER(?d >= "%s"^^xsd:date && ?d <= "%s"^^xsd:date)
?e cdm:expression_belongs_to_work ?w ; cdm:expression_uses_language <http://publications.europa.eu/resource/authority/language/ENG> ;
 cdm:expression_title ?t . FILTER(REGEX(STR(?t),"restrictive measures","i"))
OPTIONAL { ?w cdm:official-journal-act_date_publication ?pa }
OPTIONAL { ?w cdm:resource_legal_published_in_official-journal ?oj . ?oj cdm:publication_general_date_publication ?po } }"""
AKT = re.compile(r"^\s*(council|commission)( implementing| delegated)? (regulation|decision)\b", re.I)
RM = re.compile(r"restrictive measures", re.I)
AUS = re.compile(r"\bcorrigendum\b|\bproposal\b", re.I)
RU = re.compile(r"\b(russia|russian|ukraine|crimea|sevastopol)\b", re.I)
IR = re.compile(r"\biran\b", re.I)


def hole(jahr):
    """Abfrage je Monat; scheitert ein Abschnitt (Zeitlimit des Endpunkts), wird er halbiert."""
    out = {}
    stapel = []
    for mo in range(12, 0, -1):
        a = dt.date(jahr, mo, 1)
        b = (dt.date(jahr + 1, 1, 1) if mo == 12 else dt.date(jahr, mo + 1, 1)) - dt.timedelta(days=1)
        stapel.append((a, b))
    while stapel:
        a, b = stapel.pop()
        try:
            teil = hole_teil(a.isoformat(), b.isoformat())
        except SystemExit:
            raise
        except Exception:  # noqa: BLE001
            if a == b:
                raise
            m = a + (b - a) // 2
            stapel.append((m + dt.timedelta(days=1), b))
            stapel.append((a, m))
            continue
        for w, o in teil.items():
            z = out.setdefault(w, {"pd": None, "t": []})
            if o["pd"] and (z["pd"] is None or o["pd"] < z["pd"]):
                z["pd"] = o["pd"]
            for t in o["t"]:
                if t not in z["t"]:
                    z["t"].append(t)
    return out


def hole_teil(von, bis):
    body = urllib.parse.urlencode({"query": Q % (von, bis)}).encode()
    req = urllib.request.Request(EP, data=body, headers={"User-Agent": UA, "Accept": "application/sparql-results+json"})
    err = None
    for _ in range(2):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                js = json.load(r)
            out = {}
            for b in js["results"]["bindings"]:
                w = b["w"]["value"].rsplit("/", 1)[-1]
                pd = (b.get("pa") or b.get("po") or {}).get("value")
                o = out.setdefault(w, {"pd": None, "t": []})
                if pd and (o["pd"] is None or pd[:10] < o["pd"]):
                    o["pd"] = pd[:10]
                t = b["t"]["value"]
                if t not in o["t"]:
                    o["t"].append(t)
            return out
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):
                raise SystemExit("HTTP %d (Sperre, nicht umgangen)" % e.code)
            err = e
        except Exception as e:  # noqa: BLE001
            err = e
        time.sleep(3)
    raise err


def zaehlt(titel):
    if any(AUS.search(x) for x in titel):
        return False
    return any(AKT.search(x) and RM.search(x) for x in titel)


def schreibe(name, rows):
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        tw = io.TextIOWrapper(gz, encoding="utf-8", newline="")
        tw.write("datum,wert\n")
        for k, v in rows:
            tw.write("%s,%d\n" % (k, v))
        tw.flush()
    with open(os.path.join(D, name + ".csv.gz"), "wb") as fh:
        fh.write(buf.getvalue())


def main():
    os.makedirs(C, exist_ok=True)
    t0 = time.time()
    heute = dt.datetime.now(dt.timezone.utc).date()
    jahre = list(range(START_JAHR, heute.year + 1))
    frisch = {heute.year} | ({heute.year - 1} if heute.month == 1 else set())
    offen = [j for j in jahre if j in frisch or not os.path.exists(os.path.join(C, "%d.json" % j))]
    offen.sort(key=lambda j: (j not in frisch, -j))
    ex = cf.ThreadPoolExecutor(3)
    futs = {ex.submit(hole, j): j for j in offen}
    try:
        for f in cf.as_completed(futs, timeout=BUDGET):
            j = futs[f]
            try:
                r = f.result()
            except SystemExit:
                raise
            except Exception as e:  # noqa: BLE001
                print("Jahr %d: %s" % (j, e))
                continue
            with open(os.path.join(C, "%d.json" % j), "w", encoding="utf-8") as fh:
                json.dump(r, fh, ensure_ascii=False, sort_keys=True)
    except cf.TimeoutError:
        pass
    for g in futs:
        g.cancel()
    ex.shutdown(wait=False, cancel_futures=True)
    fehlt = [j for j in jahre if not os.path.exists(os.path.join(C, "%d.json" % j))]
    if fehlt:
        raise SystemExit("Cache unvollstaendig, fehlende Jahre: %s (naechster Lauf)" % fehlt)
    zahl = {"akte_alle": {}, "russland_ukraine": {}, "iran": {}}
    gesehen = set()
    for j in jahre:
        with open(os.path.join(C, "%d.json" % j), encoding="utf-8") as fh:
            r = json.load(fh)
        for w, o in r.items():
            if o["pd"] is None or w in gesehen or not zaehlt(o["t"]):
                continue
            gesehen.add(w)
            t = " ".join(o["t"])
            zahl["akte_alle"][o["pd"]] = zahl["akte_alle"].get(o["pd"], 0) + 1
            if RU.search(t):
                zahl["russland_ukraine"][o["pd"]] = zahl["russland_ukraine"].get(o["pd"], 0) + 1
            if IR.search(t):
                zahl["iran"][o["pd"]] = zahl["iran"].get(o["pd"], 0) + 1
    # Vor 2002 nur vereinzelte Treffer (Sanktionsakte trugen andere Titel, z.B. 'ban', 'embargo'):
    # Reihe erst ab REIHE_AB, damit keine falschen Nulltage entstehen.
    start = max(REIHE_AB, dt.date.fromisoformat(min(zahl["akte_alle"])))
    ende = heute - dt.timedelta(days=1)
    for name, z in zahl.items():
        rows = []
        d = start
        while d <= ende:
            k = d.isoformat()
            rows.append((k, z.get(k, 0)))
            d += dt.timedelta(days=1)
        schreibe(name, rows)
    pub = ("taeglich: das Amtsblatt der EU erscheint werktags online (EUR-Lex), der Akt ist am Veroeffentlichungstag "
           "oeffentlich; Datum = cdm:official-journal-act_date_publication bzw. Datum der Amtsblatt-Ausgabe")
    regel = ("Zaehlung je Veroeffentlichungstag im Amtsblatt: Werke mit englischem Titel '(Council|Commission) "
             "[Implementing|Delegated] Regulation|Decision ... restrictive measures', ohne Berichtigungen und Vorschlaege")
    beschr = {
        "akte_alle": "Taegliche Anzahl EU-Rechtsakte zu restriktiven Massnahmen (Sanktionen: GASP-Beschluesse, Verordnungen, "
                     "Durchfuehrungsakte inkl. Listennachtraege) im Amtsblatt, alle Regime. 0 = keiner.",
        "russland_ukraine": "Wie akte_alle, nur Akte mit Russland/Ukraine/Krim/Sewastopol im Titel. 0 = keiner.",
        "iran": "Wie akte_alle, nur Akte mit Iran im Titel. 0 = keiner.",
    }
    meta = {n: {"einheit": "Anzahl Rechtsakte", "beschreibung": beschr[n], "quelle_url": EP, "verdichtung": regel,
                "verfuegbar_nach_tagen": 0, "revidiert": False, "publikation": pub} for n in zahl}
    with open(os.path.join(D, "meta.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=2, sort_keys=True)
    print("ok", {k: sum(v.values()) for k, v in zahl.items()}, "start", start)


if __name__ == "__main__":
    import sys
    try:
        main()
        code = 0
    except SystemExit as e:
        print(e, file=sys.stderr)
        code = 1
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)  # haengende Abruf-Threads nicht abwarten
