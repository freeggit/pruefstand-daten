"""Tests zu Vorschlag 36 (Fed-Block, 28.12.2026): fetch_fed.py mit Kunstdaten, ohne Netz.
Aufruf: python test_fetch_fed.py (im Stammverzeichnis neben fetch_fed.py). Der Abruf wird durch einen Stellvertreter
ersetzt, der nur Kunstdaten liefert und jede angefragte Adresse prüft. Die Kunstdaten bilden die Formate nach, wie
sie die Fed und das Treasury beschreiben (SDMX-XML im ZIP, Tabelle der Zieländerungen, Atom/OData-XML); geprüft
werden Lesen, Leerstellen, Prüfbereich, Kürzungsschutz, Fehler je Quelle, bedingter Abruf, Rechnung der drei
Treasury-Reihen (mit unabhängiger Nachrechnung) und die Übergangsprüfung gegen FRED-Dateien."""
import csv, hashlib, io, json, math, os, random, re, shutil, sys, tempfile, urllib.error, zipfile
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from xml.sax.saxutils import escape

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
import fetch_fed as ff  # noqa: E402

ff.PAUSE = 0
HEUTE = date(2026, 12, 28)
N = 0


def ok(bed, name):
    global N
    assert bed, name
    N += 1
    print("ok ", name)


# ---------------------------------------------------------------- Kunstdaten

def feiertag(d):
    return (d.month, d.day) in ((1, 1), (7, 4), (12, 25))


def werktage(von, bis):
    d, aus = von, []
    while d <= bis:
        if d.weekday() < 5:
            aus.append(d)
        d += timedelta(days=1)
    return aus


def reihe_b(kennung, kurz, start, ende, stellen, basis, schritt, seed):
    rnd = random.Random(seed)
    obs, x = [], basis
    for d in werktage(start, ende):
        if feiertag(d):
            obs.append((d.isoformat(), "ND", "-9999"))
            continue
        x = max(basis * 0.2, x + rnd.uniform(-schritt, schritt))
        obs.append((d.isoformat(), "A", f"{x:.{stellen}f}"))
    return {"kennung": kennung, "kurz": kurz, "freq": "9", "unit": "Percent", "mult": "1", "obs": obs}


def reihe_w(kennung, kurz, start, ende, seed):
    rnd = random.Random(seed)
    obs, d, x = [], start, 700000
    while d <= ende:
        x += rnd.randint(-20000, 60000)
        obs.append((d.isoformat(), "A", str(x)))
        d += timedelta(days=7)
    return {"kennung": kennung, "kurz": kurz, "freq": "17", "unit": "Currency", "mult": "1000000", "obs": obs}


def sdmx_zip(rel, reihen):
    kopf = ('<?xml version="1.0" encoding="UTF-8"?>\n<message:MessageGroup '
            'xmlns:message="http://www.SDMX.org/resources/SDMXML/schemas/v1_0/message" '
            'xmlns:common="http://www.SDMX.org/resources/SDMXML/schemas/v1_0/common" '
            'xmlns:frb="http://www.federalreserve.gov/structure/compact/common" '
            f'xmlns:kf="http://www.federalreserve.gov/structure/compact/{rel}_{rel}">\n'
            f'<message:Header><message:ID>{rel}</message:ID></message:Header>\n<frb:DataSet id="{rel}">\n')
    teile = [kopf]
    for r in reihen:
        teile.append(f'<kf:Series CURRENCY="USD" FREQ="{r["freq"]}" SERIES_NAME="{escape(r["kennung"])}" '
                     f'UNIT="{r["unit"]}" UNIT_MULT="{r["mult"]}">\n<frb:Annotations>'
                     '<common:Annotation><common:AnnotationType>Short Description</common:AnnotationType>'
                     f'<common:AnnotationText>{escape(r["kurz"])}</common:AnnotationText></common:Annotation>'
                     '<common:Annotation><common:AnnotationType>Long Description</common:AnnotationType>'
                     '<common:AnnotationText>Kunstdaten</common:AnnotationText></common:Annotation></frb:Annotations>\n')
        teile += [f'<frb:Obs OBS_STATUS="{s}" OBS_VALUE="{v}" TIME_PERIOD="{d}" />\n' for d, s, v in r["obs"]]
        teile.append("</kf:Series>\n")
    teile.append("</frb:DataSet>\n</message:MessageGroup>\n")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:   # feste Zeitstempel: gleicher Inhalt, gleiche Bytes
        z.writestr(zipfile.ZipInfo(f"{rel}_struct.xsd", (2026, 12, 22, 21, 15, 0)), "<xs:schema/>")
        z.writestr(zipfile.ZipInfo(f"{rel}_data.xml", (2026, 12, 22, 21, 15, 0)), "".join(teile), zipfile.ZIP_DEFLATED)
    return buf.getvalue()


LAND = {"SZ": "SWITZERLAND", "UK": "UNITED KINGDOM", "JA": "JAPAN", "CA": "CANADA", "AL": "AUSTRALIA",
        "NZ": "NEW ZEALAND", "SI": "SINGAPORE", "TH": "THAILAND", "BZ": "BRAZIL", "CH": "CHINA", "NO": "NORWAY",
        "MA": "MALAYSIA", "IN": "INDIA", "KO": "KOREA", "SF": "SOUTH AFRICA", "MX": "MEXICO", "SD": "SWEDEN",
        "TA": "TAIWAN"}
FX_BASIS = {"SZ": 1.2, "UK": 1.5, "JA": 110, "CA": 1.3, "AL": 0.8, "NZ": 0.7, "SI": 1.5, "TH": 35, "BZ": 3.0,
            "CH": 7.0, "NO": 8.0, "MA": 4.0, "IN": 60, "KO": 1100, "SF": 10, "MX": 15, "SD": 8.0, "TA": 30}


