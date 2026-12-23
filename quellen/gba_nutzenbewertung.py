#!/usr/bin/env python3
"""Gemeinsamer Bundesausschuss (GBA): Beschluesse zur fruehen Nutzenbewertung neuer Arzneimittel (AMNOG, Paragraf 35a
SGB V) je Beschlusstag. Quelle: Beschlussliste zum Thema 197, https://www.g-ba.de/beschluesse/zum-thema/197/.
Gezaehlt werden Beschluesse zu Anlage XII, die ein Arzneimittel bewerten. Nicht gezaehlt: reine Folge- und
Verwaltungsbeschluesse (FOLGE), z.B. Therapiekosten, Befristungen, Aufhebungen, Verfahrensfragen. Spaeter aufgehobene
Beschluesse bleiben in der Liste und zaehlen am urspruenglichen Beschlusstag. Nennt die Liste ein spaeteres
Inkrafttreten (= Veroeffentlichung auf g-ba.de), zaehlt dieser Tag.
Jeder Kalendertag bis gestern (UTC), 0 = kein Beschluss."""
import datetime as dt
import gzip
import html
import io
import json
import os
import re
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import vorfassung

ID = "gba_nutzenbewertung"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
B = "https://www.g-ba.de/beschluesse/zum-thema/197/"
D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
CSV = os.path.join(D, "beschluesse.csv.gz")
START = dt.date(2012, 3, 1)  # vorher erschienen Beschluesse erst rund 36 Tage nach dem Beschlusstag
FOLGE = re.compile(
    r"Therapiekosten|Befristung|Aufhebung (des Beschlusses|der Beschlüsse|der Benennung|der Beschränkung)|"
    r"Aussetzung|Einstellung (des|eines|der)|Einleitung eines|Kombinationstherapie$|Benennung von Kombination|"
    r"Datenerhebung|Studienprotokoll|Versorgungsbefugnis|Antrag auf|Patientenzahl|Anzahl der Patienten|"
    r"Verlegung des|Wiederaufnahme|Außerkraftsetzung|Geltungsdauer|Nicht-Änderung|qualitätsgesicherte Anwendung|"
    r"Anpassung aufgrund|[–-] ?Änderung(en|sbeschluss)?( des Anwendungsgebiets)?$|^[^:]*/§ 35a", re.I)


def seite(p):
    url = B + "?sort=datum&direction=desc&seite=%d" % p
    err = None
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                s = r.read().decode("utf-8")
            break
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):
                raise SystemExit("HTTP %d (Sperre, nicht umgangen): %s" % (e.code, url))
            err = e
        except Exception as e:  # noqa: BLE001
            err = e
        time.sleep(2 + 2 * i)
    else:
        raise SystemExit("Abruf gescheitert: %s (%s)" % (url, err))
    z = []
    for tr in re.findall(r'(?s)<tr class="gba-entity-list__table-row.*?</tr>', s):
        nr = re.search(r"/beschluesse/(\d+)/", tr)
        f = {a: " ".join(html.unescape(re.sub(r"<[^>]+>", "", b)).replace("\u200b", "").split())
             for a, b in re.findall(r'(?s)data-label="([^"]+)">(.*?)</td>', tr)}
        if not nr:
            continue
        m = re.fullmatch(r"(\d\d)\.(\d\d)\.(\d{4})", f.get("Beschlussdatum", ""))
        if not m:
            raise SystemExit("Beschluss %s ohne Beschlussdatum" % nr.group(1))
        if f.get("Inkrafttreten", "").startswith("mit Beschlussdatum"):
            f["Thema des Beschlusses"] = ""  # Verfahrensbeschluss ohne Bewertung (nicht Teil der Richtlinie)
        tag = dt.date(int(m[3]), int(m[2]), int(m[1]))
        k = re.fullmatch(r"(\d\d)\.(\d\d)\.(\d{4})", f.get("Inkrafttreten", ""))
        if k:
            tag = max(tag, dt.date(int(k[3]), int(k[2]), int(k[1])))
        z.append((nr.group(1), f.get("Thema des Beschlusses", ""), tag))
    letzte = max([p] + [int(x) for x in re.findall(r"direction=desc&amp;seite=(\d+)", s)])
    return z, letzte


def main():
    erste, n = seite(1)
    if n < 50:
        raise SystemExit("nur %d Seiten gemeldet (Webseite umgebaut?)" % n)
    with ThreadPoolExecutor(3) as pool:
        rest = [z for z, _ in pool.map(seite, range(2, n + 1))]
    seiten = [erste] + rest
    for i, z in enumerate(seiten[:-1], 1):
        if len(z) != len(erste):
            raise SystemExit("Seite %d von %d unvollstaendig (%d Zeilen)" % (i, n, len(z)))
    if not seiten[-1]:
        raise SystemExit("letzte Seite leer")
    alle = {nr: (t, d) for z in seiten for nr, t, d in z}
    if len(alle) != sum(len(z) for z in seiten):
        raise SystemExit("Liste hat sich waehrend des Abrufs verschoben (doppelte Beschluesse)")
    zahl = {}
    for t, d in alle.values():
        if d >= START and re.search(r"Anlagen? XII\b", t) and not FOLGE.search(t):
            zahl[d] = zahl.get(d, 0) + 1
    ende = dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=1)
    zeilen = []
    d = START
    while d <= ende:
        zeilen.append((d.isoformat(), zahl.get(d, 0)))
        d += dt.timedelta(days=1)
    vorfassung.pruefe(CSV, zeilen, ID + ":beschluesse", "ereignis")
    os.makedirs(D, exist_ok=True)
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        gz.write(("datum,wert\n" + "".join("%s,%d\n" % z for z in zeilen)).encode("utf-8"))
    with open(CSV, "wb") as fh:
        fh.write(buf.getvalue())
    meta = {"beschluesse": {
        "einheit": "Anzahl Beschluesse",
        "beschreibung": "Taegliche Anzahl Beschluesse des Gemeinsamen Bundesausschusses (Deutschland) zur fruehen "
                        "Nutzenbewertung neuer Arzneimittel und Anwendungsgebiete (AMNOG, Anlage XII der "
                        "Arzneimittel-Richtlinie), ohne Folge- und Verwaltungsbeschluesse; 0 an Tagen ohne Beschluss.",
        "quelle_url": B,
        "verdichtung": "Zaehlung je Kalendertag (Beschlussdatum; Tag des Inkrafttretens, falls spaeter)",
        "verfuegbar_nach_tagen": 1,
        "revidiert": False,
        "publikation": "taeglich: Beschluesse zu Anlage XII treten mit Veroeffentlichung auf g-ba.de in Kraft "
                       "(g-ba.de, Ablauf der Nutzenbewertung); das Datum des Inkrafttretens in der Liste ist bei fast "
                       "allen Beschluessen der Beschlusstag; 1 Tag Reserve, da Uhrzeit unbekannt",
        "status": "aktiv",
    }}
    with open(os.path.join(D, "meta.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=2, sort_keys=True)
    print("%d Beschluesse gelistet, %d gezaehlt an %d Tagen, bis %s" % (len(alle), sum(zahl.values()), len(zahl), ende))


if __name__ == "__main__":
    main()
