#!/usr/bin/env python3
"""Prüfstand – Suchmaschine (Suchraum, Verfassung V3.9, Methode M4).
Aufruf: python3 suchmaschine.py <basis main/data> [<basis claude/daten-energie/data>] [<basis claude/daten-neu/data>]
Umgebung: PS_CACHE, PS_KUM_VORHER, PS_REGISTER, PS_PLACEBO (Standard 20), PS_LANGZEIT, PS_PAARE, PS_MECHANISMEN,
          PS_BASIS_ENERGIE, PS_BASIS_NEU, PS_KALIBRIERUNG (1 = Trefferchance mit eingepflanztem Effekt messen, Standard 1),
          PS_PROZESSE (Vorschlag 37: Prozesse für die Placebo-Suchläufe; Standard die Kerne, höchstens 4; 1 = nacheinander),
          V3.18 (Entwurf): PS_DISCOVERY_STAND (Ordner des eingefrorenen Stands), PS_DISCOVERY_EINFRIEREN (1 = neue Dateien
          aufnehmen), PS_DISCOVERY_BERICHT (1 = Revisionsbericht), PS_DISCOVERY_NACHFUEHRUNG (nachfuehrung.json), PS_LAUF_ID.

Methode M4 (V3.9, 27.9.2026, von Reto freigegeben «a bis d umsetzen»), baut auf M3 auf:
- A Hürde aus den Placebos: T_A = 97.5%-Quantil des besten Placebo-t je Lauf (unter denselben Vorfiltern wie ein
  Baustein: Mehrrendite >= Kosten, n >= 30, Hälften gleichgerichtet), mindestens T_BODEN 4.0. Berücksichtigt die
  Verwandtschaft der Tests. Die Bonferroni-Hürde auf die kumulierte Zahl wird nur noch berichtet.
- B Mechanismus-Indizes nach mechanismen.txt (vorab festgelegt), zusätzlich zu den Einzelreihen.
- C Zweistufig (nur Familie S): Auswahl der besten K_C = 50 Kandidaten nur mit Daten der ersten Hälfte (t1, Mehrrendite
  der ersten Hälfte >= Kosten, n1 >= 15), Bestätigung in der zweiten Hälfte: t2 >= T_C (Bonferroni 2.5% auf 50,
  einseitig), Mehrrendite der zweiten Hälfte >= Kosten, n2 >= 15, F5 und Verdachtstage wie bei A.
- Fehlalarm: A und C je 2.5%, zusammen höchstens 5%; gemessen in jedem Lauf mit denselben Placebos (Vereinigung A|C).
- D Kosten 0.88 pp je Wechsel (4 Aufträge: ACWI verkaufen, Ziel kaufen, Ziel verkaufen, ACWI kaufen; je Auftrag
  Umsatzabgabe 0.15% für ausländische Wertpapiere, Courtage s.W. 0.05% bei einer günstigen Schweizer Bank, halber
  Spread s.W. 0.02%; Handel im USD-Konto, kein Devisenwechsel je Wechsel).
- Register: Schlüssel «M4|…»; M4 ist eine inhaltliche Änderung, alle Hypothesen zählen neu (nur Bericht).

Methode M3 (V3.7, 25.9.2026, zweite externe Gegenprüfung):
- Siegel durch Bau: jede Reihe (Kurse, Indikatoren) wird beim Laden am STICHTAG abgeschnitten, Ken French am
  31.12.2000. Kein Vorentscheid (Ereignisreihe, Mindestlänge, bereinigte Kurse) sieht spätere Werte.
- Verfügbarkeit: Tagesfrist je Quelle; Fed H.10 ab 2009 Montag nach der Beobachtungswoche + 2 Handelstage Puffer
  (Feiertage); EIA-Spotpreise nächster Mittwoch nach der Beobachtung + 1 Handelstag Puffer; Wetter 5 Handelstage.
  Paare: strengere Seite. Ereignisse vor Beginn des Kurskalenders verworfen.
- Keine Löschung verdächtiger Eröffnungskurse mehr (die Prüfung brauchte den späteren Schlusskurs). Stattdessen je
  Überlebendem: Ergebnis ohne Ereignisse an Verdachtstagen (t_ohne_verdacht); ein Baustein muss auch so halten.
- Temperaturnorm nur aus Vorjahren, nach Monat und Tag (29.2. = 28.2.).
- Referenz über die Laufzeit des Indikators (Beginn bis letzte Beobachtung); Hälften am festen Mittelpunkt, Fenster der
  ersten Hälfte enden vor dem Mittelpunkt; je Hälfte eigene Referenz.
- F1 robustes t; F2 Mehrrendite gegenüber ACWI >= 0.60 pp; F3 >= 30; F4 Hälften; F5 Rotationstest.
- Nullmodell: Rotation der Renditen. Alle Zielrenditen (Mehrrendite gegenüber ACWI) werden gemeinsam um denselben
  zufälligen Abstand (Vielfaches von 5 Handelstagen, mindestens 252) zirkulär verschoben; alle Indikatoren bleiben
  unverändert. So bleiben Zusammenhänge zwischen Indikatoren, zwischen Zielen und über die Zeit erhalten.
  Placebo-Läufe = ganze Auswahl auf rotierten Renditen. F5 = Rotationstest je Kandidat, p = (k+1)/(N+1).
- Fund nur, wenn Bausteine vorliegen und p_lauf <= 0.05. Fehlalarmrate = Anteil Placebo-Läufe mit >= 1 Baustein.
- Kalibrierung: in 40 zufällige echte Kandidaten wird ein bekannter Effekt eingepflanzt; gemessen wird, wie oft die
  unveränderte Auswahl ihn findet (Trefferchance).
- ETF-Bestätigung für Familie L: n >= 30, t >= 2 und Mehrrendite >= 0.60 pp auf dem zugeordneten ETF.
- Register: Schlüssel «M3|…». M3 ist eine Fehlerkorrektur von M2 (vor Sicht auf M3-Ergebnisse festgelegt): eine
  Hypothese, die unter M2 schon zählte, zählt nicht erneut.
"""
import gzip, hashlib, io, json, os, re, sys, time, urllib.request
import numpy as np, pandas as pd

METHODE = "M4"
STICHTAG = pd.Timestamp("2020-12-31")
L_ENDE = pd.Timestamp("2000-12-31")
HORIZONTE = [1, 5, 20]
T_BASIS, T_VOR, T_HAELFTE, T_BEST = 4.5, 3.5, 1.0, 2.0
KOSTEN_TEILE = {"umsatzabgabe_je_auftrag_pct": 0.15, "courtage_je_auftrag_pct": 0.05, "halber_spread_je_auftrag_pct": 0.02,
                "auftraege_je_wechsel": 4}
KOSTEN = round(KOSTEN_TEILE["auftraege_je_wechsel"] * (KOSTEN_TEILE["umsatzabgabe_je_auftrag_pct"]
               + KOSTEN_TEILE["courtage_je_auftrag_pct"] + KOSTEN_TEILE["halber_spread_je_auftrag_pct"]), 2)   # 0.88 pp
T_BODEN, ALPHA_A, ALPHA_C, K_C, N_HAELFTE = 4.0, 0.025, 0.025, 50, 15
N_MIN = 30
LAG_FRED, LAG_SOFORT, LAG_WETTER = 2, 1, 6
L_BEGINN_VOR = pd.Timestamp("1995-01-01")
KUM_VORHER = int(os.environ.get("PS_KUM_VORHER", "0"))
N_PLACEBO = int(os.environ.get("PS_PLACEBO", "20"))
N_F5 = 10000
KALIBRIERUNG = os.environ.get("PS_KALIBRIERUNG", "1") == "1"
LANGZEIT = os.environ.get("PS_LANGZEIT", "1") == "1"
PAARE = os.environ.get("PS_PAARE", os.path.join(os.path.dirname(os.path.abspath(__file__)), "paare.txt"))
MECHANISMEN = os.environ.get("PS_MECHANISMEN", os.path.join(os.path.dirname(os.path.abspath(__file__)), "mechanismen.txt"))
FF_ZIELE = {"nodur": "xlp", "durbl": "xly", "manuf": "xli", "enrgy": "xle", "chems": "xlb", "buseq": "xlk",
            "telcm": "xlc", "utils": "xlu", "shops": "xly", "hlth": "xlv", "money": "xlf"}
H10 = {"fred:DEXSZUS", "fred:DTWEXBGS", "fred:DEXJPUS", "fred:DEXUSEU", "fred:DEXUSUK", "fred:DEXCAUS", "fred:DEXUSAL"}
H10_SCOUT = ("fred_usdjpy", "fred_fx_lang")
EIA = {"fred:DCOILWTICO", "fred:DHHNGSP", "fred:DCOILBRENTEU", "fred:DPROPANEMBTX"}
EIA_SCOUT = ("fred_brent", "fred_propane")
EFFEKT = {1: 0.8, 5: 1.5, 20: 3.0}            # Kalibrierung: eingepflanzter Effekt in pp je Haltedauer

BASIS = sys.argv[1] if len(sys.argv) > 1 else None
BASIS_E = sys.argv[2] if len(sys.argv) > 2 else os.environ.get("PS_BASIS_ENERGIE")
BASIS_N = sys.argv[3] if len(sys.argv) > 3 else os.environ.get("PS_BASIS_NEU")
CACHE = os.environ.get("PS_CACHE", "cache")
os.makedirs(CACHE, exist_ok=True)

def log(*a):
    print(*a, flush=True)

# V3.18 (E9 Stufe 2, ENTWURF 27.10.2026): Die Discovery liest ihre Daten aus dem eingefrorenen Stand (discovery.py).
# Ohne PS_DISCOVERY_STAND wie bisher direkt aus den Spiegeln (z. B. siegel_test.py). Manifeste bleiben immer live.
STAND = None
if os.environ.get("PS_DISCOVERY_STAND"):
    import discovery
    STAND = discovery.Stand(os.environ["PS_DISCOVERY_STAND"], schreiben=os.environ.get("PS_DISCOVERY_EINFRIEREN") == "1",
                            bericht=os.environ.get("PS_DISCOVERY_BERICHT") == "1",
                            nachfuehrung=os.environ.get("PS_DISCOVERY_NACHFUEHRUNG"), lauf_id=os.environ.get("PS_LAUF_ID"))

def _holen(url):
    with urllib.request.urlopen(url, timeout=120) as r:
        return r.read()

def lade(rel, basis=None):
    basis = basis or BASIS
    tag = "" if basis == BASIS else ("e__" if basis == BASIS_E else "n__")
    p = os.path.join(CACHE, tag + rel.replace("/", "__"))
    if not os.path.exists(p):
        if STAND is not None and not rel.endswith(".json"):
            STAND.bereitstellen(tag + rel.replace("/", "__"), lambda: _holen(f"{basis}/{rel}"), p)
        else:
            with urllib.request.urlopen(f"{basis}/{rel}", timeout=120) as r, open(p, "wb") as f:
                f.write(r.read())
    return p

def register_laden():
    for q in [q for q in [os.environ.get("PS_REGISTER")] if q]:
        try:
            raw = open(q, "rb").read() if os.path.exists(q) else urllib.request.urlopen(q, timeout=120).read()
            reg = set(gzip.decompress(raw).decode("utf-8").split("\n")) - {""}
            log(f"Register: {len(reg)} Einträge"); return reg
        except Exception as e:
            log(f"Register nicht lesbar ({q}): {e}")
    return set()