def kunst_releases(ohne=(), extra=None, aendern=None):
    """Vier ZIPs; ohne: Kennungen weglassen; extra: {rel: [reihen]}; aendern: Funktion (rel, reihen) -> reihen."""
    h15 = []
    for i, (rid, rel, kennung, takt, bereich, wort) in enumerate(ff.REIHEN):
        if rel != "H15":
            continue
        h15.append(reihe_b(kennung, f"Market yield {wort} Kunstreihe", date(1990, 1, 2), date(2026, 12, 22), 2,
                           4.0, 0.05, i))
    h15.append(reihe_b("RIFSPFF_N.B", "Federal funds effective rate (Lockvogel)", date(1990, 1, 2),
                       date(2026, 12, 22), 2, 4.0, 0.05, 99))
    h10 = []
    for i, (cc, land) in enumerate(LAND.items()):
        kennung = ("RXI$US_N.B." if cc in ("UK", "AL", "NZ") else "RXI_N.B.") + cc
        h10.append(reihe_b(kennung, f"{land} -- SPOT EXCHANGE RATE, BUSINESS DAY", date(1995, 1, 2),
                           date(2026, 12, 18), 4, FX_BASIS[cc], FX_BASIS[cc] * 0.004, 200 + i))
    h10.append(reihe_b("JRXWTFB_N.B", "Nominal Broad Dollar Index", date(2006, 1, 2), date(2026, 12, 18), 4,
                       100.0, 0.3, 300))
    h10.append(reihe_b("RXI_N.B.EU", "EURO AREA -- SPOT EXCHANGE RATE (Lockvogel)", date(1999, 1, 4),
                       date(2026, 12, 18), 4, 1.1, 0.004, 301))
    h41 = [reihe_w("RESPPMA_N.WW", "Assets: Total assets: Total assets (less eliminations from consolidation): "
                   "Wednesday level", date(2002, 12, 18), date(2026, 12, 23), 400),
           reihe_w("RESPPMA_XCH1_N.WW", "Assets: Total assets (less eliminations from consolidation): Change from "
                   "week ago: Wednesday level", date(2002, 12, 18), date(2026, 12, 23), 401),
           reihe_w("RESPPA_N.WW", "Assets: Total assets: Week average", date(2002, 12, 18), date(2026, 12, 23), 402)]
    cp = [reihe_b("RIFSPPFAAD90_N.B", "90-day AA financial commercial paper interest rate", date(1997, 1, 2),
                  date(2026, 12, 22), 2, 3.0, 0.03, 500),
          reihe_b("FIN.1_4.AA.AMT", "Volume AA financial 1-4 days (Lockvogel)", date(2001, 1, 2),
                  date(2026, 12, 22), 1, 5000, 50, 501)]
    alle = {"H15": h15, "H10": h10, "H41": h41, "CP": cp}
    for rel in alle:
        alle[rel] = [r for r in alle[rel] if r["kennung"] not in ohne] + list((extra or {}).get(rel, []))
        if aendern:
            alle[rel] = aendern(rel, alle[rel])
    return alle


# Leitzinsziel: Änderungen (Datum, Basispunkte) ab 8.00% im Juli 1990; 16.12.2008 Wechsel zum Band 0-0.25
AENDERUNGEN = [(date(1990, 7, 13), None, "8.00")]
_lvl = Decimal("8.00")
for _d, _bp in [(date(1990, 10, 29), -25), (date(1990, 11, 13), -25), (date(1990, 12, 7), -25),
                (date(1990, 12, 18), -25), (date(1991, 1, 9), -25), (date(1991, 2, 1), -50), (date(1991, 3, 8), -25),
                (date(1991, 4, 30), -25), (date(1991, 8, 6), -25), (date(1991, 9, 13), -25), (date(1991, 10, 31), -25),
                (date(1991, 11, 6), -25), (date(1991, 12, 6), -25), (date(1991, 12, 20), -50), (date(1992, 4, 9), -25),
                (date(1992, 7, 2), -50), (date(1992, 9, 4), -25), (date(1994, 2, 4), 25), (date(1994, 3, 22), 25),
                (date(1994, 4, 18), 25), (date(1994, 5, 17), 50), (date(1994, 8, 16), 50), (date(1994, 11, 15), 75),
                (date(1995, 2, 1), 50), (date(1995, 7, 6), -25), (date(1995, 12, 19), -25), (date(1996, 1, 31), -25),
                (date(1997, 3, 25), 25), (date(1998, 9, 29), -25), (date(1998, 10, 15), -25), (date(1998, 11, 17), -25),
                (date(1999, 6, 30), 25), (date(1999, 8, 24), 25), (date(1999, 11, 16), 25), (date(2000, 2, 2), 25),
                (date(2000, 3, 21), 25), (date(2000, 5, 16), 50), (date(2001, 1, 3), -50), (date(2001, 1, 31), -50),
                (date(2001, 3, 20), -50), (date(2001, 4, 18), -50), (date(2001, 5, 15), -50), (date(2001, 6, 27), -25),
                (date(2001, 8, 21), -25), (date(2001, 9, 17), -50), (date(2001, 10, 2), -50), (date(2001, 11, 6), -50),
                (date(2001, 12, 11), -25), (date(2002, 11, 6), -50), (date(2003, 6, 25), -25), (date(2004, 6, 30), 25),
                (date(2004, 8, 10), 25), (date(2004, 9, 21), 25), (date(2004, 11, 10), 25), (date(2004, 12, 14), 25),
                (date(2005, 2, 2), 25), (date(2005, 3, 22), 25), (date(2005, 5, 3), 25), (date(2005, 6, 30), 25),
                (date(2005, 8, 9), 25), (date(2005, 9, 20), 25), (date(2005, 11, 1), 25), (date(2005, 12, 13), 25),
                (date(2006, 1, 31), 25), (date(2006, 3, 28), 25), (date(2006, 5, 10), 25), (date(2006, 6, 29), 25),
                (date(2007, 9, 18), -50), (date(2007, 10, 31), -25), (date(2007, 12, 11), -25),
                (date(2008, 1, 22), -75), (date(2008, 1, 30), -50), (date(2008, 3, 18), -75), (date(2008, 4, 30), -25),
                (date(2008, 10, 8), -50), (date(2008, 10, 29), -50)]:
    _lvl += Decimal(_bp) / 100
    AENDERUNGEN.append((_d, _bp, f"{_lvl:.2f}"))
