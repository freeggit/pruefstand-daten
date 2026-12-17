"""Tests zu Vorschlag 35 (Kontrolllauf nach dem Montagsplan, 17.12.2026): GitHub startet geplante Läufe seit dem
24.10.2026 um Stunden verspätet, am 14.12.2026 den Montagslauf erst um 23:00 Zürcher Zeit. Der Kontrolllauf darf darum
nicht vom Wochentag des Starts abhängen, sondern vom Plan, aus dem der Lauf stammt.
Aufruf: python test_kontrolllauf.py (im Stammverzeichnis neben suche_lauf.py). Ohne Netz und ohne Marktdaten.
Die Funktion kontrolllauf_heute und der Entscheid E9 werden aus suche_lauf.py gelesen (ast), damit der Test genau den
Code prüft, der läuft."""
import ast, os, re, sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.abspath(__file__))
QUELLE = open(os.path.join(ROOT, "suche_lauf.py"), encoding="utf-8").read()
WORKFLOW = open(os.path.join(ROOT, ".github", "workflows", "suche.yml"), encoding="utf-8").read()
STATUS = open(os.path.join(ROOT, "lauf_status.py"), encoding="utf-8").read()
TAGESPLAN, MONTAGSPLAN = "0 5 * * 0,2-6", "0 5 * * 1"
U, Z = timezone.utc, ZoneInfo("Europe/Zurich")


def ok(bed, name):
    assert bed, name
    print("ok ", name)


# 1 Workflow: zwei Pläne; der Montagsplan, nicht der Starttag, bestimmt den Kontrolllauf
crons = re.findall(r'^\s*-\s*cron:\s*"([^"]+)"', WORKFLOW, flags=re.M)
ok(crons == [TAGESPLAN, MONTAGSPLAN], f"genau zwei Pläne: täglich ausser montags und montags ({crons})")


def wochentage(feld):   # Cron-Feld Wochentag, 0 = Sonntag
    tage = set()
    for teil in feld.split(","):
        if teil == "*":
            tage |= set(range(7))
        elif "-" in teil:
            a, b = map(int, teil.split("-"))
            tage |= set(range(a, b + 1))
        else:
            tage.add(int(teil))
    return tage


felder = [c.split() for c in crons]
ok(all(len(f) == 5 and f[:4] == ["0", "5", "*", "*"] for f in felder), "beide Pläne um 05:00 UTC, an jedem Monatstag")
t_tag, t_mo = wochentage(felder[0][4]), wochentage(felder[1][4])
ok(t_tag | t_mo == set(range(7)) and not (t_tag & t_mo), "jeder Wochentag genau einmal geplant")
ok(t_mo == {1}, "der zweite Plan ist der Montag")
schritt = re.search(r"- name: Kontrolllauf aus dem Montagsplan[^\n]*\n\s*id: tag\n\s*run: ([^\n]+)\n", WORKFLOW)
ok(schritt is not None, "Schritt «Kontrolllauf aus dem Montagsplan» mit id tag vorhanden")
ok(f"github.event_name == 'schedule' && github.event.schedule == '{MONTAGSPLAN}' && 'true' || 'false'" in schritt.group(1),
   "montag = true nur für einen geplanten Lauf aus dem Montagsplan (gleicher Wortlaut wie die Cron-Zeile)")
ok("date +%u" not in WORKFLOW, "der Workflow liest den Wochentag des Starts nicht mehr")
ok("PS_E9_KONTROLLLAUF: ${{ steps.tag.outputs.montag == 'true' && '1' || '0' }}" in WORKFLOW,
   "Suchlauf erhält PS_E9_KONTROLLLAUF aus demselben Schritt")
ok("PS_E9: ${{ github.event_name == 'schedule' && '1' || '0' }}" in WORKFLOW, "E9 weiterhin nur für geplante Läufe")
ok(WORKFLOW.count("(github.event_name == 'schedule' && steps.tag.outputs.montag == 'true')") == 2,
   "Tests und Siegeltest laufen im Kontrolllauf (beide Bedingungen am Schritt tag)")
ok("&& python test_kontrolllauf.py" in WORKFLOW and '"test_kontrolllauf.py"]' in WORKFLOW,
   "dieser Test läuft in der Aktion und gehört zu den Push-Pfaden")
zuw = [n for n in ast.parse(STATUS).body if isinstance(n, ast.Assign)
       and any(getattr(t, "id", "") == "PRUEF_DATEIEN" for t in n.targets)]
