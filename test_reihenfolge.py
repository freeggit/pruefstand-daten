"""Tests zu Vorschlag 34 (Wiederholbarkeit, Kontrolllauf 14.12.2026): Die Reihenfolge der Kandidaten darf nicht von der
Ladefolge der Manifeste abhängen. Aufruf: python test_reihenfolge.py (im Stammverzeichnis neben suchmaschine.py).
Ohne Netz und ohne Marktdaten. Die Funktion ereignis_tabelle wird aus suchmaschine.py gelesen (ast), damit der Test genau
den Code prüft, der läuft.
Dazu Vorschlag 38 (Gegenprüfung gp_2026-12-29_3): Der parallele Placebo-Weg (Vorschlag 37) gibt mit 1 und 2 Prozessen und
nach dem Abbruch einer Kopie dieselben Ergebnisse in derselben Reihenfolge."""
import ast, os, sys
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.abspath(__file__))
QUELLE = open(os.path.join(ROOT, "suchmaschine.py"), encoding="utf-8").read()


def ok(bed, name):
    assert bed, name
    print("ok ", name)


# 1 Quelle: ereignis_tabelle geht die Indikatoren nach Namen geordnet durch
baum = ast.parse(QUELLE)
fn = [n for n in baum.body if isinstance(n, ast.FunctionDef) and n.name == "ereignis_tabelle"]
ok(len(fn) == 1, "suchmaschine.py definiert ereignis_tabelle genau einmal")
teil = ast.get_source_segment(QUELLE, fn[0])
ok("for iname, (x, regeln) in sorted(ind.items(), key=lambda kv: kv[0]):" in teil,
   "ereignis_tabelle: Indikatoren nach Namen geordnet, nicht in der Ladefolge")
ok("for iname, (x, regeln) in ind.items():" not in teil, "keine Schleife mehr in der Ladefolge")
ok("for e in tab:" in QUELLE and "tab = ereignis_tabelle()" in QUELLE,
   "suchlauf folgt der Ereignistabelle (Reihenfolge der Kandidaten = Reihenfolge der Tabelle)")
ok("pool.iloc[krng.choice(len(pool)" in QUELLE, "Kalibrierung zieht nach Position (darum braucht sie eine feste Reihenfolge)")

# 2 Funktion mit kleinen Stellvertretern in zwei Ladefolgen ausführen: gleiche Tabelle
kal = pd.bdate_range("2000-01-03", periods=1500)


def reihe(seed):
    r = np.random.default_rng(seed)
    return pd.Series(r.normal(size=len(kal)).cumsum(), index=kal)


def ereignisse(x, art, ereignis):          # Stellvertreter: jeder 20. Tag, je Art verschoben
    versatz = {"hoch": 0, "tief": 5, "sprung_auf": 10, "sprung_ab": 15}[art]
    return x.index[200 + versatz::20]


def einstieg(kal_, tage, regeln):
    return np.asarray(kal_.searchsorted(tage), dtype=int) + 1


namen = ["wetter_basel_temp", "strom_erzeugung_ch_solar", "DGS10", "neu_cboe_skew_skew", "idx_zins", "paar_kurz_ch_us"]
daten = {n: (reihe(i), [("tag", 1)]) for i, n in enumerate(namen)}


def tabelle(reihenfolge):
    ns = {"np": np, "pd": pd, "ind": {n: daten[n] for n in reihenfolge}, "EREIGNIS": set(), "ereignisse": ereignisse,
          "einstieg": einstieg, "N_MIN": 5, "L_BEGINN_VOR": pd.Timestamp("2100-01-01"),
          "FAM": {"S": {"kal": kal, "ende": len(kal)}, "L": {"kal": kal, "ende": len(kal)}}}
    exec(compile(ast.Module(body=fn, type_ignores=[]), "ereignis_tabelle", "exec"), ns)
    return [(e["indikator"], e["art"], e["fam"], tuple(e["pos"][:3])) for e in ns["ereignis_tabelle"]()]


a = tabelle(namen)
b = tabelle(list(reversed(namen)))
c = tabelle(namen[2:] + namen[:2])
ok(len(a) == len(namen) * 4 * 2, f"alle Indikatoren, Arten und Familien in der Tabelle ({len(a)} Einträge)")
ok(a == b == c, "drei Ladefolgen ergeben dieselbe Tabelle in derselben Reihenfolge")
ok([t[0] for t in a] == sorted(t[0] for t in a), "Reihenfolge nach Namen der Indikatoren")

# 3 Vorschlag 38: paralleler Placebo-Weg. Die Funktionen kommen wie oben aus suchmaschine.py; gerechnet wird ein Stellvertreter.
HILFEN = ("log", "_speicher_kb", "_gb", "_kind_start", "_privat_kb", "_gemessen", "placebo_ergebnisse")
hf = [n for n in baum.body if isinstance(n, ast.FunctionDef) and n.name in HILFEN]
ok(sorted(n.name for n in hf) == sorted(HILFEN), "suchmaschine.py definiert die Funktionen des Placebo-Wegs genau einmal")
exec(compile(ast.Module(body=hf, type_ignores=[]), "placebo_weg", "exec"), globals())
HAUPT, ABBRUCH = os.getpid(), None


def stellvertreter(s):
    """Wie _placebo: Zufall nur aus dem eigenen Start 1000 + s. In einer Kopie bei s = ABBRUCH: Prozess endet sofort."""
    if s == ABBRUCH and os.getpid() != HAUPT:
        os._exit(1)
    d = pd.DataFrame({"t": np.random.default_rng(1000 + s).normal(size=500)})
    return float(d.t.max()), d[d.t > 2].copy(), os.getpid() != HAUPT


def gleich(x, y):
    return len(x) == len(y) and all(p[0] == q[0] and p[1].equals(q[1]) for p, q in zip(x, y))


N = 9
allein = list(placebo_ergebnisse(N, 1, stellvertreter))
ok(not any(r[2] for r in allein), "1 Prozess: alles im Hauptprozess, nacheinander")
ablauf = {}
zwei = list(placebo_ergebnisse(N, 2, stellvertreter, ablauf))
ok(gleich(allein, zwei), "2 Prozesse: gleiche Ergebnisse in derselben Reihenfolge")
ok(all(r[2] for r in zwei) and ablauf["prozesse"] == 2 and ablauf["abbruch_nach"] is None, "2 Prozesse: alle Placebos in Kopien gerechnet")
for ABBRUCH in (1, 4, N):
    ablauf = {}
    r = list(placebo_ergebnisse(N, 2, stellvertreter, ablauf))
    ok(gleich(allein, r) and ablauf["abbruch_nach"] is not None and ablauf["abbruch_nach"] < ABBRUCH,
       f"Abbruch einer Kopie bei Placebo {ABBRUCH}: gleiche Ergebnisse, der Rest im Hauptprozess")
ok("ergebnisse = placebo_ergebnisse(N_PLACEBO, PROZESSE, _placebo, PLACEBO_ABLAUF)" in QUELLE, "die Suche nutzt genau diesen Weg")
print("alle Tests bestanden")