AENDERUNGEN.append((date(2008, 12, 16), "75-100", "0-0.25"))
_u, _o = Decimal("0"), Decimal("0.25")
for _d, _bp in [(date(2015, 12, 17), 25), (date(2016, 12, 15), 25), (date(2017, 3, 16), 25), (date(2017, 6, 15), 25),
                (date(2017, 12, 14), 25), (date(2018, 3, 22), 25), (date(2018, 6, 14), 25), (date(2018, 9, 27), 25),
                (date(2018, 12, 20), 25), (date(2019, 8, 1), -25), (date(2019, 9, 19), -25), (date(2019, 10, 31), -25),
                (date(2020, 3, 4), -50), (date(2020, 3, 16), -100), (date(2022, 3, 17), 25), (date(2022, 5, 5), 50),
                (date(2022, 6, 16), 75), (date(2022, 7, 28), 75), (date(2022, 9, 22), 75), (date(2022, 11, 3), 75),
                (date(2022, 12, 15), 50), (date(2023, 2, 2), 25), (date(2023, 3, 23), 25), (date(2023, 5, 4), 25),
                (date(2023, 7, 27), 25), (date(2024, 9, 19), -50), (date(2024, 11, 8), -25), (date(2024, 12, 19), -25),
                (date(2025, 9, 18), -25), (date(2025, 10, 30), -25), (date(2025, 12, 11), -25), (date(2026, 9, 17), 25),
                (date(2026, 12, 10), 25)]:
    _u, _o = _u + Decimal(_bp) / 100, _o + Decimal(_bp) / 100
    AENDERUNGEN.append((_d, _bp, f"{_u:.2f}-{_o:.2f}".replace("0.00-", "0-")))
_k = dict((a[0], a[2]) for a in AENDERUNGEN)
assert _k[date(2008, 10, 29)] == "1.00" and _k[date(2020, 3, 4)] == "1.00-1.25" and _k[date(2020, 3, 16)] == "0-0.25" \
    and _k[date(2026, 12, 10)] == "4.00-4.25" and min(Decimal(a[2].split("-")[0]) for a in AENDERUNGEN) >= 0, "Kunstpfad"


def zelle_bp(bp, jahr, senkung):
    if bp is None:
        return "...", "..."
    if isinstance(bp, str):
        return "...", bp
    if jahr <= 2008:
        return (str(bp), "...") if bp > 0 else ("...", str(-bp))
    return (str(bp), "0") if bp > 0 else ("0", str(-bp))


def fomc_html(jahre, verfaelschen=None):
    teile = ["<html><head><title>Open Market Operations</title></head><body><h3>Policy Tools</h3>"]
    for jahr in sorted(jahre, reverse=True):
        zeilen = sorted([a for a in AENDERUNGEN if a[0].year == jahr], key=lambda a: a[0], reverse=True)
        if not zeilen:
            continue
        teile.append(f'<h4><a id="{jahr}"></a>{jahr}</h4><div class="data-table"><table class="pubtables">'
                     "<thead><tr><th>Date</th><th>Increase</th><th>Decrease</th><th>Level (%)</th></tr></thead><tbody>")
        for d, bp, niveau in zeilen:
            plus, minus = zelle_bp(bp, jahr, None)
            if verfaelschen and d == verfaelschen[0]:
                niveau = verfaelschen[1]
            tag = f"{d.strftime('%B')} {d.day}"
            if d == date(2020, 3, 4):
                tag += '<a href="#fn2">*</a>'
            teile.append(f"<tr><td>{tag}</td><td>{plus}</td><td>{minus}</td><td>{niveau}</td></tr>")
        teile.append('</tbody></table></div><p><a href="#calendars">Back to year navigation</a></p>')
    teile.append("<p>* On July 10, 2024, this date was corrected from March 3, 2020, to March 4, 2020.</p></body></html>")
    return "".join(teile).encode("utf-8")


def treasury_tage(start_jahr, ende):
    return [d for d in werktage(date(start_jahr, 1, 2), ende) if not feiertag(d)]


def kurven():
    rnd = random.Random(7)
    nominal, real, n2, n5, n10, r5, r10 = {}, {}, 5.0, 5.5, 6.0, 2.0, 2.2
    for d in treasury_tage(1990, date(2026, 12, 24)):
        n2 = max(0.05, n2 + rnd.uniform(-0.04, 0.04))
        n5 = max(0.1, n5 + rnd.uniform(-0.04, 0.04))
        n10 = max(0.3, n10 + rnd.uniform(-0.04, 0.04))
        nominal[d.isoformat()] = {"BC_1MONTH": "1.23", "BC_2YEAR": f"{n2:.2f}", "BC_5YEAR": f"{n5:.2f}",
                                  "BC_10YEAR": f"{n10:.2f}", "BC_30YEAR": "4.56"}
        if d.year >= 2003:
            r5 = r5 + rnd.uniform(-0.03, 0.03)
            r10 = r10 + rnd.uniform(-0.03, 0.03)
            real[d.isoformat()] = {"TC_5YEAR": f"{r5:.2f}", "TC_7YEAR": "1.11", "TC_10YEAR": f"{r10:.2f}"}
    nominal["2011-06-15"].pop("BC_2YEAR")   # Nullwert: Element fehlt (Treasury lässt leere Elemente weg)
    return nominal, real


