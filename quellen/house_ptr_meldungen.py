#!/usr/bin/env python3
"""US-Repraesentantenhaus, Clerk Financial Disclosure: Anzahl Periodic Transaction
Reports (PTR, FilingType 'P', Wertpapiergeschaefte von Abgeordneten nach STOCK Act)
je Einreichungstag ab 2014. Jahresindex <JAHR>FD.zip (oeffentlich, ohne Login).
Nur Standardbibliothek."""
import datetime
import gzip
import io
import json
import os
import sys
import urllib.request
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import jahreswechsel  # noqa: E402

ID = "house_ptr_meldungen"
URL = "https://disclosures-clerk.house.gov/public_disc/financial-pdfs/{jahr}FD.zip"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
ERSTES_JAHR = 2014  # erste PTR-Eintraege im Index (2013er Index enthaelt keinen Typ 'P')


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def gzip_write(path, rows):
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        gz.write(("datum,wert\n" + "".join("%s,%s\n" % r for r in rows)).encode())
    with open(path, "wb") as f:
        f.write(buf.getvalue())


def main():
    today = datetime.datetime.now(datetime.timezone.utc).date()
    docs = {}  # DocID -> (datum, mitglied)
    for jahr in range(ERSTES_JAHR, today.year + 1):
        try:
            raw = fetch(URL.format(jahr=jahr))
        except Exception as e:
            if not jahreswechsel.fehlt_noch(e, jahr, today):
                raise
            print("Jahresindex %d noch nicht erschienen" % jahr)
            continue
        z = zipfile.ZipFile(io.BytesIO(raw))
        name = "%dFD.txt" % jahr
        text = z.read(name).decode("utf-8", errors="replace").splitlines()
        h = [c.strip() for c in text[0].split("\t")]
        i_t, i_d, i_id = h.index("FilingType"), h.index("FilingDate"), h.index("DocID")
        i_l, i_f, i_s = h.index("Last"), h.index("First"), h.index("StateDst")
        for l in text[1:]:
            f = l.split("\t")
            if len(f) <= max(i_t, i_d, i_id) or f[i_t].strip() != "P":
                continue
            try:
                d = datetime.datetime.strptime(f[i_d].strip(), "%m/%d/%Y").date()
            except ValueError:
                continue
            if d > today:
                continue
            mitglied = (f[i_l].strip().lower(), f[i_f].strip().lower(), f[i_s].strip().upper())
            docs[f[i_id].strip()] = (d, mitglied)
    if len(docs) < 3000:
        raise RuntimeError("zu wenige PTR-Eintraege: %d" % len(docs))
    anzahl, mitgl = {}, {}
    for d, m in docs.values():
        anzahl[d] = anzahl.get(d, 0) + 1
        mitgl.setdefault(d, set()).add(m)
    first, last = min(anzahl), max(anzahl)  # bis zum letzten Tag mit Eintrag, nichts in die Zukunft
    os.makedirs(OUT_DIR, exist_ok=True)
    for reihe, fn in (("ptr_meldungen", lambda d: anzahl.get(d, 0)),
                      ("ptr_abgeordnete", lambda d: len(mitgl.get(d, ())))):
        rows, d = [], first
        while d <= last:
            rows.append((d.isoformat(), fn(d)))
            d += datetime.timedelta(days=1)
        gzip_write(os.path.join(OUT_DIR, reihe + ".csv.gz"), rows)
    src = "https://disclosures-clerk.house.gov/public_disc/financial-pdfs/<JAHR>FD.zip"
    pub = ("taeglich: Der Clerk schaltet eingereichte PTR laufend auf der Suchseite "
           "disclosures-clerk.house.gov/FinancialDisclosure auf und fuehrt den Jahresindex nach; "
           "beim Test am 4.12.2026 00:30 UTC enthielt der Index Einreichungen vom 2.12.2026. "
           "Darum 2 Tage nach Einreichungsdatum.")
    rev = ("gering: Einreichungsdatum je Dokument fest; vereinzelt spaete Aufschaltung, dann waechst "
           "die Zaehlung eines juengeren Tages nachtraeglich. Keine Wirtschaftsstatistik.")
    common = {"quelle_url": src, "verfuegbar_nach_tagen": 2, "publikation": pub, "revidiert": rev,
              "verdichtung": "Summe je Einreichungstag (FilingDate), Doppel nach DocID entfernt, 0 an Tagen ohne Einreichung"}
    meta = {
        "ptr_meldungen": dict(common, einheit="Anzahl PTR",
            beschreibung="Anzahl Periodic Transaction Reports (Wertpapiergeschaefte von Mitgliedern des US-Repraesentantenhauses, STOCK Act) je Einreichungstag ab 2014"),
        "ptr_abgeordnete": dict(common, einheit="Anzahl Abgeordnete",
            status="ruhend", beschreibung="Anzahl verschiedener Abgeordneter (Name und Wahlkreis) mit mindestens einem PTR je Einreichungstag ab 2014"),
    }
    with open(os.path.join(OUT_DIR, "meta.json"), "w") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
