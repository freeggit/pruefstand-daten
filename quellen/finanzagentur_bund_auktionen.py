#!/usr/bin/env python3
# Bundesrepublik Deutschland - Finanzagentur: Ergebnisse der Bund-Auktionen seit 1999 als Tagesreihen.
import datetime
import gzip
import io
import json
import os
import re
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

ID = "finanzagentur_bund_auktionen"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
URL = ("https://www.deutsche-finanzagentur.de/fileadmin/user_upload/Institutionelle-investoren/"
       "auktionen/emissionshistorie_en.xlsx")
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
START = datetime.date(1999, 1, 1)
MIN_ZEILEN = 2300
MAX_PAUSE_TAGE = 40  # laengste uebliche Auktionspause (Jahreswechsel); danach gilt die Datei als veraltet
KUPON = {"Bund", "Green", "Bobl", "Schatz", "ILB"}
NOMINAL = {"Bund", "Green"}
LANG = {"10 Y", "15 Y", "20 Y", "30 Y"}
PAPIERE = KUPON | {"Bubill", "USD-Bond"}
VERFAHREN = {"Auc", "M-A", "OH", "Syn"}


def tabelle(inhalt):
    z = zipfile.ZipFile(io.BytesIO(inhalt))
    texte = ["".join(t.text or "" for t in s.iter(NS + "t"))
             for s in ET.fromstring(z.read("xl/sharedStrings.xml"))]
    blatt = [n for n in z.namelist() if n.lower() == "xl/worksheets/sheet1.xml"][0]
    for zeile in ET.fromstring(z.read(blatt)).iter(NS + "row"):
        d = {}
        for c in zeile.iter(NS + "c"):
            v = c.find(NS + "v")
            if v is not None:
                d[re.sub(r"\d", "", c.get("r"))] = texte[int(v.text)] if c.get("t") == "s" else v.text
        yield d


def main():
    req = urllib.request.Request(URL, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as resp:
        zeilen = list(tabelle(resp.read()))
    kopf = [z for z in zeilen if z.get("B") == "Date"]
    if not kopf or kopf[0].get("K") != "Bids" or kopf[0].get("H") != "volume":
        raise SystemExit("Spaltenaufbau der Datei hat sich geaendert")
    gestern = datetime.datetime.now(datetime.timezone.utc).date() - datetime.timedelta(days=1)
    n, letzte = 0, None
    auktionen = {}  # (Tag, Nr., Papier, Laufzeit) -> [Gebote, Emissionsvolumen]
    lang = set()
    for z in zeilen:
        if not (z.get("B", "").isdigit() and z.get("C")):
            continue
        n += 1
        tag = datetime.date(1899, 12, 30) + datetime.timedelta(days=int(z["B"]))
        if z.get("D") not in PAPIERE or z.get("J") not in VERFAHREN:
            raise SystemExit("Unbekannte Art am %s: %s %s" % (tag, z.get("D"), z.get("J")))
        if z["J"] not in ("Auc", "M-A"):
            continue
        letzte = max(letzte or tag, tag)
        if tag > gestern or z["D"] not in KUPON:
            continue
        # Auktionen mit mehreren Wertpapieren (M-A) unter derselben Nummer zusammenfassen.
        a = auktionen.setdefault((tag, z.get("A"), z["D"], z["G"] if z["J"] == "Auc" else "M-A"), [0.0, 0.0])
        a[0] += float(z["K"])
        a[1] += float(z["H"])
        if z["D"] in NOMINAL and z["G"] in LANG:
            lang.add(tag)
    if n < MIN_ZEILEN:
        raise SystemExit("Unvollstaendige Datei: nur %d Zeilen" % n)
    if (gestern - letzte).days > MAX_PAUSE_TAGE:
        raise SystemExit("Letzte Auktion %s: Datei vermutlich veraltet, keine Nullen geschrieben" % letzte)
    unter = {}
    for (tag, _, _, _), (gebote, volumen) in auktionen.items():
        if gebote < volumen:
            unter[tag] = unter.get(tag, 0) + 1
    tage = [START + datetime.timedelta(days=i) for i in range((gestern - START).days + 1)]
    reihen = {"unterdeckte_auktionen": lambda t: unter.get(t, 0),
              "auktion_lang": lambda t: 1 if t in lang else 0}
    os.makedirs(OUT_DIR, exist_ok=True)
    for name, wert in reihen.items():
        text = "datum,wert\n" + "".join("%s,%d\n" % (t.isoformat(), wert(t)) for t in tage)
        ziel = os.path.join(OUT_DIR, name + ".csv.gz")
        with open(ziel + ".tmp", "wb") as f:
            with gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0) as g:
                g.write(text.encode("utf-8"))
        os.replace(ziel + ".tmp", ziel)
    pub = ("taeglich (Finanzagentur: Ergebnis nach Ablauf der Bietungsfrist ueber Nachrichtendienste und Webseite; "
           "Datei der Auktion vom 2026-12-08 trug den Zeitstempel 2026-12-08 10:40 UTC)")
    gemein = {"quelle_url": URL, "verfuegbar_nach_tagen": 0, "revidiert": False}
    meta = {
        "unterdeckte_auktionen": dict(gemein, einheit="Anzahl Auktionen je Tag", publikation=pub,
            beschreibung="Zahl der Auktionen verzinslicher Bundeswertpapiere (Bund, Gruene, Bobl, Schatz, "
                         "inflationsindexierte), bei denen die Gebote unter dem angekuendigten Emissionsvolumen lagen; "
                         "0 an allen anderen Kalendertagen. Ohne Bubills und Syndikate. Quelle: Bundesrepublik "
                         "Deutschland - Finanzagentur GmbH.",
            verdichtung="Anzahl je Tag; Auktionen mit mehreren Wertpapieren unter einer Nummer zusammengefasst"),
        "auktion_lang": dict(gemein, einheit="0/1 (1 = Auktionstag)", publikation=pub +
                             "; Termine vorab im Emissionskalender",
            beschreibung="1 an Tagen mit Auktion nominaler Bundesanleihen ab 10 Jahren Laufzeitsegment (Bund und "
                         "Gruene, 10 bis 30 Jahre), sonst 0. Ohne inflationsindexierte, Syndikate und Eigenbestand. "
                         "Quelle: Bundesrepublik Deutschland - Finanzagentur GmbH.",
            verdichtung="Ereignistag 0/1"),
    }
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
