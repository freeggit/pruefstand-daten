#!/usr/bin/env python3
"""NOAA National Hurricane Center, ATCF-Echtzeitmeldungen «tcvitals» (je 6 Stunden eine Zeile je
aktivem, von NHC beratenem System). Archiv https://ftp.nhc.noaa.gov/atcf/archive/<JJJJ>/tcvitals/
ab 2011, laufendes Jahr https://ftp.nhc.noaa.gov/atcf/com/. Nur Atlantik-Systeme mit Nummer 01-49
(Stuerme, Depressionen, Potential Tropical Cyclones); Invests (90-99) und Test-/Genesis-Nummern (50-89)
ausgeschlossen. Nur Zeilen mit Kennung «NHC». Die tcvitals werden in Echtzeit ausgegeben und nicht
nachtraeglich korrigiert (anders als der Best Track HURDAT2).
Reihen je UTC-Kalendertag (Nullen an Tagen ohne Meldung, von 2011-01-01 bis heute):
  aktive_systeme : Anzahl verschiedener Atlantik-Systeme mit mindestens einer tcvitals-Zeile am Tag
  golf_systeme   : davon mit Zentrum im Kasten Golf von Mexiko (18-31 N, 80-98 W) mindestens einmal am Tag
Nur Standardbibliothek."""
import concurrent.futures, datetime, gzip, json, os, re, sys, time, urllib.error, urllib.request
ID = "nhc_atlantik_stuerme_aktiv"
D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
B = "https://ftp.nhc.noaa.gov/atcf/"
START = 2011


def get(u):
    last = None
    for i in range(3):
        try:
            r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=30)
            return r.read().decode("latin-1")
        except urllib.error.HTTPError as e:
            if e.code in (403, 404, 429):
                raise
            last = e
        except Exception as e:
            last = e
        time.sleep(2 * (i + 1))
    raise last


def dateien(y):
    """Liste (url) der Archivdateien al??JJJJ-tcvitals-arch.dat fuer Jahr y."""
    pat = re.compile(r'href="(al(\d\d)%d-tcvitals-arch\.dat)"' % y)
    for basis in (B + "archive/%d/tcvitals/" % y, B + "com/"):
        try:
            html = get(basis)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                continue
            raise
        f = sorted({(m.group(1), int(m.group(2))) for m in pat.finditer(html)})
        f = [basis + n for n, nr in f if 1 <= nr <= 49]
        if f:
            return f
    return []


def aus_meldungen(y, fehlend):
    """Ersatz fuer im tcvitals-Archiv fehlende Systeme (z.B. 2025 Nr. 01-05): Echtzeit-Vorhersagemeldungen
    (Forecast Advisories, archive/<JJJJ>/messages/alNNJJJJ.fstadv.NNN.MMTTHHMM), Position und Zeit aus
    «CENTER LOCATED NEAR ... AT TT/HHMMZ». Liefert {nr: {datum: im_golf}}."""
    basis = B + "archive/%d/messages/" % y
    html = get(basis)
    pat = re.compile(r'(al(\d\d)%d\.fstadv\.\d+\.(\d\d)(\d\d)\d{4})"' % y)
    liste = sorted({(m.group(1), int(m.group(2)), int(m.group(3))) for m in pat.finditer(html)})
    liste = [x for x in liste if x[1] in fehlend]
    rx = re.compile(r"CENTER LOCATED NEAR\s+(\d+\.\d)([NS])\s+(\d+\.\d)([EW]) AT (\d\d)/(\d\d)(\d\d)Z")

    def eins(x):
        name, nr, mon = x
        m = rx.search(get(basis + name))
        if not m:
            return nr, None, False
        lat = float(m.group(1)) * (1 if m.group(2) == "N" else -1)
        lon = float(m.group(3)) * (-1 if m.group(4) == "W" else 1)
        tag = int(m.group(5))
        ausgabe = datetime.date(y, mon, int(name[-6:-4]))
        mo, jj = (mon, y) if tag <= ausgabe.day else ((mon - 1, y) if mon > 1 else (12, y - 1))
        try:
            d = datetime.date(jj, mo, tag)  # Zeitpunkt der Meldung; liegt hoechstens 1 Tag vor der Ausgabe
        except ValueError:
            return nr, None, False
        return nr, d, 18.0 <= lat <= 31.0 and -98.0 <= lon <= -80.0

    out = {}
    with concurrent.futures.ThreadPoolExecutor(4) as ex:
        for nr, d, g in ex.map(eins, liste):
            if d:
                out.setdefault(nr, {})
                out[nr][d] = out[nr].get(d, False) or g
    return out


