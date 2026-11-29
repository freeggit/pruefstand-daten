#!/usr/bin/env python3
"""USDA AMS Livestock Mandatory Reporting (LMR Datamart, oeffentlich ohne Login/Schluessel):
- schweine_geschlachtet: LM_HG201 'National Daily Direct Prior Day Slaughtered Swine', Barrows/Gilts Kopfzahl
- rinder_geliefert: LM_CT106 'National Daily Slaughter Cattle - Committed and Delivered', Delivered current_volume
Datum = Veroeffentlichungstag des Berichts (report_date bzw. report_date_end, vormittags Central Time),
damit nichts vorweggenommen wird. Bei mehreren Zeilen je Tag zaehlt die zuerst veroeffentlichte.
Nur Standardbibliothek."""
import datetime, gzip, io, json, os, urllib.request

ID = "usda_ams_schlachtzahlen_taeglich"
BASE = "https://mpr.datamart.ams.usda.gov/services/v1.1/reports"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)


def fetch_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def gzip_write(path, rows):
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        gz.write(("datum,wert\n" + "".join("%s,%s\n" % r for r in rows)).encode())
    with open(path, "wb") as f:
        f.write(buf.getvalue())


def mdy(s):
    return datetime.datetime.strptime(s.strip()[:10], "%m/%d/%Y").date()


def pub(s):
    try:
        return datetime.datetime.strptime(s.strip(), "%m/%d/%Y %H:%M:%S")
    except Exception:
        return datetime.datetime.max


def num(s):
    if s is None:
        return None
    s = str(s).replace(",", "").strip()
    try:
        return int(float(s))
    except ValueError:
        return None


def pick(cands):
    """je Datum: zuerst veroeffentlichte Zeile (Original vor Korrektur)."""
    out = {}
    for d, p, corr, v in cands:
        key = (p, 1 if corr else 0)
        if d not in out or key < out[d][0]:
            out[d] = (key, v)
    return sorted((d.isoformat(), v) for d, (k, v) in out.items())


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    today = datetime.date.today()
    # Schweine, jahresweise
    sw = []
    for y in range(2001, today.year + 1):
        url = "%s/2511/Summary?q=report_date=01/01/%d:12/31/%d" % (BASE, y, y)
        d = fetch_json(url)
        if isinstance(d, str):
            continue
        for r in d.get("results", []):
            v = num(r.get("barrows_head_count"))
            if v is None or not r.get("report_date"):
                continue
            sw.append((mdy(r["report_date"]), pub(r.get("published_date") or ""), r.get("is_correction") == "Y", v))
    # Rinder, gesamte Historie in einer Abfrage
    d = fetch_json(BASE + "/2656/Summary")
    ri = []
    for r in d.get("results", []):
        if (r.get("purchasing_basis") or "").strip().lower() != "delivered":
            continue
        v = num(r.get("current_volume"))
        # US-Rinderschlachtung liegt bei rund 100 000 bis 130 000 Kopf je Tag; Werte ueber 500 000
        # sind Erfassungsfehler (2011-07-01: 2 153 311) und werden weggelassen, nicht ersetzt.
        if v is None or v > 500000 or not r.get("report_date_end"):
            continue
        ri.append((mdy(r["report_date_end"]), pub(r.get("published_date") or ""), r.get("is_correction") == "Y", v))
    series = {"schweine_geschlachtet": pick(sw), "rinder_geliefert": pick(ri)}
    for k, rows in series.items():
        if len(rows) < 500:
            raise SystemExit("zu wenige Zeilen fuer %s: %d" % (k, len(rows)))
        gzip_write(os.path.join(OUT_DIR, k + ".csv.gz"), rows)
    common = {
        "verdichtung": "keine; ein Tagesbericht je Handelstag, Datum = Veroeffentlichungstag; bei Korrekturzeilen zaehlt die zuerst veroeffentlichte Zeile",
        "verfuegbar_nach_tagen": 0,
        "publikation": "taeglich: LMR-Tagesberichte werden am Berichtstag vormittags (Central Time) veroeffentlicht (Feld published_date im Datamart, z.B. LM_HG201 ca. 10:00, LM_CT106 ca. 11:00 CT); Datum ist dieser Veroeffentlichungstag.",
        "revidiert": "selten: AMS veroeffentlicht gelegentlich Korrekturen (is_correction=Y), meist am selben Berichtstag; hier zaehlt die zuerst veroeffentlichte Zeile. Ein offensichtlicher Erfassungsfehler (Rinder 2011-07-01, 2 153 311 Kopf) ist weggelassen. Fruehe Jahre 2001-2003 wurden 2004 ins Datamart geladen (Werte der damaligen Berichte).",
        "lizenz": "US-Bundesbehoerde, gemeinfrei",
    }
    meta = {
        "schweine_geschlachtet": dict(common, einheit="Kopf",
            beschreibung="Unter LMR gemeldete Schlachtung von Mastschweinen (Barrows/Gilts) der Packer am Vortag, USA national (LM_HG201), Datum = Veroeffentlichungstag",
            quelle_url=BASE + "/2511/Summary"),
        "rinder_geliefert": dict(common, einheit="Kopf",
            beschreibung="Unter LMR gemeldete an Schlachthoefe gelieferte Schlachtrinder (Delivered, current_volume) des Vortags bzw. seit letztem Bericht, USA national (LM_CT106), Datum = Veroeffentlichungstag",
            quelle_url=BASE + "/2656/Summary"),
    }
    with open(os.path.join(OUT_DIR, "meta.json"), "w") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)
    for k, rows in series.items():
        print(k, len(rows), rows[0], rows[-1])


if __name__ == "__main__":
    main()
