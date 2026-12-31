#!/usr/bin/env python3
"""Indische Goldkauftage Akshaya Tritiya und Dhanteras ab 1926, berechnet (keine Netzabfrage).

Reihen (0/1 je Kalendertag, indische Zeit):
  akshaya_tritiya: 1 am 3. Mondtag (Tithi) der hellen Haelfte des Monats Vaishakha
  dhanteras:       1 am 13. Mondtag der dunklen Haelfte vor Diwali (zwei Tage vor dem Neumondfest)
Regeln: Der Mondmonat beginnt beim Neumond; seinen Namen bestimmt das siderische Tierkreiszeichen der
Sonne (Lahiri-Ayanamsa): Vaishakha = Neumond im Widder, Kartika = Neumond in der Waage. Liegen zwei
Neumonde im selben Zeichen, ist der erste Monat Schaltmonat; Akshaya Tritiya gilt im zweiten, Diwali
faellt auf den ersten Neumond (Ende Ashwina). Dhanteras: Tag, an dem Tithi 28 bei Sonnenuntergang (Beginn der Abendzeit
Pradosha) noch mindestens eine Ghatika (24 min) laeuft, sonst der Tag davor. Akshaya Tritiya: Tag, an dem Tithi 3 bei
Sonnenaufgang laeuft und noch mindestens drei Muhurta (ein Fuenftel des lichten Tages) andauert,
sonst der Tag davor.
Ort Neu-Delhi. Astronomie nach Meeus, Astronomical Algorithms (Kap. 25, 47; Hauptterme, rund 0,02 Grad).
"""
import datetime as dt
import gzip
import io
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vorfassung  # noqa: E402

ID = "indische_goldfeiertage"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
START = dt.date(1926, 1, 1)
TAG = dt.timedelta(days=1)
BREITE, LAENGE = 28.61, 77.21

# Meeus Tab. 47.A: D, M, M', F, Koeffizient der Laenge in 1e-6 Grad
MOND = [(0, 0, 1, 0, 6288774), (2, 0, -1, 0, 1274027), (2, 0, 0, 0, 658314), (0, 0, 2, 0, 213618),
        (0, 1, 0, 0, -185116), (0, 0, 0, 2, -114332), (2, 0, -2, 0, 58793), (2, -1, -1, 0, 57066),
        (2, 0, 1, 0, 53322), (2, -1, 0, 0, 45758), (0, 1, -1, 0, -40923), (1, 0, 0, 0, -34720),
        (0, 1, 1, 0, -30383), (2, 0, 0, -2, 15327), (0, 0, 1, 2, -12528), (0, 0, 1, -2, 10980),
        (4, 0, -1, 0, 10675), (0, 0, 3, 0, 10034), (4, 0, -2, 0, 8548), (2, 1, -1, 0, -7888),
        (2, 1, 0, 0, -6766), (1, 0, -1, 0, -5163), (1, 1, 0, 0, 4987), (2, -1, 1, 0, 4036),
        (2, 0, 2, 0, 3994), (4, 0, 0, 0, 3861), (2, 0, -3, 0, 3665), (0, 1, -2, 0, -2689),
        (2, 0, -1, 2, -2602), (2, -1, -2, 0, 2390), (1, 0, 1, 0, -2348), (2, -2, 0, 0, 2236)]


def delta_t(y):
    """TT minus UT in Tagen (Espenak/Meeus)."""
    if y < 1941:
        t = y - 1920
        s = 21.20 + 0.84493 * t - 0.0761 * t * t + 0.0020936 * t ** 3
    elif y < 1961:
        t = y - 1950
        s = 29.07 + 0.407 * t - t * t / 233 + t ** 3 / 2547
    elif y < 1986:
        t = y - 1975
        s = 45.45 + 1.067 * t - t * t / 260 - t ** 3 / 718
    else:
        s = 64 + 0.2 * (y - 2000)
    return s / 86400


def sonne(jd):
    """Scheinbare tropische Laenge der Sonne in Grad (jd in UT)."""
    T = (jd + delta_t(2000 + (jd - 2451545) / 365.25) - 2451545) / 36525
    M = math.radians(357.52911 + 35999.05029 * T)
    return (280.46646 + 36000.76983 * T + (1.914602 - 0.004817 * T) * math.sin(M)
            + 0.019993 * math.sin(2 * M) + 0.000289 * math.sin(3 * M) - 0.00569) % 360


def mond(jd):
    T = (jd + delta_t(2000 + (jd - 2451545) / 365.25) - 2451545) / 36525
    r = math.radians
    L = 218.3164477 + 481267.88123421 * T - 0.0015786 * T * T
    D = r(297.8501921 + 445267.1114034 * T - 0.0018819 * T * T)
    M = r(357.5291092 + 35999.0502909 * T - 0.0001536 * T * T)
    N = r(134.9633964 + 477198.8675055 * T + 0.0087414 * T * T)
    F = r(93.2720950 + 483202.0175233 * T - 0.0036539 * T * T)
    E = 1 - 0.002516 * T
    s = sum(k * E ** abs(m) * math.sin(d * D + m * M + n * N + f * F) for d, m, n, f, k in MOND)
    s += 3958 * math.sin(r(119.75 + 131.849 * T)) + 1962 * math.sin(r(L) - F)
    return (L + s / 1e6) % 360


def phase(jd):
    return (mond(jd) - sonne(jd)) % 360


def siderisch(jd):
    return (sonne(jd) - 23.853 - 0.0139696 * (jd - 2451545) / 365.25) % 360


