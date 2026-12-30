#!/usr/bin/env python3
"""Juedische Hohe Feiertage ab 1926, berechnet nach dem festen juedischen Kalender (keine Abfrage).

Reihen (0/1 je Kalendertag):
  rosch_haschana: 1 am 1. Tischri (erster Tag Rosch Haschana)
  jom_kippur:     1 am 10. Tischri
Datum = buergerlicher Tag der Tageszeit; der Feiertag beginnt am Vorabend.
Rechenregel: mittlerer Neumond (Molad) alle 29 Tage 12 Stunden 793 Teile (1 Stunde = 1080 Teile),
Schaltjahre im 19-Jahre-Zyklus, vier Verschieberegeln (Dechijot). Nur Standardbibliothek.
"""
import datetime
import gzip
import io
import json
import os

ID = "juedische_feiertage"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
START = datetime.date(1926, 1, 1)
TAG = datetime.timedelta(days=1)
# 1. Tischri des Jahres 1 = Montag, 7. Oktober 3761 v. Chr. (julianisch); Versatz zu date.toordinal()
EPOCHE = -1373427


def verstrichene_tage(jahr):
    """Tage vom 1. Tischri des Jahres 1 (plus 1) bis zum 1. Tischri des Jahres, ohne Laengenregeln."""
    monate = (235 * jahr - 234) // 19
    teile = 12084 + 13753 * monate
    tag = 29 * monate + teile // 25920
    if (3 * (tag + 1)) % 7 < 3:  # nie Sonntag, Mittwoch oder Freitag
        tag += 1
    return tag


def neujahr(jahr):
    vor, jetzt, nach = (verstrichene_tage(j) for j in (jahr - 1, jahr, jahr + 1))
    zusatz = 2 if nach - jetzt == 356 else 1 if jetzt - vor == 382 else 0
    return datetime.date.fromordinal(EPOCHE + jetzt + zusatz)


# Bekannte Termine als Selbstpruefung (1. Tischri)
PROBEN = {5734: "1973-09-27", 5760: "1999-09-11", 5762: "2001-09-18", 5781: "2020-09-19",
          5784: "2023-09-16", 5785: "2024-10-03", 5786: "2025-09-23", 5787: "2026-09-12"}


def schreibe(name, rows):
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        gz.write(("datum,wert\n" + "".join("%s,%d\n" % r for r in rows)).encode())
    with open(os.path.join(OUT, name + ".csv.gz"), "wb") as f:
        f.write(buf.getvalue())


def main():
    for jahr, soll in PROBEN.items():
        if neujahr(jahr).isoformat() != soll:
            raise SystemExit("Selbstpruefung: %d ergibt %s statt %s" % (jahr, neujahr(jahr), soll))
    heute = datetime.datetime.now(datetime.timezone.utc).date()
    rosch = {neujahr(j) for j in range(START.year + 3761, heute.year + 3762)}
    kippur = {d + 9 * TAG for d in rosch}
    os.makedirs(OUT, exist_ok=True)
    tage = [START + i * TAG for i in range((heute - START).days + 1)]
    meta = {}
    for name, menge, text in (("rosch_haschana", rosch, "1 am ersten Tag von Rosch Haschana (1. Tischri)"),
                              ("jom_kippur", kippur, "1 an Jom Kippur (10. Tischri)")):
        schreibe(name, [(t.isoformat(), int(t in menge)) for t in tage])
        meta[name] = {
            "einheit": "Indikator (0/1)",
            "beschreibung": text + ", sonst 0; Tageszeit-Datum, Beginn am Vorabend; auch an Wochenenden",
            "quelle_url": "https://www.hebcal.com/holidays/",
            "verdichtung": "keine (berechnet nach dem festen juedischen Kalender)",
            "verfuegbar_nach_tagen": 0,
            "publikation": "taeglich: der juedische Kalender folgt einer festen Rechenregel, alle Termine sind "
                           "Jahre im Voraus bekannt.",
            "revidiert": False,
            "status": "aktiv",
        }
    with open(os.path.join(OUT, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)
    print(len(tage), sum(d <= heute for d in rosch), max(rosch))


if __name__ == "__main__":
    main()