def huerde_kumulativ(n_kum, alpha=0.05):
    from statistics import NormalDist
    return max(T_BASIS, NormalDist().inv_cdf(1 - alpha / 2 / max(n_kum, 1)))

def bis(x, tag=STICHTAG):
    return x[x.index <= tag]

# ================================================================== Familie S (alles abgeschnitten am STICHTAG)
man = json.load(open(lade("manifest.json")))
kurse, VERDACHT, ROH_KURSE = {}, {}, {}
# Ergänzung zu E29, Erweiterung auf Kurse und FRED (23.10.2026, Reto: «freigeben»): Ein gescheiterter
# Abruf sperrt ein Papier nicht, wenn die bisherige Datei vorliegt und lesbar ist. fetch.py lässt bei einem Abruffehler die
# alte Datei stehen (Eintrag mit «fehler», ohne «granularitaet»); die Werte bis zum Stichtag ändern sich dadurch nicht. Die
# stehende Datei wird dann mit derselben Regel wie in fetch.py geprüft (Median-Abstand der letzten 300 Zeilen 1 Tag; nur
# Datumswerte). Ein Inhaltsfehler sperrt weiter. Gesperrte Papiere werden mit Grund ausgewiesen (bisher still übergangen).
KURSE_ABRUFFEHLER, KURSE_AUS = [], []

