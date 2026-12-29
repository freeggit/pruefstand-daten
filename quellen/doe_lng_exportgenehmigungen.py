#!/usr/bin/env python3
# US-Energieministerium: neue langfristige Genehmigungen fuer LNG-Ausfuhren in Laender ohne Freihandelsabkommen, je Tag.
import datetime
import gzip
import html
import io
import json
import os
import re
import time
import urllib.error
import urllib.request

ID = "doe_lng_exportgenehmigungen"
REIHE = "neue_genehmigungen_nicht_fha"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
START = datetime.date(2010, 1, 1)
ALT = "https://hgeo.energy.gov/ng_regulation/orders-%d-index"
NEU = "https://www.energy.gov/hgeo/"
SEITEN = {
    2010: ALT % 2010, 2011: ALT % 2011, 2012: ALT % 2012,
    2013: NEU + "articles/listing-doefe-authorizations-issued-2013",
    2014: NEU + "articles/listing-doefe-authorizations-issued-2014",
    2015: NEU + "articles/listing-doefe-authorizationsorders-issued-2015",
    2016: NEU + "listing-doefe-authorizationsorders-issued-2016",
    2017: NEU + "listing-doefe-authorizationsorders-issued-2017",
    2018: NEU + "listing-doefe-authorizationsorders-issued-2018-0",
    2019: NEU + "listing-doefe-authorizationsorders-issued-2019",
    2020: NEU + "listing-doefe-authorizationsorders-issued-2020",
    2021: NEU + "articles/listing-doefe-authorizationsorders-issued-2021",
    2022: NEU + "articles/listing-doe-authorizationsorders-issued-2022",
}
AB_2023 = NEU + "articles/listing-doe-authorizationsordersnotices-issued-%d"
MIN_ZEILEN = 140      # jede abgeschlossene Jahresliste hat bisher 156 bis 220 Verfuegungen
MIN_TREFFER = 55

NICHT_FHA = re.compile(r"non[- ]*(free|FTA)|n-?FTA|NFTA", re.I)
ERTEILT = re.compile(r"grant\w* .*(long-?\s?term|authori[tz])", re.I)
ANDERES = re.compile(r"blanket|vacat|amend|exten|request|denying|rehearing|dismiss", re.I)


def hole(url):
    for versuch in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code < 500 or versuch == 2:
                raise
        except (urllib.error.URLError, TimeoutError):
            if versuch == 2:
                raise
        time.sleep(3)


def zeilen(text, jahr):
    """(Datum, Zellen) aller Verfuegungen einer Jahresliste."""
    aus = []
    for tr in re.findall(r"<tr.*?</tr>", text, re.S):
        c = [" ".join(html.unescape(re.sub(r"<[^>]+>", " ", x)).split())
             for x in re.findall(r"<t[dh].*?</t[dh]>", tr, re.S)]
        if len(c) < 5:
            continue
        m = re.fullmatch(r"(\d\d?)/(\d\d?)/(\d{4}|\d\d)", c[2].replace(" ", ""))
        treffer = bool(NICHT_FHA.search(c[4]) and ERTEILT.search(c[4]) and not ANDERES.search(c[4]))
        d = None
        if m:
            j = int(m[3]) + (2000 if len(m[3]) == 2 else 0)
            try:
                d = datetime.date(j, int(m[1]), int(m[2]))
            except ValueError:
                d = None
        if d is None or d.year != jahr:
            if treffer:
                raise SystemExit("Genehmigung %s ohne gueltiges Datum: %r (Liste %d)" % (c[0], c[2], jahr))
            continue
        aus.append((d, treffer))
    return aus


def main():
    heute = datetime.datetime.now(datetime.timezone.utc).date()
    zaehler = {}
    letzter = None
    for jahr in range(START.year, heute.year + 1):
        try:
            text = hole(SEITEN.get(jahr) or AB_2023 % jahr)
        except urllib.error.HTTPError as e:
            # Die Liste des neuen Jahres erscheint erst mit den ersten Verfuegungen.
            if e.code == 404 and jahr == heute.year and heute.month == 1:
                break
            raise
        z = [x for x in zeilen(text, jahr) if x[0] <= heute]
        if jahr < heute.year and len(z) < MIN_ZEILEN:
            raise SystemExit("Liste %d unvollstaendig: %d Verfuegungen" % (jahr, len(z)))
        if not z:
            if jahr == heute.year and heute.month == 1:
                break
            raise SystemExit("Liste %d leer" % jahr)
        letzter = max(d for d, _ in z)
        for d, treffer in z:
            if treffer:
                zaehler[d] = zaehler.get(d, 0) + 1
        time.sleep(0.5)
    if sum(zaehler.values()) < MIN_TREFFER:
        raise SystemExit("Zu wenige Genehmigungen erkannt: %d" % sum(zaehler.values()))
    # Ende = juengste in der Liste gefuehrte Verfuegung (gleich welcher Art): spaetere Tage sind noch
    # nicht belegt und werden nicht als 0 behauptet.
    puffer = io.StringIO()
    puffer.write("datum,wert\n")
    d = START
    while d <= letzter:
        puffer.write("%s,%d\n" % (d.isoformat(), zaehler.get(d, 0)))
        d += datetime.timedelta(days=1)
    os.makedirs(OUT_DIR, exist_ok=True)
    ziel = os.path.join(OUT_DIR, REIHE + ".csv.gz")
    with open(ziel + ".tmp", "wb") as f:
        with gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0) as g:
            g.write(puffer.getvalue().encode("utf-8"))
    os.replace(ziel + ".tmp", ziel)
    meta = {REIHE: {
        "einheit": "Anzahl Verfuegungen je Tag",
        "beschreibung": "Neu erteilte (auch bedingt erteilte) langfristige Genehmigungen des US-Energieministeriums fuer die "
                        "Ausfuhr von verfluessigtem oder verdichtetem Erdgas in Laender ohne Freihandelsabkommen; 0 an Tagen "
                        "ohne Genehmigung. Nicht gezaehlt: kurzfristige Pauschalbewilligungen, Aenderungen, Verlaengerungen, "
                        "Widerrufe, Ablehnungen und Wiedererwaegungen. Quelle: U.S. Department of Energy.",
        "quelle_url": AB_2023 % heute.year,
        "verdichtung": "Anzahl je Kalendertag (Ausstellungsdatum der Verfuegung)",
        "verfuegbar_nach_tagen": 1,
        "publikation": "taeglich (Datum = Ausstellungstag der Verfuegung laut Jahresliste des Ministeriums; ein Tag Zuschlag, "
                       "weil die Uhrzeit der Bekanntgabe nicht belegt ist)",
        "revidiert": False,
    }}
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
