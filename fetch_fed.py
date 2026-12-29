#!/usr/bin/env python3
"""Fed-Block (Vorschlag 36): 37 Reihen des Federal Reserve Board und 3 aus den Treasury-Zinskurven gerechnete
Reihen, unter eigenem Namen neben den FRED-Reihen: data/fed/<ID>.csv (Kopf «observation_date,<ID>» wie bei FRED),
Manifest data/fed/manifest_fed.json mit den Schlüsseln «fed:<ID>».

Wege (nur die Herausgeber, keine Dritten):
- H.15, H.10, H.4.1, CP: XML-Datei auf der Release-Seite (.../releases/<rel>/data/FRB_<rel>_xml.zip). Die Fed baut ihr
  Download-Programm ab (Pakete und Output.aspx-Adressen bis 31.3.2027, Seiten bis 1.7.2027); die XML-Dateien der
  Release-Seiten bleiben laut Fed bestehen, werden bei jeder Veröffentlichung überschrieben und enthalten alle Werte.
- Leitzinsziel: Tabelle der Änderungen auf monetarypolicy/openmarket.htm (ab 2003) und openmarket_archive.htm (1990
  bis 2002); daraus die Tagesreihen DFEDTAR (Einzelziel bis 15.12.2008) und DFEDTARU (Obergrenze ab 16.12.2008).
- T10Y2Y, T10YIE, T5YIFR: aus der Par-Zinskurve des US-Treasury, nominal (ab 1990) und real (ab 2003), wie FRED.

Nie schätzen, nie reparieren: was nicht sauber ankommt, steht als Fehler im Manifest, und die bisherige Datei bleibt.
Übergangsprüfung: Liegt eine Reihe auch als FRED-Datei im Spiegel (data/fred/<ID>.csv), vergleicht das Skript beide
Tag für Tag (gleiche Werte? letzter Tag?) und schreibt das Ergebnis ins Manifest. Übrige Dateien unter data/ und der
eingefrorene Stand der Discovery bleiben unberührt; die Suche liest data/fed/ nicht."""
import csv, hashlib, io, json, os, re, sys, time, urllib.error, urllib.request, zipfile
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
from html.parser import HTMLParser

UA = {"User-Agent": "pruefstand-daten/1.0 (GitHub Actions; public research mirror)"}
FED = "https://www.federalreserve.gov"
RELEASES = {   # XML-Datei der Release-Seite; Beleg: www.federalreserve.gov/data/ddp-retirement-frequently-asked-questions.htm
    "H15": FED + "/releases/h15/data/FRB_h15_xml.zip",
    "H10": FED + "/releases/h10/data/FRB_h10_xml.zip",
    "H41": FED + "/releases/h41/data/FRB_h41_xml.zip",
    "CP": FED + "/releases/cp/data/FRB_CP_xml.zip",
}
RELEASE_NAME = {"H15": "Fed Board H.15", "H10": "Fed Board H.10", "H41": "Fed Board H.4.1", "CP": "Fed Board CP"}
FOMC_SEITEN = (FED + "/monetarypolicy/openmarket.htm", FED + "/monetarypolicy/openmarket_archive.htm")
TREASURY = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml"
            "?data={data}&field_tdr_date_value={jahr}&page={seite}")
TREASURY_KURVEN = {"nominal": ("daily_treasury_yield_curve", 1990, ("BC_2YEAR", "BC_5YEAR", "BC_10YEAR")),
                   "real": ("daily_treasury_real_yield_curve", 2003, ("TC_5YEAR", "TC_10YEAR"))}
TREASURY_SEITEN_MAX = 30
BUDGET_S = 8 * 60              # Zeitbudget des Skripts; der Workflow-Schritt bricht nach 10 Minuten ab
FRIST = [None]
TREASURY_TAGE_MIN = 240        # vollständiges Kalenderjahr: rund 250 Handelstage
AKTUELL_MAX_TAGE = 10          # jüngster Treasury-Wert höchstens so viele Kalendertage alt
PAUSE = 0.5

