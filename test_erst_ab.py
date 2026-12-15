"""Tests zur Ergänzung zu E30 (Vorschlag 32, Gegenprüfung gp_2026-12-08_1): Werte vor dem Einführungstag weglassen.
Aufruf: python test_erst_ab.py (im Stammverzeichnis neben suchmaschine.py). Ohne Netz und ohne Marktdaten.
Die Funktion erst_ab wird aus suchmaschine.py gelesen (ast), damit der Test genau den Code prüft, der läuft."""
import ast, json, os, re
import pandas as pd

ROOT = os.path.dirname(os.path.abspath(__file__))
QUELLE = open(os.path.join(ROOT, "suchmaschine.py"), encoding="utf-8").read()
STICHTAG = pd.Timestamp("2020-12-31")


def ok(bed, name):
    assert bed, name
    print("ok ", name)


# 1 Funktion aus suchmaschine.py holen und in einem eigenen Namensraum ausführen
baum = ast.parse(QUELLE)
fn = [n for n in baum.body if isinstance(n, ast.FunctionDef) and n.name == "erst_ab"]
ok(len(fn) == 1, "suchmaschine.py definiert erst_ab genau einmal")
ns = {"pd": pd, "ERST_AB": {"neu:a:x": "2012-03-14"}, "ERST_AB_WIRKUNG": {}}
exec(compile(ast.Module(body=fn, type_ignores=[]), "erst_ab", "exec"), ns)
erst_ab = ns["erst_ab"]

idx = pd.to_datetime(["2012-03-12", "2012-03-13", "2012-03-14", "2012-03-15"])
x = pd.Series([1.0, 2.0, 3.0, 4.0], index=idx)
y = erst_ab("neu:a:x", x)
ok(list(y.index) == list(idx[2:]) and list(y.values) == [3.0, 4.0], "Werte vor dem Einführungstag weg, der Tag selbst bleibt")
ok(ns["ERST_AB_WIRKUNG"]["neu:a:x"] == {"ab": "2012-03-14", "werte_weggelassen": 2, "erster_wert_vorher": "2012-03-12"},
   "Wirkung je Reihe festgehalten (Datum, Zahl der weggelassenen Werte, erster Wert vorher)")
ok(list(x.values) == [1.0, 2.0, 3.0, 4.0], "Eingabe bleibt unverändert")
ok(erst_ab("neu:b:y", x) is x and "neu:b:y" not in ns["ERST_AB_WIRKUNG"], "Reihe ohne Eintrag unverändert und ohne Wirkung")
z = erst_ab("neu:a:x", pd.Series([], dtype=float, index=pd.DatetimeIndex([])))
ok(len(z) == 0 and ns["ERST_AB_WIRKUNG"]["neu:a:x"]["erster_wert_vorher"] is None, "leere Reihe ohne Fehler")
spaet = pd.Series([5.0], index=pd.to_datetime(["2013-01-02"]))
ok(erst_ab("neu:a:x", spaet).equals(spaet) and ns["ERST_AB_WIRKUNG"]["neu:a:x"]["werte_weggelassen"] == 0,
   "Reihe, die erst nach dem Einführungstag beginnt, bleibt gleich")

# 2 Anwendung in beiden Ladewegen, Konfiguration in der Eingabe-Prüfsumme, Bericht im Laufergebnis
ok(QUELLE.count("x = erst_ab(s, x)") == 1, "FRED-Reihen (main) laufen durch erst_ab")
ok(QUELLE.count('x = erst_ab(f"{kurz}:{k}", x)') == 1, "Scout- und SEC-Reihen (lade_vertrag) laufen durch erst_ab")
ok(QUELLE.find("x = erst_ab(s, x)") < QUELLE.find("if len(x) < 500 or (x.index.to_series().diff().dt.days.median() > 3):"),
   "FRED: Schnitt vor der Prüfung auf 500 Werte")
ok(re.search(r'"AUSSCHLUSS", "ERST_AB", "KUM_VORHER"', QUELLE) is not None, "ERST_AB zählt zur Eingabe-Prüfsumme")
ok('"erst_ab": ERST_AB_WIRKUNG' in QUELLE, "Wirkung steht im Laufergebnis (reihen_bericht)")

# 3 korrekturen_neu.json, Abschnitt erst_ab
kj = json.load(open(os.path.join(ROOT, "korrekturen_neu.json"), encoding="utf-8"))
ea = kj.get("erst_ab", {})
ok(len(ea) > 0, f"Abschnitt erst_ab vorhanden ({len(ea)} Reihen)")
for k, v in ea.items():
    ok(re.match(r"^(fred|neu|sec):", k) is not None, f"{k}: Schlüssel einer Grundreihe")
    d = pd.Timestamp(v["datum"])
    ok(str(d.date()) == v["datum"], f"{k}: Datum im Format JJJJ-MM-TT")
    ok(d <= STICHTAG, f"{k}: Einführung vor dem Stichtag (sonst ganz explorativ führen)")
    ok(all(str(v.get(f, "")).strip() for f in ("grund", "beleg", "freigabe")), f"{k}: Grund, Beleg und Freigabe vorhanden")
    ok("http" in v["beleg"], f"{k}: Beleg mit Adresse")

# 4 Keine Reihe zugleich geschnitten und explorativ (explorativ.json nach derselben Regel wie suchmaschine.explorativ_grund)
ej = json.load(open(os.path.join(ROOT, "explorativ.json"), encoding="utf-8"))
def explorativ(k):
    return (k in ej.get("schluessel", {}) or any(k.startswith(p) for p in ej.get("praefixe", {}))
            or any(re.search(m, k) for m in ej.get("muster", {})))
for k in ea:
    ok(not explorativ(k), f"{k}: nicht zugleich explorativ")
ok(explorativ("fred:DTWEXBGS"), "Dollarindex (Einführung 2019, nach Schnitt unter 500 Werte) ganz explorativ")

# 5 Vorschlag 33 (Gegenprüfung gp_2026-12-11_1): VXN, VXD, RVX am belegten Tag geschnitten; täglicher GPR ganz explorativ
soll = {"neu:fred_aktienvol_vxn_rvx_vxd:vxn": "2003-09-22", "neu:fred_aktienvol_vxn_rvx_vxd:vxd": "2005-04-25",
        "neu:fred_aktienvol_vxn_rvx_vxd:rvx": "2007-07-06"}
for k, d in soll.items():
    ok(ea.get(k, {}).get("datum") == d, f"{k}: Schnitt am {d}")
for r in ("gprd", "gprd_act", "gprd_threat"):
    ok(explorativ(f"neu:gpr_geopolitisches_risiko_taeglich:{r}"), f"täglicher GPR ({r}) ganz explorativ (Methode 2021, rückwirkend revidiert)")
print("alle Tests bestanden")
