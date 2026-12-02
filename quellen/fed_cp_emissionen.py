#!/usr/bin/env python3
"""Fed Commercial Paper: taegliches Emissionsvolumen (Summe aller Laufzeitklassen) je Emittententyp."""
import gzip, io, json, os, re, urllib.request, zipfile

ID = "fed_cp_emissionen"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(__file__), "..", "data", "neu", ID)
URL = "https://www.federalreserve.gov/datadownload/Output.aspx?rel=CP&filetype=zip"
BUCKETS = ["1_4", "5_9", "10_20", "21_40", "41_80", "GT80"]
REIHEN = {
    "fin_aa_usd": ("FIN", "AA", "AA-Finanzemittenten (Banken, Finanzgesellschaften)"),
    "nonfin_aa_usd": ("NONFIN", "AA", "AA-Nichtfinanzemittenten (Industrie, Handel, Versorger)"),
    "abcp_aa_usd": ("AB", "AA", "AA forderungsbesicherte Papiere (ABCP)"),
}
SER = re.compile(rb'<kf:Series [^>]*SERIES_NAME="([^"]+)"[^>]*>(.*?)</kf:Series>', re.S)
OBS = re.compile(rb'<frb:Obs OBS_STATUS="([^"]+)" OBS_VALUE="([^"]+)" TIME_PERIOD="([0-9-]+)"')


def fetch():
    req = urllib.request.Request(URL, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = r.read()
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return z.read("CP_data.xml")


def gzip_write(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        t = io.TextIOWrapper(gz, encoding="utf-8", newline="")
        t.write("datum,wert\n")
        for d, v in rows:
            t.write("%s,%s\n" % (d, v))
        t.flush()
    with open(path, "wb") as f:
        f.write(buf.getvalue())


def main():
    xml = fetch()
    series = {}
    for m in SER.finditer(xml):
        name = m.group(1).decode()
        if not name.endswith(".AMT"):
            continue
        obs = {}
        for st, v, d in OBS.findall(m.group(2)):
            if st == b"A":
                obs[d.decode()] = float(v)
        series[name] = obs
    meta = {}
    for rid, (typ, rat, txt) in REIHEN.items():
        parts = [series["%s.%s.%s.AMT" % (typ, b, rat)] for b in BUCKETS]
        # Tag nur, wenn alle sechs Laufzeitklassen einen Normalwert haben (nichts auffuellen)
        days = set(parts[0])
        for p in parts[1:]:
            days &= set(p)
        rows = [(d, round(sum(p[d] for p in parts), 1)) for d in sorted(days)]
        if len(rows) < 500:
            raise SystemExit("zu wenig Daten fuer " + rid)
        gzip_write(os.path.join(OUT_DIR, rid + ".csv.gz"), rows)
        meta[rid] = {
            "einheit": "Mio. USD je Tag",
            "beschreibung": "Neu ausgegebenes Commercial Paper, %s, Nennwert aller Emissionen des Tages (Summe der sechs Laufzeitklassen 1-4, 5-9, 10-20, 21-40, 41-80, >80 Tage; Fed-Commercial-Paper-Release, Volumenstatistik aus DTC-Abwicklungsdaten)." % txt,
            "quelle_url": URL,
            "verdichtung": "Summe der sechs Laufzeitklassen desselben Tages; Tage mit fehlender Klasse (Status ND) ausgelassen",
            "publikation": "taeglich (Fed Commercial Paper Release, werktags am naechsten Geschaeftstag um ca. 13 Uhr ET veroeffentlicht; Beleg: federalreserve.gov/releases/cp/about.htm)",
            "verfuegbar_nach_tagen": 1,
            "revidiert": False,
        }
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