def treasury_xml(eintraege):
    k = ['<?xml version="1.0" encoding="utf-8" standalone="yes"?><feed xml:base="https://home.treasury.gov/" '
         'xmlns="http://www.w3.org/2005/Atom" xmlns:d="http://schemas.microsoft.com/ado/2007/08/dataservices" '
         'xmlns:m="http://schemas.microsoft.com/ado/2007/08/dataservices/metadata">'
         '<title type="text">DailyTreasuryYieldCurveRateData</title>']
    for d, w in eintraege:
        p = f'<d:NEW_DATE m:type="Edm.DateTime">{d}T00:00:00</d:NEW_DATE>'
        p += "".join(f'<d:{f} m:type="Edm.Double">{v}</d:{f}>' for f, v in w.items())
        k.append(f'<entry><id>x</id><title type="text"></title><content type="application/xml"><m:properties>{p}'
                 "</m:properties></content></entry>")
    k.append("</feed>")
    return "".join(k).encode("utf-8")


class Netz:
    """Stellvertreter für den Abruf: nur bekannte Adressen, sonst 404; ETag-Vergleich für den bedingten Abruf."""

    def __init__(self, antworten):
        self.antworten, self.aufrufe = antworten, []

    def __call__(self, url, kopf=None):
        self.aufrufe.append((url, dict(kopf or {})))
        a = self.antworten.get(url)
        if a is None:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        if isinstance(a, Exception):
            raise a
        status, inhalt, h = a
        if kopf and h.get("etag") and kopf.get("If-None-Match") == h["etag"]:
            return 304, b"", h
        return status, inhalt, h


