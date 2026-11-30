#!/usr/bin/env python3
"""Texas Railroad Commission (RRC): taegliche Anzahl erteilter Bohrgenehmigungen (Form W-1).

Quelle: RRC «Data Sets Available for Download», Abschnitt Drilling Permit Data.
- Drilling Permit Master (daf804.txt.gz, monatlich, alle W-1-Antraege seit 1976)
- Drilling Permit Master and Trailer - Daily File (daf420.dat, naechtlich: Antraege mit
  Bewegung seit dem letzten Monatsstand)
Beide Dateien liegen auf dem oeffentlichen Download-Server der RRC (GoAnywhere «Public
GoDrive», ohne Login); der Download erfolgt ueber den Knopf der Dateiliste (Formular-Post
mit Sitzungs-Cookie der Listenseite), wie im Browser.
Satzformat: RRC-Handbuch OGA049 (Satz 02 = DA-PERMIT-SEGMENT; Antragsart Spalte 66-67,
Erteilungsdatum DA-PERMIT-ISSUED-DATE Spalte 130-137, CCYYMMDD).
Datum = Erteilungsdatum (Tag, an dem die Genehmigung im Online-Register der RRC erscheint).
"""
import datetime
import gzip
import http.cookiejar
import io
import json
import os
import re
import time
import urllib.parse
import urllib.request

UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
ID = "rrc_texas_bohrgenehmigungen"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "data", "neu", ID)
LINK_MASTER = "https://mft.rrc.texas.gov/link/e99fbe81-40cd-4a79-b992-9fc71d0f06d4"
LINK_DAILY = "https://mft.rrc.texas.gov/link/5f07cc72-2e79-4df8-ade1-9aeb792e03fc"
POST_URL = "https://mft.rrc.texas.gov/webclient/godrive/PublicGoDrive.xhtml"
# Vor Juni 1977 nur vereinzelte Altantraege (Registerbeginn 1977): Nullen dort waeren
# fehlende Abdeckung, nicht fehlende Ereignisse; darum Beginn 1.6.1977.
BEGINN = datetime.date(1977, 6, 1)
SEITE = "https://www.rrc.texas.gov/resource-center/research/data-sets-available-for-download/"


def download(link, expect_name):
    """Laedt die erste Datei (Zeile 0) der oeffentlichen Dateiliste."""
    last = None
    for versuch in range(3):
        try:
            cj = http.cookiejar.CookieJar()
            op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
            op.addheaders = [("User-Agent", UA)]
            t = op.open(link, timeout=30).read().decode("utf-8", "replace")
            vs = re.search(r'name="javax.faces.ViewState"[^>]*value="([^"]+)"', t).group(1)
            btn = re.search(r"'(fileTable:0:j_id_\w+)'", t).group(1)
            data = urllib.parse.urlencode({
                "fileList_SUBMIT": "1", "javax.faces.ViewState": vs,
                btn: btn, "fileTable_selection": ""}).encode()
            r = op.open(urllib.request.Request(POST_URL, data=data), timeout=30)
            cd = r.headers.get("Content-Disposition") or ""
            if expect_name not in cd:
                raise RuntimeError("unerwartete Antwort (%s): %s" % (r.status, cd))
            buf = io.BytesIO()
            while True:
                b = r.read(1 << 20)
                if not b:
                    break
                buf.write(b)
            return buf.getvalue()
        except Exception as e:  # noqa
            last = e
            if "403" in str(e) or "429" in str(e):
                raise
            time.sleep(3)
    raise RuntimeError("Download fehlgeschlagen: %s" % last)


def parse(text, permits):
    for line in text.splitlines():
        if not line.startswith("02") or len(line) < 138:
            continue
        key = line[2:11]
        if not key.isdigit():
            continue
        d = line[129:137]
        typ = line[65:67]
        permits[key] = (d, typ)


def gzip_write(path, rows):
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        gz.write(("datum,wert\n" + "".join("%s,%d\n" % r for r in rows)).encode())
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(buf.getvalue())
    os.replace(tmp, path)


