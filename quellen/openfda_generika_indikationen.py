#!/usr/bin/env python3
"""openFDA Drugs@FDA (Massendatei): taegliche Anzahl Generika-Erstzulassungen (ANDA ORIG AP)
und Indikationserweiterungen (NDA/BLA SUPPL AP, Klasse EFFICACY). Nur Standardbibliothek."""
import datetime
import gzip
import io
import json
import os
import sys
import time
import urllib.request
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vorfassung  # noqa: E402

ID = "openfda_generika_indikationen"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
INDEX = "https://api.fda.gov/download.json"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
START = datetime.date(1975, 1, 1)  # ab hier dichte Erfassung (vorher Einzelfaelle)


def fetch(url, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(3 * (i + 1))


def gzip_write(path, rows):
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        gz.write(("datum,wert\n" + "".join("%s,%d\n" % r for r in rows)).encode())
    with open(path, "wb") as f:
        f.write(buf.getvalue())


def iso(dt):
    if not dt or len(dt) != 8:
        return None
    try:
        return datetime.date(int(dt[:4]), int(dt[4:6]), int(dt[6:8]))
    except ValueError:
        return None


def main():
    idx = json.loads(fetch(INDEX))
    parts = idx["results"]["drug"]["drugsfda"]["partitions"]
    recs = []
    lu = None
    for p in parts:
        z = zipfile.ZipFile(io.BytesIO(fetch(p["file"])))
        d = json.loads(z.read(z.namelist()[0]))
        lu = (d.get("meta") or {}).get("last_updated") or lu
        recs.extend(d.get("results", []))
    if len(recs) < 20000:
        raise SystemExit("Abruffehler %s: nur %d Datensaetze" % (ID, len(recs)))
    anda = {}   # application_number -> fruehestes ORIG-AP-Datum
    eff = {}    # Datum -> Anzahl
    for r in recs:
        a = r.get("application_number", "")
        for s in r.get("submissions", []) or []:
            if s.get("submission_status") != "AP":
                continue
            d = iso(s.get("submission_status_date"))
            if d is None:
                continue
            if a.startswith("ANDA") and s.get("submission_type") == "ORIG":
                if a not in anda or d < anda[a]:
                    anda[a] = d
            elif a[:3] in ("NDA", "BLA") and s.get("submission_type") == "SUPPL" \
                    and s.get("submission_class_code") == "EFFICACY":
                eff[d] = eff.get(d, 0) + 1
    cnt_anda = {}
    for d in anda.values():
        cnt_anda[d] = cnt_anda.get(d, 0) + 1
    today = datetime.datetime.now(datetime.timezone.utc).date()
    # Ende = juengster Zulassungstag beider Reihen (nicht last_updated): Tage danach koennten
    # noch nicht aufgeschaltet sein; so werden keine ungesicherten Nullen geschrieben.
    ende = min(max(max(cnt_anda), max(eff)), today)
    os.makedirs(OUT_DIR, exist_ok=True)
    for name, cnt in (("anda_erstzulassungen", cnt_anda), ("indikationserweiterungen", eff)):
        rows = []
        d = START
        while d <= ende:
            rows.append((d.isoformat(), cnt.get(d, 0)))
            d += datetime.timedelta(days=1)
        pfad = os.path.join(OUT_DIR, name + ".csv.gz")
        vorfassung.pruefe(pfad, rows, ID + ":" + name)
        gzip_write(pfad, rows)
    pub = ("taeglich mit Verzoegerung: FDA schaltet Zulassungen in Drugs@FDA nach dem Entscheid auf, "
           "openFDA aktualisiert die Massendatei laufend (meta.last_updated); beobachtet 3-10 Tage")
    meta = {
        "anda_erstzulassungen": {
            "einheit": "Anzahl Zulassungen",
            "beschreibung": "Taegliche Anzahl Erstzulassungen von Generika (ANDA, submission_type ORIG, Status AP; "
                            "je Antrag das frueheste Datum), Datum = FDA-Entscheiddatum (submission_status_date), "
                            "0 an Tagen ohne Zulassung, ab 1975",
            "quelle_url": "https://download.open.fda.gov/drug/drugsfda/",
            "verdichtung": "Summe je Kalendertag",
            "verfuegbar_nach_tagen": 10,
            "revidiert": False,
            "publikation": pub,
        },
        "indikationserweiterungen": {
            "einheit": "Anzahl Zulassungen",
            "beschreibung": "Taegliche Anzahl genehmigter Wirksamkeits-Ergaenzungen (neue Indikation u.ae.; NDA/BLA, "
                            "submission_type SUPPL, submission_class_code EFFICACY, Status AP), Datum = FDA-Entscheiddatum, "
                            "0 an Tagen ohne Zulassung, ab 1975",
            "quelle_url": "https://download.open.fda.gov/drug/drugsfda/",
            "verdichtung": "Summe je Kalendertag",
            "verfuegbar_nach_tagen": 10,
            "revidiert": False,
            "publikation": pub,
        },
    }
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
