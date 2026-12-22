#!/usr/bin/env python3
"""Swissmedic: Chargenrueckrufe von Humanarzneimitteln je Tag.
Swissmedic hat die Webseite Anfang Dezember 2026 neu aufgebaut; die alten Teaserlisten (HTTP 404) gibt es nicht mehr,
die neue Seite fuehrt nur juengere Meldungen. Darum: Tage bis 2026-11-30 aus dem gespeicherten Bestand (alte Listen,
teaserDate), Tage danach aus den Einzelseiten unter
https://www.swissmedic.ch/de/product-safety/medicines-market-surveillance/batch-recalls-human-medicines/ (Liste: Sitemap, Datum: Publikationsdatum im Seitenkopf).
Jeder Kalendertag bis gestern (UTC), 0 = keine Mitteilung. Ein Eintrag = eine Seite.
Die CSV-Datei ist damit Teil der Quelle und darf nicht geloescht werden."""
import datetime as dt
import gzip
import io
import json
import os
import re
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

ID = "swissmedic_chargenrueckrufe"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
B = "https://www.swissmedic.ch/de/product-safety/medicines-market-surveillance/batch-recalls-human-medicines"
D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
CSV = os.path.join(D, "rueckrufe.csv.gz")
GRENZE = dt.date(2026, 11, 30)  # letzter Tag des alten Webauftritts; bis hier gilt der gespeicherte Bestand
SITEMAP = "https://www.swissmedic.ch/de/sitemap.xml"
DATUM = re.compile(r'<section class="hero-news">.*?<time datetime="(\d{2})\.(\d{2})\.(\d{4})"', re.S)


def hole(url):
    """Seitentext; None bei HTTP 404 (toter Link in der Sitemap)."""
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    err = None
    for i in range(4):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):
                raise SystemExit("HTTP %d (Sperre, nicht umgangen): %s" % (e.code, url))
            if e.code == 404:
                return None
            err = e
        except Exception as e:  # noqa: BLE001
            err = e
        time.sleep(2 + 2 * i)
    raise SystemExit("Abruf gescheitert: %s (%s)" % (url, err))


def lese_neu():
    """{Datum: Anzahl} aller in der Sitemap gefuehrten Meldungen nach GRENZE."""
    karte = hole(SITEMAP)
    if karte is None:
        raise SystemExit("Sitemap nicht gefunden: %s" % SITEMAP)
    links = sorted({u for u in re.findall(r"<loc>(.*?)</loc>", karte)
                    if u.startswith(B + "/") and not u.lower().endswith("/archiv")})
    if not links:
        raise SystemExit("keine Meldungen in der Sitemap (Webseite umgebaut?)")
    with ThreadPoolExecutor(4) as pool:
        seiten = list(pool.map(lambda u: hole(u + ".html"), links))
    tot = [u for u, s in zip(links, seiten) if s is None]
    if len(tot) > max(3, len(links) // 20):
        raise SystemExit("zu viele tote Links: %d von %d" % (len(tot), len(links)))
    for u in tot:
        print("Hinweis: toter Sitemap-Link, nicht gezaehlt: %s" % u)
    # Statische Infoseiten haben keinen Meldungskopf und sind keine Meldungen.
    info = [u for u, s in zip(links, seiten) if s is not None and 'class="hero-news"' not in s]
    if len(info) > 3:
        raise SystemExit("%d Seiten ohne Meldungskopf (Webseite umgebaut?)" % len(info))
    z = {}
    for u, s in zip(links, seiten):
        if s is None or u in info:
            continue
        m = DATUM.search(s)
        if not m:
            raise SystemExit("kein Publikationsdatum: %s" % u)
        d = dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        if d > GRENZE:
            z[d] = z.get(d, 0) + 1
    return z


def lese_bestand():
    with gzip.open(CSV, "rt", encoding="utf-8") as fh:
        next(fh)
        b = {dt.date.fromisoformat(a): int(w) for a, w in (l.strip().split(",") for l in fh if l.strip())}
    if max(b) < GRENZE:
        raise SystemExit("Bestand endet vor %s" % GRENZE)
    return b


def main():
    z = lese_bestand()
    start = min(z)
    # Neue Seite fuehrt aeltere Meldungen nicht dauerhaft: einmal gezaehlte Tage sinken nie.
    for d, n in lese_neu().items():
        z[d] = max(z.get(d, 0), n)
    ende = dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=1)
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        t = io.TextIOWrapper(gz, encoding="utf-8", newline="")
        t.write("datum,wert\n")
        d = start
        while d <= ende:
            t.write("%s,%d\n" % (d.isoformat(), z.get(d, 0)))
            d += dt.timedelta(days=1)
        t.flush()
    with open(CSV, "wb") as fh:
        fh.write(buf.getvalue())
    meta = {"rueckrufe": {
        "einheit": "Anzahl Chargenrueckrufe",
        "beschreibung": "Taegliche Anzahl Chargenrueckrufe von Humanarzneimitteln (Qualitaetsmaengel), die Swissmedic "
                        "auf swissmedic.ch publiziert; Archiv-Teaserliste (bis 2017) und laufende Liste; 0 an Tagen "
                        "ohne Rueckruf; ab erstem Archiv-Teaser (%s)." % start.isoformat(),
        "quelle_url": B + ".html",
        "verdichtung": "Zaehlung der Rueckrufe je Kalendertag (Publikationsdatum, Schweizer Ortszeit; bis 2026-11-30 alte Teaserlisten, danach Einzelseiten der neuen Webseite)",
        "verfuegbar_nach_tagen": 1,
        "revidiert": False,
        "publikation": "taeglich: Swissmedic publiziert jeden Chargenrueckruf einzeln mit Publikationsdatum (teaserDate) "
                       "auf swissmedic.ch; aeltere Eintraege werden nur ins Archiv verschoben; konservativ 1 Tag, da "
                       "Uhrzeit unbekannt",
        "status": "aktiv",
    }}
    with open(os.path.join(D, "meta.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=2, sort_keys=True)
    print("%d Meldungen, %d Tage, bis %s" % (sum(z.values()), len(z), ende))


if __name__ == "__main__":
    main()
