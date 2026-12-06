#!/usr/bin/env python3
"""BORME (Boletin Oficial del Registro Mercantil, Spanien), Seccion Segunda «Anuncios y avisos legales»:
Anzahl Pflichtanzeigen je Tag fuer Fusionen/Absorptionen, Spaltungen und Kapitalherabsetzungen, ab 2009.
Quelle: BOE Datos abiertos, API Sumario BORME (ohne Login, ohne Schluessel), je Publikationstag ein Abruf:
https://www.boe.es/datosabiertos/api/borme/sumario/JJJJMMTT (HTTP 404 = an diesem Tag kein BORME).
Datum = Publikationstag im BORME (Tag der oeffentlichen Bekanntgabe). Tage ohne BORME (Wochenende, Feiertage)
und Tage ohne Anzeige der Art = 0.

Abruf: ~4500 Publikationstage, darum Cache cache.json {JJJJMMTT: [fusion, spaltung, kapitalherabsetzung] | null}
(null = bestaetigt kein BORME). Aufbau in Etappen (Zeitbudget je Lauf); CSV erst, wenn der Cache lueckenlos
ist. Danach je Lauf nur fehlende Tage und die letzten 10 Tage neu. Ein Abruffehler wird nie als 0 gespeichert.
Nur Standardbibliothek."""
import concurrent.futures
import datetime
import gzip
import json
import os
import sys
import time
import unicodedata
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vorfassung  # noqa: E402

ID = "borme_gesellschaftsanzeigen"
API = "https://www.boe.es/datosabiertos/api/borme/sumario/%s"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
CACHE = os.path.join(OUT, "cache.json")
START = datetime.date(2009, 1, 1)
BUDGET = float(os.environ.get("BORME_BUDGET", "140"))
ARTEN = [("fusionen", "FUSION"), ("spaltungen", "ESCISION"), ("kapitalherabsetzungen", "REDUCCION DE CAPITAL")]


def norm(s):
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c)).upper()


def liste(x):
    if x is None:
        return []
    return x if isinstance(x, list) else [x]


def hole(tag):
    """[f, s, k] oder None (kein BORME); Ausnahme bei Abruffehler."""
    req = urllib.request.Request(API % tag, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            d = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            body = e.read().decode("utf-8", "replace")
            if "<code>404</code>" in body or '"404"' in body:
                return None
        raise
    if str(d.get("status", {}).get("code")) != "200":
        raise RuntimeError("Status %r" % d.get("status"))
    z = [0, 0, 0]
    diarios = liste(d["data"]["sumario"].get("diario"))
    if not diarios:
        raise RuntimeError("leeres Sumario %s" % tag)
    for di in diarios:
        for s in liste(di.get("seccion")):
            if s.get("codigo") != "C":
                continue
            for a in liste(s.get("apartado")):
                n = norm(a.get("nombre"))
                k = len(liste(a.get("item")))
                for i, (_, muster) in enumerate(ARTEN):
                    if muster in n:
                        z[i] += k
    return z


def speichere(cache):
    with open(CACHE + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(cache, fh, sort_keys=True, separators=(",", ":"))
    os.replace(CACHE + ".tmp", CACHE)


def gz(pfad, zeilen):
    tmp = pfad + ".tmp"
    with open(tmp, "wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, filename="") as f:
            f.write(b"datum,wert\n")
            for d, v in zeilen:
                f.write(("%s,%s\n" % (d, v)).encode())
    os.replace(tmp, pfad)


def main():
    os.makedirs(OUT, exist_ok=True)
    cache = {}
    if os.path.exists(CACHE):
        with open(CACHE, encoding="utf-8") as fh:
            cache = json.load(fh)
    heute = datetime.datetime.now(datetime.timezone.utc).date()
    alle = [(START + datetime.timedelta(days=i)).strftime("%Y%m%d") for i in range((heute - START).days + 1)]
    frisch = set(alle[-10:])
    offen = [t for t in alle if t not in cache or t in frisch]
    offen.sort(key=lambda t: (t not in frisch, t))
    t0 = time.time()
    fehler = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        i = 0
        while i < len(offen) and time.time() - t0 < BUDGET:
            block = offen[i:i + 40]
            i += len(block)
            for tag, fut in [(t, ex.submit(hole, t)) for t in block]:
                try:
                    r = fut.result()
                except Exception as e:  # Abruffehler: nicht speichern
                    fehler.append("%s: %s" % (tag, e))
                    continue
                if r is None and tag == alle[-1]:
                    cache.pop(tag, None)  # heute evtl. noch nicht erschienen
                    continue
                cache[tag] = r
            speichere(cache)
            if len(fehler) > 20:
                break
    speichere(cache)
    # lueckenloser Bereich bis zum letzten Tag mit Ergebnis
    ende = None
    for t in alle:
        if t in cache:
            ende = t
        elif t == alle[-1]:
            break
        else:
            ende = None
            break
    if ende is None:
        fehlen = sum(1 for t in alle[:-1] if t not in cache)
        raise SystemExit("im Aufbau: %d von %d Tagen im Cache, %d fehlen; Fehler %d %s"
                         % (len(alle) - 1 - fehlen, len(alle) - 1, fehlen, len(fehler), fehler[:3]))
    tage = [t for t in alle if t <= ende]
    reihen = {}
    for i, (name, _) in enumerate(ARTEN):
        reihen[name] = [("%s-%s-%s" % (t[:4], t[4:6], t[6:]), (cache[t] or [0, 0, 0])[i]) for t in tage]
    for name, z_ in reihen.items():
        vorfassung.pruefe(os.path.join(OUT, name + ".csv.gz"), z_, ID + ":" + name, art="ereignis")
    for name, z_ in reihen.items():
        gz(os.path.join(OUT, name + ".csv.gz"), z_)
    pub = ("taeglich: das BORME erscheint an Werktagen morgens (Madrid) und ist am Publikationstag ueber die "
           "Open-Data-API abrufbar; Beleg: https://www.boe.es/datosabiertos/documentos/APIsumarioBORME.pdf")
    gemein = {"quelle_url": "https://www.boe.es/datosabiertos/api/borme/sumario/{JJJJMMTT}",
              "verfuegbar_nach_tagen": 0, "revidiert": False, "publikation": pub,
              "einheit": "Anzahl Anzeigen",
              "verdichtung": "Summe der Anzeigen der Rubrik je Publikationstag (Kalendertag); 0 an Tagen ohne "
                             "BORME oder ohne Anzeige der Rubrik"}
    text = {
        "fusionen": "BORME Seccion Segunda, Rubrik «Fusiones y absorciones de empresas»: Anzahl Pflichtanzeigen "
                    "von Fusionsbeschluessen spanischer Gesellschaften je Tag",
        "spaltungen": "BORME Seccion Segunda, Rubrik «Escision de empresas»: Anzahl Pflichtanzeigen von "
                      "Spaltungsbeschluessen spanischer Gesellschaften je Tag",
        "kapitalherabsetzungen": "BORME Seccion Segunda, Rubrik «Reduccion de capital»: Anzahl Pflichtanzeigen "
                                 "von Kapitalherabsetzungen spanischer Gesellschaften je Tag",
    }
    meta = {n: dict(gemein, beschreibung=text[n]) for n in reihen}
    with open(os.path.join(OUT, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)
    print(ID, "bis", ende, "Tage", len(tage), {k: sum(v for _, v in z_) for k, z_ in reihen.items()},
          "Abruffehler", len(fehler))


if __name__ == "__main__":
    main()