ok(len(zuw) == 1 and "test_kontrolllauf.py" in ast.literal_eval(zuw[0].value),
   "lauf_status.py: dieser Test gehört zum Prüfstand (PRUEF_DATEIEN)")

# 2 Funktion kontrolllauf_heute (aus suche_lauf.py gelesen)
baum = ast.parse(QUELLE)
fn = [n for n in baum.body if isinstance(n, ast.FunctionDef) and n.name == "kontrolllauf_heute"]
ok(len(fn) == 1, "suche_lauf.py definiert kontrolllauf_heute genau einmal")
ns = {"ZoneInfo": ZoneInfo}
exec(compile(ast.Module(body=fn, type_ignores=[]), "kontrolllauf_heute", "exec"), ns)
k = ns["kontrolllauf_heute"]
MO_SPAET = datetime(2026, 12, 14, 22, 0, 19, tzinfo=U)    # Montag 23:00 Zürich: Kontrolllauf vom 14.12.2026
DI_NACHT = datetime(2026, 12, 22, 1, 4, 1, tzinfo=U)      # Dienstag 02:04 Zürich: Montagslauf 20 Stunden verspätet
MO_MITTAG = datetime(2026, 12, 21, 10, 0, tzinfo=U)       # Montag 11:00 Zürich: z. B. der Sonntagslauf, verspätet
ok(k({"PS_E9_KONTROLLLAUF": "1"}, DI_NACHT) == (True, "Montagsplan"), "Montagsplan, Start am Dienstag: Kontrolllauf")
ok(k({"PS_E9_KONTROLLLAUF": "0"}, MO_MITTAG) == (False, "Montagsplan"), "anderer Plan, Start am Montag: kein Kontrolllauf")
ok(k({"PS_E9_KONTROLLLAUF": "1"}, MO_SPAET) == (True, "Montagsplan"), "Montagsplan, Start am Montag: Kontrolllauf")
ok(k({}, MO_SPAET) == (True, "Wochentag des Starts"), "ohne Angabe: wie bisher Montag 23:00 Zürich ist Kontrolllauf")
ok(k({}, datetime(2026, 12, 21, 23, 30, tzinfo=U)) == (False, "Wochentag des Starts"),
   "ohne Angabe: Dienstag 00:30 Zürich ist kein Kontrolllauf")
ok(k({}, datetime(2026, 12, 20, 23, 30, tzinfo=U)) == (True, "Wochentag des Starts"),
   "ohne Angabe: Sonntag 23:30 UTC ist Montag 00:30 Zürich")
ok(k({}, datetime(2026, 7, 13, 22, 30, tzinfo=U)) == (False, "Wochentag des Starts"),
   "ohne Angabe, Sommerzeit: Montag 22:30 UTC ist Dienstag 00:30 Zürich")
ok(k({"PS_E9_KONTROLLLAUF": "ja"}, MO_MITTAG) == (True, "Wochentag des Starts"), "ungültiger Wert: Wochentag des Starts")
ok(k({"PS_E9_KONTROLLLAUF": ""}, DI_NACHT) == (False, "Wochentag des Starts"), "leerer Wert: Wochentag des Starts")
ok(k({"PS_E9_WOCHENTAG_TEST": "0", "PS_E9_KONTROLLLAUF": "0"}, DI_NACHT) == (True, "Testwert Wochentag"),
   "Testwert 0 geht allem vor")
ok(k({"PS_E9_WOCHENTAG_TEST": "3", "PS_E9_KONTROLLLAUF": "1"}, MO_SPAET) == (False, "Testwert Wochentag"),
   "Testwert 3 geht allem vor")


def alt(beginn):   # bisherige Regel: Wochentag des Starts in Zürich
    return beginn.astimezone(Z).weekday() == 0


gleich, n = True, 0
for tag in range(70):                                  # zehn Wochen ab 5.10.2026, Wechsel zur Winterzeit eingeschlossen
    plan = datetime(2026, 10, 5, 5, 0, tzinfo=U) + timedelta(days=tag)
    for minuten in range(0, 17 * 60 + 59, 7):          # pünktlich bis knapp 18 Stunden verspätet, am selben Zürcher Tag
        beginn = plan + timedelta(minutes=minuten)
        if beginn.astimezone(Z).date() != plan.astimezone(Z).date():
            continue
        wert = "1" if plan.astimezone(Z).weekday() == 0 else "0"
        gleich &= k({"PS_E9_KONTROLLLAUF": wert}, beginn)[0] == alt(beginn)
        n += 1