def lesen(u):
    tage = {}
    for ln in get(u).splitlines():
        t = ln.split()
        if len(t) < 7 or t[0] != "NHC":
            continue
        try:
            d = datetime.datetime.strptime(t[3], "%Y%m%d").date()
            lat = int(t[5][:-1]) / 10.0 * (1 if t[5][-1] == "N" else -1)
            lon = int(t[6][:-1]) / 10.0 * (-1 if t[6][-1] == "W" else 1)
        except ValueError:
            continue
        g = 18.0 <= lat <= 31.0 and -98.0 <= lon <= -80.0
        tage[d] = tage.get(d, False) or g
    return u, tage


def schreiben(name, werte):
    buf = "datum,wert\n" + "".join("%s,%d\n" % (d.isoformat(), v) for d, v in werte)
    with open(os.path.join(D, name + ".csv.gz"), "wb") as fh:
        with gzip.GzipFile(fileobj=fh, mode="wb", mtime=0, filename="") as gz:
            gz.write(buf.encode())


def main():
    os.makedirs(D, exist_ok=True)
    heute = datetime.datetime.now(datetime.timezone.utc).date()
    urls, ersatz, ohne = [], [], []
    akt, golf = {}, {}

    def zaehlen(tage):
        for d, g in tage.items():
            akt[d] = akt.get(d, 0) + 1
            golf[d] = golf.get(d, 0) + (1 if g else 0)

    for y in range(START, heute.year + 1):
        f = dateien(y)
        if not f and y < heute.year:
            raise SystemExit("keine tcvitals fuer %d gefunden" % y)
        urls += f
        nrs = sorted(int(re.search(r"al(\d\d)\d{4}-", u).group(1)) for u in f)
        fehlend = set(range(1, max(nrs) + 1)) - set(nrs) if nrs else set()
        if fehlend:
            for nr, tage in aus_meldungen(y, fehlend).items():
                ersatz.append("%d/%02d" % (y, nr))
                zaehlen(tage)
            rest = fehlend - {int(e[-2:]) for e in ersatz if e.startswith(str(y))}
            if rest:  # z.B. 2023/01: erst nachtraeglich als Sturm eingestuft, damals nicht beraten -> nicht zaehlen
                ohne.extend("%d/%02d" % (y, n) for n in sorted(rest))
        time.sleep(0.2)
    with concurrent.futures.ThreadPoolExecutor(4) as ex:
        for u, tage in ex.map(lesen, urls):
            zaehlen(tage)
    tage = [datetime.date(START, 1, 1) + datetime.timedelta(days=i)
            for i in range((heute - datetime.date(START, 1, 1)).days + 1)]
    schreiben("aktive_systeme", [(d, akt.get(d, 0)) for d in tage])
    schreiben("golf_systeme", [(d, golf.get(d, 0)) for d in tage])
    pub = ("taeglich: NHC verbreitet die tcvitals in Echtzeit alle 6 Stunden (00/06/12/18 UTC, ATCF, "
           "ftp.nhc.noaa.gov/atcf/com); die letzte Zeile eines UTC-Tages (18 UTC) liegt am selben Abend vor, "
           "konservativ 1 Tag.")
    gemein = {"einheit": "Anzahl", "quelle_url": B + "archive/<JJJJ>/tcvitals/ und " + B + "com/",
              "verfuegbar_nach_tagen": 1, "revidiert": False, "status": "aktiv", "publikation": pub}
    meta = {
        "aktive_systeme": dict(gemein, beschreibung="Anzahl von NHC beratener Atlantik-Systeme (Nr. 01-49, "
                               "ohne Invests) mit mindestens einer tcvitals-Meldung am UTC-Tag; 0 an Tagen ohne Meldung",
                               verdichtung="Anzahl verschiedener Systeme je UTC-Tag aus 6-stuendlichen Echtzeitmeldungen"),
        "golf_systeme": dict(gemein, beschreibung="Davon Systeme mit Zentrum im Kasten Golf von Mexiko "
                             "(18-31 Grad Nord, 80-98 Grad West) mindestens einmal am UTC-Tag; 0 sonst",
                             verdichtung="Anzahl verschiedener Systeme je UTC-Tag aus 6-stuendlichen Echtzeitmeldungen"),
    }
    json.dump(meta, open(os.path.join(D, "meta.json"), "w"), ensure_ascii=False, indent=1)
    print("Ersatz aus Meldungen:", ersatz, "| ohne Echtzeitmeldung (nicht gezaehlt):", ohne)
    print("OK", len(urls), "Dateien,", len(tage), "Tage, Systemtage", sum(akt.values()), "Golf", sum(golf.values()))


if __name__ == "__main__":
    main()
