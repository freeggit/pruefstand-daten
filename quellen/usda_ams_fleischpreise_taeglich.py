#!/usr/bin/env python3
"""USDA AMS Livestock Mandatory Reporting (LMR Datamart, oeffentlich ohne Login/Schluessel):
- rind_cutout_choice: LM_XB403 (PM), Boxed Beef Cutout Choice 600-900, USD je 100 Pfund
- schwein_cutout: LM_PK602 (Nachmittag), Pork Carcass Cutout FOB Plant, USD je 100 Pfund
Datum = Berichtstag. Leere Werte (Rind 2001 bis 2003) werden weggelassen, nichts aufgefuellt. Nur Standardbibliothek."""
import datetime, gzip, io, json, os, urllib.request

ID = "usda_ams_fleischpreise_taeglich"
BASE = "https://mpr.datamart.ams.usda.gov/services/v1.1/reports"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
REIHEN = {
    "rind_cutout_choice": ("/2453/Current%20Cutout%20Values", "choice_600_900_current", 5800, "2004-01-31",
        "Grosshandelswert eines Rinderschlachtkoerpers (Boxed Beef Cutout, Choice 600-900 Pfund, ausgehandelte Verkaeufe), USA national, LM_XB403 PM"),
    "schwein_cutout": ("/2498/Cutout%20and%20Primal%20Values", "pork_carcass", 3300, "2013-12-31",
        "Grosshandelswert eines Schweineschlachtkoerpers (Pork Carcass Cutout, FOB Plant, ausgehandelte Verkaeufe), USA national, LM_PK602 Nachmittag"),
}


def hole(pfad):
    req = urllib.request.Request(BASE + pfad, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def main():
    fertig, meta = {}, {}
    for name, (pfad, feld, mindestens, spaetester_beginn, text) in REIHEN.items():
        d = hole(pfad)
        if not isinstance(d, dict) or d["stats"]["totalRows:"] != len(d["results"]):
            raise SystemExit("Antwort unvollstaendig: " + name)
        werte = {}
        for z in d["results"]:
            if not z.get(feld):
                continue
            tag = datetime.datetime.strptime(z["report_date"], "%m/%d/%Y").date().isoformat()
            wert = float(z[feld].replace(",", ""))
            if wert <= 0:
                continue
            if tag in werte and werte[tag] != wert:
                raise SystemExit("zwei Werte am %s: %s" % (tag, name))
            werte[tag] = wert
        zeilen = sorted(werte.items())
        if len(zeilen) < mindestens or zeilen[0][0] > spaetester_beginn:
            raise SystemExit("Historie zu kurz: %s, %d Zeilen" % (name, len(zeilen)))
        fertig[name] = zeilen
        meta[name] = {
            "einheit": "USD je 100 Pfund",
            "beschreibung": text,
            "quelle_url": BASE + pfad,
            "verdichtung": "keine; ein Nachmittagsbericht je Handelstag",
            "verfuegbar_nach_tagen": 0,
            "publikation": "taeglich: der Bericht erscheint am Berichtstag gegen 15 Uhr Central Time (Feld published_date im Datamart, "
                           "z.B. 31.12.2026 14:43 und 14:54); Berichte von Januar bis etwa Juni 2004 tragen das spaetere Ladedatum 2004; Berichte 2001 bis 2003 sind im Datamart ohne Wert.",
            "revidiert": "selten: einzelne Berichte tragen ein spaeteres published_date (Korrektur oder Nachladung); der Datamart zeigt nur die letzte Fassung.",
            "status": "aktiv",
            "lizenz": "US-Bundesbehoerde, gemeinfrei",
        }
    os.makedirs(OUT, exist_ok=True)
    for name, zeilen in fertig.items():
        buf = io.BytesIO()
        with gzip.GzipFile(filename="", fileobj=buf, mode="wb", mtime=0) as gz:
            gz.write(("datum,wert\n" + "".join("%s,%s\n" % z for z in zeilen)).encode())
        with open(os.path.join(OUT, name + ".csv.gz"), "wb") as f:
            f.write(buf.getvalue())
        print(name, len(zeilen), zeilen[0], zeilen[-1])
    with open(os.path.join(OUT, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
