#!/usr/bin/env python3
"""FAA Service Difficulty Reports (SDR): Defektmeldungen zu Flugzeugen je Tag.
Quelle: Jahresdateien der FAA (CSV, nach Jahr des VORFALLS gegliedert).
Gezaehlt wird nach EINGANGSTAG (SubmissionDate, US-Ostkueste), nie nach Vorfalltag.
Nur Meldungen, die 0 bis 30 Tage nach dem Vorfall eingingen: spaetere sind oft
Sammelnachreichungen (z.B. SWAA 2022) und sagen nichts ueber den Eingangstag.
Beginn 2001-01-01: davor traegt fast jede Meldung das Datum der Datenuebernahme
vom 2000-03-26. Strecken ab 4 Tagen ganz ohne Eingang sind Ausfaelle des Systems
(2008-06, 2018-05) und bekommen keine Zeile; kuerzere Nullstrecken bleiben 0.
Ruecksicht auf die Quelle (rund 180 MB je Vollabruf): liegt der letzte Vollabruf
unter 20 Stunden zurueck, wird nicht erneut geholt."""
import collections, concurrent.futures, csv, datetime, gzip, io, json, os, urllib.request

ID = "faa_sdr_defektmeldungen"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
SEITE = "https://www.faa.gov/av-info/download_SDR"
URL = "https://external.apic4e.faa.gov/sdrs/retrieve/SDR-%d.csv"
START = datetime.date(2001, 1, 1)
MAX_VERZUG = 30
AUSFALL = 4
REIHEN = ("meldungen", "ungeplante_landungen")
TAG = datetime.timedelta(days=1)


def jahr(j, heute):
    req = urllib.request.Request(URL % j, headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=30) as r:
        roh = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            roh = gzip.decompress(roh)
    alle, land, n = collections.Counter(), collections.Counter(), 0
    for x in csv.DictReader(io.StringIO(roh.decode("utf-8-sig", "replace"), newline="")):
        n += 1
        if not x["SubmissionDate"]:
            continue
        ein = datetime.date.fromisoformat(x["SubmissionDate"][:10])
        m, t, jj = x["DifficultyDate"].split("/")
        if not 0 <= (ein - datetime.date(int(jj), int(m), int(t))).days <= MAX_VERZUG:
            continue
        alle[ein] += 1
        if "A" in [(x["PrecautionaryProcedure" + c] or "").strip() for c in "ABCD"]:
            land[ein] += 1
    # Die Datei des laufenden Jahres ist in den ersten Januartagen leer.
    if n < 10000 and j != heute.year:
        raise SystemExit("Jahresdatei %d unvollstaendig: %d Meldungen" % (j, n))
    if j == heute.year and n == 0 and heute > datetime.date(j, 1, 15):
        raise SystemExit("Jahresdatei %d leer" % j)
    return alle, land


def lies(p):
    with gzip.open(p, "rt", encoding="utf-8") as f:
        return dict(z.rstrip("\n").split(",") for z in list(f)[1:])


def main():
    os.makedirs(OUT, exist_ok=True)
    jetzt = datetime.datetime.now(datetime.timezone.utc)
    heute = jetzt.date()
    mp = os.path.join(OUT, "meta.json")
    if os.path.exists(mp) and all(os.path.exists(os.path.join(OUT, r + ".csv.gz")) for r in REIHEN):
        alt = json.load(open(mp, encoding="utf-8"))["meldungen"].get("vollabruf_utc", "")
        if alt and jetzt - datetime.datetime.fromisoformat(alt) < datetime.timedelta(hours=20):
            print("letzter Vollabruf", alt, "- kein neuer Abruf")
            return
    summe = (collections.Counter(), collections.Counter())
    with concurrent.futures.ThreadPoolExecutor(2) as ex:
        for a, b in ex.map(lambda j: jahr(j, heute), range(2000, heute.year + 1)):
            summe[0].update(a)
            summe[1].update(b)
    # Der Abruftag und der Vortag koennen noch unvollstaendig sein.
    ende = min(max(summe[0]), heute - 2 * TAG)
    if (heute - ende).days > 12:
        raise SystemExit("letzter Eingang %s zu alt" % ende)
    tage, lauf, d = [], [], START
    while d <= ende:
        if summe[0][d]:
            tage += (lauf if len(lauf) < AUSFALL else []) + [d]
            lauf = []
        else:
            lauf.append(d)
        d += TAG
    for name, c in zip(REIHEN, summe):
        p = os.path.join(OUT, name + ".csv.gz")
        if os.path.exists(p):
            v, grenze = lies(p), (ende - 45 * TAG).isoformat()
            neu = {t.isoformat(): str(c[t]) for t in tage}
            x = [t for t in v if t < grenze and v[t] != neu.get(t)]
            print(name, "geaenderte Tage aelter als 45 Tage:", len(x), x[:5])
        txt = "datum,wert\n" + "".join("%s,%d\n" % (t.isoformat(), c[t]) for t in tage)
        with open(p + ".tmp", "wb") as f:
            with gzip.GzipFile(fileobj=f, mode="wb", mtime=0, filename="") as g:
                g.write(txt.encode())
        os.replace(p + ".tmp", p)
        print(name, len(tage), tage[0], tage[-1], "Summe", sum(c[t] for t in tage))
    basis = {"einheit": "Meldungen je Tag", "quelle_url": SEITE,
             "verdichtung": "Anzahl je Eingangstag (US-Ostkueste); nur Meldungen mit Eingang 0 bis 30 Tage nach dem Vorfall; 0 an Tagen ohne Eingang; Ausfallstrecken ab 4 Tagen ohne Zeile",
             "verfuegbar_nach_tagen": 2, "revidiert": False,
             "publikation": "taeglich (beobachtet am 2027-01-02: Jahresdatei enthaelt Eingaenge bis 2026-12-31 20:35 Uhr Ostkueste; die FAA nennt keine Frist. Ob die Meldungen frueher ebenso schnell oeffentlich abrufbar waren, ist nicht belegt)",
             "vollabruf_utc": jetzt.isoformat(timespec="seconds")}
    meta = {"meldungen": dict(basis, beschreibung="Bei der FAA eingegangene Defektmeldungen zu Flugzeugen (Service Difficulty Reports), alle Melder"),
            "ungeplante_landungen": dict(basis, beschreibung="Davon Meldungen mit ungeplanter Landung (PrecautionaryProcedure A bis D enthaelt Code A, unscheduled landing, laut SDRS Field Instructions)")}
    with open(mp + ".tmp", "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    os.replace(mp + ".tmp", mp)


if __name__ == "__main__":
    main()