def median_abstand_wie_fetch(daten):
    """Wie fetch.py taeglich_pruefen: Abstände der letzten 300 Datumszeilen in Dateireihenfolge, oberer Median in Tagen."""
    ds = [x.date() for x in pd.to_datetime(daten, errors="coerce") if not pd.isna(x)][-300:]
    abst = sorted((b - a).days for a, b in zip(ds, ds[1:]))
    return abst[len(abst) // 2] if abst else None

for k, v in man["reihen"].items():
    if not k.startswith("kurse:"):
        continue
    abruf = "fehler" in v and "granularitaet" not in v
    if not abruf and ("fehler" in v or v.get("granularitaet") != "1d"):
        KURSE_AUS.append((k, f"Feld fehler im Manifest: {str(v.get('fehler'))[:80]}" if "fehler" in v else "nicht täglich"))
        continue
    t = k.split(":", 1)[1]
    try:
        roh = pd.read_csv(lade(f"kurse/{t}_d.csv"), parse_dates=["Date"])
    except Exception as e:
        if not abruf:
            raise                                           # unerwarteter Lesefehler: Lauf bricht ab wie bisher
        log(f"{k}: {e}"); KURSE_AUS.append((k, "Feld fehler im Manifest, keine lesbare Datei"))
        continue
    d = bis(roh.drop_duplicates("Date").set_index("Date").sort_index())
    if len(d) < 60:
        continue
    if abruf:
        if median_abstand_wie_fetch(roh.Date) != 1:
            KURSE_AUS.append((k, "Feld fehler im Manifest, stehende Datei nicht täglich"))
            continue
        KURSE_ABRUFFEHLER.append({"reihe": k, "fehler": str(v.get("fehler"))[:120], "letzter_wert": None})
    vor = d.Close.shift(1)
    verdacht = ((d.Open / vor - 1).abs() > 0.05) & ((d.Close / vor - 1).abs() < 0.02)
    VERDACHT[t] = set(d.index[verdacht])                   # nur Bericht, keine Löschung
    if "AdjClose" in d and d.AdjClose.notna().mean() > 0.99:
        f = (d.AdjClose / d.Close).astype(float)
        ROH_KURSE[t] = (d[["Open", "Close"]].astype(float), (f / f.shift(1)).round(7))   # V3.17 E9: nur für die Eingabe-Prüfsumme
        kurse[t] = pd.DataFrame({"Open": d.Open * f, "Close": d.AdjClose}).astype(float)
    else:
        kurse[t] = d[["Open", "Close"]].astype(float)
        ROH_KURSE[t] = (kurse[t], None)
_fehlt = [t for t in ("acwi", "spy", "efa") if t not in kurse]
if _fehlt:   # Ergänzung zu E29 (Erweiterung): ohne Vergleichsreihen kein Lauf, statt den Kalender still zu kürzen
    log(f"Abbruch: Vergleichsreihe fehlt ({', '.join(_fehlt)}); Gründe: {KURSE_AUS}")
    sys.exit(3)
acwi = kurse.pop("acwi")
BENCH_NUR = {"efa"}
ERSATZ = {"spy": 0.55, "efa": 0.45}
ACWI_START = acwi.index[0]
if all(t in kurse for t in ERSATZ):
    vor = kurse["spy"].index.intersection(kurse["efa"].index)
    KAL = vor[vor < ACWI_START].append(acwi.index)
else:
    KAL = acwi.index
ZIELE = sorted(t for t in kurse if "." not in t and t not in BENCH_NUR)

def bench_rendite(h):
    a = acwi.reindex(KAL)
    ra = a.Close.shift(-(h - 1)) / a.Open - 1
    if KAL[0] < ACWI_START:
        re = sum(w * (kurse[t].reindex(KAL).Close.shift(-(h - 1)) / kurse[t].reindex(KAL).Open - 1) for t, w in ERSATZ.items())
        vorher = KAL < ACWI_START
        ueber = vorher & (np.arange(len(KAL)) + h - 1 >= KAL.searchsorted(ACWI_START))
        ra = ra.where(~vorher, re).where(~ueber)
    return ra

BR = {h: bench_rendite(h) for h in HORIZONTE}
def mehrrendite(ziel, h):
    z = kurse[ziel].reindex(KAL)
    return (100 * (z.Close.shift(-(h - 1)) / z.Open - 1 - BR[h])).values

# Verdachtstage je Ziel als Kalenderindex (Ziel selbst oder Benchmark am Einstiegstag)
_bench_v = set(VERDACHT.get("acwi", set())) | {d for t in ERSATZ for d in VERDACHT.get(t, set()) if d < ACWI_START}
VERDACHT_POS = {z: set(KAL.get_indexer(sorted((VERDACHT.get(z, set()) | _bench_v) & set(KAL)))) for z in ZIELE}

FAM = {"S": dict(kal=KAL, ende=len(KAL), rand=lambda h: h - 1,
                 mr={(z, h): mehrrendite(z, h) for z in ZIELE for h in HORIZONTE}, ziele=ZIELE)}

# ================================================================== Familie L (Ken French, abgeschnitten am 31.12.2000)
def french_tag(dateiname):
    zeilen, kopf = [], None
    for ln in open(lade(f"french/{dateiname}"), encoding="latin-1"):
        teile = [t.strip() for t in ln.strip().split(",")]
        if kopf is None:
            if ln.startswith(",") and len(teile) > 2:
                kopf = [t.lower().replace("-", "_") for t in teile[1:]]
            continue
        if len(teile[0]) == 8 and teile[0].isdigit():
            zeilen.append([teile[0]] + teile[1:])
        elif zeilen:
            break
    d = pd.DataFrame(zeilen, columns=["d"] + kopf)
    d.index = pd.to_datetime(d.pop("d"), format="%Y%m%d")
    d = d.apply(pd.to_numeric, errors="coerce")
    return bis(d.mask(d <= -99.99), L_ENDE)

FRENCH_TAG_FEST = {"french:12_Industry_Portfolios_daily_CSV.zip": "12_Industry_Portfolios_Daily.csv",
                   "french:F-F_Research_Data_Factors_daily_CSV.zip": "F-F_Research_Data_Factors_daily.csv"}


def familie_l():
    dateien = [n for k, v in man["reihen"].items() if k.startswith("french:") for n in v.get("dateien", [])]
    # V3.18 Fassung 2 (Gutachten 23, M1): Ein Abruffehler bei Ken French (Manifest mit «fehler», ohne Dateiliste) sperrt
    # Familie L nicht, wenn die bisherige Datei vorliegt (wie E29 für Kurse und FRED, 23.10.2026): Es gelten die festen
    # Tagesdateien; mit eingefrorenem Stand aus dem Stand, sonst die bisherige Datei im Spiegel. Gilt in allen Lesepfaden,
    # damit der Siegeltest (A, B, C ohne Stand; D, BS, CS mit Stand) auf denselben Daten vergleicht.
    dateien += [n for k, n in FRENCH_TAG_FEST.items() if "fehler" in (man["reihen"].get(k) or {}) and n not in dateien]
    ind_d = [n for n in dateien if "12_industry" in n.lower() and "daily" in n.lower()]
    fak_d = [n for n in dateien if "research_data_factors" in n.lower() and "daily" in n.lower() and "5_factors" not in n.lower()]
    if not ind_d or not fak_d:
        return None
    br = french_tag(ind_d[0]); fk = french_tag(fak_d[0])
    kal = br.index.intersection(fk.index)
    br, fk = br.reindex(kal), fk.reindex(kal)
    cm = np.log1p((fk["mkt_rf"] + fk["rf"]) / 100).cumsum().values
    mr = {}
    for z in FF_ZIELE:
        if z in br:
            cz = np.log1p(br[z] / 100).cumsum().values
            for h in HORIZONTE:
                i = np.arange(len(kal)); j = i + h; ok = j < len(kal)
                out = np.full(len(kal), np.nan)
                out[ok] = 100 * (np.expm1(cz[j[ok]] - cz[i[ok]]) - np.expm1(cm[j[ok]] - cm[i[ok]]))
                mr[("ff_" + z, h)] = out
    return dict(kal=kal, ende=len(kal), rand=lambda h: h, mr=mr, ziele=sorted({z for z, _ in mr}))

if LANGZEIT:
    try:
        fl = familie_l()
        if fl:
            FAM["L"] = fl
    except Exception as e:
        log(f"Langzeit übersprungen: {e}")

def praefix(mr):
    P = {}
    for key, a in mr.items():
        ok = ~np.isnan(a); v = np.where(ok, a, 0.0)
        P[key] = (np.concatenate([[0], np.cumsum(v)]), np.concatenate([[0], np.cumsum(v * v)]), np.concatenate([[0], np.cumsum(ok)]))
    return P

def fenster(P, f, z, h, lo, hi):
    """Mittel und Streuung der Mehrrendite für Einstiege lo.., deren Fenster vor hi (Index) endet."""
    hi = min(hi, f["ende"]) - f["rand"](h); lo = max(lo, 0)
    if hi - lo < 30:
        return None
    s, q, c = P[(z, h)]
    n = c[hi] - c[lo]
    if n < 30:
        return None
    m = (s[hi] - s[lo]) / n
    return m, np.sqrt(max((q[hi] - q[lo]) / n - m * m, 0.0) * n / (n - 1))

# ================================================================== Indikatoren (alle am STICHTAG abgeschnitten)
ind, EREIGNIS, QUELLE, basen = {}, set(), {}, {}

def quelle_von(name):
    if name in QUELLE:
        return QUELLE[name]
    for p, q in (("wetter_", "wetter"), ("strom_", "strom"), ("wiki_", "wikipedia"), ("btc_", "bitcoin")):
        if name.startswith(p):
            return q
    return "andere"

def regeln_fuer(basis_key, lag):
    if basis_key in VERFUEGBAR_KAL:      # verfügbar am Ende des Tages Datum + N Kalendertage, Einstieg am Handelstag danach
        return [("kal", VERFUEGBAR_KAL[basis_key])]
    if basis_key in H10 or any(basis_key.startswith(f"neu:{s}:") for s in H10_SCOUT):
        return [("h10",)]
    if basis_key in EIA or any(basis_key.startswith(f"neu:{s}:") for s in EIA_SCOUT):
        return [("eia",)]
    return [("tag", lag)]

# ---- V3.11 (E29, 4.10.2026; Astra-Gutachten 4, N08; D3 «fehlt ein Wert, fehlt das Ereignis»): Änderungen und rollende
# Fenster nur über vollständige erwartete Abstände. Sollkalender je Reihe: «K» (Kalendertage), wenn mehr als 5% der Werte
# auf ein Wochenende fallen, sonst «B» (Werktage Montag bis Freitag). Eine Änderung über k Beobachtungen gilt nur, wenn
# zwischen den beiden Beobachtungen höchstens k + Toleranz Solltage liegen. Bei «B» deckt die Toleranz einzelne
# Feiertage (1 Tag bei k = 1, 2 bei k = 5, 3 bei k = 20): ein einzelner fehlender Werktag ist ohne Feiertagskalender
# der Quelle nicht von einem Feiertag zu unterscheiden und gilt als solcher. Bei «K» ist die Toleranz null. Ein Fenster
# aus w Beobachtungen gilt nur, wenn es höchstens 10% plus 3 Solltage länger ist als w. Festgelegt vor jeder Rechnung mit dieser Regel; sie wird nie nach Ergebnissen angepasst.
LUECKE_TOL = {1: 1, 5: 2, 20: 3}
LUECKEN, AUSGESCHLOSSEN, INDIZES_SOLL_IST = {}, [], {}
ABRUFFEHLER = list(KURSE_ABRUFFEHLER)   # Reihen, die trotz Abruffehler im Manifest aus ihrer vorhandenen Datei gelesen wurden (Ergänzung zu E29)
# Datenmangel (V3.11, E27/E29; Reto am 4.10.2026: «gerne variante 2 gem empfehlung» – Ursache zuerst geklärt: die Leerwerte
# der EIA-Spotpreise stehen so in der Quelle, der Abruf ist richtig). Eine Grundreihe hat einen Datenmangel, wenn ihr in der
# Discovery mehr als 7% der Solltage fehlen oder eine Lücke von 10 oder mehr Solltagen besteht. Üblich sind rund 4%
# (US-Feiertage) bis 6% (Japan). Festgelegt aus der Verteilung der Lücken aller Grundreihen, ohne Blick auf Renditen.
# Reihen mit Datenmangel und alles, was aus ihnen gebildet wird (Paare, Indizes), bleiben im Suchraum, sind gekennzeichnet
# und können kein Finalist werden.
MANGEL_ANTEIL, MANGEL_LUECKE = 0.07, 10
HERKUNFT = {}

def datenmangel_pruefen():
    out = {}
    for k, (x, _) in basen.items():
        x = x[x.index >= KAL[0]]
        if len(x) < 100 or set(np.unique(x.values)) <= {0.0, 1.0}:
            continue
        t = x.index.values.astype("datetime64[D]")
        soll = int((t[-1] - t[0]).astype(int)) + 1 if kalenderart(x.index) == "K" else int(np.busday_count(t[0], t[-1])) + 1
        fehlt = 1 - len(x) / max(soll, 1); luecke = int(np.nanmax(solltage(x.index, 1)[1:])) - 1
        if fehlt > MANGEL_ANTEIL or luecke >= MANGEL_LUECKE:
            out[k] = {"fehlende_solltage_anteil": round(float(fehlt), 4), "groesste_luecke_solltage": luecke, "kalender": kalenderart(x.index)}
    return out

def aus(schluessel, grund):
    AUSGESCHLOSSEN.append({"reihe": schluessel, "grund": grund})

for _k, _g in KURSE_AUS:   # Ergänzung zu E29 (Erweiterung): gesperrte Kurse mit Grund ausweisen
    aus(_k, _g)

def kalenderart(idx):
    return "K" if len(idx) and float((idx.weekday >= 5).mean()) > 0.05 else "B"

def solltage(idx, k):
    """Solltage zwischen Beobachtung i-k und i (NaN für die ersten k), nach dem Sollkalender der Reihe."""
    tage = idx.values.astype("datetime64[D]"); out = np.full(len(tage), np.nan)
    if len(tage) > k:
        a, b = tage[:-k], tage[k:]
        out[k:] = (b - a).astype(int) if kalenderart(idx) == "K" else np.busday_count(a, b)
    return out

def diff_lueckenlos(x, k=1):
    d = x.diff(k)
    tol = 0 if kalenderart(x.index) == "K" else LUECKE_TOL.get(k, max(1, int(np.ceil(0.15 * k))))
    return d.where(~(solltage(x.index, k) > k + tol))

def fenster_ok(idx, w=252):
    """True, wo das Fenster der letzten bis zu w Beobachtungen keine grössere Lücke überspannt."""
    n = len(idx); tage = idx.values.astype("datetime64[D]"); i = np.arange(n); start = np.maximum(0, i - (w - 1))
    span = (tage - tage[start]).astype(int) if kalenderart(idx) == "K" else np.busday_count(tage[start], tage)
    return span <= np.ceil(1.1 * (i - start)) + 3

def varianten(n, x, regeln, quelle=None, grund=()):
    HERKUNFT[n] = tuple(grund)
    x = bis(x).dropna()
    for suffix in ("_stand", "_d1", "_d5", "_d20", "_z252"):
        if quelle:
            QUELLE[n + suffix] = quelle
    if len(x) == 0:
        return
    if set(np.unique(x.values)) <= {0.0, 1.0}:
        ind[f"{n}_stand"] = (x, regeln); EREIGNIS.add(f"{n}_stand"); return
    m = x.rolling(252, min_periods=150)
    z = ((x - m.mean()) / m.std()).where(fenster_ok(x.index))
    teile = (("_stand", x), ("_d1", diff_lueckenlos(x, 1)), ("_d5", diff_lueckenlos(x, 5)), ("_d20", diff_lueckenlos(x, 20)), ("_z252", z))
    roh = {"_d1": x.diff(), "_d5": x.diff(5), "_d20": x.diff(20), "_z252": (x - m.mean()) / m.std()}
    gesperrt = {suf[1:]: int(roh[suf].notna().sum() - s.notna().sum()) for suf, s in teile if suf in roh}
    if any(gesperrt.values()):
        LUECKEN[n] = dict(gesperrt, kalender=kalenderart(x.index))
    for suffix, s in teile:
        ind[n + suffix] = (s, regeln)

# Belegte Korrekturen fehlerhafter Scout-Kalenderreihen (Freigabe Reto 1.10.2026); Rohdaten bleiben unverändert.
KORREKTUREN, N_KORR = {}, 0
VERFUEGBAR, VERFUEGBAR_KAL, AUSSCHLUSS = {}, {}, set()   # Datenaudit: Publikationsfrist je Reihe (Tage) und gesperrte Reihen, nur auf Entscheid von Reto
# Ergänzung zu E30 (Vorschlag 32, Gegenprüfung gp_2026-12-08_1): Einführungstag je Grundreihe. Werte vor dem belegten Tag,
# ab dem die Quelle die Reihe laufend veröffentlicht, waren damals nicht öffentlich (rückgerechnet) und werden beim Laden
# weggelassen; die Reihe bleibt mit den späteren Werten bestätigungsfähig. Rohdaten bleiben unverändert. Nur auf Entscheid von Reto.
ERST_AB, ERST_AB_WIRKUNG = {}, {}
_kp = os.path.join(os.path.dirname(os.path.abspath(__file__)), "korrekturen_neu.json")
if os.path.exists(_kp):
    _kj = json.load(open(_kp, encoding="utf-8"))
    KORREKTUREN = _kj.get("korrekturen", {})
    # Einheit je Eintrag: «kalendertage» (Standard, V3.10.1) oder «handelstage»
    VERFUEGBAR = {k: int(v["tage"]) for k, v in _kj.get("verfuegbarkeit", {}).items() if v.get("einheit") == "handelstage"}
    VERFUEGBAR_KAL = {k: int(v["tage"]) for k, v in _kj.get("verfuegbarkeit", {}).items() if v.get("einheit") != "handelstage"}
    AUSSCHLUSS = set(_kj.get("ausschluss", {}))
    ERST_AB = {k: str(pd.Timestamp(v["datum"]).date()) for k, v in _kj.get("erst_ab", {}).items()}

def erst_ab(schluessel, x):
    """Ergänzung zu E30 (Vorschlag 32): Werte vor dem Einführungstag nach korrekturen_neu.json («erst_ab») weglassen."""
    d = ERST_AB.get(schluessel)
    if d is None:
        return x
    y = x[x.index >= pd.Timestamp(d)]
    ERST_AB_WIRKUNG[schluessel] = {"ab": d, "werte_weggelassen": int(len(x) - len(y)),
                                   "erster_wert_vorher": str(x.index[0].date()) if len(x) else None}
    return y

def korrigieren(schluessel, x):
    global N_KORR
    k = KORREKTUREN.get(schluessel)
    if not k:
        return x
    x = x.copy()
    for wert, liste in ((0.0, k.get("setze_0", [])), (1.0, k.get("setze_1", []))):
        for d in liste:
            t = pd.Timestamp(d)
            if t in x.index and x.loc[t] != wert:
                x.loc[t] = wert; N_KORR += 1
    return x

def fred(serie):
    f = pd.read_csv(lade(f"fred/{serie}.csv"), na_values=["."])
    f.columns = ["d", "v"]; f.d = pd.to_datetime(f.d)
    return bis(f.dropna().set_index("d").v.astype(float))

for s, v in man["reihen"].items():
    if s.startswith("fred:") and s in AUSSCHLUSS:
        aus(s, "gesperrt (korrekturen_neu.json)")
    if s.startswith("fred:") and s not in AUSSCHLUSS:
        # Ergänzung zu E29, Erweiterung auf FRED (23.10.2026, Reto: «freigeben»): Abruffehler mit lesbarer Datei sperrt nicht.
        try:
            x = fred(s.split(":", 1)[1])
        except Exception as e:
            if "fehler" not in v:
                raise                                       # unerwarteter Lesefehler: Lauf bricht ab wie bisher
            log(f"{s}: {e}"); aus(s, "Feld fehler im Manifest, keine lesbare Datei")
            continue
        x = erst_ab(s, x)   # Ergänzung zu E30 (Vorschlag 32): Werte vor dem Einführungstag weglassen
        if len(x) < 500 or (x.index.to_series().diff().dt.days.median() > 3):
            aus(s, "weniger als 500 Werte bis zum Stichtag" if len(x) < 500 else "nicht täglich (Abstand über 3 Tage)")
            continue
        if "fehler" in v:
            ABRUFFEHLER.append({"reihe": s, "fehler": str(v.get("fehler"))[:120], "letzter_wert": None})
        r = regeln_fuer(s, 1 + VERFUEGBAR[s] if s in VERFUEGBAR else LAG_FRED)
        basen[s] = (x, r)
        varianten(s.split(":", 1)[1], x, r, quelle=s, grund=(s,))

def norm_vorjahre(s):
    """Tagesnorm nach Monat und Tag (29.2. = 28.2.), ±7 Tage geglättet, nur aus Vorjahren, mindestens 3 Vorjahre."""
    md = pd.Series(s.index.strftime("%m-%d"), index=s.index).replace("02-29", "02-28")
    tage = sorted(pd.date_range("2001-01-01", "2001-12-31").strftime("%m-%d"))
    df = pd.DataFrame({"v": s.values, "j": s.index.year, "md": md.values})
    tab = df.pivot_table(index="j", columns="md", values="v", aggfunc="mean").reindex(columns=tage)
    ext = pd.concat([tab.iloc[:, -7:], tab, tab.iloc[:, :7]], axis=1); ext.columns = range(ext.shape[1])
    sm = ext.T.rolling(15, center=True, min_periods=5).mean().T.iloc[:, 7:-7]; sm.columns = tage
    cs = sm.fillna(0).cumsum().shift(1); cn = sm.notna().cumsum().shift(1)
    norm = (cs / cn).where(cn >= 3)
    return pd.Series(norm.stack().reindex(list(zip(df.j, df.md))).values, index=s.index)

def hr_manifest():
    try:
        mh = json.load(open(lade("hr/manifest_hr.json")))
    except Exception as e:
        log(f"hr/manifest_hr.json nicht lesbar: {e}"); aus("hr:(Manifest)", f"Manifest nicht lesbar: {str(e)[:80]}")
        mh = {"reihen": {}}
    for v in mh["reihen"].values():
        v["_basis"] = BASIS
    if BASIS_E:
        try:
            me = json.load(open(lade("hr/manifest_energie.json", BASIS_E)))
            for k, v in me["reihen"].items():
                if v.get("dateien"):
                    v["_basis"] = BASIS_E; mh["reihen"][k] = v
        except Exception as e:
            log(f"Strom-Zweig nicht lesbar: {e}"); aus("energie:(Manifest)", f"Manifest nicht lesbar: {str(e)[:80]}")
    return mh if mh["reihen"] else None

mh = hr_manifest()
if mh:
    for k, v in mh["reihen"].items():
        if "fehler" in v and not v.get("dateien"):
            aus(k, "Feld fehler im Manifest, keine Dateien"); continue
        teile = [pd.read_csv(lade(p.replace("data/", "", 1), v["_basis"])) for p in v.get("dateien", [])]
        if not teile:
            aus(k, "keine Dateien"); continue
        d = pd.concat(teile, ignore_index=True)
        quelle, name = k.split(":", 1)
        if quelle == "wetter":
            for c in ("temperature_2m", "precipitation", "wind_speed_10m", "cloud_cover"):
                if c in d:
                    d[c] = pd.to_numeric(d[c], errors="coerce").astype(float)   # einheitlicher Typ (auch bei leeren Jahresdateien)
            d["t"] = pd.to_datetime(d.zeit_utc.str.replace("Z", ""))
            g = bis(d.set_index("t")).resample("D")
            tag = pd.DataFrame({"temp": g.temperature_2m.mean(), "regen": g.precipitation.sum(min_count=12),
                                "wind": g.wind_speed_10m.max(), "wolken": g.cloud_cover.mean()})
            for c in tag:
                s = tag[c].dropna()
                if c == "temp":
                    s = (s - norm_vorjahre(s)).dropna()
                ind[f"wetter_{name}_{c}"] = (s, [("tag", LAG_WETTER)])
        elif quelle == "energie" and name.startswith("preis"):
            d["t"] = pd.to_datetime(d.zeit_utc.str.replace("Z", ""))
            s = bis(d.set_index("t").preis_eur_mwh.astype(float).resample("D").mean().dropna())
            ind[f"strom_{name}"] = (s, [("tag", LAG_SOFORT)]); ind[f"strom_{name}_d1"] = (diff_lueckenlos(s, 1), [("tag", LAG_SOFORT)])
        elif quelle == "energie" and name.startswith("erzeugung"):
            d["t"] = pd.to_datetime(d.zeit_utc.str.replace("Z", ""))
            tag = bis(d.set_index("t").apply(pd.to_numeric, errors="coerce")).resample("D").mean()
            for c in [c for c in tag.columns if any(w in c.lower() for w in ("wind", "solar", "load", "last"))]:
                ind[f"strom_{name}_{c.lower().replace(' ', '_')[:20]}"] = (tag[c].dropna(), [("tag", LAG_SOFORT)])
        elif quelle == "wiki":
            s = bis(d.set_index(pd.to_datetime(d.datum)).aufrufe.astype(float))
            ind[f"wiki_{name}_spike"] = (np.log1p(s) - np.log1p(s).rolling(28, min_periods=20).median(), [("tag", LAG_FRED)])

def lade_vertrag(basis, manifest_rel, praefix_, kurz):
    n_ok = 0
    try:
        mn = json.load(open(lade(manifest_rel, basis)))
    except Exception as e:
        log(f"{manifest_rel} nicht lesbar: {e}"); aus(f"{kurz}:(Manifest)", f"Manifest nicht lesbar: {str(e)[:80]}"); return 0
    for k, v in mn.get("reihen", {}).items():
        # Ergänzung zu E29 (6.10.2026, Reto: «weiter gerne»): Ein Abruffehler sperrt eine Reihe nicht mehr, wenn ihre Datei
        # vorliegt. Der Scout lässt bei einem fehlgeschlagenen Abruf die bisherige Datei unverändert; die Werte bis zum
        # Stichtag ändern sich dadurch nicht. Alle Prüfungen an der Datei unten bleiben. Ohne Datei bleibt die Reihe gesperrt.
        if not v.get("datei") or v.get("status", "aktiv") != "aktiv" or f"{kurz}:{k}" in AUSSCHLUSS:
            if v.get("status", "aktiv") == "aktiv" or f"{kurz}:{k}" in AUSSCHLUSS:   # ruhende Reihen (E8) sind planmässig nicht im Suchraum
                aus(f"{kurz}:{k}", "gesperrt (korrekturen_neu.json)" if f"{kurz}:{k}" in AUSSCHLUSS else
                    "Feld fehler im Manifest, keine Datei" if v.get("fehler") else "keine Datei")
            continue
        if v.get("fehler"):
            ABRUFFEHLER.append({"reihe": f"{kurz}:{k}", "fehler": str(v.get("fehler"))[:120], "letzter_wert": v.get("letzte")})
        try:
            d = pd.read_csv(lade(v["datei"].replace("data/", "", 1), basis))
            x = pd.Series(pd.to_numeric(d.wert, errors="coerce").values, index=pd.to_datetime(d.datum)).dropna().sort_index()
            x = korrigieren(f"{kurz}:{k}", bis(x[~x.index.duplicated(keep="last")]))
            x = erst_ab(f"{kurz}:{k}", x)   # Ergänzung zu E30 (Vorschlag 32): Werte vor dem Einführungstag weglassen
            if len(x) < 500 or x.index[0] > pd.Timestamp("2015-12-31") or x.index.to_series().diff().dt.days.median() > 3:
                aus(f"{kurz}:{k}", "weniger als 500 Werte bis zum Stichtag" if len(x) < 500 else
                    "Beginn nach 2015" if x.index[0] > pd.Timestamp("2015-12-31") else "nicht täglich (Abstand über 3 Tage)")
                continue
            r = regeln_fuer(f"{kurz}:{k}", 1 + int(VERFUEGBAR.get(f"{kurz}:{k}", v.get("verfuegbar_nach_tagen", 1))))
            basen[f"{kurz}:{k}"] = (x, r)
            varianten(praefix_ + k.replace(":", "_"), x, r, quelle=f"{kurz}:{k.split(':')[0]}", grund=(f"{kurz}:{k}",))
            n_ok += 1
        except Exception as e:
            log(f"{praefix_}{k}: {e}"); aus(f"{kurz}:{k}", f"Lesefehler: {str(e)[:80]}")
    return n_ok

N_NEU = lade_vertrag(BASIS_N, "neu/manifest_neu.json", "neu_", "neu") if BASIS_N else 0
N_SEC = lade_vertrag(BASIS, "sec/manifest_sec.json", "sec_", "sec")
log(f"Korrekturen Scout-Kalender: {N_KORR} Werte geändert; Fristen angepasst: {len(VERFUEGBAR) + len(VERFUEGBAR_KAL)}; gesperrt: {len(AUSSCHLUSS)} (korrekturen_neu.json)")
_ea_ohne = sorted(set(ERST_AB) - set(ERST_AB_WIRKUNG))
log(f"Einführungstage (E30, Vorschlag 32): {len(ERST_AB_WIRKUNG)} Reihen ab Einführungstag, "
    f"{sum(w['werte_weggelassen'] for w in ERST_AB_WIRKUNG.values())} frühere Werte weggelassen"
    + (f"; ohne geladene Reihe: {', '.join(_ea_ohne)}" if _ea_ohne else ""))

N_PAARE = 0
if os.path.exists(PAARE):
    for ln in open(PAARE, encoding="utf-8"):
        ln = ln.split("#", 1)[0].strip()
        if not ln:
            continue
        name, a, b, art = [t.strip() for t in ln.split(";")[:4]]
        if a not in basen or b not in basen:
            aus(f"paar:{name}", "Grundreihe fehlt: " + ", ".join(k for k in (a, b) if k not in basen)); continue
        (xa, ra), (xb, rb) = basen[a], basen[b]
        j = pd.concat([xa, xb], axis=1, join="inner").dropna()
        if art == "logratio":
            j = j[(j.iloc[:, 0] > 0) & (j.iloc[:, 1] > 0)]
            s = np.log(j.iloc[:, 0]) - np.log(j.iloc[:, 1])
        else:
            s = j.iloc[:, 0] - j.iloc[:, 1]
        if len(s) >= 500:
            varianten(f"paar_{name}", s, ra + rb, quelle=f"paar:{name}", grund=(a, b)); N_PAARE += 1

N_INDIZES, INDIZES = 0, {}
if os.path.exists(MECHANISMEN):
    for ln in open(MECHANISMEN, encoding="utf-8"):
        ln = ln.split("#", 1)[0].strip()
        if not ln:
            continue
        name, komp = [t.strip() for t in ln.split(";")[:2]]
        zs, regeln, genutzt = [], [], []
        soll = [k.strip() for k in komp.split(",") if k.strip()]
        fehlt = [k for k in soll if k.lstrip("+-") not in basen]
        INDIZES_SOLL_IST[name] = {"soll": soll, "fehlt": fehlt, "gesperrt": bool(fehlt)}
        if fehlt:
            # V3.11 (E29, ändert E20): fehlt eine festgelegte Komponente, ist der Index gesperrt – er wird nicht mehr still
            # aus dem Rest gebildet (sonst würde ein anderer Mechanismus geprüft als benannt).
            aus(f"index:{name}", "gesperrt, Komponente fehlt: " + ", ".join(fehlt)); continue
        for k in soll:
            vz, key = (-1.0 if k[0] == "-" else 1.0), k.lstrip("+-")
            x, r = basen[key]
            m = x.rolling(252, min_periods=150)
            zs.append((vz * ((x - m.mean()) / m.std()).where(fenster_ok(x.index))).rename(key)); regeln += r; genutzt.append(k)
        if len(zs) < 2:
            aus(f"index:{name}", "weniger als 2 Komponenten"); continue
        j = pd.concat(zs, axis=1, sort=True)
        mind = max(2, int(np.ceil(len(zs) / 2)))
        s = j.mean(axis=1).where(j.notna().sum(axis=1) >= mind).dropna()
        if len(s) >= 500:
            varianten(f"idx_{name}", s, regeln, quelle=f"index:{name}", grund=tuple(k.lstrip("+-") for k in soll)); N_INDIZES += 1; INDIZES[name] = genutzt

BTC_SHA = None
try:
    btc_p = os.path.join(CACHE, "btc.csv")
    if not os.path.exists(btc_p):
        _btc_url = "https://raw.githubusercontent.com/ff137/bitstamp-btcusd-minute-data/main/data/updates/btcusd_bitstamp_1min_latest.csv"
        if STAND is not None:   # V3.18 E9: auch Bitcoin aus dem eingefrorenen Stand
            STAND.bereitstellen("btc.csv", lambda: _holen(_btc_url), btc_p)
        else:
            urllib.request.urlretrieve(_btc_url, btc_p)
    BTC_SHA = hashlib.sha256(open(btc_p, "rb").read()).hexdigest()[:16]
    b = pd.read_csv(btc_p); b.index = pd.to_datetime(b.timestamp, unit="s")
    bd = bis(b.close.resample("D").last().dropna())
    if len(bd):
        ind["btc_r1"] = (100 * bd.pct_change(), [("tag", LAG_SOFORT)]); ind["btc_r7"] = (100 * bd.pct_change(7), [("tag", LAG_SOFORT)])
    else:
        log("Bitcoin: Datei enthält keine Werte bis zum Stichtag (nicht verfügbar)")
        aus("bitcoin:btcusd", "nicht verfügbar: Datei enthält keine Werte bis zum Stichtag (beginnt später)")
except Exception as e:
    log("BTC übersprungen:", e); aus("bitcoin:btcusd", f"nicht verfügbar: {str(e)[:80]}")

DATENMANGEL = datenmangel_pruefen()
MANGEL_NAMEN = sorted(n for n, g in HERKUNFT.items() if any(k in DATENMANGEL for k in g))
def hat_datenmangel(indikator):
    for suf in ("_stand", "_d1", "_d5", "_d20", "_z252"):
        if indikator.endswith(suf):
            indikator = indikator[:-len(suf)]; break
    return indikator in _MANGEL_SET
_MANGEL_SET = set(MANGEL_NAMEN)
log(f"Datenmangel: {len(DATENMANGEL)} Grundreihen, {len(MANGEL_NAMEN)} Reihen samt Paaren und Indizes; gesperrte Indizes: "
    f"{sum(1 for v in INDIZES_SOLL_IST.values() if v['gesperrt'])}; Reihen mit gesperrten Abständen: {len(LUECKEN)}")

# ---- V3.12 (E30, 5.10.2026): explorative Grundreihen. Sie bleiben im Suchraum, sind gekennzeichnet und können kein
# Finalist werden – ebenso alles, was aus ihnen gebildet ist (Paare, Indizes). Die Liste steht in explorativ.json und
# gilt nur mit Freigabe von Reto; fehlt die Datei, ist keine Reihe explorativ. An Renditen, Hürden und Bausteinen ändert
# die Kennzeichnung nichts.
EXPLORATIV_REGELN, EXPLORATIV = {}, {}
_ep = os.path.join(os.path.dirname(os.path.abspath(__file__)), "explorativ.json")
if os.path.exists(_ep):
    EXPLORATIV_REGELN = json.load(open(_ep, encoding="utf-8"))
def explorativ_grund(schluessel):
    """Grund, warum eine Grundreihe explorativ ist, sonst None."""
    r = EXPLORATIV_REGELN
    if schluessel in r.get("schluessel", {}):
        return r["schluessel"][schluessel]
    for p_, g_ in r.get("praefixe", {}).items():
        if schluessel.startswith(p_):
            return g_
    for m_, g_ in r.get("muster", {}).items():
        if re.search(m_, schluessel):
            return g_
    return None
EXPLORATIV = {k: g for k in basen for g in [explorativ_grund(k)] if g}
EXPLORATIV_NAMEN = sorted(n for n, g in HERKUNFT.items() if any(k in EXPLORATIV for k in g))
_EXPLORATIV_SET = set(EXPLORATIV_NAMEN)
def _grundname(indikator):
    for suf in ("_stand", "_d1", "_d5", "_d20", "_z252"):
        if indikator.endswith(suf):
            return indikator[:-len(suf)]
    return indikator
def ist_explorativ(indikator):
    return _grundname(indikator) in _EXPLORATIV_SET
def bestaetigungsfaehig(indikator):
    """E27/E30: weder explorativ noch mit Datenmangel. Reihen ohne Herkunftseintrag (Strom, Wetter, Wikipedia, Bitcoin)
    haben keine Grundreihe in der Liste und gelten als bestätigungsfähig, solange der Datenaudit nichts anderes festhält."""
    g = _grundname(indikator)
    return g not in _EXPLORATIV_SET and g not in _MANGEL_SET
log(f"Explorativ (E30): {len(EXPLORATIV)} Grundreihen, {len(EXPLORATIV_NAMEN)} Reihen samt Paaren und Indizes")

# ================================================================== Ereignisse und Einstieg (einmal je Lauf)
def ereignisse(x, art, ist_ereignis=False):
    x = x.dropna()
    if ist_ereignis:
        return x.index[(x == 1).values]
    fw = x.shift(1).rolling(252, min_periods=150)
    if art == "hoch":   m = x > fw.quantile(0.95)
    elif art == "tief": m = x < fw.quantile(0.05)
    else:
        dx = diff_lueckenlos(x, 1); sd = dx.shift(1).rolling(252, min_periods=150).std()   # V3.11 (E29): kein Sprung über eine Lücke
        m = (dx > 3 * sd) if art == "sprung_auf" else (dx < -3 * sd)
    m = m.fillna(False).values & fenster_ok(x.index, 253)   # V3.11 (E29): Schwelle nur aus einem Fenster ohne grössere Lücke
    return x.index[m]

def einstieg(kal, tage, regeln):
    tage = pd.DatetimeIndex(tage)
    basis = kal.searchsorted(tage, side="right")
    pos = np.zeros(len(tage), dtype=int)
    for r in regeln:
        if r[0] == "tag":
            p = basis + (r[1] - 1)
        elif r[0] == "kal":
            p = kal.searchsorted(tage + pd.to_timedelta(int(r[1]), unit="D"), side="right")
        elif r[0] == "h10":          # Montag nach der Beobachtungswoche, +2 Handelstage Puffer (Feiertage)
            montag = tage + pd.to_timedelta(7 - tage.weekday, unit="D")
            p = np.where(tage < pd.Timestamp("2009-01-01"), basis + 1, kal.searchsorted(montag, side="right") + 2)
        elif r[0] == "eia":          # nächster Mittwoch nach der Beobachtung, +1 Handelstag Puffer
            tage_bis = np.array((2 - tage.weekday) % 7)
            tage_bis[tage_bis == 0] = 7
            mittwoch = tage + pd.to_timedelta(tage_bis, unit="D")
            p = kal.searchsorted(mittwoch, side="right") + 1
        pos = np.maximum(pos, p)
    pos[basis < 1] = -1
    return pos

def entclustern(pos, abstand):
    out, letzte = [], -10**9
    for p in np.sort(pos):
        if p - letzte >= abstand:
            out.append(p); letzte = p
    return np.array(out, dtype=int)

def ereignis_tabelle():
    """Einmal je Lauf: je Indikator, Extremtyp und Familie die Einstiegsindizes, Laufzeit und Mittelpunkt.
    Vorschlag 34 (Wiederholbarkeit, Kontrolllauf 14.12.2026): Indikatoren in fester Reihenfolge nach Namen, nicht in der
    Ladefolge der Manifeste. Davon hängen die Reihenfolge der Kandidaten (Ergebnis-Prüfsumme) und die 40 Fälle der
    Kalibrierung ab (Ziehung nach Position); die Werte der Kandidaten hängen nicht davon ab."""
    tab = []
    for iname, (x, regeln) in sorted(ind.items(), key=lambda kv: kv[0]):
        x = x.dropna()
        if len(x) < 160:
            continue
        start = x.index[0] if iname in EREIGNIS else x.index[min(150, len(x) - 1)]
        for art in (("hoch",) if iname in EREIGNIS else ("hoch", "tief", "sprung_auf", "sprung_ab")):
            tage = ereignisse(x, art, iname in EREIGNIS)
            if len(tage) < N_MIN:
                continue
            for fam, f in FAM.items():
                if fam == "L" and x.index[0] >= L_BEGINN_VOR:
                    continue
                kal = f["kal"]; lo = int(kal.searchsorted(start))
                hi = min(f["ende"], int(kal.searchsorted(x.index[-1], side="right")) + 10)   # Laufzeit des Indikators
                if hi - lo <= 504:
                    continue
                pos = einstieg(kal, tage, regeln)
                pos = pos[(pos >= lo) & (pos < hi)]
                if len(pos) >= 10:
                    tab.append(dict(indikator=iname, art=art, fam=fam, pos=pos, lo=lo, hi=hi, mitte=(lo + hi) // 2))
    return tab

def auswerten(f, P, mr, e, z, h):
    pos = entclustern(e["pos"], max(10, h))
    pos = pos[pos + f["rand"](h) < e["hi"]]
    werte = mr[(z, h)][pos]; ok = ~np.isnan(werte); pos, werte = pos[ok], werte[ok]
    n = len(werte)
    if n < 10:
        return None
    ref = fenster(P, f, z, h, e["lo"], e["hi"])
    if ref is None:
        return None
    mu0, sd0 = ref; mu = werte.mean()
    t = (mu - mu0) / (max(sd0, werte.std(ddof=1)) / np.sqrt(n))
    def th(w, r):
        if len(w) < 3 or r is None:
            return 0.0
        return (w.mean() - r[0]) / (max(r[1], w.std(ddof=1)) / np.sqrt(len(w)))
    erst = pos + f["rand"](h) < e["mitte"]; zweit = pos >= e["mitte"]
    r2 = fenster(P, f, z, h, e["mitte"], e["hi"])
    t1 = th(werte[erst], fenster(P, f, z, h, e["lo"], e["mitte"]))
    t2 = th(werte[zweit], r2)
    w1, w2 = werte[erst], werte[zweit]
    return dict(n=n, mu=mu, mu0=mu0, sd0=sd0, t=t, t_klassisch=(mu - mu0) / (sd0 / np.sqrt(n)), t1=t1, t2=t2,
                n1=int(len(w1)), n2=int(len(w2)), mu1=float(w1.mean()) if len(w1) else np.nan,
                mu2=float(w2.mean()) if len(w2) else np.nan, _r2=r2, _mitte=e["mitte"],
                lo=e["lo"], hi=e["hi"], _pos=pos)

def suchlauf(tab, mrs):
    """mrs: {fam: (mr, P)}. Gleiche Ereignisse, ggf. rotierte Renditen."""
    zeilen = []
    for e in tab:
        f = FAM[e["fam"]]; mr, P = mrs[e["fam"]]
        for z in f["ziele"]:
            for h in HORIZONTE:
                r = auswerten(f, P, mr, e, z, h)
                if r:
                    zeilen.append(dict(familie=e["fam"], indikator=e["indikator"], art=e["art"], ziel=z, h=h, **r))
    return pd.DataFrame(zeilen)

def rotiert(fam, rng):
    f = FAM[fam]; n = f["ende"]
    o = int(rng.integers(252 // 5, (n - 252) // 5)) * 5
    mr = {k: np.roll(a, o) for k, a in f["mr"].items()}
    return mr, praefix(mr), o

def filtern(df, t_min):
    df = df.copy()
    rich = np.sign(df.t)
    df["f_t"] = df.t.abs() >= t_min
    df["f_kosten"] = rich * df.mu >= KOSTEN
    df["f_n"] = df.n >= N_MIN
    df["f_stabil"] = (np.sign(df.t1) == rich) & (np.sign(df.t2) == rich) & (df.t1.abs() >= T_HAELFTE) & (df.t2.abs() >= T_HAELFTE)
    df["alle"] = df.f_t & df.f_kosten & df.f_n & df.f_stabil
    df["vor"] = (df.t.abs() >= T_VOR) & df.f_kosten & df.f_n & df.f_stabil
    return df

def f5_rotation_zn(a, pos, mu, rng):
    """Rotationstest im gültigen Datenbereich des Ziels (V3.10.1, 2.10.2026, Astra-Befund 3): verschoben wird nur
    innerhalb der Spanne mit Kursen. Rotationen, in denen weniger als 80% der Ereignisse einen Wert haben, sind kein
    Vergleichsfall und zählen weder im Zähler noch im Nenner. Gibt (k, n) zurück: k Rotationen mindestens so gut wie
    echt, n gültige Rotationen; (None, None) = nicht prüfbar. V3.11 (E28): Zähler und Nenner werden gespeichert,
    damit kein gerundeter p-Wert je wieder Recheneingabe wird; p = (k + 1) / (n + 1) wie bisher."""
    ok = np.flatnonzero(~np.isnan(a))
    if len(ok) < 504 or len(pos) == 0:
        return None, None
    g0 = int(ok[0]); m = int(ok[-1]) + 1 - g0
    hi = (m - 252) // 5
    if hi <= 252 // 5:
        return None, None
    offs = rng.integers(252 // 5, hi, size=N_F5) * 5
    w = a[g0 + (pos[None, :] - g0 - offs[:, None]) % m]
    gueltig = (~np.isnan(w)).sum(axis=1) >= max(3, int(np.ceil(0.8 * len(pos))))
    if int(gueltig.sum()) < 200:
        return None, None
    sims = np.nanmean(w[gueltig], axis=1)
    return int(np.sum(sims >= mu)), int(gueltig.sum())

def f5_rotation(a, pos, mu, rng):
    """p = (k + 1) / (n + 1); zu wenige Vergleichsfälle: p = 1 (nicht prüfbar)."""
    k, n = f5_rotation_zn(a, pos, mu, rng)
    return 1.0 if n is None else float((k + 1) / (n + 1))

def auswahl(df, t_min, mrs, rng):
    df = filtern(df, t_min)
    ueber = df[df.vor & (df.t > 0)].sort_values("t", ascending=False).copy()
    pz, tb, tohne, tv, nv = [], [], [], [], []
    for _, r in ueber.iterrows():
        f = FAM[r.familie]; mr, _ = mrs[r.familie]; a = mr[(r.ziel, int(r.h))]; pos = r._pos
        pz.append(f5_rotation(a, pos, r.mu, rng))
        w = a[pos]
        w2 = np.delete(w, np.argmax(w))
        tohne.append(float((w2.mean() - r.mu0) / (max(r.sd0, np.std(w2, ddof=1)) / np.sqrt(len(w2)))))
        if r.familie == "S":
            v = np.array([p in VERDACHT_POS.get(r.ziel, set()) for p in pos])
            nv.append(int(v.sum()))
            wv = w[~v]
            tv.append(float((wv.mean() - r.mu0) / (max(r.sd0, np.std(wv, ddof=1)) / np.sqrt(len(wv)))) if len(wv) > 2 else np.nan)
        else:
            nv.append(0); tv.append(float(r.t))
        t_etf = np.nan
        if r.familie == "L":
            m = df[(df.familie == "S") & (df.indikator == r.indikator) & (df.art == r.art) & (df.ziel == FF_ZIELE[r.ziel[3:]]) & (df.h == r.h)]
            if len(m) and m.n.iloc[0] >= N_MIN and m.mu.iloc[0] >= KOSTEN:
                t_etf = float(m.t.iloc[0])
        tb.append(t_etf)
    ueber["placebo_p"] = pz; ueber["t_bestaetigung_etf"] = tb; ueber["t_ohne_bestes"] = tohne
    ueber["n_verdacht"] = nv; ueber["t_ohne_verdacht"] = tv; ueber["mu_netto"] = ueber.mu - KOSTEN
    if len(ueber) == 0:
        return df, ueber, ueber, ueber
    kern = ueber.alle & (ueber.placebo_p < 0.01) & ((ueber.n_verdacht == 0) | (ueber.t_ohne_verdacht >= t_min))
    best = (ueber.familie == "S") | (ueber.t_bestaetigung_etf >= T_BEST)
    return df, ueber, ueber[kern & best], ueber[kern & ~best]

def vorfilter_a(df):
    """Vorfilter eines Bausteins ohne die t-Hürde (für das Placebo-Maximum der Hürde A)."""
    rich = np.sign(df.t)
    stabil = (np.sign(df.t1) == rich) & (np.sign(df.t2) == rich) & (df.t1.abs() >= T_HAELFTE) & (df.t2.abs() >= T_HAELFTE)
    return (df.t > 0) & (df.mu >= KOSTEN) & (df.n >= N_MIN) & stabil

def max_t_a(df):
    v = df[vorfilter_a(df)]
    return float(v.t.max()) if len(v) else 0.0

def huerde_c():
    from statistics import NormalDist
    return NormalDist().inv_cdf(1 - ALPHA_C / K_C)

T_C = huerde_c()

def stufe1(df):
    """Auswahl nur mit Daten der ersten Hälfte (und Ereigniszahlen): die besten K_C nach t1."""
    e = df[(df.familie == "S") & (df.t1 > 0) & (df.n1 >= N_HAELFTE) & (df.mu1 >= KOSTEN)]
    return e.sort_values("t1", ascending=False).head(K_C)

def route_c(df, mrs, rng):
    """Bestätigung der Stufe-1-Auswahl in der zweiten Hälfte, mit F5 und Verdachtstagen."""
    s1 = stufe1(df)
    ok = s1[(s1.t2 >= T_C) & (s1.n2 >= N_HAELFTE) & (s1.mu2 >= KOSTEN)].copy()
    rows = []
    for _, r in ok.iterrows():
        mr, _ = mrs["S"]; a = mr[(r.ziel, int(r.h))]; pos = r._pos
        p5 = f5_rotation(a, pos, r.mu, rng)
        zweit = pos >= r._mitte
        v = np.array([p in VERDACHT_POS.get(r.ziel, set()) for p in pos]) & zweit
        wv = a[pos[zweit & ~v]]
        m2, sd2 = r._r2 if r._r2 is not None else (np.nan, np.nan)
        t2v = float((wv.mean() - m2) / (max(sd2, np.std(wv, ddof=1)) / np.sqrt(len(wv)))) if len(wv) > 2 else np.nan
        if p5 < 0.01 and (v.sum() == 0 or t2v >= T_C):
            d = r.to_dict(); d.update(placebo_p=p5, n_verdacht=int(v.sum()), t_ohne_verdacht=t2v, route="C"); rows.append(d)
    return pd.DataFrame(rows), s1

def vereinigung(a, c):
    """Bausteine aus A und C, jeder Kandidat einmal (A hat Vorrang in der Anzeige)."""
    a = a.assign(route="A") if len(a) else a
    if not len(c):
        return a
    if not len(a):
        return c
    k = ["familie", "indikator", "art", "ziel", "h"]
    c2 = c[~c.set_index(k).index.isin(a.set_index(k).index)]
    return pd.concat([a, c2], ignore_index=True)

def sichern(df):
    """Placebo: was die Auswahl mit einer Hürde ab T_BODEN noch braucht (Kandidaten und ETF-Bestätigungen)."""
    v = df[vorfilter_a(df) & (df.t >= T_BODEN)]
    if "L" in set(v.familie):
        l = v[v.familie == "L"]
        s = df[(df.familie == "S") & df.indikator.isin(set(l.indikator)) & (df.t >= T_BEST)]
        v = pd.concat([v, s])
    return v

SPALTEN = ["familie", "indikator", "art", "ziel", "h", "n", "mu", "mu_netto", "mu0", "t", "t_klassisch", "t1", "t2"]
ZUSATZ = ["placebo_p", "t_bestaetigung_etf", "t_ohne_bestes", "n_verdacht", "t_ohne_verdacht"]
ZUSATZ_C = ["n1", "n2", "mu1", "mu2", "placebo_p", "n_verdacht", "t_ohne_verdacht", "route"]

def eingaben_schreiben():
    """V3.17 §4 (E9 neu): Prüfsummen der massgeblichen Eingaben der Discovery, je Teil und gesamt, nach eingabe.json.
    Alle Teile sind bereits am Stichtag gekürzt (Familie S 31.12.2020, Familie L 31.12.2000). Neue Kurse ab 2021 ändern sie nicht."""
    from eingabe import pruefsumme
    _g = globals()
    # Kurse: Rohkurse (Open, Close) bis zum Stichtag und die Sprünge des Anpassungsfaktors. Angepasste Kurse werden bei jeder
    # Ausschüttung rückwirkend mit einem festen Faktor neu skaliert; das ändert weder Rohkurse noch Faktorsprünge, also keinen
    # Lauf. Die daraus abgeleiteten Renditen (BR, FAM S mr) sind dadurch bestimmt und werden nicht zusätzlich gehasht.
    teile = {"kurse": pruefsumme(ROH_KURSE)}
    for name in ("ind", "EREIGNIS", "KAL", "VERDACHT_POS", "ZIELE", "QUELLE", "HERKUNFT", "LUECKEN",
                 "EXPLORATIV", "EXPLORATIV_NAMEN", "KORREKTUREN", "VERFUEGBAR",
                 "VERFUEGBAR_KAL", "AUSSCHLUSS", "ERST_AB", "KUM_VORHER", "N_PLACEBO", "KALIBRIERUNG", "LANGZEIT"):
        if name in _g:
            teile[name] = pruefsumme(_g[name])
    # Datenmangel und Ausschlüsse wirken nur über die Zugehörigkeit (welche Reihe); ihre Kennzahlen wachsen täglich mit.
    teile["DATENMANGEL"] = pruefsumme(sorted(DATENMANGEL))
    teile["AUSGESCHLOSSEN"] = pruefsumme(sorted({a_["reihe"] for a_ in AUSGESCHLOSSEN}))
    teile["FAM"] = pruefsumme({fam: {k: v for k, v in f.items() if not callable(v) and not (fam == "S" and k == "mr")}
                              for fam, f in FAM.items()})
    teile["umgebung"] = pruefsumme({"numpy": np.__version__, "pandas": pd.__version__, "python": sys.version.split()[0]})
    gesamt = pruefsumme(teile)
    if os.environ.get("PS_EINGABE_DETAIL") == "1":   # Diagnose: Prüfsumme je Indikator
        json.dump({k: pruefsumme(v) for k, v in ind.items()}, open("eingabe_ind.json", "w"), indent=0)
    json.dump({"eingabe_hash": gesamt, "teile": teile, "methode": METHODE, "stichtag": str(STICHTAG.date())},
              open("eingabe.json", "w"), indent=1)
    log(f"Eingabe-Prüfsumme (V3.17, E9): {gesamt}")
    if STAND is not None and STAND.aufrufe:   # V3.18 E9: Bericht des Durchgangs, der die Dateien bereitgestellt hat
        b = STAND.abschliessen()
        json.dump(b, open("discovery_bericht.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        log(f"Discovery-Stand (V3.18, E9): {b['dateien_n']} Dateien, neu eingefroren {b['neu_eingefroren_n']}, "
            f"nachgeführt {len(b['nachgefuehrt'])}, Revisionen im Spiegel {b['revisionen_n']} (nur Bericht)")
    return gesamt


def _speicher_kb(feld, datei="/proc/self/status"):
    """Vorschlag 37: Speicherangabe in KB aus /proc (z. B. MemAvailable); None, wenn nicht lesbar."""
    try:
        with open(datei) as f:
            for z in f:
                if z.startswith(feld + ":"):
                    return int(z.split()[1])
    except (OSError, ValueError, IndexError):
        pass
    return None


def prozesse():
    """Vorschlag 37 (29.12.2026): Höchstzahl der Prozesse für die Placebo-Suchläufe. PS_PROZESSE, sonst die verfügbaren
    Kerne (GitHub, öffentliches Repo: 4), höchstens 4; 1 = nacheinander wie bisher. Den Speicher prüft
    placebo_ergebnisse nach dem ersten Placebo. Die Zahl ändert nur die Rechenzeit, nie ein Ergebnis."""
    v = os.environ.get("PS_PROZESSE", "").strip()
    if v:
        return max(1, min(int(v), N_PLACEBO))
    try:
        kerne = len(os.sched_getaffinity(0))
    except AttributeError:
        kerne = os.cpu_count() or 1
    return max(1, min(4, kerne, N_PLACEBO))


def _gb(kb):
    return "?" if kb is None else f"{kb / 1048576:.1f}"


def _kind_start():
    """Vorschlag 37: Bei Speichermangel soll das Betriebssystem zuerst einen Placebo-Prozess beenden, nicht den
    Hauptprozess; dieser rechnet dann die fehlenden Placebos selbst (placebo_ergebnisse)."""
    try:
        with open("/proc/self/oom_score_adj", "w") as f:
            f.write("500")
    except OSError:
        pass


def _privat_kb():
    """Vorschlag 37: privater Speicher dieses Prozesses in KB (eigene und beim Schreiben kopierte Seiten)."""
    try:
        with open("/proc/self/smaps_rollup") as f:
            return sum(int(z.split()[1]) for z in f if z.startswith(("Private_Clean:", "Private_Dirty:")))
    except (OSError, ValueError, IndexError):
        return None


def _gemessen(rechnen, s):
    """Vorschlag 37: rechnen(s) in einer Kopie, dazu ihr höchster privater Speicher in KB (jede Sekunde gemessen)."""
    import threading
    spitze = [_privat_kb()]
    halt = threading.Event()

    def messen():
        while not halt.wait(1.0):
            v = _privat_kb()
            if v is not None and (spitze[0] is None or v > spitze[0]):
                spitze[0] = v
    t = threading.Thread(target=messen, daemon=True)
    t.start()
    try:
        r = rechnen(s)
    finally:
        halt.set()
        t.join()
    return r, spitze[0]


def _rechner():
    """Vorschlag 38: Bezeichnung des Prozessors (nur Auskunft zur Laufzeit); None, wenn nicht lesbar."""
    try:
        with open("/proc/cpuinfo") as f:
            for z in f:
                if z.startswith("model name"):
                    return z.split(":", 1)[1].strip()
    except OSError:
        pass
    return None


def placebo_ergebnisse(n, prozesse_n, rechnen, ablauf=None):
    """Vorschlag 37: Ergebnisse von rechnen(s) für s = 1 … n in fester Reihenfolge. Mit prozesse_n > 1 rechnet zuerst
    eine Kopie dieses Prozesses (fork) s = 1 und misst dabei ihren höchsten privaten Speicher; die übrigen rechnen so viele
    Kopien, wie der freie Speicher trägt (85% davon, je Kopie der gemessene Bedarf mit 25% Reserve), höchstens prozesse_n. Bricht eine
    Kopie ab (z. B. Speicher), rechnet der Hauptprozess die übrigen nacheinander. Die Zahl der Kopien ändert nur die
    Rechenzeit, nie ein Ergebnis. ablauf (Vorschlag 38): Wörterbuch für die Auskunft, was tatsächlich gerechnet hat."""
    fertig = 0
    ablauf = {} if ablauf is None else ablauf
    ablauf.update(hoechstens=prozesse_n, prozesse=1, kopie_gb=None, frei_gb=None, abbruch_nach=None)
    if prozesse_n > 1 and n > 1:
        import gc, multiprocessing
        from concurrent.futures import ProcessPoolExecutor
        from concurrent.futures.process import BrokenProcessPool
        kontext = multiprocessing.get_context("fork")
        gc.freeze()   # gemeinsame Daten in den Kopien nicht anfassen (spart Speicher); ohne Wirkung auf Ergebnisse
        try:
            with ProcessPoolExecutor(1, mp_context=kontext, initializer=_kind_start) as ex:
                r, kb = ex.submit(_gemessen, rechnen, 1).result()
            fertig = 1
            yield r
            frei = _speicher_kb("MemAvailable", "/proc/meminfo")
            k = prozesse_n if not (kb and frei) else max(1, min(prozesse_n, int(0.85 * frei / (1.25 * kb))))
            ablauf.update(prozesse=k, kopie_gb=None if kb is None else round(kb / 1048576, 2),
                          frei_gb=None if frei is None else round(frei / 1048576, 2))
            log(f"Vorschlag 37: ein Placebo braucht in einer Kopie {_gb(kb)} GB, frei {_gb(frei)} GB: "
                f"{k} Prozess(e) für die übrigen {n - 1}")
            if k > 1:
                with ProcessPoolExecutor(k, mp_context=kontext, initializer=_kind_start) as ex:
                    for r in ex.map(rechnen, range(2, n + 1)):
                        fertig += 1
                        yield r
        except BrokenProcessPool as e:
            ablauf["abbruch_nach"] = fertig
            log(f"Vorschlag 37: ein Placebo-Prozess brach nach {fertig} von {n} Placebos ab ({e}); der Rest folgt nacheinander")
        finally:
            gc.unfreeze()
    for s in range(fertig + 1, n + 1):
        yield rechnen(s)


def _placebo(s):
    """Ein Placebo-Suchlauf (Vorschlag 37). Zufall nur aus dem eigenen Start 1000 + s, die Daten werden nur gelesen:
    darum gleich, ob nacheinander oder in einem eigenen Prozess gerechnet. Schritte in derselben Reihenfolge wie bisher."""
    prng = np.random.default_rng(1000 + s)
    mrs = {fam: rotiert(fam, prng)[:2] for fam in FAM}
    d = suchlauf(tab, mrs)
    m_a = max_t_a(d)
    m_b = max_t_a(d[d.indikator.map(_BF)])   # V3.12 (E27b): Familie der bestätigungsfähigen Kandidaten
    c_p, _ = route_c(d, mrs, prng)
    return m_a, m_b, c_p, sichern(d), int(((d.t >= T_VOR) & vorfilter_a(d)).sum())


if __name__ == "__main__":
    t0 = time.time()
    eingaben_schreiben()
    if os.environ.get("PS_NUR_EINGABEHASH") == "1":
        sys.exit(0)
    tab = ereignis_tabelle()
    echte = {fam: (f["mr"], praefix(f["mr"])) for fam, f in FAM.items()}
    log(f"Methode {METHODE} | Familien {', '.join(FAM)} | Ziele S {len(ZIELE)} | Indikatoren {len(ind)} | Ereignisreihen {len(tab)} | Placebo {N_PLACEBO}")
    t_echt = time.time()
    roh = suchlauf(tab, echte)
    PLACEBO_ABLAUF = {"dauer_echt_min": round((time.time() - t_echt) / 60, 2)}   # Vorschlag 38: Auskunft zur Laufzeit
    REG = register_laden()
    kern = (roh.indikator + "|" + roh.art + "|" + roh.ziel + "|" + roh.h.astype(str))
    schluessel = (METHODE + "|" + kern).tolist()
    NEU = {k for k in schluessel if k not in REG}
    KUM = KUM_VORHER + len(NEU)
    T_BONF = huerde_kumulativ(KUM)                     # nur noch Bericht (M4: Hürde A aus den Placebos)
    with open("hypothesen.txt.gz", "wb") as fh:
        fh.write(gzip.compress("\n".join(sorted(REG | set(schluessel))).encode("utf-8"), mtime=0))
    log(f"{len(roh)} Kandidaten, {len(NEU)} neu; kumuliert {KUM} (Bonferroni t {T_BONF:.2f}, nur Bericht); Hürde C t2 >= {T_C:.2f}")
    # Placebos: bestes t (Hürde A), Route C vollständig, Kandidaten für die spätere Route-A-Auswahl sichern
    plac_max, plac_c, plac_sicher, plac_vor, plac_max_b = [], [], [], [], []
    _BF = {i: bestaetigungsfaehig(i) for i in ind}
    PROZESSE = prozesse()
    log(f"Placebo-Suchläufe: {N_PLACEBO}, bis zu {PROZESSE} Prozess(e) (Vorschlag 37)")
    t_plac = time.time()
    ergebnisse = placebo_ergebnisse(N_PLACEBO, PROZESSE, _placebo, PLACEBO_ABLAUF)
    for s, (m_a, m_b, c_p, sicher, vor) in enumerate(ergebnisse, start=1):
        plac_max.append(m_a)
        plac_max_b.append(m_b)
        plac_c.append(c_p)
        plac_sicher.append(sicher)
        plac_vor.append(vor)
        if s % 10 == 0 or s == N_PLACEBO:
            log(f"Placebo {s}/{N_PLACEBO}: bestes t Median {np.median(plac_max):.2f}, Maximum {max(plac_max):.2f}, Route C {sum(len(x) for x in plac_c)}")
    PLACEBO_ABLAUF.update(dauer_placebos_min=round((time.time() - t_plac) / 60, 1), kerne=os.cpu_count(), rechner=_rechner())
    log(f"Placebo-Ablauf (Vorschlag 38): {json.dumps(PLACEBO_ABLAUF, ensure_ascii=False)}")
    T_A = max(T_BODEN, float(np.quantile(plac_max, 1 - ALPHA_A))) if N_PLACEBO >= 40 else max(T_BODEN, T_BONF)
    T_MIN = T_A
    log(f"Hürde A (Placebo-Quantil {1 - ALPHA_A:.1%}, Boden {T_BODEN}): t >= {T_A:.2f}")
    rng = np.random.default_rng(20260925)
    echt, ueber, bst_a, hinweise = auswahl(roh, T_A, echte, rng)
    bst_c, s1_echt = route_c(roh, echte, rng)
    bausteine = vereinigung(bst_a, bst_c)
    echt["neu"] = [k in NEU for k in schluessel]
    plac_bst = []
    for s in range(1, N_PLACEBO + 1):                  # Route A auf den gesicherten Placebo-Kandidaten mit der Hürde T_A
        prng = np.random.default_rng(1000 + s)
        mrs = {fam: rotiert(fam, prng)[:2] for fam in FAM}
        v = plac_sicher[s - 1]
        _, _, p_a, _ = auswahl(v, T_A, mrs, np.random.default_rng(5000 + s)) if len(v) else (None, None, v, None)
        plac_bst.append(int(len(vereinigung(p_a, plac_c[s - 1]))))
    n_b = len(bausteine)
    p_lauf = (1 + sum(1 for x in plac_bst if x >= n_b)) / (N_PLACEBO + 1) if n_b >= 1 else 1.0
    zus = {
        "methode": METHODE,
        "kandidaten": int(len(echt)), "kandidaten_neu": int(len(NEU)),
        "kandidaten_bekannt": int(len(set(schluessel)) - len(NEU)),
        "kandidaten_kumuliert": int(KUM), "huerde_t": round(float(T_A), 2),
        "huerde_art": (f"A: {1 - ALPHA_A:.1%}-Quantil des besten Placebo-t je Lauf, mindestens {T_BODEN}" if N_PLACEBO >= 40
                       else f"Ersatz: Bonferroni, weil weniger als 40 Placebo-Läufe ({N_PLACEBO})"),
        "huerde_bonferroni_bericht": round(float(T_BONF), 2),
        "huerde_c_t2": round(float(T_C), 2), "route_c_auswahl_k": K_C,
        "route_c_stufe1": s1_echt[["indikator", "art", "ziel", "h", "n1", "mu1", "t1", "n2", "mu2", "t2"]].round(3).head(10).to_dict("records"),
        "kosten_pp_je_wechsel": KOSTEN, "kosten_teile": KOSTEN_TEILE,
        "indizes": INDIZES,
        "placebo_bestes_t_je_lauf": [round(x, 3) for x in plac_max],
        # V3.12 (E27b): ungerundet, damit kein gerundeter Wert je Recheneingabe wird (Astra-Gutachten 5, Vorschlag B)
        "placebo_bestes_t_je_lauf_roh": [float(x) for x in plac_max],
        "placebo_bestes_t_bestaetigungsfaehig_je_lauf_roh": [float(x) for x in plac_max_b],
        "score_e27_regel": "familienbereinigter p-Wert als Rang-Score, keine Wahrscheinlichkeit: (k + 1) / (B + 1), k = Placebo-Läufe, deren bestes t über ALLE Kandidaten der Suche mindestens so hoch ist wie das t des Kandidaten; B = Zahl der Placebo-Läufe. Die Familie wird nicht nachträglich verkleinert (E27b); die Maxima nur über bestätigungsfähige Kandidaten sind eine Zusatzangabe",
        "familien": {fam: int((echt.familie == fam).sum()) for fam in FAM},
        "echt_alle_filter_positiv": int((echt.alle & (echt.t > 0)).sum()),
        "echt_vorstufe_positiv": int(((echt.t >= T_VOR) & vorfilter_a(echt)).sum()),
        "echt_bestes_t": round(max_t_a(echt), 3),
        "placebo_laeufe": N_PLACEBO, "placebo_art": "Rotation der Renditen (gemeinsam, Vielfache von 5 Handelstagen)",
        "placebo_bausteine_je_lauf": plac_bst, "placebo_vorstufe_je_lauf": plac_vor,
        "fehlalarmrate": round(sum(1 for x in plac_bst if x) / max(N_PLACEBO, 1), 4),
        "p_lauf": round(p_lauf, 4), "fund": bool(n_b >= 1 and p_lauf <= 0.05),
        "echt_mehr_als_staerkster_placebo": bool(n_b > max(plac_bst or [0])),
        "datenpruefung_verdachtstage": {t: sorted(str(d.date()) for d in v) for t, v in VERDACHT.items() if v},
    }
    spalten_b = [c for c in SPALTEN + ZUSATZ + ["n1", "n2", "mu1", "mu2", "route"] if c in bausteine.columns] if n_b else []
    bausteine = bausteine.assign(mu_netto=bausteine.mu - KOSTEN) if n_b else bausteine
    zus["bausteine"] = bausteine[spalten_b].round(4).to_dict("records") if n_b else []
    zus["langzeit_hinweise"] = hinweise[SPALTEN + ZUSATZ].round(4).to_dict("records")
    top = echt[(echt.t > 0) & (echt.n >= N_MIN)].sort_values("t", ascending=False)
    top = top.assign(mu_netto=top.mu - KOSTEN)
    zus["staerkste_positive"] = top.head(10)[SPALTEN].round(3).to_dict("records")
    zus["staerkste_neue"] = top[top.neu].head(5)[SPALTEN].round(3).to_dict("records")
    zus["staerkste_indizes"] = top[top.indikator.str.startswith("idx_")].head(5)[SPALTEN].round(3).to_dict("records")
    zus["familie_l_ereignisse"] = {"median_n": float(echt[echt.familie == "L"].n.median()) if "L" in FAM else None,
                                   "kandidaten_n_ab_30": int(((echt.familie == "L") & (echt.n >= N_MIN)).sum())}
    # Kalibrierung: bekannter Effekt in 40 zufällige echte S-Kandidaten mit n >= 40 eingepflanzt; gefunden über A oder C
    if KALIBRIERUNG:
        krng = np.random.default_rng(777)
        pool = echt[(echt.familie == "S") & (echt.n >= 40)]
        auswahl_k = pool.iloc[krng.choice(len(pool), size=min(40, len(pool)), replace=False)] if len(pool) else pool
        grenze_t1 = float(s1_echt.t1.min()) if len(s1_echt) >= K_C else 0.0
        kal_erg = {}
        for faktor in (1.0, 2.0):
            treffer = treffer_a = treffer_c = 0
            for _, r in auswahl_k.iterrows():
                mr = dict(echte["S"][0]); a = mr[(r.ziel, int(r.h))].copy()
                a[r._pos] += faktor * EFFEKT[int(r.h)]
                mr[(r.ziel, int(r.h))] = a
                P = praefix({(r.ziel, int(r.h)): a})
                e = next(x for x in tab if x["indikator"] == r.indikator and x["art"] == r.art and x["fam"] == "S")
                rr = auswerten(FAM["S"], P, mr, e, r.ziel, int(r.h))
                if rr:
                    d1 = pd.DataFrame([dict(familie="S", indikator=r.indikator, art=r.art, ziel=r.ziel, h=int(r.h), **rr)])
                    _, _, b, _ = auswahl(d1, T_A, {"S": (mr, P)}, krng)
                    ca = len(b) > 0
                    cc = False
                    if rr["t1"] >= grenze_t1:
                        bc, _ = route_c(d1, {"S": (mr, P)}, krng)
                        cc = len(bc) > 0
                    treffer += int(ca or cc); treffer_a += int(ca); treffer_c += int(cc)
            kal_erg[f"effekt_x{faktor:g}"] = {"eingepflanzt_pp": {str(h): round(faktor * v, 2) for h, v in EFFEKT.items()},
                                             "tests": int(len(auswahl_k)), "gefunden": treffer,
                                             "gefunden_a": treffer_a, "gefunden_c": treffer_c,
                                             "trefferchance": round(treffer / max(len(auswahl_k), 1), 3)}
        zus["kalibrierung"] = kal_erg
    echt["quelle"] = echt.indikator.map(quelle_von)
    echt["datenmangel"] = echt.indikator.map(hat_datenmangel)
    echt["explorativ"] = echt.indikator.map(ist_explorativ)
    jq = {}
    for q, g in echt.groupby("quelle"):
        pos_ = g[(g.t > 0) & (g.n >= N_MIN)]
        jq[q] = {"kandidaten": int(len(g)), "vorstufe_positiv": int((g.vor & (g.t > 0)).sum()),
                 "max_t": round(float(pos_.t.max()), 2) if len(pos_) else None}
    zus["je_quelle"] = dict(sorted(jq.items()))
    zus["indikatoren_n"] = len(ind)
    zus["indikatoren"] = sorted(ind)
    zus["ziele"] = {fam: f["ziele"] for fam, f in FAM.items()}
    zus["paare"] = N_PAARE
    zus["indizes_n"] = N_INDIZES
    gruende = {}
    for a_ in AUSGESCHLOSSEN:
        g_ = a_["grund"].split(":")[0]; gruende[g_] = gruende.get(g_, 0) + 1
    zus["reihen_bericht"] = {
        "regel": "V3.11 E29: erwartete, vorhandene und ausgeschlossene Reihen je Lauf; ruhende Scout-Reihen (E8) sind planmässig nicht im Suchraum und hier nicht aufgeführt",
        "grundreihen_vorhanden": len(basen), "indikatoren": len(ind),
        "abruffehler_mit_datei_n": len(ABRUFFEHLER), "abruffehler_mit_datei": ABRUFFEHLER, "ausgeschlossen_n": len(AUSGESCHLOSSEN), "ausgeschlossen_je_grund": dict(sorted(gruende.items())), "ausgeschlossen": AUSGESCHLOSSEN,
        "indizes_soll_ist": INDIZES_SOLL_IST,
        "datenmangel_regel": f"Grundreihe mit mehr als {MANGEL_ANTEIL:.0%} fehlenden Solltagen in der Discovery oder einer Lücke ab {MANGEL_LUECKE} Solltagen; gilt auch für daraus gebildete Paare und Indizes; im Suchraum, aber kein Finalist (E27)",
        "datenmangel": DATENMANGEL, "datenmangel_reihen": MANGEL_NAMEN,
        "explorativ_regel": "E30: Grundreihen nach explorativ.json samt daraus gebildeten Paaren und Indizes; im Suchraum, gekennzeichnet, kein Finalist",
        "explorativ": EXPLORATIV, "explorativ_reihen": EXPLORATIV_NAMEN,
        "erst_ab_regel": "Ergänzung zu E30 (Vorschlag 32): Werte vor dem belegten Einführungstag nach korrekturen_neu.json (erst_ab) weggelassen; die Reihe bleibt mit den späteren Werten bestätigungsfähig",
        "erst_ab": ERST_AB_WIRKUNG,
        "luecken_regel": "Änderungen über k Beobachtungen nur bei höchstens k + Toleranz Solltagen (Werktagsreihen: Toleranz 1/2/3 für k 1/5/20 wegen Feiertagen; Kalendertagsreihen: 0); Fenster höchstens 10% + 3 Solltage länger als ihre Beobachtungszahl",
        "luecken_reihen_n": len(LUECKEN), "luecken_gesperrte_werte": dict(sorted(LUECKEN.items()))}
    zus["umgebung"] = {"numpy": np.__version__, "pandas": pd.__version__, "python": sys.version.split()[0], "btc_sha": BTC_SHA}
    zus["code_sha256"] = hashlib.sha256(open(os.path.abspath(__file__), "rb").read()).hexdigest()[:16]
    zus["placebo_ablauf"] = PLACEBO_ABLAUF   # Vorschlag 38: nur Auskunft, in keiner Prüfsumme
    zus["dauer_min"] = round((time.time() - t0) / 60, 1)
    json.dump(zus, open("suchlauf_zusammenfassung.json", "w"), indent=1)
    ue = ueber.copy()
    _pb = np.sort(np.asarray(plac_max, dtype=float))   # ursprüngliche, ganze Familie der Suche (Astra-Gutachten 6, G6-09: keine nachträglich verkleinerte Familie)
    ue["explorativ"] = ue.indikator.map(ist_explorativ); ue["datenmangel"] = ue.indikator.map(hat_datenmangel)
    _fae = ~(ue.explorativ | ue.datenmangel)
    ue["score_e27_zaehler"] = pd.array([int(len(_pb) - np.searchsorted(_pb, t, side="left")) + 1 if f else None for t, f in zip(ue.t, _fae)], dtype="Int64")
    ue["score_e27_nenner"] = pd.array([len(_pb) + 1 if f else None for f in _fae], dtype="Int64")   # ganze Zahlen (vorher «134.0»)
    ue["ereignisse"] = [";".join(str(FAM[r.familie]["kal"][p].date()) for p in r._pos) for _, r in ue.iterrows()]
    ue.drop(columns=[c for c in ("_pos", "_r2", "_mitte") if c in ue]).to_csv("suchlauf_ueberlebende.csv", index=False)
    echt.drop(columns=[c for c in ("_pos", "_r2", "_mitte") if c in echt]).round(4).to_csv("suchlauf_echt.csv.gz", index=False)
    log(json.dumps({k: v for k, v in zus.items() if k not in ("indikatoren", "je_quelle")}, indent=1))