# Reihen des Fed Board: (ID wie bei FRED, Release, Kennung in der XML-Datei oder None, Takt, Prüfbereich, Stichwort).
# Takt B: Geschäftstage, Datei mit allen Werktagen von der ersten bis zur letzten Beobachtung, leer an Tagen ohne
# Wert (wie FRED); W: wöchentlich, nur die Stichtage. Das Stichwort wird nur als Hinweis gegen die Kurzbeschreibung
# der Fed geprüft (fehlt es, steht ein Hinweis im Manifest, kein Fehler).
ZINS = (-5.0, 30.0)
REIHEN = [
    ("DGS1MO", "H15", "RIFLGFCM01_N.B", "B", ZINS, "1-month"),
    ("DGS3MO", "H15", "RIFLGFCM03_N.B", "B", ZINS, "3-month"),
    ("DGS6MO", "H15", "RIFLGFCM06_N.B", "B", ZINS, "6-month"),
    ("DGS1", "H15", "RIFLGFCY01_N.B", "B", ZINS, "1-year"),
    ("DGS2", "H15", "RIFLGFCY02_N.B", "B", ZINS, "2-year"),
    ("DGS3", "H15", "RIFLGFCY03_N.B", "B", ZINS, "3-year"),
    ("DGS5", "H15", "RIFLGFCY05_N.B", "B", ZINS, "5-year"),
    ("DGS7", "H15", "RIFLGFCY07_N.B", "B", ZINS, "7-year"),
    ("DGS10", "H15", "RIFLGFCY10_N.B", "B", ZINS, "10-year"),
    ("DGS20", "H15", "RIFLGFCY20_N.B", "B", ZINS, "20-year"),
    ("DGS30", "H15", "RIFLGFCY30_N.B", "B", ZINS, "30-year"),
    ("DTB3", "H15", "RIFSGFSM03_N.B", "B", ZINS, "bill"),
    ("DPRIME", "H15", "RIFSPBLP_N.B", "B", ZINS, "prime"),
    ("DFII10", "H15", "RIFLGFCY10_XII_N.B", "B", ZINS, "inflation"),
    ("DEXSZUS", "H10", "RXI_N.B.SZ", "B", (0.01, 100.0), "switzerland"),
    ("DEXUSUK", "H10", "RXI$US_N.B.UK", "B", (0.1, 10.0), "united kingdom"),
    ("DEXJPUS", "H10", "RXI_N.B.JA", "B", (1.0, 1000.0), "japan"),
    ("DEXCAUS", "H10", "RXI_N.B.CA", "B", (0.1, 10.0), "canada"),
    ("DEXUSAL", "H10", "RXI$US_N.B.AL", "B", (0.1, 10.0), "australia"),
    ("DEXUSNZ", "H10", "RXI$US_N.B.NZ", "B", (0.1, 10.0), "new zealand"),
    ("DEXSIUS", "H10", "RXI_N.B.SI", "B", (0.1, 10.0), "singapore"),
    ("DEXTHUS", "H10", "RXI_N.B.TH", "B", (1.0, 1000.0), "thailand"),
    ("DEXBZUS", "H10", "RXI_N.B.BZ", "B", (0.01, 100.0), "brazil"),
    ("DEXCHUS", "H10", "RXI_N.B.CH", "B", (0.1, 100.0), "china"),
    ("DEXNOUS", "H10", "RXI_N.B.NO", "B", (0.1, 100.0), "norway"),
    ("DEXMAUS", "H10", "RXI_N.B.MA", "B", (0.1, 100.0), "malaysia"),
    ("DEXINUS", "H10", "RXI_N.B.IN", "B", (1.0, 1000.0), "india"),
    ("DEXKOUS", "H10", "RXI_N.B.KO", "B", (10.0, 10000.0), "korea"),
    ("DEXSFUS", "H10", "RXI_N.B.SF", "B", (0.1, 100.0), "south africa"),
    ("DEXMXUS", "H10", "RXI_N.B.MX", "B", (0.001, 1000.0), "mexico"),
    ("DEXSDUS", "H10", "RXI_N.B.SD", "B", (0.1, 100.0), "sweden"),
    ("DEXTAUS", "H10", "RXI_N.B.TA", "B", (1.0, 1000.0), "taiwan"),
    ("DTWEXBGS", "H10", "JRXWTFB_N.B", "B", (50.0, 250.0), "broad"),
    ("WALCL", "H41", None, "W", (1.0e5, 5.0e7), None),
    ("DCPF3M", "CP", "RIFSPPFAAD90_N.B", "B", ZINS, "financial"),
]
# Reihen ohne bekannte Kennung: Suche über die Kurzbeschreibung; genau eine Reihe muss passen.
MUSTER = {"WALCL": (("total assets", "less eliminations from consolidation", "wednesday level"),
                    ("change", "average"))}
BESCHREIBUNG = {
    "DGS1MO": "Rendite US-Staatsanleihen, konstante Laufzeit 1 Monat (%)", "DGS3MO": "dito 3 Monate (%)",
    "DGS6MO": "dito 6 Monate (%)", "DGS1": "dito 1 Jahr (%)", "DGS2": "dito 2 Jahre (%)", "DGS3": "dito 3 Jahre (%)",
    "DGS5": "dito 5 Jahre (%)", "DGS7": "dito 7 Jahre (%)", "DGS10": "dito 10 Jahre (%)", "DGS20": "dito 20 Jahre (%)",
    "DGS30": "dito 30 Jahre (%)", "DTB3": "Treasury Bill 3 Monate, Sekundärmarkt, Diskontbasis (%)",
    "DPRIME": "Prime Rate der Banken (%)", "DFII10": "Realrendite inflationsgeschützter Staatsanleihen, 10 Jahre (%)",
    "DTWEXBGS": "Breiter nominaler Dollarindex (Jan. 2006 = 100)",
    "WALCL": "Bilanzsumme aller Federal Reserve Banks, Mittwochsstand (Mio. USD)",
    "DCPF3M": "Commercial Paper AA Finanz, 90 Tage (%)",
    "DFEDTAR": "Leitzinsziel (Einzelziel), Tagesreihe bis 15.12.2008 (%)",
    "DFEDTARU": "Leitzinsziel, Obergrenze des Zielbands, Tagesreihe ab 16.12.2008 (%)",
    "T10Y2Y": "10 Jahre minus 2 Jahre, Par-Zinskurve Treasury (Prozentpunkte)",
    "T10YIE": "Breakeven-Inflation 10 Jahre: nominal minus real, Par-Zinskurven Treasury (%)",
    "T5YIFR": "Erwartete Inflation 5 Jahre in 5 Jahren (5y5y), Par-Zinskurven Treasury (%)",
}
WAEHRUNG = {"DEXSZUS": "CHF je USD", "DEXUSUK": "USD je GBP", "DEXJPUS": "JPY je USD", "DEXCAUS": "CAD je USD",
            "DEXUSAL": "USD je AUD", "DEXUSNZ": "USD je NZD", "DEXSIUS": "SGD je USD", "DEXTHUS": "THB je USD",
            "DEXBZUS": "BRL je USD", "DEXCHUS": "CNY je USD", "DEXNOUS": "NOK je USD", "DEXMAUS": "MYR je USD",
            "DEXINUS": "INR je USD", "DEXKOUS": "KRW je USD", "DEXSFUS": "ZAR je USD", "DEXMXUS": "MXN je USD",
            "DEXSDUS": "SEK je USD", "DEXTAUS": "TWD je USD"}
for _k, _w in WAEHRUNG.items():
    BESCHREIBUNG[_k] = f"Wechselkurs Mittag New York, {_w}"

# Schutz gegen still schrumpfende Dateien, gleiche Regel wie fetch.py (gp_2026-11-20_1)
GRENZE = "2020-12-31"
ANTEIL_MIN = 0.95
VERSCHIEBUNG_MAX_TAGE = 31
ISO_DATUM = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class Fehler(Exception):
    """Sauberer Abbruch einer Quelle oder Reihe; der Text steht im Manifest."""


def jetzt_utc():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def hole(url, kopf=None, versuche=3, pause=3, timeout=90):
    """(Status, Inhalt, Kopfzeilen). 304 (unverändert) ist ein Erfolg ohne Inhalt. 403, 404 und 410 werden nicht
    wiederholt (Sperre oder fehlende Datei: nicht umgehen)."""
    letzte = None
    for i in range(versuche):
        try:
            req = urllib.request.Request(url, headers={**UA, **(kopf or {})})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, r.read(), {k.lower(): v for k, v in r.headers.items()}
        except urllib.error.HTTPError as e:
            if e.code == 304:
                return 304, b"", {k.lower(): v for k, v in (e.headers or {}).items()}
            letzte = e
            if e.code in (403, 404, 410):
                break
        except Exception as e:  # noqa
            letzte = e
        if i < versuche - 1:
            time.sleep(pause * (i + 1))
    raise letzte


