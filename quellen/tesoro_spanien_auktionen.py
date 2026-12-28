#!/usr/bin/env python3
# Spanisches Schatzamt (Tesoro Publico): Auktionen nominaler Bonos und Obligaciones del Estado ab 2001.
# Historie: Excel-Datei 2001 bis Vorjahr und Monatsstatistik (laufendes Jahr, hinkt bis 5 Wochen nach);
# neuere Auktionen von der Ergebnisseite, die je Laufzeit nur die letzte zeigt. Darum haelt
# zwischenstand.json die dort gelesenen Ergebnisse fest, bis die Statistik sie enthaelt.
import datetime
import gzip
import html
import io
import json
import os
import re
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

import vorfassung

ID = "tesoro_spanien_auktionen"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
STAND = os.path.join(OUT_DIR, "zwischenstand.json")
SEITE = "https://www.tesoro.es/deuda-publica/historico-de-estadisticas/subastas"
HISTORIE = "https://www.tesoro.es/documents/d/tesoro/historico_subastas-xlsx"
MONAT = "https://www.tesoro.es/documents/d/tesoro/11-xlsx"
WEB = "https://www.tesoro.es/deuda-publica/subastas/resultado-ultimas-subastas/%s"
START = datetime.date(2001, 1, 1)
FENSTER = 12   # Vergleich mit den letzten 12 Auktionstagen
MAX_ALTER = 50  # laengste uebliche Pause zwischen zwei Auktionstagen (August, Jahreswechsel) mit Reserve
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
RID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
NOMINAL = re.compile(r"([BO])(?:\(BV\))?-\s*>?\s*(\d+)\s*[ay]")  # ohne indexierte, variable und syndizierte (s)
BEKANNT = re.compile(r"[BO](?:€i|\(BV\)|\(v\))?-\s*>?\s*\d+\s*[ay](?: \(s\))?")


def hole(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read()


def blaetter(b):
    z = zipfile.ZipFile(io.BytesIO(b))
    texte = ["".join(t.text or "" for t in s.iter(NS + "t")) for s in ET.fromstring(z.read("xl/sharedStrings.xml"))]
    ziel = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
    for s in ET.fromstring(z.read("xl/workbook.xml")).iter(NS + "sheet"):
        zeilen = []
        for r in ET.fromstring(z.read("xl/" + ziel[s.get(RID)].lstrip("/").replace("xl/", ""))).iter(NS + "row"):
            d = {}
            for c in r.iter(NS + "c"):
                v = c.find(NS + "v")
                if v is not None and v.text:
                    d[re.match("[A-Z]+", c.get("r")).group()] = (
                        texte[int(v.text)] if c.get("t") == "s" else v.text).strip()
            zeilen.append((int(r.get("r")), d))
        yield s.get("name").strip(), zeilen


def aus_datei(url):
    """{Tag: [(Art, Laufzeit, Gebote, Zuteilung erste Runde)]}"""
    erg = {}
    for name, zeilen in blaetter(hole(url)):
        if not re.fullmatch(r"20\d\d", name):
            raise SystemExit("Unerwartetes Blatt: %s" % name)
        kopf = {d.get("I") for _, d in zeilen} | {d.get("J") for _, d in zeilen} | {d.get("K") for _, d in zeilen}
        if not {"SOLICITADO", "2ª VUELTA", "ADJUDICADO"} <= kopf:
            raise SystemExit("Spaltenaufbau geaendert: Blatt %s" % name)
        tag = None
        for r, d in zeilen:
            if re.fullmatch(r"\d{5}(\.0+)?", d.get("A", "")):
                t = datetime.date(1899, 12, 30) + datetime.timedelta(days=int(float(d["A"])))
                # Die Datei zeigt nur Tag und Monat; das hinterlegte Jahr ist oft falsch. Es gilt das Blatt.
                # Nach einem Seitenumbruch wiederholt sie das Datum.
                neu = t.replace(year=int(name))
                if neu.weekday() > 4 or (tag and neu < tag):
                    raise SystemExit("Datum unplausibel: Blatt %s Zeile %d %s" % (name, r, neu))
                tag = neu
            p = d.get("H", "")
            if not re.match(r"[BO][-(€]", p):
                continue
            if not BEKANNT.fullmatch(p):
                raise SystemExit("Papier nicht erkannt: %s Zeile %d %s" % (name, r, p))
            m = NOMINAL.fullmatch(p)
            if m:
                g, k = float(d["I"]), float(d["K"]) - float(d.get("J") or 0)
                if not 0 < k <= g * 1.001:
                    raise SystemExit("Betrag unplausibel: %s %s" % (tag, p))
                erg.setdefault(tag, []).append((m.group(1), int(m.group(2)), g, k))
    return erg


def aus_web():
    """{JJJJ-MM-TT: {Papier: [Art, Laufzeit, Gebote, Zuteilung]}}"""
    erg = {}
    for art, name in (("B", "bonos-del-estado"), ("O", "obligaciones-del-estado")):
        t = hole(WEB % name).decode("utf-8")
        reihen = {}
        for z in re.findall(r"<tr.*?</tr>", t, re.S):
            f = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", c))).strip()
                 for c in re.findall(r"<t[hd].*?</t[hd]>", z, re.S)]
            if f:
                reihen[f[0]] = f[1:]
        try:
            sp = [reihen[k] for k in ("Plazo", "Fecha subasta", "Fecha vencimiento",
                                      "Nominal solicitado", "Nominal adjudicado")]
        except KeyError as e:
            raise SystemExit("Ergebnisseite %s: Zeile %s fehlt" % (name, e))
        if not sp[0] or len({len(x) for x in sp}) != 1:
            raise SystemExit("Ergebnisseite %s: Spalten ungleich" % name)
        for plazo, tag, faellig, g, k in zip(*sp):
            tag, faellig = (datetime.datetime.strptime(x, "%d/%m/%Y").date() for x in (tag, faellig))
            jahre = round((faellig - tag).days / 365.25)  # wie die Statistik: Restlaufzeit, nicht Sparte der Seite
            g, k = (float(x.replace(".", "").replace(",", ".")) for x in (g, k))
            if not 0 < k <= g:
                raise SystemExit("Ergebnisseite %s: Betrag unplausibel" % name)
            erg.setdefault(tag.isoformat(), {})["%s %s %s" % (art, plazo, faellig)] = [art, jahre, g, k]
    return erg


