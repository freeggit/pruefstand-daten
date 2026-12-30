"""US-Wetterdienst (NWS), amtliche Winterwarnungen aus dem VTEC-Archiv des Iowa Environmental Mesonet (IEM).

winterwarnungen_zonen = Anzahl verschiedener Vorhersagezonen/Bezirke der USA ohne Alaska und Hawaii, fuer die am
UTC-Tag eine neue Warnung (Stufe W) ausgegeben wurde: Wintersturm WS, Blizzard BZ, Eissturm IS, starker
Schneefall HS, Eiskoerner IP, Seeeffekt-Schnee LE. HS und IP gingen spaeter in WS auf, darum alle zusammen.
Datum = Tag der Ausgabe (utc_prodissue), nie der Beginn des Sturms. 0 an Tagen ohne Warnung.
Beginn 2006-01-01 (VTEC fuer Winterprodukte lief im November 2005 an). Zeilen, deren Sturmbeginn mehr als 10 Tage
nach der Ausgabe liegt, gelten als Datumsfehler im Archiv und zaehlen nicht.
Nur Standardbibliothek. Holt jedes Mal die ganze Historie, eine Anfrage je Jahr.
"""
import csv
import datetime
import gzip
import http.client
import io
import json
import os
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vorfassung  # noqa: E402

ID = "iem_nws_winterwarnungen"
REIHE = "winterwarnungen_zonen"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
BASIS = "https://mesonet.agron.iastate.edu/cgi-bin/request/gis/watchwarn.py"
PHAEN = ("WS", "BZ", "IS", "HS", "IP", "LE")
START = datetime.date(2006, 1, 1)
TAG = datetime.timedelta(days=1)


def holen(von, bis):
    url = "%s?accept=csv&limitps=1&phenomena=%s&significance=%s&sts=%sT00:00Z&ets=%sT00:00Z" % (
        BASIS, ",".join(PHAEN), ",".join("W" for _ in PHAEN), von, bis)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for versuch in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                text = r.read().decode("utf-8")
            break
        except urllib.error.HTTPError:
            raise  # 403/429 usw. sind ein Befund, kein neuer Versuch
        except (OSError, http.client.HTTPException):
            if versuch == 2:
                raise
            time.sleep(5)
    if not text.startswith("wfo,utc_issue") or not text.endswith("\n"):
        raise SystemExit("Abruffehler: unerwartete oder abgeschnittene Antwort ab %s" % von)
    return list(csv.DictReader(io.StringIO(text)))


def zeit(s):
    return datetime.datetime.strptime(s, "%Y-%m-%d %H:%M")


def main():
    heute = datetime.datetime.now(datetime.timezone.utc).date()
    zonen, verworfen = {}, 0
    for jahr in range(START.year, heute.year + 1):
        # Filter der Schnittstelle ist der Sturmbeginn; Januarstuerme liefern auch Ausgaben vom Dezember davor.
        bis = min(datetime.date(jahr + 1, 1, 1), heute + 11 * TAG)
        zeilen = holen(datetime.date(jahr, 1, 1), bis)
        if jahr < heute.year and len(zeilen) < 1000:
            raise SystemExit("Abruffehler: Jahr %d mit nur %d Zeilen" % (jahr, len(zeilen)))
        for z in zeilen:
            if z["phenomena"] not in PHAEN or z["significance"] != "W" or z["ugc"][:2] in ("AK", "HI"):
                continue
            aus = zeit(z["utc_prodissue"])
            if zeit(z["utc_issue"]) - aus > 10 * TAG:
                verworfen += 1
                continue
            zonen.setdefault(aus.date(), set()).add(z["ugc"])
        time.sleep(1)
    # Ende Dezember: Warnungen, deren Sturm erst im neuen Jahr beginnt
    if (heute + 11 * TAG).year > heute.year:
        for z in holen(datetime.date(heute.year + 1, 1, 1), heute + 11 * TAG):
            if z["phenomena"] in PHAEN and z["significance"] == "W" and z["ugc"][:2] not in ("AK", "HI"):
                zonen.setdefault(zeit(z["utc_prodissue"]).date(), set()).add(z["ugc"])
    reihe, d = [], START
    while d < heute:  # nur abgeschlossene UTC-Tage
        reihe.append((d.isoformat(), len(zonen.get(d, ()))))
        d += TAG
    pfad = os.path.join(OUT_DIR, REIHE + ".csv.gz")
    vorfassung.pruefe(pfad, reihe, ID + ":" + REIHE, art="ereignis")
    os.makedirs(OUT_DIR, exist_ok=True)
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        gz.write(b"datum,wert\n")
        for t, v in reihe:
            gz.write(("%s,%d\n" % (t, v)).encode())
    with open(pfad, "wb") as f:
        f.write(buf.getvalue())
    meta = {REIHE: {
        "einheit": "Anzahl Zonen",
        "beschreibung": "Anzahl Vorhersagezonen/Bezirke der USA (ohne Alaska, Hawaii) mit neu ausgegebener "
                        "Winterwarnung des NWS (Wintersturm, Blizzard, Eissturm, Schnee) am UTC-Tag; 0 ohne Warnung",
        "quelle_url": BASIS,
        "verdichtung": "Anzahl verschiedener Zonen je UTC-Tag der Ausgabe",
        "verfuegbar_nach_tagen": 1,
        "publikation": "taeglich: NWS verbreitet Warnungen im Moment der Ausgabe, das Archiv nennt diesen Zeitpunkt "
                       "(utc_prodissue); der UTC-Tag endet nach US-Boersenschluss, darum 1 Tag.",
        "revidiert": False,
        "status": "aktiv",
    }}
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)
    print(REIHE, len(reihe), reihe[0], reihe[-1], "verworfen", verworfen)


if __name__ == "__main__":
    main()