HOLER = hole   # Tests ersetzen den Abruf durch Kunstdaten


def frist_pruefen(was):
    if FRIST[0] is not None and time.monotonic() > FRIST[0]:
        raise Fehler(f"Zeitbudget von {BUDGET_S // 60} Minuten überschritten vor {was}")


def lokal(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def ist_html(inhalt):
    return b"<html" in inhalt[:2000].lower() or b"<!doctype html" in inhalt[:2000].lower()


# ---------------------------------------------------------------- Fed-XML (SDMX, CompactData)

def xml_aus_zip(inhalt):
    """Die Datendatei im ZIP: bevorzugt *_data.xml, sonst die grösste XML-Datei."""
    if ist_html(inhalt):
        raise Fehler("HTML statt ZIP (Limit oder Sperre der Quelle)")
    try:
        z = zipfile.ZipFile(io.BytesIO(inhalt))
    except zipfile.BadZipFile:
        raise Fehler("keine ZIP-Datei")
    namen = [i for i in z.infolist() if i.filename.lower().endswith(".xml")]
    if not namen:
        raise Fehler(f"keine XML-Datei im ZIP ({[i.filename for i in z.infolist()][:5]})")
    daten = [i for i in namen if i.filename.lower().endswith("_data.xml")]
    wahl = max(daten or namen, key=lambda i: i.file_size)
    return z, wahl.filename


def passt(muster, text):
    rein, raus = muster
    t = text.lower()
    return all(w in t for w in rein) and not any(w in t for w in raus)


def lies_sdmx(strom, gesucht, muster):
    """Liest die Datendatei der Fed Reihe für Reihe (speicherschonend). Rückgabe (reihen, katalog):
    reihen: Kennung -> {"attribute", "beschreibung", "obs": [(TIME_PERIOD, OBS_STATUS, OBS_VALUE)]} für gesuchte
    Kennungen und für Reihen, deren Beschreibung zu einem Muster passt; katalog: alle Reihen mit Kurzangaben."""
    reihen, katalog, akt = {}, [], None

    def gewuenscht(a):
        if a["kennung"] in gesucht:
            return True
        text = " ".join(a["beschreibung"].values())
        return any(passt(m, text) for m in muster.values())

    for ereignis, el in ET.iterparse(strom, events=("start", "end")):
        name = lokal(el.tag)
        if ereignis == "start":
            if name == "Series":
                akt = {"kennung": el.get("SERIES_NAME") or "", "attribute": dict(el.attrib), "beschreibung": {},
                       "n": 0, "erste": None, "letzte": None, "obs": None, "entschieden": False}
            continue
        if akt is None:
            continue
        if name == "Annotation":
            typ = txt = ""
            for kind in el:
                if lokal(kind.tag) == "AnnotationType":
                    typ = (kind.text or "").strip()
                elif lokal(kind.tag) == "AnnotationText":
                    txt = " ".join((kind.text or "").split())
            if typ:
                akt["beschreibung"][typ] = txt
            el.clear()
        elif name == "Obs":
            if not akt["entschieden"]:
                akt["entschieden"] = True
                akt["obs"] = [] if gewuenscht(akt) else None
            tp = el.get("TIME_PERIOD") or ""
            akt["n"] += 1
            akt["erste"] = tp if akt["erste"] is None or tp < akt["erste"] else akt["erste"]
            akt["letzte"] = tp if akt["letzte"] is None or tp > akt["letzte"] else akt["letzte"]
            if akt["obs"] is not None:
                akt["obs"].append((tp, el.get("OBS_STATUS") or "", el.get("OBS_VALUE") or ""))
            el.clear()
        elif name == "Series":
            if not akt["entschieden"] and gewuenscht(akt):
                akt["obs"] = []
            kurz = akt["beschreibung"].get("Short Description") or next(iter(akt["beschreibung"].values()), "")
            katalog.append({"kennung": akt["kennung"], "beschreibung": kurz[:200], "takt": akt["attribute"].get("FREQ"),
                            "einheit": akt["attribute"].get("UNIT"), "einheit_mult": akt["attribute"].get("UNIT_MULT"),
                            "anzahl": akt["n"], "erste": akt["erste"], "letzte": akt["letzte"]})
            if akt["obs"] is not None:
                if akt["kennung"] in reihen:
                    akt["doppelt"] = True
                reihen[akt["kennung"]] = akt
            akt = None
            el.clear()
    katalog.sort(key=lambda k: k["kennung"])
    return reihen, katalog


def werktage(von, bis):
    d, ende, aus = date.fromisoformat(von), date.fromisoformat(bis), []
    while d <= ende:
        if d.weekday() < 5:
            aus.append(d.isoformat())
        d += timedelta(days=1)
    return aus


def zeilen_aus_obs(obs, takt):
    """FRED-gleiche Zeilen [Datum, Wert]: Wert nur bei Status A (Zahl geprüft, Text unverändert), sonst leer."""
    werte, ohne = {}, 0
    for tp, st, v in obs:
        if not ISO_DATUM.match(tp):
            raise Fehler(f"unerwartetes Datum {tp!r}")
        if tp in werte:
            raise Fehler(f"Datum doppelt: {tp}")
        if st == "A":
            try:
                float(v)
            except ValueError:
                raise Fehler(f"kein Zahlwert am {tp}: {v!r}")
            werte[tp] = v.strip()
        else:
            werte[tp] = ""
            ohne += 1
    mit_wert = sorted(d for d, v in werte.items() if v != "")
    if not mit_wert:
        raise Fehler("keine Werte")
    if takt == "B":
        we = [d for d in mit_wert if date.fromisoformat(d).weekday() >= 5]
        if we:
            raise Fehler(f"Wert an einem Wochenende ({we[0]}), Takt Geschäftstage erwartet")
        tage = werktage(mit_wert[0], mit_wert[-1])
    else:
        tage = [d for d in sorted(werte) if mit_wert[0] <= d <= mit_wert[-1]]
    return [[d, werte.get(d, "")] for d in tage], ohne


# ---------------------------------------------------------------- Dateien und Manifest

def bisherige_zeilen(path):
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            rows = list(csv.reader(f))
    except Exception:  # noqa
        return None
    return [r for r in rows[1:] if r and r[0].strip()]


def verkuerzt(alt, neu):
    """Fehlertext, wenn die neue Reihe deutlich kürzer ist als die bisherige (Regel aus fetch.py); sonst None."""
    if not alt:
        return None
    a0, n0 = alt[0][0].strip(), neu[0][0].strip()
    try:
        if date.fromisoformat(n0) > date.fromisoformat(a0) + timedelta(days=VERSCHIEBUNG_MAX_TAGE):
            return f"verkuerzt: beginnt {n0} statt {a0}; bisherige Datei bleibt"
    except ValueError:
        pass
    a_n = sum(1 for r in alt if ISO_DATUM.match(r[0].strip()) and r[0].strip() <= GRENZE and len(r) > 1 and r[1].strip())
    n_n = sum(1 for r in neu if ISO_DATUM.match(r[0].strip()) and r[0].strip() <= GRENZE and len(r) > 1 and r[1].strip())
    if a_n >= 10 and n_n < ANTEIL_MIN * a_n:
        return f"verkuerzt: {n_n} statt {a_n} Werte bis {GRENZE}; bisherige Datei bleibt"
    return None


def schreibe_reihe(out, rid, zeilen, bereich, eintrag):
    """Prüfbereich, Kürzungsschutz, dann schreiben. Gibt den Manifest-Eintrag zurück (mit «fehler» bei Abbruch)."""
    pfad = os.path.join(out, f"{rid}.csv")
    eintrag = {"abruf_utc": jetzt_utc(), **eintrag}
    try:
        if not zeilen:
            raise Fehler("keine Zeilen")
        if bereich:
            for d, v in zeilen:
                if v != "" and not (bereich[0] <= float(v) <= bereich[1]):
                    raise Fehler(f"Wert ausserhalb des Prüfbereichs {bereich[0]:g} bis {bereich[1]:g}: {d} {v}")
        v = verkuerzt(bisherige_zeilen(pfad), zeilen)
        if v:
            raise Fehler(v)
    except Fehler as e:
        eintrag["fehler"] = str(e)
        eintrag["datei"] = pfad if os.path.exists(pfad) else None
        print(f"FEHLER fed:{rid}: {e}", file=sys.stderr)
        return eintrag
    os.makedirs(out, exist_ok=True)
    with open(pfad + ".tmp", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["observation_date", rid])
        w.writerows(zeilen)
    os.replace(pfad + ".tmp", pfad)
    mit = [z for z in zeilen if z[1] != ""]
    eintrag.update({"datei": pfad, "zeilen": len(zeilen), "erste": mit[0][0], "letzte": mit[-1][0],
                    "ohne_wert": len(zeilen) - len(mit)})
    print(f"ok fed:{rid}: {len(zeilen)} Zeilen bis {mit[-1][0]}")
    return eintrag


def fehler_eintrag(out, rid, text, **mehr):
    pfad = os.path.join(out, f"{rid}.csv")
    print(f"FEHLER fed:{rid}: {text}", file=sys.stderr)
    return {"abruf_utc": jetzt_utc(), **mehr, "fehler": text, "datei": pfad if os.path.exists(pfad) else None}


def lade_manifest(out):
    try:
        with open(os.path.join(out, "manifest_fed.json"), encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa
        return {}


# ---------------------------------------------------------------- Releases H.15, H.10, H.4.1, CP

def release(out, rel, alt, quellen, reihen_aus):
    url = RELEASES[rel]
    eigene = [r for r in REIHEN if r[1] == rel]
    alt_q = (alt.get("quellen") or {}).get(rel) or {}
    alt_r = alt.get("reihen") or {}
    bedingt = {}
    sauber = all(f"fed:{r[0]}" in alt_r and "fehler" not in alt_r[f"fed:{r[0]}"]
                 and os.path.exists(os.path.join(out, f"{r[0]}.csv")) for r in eigene)
    if sauber and alt_q.get("last_modified"):
        bedingt["If-Modified-Since"] = alt_q["last_modified"]
    if sauber and alt_q.get("etag"):
        bedingt["If-None-Match"] = alt_q["etag"]
    q = {"url": url, "abruf_utc": jetzt_utc()}
    quellen[rel] = q
    try:
        status, inhalt, kopf = HOLER(url, bedingt)
    except Exception as e:  # noqa
        q["fehler"] = f"Abruf: {e}"[:300]
        for r in eigene:
            reihen_aus[f"fed:{r[0]}"] = fehler_eintrag(out, r[0], f"Abruf {rel}: {e}"[:300], quelle=RELEASE_NAME[rel], url=url)
        return
    q.update({"status": status, "last_modified": kopf.get("last-modified"), "etag": kopf.get("etag")})
    if status == 304:
        q["unveraendert"] = True
        q["sha256"] = alt_q.get("sha256")
        for r in eigene:
            e = dict(alt_r[f"fed:{r[0]}"])
            e["geprueft_utc"] = jetzt_utc()
            e["quelle_unveraendert"] = True
            reihen_aus[f"fed:{r[0]}"] = e
        print(f"{rel}: unverändert (304), {len(eigene)} Reihen bleiben")
        return
    q.update({"bytes": len(inhalt), "sha256": hashlib.sha256(inhalt).hexdigest()[:16]})
    try:
        z, member = xml_aus_zip(inhalt)
        q["xml_datei"] = member
        gesucht = {r[2] for r in eigene if r[2]}
        muster = {r[0]: MUSTER[r[0]] for r in eigene if r[2] is None}
        with z.open(member) as strom:
            gefunden, katalog = lies_sdmx(strom, gesucht, muster)
    except (Fehler, ET.ParseError, zipfile.BadZipFile, OSError) as e:
        q["fehler"] = f"{e}"[:300]
        for r in eigene:
            reihen_aus[f"fed:{r[0]}"] = fehler_eintrag(out, r[0], f"{rel}: {e}"[:300], quelle=RELEASE_NAME[rel], url=url)
        return
    q["reihen_in_datei"] = len(katalog)
    os.makedirs(os.path.join(out, "katalog"), exist_ok=True)
    with open(os.path.join(out, "katalog", f"{rel}.json"), "w", encoding="utf-8") as f:
        json.dump({"release": rel, "url": url, "abruf_utc": q["abruf_utc"], "xml_datei": member, "reihen": katalog},
                  f, ensure_ascii=False, indent=0)
    for rid, _, kennung, takt, bereich, stichwort in eigene:
        basis = {"quelle": RELEASE_NAME[rel], "url": url, "beschreibung": BESCHREIBUNG.get(rid, "")}
        try:
            if kennung:
                if kennung not in gefunden:
                    raise Fehler(f"Kennung {kennung} nicht in {member}; Katalog: data/fed/katalog/{rel}.json")
                s = gefunden[kennung]
                if s.get("doppelt"):
                    raise Fehler(f"Kennung {kennung} mehrfach in {member}")
            else:
                treffer = [k for k, s in gefunden.items() if passt(MUSTER[rid], " ".join(s["beschreibung"].values()))]
                if len(treffer) != 1:
                    raise Fehler(f"Beschreibung passt auf {len(treffer)} Reihen statt auf genau eine "
                                 f"({', '.join(sorted(treffer)[:5]) or 'keine'}); Katalog: data/fed/katalog/{rel}.json")
                s = gefunden[treffer[0]]
                basis["kennung_ueber_beschreibung"] = True
            kurz = s["beschreibung"].get("Short Description") or next(iter(s["beschreibung"].values()), "")
            basis.update({"kennung": s["kennung"], "beschreibung_fed": kurz[:200],
                          "einheit_fed": s["attribute"].get("UNIT"), "einheit_mult_fed": s["attribute"].get("UNIT_MULT")})
            if stichwort and kurz and stichwort not in kurz.lower():
                basis["hinweis"] = f"Stichwort «{stichwort}» fehlt in der Beschreibung der Fed"
            zeilen, ohne = zeilen_aus_obs(s["obs"], takt)
        except Fehler as e:
            reihen_aus[f"fed:{rid}"] = fehler_eintrag(out, rid, str(e), **basis)
            continue
        reihen_aus[f"fed:{rid}"] = schreibe_reihe(out, rid, zeilen, bereich, basis)


# ---------------------------------------------------------------- Leitzinsziel (FOMC)

MONATE = {m: i + 1 for i, m in enumerate(("january", "february", "march", "april", "may", "june", "july", "august",
                                           "september", "october", "november", "december"))}
MONATE.update({m[:3]: i for m, i in list(MONATE.items())})
MONATE["sept"] = 9
DATUM_ZELLE = re.compile(r"^([A-Za-z]+)\.?\s+(\d{1,2})\b")
ZAHL = r"\d+(?:\.\d+)?"


class TabellenLeser(HTMLParser):
    """Tabellenzeilen (Zellentexte) mit dem Jahr der letzten Überschrift (h2 bis h6, Text genau eine Jahreszahl)."""
    KOEPFE = ("h2", "h3", "h4", "h5", "h6")

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.jahr, self.kopf, self.zeile, self.zelle, self.zeilen = None, None, None, None, []

    def _zelle_schliessen(self):
        if self.zelle is not None and self.zeile is not None:
            self.zeile.append(" ".join("".join(self.zelle).split()))
        self.zelle = None

    def _zeile_schliessen(self):
        self._zelle_schliessen()
        if self.zeile:
            self.zeilen.append((self.jahr, self.zeile))
        self.zeile = None

    def handle_starttag(self, tag, attrs):
        if tag in self.KOEPFE:
            self.kopf = []
        elif tag == "tr":
            self._zeile_schliessen()
            self.zeile = []
        elif tag in ("td", "th"):
            self._zelle_schliessen()
            if self.zeile is not None:
                self.zelle = []

    def handle_endtag(self, tag):
        if tag in self.KOEPFE and self.kopf is not None:
            t = "".join(self.kopf).strip()
            if re.fullmatch(r"(19|20)\d\d", t):
                self.jahr = int(t)
            self.kopf = None
        elif tag in ("td", "th"):
            self._zelle_schliessen()
        elif tag == "tr":
            self._zeile_schliessen()
        elif tag == "table":
            self._zeile_schliessen()

    def handle_data(self, data):
        if self.kopf is not None:
            self.kopf.append(data)
        if self.zelle is not None:
            self.zelle.append(data)


def aenderung(text):
    """Basispunkte: «...» oder leer = 0, Zahl, oder Spanne «75-100» als Tupel."""
    t = text.strip().rstrip("*").strip()
    if t in ("", "...", "…", "0"):
        return 0
    if re.fullmatch(r"\d+", t):
        return int(t)
    m = re.fullmatch(r"(\d+)\s*-\s*(\d+)", t)
    if m:
        return (int(m.group(1)), int(m.group(2)))
    raise Fehler(f"Zelle Änderung unerwartet: {text!r}")


def niveau(text):
    """(untere, obere Grenze, Text der Obergrenze) bzw. für ein Einzelziel (None, Ziel, Text)."""
    t = text.strip().rstrip("*").strip()
    m = re.fullmatch(rf"({ZAHL})\s*-\s*({ZAHL})", t)
    if m:
        return Decimal(m.group(1)), Decimal(m.group(2)), m.group(2)
    if re.fullmatch(ZAHL, t):
        return None, Decimal(t), t
    raise Fehler(f"Zelle Niveau unerwartet: {text!r}")


def fomc_zeilen(seiten):
    """Alle Änderungen aufsteigend: (Datum, Erhöhung, Senkung, untere, obere, Text). Mit Folgeprüfung."""
    zeilen = []
    for nr, html in enumerate(seiten):
        p = TabellenLeser()
        p.feed(html.decode("utf-8", errors="replace"))
        p.close()
        p._zeile_schliessen()
        vorher = len(zeilen)
        for jahr, zellen in p.zeilen:
            if len(zellen) < 4:
                continue
            m = DATUM_ZELLE.match(zellen[0])
            if not m or m.group(1).lower() == "date":
                continue
            monat = MONATE.get(m.group(1).lower())
            if not monat:
                continue
            if jahr is None:
                raise Fehler(f"Zeile ohne Jahr: {zellen[:4]}")
            u, o, txt = niveau(zellen[3])
            zeilen.append((date(jahr, monat, int(m.group(2))), aenderung(zellen[1]), aenderung(zellen[2]), u, o, txt))
        if len(zeilen) - vorher < 10:
            raise Fehler(f"Seite {nr + 1} ({FOMC_SEITEN[nr].rsplit('/', 1)[-1]}): nur {len(zeilen) - vorher} Änderungen gelesen")
    zeilen.sort(key=lambda z: z[0])
    if zeilen[0][0].year > 1990:
        raise Fehler(f"erste Änderung {zeilen[0][0]}: Archiv ab 1990 fehlt")
    if len(zeilen) < 60:
        raise Fehler(f"nur {len(zeilen)} Änderungen gelesen (erwartet ab 1990 deutlich mehr)")
    tage = [z[0] for z in zeilen]
    if len(set(tage)) != len(tage):
        raise Fehler("Datum doppelt in der Tabelle")
    band_ab = None
    for i in range(1, len(zeilen)):
        d, plus, minus, u, o, _ = zeilen[i]
        _, _, _, u0, o0, _ = zeilen[i - 1]
        if u0 is not None and u is None:
            raise Fehler(f"{d}: Einzelziel nach einem Zielband")
        if u is not None and u0 is None:
            if band_ab is not None:
                raise Fehler(f"{d}: zweiter Wechsel zum Zielband")
            band_ab = d
        if isinstance(plus, tuple) or isinstance(minus, tuple):
            continue   # Spanne (z.B. 16.12.2008: «75-100»): nur der Wechsel zum Band, keine Einzelprüfung
        soll = Decimal(plus - minus) / 100
        if o - o0 != soll or (u is not None and u0 is not None and u - u0 != soll):
            raise Fehler(f"{d}: Niveau passt nicht zur Änderung (vorher {o0}, nachher {o}, Änderung {soll})")
    if band_ab is None:
        raise Fehler("kein Wechsel zum Zielband gefunden")
    return zeilen, band_ab


def bp_text(x):
    return "-".join(map(str, x)) if isinstance(x, tuple) else str(x)


def tagesreihe(zeilen, von, bis):
    """Kalendertage von bis bis (einschliesslich) mit dem Ziel der jüngsten Änderung bis zu diesem Tag."""
    aus, i, d, wert = [], 0, von, None
    while d <= bis:
        while i < len(zeilen) and zeilen[i][0] <= d:
            wert = zeilen[i][5]
            i += 1
        aus.append([d.isoformat(), wert])
        d += timedelta(days=1)
    return aus


def fomc(out, heute, quellen, reihen_aus):
    q = {"urls": list(FOMC_SEITEN), "abruf_utc": jetzt_utc()}
    quellen["FOMC"] = q
    basis = {"quelle": "Fed Board, Open Market Operations (Tabelle der Zieländerungen)", "url": FOMC_SEITEN[0]}
    try:
        seiten = []
        for url in FOMC_SEITEN:
            status, inhalt, _ = HOLER(url, None)
            seiten.append(inhalt)
        q["bytes"] = [len(s) for s in seiten]
        zeilen, band_ab = fomc_zeilen(seiten)
    except Exception as e:  # noqa
        q["fehler"] = f"{e}"[:300]
        for rid in ("FOMC_ZIELE", "DFEDTAR", "DFEDTARU"):
            reihen_aus[f"fed:{rid}"] = fehler_eintrag(out, rid, f"Leitzinsziel: {e}"[:300], **basis)
        return
    q.update({"aenderungen": len(zeilen), "erste": zeilen[0][0].isoformat(), "letzte": zeilen[-1][0].isoformat(),
              "zielband_ab": band_ab.isoformat()})
    # Änderungstabelle als eigene Datei (Rohstand der Seiten), Kopf wie die übrigen Dateien
    pfad = os.path.join(out, "FOMC_ZIELE.csv")
    os.makedirs(out, exist_ok=True)
    with open(pfad + ".tmp", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["observation_date", "erhoehung_bp", "senkung_bp", "untere", "obere"])
        for d, plus, minus, u, o, _ in zeilen:
            w.writerow([d.isoformat(), bp_text(plus), bp_text(minus), "" if u is None else str(u), str(o)])
    os.replace(pfad + ".tmp", pfad)
    reihen_aus["fed:FOMC_ZIELE"] = {"abruf_utc": jetzt_utc(), **basis, "datei": pfad, "zeilen": len(zeilen),
                                    "erste": zeilen[0][0].isoformat(), "letzte": zeilen[-1][0].isoformat(),
                                    "beschreibung": "Änderungen des Leitzinsziels laut Fed-Tabelle (Datum wie auf der Seite)"}
    einzel = [z for z in zeilen if z[3] is None]
    band = [z for z in zeilen if z[3] is not None]
    dfedtar = tagesreihe(einzel, einzel[0][0], band_ab - timedelta(days=1))
    dfedtaru = tagesreihe(band, band_ab, heute)
    hinweis = "Stufenreihe an allen Kalendertagen (wie FRED); Datum der Seite (s.W. Tag der Wirksamkeit)"
    reihen_aus["fed:DFEDTAR"] = schreibe_reihe(out, "DFEDTAR", dfedtar, ZINS,
                                               {**basis, "beschreibung": BESCHREIBUNG["DFEDTAR"], "hinweis": hinweis})
    reihen_aus["fed:DFEDTARU"] = schreibe_reihe(out, "DFEDTARU", dfedtaru, ZINS,
                                                {**basis, "beschreibung": BESCHREIBUNG["DFEDTARU"],
                                                 "hinweis": hinweis + "; fortgeschrieben bis zum Abruftag"})


# ---------------------------------------------------------------- Treasury-Zinskurven und gerechnete Reihen

def treasury_eintraege(inhalt):
    if ist_html(inhalt):
        raise Fehler("HTML statt XML (Limit oder Sperre der Quelle)")
    try:
        wurzel = ET.fromstring(inhalt)
    except ET.ParseError as e:
        raise Fehler(f"XML nicht lesbar: {e}")
    for el in wurzel.iter():
        if lokal(el.tag) == "properties":
            yield {lokal(k.tag): (k.text or "").strip() for k in el}


def treasury_kurve(art, heute):
    data, start, felder = TREASURY_KURVEN[art]
    werte = {}
    for jahr in range(start, heute.year + 1):
        im_jahr = {}
        for seite in range(TREASURY_SEITEN_MAX):
            frist_pruefen(f"Treasury {art} {jahr}")
            _, inhalt, _ = HOLER(TREASURY.format(data=data, jahr=jahr, seite=seite), None)
            eintraege = list(treasury_eintraege(inhalt))
            neu = 0
            for e in eintraege:
                d = (e.get("NEW_DATE") or "")[:10]
                if not ISO_DATUM.match(d):
                    raise Fehler(f"{art} {jahr}: Datum fehlt oder unerwartet ({e.get('NEW_DATE')!r})")
                if int(d[:4]) != jahr:
                    raise Fehler(f"{art} {jahr}: Datum {d} gehört nicht zum Jahr")
                if d not in im_jahr:
                    neu += 1
                im_jahr[d] = {f: e[f] for f in felder if e.get(f, "") != ""}
            if not eintraege or neu == 0:
                break
            time.sleep(PAUSE)
        else:
            raise Fehler(f"{art} {jahr}: mehr als {TREASURY_SEITEN_MAX} Seiten")
        if jahr < heute.year and len(im_jahr) < TREASURY_TAGE_MIN:
            raise Fehler(f"{art} {jahr}: nur {len(im_jahr)} Tage (unvollständig)")
        werte.update(im_jahr)
        time.sleep(PAUSE)
    if not werte:
        raise Fehler(f"{art}: keine Werte")
    letzte = max(werte)
    if date.fromisoformat(letzte) < heute - timedelta(days=AKTUELL_MAX_TAGE):
        raise Fehler(f"{art}: jüngster Wert {letzte} älter als {AKTUELL_MAX_TAGE} Tage")
    we = sorted(d for d in werte if date.fromisoformat(d).weekday() >= 5)
    if we:
        raise Fehler(f"{art}: Wert an einem Wochenende ({we[0]})")
    for d, w in werte.items():
        for f, v in w.items():
            try:
                Decimal(v)
            except InvalidOperation:
                raise Fehler(f"{art} {d} {f}: kein Zahlwert {v!r}")
    return werte


def zwei_stellen(x):
    q = x.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return "0.00" if q == 0 else str(q)


def fuenf_in_fuenf(be10, be5):
    """FRED T5YIFR: ((((1+BE10/100)^10)/((1+BE5/100)^5))^0.2 - 1) * 100 mit BE = nominal minus real."""
    with localcontext() as c:
        c.prec = 40
        eins = Decimal(1)
        v = ((eins + be10 / 100) ** 10 / (eins + be5 / 100) ** 5) ** Decimal("0.2")
        return (v - eins) * 100


def gerechnete_reihen(nominal, real):
    t10y2y, t10yie, t5yifr = {}, {}, {}
    for d, n in nominal.items():
        if "BC_10YEAR" in n and "BC_2YEAR" in n:
            t10y2y[d] = zwei_stellen(Decimal(n["BC_10YEAR"]) - Decimal(n["BC_2YEAR"]))
        r = real.get(d) or {}
        if "BC_10YEAR" in n and "TC_10YEAR" in r:
            be10 = Decimal(n["BC_10YEAR"]) - Decimal(r["TC_10YEAR"])
            t10yie[d] = zwei_stellen(be10)
            if "BC_5YEAR" in n and "TC_5YEAR" in r:
                be5 = Decimal(n["BC_5YEAR"]) - Decimal(r["TC_5YEAR"])
                t5yifr[d] = zwei_stellen(fuenf_in_fuenf(be10, be5))
    return {"T10Y2Y": t10y2y, "T10YIE": t10yie, "T5YIFR": t5yifr}


def treasury(out, heute, quellen, reihen_aus):
    q = {"url_muster": TREASURY, "abruf_utc": jetzt_utc()}
    quellen["Treasury"] = q
    basis = {"quelle": "U.S. Department of the Treasury, Daily Treasury Par Yield Curve Rates (nominal und real)",
             "url": TREASURY.split("?")[0]}
    try:
        nominal = treasury_kurve("nominal", heute)
        real = treasury_kurve("real", heute)
    except Exception as e:  # noqa
        q["fehler"] = f"{e}"[:300]
        for rid in ("T10Y2Y", "T10YIE", "T5YIFR"):
            reihen_aus[f"fed:{rid}"] = fehler_eintrag(out, rid, f"Treasury: {e}"[:300], **basis)
        return
    q.update({"tage_nominal": len(nominal), "tage_real": len(real), "letzte_nominal": max(nominal),
              "letzte_real": max(real), "dateien": [os.path.join(out, "treasury_nominal.csv"),
                                                     os.path.join(out, "treasury_real.csv")]})
    # Rohwerte der benötigten Laufzeiten (Herkunft der drei Reihen nachvollziehbar)
    for art, werte in (("nominal", nominal), ("real", real)):
        felder = TREASURY_KURVEN[art][2]
        pfad = os.path.join(out, f"treasury_{art}.csv")
        os.makedirs(out, exist_ok=True)
        with open(pfad + ".tmp", "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["observation_date", *felder])
            for d in sorted(werte):
                w.writerow([d, *[werte[d].get(fl, "") for fl in felder]])
        os.replace(pfad + ".tmp", pfad)
    regel = {"T10Y2Y": "BC_10YEAR - BC_2YEAR", "T10YIE": "BC_10YEAR - TC_10YEAR",
             "T5YIFR": "((((1+(BC_10YEAR-TC_10YEAR)/100)^10)/((1+(BC_5YEAR-TC_5YEAR)/100)^5))^0.2-1)*100"}
    for rid, werte in gerechnete_reihen(nominal, real).items():
        if not werte:
            reihen_aus[f"fed:{rid}"] = fehler_eintrag(out, rid, "keine Werte", **basis)
            continue
        tage = werktage(min(werte), max(werte))
        zeilen = [[d, werte.get(d, "")] for d in tage]
        reihen_aus[f"fed:{rid}"] = schreibe_reihe(out, rid, zeilen, (-10.0, 20.0),
                                                  {**basis, "beschreibung": BESCHREIBUNG[rid],
                                                   "rechnung": regel[rid] + ", auf 2 Stellen gerundet (kaufmännisch)"})


# ---------------------------------------------------------------- Übergangsprüfung gegen die FRED-Dateien

def lies_reihe(pfad):
    with open(pfad, encoding="utf-8") as f:
        rows = list(csv.reader(f))
    return {r[0].strip(): (r[1].strip() if len(r) > 1 else "") for r in rows[1:] if r and ISO_DATUM.match(r[0].strip())}


def uebergang(fed_pfad, fred_pfad, toleranz=1e-9):
    fed, fred = lies_reihe(fed_pfad), lies_reihe(fred_pfad)
    fed_w = sorted(d for d, v in fed.items() if v not in ("", "."))
    fred_w = sorted(d for d, v in fred.items() if v not in ("", "."))
    if not fed_w or not fred_w:
        return {"fehler": "eine Seite ohne Werte"}
    von, bis = max(fed_w[0], fred_w[0]), min(fed_w[-1], fred_w[-1])
    gleich = abw = 0
    groesste, beispiele = 0.0, []
    for d in fed_w:
        if von <= d <= bis and fred.get(d, "") not in ("", "."):
            a, b = float(fed[d]), float(fred[d])
            if abs(a - b) <= toleranz:
                gleich += 1
            else:
                abw += 1
                groesste = max(groesste, abs(a - b))
                if len(beispiele) < 5:
                    beispiele.append([d, fed[d], fred[d]])
    nur_fed = [d for d in fed_w if von <= d <= bis and fred.get(d, "") in ("", ".")]
    nur_fred = [d for d in fred_w if von <= d <= bis and fed.get(d, "") in ("", ".")]
    return {"vergleich_von": von, "vergleich_bis": bis, "gemeinsame_werte": gleich + abw, "gleich": gleich,
            "abweichend": abw, "groesste_abweichung": round(groesste, 10), "beispiele": beispiele,
            "nur_fed": len(nur_fed), "nur_fred": len(nur_fred), "beispiele_nur_fed": nur_fed[:5],
            "beispiele_nur_fred": nur_fred[:5], "erste_fed": fed_w[0], "erste_fred": fred_w[0],
            "letzte_fed": fed_w[-1], "letzte_fred": fred_w[-1]}


def uebergangspruefung(out, fred_dir, reihen_aus):
    geprueft = []
    for key in sorted(reihen_aus):
        rid = key.split(":", 1)[1]
        fed_pfad, fred_pfad = os.path.join(out, f"{rid}.csv"), os.path.join(fred_dir, f"{rid}.csv")
        if not (os.path.exists(fed_pfad) and os.path.exists(fred_pfad)):
            continue
        try:
            u = uebergang(fed_pfad, fred_pfad)
        except Exception as e:  # noqa
            u = {"fehler": f"{e}"[:200]}
        reihen_aus[key]["uebergang_fred"] = u
        geprueft.append((rid, u))
    return {"geprueft": len(geprueft),
            "ohne_abweichung": sum(1 for _, u in geprueft if u.get("abweichend") == 0 and u.get("nur_fed") == 0
                                   and u.get("nur_fred") == 0 and "fehler" not in u),
            "reihen": [rid for rid, _ in geprueft]}


# ---------------------------------------------------------------- Ablauf

def main(out=os.path.join("data", "fed"), fred_dir=os.path.join("data", "fred"), heute=None):
    heute = heute or datetime.now(timezone.utc).date()
    FRIST[0] = time.monotonic() + BUDGET_S
    for w, _, dateien in os.walk(out):          # Reste eines abgebrochenen Laufs (atomares Schreiben über .tmp)
        for d in dateien:
            if d.endswith(".tmp"):
                os.remove(os.path.join(w, d))
    alt = lade_manifest(out)
    manifest = {"erzeugt_utc": jetzt_utc(), "vorschlag": "36 (Fed-Block)", "quellen": {}, "reihen": {},
                "hinweis_quellen": "Board of Governors of the Federal Reserve System; U.S. Department of the Treasury. "
                                   "Gemeinfrei; Quelle genannt. Kein Ersatz der FRED-Reihen unter data/fred/."}
    erwartet = {rel: [r[0] for r in REIHEN if r[1] == rel] for rel in RELEASES}
    erwartet["FOMC"] = ["FOMC_ZIELE", "DFEDTAR", "DFEDTARU"]
    erwartet["Treasury"] = ["T10Y2Y", "T10YIE", "T5YIFR"]
    schritte = [(rel, lambda rel=rel: release(out, rel, alt, manifest["quellen"], manifest["reihen"])) for rel in RELEASES]
    schritte += [("FOMC", lambda: fomc(out, heute, manifest["quellen"], manifest["reihen"])),
                 ("Treasury", lambda: treasury(out, heute, manifest["quellen"], manifest["reihen"]))]
    try:
        for name, schritt in schritte:
            try:
                frist_pruefen(name)
                schritt()
            except Exception as e:  # noqa  (vermerken; die übrigen Quellen laufen weiter)
                text = str(e) if isinstance(e, Fehler) else f"unerwarteter Fehler in {name}: {type(e).__name__}: {e}"
                manifest["quellen"].setdefault(name, {})["fehler"] = text[:300]
                for rid in erwartet[name]:
                    if f"fed:{rid}" not in manifest["reihen"]:
                        manifest["reihen"][f"fed:{rid}"] = fehler_eintrag(out, rid, text[:300])
        manifest["uebergang_fred"] = uebergangspruefung(out, fred_dir, manifest["reihen"])
    finally:
        os.makedirs(out, exist_ok=True)
        manifest["reihen"] = dict(sorted(manifest["reihen"].items()))
        with open(os.path.join(out, "manifest_fed.json") + ".tmp", "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=1)
        os.replace(os.path.join(out, "manifest_fed.json") + ".tmp", os.path.join(out, "manifest_fed.json"))
    n_err = sum(1 for v in manifest["reihen"].values() if "fehler" in v)
    u = manifest.get("uebergang_fred", {})
    print(f"fertig: {len(manifest['reihen'])} Einträge, {n_err} Fehler; Übergang FRED: {u.get('ohne_abweichung')} "
          f"von {u.get('geprueft')} ohne Abweichung")
    return 0


if __name__ == "__main__":
    sys.exit(main())
