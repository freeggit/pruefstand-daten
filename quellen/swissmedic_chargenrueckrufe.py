#!/usr/bin/env python3
"""Swissmedic: Chargenrueckrufe von Humanarzneimitteln je Tag.
Quelle: https://www.swissmedic.ch/swissmedic/de/home/humanarzneimittel/marktueberwachung/qualitaetsmaengel-und-chargenrueckrufe/chargenrueckrufe.html
(laufend, ab 2018) und .../chargenrueckrufe/archiv-chargenrueckrufe-2003-2015.html (Archiv; Teaserliste bis 2017,
die Jahre 2003-2012 nur als PDF und hier nicht verwendet).
Beide Listen werden ueber die Teaser-Seitenfragmente der Webseite gelesen (paging-<n>.html, oeffentlich, ohne Login).
Datum = teaserDate (Publikationsdatum auf swissmedic.ch). Jeder Kalendertag ab START (erster Teasertag des Archivs) bis gestern (UTC),
0 = keine Mitteilung. Ein Eintrag = eine Mitteilung (Seiten-URL eindeutig); Aktualisierungen erscheinen als
eigener Eintrag mit eigenem Datum."""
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

ID = "swissmedic_chargenrueckrufe"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
B = "https://www.swissmedic.ch/swissmedic/de/home/humanarzneimittel/marktueberwachung/qualitaetsmaengel-und-chargenrueckrufe/chargenrueckrufe"
LISTEN = {
    "laufend": B + "/_jcr_content/par/teaserlist.content.paging-%d.html",
    "archiv": B + "/archiv-chargenrueckrufe-2003-2015/_jcr_content/par/teaserlist.content.paging-%d.html",
}
D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
START = None  # aus den Daten: erster Tag der Teaserlisten
TEASER = re.compile(r'<p class="teaserDate">\s*(\d{2})\.(\d{2})\.(\d{4})\s*</p>\s*<h3>\s*<a href="([^"]+)"[^>]*>(.*?)</a>', re.S)
TOTAL = re.compile(r"Ergebnisse\s+(\d+)\s*-\s*(\d+)\s+von\s+(\d+)")


def hole(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    err = None
    for i in range(5):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):
                raise SystemExit("HTTP %d (Sperre, nicht umgangen): %s" % (e.code, url))
            err = e
        except Exception as e:  # noqa: BLE001
            err = e
        time.sleep(2 + 2 * i)
    raise SystemExit("Abruf gescheitert: %s (%s)" % (url, err))


def lese_liste(muster):
    eintraege = {}
    seite, gesamt = 1, None
    while True:
        s = hole(muster % seite)
        m = TOTAL.search(s)
        if m:
            gesamt = int(m.group(3))
        treffer = TEASER.findall(s)
        if not treffer:
            break
        for t, mo, j, href, titel in treffer:
            eintraege[href] = (dt.date(int(j), int(mo), int(t)), " ".join(html.unescape(re.sub("<[^>]+>", "", titel)).split()))
        if m and int(m.group(2)) >= gesamt:
            break
        seite += 1
        if seite > 60:
            raise SystemExit("zu viele Seiten")
        time.sleep(0.5)
    if gesamt is None or len(eintraege) != gesamt:
        raise SystemExit("unvollstaendig: %d Eintraege gelesen, Liste nennt %s" % (len(eintraege), gesamt))
    return eintraege


def main():
    os.makedirs(D, exist_ok=True)
    alle = {}
    for name, muster in LISTEN.items():
        alle.update(lese_liste(muster))
    if len(alle) < 400:
        raise SystemExit("unerwartet wenige Rueckrufe: %d" % len(alle))
    global START
    START = min(d for d, _ in alle.values())
    ende = dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=1)
    z = {}
    for d, _ in alle.values():
        if START <= d <= ende:
            z[d] = z.get(d, 0) + 1
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        t = io.TextIOWrapper(gz, encoding="utf-8", newline="")
        t.write("datum,wert\n")
        d = START
        while d <= ende:
            t.write("%s,%d\n" % (d.isoformat(), z.get(d, 0)))
            d += dt.timedelta(days=1)
        t.flush()
    with open(os.path.join(D, "rueckrufe.csv.gz"), "wb") as fh:
        fh.write(buf.getvalue())
    meta = {"rueckrufe": {
        "einheit": "Anzahl Chargenrueckrufe",
        "beschreibung": "Taegliche Anzahl Chargenrueckrufe von Humanarzneimitteln (Qualitaetsmaengel), die Swissmedic "
                        "auf swissmedic.ch publiziert; Archiv-Teaserliste (bis 2017) und laufende Liste; 0 an Tagen "
                        "ohne Rueckruf; ab erstem Archiv-Teaser (%s)." % START.isoformat(),
        "quelle_url": B + ".html",
        "verdichtung": "Zaehlung der Rueckrufe je Kalendertag (teaserDate, Schweizer Ortszeit)",
        "verfuegbar_nach_tagen": 1,
        "revidiert": False,
        "publikation": "taeglich: Swissmedic publiziert jeden Chargenrueckruf einzeln mit Publikationsdatum (teaserDate) "
                       "auf swissmedic.ch; aeltere Eintraege werden nur ins Archiv verschoben; konservativ 1 Tag, da "
                       "Uhrzeit unbekannt",
        "status": "aktiv",
    }}
    with open(os.path.join(D, "meta.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=2, sort_keys=True)
    print("%d Rueckrufe, %d Tage mit Rueckruf, ab %s" % (len(alle), len(z), START))


if __name__ == "__main__":
    main()
