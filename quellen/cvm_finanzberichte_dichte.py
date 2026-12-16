#!/usr/bin/env python3
"""CVM Brasilien, Dados Abertos ITR/DFP: Anzahl eingereichter Finanzberichte je Tag.

Reihe:
  finanzberichte  Anzahl erstmals eingereichter periodischer Finanzberichte
                  (ITR = Quartalsbericht, DFP = Jahresabschluss) aller bei der CVM
                  registrierten Emittenten je Einreichungstag.

Datum = DT_RECEB (Tag der Einreichung im CVM-System ENET; der Bericht ist ab diesem
Tag auf rad.cvm.gov.br und bei der B3 oeffentlich). Neuauflagen (hoehere VERSAO) werden
mit dem Original zusammengefasst (Schluessel Art, CNPJ_CIA, DT_REFER) und mit dem
fruehesten Einreichungstag gezaehlt; fuehrt die Datei nur die Neuauflage, zaehlt deren
(spaeterer) Tag, nie frueher als die Veroeffentlichung.
0 an Tagen ohne Einreichung zwischen erstem und letztem Einreichungstag der Daten.

Die Jahres-ZIPs sind 8-35 MB gross; gelesen wird nur die kleine Indexdatei
<art>_cia_aberta_<jahr>.csv per HTTP-Range (Zentralverzeichnis + ein Eintrag).
Offenes Datenportal dados.cvm.gov.br (CKAN, Lizenz ODbL), ohne Login, ohne Schluessel.
"""
import csv
import datetime
import gzip
import io
import json
import os
import struct
import time
import urllib.error
import urllib.request
import zlib

ID = "cvm_finanzberichte_dichte"
BASE = "https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/%s/DADOS/%s_cia_aberta_%d.zip"
ARTEN = {"ITR": 2011, "DFP": 2010}
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)


def fetch(url, rng=None, tries=3):
    last = None
    for i in range(tries):
        try:
            h = {"User-Agent": UA}
            if rng:
                h["Range"] = rng
            req = urllib.request.Request(url, headers=h)
            with urllib.request.urlopen(req, timeout=30) as r:
                if rng and r.status != 206:
                    raise RuntimeError("Server ignoriert Range (%s)" % r.status)
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):
                raise
            if e.code == 404:
                return None
            last = e
        except Exception as e:  # noqa
            last = e
        time.sleep(2 * (i + 1))
    raise last


def zip_member(url, name):
    """Liest ein einzelnes Mitglied eines entfernten ZIP per Range-Anfragen."""
    tail = fetch(url, "bytes=-262144")
    if tail is None:
        return None
    p = tail.rfind(b"PK\x05\x06")
    if p < 0:
        raise RuntimeError("Zentralverzeichnis nicht gefunden: " + url)
    cd_size, cd_off = struct.unpack("<II", tail[p + 12:p + 20])
    # Position des Zentralverzeichnisses im tail-Puffer
    total = cd_off + cd_size + (len(tail) - p)
    start_tail = total - len(tail)
    q = cd_off - start_tail
    if q < 0:
        raise RuntimeError("Zentralverzeichnis groesser als Puffer: " + url)
    cd = tail[q:q + cd_size]
    i = 0
    while i < len(cd) and cd[i:i + 4] == b"PK\x01\x02":
        meth, = struct.unpack("<H", cd[i + 10:i + 12])
        csize, usize, nlen, elen, clen = struct.unpack("<IIHHH", cd[i + 20:i + 34])
        loff, = struct.unpack("<I", cd[i + 42:i + 46])
        n = cd[i + 46:i + 46 + nlen].decode("cp437")
        if n == name:
            blob = fetch(url, "bytes=%d-%d" % (loff, loff + 30 + nlen + 4096 + csize))
            ln, le = struct.unpack("<HH", blob[26:30])
            data = blob[30 + ln + le:30 + ln + le + csize]
            if meth == 0:
                return data
            if meth == 8:
                return zlib.decompressobj(-15).decompress(data)
            raise RuntimeError("Kompression %d nicht unterstuetzt" % meth)
        i += 46 + nlen + elen + clen
    raise RuntimeError("Mitglied %s fehlt in %s" % (name, url))


def gzip_write(path, rows):
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        t = io.TextIOWrapper(gz, encoding="utf-8", newline="")
        t.write("datum,wert\n")
        for d, v in rows:
            t.write("%s,%s\n" % (d, v))
        t.flush()
    with open(path, "wb") as f:
        f.write(buf.getvalue())


def main():
    heute = datetime.datetime.utcnow().date()
    docs = {}
    for art, erstes in ARTEN.items():
        for jahr in range(erstes, heute.year + 1):
            url = BASE % (art, art.lower(), jahr)
            raw = zip_member(url, "%s_cia_aberta_%d.csv" % (art.lower(), jahr))
            if raw is None:
                if jahr >= heute.year - 1:
                    continue
                raise RuntimeError("Jahresdatei %s %d fehlt" % (art, jahr))
            text = raw.decode("latin-1")
            for x in csv.DictReader(io.StringIO(text), delimiter=";"):
                try:
                    d = datetime.date.fromisoformat(x["DT_RECEB"].strip()[:10])
                except (ValueError, KeyError):
                    continue
                if d >= heute:
                    continue
                key = (art, x["CNPJ_CIA"].strip(), x["DT_REFER"].strip())
                alt = docs.get(key)
                if alt is None or d < alt:
                    docs[key] = d
    if not docs:
        raise RuntimeError("keine Daten")
    zaehl = {}
    for d in docs.values():
        zaehl[d] = zaehl.get(d, 0) + 1
    erste, letzte = min(zaehl), max(zaehl)
    rows, d = [], erste
    while d <= letzte:
        rows.append((d.isoformat(), zaehl.get(d, 0)))
        d += datetime.timedelta(days=1)
    os.makedirs(OUT_DIR, exist_ok=True)
    gzip_write(os.path.join(OUT_DIR, "finanzberichte.csv.gz"), rows)
    meta = {
        "finanzberichte": {
            "einheit": "Anzahl Berichte",
            "beschreibung": "CVM Brasilien: Anzahl erstmals eingereichter Finanzberichte (ITR Quartalsberichte "
                            "ab 2011, DFP Jahresabschluesse ab 2010) aller Emittenten je Tag; Datum = "
                            "Einreichungstag (DT_RECEB); Neuauflagen mit dem Original zusammengefasst; "
                            "0 an Tagen ohne Einreichung",
            "quelle_url": "https://dados.cvm.gov.br/dataset/cia_aberta-doc-itr",
            "verdichtung": "Summe (Anzahl Berichte je Einreichungstag, Ortszeit Brasilien)",
            "verfuegbar_nach_tagen": 1,
            "revidiert": False,
            "hinweis_revision": "Fuehrt die Datei nur eine Neuauflage, zaehlt deren spaeterer Einreichungstag; "
                                "Werte verschieben sich hoechstens auf spaetere Tage, nie frueher.",
            "publikation": "taeglich: ITR und DFP werden nach RCVM 80 (vorher ICVM 480) ueber das CVM-System "
                           "ENET eingereicht und sind am Einreichungstag auf rad.cvm.gov.br und bei der B3 "
                           "abrufbar; die Sammeldatei auf dados.cvm.gov.br wird woechentlich erneuert",
            "status": "aktiv",
        }
    }
    with open(os.path.join(OUT_DIR, "meta.json"), "w") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)
    print("finanzberichte", len(rows), erste, letzte, sum(zaehl.values()))


if __name__ == "__main__":
    main()