def neumonde(jahr):
    """Neumonde (jd UT) von Mitte Dezember des Vorjahrs bis Ende des Jahres."""
    jd, ende = jd_ut(dt.date(jahr, 1, 1), 0) - 20, jd_ut(dt.date(jahr, 12, 31), 24)
    jd += (360 - phase(jd)) / 12.190749
    out = []
    while jd < ende:
        for _ in range(8):
            jd -= ((phase(jd) + 180) % 360 - 180) / 12.190749
        out.append(jd)
        jd += 29.53
    return out


def jd_ut(tag, stunde_ut):
    return tag.toordinal() + 1721424.5 + stunde_ut / 24


def sonnenrand(tag, auf):
    """Sonnenauf- oder -untergang in Neu-Delhi als jd UT."""
    jd = jd_ut(tag, 12 - LAENGE / 15)
    lam = math.radians(sonne(jd))
    eps = math.radians(23.44)
    dek = math.asin(math.sin(eps) * math.sin(lam))
    ra = math.degrees(math.atan2(math.cos(eps) * math.sin(lam), math.cos(lam)))
    mittel = 280.46646 + 0.98564736 * (jd - 2451545)
    zeitgl = ((mittel - ra + 180) % 360 - 180) / 360  # Tage
    b = math.radians(BREITE)
    h = math.degrees(math.acos((math.sin(math.radians(-0.833)) - math.sin(b) * math.sin(dek))
                               / (math.cos(b) * math.cos(dek)))) / 360
    return jd - zeitgl + (-h if auf else h)


def ist_tag(jd):
    """Kalendertag in indischer Zeit (UTC+5:30)."""
    return dt.date.fromordinal(math.floor(jd + 5.5 / 24 - 1721424.5))


def zeitpunkt(neu, grad):
    """Moment, an dem die Phase nach (grad > 0) oder vor (grad < 0) dem Neumond den Wert erreicht."""
    jd = neu + grad / 12.190749
    for _ in range(12):
        jd -= ((phase(jd) - grad + 180) % 360 - 180) / 12.190749
    return jd


def termine(jahr):
    nm = neumonde(jahr)
    widder = [n for n in nm if siderisch(n) < 30 and ist_tag(n).month in (3, 4, 5)]
    waage = [n for n in nm if 180 <= siderisch(n) < 210 and ist_tag(n).month in (10, 11)]
    if not widder or not waage:
        raise SystemExit("Jahr %d: Monat nicht bestimmbar" % jahr)
    b = zeitpunkt(widder[-1], 36)
    tag = ist_tag(b)
    auf = sonnenrand(tag, True)
    if b < auf + (sonnenrand(tag, False) - auf) / 5:
        tag -= TAG
    b2 = zeitpunkt(waage[0], -24)
    dhan = ist_tag(b2)
    if b2 < sonnenrand(dhan, False) + 1 / 60:
        dhan -= TAG
    return tag, dhan


# Selbstpruefung. Dhanteras 1939 bis 1995 und Akshaya Tritiya 1990 laut Suchauszug Drik Panchang; uebrige Termine
# dieser Jahre sind Rechenwerte als Schutz gegen unbemerkte Aenderungen des Skripts.
PROBEN = {1939: ("1939-04-22", "1939-11-08"), 1989: ("1989-05-08", "1989-10-26"),
          1990: ("1990-04-27", "1990-10-16"), 1992: ("1992-05-05", "1992-10-23"),
          1995: ("1995-05-02", "1995-10-21"), 2016: ("2016-05-09", "2016-10-28"),
          2021: ("2021-05-14", "2021-11-02"), 2022: ("2022-05-03", "2022-10-22")}


def main():
    heute = dt.datetime.now(dt.timezone.utc).date()
    for jahr, soll in PROBEN.items():
        ist = tuple(d.isoformat() for d in termine(jahr))
        if ist != soll:
            raise SystemExit("Selbstpruefung: %d ergibt %s statt %s" % (jahr, ist, soll))
    t = [termine(j) for j in range(START.year, heute.year + 1)]
    beschr = {"akshaya_tritiya": "1 am Tag Akshaya Tritiya (indischer Goldkauftag im April/Mai), sonst 0",
              "dhanteras": "1 am Tag Dhanteras (indischer Goldkauftag zwei Tage vor Diwali), sonst 0"}
    neu, meta = {}, {}
    for i, name in enumerate(("akshaya_tritiya", "dhanteras")):
        tage = {x[i] for x in t}
        rows, d = [], START
        while d <= heute:
            rows.append((d.isoformat(), 1 if d in tage else 0))
            d += TAG
        vorfassung.pruefe(os.path.join(OUT, name + ".csv.gz"), rows, ID + ":" + name, art="ereignis")
        neu[name] = rows
        meta[name] = {
            "einheit": "0/1", "beschreibung": beschr[name],
            "quelle_url": "https://github.com/freeggit/pruefstand-daten",
            "verdichtung": "keine (berechneter Kalendertag, indische Zeit, Ort Neu-Delhi)",
            "verfuegbar_nach_tagen": 0,
            "publikation": "taeglich: Termin astronomisch bestimmt und im Voraus bekannt (indische Kalender, Panchang, "
                           "erscheinen vor Jahresbeginn); Regeln siehe Skript.",
            "revidiert": False, "status": "aktiv"}
    os.makedirs(OUT, exist_ok=True)
    for name, rows in neu.items():
        buf = io.BytesIO()
        with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
            gz.write(("datum,wert\n" + "".join("%s,%d\n" % r for r in rows)).encode())
        with open(os.path.join(OUT, name + ".csv.gz"), "wb") as f:
            f.write(buf.getvalue())
        print(name, len(rows), rows[0][0], rows[-1][0], "Ereignisse", sum(v for _, v in rows))
    with open(os.path.join(OUT, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
