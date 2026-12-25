#!/usr/bin/env python3
"""Rollfenster des S&P GSCI («Goldman Roll») als deterministische 0/1-Kalenderreihen.

Regel: der Index rollt an den Geschaeftstagen 5 bis 9 jedes Monats je 20% der
Positionen; das Vorfenster sind die 5 Geschaeftstage unmittelbar davor (letzter
Geschaeftstag des Vormonats bis 4. Geschaeftstag; «Strategy 2» bei Mou).
Beleg: Y. Mou, Dissertation Columbia University, https://doi.org/10.7916/D8DR32JG
(Rollregel; Index lanciert im November 1991). Start darum 1992-01-01.

Annahme: Geschaeftstage = Montag bis Freitag ohne planmaessige NYSE-Feiertage
(Schwesterquelle us_boersenfeiertage). Die amtliche Definition «S&P GSCI Business
Day» war nicht einsehbar (spglobal.com HTTP 403), einzelne Monate koennen um einen
Tag abweichen. Ungeplante Schliessungen (Trauertage, 11.9.2001, Sandy) bleiben
unberuecksichtigt: im Voraus war nur der planmaessige Kalender bekannt.
"""
import datetime, gzip, importlib.util, io, json, os

ID = "rohstoffindex_rollfenster"
HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(HERE, "..", "data", "neu", ID)
START = datetime.date(1992, 1, 1)
TAG = datetime.timedelta(days=1)


def feiertage(ende):
    spec = importlib.util.spec_from_file_location("usbf", os.path.join(HERE, "us_boersenfeiertage.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m.build_closure_days(ende) - set(m.SPECIAL_CLOSURES)


def main():
    ende = datetime.datetime.now(datetime.timezone.utc).date()
    zu = feiertage(ende + 60 * TAG)
    # Geschaeftstage mit laufender Nummer im Monat; Vorlauf/Nachlauf fuer Monatsgrenzen
    gt, d = [], START - 31 * TAG
    while d <= ende + 45 * TAG:
        if d.weekday() < 5 and d not in zu:
            nr = gt[-1][1] + 1 if gt and gt[-1][0].month == d.month else 1
            gt.append((d, nr))
        d += TAG
    roll = {t for t, nr in gt if 5 <= nr <= 9}
    vor = {t for t, nr in gt if nr <= 4}
    vor |= {gt[i - 1][0] for i in range(1, len(gt)) if gt[i][1] == 1}
    os.makedirs(OUT_DIR, exist_ok=True)
    meta = {}
    for name, tage, text in (
        ("rollfenster", roll, "1 an den Geschaeftstagen 5 bis 9 des Monats (Rollfenster des S&P GSCI, je Tag 20% der Positionen), sonst 0."),
        ("vorfenster", vor, "1 an den 5 Geschaeftstagen vor dem Rollfenster des S&P GSCI (letzter Geschaeftstag des Vormonats bis 4. Geschaeftstag), sonst 0."),
    ):
        buf = io.BytesIO()
        with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
            zeilen, d = ["datum,wert\n"], START
            while d <= ende:
                zeilen.append("%s,%d\n" % (d.isoformat(), d in tage))
                d += TAG
            gz.write("".join(zeilen).encode())
        with open(os.path.join(OUT_DIR, name + ".csv.gz"), "wb") as f:
            f.write(buf.getvalue())
        meta[name] = {
            "einheit": "Indikator (0/1)",
            "beschreibung": text + " Geschaeftstage nach planmaessigem NYSE-Feiertagskalender (Annahme).",
            "quelle_url": "https://doi.org/10.7916/D8DR32JG",
            "verdichtung": "keine (deterministische Kalenderreihe)",
            "publikation": "taeglich (Rollregel seit Lancierung des Index im November 1991 oeffentlich, Termine folgen im Voraus aus dem Feiertagskalender; Mou, Columbia University)",
            "verfuegbar_nach_tagen": 0,
            "revidiert": False,
        }
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
