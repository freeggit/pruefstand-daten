#!/usr/bin/env python3
"""Nasdaq Trader Short-Sale-Circuit-Breaker (SEC Rule 201): Anzahl Titel, bei denen die
Leerverkaufsbeschraenkung am Datumstag neu ausgeloest wurde (Kursrueckgang >= 10% gegen Vortagesschluss),
alle US-Handelsplaetze. Tagesdateien shorthalts<JJJJMMTT>.txt (Kopf Symbol,Security Name,Market Category,
Trigger Time; Fusszeile Erstellzeit ca. 16:30 ET). Gezaehlt: verschiedene Symbole mit Datum der Trigger Time
gleich Dateidatum (Uebertraege vom Vortag ausgeschlossen).
Etappenweise: cache.json (Datum -> Anzahl, oder "x" = keine Datei, z.B. Feiertag). Je Lauf
Zeitbudget; CSV erst, wenn der Cache lueckenlos ab START reicht. Bot-Schutzseiten werden nicht
umgangen und nicht gecacht (naechster Lauf erneut). Nichts geschaetzt, nichts aufgefuellt."""
import concurrent.futures as cf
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

ID = "nasdaq_ssr_rule201_dichte"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
URL = "https://www.nasdaqtrader.com/dynamic/symdir/shorthalts/shorthalts%s.txt"
START = dt.date(2011, 2, 28)
BUDGET = float(os.environ.get("BUDGET_S", "150"))
KOPF = "Symbol,Security Name,Market Category,Trigger Time"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


OPENER = urllib.request.build_opener(NoRedirect)


def hole(d):
    url = URL % d.strftime("%Y%m%d")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with OPENER.open(req, timeout=30) as r:
            text = r.read().decode("latin-1")
    except urllib.error.HTTPError as e:
        if e.code in (301, 302, 404):
            return d, "x"
        if e.code in (403, 429):
            return d, "SPERRE %d" % e.code
        return d, None
    except Exception:
        return d, None
    if text.strip() == "No data available":
        return d, "x"  # Boerse geschlossen (z.B. Hurrikan Sandy 29./30.10.2012)
    lines = [l for l in text.splitlines() if l.strip()]
    if not lines or not lines[0].startswith(KOPF):
        return d, None  # Bot-Schutz o.ae.: nicht cachen
    syms = {}
    for row in csv.reader(lines[1:]):
        if len(row) < 4:
            continue  # Fusszeile (Erstellzeit)
        try:
            t = dt.datetime.strptime(row[3].strip().split(" ")[0], "%m/%d/%Y").date()
        except ValueError:
            return d, None  # unbekanntes Format: nicht cachen
        syms.setdefault(t.isoformat(), set()).add(row[0].strip())
    return d, {k: len(v) for k, v in syms.items()}


def main():
    os.makedirs(D, exist_ok=True)
    cp = os.path.join(D, "cache2.json")  # Datei-Datum -> {Trigger-Datum: Anzahl Symbole}
    cache = json.load(open(cp)) if os.path.isfile(cp) else {}
    heute = dt.datetime.now(dt.timezone.utc).date()
    tage = []
    d = START
    while d < heute:
        if d.weekday() < 5:
            k = d.isoformat()
            v = cache.get(k)
            # "x" bei juengsten Tagen erneut pruefen (Datei evtl. noch nicht erstellt)
            if v is None or (v == "x" and (heute - d).days <= 4):
                tage.append(d)
        d += dt.timedelta(days=1)
    tage.sort(reverse=True)  # neueste zuerst, damit K5 laufend erfuellt bleibt
    t0 = time.time()
    neu = 0
    sperre = None
    with cf.ThreadPoolExecutor(max_workers=4) as ex:
        for i in range(0, len(tage), 40):
            if time.time() - t0 > BUDGET or sperre:
                break
            for d, v in ex.map(hole, tage[i:i + 40]):
                if isinstance(v, str) and v.startswith("SPERRE"):
                    sperre = v
                elif v is not None:
                    if v == "x" and (heute - d).days <= 1:
                        continue
                    cache[d.isoformat()] = v
                    neu += 1
            time.sleep(0.5)
    with open(cp, "w") as f:
        json.dump(dict(sorted(cache.items())), f, separators=(",", ":"))
    offen = []
    d = START
    while d < heute - dt.timedelta(days=1):
        if d.weekday() < 5 and d.isoformat() not in cache:
            offen.append(d)
        d += dt.timedelta(days=1)
    print("Cache %d Tage, neu %d, offen %d%s" % (len(cache), neu, len(offen), (", " + sperre) if sperre else ""))
    if sperre and neu == 0:
        raise SystemExit(sperre)
    if offen:
        if os.path.isfile(os.path.join(D, "anzahl.csv.gz")):
            return
        raise SystemExit("Etappe: noch %d Tage offen" % len(offen))
    # Wert fuer Tag T = Maximum der Symbolzahl mit Trigger-Datum T ueber die Datei T und die Datei
    # des naechsten Handelstags (Rule 201 gilt bis Ende Folgetag, alle T-Ausloesungen stehen dort als
    # Uebertrag). Noetig, weil manche Archivdateien nur den Stand vor Handelsbeginn enthalten.
    handelstage = sorted(k for k, v in cache.items() if v != "x")
    rows = []
    for i, k in enumerate(handelstage):
        n = cache[k].get(k, 0)
        if i + 1 < len(handelstage):
            n = max(n, cache[handelstage[i + 1]].get(k, 0))
        rows.append((k, n))
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        t = io.TextIOWrapper(gz, encoding="utf-8", newline="")
        t.write("datum,wert\n")
        for k, v in rows:
            t.write("%s,%d\n" % (k, v))
        t.flush()
    with open(os.path.join(D, "anzahl.csv.gz"), "wb") as f:
        f.write(buf.getvalue())
    meta = {"anzahl": {
        "einheit": "Anzahl Titel",
        "beschreibung": "Anzahl US-Titel (alle Handelsplaetze), bei denen am Datumstag die Leerverkaufsbeschraenkung nach SEC Rule 201 (Kursrueckgang >= 10%) neu ausgeloest wurde; Uebertraege vom Vortag nicht gezaehlt",
        "quelle_url": "https://www.nasdaqtrader.com/dynamic/symdir/shorthalts/shorthalts<JJJJMMTT>.txt",
        "verdichtung": "Zaehlung verschiedener Symbole mit Trigger-Datum = Tag; Maximum aus Tagesdatei und Uebertrag in der Datei des Folgehandelstags (einige Archivdateien sind Morgen-Schnappschuesse); nur Handelstage",
        "publikation": "taeglich (laufende Tagesdatei bis ca. 16:30 ET nachgefuehrt, Uebertrag in der Datei des Folgetags vor Handelsbeginn; verfuegbar_nach_tagen 1)",
        "verfuegbar_nach_tagen": 1,
        "revidiert": False,
    }}
    with open(os.path.join(D, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