def main():
    gestern = datetime.datetime.now(datetime.timezone.utc).date() - datetime.timedelta(days=1)
    erg = aus_datei(HISTORIE)
    neu = aus_datei(MONAT)
    if min(erg).year != 2001 or len(erg) < 480:
        raise SystemExit("Historie unvollstaendig: %d Auktionstage" % len(erg))
    jahr = max(erg).year
    if min(neu).year > jahr + 1:
        raise SystemExit("Luecke zwischen Historie und Monatsstatistik")
    for t, v in neu.items():
        if t in erg and [x[2:] for x in erg[t]] != [x[2:] for x in v]:
            raise SystemExit("Historie und Monatsstatistik widersprechen sich: %s" % t)
        if t.year <= jahr and t not in erg:
            raise SystemExit("Auktion fehlt in der Historie: %s" % t)
        erg.setdefault(t, v)
    ende = max(erg)
    try:
        with open(STAND, encoding="utf-8") as f:
            stand = json.load(f)
    except FileNotFoundError:
        stand = {}
    for t, v in aus_web().items():
        tag = datetime.date.fromisoformat(t)
        if tag in erg:  # Gegenprobe: Betraege der Seite muessen in der Statistik stehen (Mio., gerundet)
            for art, _, g, k in v.values():
                if not any(a == art and abs(x - g) < 1.1 and abs(y - k) < 1.6 for a, _, x, y in erg[tag]):
                    raise SystemExit("Ergebnisseite und Statistik widersprechen sich: %s" % t)
        elif tag > ende:
            stand.setdefault(t, {}).update(v)
        elif tag.year >= 2001:
            raise SystemExit("Auktion fehlt in der Statistik: %s" % t)
    stand = {t: v for t, v in sorted(stand.items()) if datetime.date.fromisoformat(t) > ende}
    for t, v in stand.items():
        erg[datetime.date.fromisoformat(t)] = [tuple(x) for x in v.values()]
    if (gestern - max(erg)).days > MAX_ALTER:
        raise SystemExit("Letzte Auktion zu alt: %s" % max(erg))
    q = [(t, sum(x[2] for x in v) / sum(x[3] for x in v)) for t, v in sorted(erg.items()) if t <= gestern]
    lang = {t for t, v in erg.items() if any(a == "O" and j >= 10 for a, j, _, _ in v)}
    schwach = {t for i, (t, w) in enumerate(q) if i >= FENSTER and w < min(x for _, x in q[i - FENSTER:i])}
    tage = [START + datetime.timedelta(days=i) for i in range((gestern - START).days + 1)]
    daten = {n: [(t.isoformat(), 1 if t in e else 0) for t in tage]
             for n, e in (("auktion_lang", lang), ("schwache_auktion", schwach))}
    pfad = {n: os.path.join(OUT_DIR, n + ".csv.gz") for n in daten}
    for n in pfad:
        vorfassung.pruefe(pfad[n], daten[n], ID + ":" + n, art="ereignis")
    os.makedirs(OUT_DIR, exist_ok=True)
    for n, ziel in pfad.items():
        with open(ziel + ".tmp", "wb") as f:
            with gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0) as g:
                g.write(("datum,wert\n" + "".join("%s,%d\n" % z for z in daten[n])).encode("utf-8"))
        os.replace(ziel + ".tmp", ziel)
    with open(STAND, "w", encoding="utf-8") as f:
        json.dump(stand, f, ensure_ascii=False, indent=1, sort_keys=True)
    herkunft = " Quelle: D. G. del Tesoro y Politica Financiera (tesoro.es), vom Projekt berechnet."
    pub = ("taeglich (Tesoro Publico: Ergebnis der ersten Runde am Auktionstag auf der Seite «Resultado de ultimas "
           "subastas»; die zweite Runde folgt spaeter und ist nicht enthalten)")
    gemein = {"einheit": "0/1 (1 = Ereignistag)", "quelle_url": SEITE, "verfuegbar_nach_tagen": 0,
              "revidiert": False, "verdichtung": "Ereignistag 0/1"}
    meta = {
        "auktion_lang": dict(gemein, publikation=pub + "; Termine vorab im Auktionskalender",
            beschreibung="1 an Tagen mit Auktion nominaler spanischer Obligaciones del Estado mit Laufzeitangabe ab "
                         "10 Jahren, sonst 0. Ohne indexierte Papiere und Syndikate." + herkunft),
        "schwache_auktion": dict(gemein, publikation=pub,
            beschreibung="1, wenn an einem Auktionstag nominaler Bonos und Obligaciones del Estado das Verhaeltnis "
                         "Gebote zu Zuteilung (Summe aller Laufzeiten, erste Runde) unter dem tiefsten Wert der "
                         "vorangehenden 12 Auktionstage lag, sonst 0; nur Werte bis zum Auktionstag." + herkunft),
    }
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