def main():
    master = gzip.decompress(download(LINK_MASTER, "daf804.txt.gz")).decode("latin-1")
    daily = download(LINK_DAILY, "daf420.dat").decode("latin-1")
    permits = {}
    parse(master, permits)
    n_master = len(permits)
    parse(daily, permits)  # neuerer Stand ueberschreibt den Monatsstand je Antrag
    if n_master < 500000:
        raise RuntimeError("Monatsdatei unvollstaendig: %d Antraege" % n_master)
    heute = datetime.datetime.now(datetime.timezone.utc).date()
    alle, neu = {}, {}
    for d, typ in permits.values():
        if d == "00000000" or not d.isdigit():
            continue
        try:
            dt = datetime.date(int(d[:4]), int(d[4:6]), int(d[6:8]))
        except ValueError:
            continue
        if dt < BEGINN or dt >= heute:
            continue
        alle[dt] = alle.get(dt, 0) + 1
        if typ == "01":
            neu[dt] = neu.get(dt, 0) + 1
    erste, letzte = min(alle), max(alle)
    os.makedirs(OUT_DIR, exist_ok=True)
    for name, cnt in (("genehmigungen_alle", alle), ("genehmigungen_neubohrung", neu)):
        rows, d = [], erste
        while d <= letzte:
            rows.append((d.isoformat(), cnt.get(d, 0)))
            d += datetime.timedelta(days=1)
        gzip_write(os.path.join(OUT_DIR, name + ".csv.gz"), rows)
    pub = ("taeglich: die RRC erteilt W-1-Genehmigungen an Werktagen; erteilte Genehmigungen "
           "erscheinen sofort im oeffentlichen Online-Register (Drilling Permit Query) und "
           "naechtlich in der Tagesdatei daf420.dat (Datensatzseite der RRC: 'Nightly'); "
           "verfuegbar_nach_tagen 2, da die Tagesdatei am Folgetag noch Nachzuegler des Vortags enthalten kann (letzter Tag im Abruf teils unvollstaendig)")
    rev = ("nein fuer das Datum: das Erteilungsdatum eines Antrags bleibt im Register "
           "stehen; spaeter widerrufene, verfallene oder zurueckgezogene Genehmigungen "
           "behalten ihr Erteilungsdatum (eigene Felder), Aenderungsantraege zaehlen am Tag "
           "ihrer eigenen Erteilung. Einzelne Antraege werden selten nachtraeglich korrigiert.")
    meta = {
        "genehmigungen_alle": {
            "einheit": "Anzahl erteilte Genehmigungen",
            "beschreibung": "Taegliche Anzahl der von der Texas Railroad Commission erteilten "
                            "Bohrgenehmigungen (Form W-1, alle Antragsarten: Neubohrung, "
                            "Vertiefung, Wiedereintritt, Rekomplettierung u.a.), Datum = "
                            "Erteilungsdatum, 0 an Tagen ohne Erteilung (Wochenenden, Feiertage)",
            "quelle_url": SEITE,
            "verdichtung": "Anzahl Antraege je Erteilungstag (DA-PERMIT-ISSUED-DATE, Satz 02)",
            "verfuegbar_nach_tagen": 2,
            "revidiert": rev,
            "publikation": pub,
        },
        "genehmigungen_neubohrung": {
            "einheit": "Anzahl erteilte Genehmigungen",
            "beschreibung": "Teilmenge von genehmigungen_alle: nur Antragsart 01 (Drill, "
                            "neue Bohrung), Datum = Erteilungsdatum, 0 an Tagen ohne Erteilung",
            "quelle_url": SEITE,
            "verdichtung": "Anzahl Antraege mit DA-TYPE-APPLICATION '01' je Erteilungstag",
            "verfuegbar_nach_tagen": 2,
            "revidiert": rev,
            "publikation": pub,
        },
    }
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)
    print("Antraege %d (Monatsdatei %d), erste %s, letzte %s" % (len(permits), n_master, erste, letzte))


if __name__ == "__main__":
    main()