def antworten(releases=None, fomc_seiten=None, nominal=None, real=None, seiten_teilen=()):
    releases = releases or kunst_releases()
    a = {}
    for rel, reihen in releases.items():
        inhalt = sdmx_zip(rel, reihen)
        a[ff.RELEASES[rel]] = (200, inhalt, {"etag": '"' + hashlib.sha256(inhalt).hexdigest()[:12] + '"',
                                             "last-modified": "Tue, 22 Dec 2026 21:15:00 GMT"})
    seiten = fomc_seiten or (fomc_html(range(2003, 2027)), fomc_html(range(1990, 2003)))
    for url, inhalt in zip(ff.FOMC_SEITEN, seiten):
        a[url] = (200, inhalt, {})
    if nominal is None:
        nominal, real = kurven()
    for art, werte in (("nominal", nominal), ("real", real)):
        data, start, _ = ff.TREASURY_KURVEN[art]
        for jahr in range(start, HEUTE.year + 1):
            e = sorted((d, w) for d, w in werte.items() if d.startswith(str(jahr)))
            stuecke = [e[: len(e) // 2], e[len(e) // 2:]] if (art, jahr) in seiten_teilen else [e]
            for s, st in enumerate(stuecke + [[]]):
                a[ff.TREASURY.format(data=data, jahr=jahr, seite=s)] = (200, treasury_xml(st), {})
    return a


def lauf(tmp, netz, heute=HEUTE):
    ff.HOLER = netz
    out, fred = os.path.join(tmp, "data", "fed"), os.path.join(tmp, "data", "fred")
    ff.main(out=out, fred_dir=fred, heute=heute)
    with open(os.path.join(out, "manifest_fed.json"), encoding="utf-8") as f:
        return json.load(f), out


def lies(pfad):
    with open(pfad, encoding="utf-8", newline="") as f:
        return list(csv.reader(f))


def fred_kopie(tmp, out, rid, aendern=None, vorne=(), extra=None):
    zeilen = lies(os.path.join(out, f"{rid}.csv"))
    kopf, rumpf = zeilen[0], [list(z) for z in zeilen[1:]]
    rumpf = [list(v) for v in vorne] + rumpf
    if aendern:
        aendern(rumpf)
    if extra:
        rumpf = [[d, extra[d]] if d in extra else [d, v] for d, v in rumpf]
    os.makedirs(os.path.join(tmp, "data", "fred"), exist_ok=True)
    with open(os.path.join(tmp, "data", "fred", f"{rid}.csv"), "w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows([kopf] + rumpf)


def sha_ordner(pfad):
    m = hashlib.sha256()
    for w, _, dateien in sorted(os.walk(pfad)):
        for d in sorted(dateien):
            m.update(d.encode())
            m.update(open(os.path.join(w, d), "rb").read())
    return m.hexdigest()


# ---------------------------------------------------------------- 1 Normalfall

basis_tmp = tempfile.mkdtemp(prefix="fed36_")
netz = Netz(antworten())
man, out = lauf(basis_tmp, netz)
R = man["reihen"]
alle_ids = [r[0] for r in ff.REIHEN] + ["DFEDTAR", "DFEDTARU", "T10Y2Y", "T10YIE", "T5YIFR"]
ok(len(alle_ids) == 40 and len(set(alle_ids)) == 40, "40 Reihen: 37 Fed Board (35 aus XML, 2 Leitzinsziel) und 3 Treasury")
ok(sum(1 for r in ff.REIHEN if r[1] == "H15") == 14 and sum(1 for r in ff.REIHEN if r[1] == "H10") == 19,
   "H.15 mit 14 und H.10 mit 19 Reihen (18 Kurse und der breite Dollarindex)")
ok(set(R) == {f"fed:{i}" for i in alle_ids} | {"fed:FOMC_ZIELE"}, "Manifest: 40 Reihen und die Änderungstabelle")
ok(all("fehler" not in v for v in R.values()), "Normalfall ohne Fehler")
ok(all(lies(os.path.join(out, f"{i}.csv"))[0] == ["observation_date", i] for i in alle_ids),
   "Kopf je Datei wie bei FRED: observation_date,<ID>")
d10 = lies(os.path.join(out, "DGS10.csv"))[1:]
ok(all(date.fromisoformat(z[0]).weekday() < 5 for z in d10) and len(d10) == len(werktage(date(1990, 1, 2), date(2026, 12, 22))),
   "Takt Geschäftstage: alle Werktage von der ersten bis zur letzten Beobachtung")
ok(dict(d10)["2020-12-25"] == "" and dict(d10)["2026-07-03"] != "", "Tag ohne Wert (ND) bleibt leer, sonst Wert")
quelle = {o[0]: o[2] for o in kunst_releases()["H15"][8]["obs"]}
ok(all(v == quelle[d] for d, v in d10 if v), "Werte unverändert übernommen (Text der Fed, keine Umformatierung)")
ok(R["fed:DGS10"]["kennung"] == "RIFLGFCY10_N.B" and R["fed:DGS10"]["ohne_wert"] > 0, "Kennung und Leerstellen im Manifest")
ok(R["fed:WALCL"]["kennung"] == "RESPPMA_N.WW" and R["fed:WALCL"].get("kennung_ueber_beschreibung"),
   "WALCL über die Beschreibung gefunden (Wochenmittel und Veränderung ausgeschlossen)")
w = lies(os.path.join(out, "WALCL.csv"))[1:]
ok(all(date.fromisoformat(z[0]).weekday() == 2 for z in w), "WALCL: nur Mittwochsstände, keine Lückenzeilen")
ok(R["fed:DTWEXBGS"]["kennung"] == "JRXWTFB_N.B" and R["fed:DEXUSUK"]["kennung"] == "RXI$US_N.B.UK",
   "Kennungen mit Sonderzeichen ($) gelesen")
kat = json.load(open(os.path.join(out, "katalog", "H10.json"), encoding="utf-8"))
ok(len(kat["reihen"]) == 20 and any(k["kennung"] == "RXI_N.B.EU" for k in kat["reihen"]),
   "Katalog je Release: alle Reihen der Datei, auch nicht verwendete")
ok(man["quellen"]["H15"]["xml_datei"] == "H15_data.xml", "Datendatei im ZIP: *_data.xml, nicht die Strukturdatei")

# Leitzinsziel
tar = lies(os.path.join(out, "DFEDTAR.csv"))[1:]
taru = lies(os.path.join(out, "DFEDTARU.csv"))[1:]
ok(tar[0] == ["1990-07-13", "8.00"] and tar[-1] == ["2008-12-15", "1.00"], "DFEDTAR: 13.7.1990 bis 15.12.2008, zuletzt 1.00")
ok(taru[0] == ["2008-12-16", "0.25"] and taru[-1] == [HEUTE.isoformat(), "4.25"], "DFEDTARU: ab 16.12.2008 bis zum Abruftag")
ok(len(taru) == (HEUTE - date(2008, 12, 16)).days + 1, "Stufenreihe an allen Kalendertagen (wie FRED)")
ok(dict(taru)["2020-03-04"] == "1.25" and dict(taru)["2020-03-03"] == "1.75", "Fussnotenzeichen im Datum (March 4*) gelesen")
ok(dict(tar)["2001-09-16"] == "3.50" and dict(tar)["2001-09-17"] == "3.00", "Stufe wechselt am Datum der Tabelle")
fz = lies(os.path.join(out, "FOMC_ZIELE.csv"))
ok(fz[0] == ["observation_date", "erhoehung_bp", "senkung_bp", "untere", "obere"] and
   ["2008-12-16", "0", "75-100", "0", "0.25"] in fz, "Änderungstabelle mit Spanne «75-100» und Band 0-0.25")

# Treasury und gerechnete Reihen
nom, rea = kurven()
t2 = dict(lies(os.path.join(out, "T10Y2Y.csv"))[1:])
ok(all(t2[d] == f"{Decimal(w['BC_10YEAR']) - Decimal(w['BC_2YEAR']):.2f}".replace("-0.00", "0.00")
       for d, w in nom.items() if "BC_2YEAR" in w), "T10Y2Y = BC_10YEAR - BC_2YEAR, exakt (Dezimalrechnung)")
ok(t2["2011-06-15"] == "", "fehlendes Element (Nullwert) ergibt Leerstelle, keine Schätzung")
ok(min(t2) == "1990-01-02" and t2["2025-12-25"] == "" and max(t2) == "2026-12-24", "T10Y2Y ab 1990 (Beginn der Treasury-Kurve), Feiertag leer")
tie = dict(lies(os.path.join(out, "T10YIE.csv"))[1:])
ok(min(tie) == "2003-01-02" and all(tie[d] == f"{Decimal(nom[d]['BC_10YEAR']) - Decimal(r['TC_10YEAR']):.2f}".replace("-0.00", "0.00")
                                     for d, r in rea.items()), "T10YIE = BC_10YEAR - TC_10YEAR ab 2003")


def fwd_float(n10, r10, n5, r5):   # unabhängige Nachrechnung mit Gleitkomma, Formel aus der FRED-Beschreibung
    v = (((((1 + ((n10 - r10) / 100)) ** 10) / ((1 + ((n5 - r5) / 100)) ** 5)) ** 0.2) - 1) * 100
    return Decimal(repr(v)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


t5 = dict(lies(os.path.join(out, "T5YIFR.csv"))[1:])
gleich = sum(1 for d, r in rea.items() if Decimal(t5[d]) == fwd_float(float(nom[d]["BC_10YEAR"]), float(r["TC_10YEAR"]),
                                                                       float(nom[d]["BC_5YEAR"]), float(r["TC_5YEAR"])))
ok(gleich >= 0.995 * len(rea), f"T5YIFR gegen unabhängige Gleitkomma-Nachrechnung: {gleich} von {len(rea)} gleich")
ok(all(abs(Decimal(t5[d]) - fwd_float(float(nom[d]["BC_10YEAR"]), float(r["TC_10YEAR"]), float(nom[d]["BC_5YEAR"]),
                                      float(r["TC_5YEAR"]))) <= Decimal("0.01") for d, r in rea.items()),
   "T5YIFR: Abweichung höchstens 0.01 (nur Rundung an der Grenze)")
ok(os.path.exists(os.path.join(out, "treasury_nominal.csv")) and lies(os.path.join(out, "treasury_real.csv"))[0] ==
   ["observation_date", "TC_5YEAR", "TC_10YEAR"], "Rohwerte der benötigten Laufzeiten abgelegt")
hosts = {re.match(r"https://([^/]+)/", u).group(1) for u, _ in netz.aufrufe}
ok(hosts == {"www.federalreserve.gov", "home.treasury.gov"}, f"nur Fed und Treasury angefragt ({sorted(hosts)})")
ok(not any("datadownload" in u.lower() or "fred.stlouisfed" in u for u, _ in netz.aufrufe),
   "kein Download-Programm (Output.aspx) und kein FRED-Abruf")
ok(man["uebergang_fred"]["geprueft"] == 0, "ohne FRED-Dateien keine Übergangsprüfung")

# ---------------------------------------------------------------- 2 Übergangsprüfung und bedingter Abruf

fred_kopie(basis_tmp, out, "DGS10", extra={"2020-12-25": "0.94"})
fred_kopie(basis_tmp, out, "DEXSZUS", aendern=lambda r: r[100].__setitem__(1, "9.9999"))
fred_kopie(basis_tmp, out, "WALCL")
fred_kopie(basis_tmp, out, "T10Y2Y", vorne=[["1985-01-02", "0.50"]])
fred_vorher = sha_ordner(os.path.join(basis_tmp, "data", "fred"))
dateien_vorher = {n: open(os.path.join(out, n), "rb").read() for n in os.listdir(out) if n.endswith(".csv") and n.startswith("DGS")}
netz2 = Netz(antworten())
man2, out = lauf(basis_tmp, netz2)
R2 = man2["reihen"]
ok(man2["uebergang_fred"]["geprueft"] == 4 and set(man2["uebergang_fred"]["reihen"]) == {"DGS10", "DEXSZUS", "WALCL", "T10Y2Y"},
   "Übergangsprüfung für die Reihen mit FRED-Datei")
u = R2["fed:WALCL"]["uebergang_fred"]
ok(u["abweichend"] == 0 and u["nur_fed"] == 0 and u["nur_fred"] == 0 and u["gleich"] == len(w), "gleiche Reihe: keine Abweichung")
u = R2["fed:DEXSZUS"]["uebergang_fred"]
ok(u["abweichend"] == 1 and u["beispiele"][0][2] == "9.9999" and u["groesste_abweichung"] > 8, "geänderter Wert erkannt")
u = R2["fed:DGS10"]["uebergang_fred"]
ok(u["nur_fred"] == 1 and u["beispiele_nur_fred"] == ["2020-12-25"], "Wert nur bei FRED (Fed leer) erkannt")
u = R2["fed:T10Y2Y"]["uebergang_fred"]
ok(u["erste_fred"] == "1985-01-02" and u["vergleich_von"] == "1990-01-02" and u["abweichend"] == 0 and u["nur_fred"] == 0,
   "frühere FRED-Historie zählt nicht als Abweichung; Vergleich ab gemeinsamem Beginn")
ok(man2["uebergang_fred"]["ohne_abweichung"] == 2, "Zusammenfassung: 2 von 4 ohne Abweichung")
ok(sha_ordner(os.path.join(basis_tmp, "data", "fred")) == fred_vorher, "FRED-Dateien unverändert (nur gelesen)")
bed = [k for u, k in netz2.aufrufe if u in ff.RELEASES.values()]
ok(len(bed) == 4 and all("If-None-Match" in k and "If-Modified-Since" in k for k in bed),
   "zweiter Lauf fragt bedingt an (ETag, Last-Modified)")
ok(all(man2["quellen"][r]["status"] == 304 and man2["quellen"][r].get("unveraendert") for r in ff.RELEASES),
   "304: Quelle unverändert")
ok(all(R2[f"fed:{r[0]}"].get("quelle_unveraendert") and "fehler" not in R2[f"fed:{r[0]}"] for r in ff.REIHEN),
   "304: Einträge übernommen, ohne Fehler")
ok(all(open(os.path.join(out, n), "rb").read() == b for n, b in dateien_vorher.items()), "304: Dateien unverändert")

# ---------------------------------------------------------------- 3 Fehlerfälle: alte Datei bleibt


def fehlerlauf(name, **kw):
    tmp = tempfile.mkdtemp(prefix="fed36f_")
    shutil.copytree(os.path.join(basis_tmp, "data"), os.path.join(tmp, "data"))
    os.remove(os.path.join(tmp, "data", "fed", "manifest_fed.json"))   # kein bedingter Abruf
    vorher = {n: open(os.path.join(tmp, "data", "fed", n), "rb").read()
              for n in os.listdir(os.path.join(tmp, "data", "fed")) if n.endswith(".csv")}
    n = Netz(antworten(**kw))
    m, o = lauf(tmp, n)
    return m, o, vorher, n


def bleibt(o, vorher, rid):
    return open(os.path.join(o, f"{rid}.csv"), "rb").read() == vorher[f"{rid}.csv"]


m, o, v, _ = fehlerlauf("ohne DGS7", releases=kunst_releases(ohne=("RIFLGFCY07_N.B",)))
ok("fehler" in m["reihen"]["fed:DGS7"] and "nicht in H15_data.xml" in m["reihen"]["fed:DGS7"]["fehler"] and
   bleibt(o, v, "DGS7"), "fehlende Kennung: Fehler, bisherige Datei bleibt")
ok(all("fehler" not in m["reihen"][f"fed:{r[0]}"] for r in ff.REIHEN if r[0] != "DGS7"), "übrige Reihen unberührt")


def jpy_klein(rel, reihen):
    for r in reihen:
        if r["kennung"] == "RXI_N.B.JA":
            r["obs"][-1] = (r["obs"][-1][0], "A", "0.5")
    return reihen


m, o, v, _ = fehlerlauf("Prüfbereich", releases=kunst_releases(aendern=jpy_klein))
ok("Prüfbereich" in m["reihen"]["fed:DEXJPUS"].get("fehler", "") and bleibt(o, v, "DEXJPUS"),
   "Wert ausserhalb des Prüfbereichs: Fehler, bisherige Datei bleibt")


def dgs20_kurz(rel, reihen):
    for r in reihen:
        if r["kennung"] == "RIFLGFCY20_N.B":
            r["obs"] = [x for x in r["obs"] if x[0] >= "2000-01-01"]
    return reihen


m, o, v, _ = fehlerlauf("verkürzt", releases=kunst_releases(aendern=dgs20_kurz))
ok(m["reihen"]["fed:DGS20"].get("fehler", "").startswith("verkuerzt") and bleibt(o, v, "DGS20"),
   "Kürzungsschutz wie fetch.py: deutlich kürzere Reihe ersetzt die bisherige nicht")

a = antworten()
a[ff.RELEASES["H10"]] = (200, b"<!DOCTYPE html><html><body>Access Denied</body></html>", {})
tmp = tempfile.mkdtemp(prefix="fed36f_")
shutil.copytree(os.path.join(basis_tmp, "data"), os.path.join(tmp, "data"))
os.remove(os.path.join(tmp, "data", "fed", "manifest_fed.json"))
m, o = lauf(tmp, Netz(a))
h10 = [r[0] for r in ff.REIHEN if r[1] == "H10"]
ok(all("HTML statt ZIP" in m["reihen"][f"fed:{i}"].get("fehler", "") for i in h10) and
   all("fehler" not in m["reihen"][f"fed:{i}"] for i in ("DGS10", "WALCL", "T10Y2Y", "DFEDTARU")),
   "HTML statt ZIP: alle 19 H.10-Reihen mit Fehler, andere Quellen laufen")

a = antworten()
a[ff.RELEASES["H41"]] = urllib.error.HTTPError(ff.RELEASES["H41"], 403, "Forbidden", {}, None)
n403 = Netz(a)
tmp = tempfile.mkdtemp(prefix="fed36f_")
m, o = lauf(tmp, n403)
ok("403" in m["reihen"]["fed:WALCL"].get("fehler", "") and m["reihen"]["fed:WALCL"]["datei"] is None and
   sum(1 for u, _ in n403.aufrufe if u == ff.RELEASES["H41"]) == 1, "403: vermerkt, nicht umgangen, ein einziger Versuch")
zaehler = {"n": 0}


def echt_403(*_a, **_k):
    zaehler["n"] += 1
    raise urllib.error.HTTPError("x", 403, "Forbidden", {}, None)


alt_urlopen = ff.urllib.request.urlopen
ff.urllib.request.urlopen = echt_403
try:
    ff.hole("https://www.federalreserve.gov/x.zip", pause=0)
    ok(False, "403 muss als Fehler enden")
except urllib.error.HTTPError as e:
    ok(e.code == 403 and zaehler["n"] == 1, "hole(): 403 wird nicht wiederholt")
finally:
    ff.urllib.request.urlopen = alt_urlopen


def walcl_doppelt(rel, reihen):
    if rel == "H41":
        r = dict(reihen[0])
        r["kennung"] = "RESPPMA_X_N.WW"
        reihen.append(r)
    return reihen


m, o, v, _ = fehlerlauf("WALCL doppelt", releases=kunst_releases(aendern=walcl_doppelt))
ok("passt auf 2 Reihen" in m["reihen"]["fed:WALCL"].get("fehler", "") and bleibt(o, v, "WALCL"),
   "Beschreibung mehrdeutig: Fehler mit Kandidaten, kein Raten")


def kennung_doppelt(rel, reihen):
    if rel == "CP":
        reihen.append(dict(reihen[0]))
    return reihen


m, o, v, _ = fehlerlauf("Kennung doppelt", releases=kunst_releases(aendern=kennung_doppelt))
ok("mehrfach" in m["reihen"]["fed:DCPF3M"].get("fehler", "") and bleibt(o, v, "DCPF3M"), "Kennung doppelt: Fehler")


def wochenende(rel, reihen):
    for r in reihen:
        if r["kennung"] == "RIFLGFCY05_N.B":
            r["obs"].append(("2026-12-26", "A", "4.00"))
    return reihen


m, o, v, _ = fehlerlauf("Wochenende", releases=kunst_releases(aendern=wochenende))
ok("Wochenende" in m["reihen"]["fed:DGS5"].get("fehler", "") and bleibt(o, v, "DGS5"), "Wert am Wochenende: Fehler")


def nur_nd(rel, reihen):
    for r in reihen:
        if r["kennung"] == "RIFSPBLP_N.B":
            r["obs"] = [(d, "ND", "-9999") for d, _, _ in r["obs"]]
    return reihen


m, o, v, _ = fehlerlauf("nur ND", releases=kunst_releases(aendern=nur_nd))
ok(m["reihen"]["fed:DPRIME"].get("fehler") == "keine Werte" and bleibt(o, v, "DPRIME"), "nur ND: keine Werte, Fehler")

seiten = (fomc_html(range(2003, 2027), verfaelschen=(date(2016, 12, 15), "0.50-0.85")), fomc_html(range(1990, 2003)))
m, o, v, _ = fehlerlauf("FOMC falsch", fomc_seiten=seiten)
ok(all("Niveau passt nicht" in m["reihen"][f"fed:{i}"].get("fehler", "") for i in ("FOMC_ZIELE", "DFEDTAR", "DFEDTARU"))
   and bleibt(o, v, "DFEDTARU") and bleibt(o, v, "FOMC_ZIELE"), "Leitzinstabelle unstimmig: Fehler, Dateien bleiben")
seiten = (fomc_html(range(2003, 2027)), b"<html><body><p>Seite umgebaut</p></body></html>")
m, o, v, _ = fehlerlauf("FOMC Archiv fehlt", fomc_seiten=seiten)
ok("Seite 2 (openmarket_archive.htm): nur 0 Änderungen" in m["reihen"]["fed:DFEDTAR"].get("fehler", "") and bleibt(o, v, "DFEDTAR"),
   "Archivseite ohne Tabelle: zu wenige Änderungen, Fehler")

nom, rea = kurven()
nom_luecke = {d: w for d, w in nom.items() if not (d.startswith("1995") and d > "1995-05-31")}
m, o, v, _ = fehlerlauf("Treasury unvollständig", nominal=nom_luecke, real=rea)
ok(all("unvollständig" in m["reihen"][f"fed:{i}"].get("fehler", "") for i in ("T10Y2Y", "T10YIE", "T5YIFR")) and
   bleibt(o, v, "T10Y2Y") and "fehler" not in m["reihen"]["fed:DGS10"], "Treasury-Jahr unvollständig: Fehler, Fed-Reihen unberührt")
nom_alt = {d: w for d, w in nom.items() if d < "2026-12-01"}
rea_alt = {d: w for d, w in rea.items() if d < "2026-12-01"}
m, o, v, _ = fehlerlauf("Treasury veraltet", nominal=nom_alt, real=rea_alt)
ok("älter als" in m["reihen"]["fed:T10YIE"].get("fehler", "") and bleibt(o, v, "T10YIE"), "Treasury veraltet: Fehler")
nom_we = dict(nom)
nom_we["2016-07-09"] = dict(nom["2016-07-08"])
m, o, v, _ = fehlerlauf("Treasury Wochenende", nominal=nom_we, real=rea)
ok("Wochenende" in m["reihen"]["fed:T10Y2Y"].get("fehler", "") and bleibt(o, v, "T10Y2Y"), "Treasury-Wert am Wochenende: Fehler")
m, o, v, n = fehlerlauf("Treasury Seiten", nominal=nom, real=rea, seiten_teilen=(("nominal", 2024), ("real", 2025)))
t2b = dict(lies(os.path.join(o, "T10Y2Y.csv"))[1:])
ok("fehler" not in m["reihen"]["fed:T10Y2Y"] and t2b == t2 and
   any("2024&page=2" in u for u, _ in n.aufrufe), "Treasury über zwei Seiten verteilt: vollständig gelesen")
a = antworten()
data = ff.TREASURY_KURVEN["real"][0]
a[ff.TREASURY.format(data=data, jahr=2010, seite=1)] = a[ff.TREASURY.format(data=data, jahr=2010, seite=0)]
tmp = tempfile.mkdtemp(prefix="fed36f_")
m, o = lauf(tmp, Netz(a))
ok("fehler" not in m["reihen"]["fed:T5YIFR"], "Server wiederholt die letzte Seite: Abbruch ohne Schleife, Werte vollständig")

# ---------------------------------------------------------------- 4 Manifest und Workflow

roh = open(os.path.join(out, "manifest_fed.json"), encoding="utf-8").read()
ok("NaN" not in roh and list(json.loads(roh)["reihen"]) == sorted(json.loads(roh)["reihen"]), "Manifest: gültiges JSON, sortiert")
wf_pfad = os.path.join(ROOT, ".github", "workflows", "daten.yml")
if os.path.exists(wf_pfad):
    wf = open(wf_pfad, encoding="utf-8").read()
    pfade = re.search(r"paths:\s*\[([^\]]*)\]", wf).group(1)
    ok('"fetch_fed.py"' in pfade, "daten.yml: fetch_fed.py unter push: paths")
    schritte = re.findall(r"^      - name: (.+)$", wf, flags=re.M)
    ok(schritte.index("Fed-Block (Vorschlag 36)") == schritte.index("SEC Insider (Formular 4)") + 1 and
       schritte[-1] == "Einchecken", f"daten.yml: Fed-Block nach SEC, Einchecken zuletzt ({schritte})")
    block = wf.split("- name: Fed-Block (Vorschlag 36)")[1].split("- name:")[0]
    ok("run: python fetch_fed.py" in block and "if: always()" in block and "continue-on-error: true" in block and
       "timeout-minutes: 10" in block, "daten.yml: Schritt läuft immer, darf scheitern, höchstens 10 Minuten")
    summe = sum(int(x) for x in re.findall(r"^        timeout-minutes: (\d+)$", wf, flags=re.M))
    job = int(re.search(r"^    timeout-minutes: (\d+)$", wf, flags=re.M).group(1))
    ok(summe + 10 <= job, f"Summe der Schrittgrenzen {summe} Minuten plus 10 Reserve unter der Jobgrenze {job}")
print(f"alle {N} Tests bestanden")
