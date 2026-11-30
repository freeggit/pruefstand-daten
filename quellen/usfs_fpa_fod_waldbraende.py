#!/usr/bin/env python3
"""NIFC WFIGS: neu erfasste Waldbrand-Einsaetze (Wildfire, Kategorie WF) je UTC-Tag.

Quelle: WFIGS Incident Locations (NIFC, ArcGIS REST, oeffentlich ohne Login/Schluessel)
https://services3.arcgis.com/T4QMspbfLg3qTGWY/arcgis/rest/services/WFIGS_Incident_Locations/FeatureServer/0
Datum = Erfassungszeitpunkt des Einsatzes im System IRWIN (CreatedOnDateTime_dt, UTC),
nicht Entdeckungs- oder Abschlussdatum; kein Filter nach spaeter bekannter Brandgroesse
(sonst Vorgriff). FPA-FOD (1992-2020) wird NICHT verwendet: nachtraegliche Sammlung,
damals nicht oeffentlich. Der laufende UTC-Tag wird weggelassen (unvollstaendig).
Tage ohne Erfassung ab dem ersten Wert = 0 (Zaehlung).
"""
import datetime, gzip, io, json, os, urllib.parse, urllib.request

ID = "usfs_fpa_fod_waldbraende"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D = os.path.join(ROOT, "data", "neu", ID)
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
# Nur zeitnah erfasste Einsaetze (Erfassung hoechstens 3 Tage nach Entdeckung): schliesst
# Massenimporte aelterer Faelle aus (z.B. 2020-01-27, 2019-02-21). Beide Zeitpunkte sind
# bei der Erfassung bekannt, also kein Vorgriff.
F = "IncidentTypeCategory='WF' AND CreatedOnDateTime_dt <= FireDiscoveryDateTime + INTERVAL '3' DAY"
B = "https://services3.arcgis.com/T4QMspbfLg3qTGWY/arcgis/rest/services/WFIGS_Incident_Locations/FeatureServer/0/query"


def q(**p):
    p["f"] = "json"
    req = urllib.request.Request(B + "?" + urllib.parse.urlencode(p), headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        d = json.load(r)
    if "error" in d:
        raise RuntimeError(str(d["error"]))
    return d


def main():
    heute = datetime.datetime.now(datetime.timezone.utc).date()
    st = json.dumps([{"statisticType": "count", "onStatisticField": "OBJECTID", "outStatisticFieldName": "n"}])
    zahl = {}
    for y in range(2014, heute.year + 1):
        for h in ((1, 7), (7, 13)):
            a = datetime.date(y, h[0], 1)
            b = datetime.date(y + 1, 1, 1) if h[1] == 13 else datetime.date(y, h[1], 1)
            w = (F + " AND CreatedOnDateTime_dt >= TIMESTAMP '%s 00:00:00' "
                 "AND CreatedOnDateTime_dt < TIMESTAMP '%s 00:00:00'" % (a, b))
            d = q(where=w, outStatistics=st, groupByFieldsForStatistics="CAST(CreatedOnDateTime_dt AS DATE)")
            if d.get("exceededTransferLimit"):
                raise RuntimeError("Transferlimit ueberschritten")
            for f in d.get("features", []):
                at = f["attributes"]
                key = [k for k in at if k != "n"][0]
                t = datetime.datetime.fromtimestamp(at[key] / 1000, datetime.timezone.utc).date()
                if not (a <= t < b):
                    raise RuntimeError("Datum ausserhalb Fenster: %s" % t)
                zahl[t] = zahl.get(t, 0) + int(at["n"])
    # Kontrolle: Summe gegen Gesamtzahl
    tot = q(where=F + " AND CreatedOnDateTime_dt < TIMESTAMP '%s 00:00:00'" % heute,
            returnCountOnly="true")["count"]
    s = sum(v for t, v in zahl.items() if t < heute)
    if s != tot:
        raise RuntimeError("Summe %d != Gesamtzahl %d" % (s, tot))
    erste = min(zahl)
    t = erste
    zeilen = ["datum,wert"]
    while t < heute:
        zeilen.append("%s,%d" % (t.isoformat(), zahl.get(t, 0)))
        t += datetime.timedelta(days=1)
    os.makedirs(D, exist_ok=True)
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as g:
        g.write(("\n".join(zeilen) + "\n").encode())
    with open(os.path.join(D, "wf_einsaetze_neu.csv.gz"), "wb") as f:
        f.write(buf.getvalue())
    meta = {"wf_einsaetze_neu": {
        "einheit": "Anzahl neu erfasster Waldbrand-Einsaetze je UTC-Tag",
        "beschreibung": "Neu im US-Einsatzsystem IRWIN erfasste Wildfire-Einsaetze (WFIGS, Kategorie WF, ohne kontrollierte Braende RX), je Erfassungstag UTC, alle Groessen, nur Einsaetze mit Erfassung hoechstens 3 Tage nach Entdeckung (ohne Massenimporte). Abdeckung steigt bis 2020 (Einfuehrung IRWIN), Strukturbruch beachten.",
        "quelle_url": B,
        "verdichtung": "Summe (Anzahl Datensaetze mit Erfassung <= Entdeckung + 3 Tage) je UTC-Tag nach CreatedOnDateTime_dt; Tage ohne Erfassung 0",
        "verfuegbar_nach_tagen": 1,
        "revidiert": False,
        "publikation": "taeglich: WFIGS-Dienst der NIFC wird laufend (alle paar Minuten) aus IRWIN aktualisiert (NIFC Open Data, WFIGS Incident Locations); oeffentliches Portal erst seit etwa 2020, Erfassungszeitpunkt selbst ist fest. Doppelerfassungen koennen nachtraeglich geloescht werden.",
        "status": "aktiv"}}
    with open(os.path.join(D, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    print("OK", erste, len(zeilen) - 1)


if __name__ == "__main__":
    main()
