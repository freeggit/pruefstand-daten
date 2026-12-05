#!/usr/bin/env python3
"""London Stock Exchange: Neuzulassungen (New Issues) und IPOs je Tag, Main Market und AIM, ab 1995.
Quelle: offizielle Liste «New issues and IPOs» (Excel) der LSE, monatlich aktualisiert, alle je
zugelassenen Emittenten inkl. spaeter delisteter Firmen. Nur Standardbibliothek (zipfile/XML)."""
import datetime
import gzip
import io
import json
import os
import re
import sys
import urllib.request
import zipfile
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vorfassung  # noqa: E402

ID = "lse_neuzulassungen_dichte"
LISTE = "https://docs.londonstockexchange.com/reports/new-issues-ipos/latest.json"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
EPOCH = datetime.date(1899, 12, 30)


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def col(ref):
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group(0):
        n = n * 26 + ord(ch) - 64
    return n - 1


def blatt(z, name):
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
    rid = None
    for s in wb.find("m:sheets", NS):
        if s.get("name") == name:
            rid = s.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
    if rid is None:
        raise SystemExit("Blatt %r fehlt" % name)
    ziel = [r.get("Target") for r in rels if r.get("Id") == rid][0]
    ziel = "xl/" + ziel.lstrip("/").replace("xl/", "")
    strs = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", NS):
            strs.append("".join(t.text or "" for t in si.iter("{%s}t" % NS["m"])))
    zeilen = []
    for row in ET.fromstring(z.read(ziel)).iter("{%s}row" % NS["m"]):
        r = {}
        for c in row.findall("m:c", NS):
            v = c.find("m:v", NS)
            if v is None or v.text is None:
                isv = c.find("m:is", NS)
                if isv is None:
                    continue
                val = "".join(t.text or "" for t in isv.iter("{%s}t" % NS["m"]))
            else:
                val = v.text
                if c.get("t") == "s":
                    val = strs[int(val)]
            r[col(c.get("r"))] = val.strip()
        zeilen.append(r)
    return zeilen


def gz(path, rows):
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as g:
        g.write(("datum,wert\n" + "".join("%s,%s\n" % x for x in rows)).encode())
    with open(path, "wb") as f:
        f.write(buf.getvalue())


def zahl(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def main():
    info = json.loads(get(LISTE))
    link = [d for d in info["Data"] if d.get("fileType") == "xlsx"][0]["downloadLink"]
    z = zipfile.ZipFile(io.BytesIO(get(link)))
    rows = blatt(z, "New Issues and IPOs")
    stand = None
    for r in rows[:5]:
        m = re.search(r"At (\d{1,2} \w+ \d{4})", r.get(0, ""))
        if m:
            stand = datetime.datetime.strptime(m.group(1), "%d %B %Y").date()
    if stand is None:
        raise SystemExit("Standdatum fehlt")
    kopf = None
    for i, r in enumerate(rows):
        if r.get(0) == "Market" and r.get(1) == "Date":
            kopf = i
            break
    if kopf is None:
        raise SystemExit("Kopfzeile fehlt")
    h = {v: k for k, v in rows[kopf].items()}
    k_ipo = h["LSE IPO"]
    k_neu = [k for v, k in h.items() if re.sub(r"[^a-z]", "", v.lower()).startswith("moneyraisednew")]
    soll = None
    for r in rows[:kopf]:
        if r.get(0, "").isdigit():
            soll = int(r[0])
    alle, ipo, kap = {}, {}, {}
    n = 0
    for r in rows[kopf + 1:]:
        d = zahl(r.get(1))
        if not r.get(0):
            continue
        if d is not None:
            tag = EPOCH + datetime.timedelta(days=int(d))
        else:
            try:
                tag = datetime.datetime.strptime(r.get(1, ""), "%d/%m/%Y").date()
            except ValueError:
                raise SystemExit("Datum unlesbar: %r" % r.get(1))
        if tag > stand:
            continue
        n += 1
        alle[tag] = alle.get(tag, 0) + 1
        if r.get(k_ipo, "").upper() in ("IPO", "LSE IPO"):
            ipo[tag] = ipo.get(tag, 0) + 1
        if k_neu:
            v = zahl(r.get(k_neu[0]))
            if v:
                kap[tag] = kap.get(tag, 0.0) + v
    if soll is not None and n < soll:
        raise SystemExit("nur %d von %d Zeilen gelesen" % (n, soll))
    erste = min(alle)
    tage = [erste + datetime.timedelta(days=i) for i in range((stand - erste).days + 1)]
    reihen = {
        "anzahl_neuzulassungen": [(t.isoformat(), alle.get(t, 0)) for t in tage],
        "anzahl_ipo": [(t.isoformat(), ipo.get(t, 0)) for t in tage],
    }
    if kap:
        reihen["kapital_neu_mio_gbp"] = [(t.isoformat(), round(kap.get(t, 0.0), 4)) for t in tage]
    os.makedirs(OUT, exist_ok=True)
    for name, z_ in reihen.items():
        p = os.path.join(OUT, name + ".csv.gz")
        vorfassung.pruefe(p, z_, ID + ":" + name, art="ereignis" if name != "kapital_neu_mio_gbp" else "summe")
    for name, z_ in reihen.items():
        gz(os.path.join(OUT, name + ".csv.gz"), z_)
    pub = ("verzoegert: Zulassung selbst ist am Zulassungstag oeffentlich (LSE-Handelsbeginn, RNS-Mitteilung), "
           "die Sammelliste der LSE wird aber nur monatlich (Anfang Folgemonat, Stand Monatsende) "
           "aktualisiert; Beleg: Feld publishedDate in %s" % LISTE)
    gemein = {"quelle_url": link, "verfuegbar_nach_tagen": 0, "revidiert": False, "publikation": pub}
    meta = {
        "anzahl_neuzulassungen": dict(gemein, einheit="Anzahl Emittenten",
            beschreibung="Anzahl Emittenten mit Erstzulassung an einem LSE-Markt (Main Market, AIM, SFM) je Tag, "
                         "IPOs und Nicht-IPOs (Introductions, Reverse Takeovers, Marktwechsel); Datum = Zulassungstag",
            verdichtung="Summe der Zulassungen je Kalendertag (0 an Tagen ohne Zulassung)"),
        "anzahl_ipo": dict(gemein, einheit="Anzahl Emittenten",
            beschreibung="Anzahl LSE-IPOs (Erstzulassung mit Kapitalaufnahme) je Tag; Datum = Zulassungstag",
            verdichtung="Summe der IPOs je Kalendertag (0 an Tagen ohne IPO)"),
    }
    if kap:
        meta["kapital_neu_mio_gbp"] = dict(gemein, einheit="Mio. GBP",
            beschreibung="Bei Zulassung durch neue Aktien aufgenommenes Kapital (Money Raised New) je Tag",
            verdichtung="Summe je Kalendertag (0 an Tagen ohne Zulassung)")
    with open(os.path.join(OUT, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)
    print(ID, "Stand", stand, "Zeilen", n, "Soll", soll, {k: sum(v for _, v in z_) for k, z_ in reihen.items()})


if __name__ == "__main__":
    main()