ok(gleich and n > 10000, f"am geplanten Tag gestartet: gleicher Entscheid wie bisher ({n} Startzeiten)")

# 3 Entscheid E9 aus suche_lauf.py mit Stellvertretern ausführen
e9 = [n for n in baum.body if isinstance(n, ast.If) and 'os.environ.get("PS_E9") == "1"' in ast.get_source_segment(QUELLE, n.test)]
ok(len(e9) == 1, "genau ein Entscheid E9 im Hauptablauf")
seg = ast.get_source_segment(QUELLE, e9[0])
ok("montag, kontrolllauf_grundlage = kontrolllauf_heute(os.environ, BEGINN)" in seg, "E9 fragt kontrolllauf_heute")
ok("weekday()" not in seg and "PS_E9_WOCHENTAG_TEST" not in seg, "E9 liest den Wochentag nicht mehr selbst")
ok('"kontrolllauf_grundlage": kontrolllauf_grundlage' in seg, "der Laufeintrag nennt die Grundlage des Kontrolllaufs")
ok(QUELLE.count('if E9.get("anlaesse") == ["Kontrolllauf (Montag)"]:') == 1,
   "Vergleich der Wiederholbarkeit nur im reinen Kontrolllauf (unverändert)")


class Umgebung:
    def __init__(self, env):
        self.environ = env


def e9_lauf(env, beginn, eingabe, referenz):
    eintraege, ausgaben = [], {}
    ns = {"os": Umgebung(dict(env, PS_E9="1")), "sys": sys, "BEGINN": beginn, "kontrolllauf_heute": k,
          "eg_vor": eingabe, "eg_vor_teile": {"daten": "d"}, "STAND_KURZ": {}, "LAUF_ID": "L_test",
          "index": {"letzter_eingabe_hash": referenz, "letzter_gueltiger_lauf": "L_ref",
                    "letztes_vollarchiv": "suche/S0097_alle.csv.gz"},
          "letzter_s": "suche/S0097.json", "laufeintrag": eintraege.append, "github_ausgabe": ausgaben.__setitem__,
          "print": lambda *a, **kw: None}
    try:
        exec(compile(ast.Module(body=e9, type_ignores=[]), "e9", "exec"), ns)
        beendet = False
    except SystemExit:
        beendet = True
    return ns.get("E9"), eintraege, ausgaben, beendet


E9, ein, aus, ende = e9_lauf({"PS_E9_KONTROLLLAUF": "0"}, MO_MITTAG, "abc", "abc")
ok(ende and E9["anlaesse"] == [] and ein[0]["stufen"]["suche"] == "keine Neuberechnung" and aus == {"gerechnet": "false"},
   "Sonntagsplan am Montag gestartet, Eingabe gleich: keine Neuberechnung")
ok(E9["kontrolllauf_grundlage"] == "Montagsplan", "Grundlage im Laufeintrag: Montagsplan")
E9, ein, aus, ende = e9_lauf({"PS_E9_KONTROLLLAUF": "1"}, DI_NACHT, "abc", "abc")
ok(not ende and E9["anlaesse"] == ["Kontrolllauf (Montag)"] and not ein,
   "Montagsplan am Dienstag gestartet, Eingabe gleich: reiner Kontrolllauf (Vergleich der Wiederholbarkeit)")
E9, ein, aus, ende = e9_lauf({"PS_E9_KONTROLLLAUF": "1"}, DI_NACHT, "neu", "abc")
ok(not ende and E9["anlaesse"] == ["Eingaben geändert", "Kontrolllauf (Montag)"], "Montagsplan, Eingabe geändert: rechnen")
E9, ein, aus, ende = e9_lauf({"PS_E9_KONTROLLLAUF": "0"}, DI_NACHT, "abc", None)
ok(not ende and E9["anlaesse"] == ["kein gültiger Referenzlauf"], "ohne Referenzlauf: rechnen, kein Kontrolllauf")
E9, ein, aus, ende = e9_lauf({}, MO_SPAET, "abc", "abc")
ok(not ende and E9["anlaesse"] == ["Kontrolllauf (Montag)"] and E9["kontrolllauf_grundlage"] == "Wochentag des Starts",
   "ohne Angabe (lokaler Lauf): bisherige Regel")
print("alle Tests bestanden")
