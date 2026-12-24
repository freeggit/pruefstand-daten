#!/usr/bin/env python3
"""Eurofound, European Restructuring Monitor: angekuendigter Stellenabbau und -aufbau je Tag.

Die Quelle liefert die ganze Ereignisliste in einer CSV-Datei (Knopf «Export data»).
Gezaehlt werden Meldungen je Ankuendigungsdatum, getrennt nach Vorzeichen der
Stellenveraenderung. Laendergruppen (European Union, World) bleiben weg, weil die
Quelle denselben Fall sonst doppelt fuehrt (Land und Gruppe).
"""
import csv
import datetime
import gzip
import io
import json
import os
import time
import urllib.error
import urllib.request

ID = "eurofound_restrukturierungen"
URL = "https://apps.eurofound.europa.eu/restructuring-events/factsheetscsv"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
# Vor 2005 hat die Datenbank (Start 2002) viele Faelle erst lange danach erfasst.
START = datetime.date(2005, 1, 1)
# Grossbritannien wird seit Ende 2020 nicht mehr erfasst; ohne es bleibt der Laenderkreis gleich.
OHNE = {"European Union", "World", "United Kingdom"}
KOPF = ["Id", "Announcement date", "Country", "Company", "Sector", "Restructuring type", "Employment Change"]


def fetch(url, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.read().decode("utf-8-sig")
        except urllib.error.HTTPError as e:
            if e.code in (403, 429) or i == tries - 1:
                raise
        except Exception:
            if i == tries - 1:
                raise
        time.sleep(3 * (i + 1))


def gzip_write(path, rows):
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", fileobj=buf, mode="wb", mtime=0) as gz:
        gz.write(("datum,wert\n" + "".join("%s,%d\n" % r for r in rows)).encode("utf-8"))
    with open(path, "wb") as f:
        f.write(buf.getvalue())


def main():
    leser = csv.DictReader(io.StringIO(fetch(URL)))
    if leser.fieldnames != KOPF:
        raise RuntimeError("Spalten geaendert: %s" % leser.fieldnames)
    heute = datetime.datetime.now(datetime.timezone.utc).date()
    zaehler = {"abbau": {}, "aufbau": {}}
    gesehen, letzte, n = set(), None, 0
    for z in leser:
        n += 1
        tag = datetime.date.fromisoformat(z["Announcement date"].strip())
        if z["Id"] in gesehen or z["Country"].strip() in OHNE or tag > heute:
            continue
        gesehen.add(z["Id"])
        if letzte is None or tag > letzte:
            letzte = tag
        try:
            stellen = int(z["Employment Change"].replace(",", "").strip())
        except ValueError:
            continue  # keine Stellenzahl gemeldet: keiner Richtung zuteilbar
        if tag < START or stellen == 0:
            continue
        reihe = zaehler["abbau" if stellen < 0 else "aufbau"]
        reihe[tag] = reihe.get(tag, 0) + 1
    if n < 30000:
        raise RuntimeError("Export unvollstaendig: nur %d Faelle" % n)

    os.makedirs(OUT_DIR, exist_ok=True)
    # Nullen nur bis zum juengsten erfassten Fall, danach ist noch nichts erhoben.
    for name, werte in zaehler.items():
        rows = []
        for i in range((letzte - START).days + 1):
            tag = START + datetime.timedelta(days=i)
            rows.append((tag.isoformat(), werte.get(tag, 0)))
        gzip_write(os.path.join(OUT_DIR, name + ".csv.gz"), rows)

    pub = ("verzoegert: Das Datum ist der Tag der ersten Medienmeldung (Methodenseite der Quelle). Die Korrespondenten "
           "erfassen den Fall spaeter; aus der Reihenfolge der Fallnummern geschaetzt sind nach 35 Tagen je nach Jahr "
           "rund 80 bis 95% der Faelle eingetragen.")
    meta = {}
    for name, text in (("abbau", "angekuendigtem Stellenabbau (Schliessung, Konkurs, Restrukturierung, Verlagerung)"),
                       ("aufbau", "angekuendigtem Stellenaufbau (vor allem Erweiterungen)")):
        meta[name] = {
            "einheit": "Anzahl Meldungen",
            "beschreibung": "Firmenmeldungen mit %s in der EU und Norwegen je Tag (ohne Vereinigtes Koenigreich, dort endet die Erfassung Ende 2020); "
                            "ab 100 Stellen oder 10%% der Belegschaft an Standorten ueber 250 Personen. "
                            "Laendergruppen «European Union» und «World» ausgeschlossen. "
                            "Quelle: Eurofound, European Restructuring Monitor." % text,
            "quelle_url": "https://apps.eurofound.europa.eu/restructuring-events/search",
            "verdichtung": "Anzahl Faelle je Kalendertag (Announcement date), 0 ohne Fall",
            "verfuegbar_nach_tagen": 35,
            "revidiert": True,
            "publikation": pub,
        }
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
