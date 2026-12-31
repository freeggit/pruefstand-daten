#!/usr/bin/env python3
# CMS/HCFA: jaehrliche Medicare-Verguetungsregeln (Entwurf und Endfassung) je Tag der Auslegung beim Federal Register.
import datetime
import gzip
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

ID = "cms_verguetungsregeln"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
CACHE = os.path.join(OUT_DIR, "cache.json")  # Dokumentnummer -> Auslegungstag (steht im gedruckten Dokument fest)
API = "https://www.federalregister.gov/api/v1/"
TEXT = "https://www.govinfo.gov/content/pkg/FR-%s/html/%s.htm"
AMT = ("centers-for-medicare-medicaid-services", "health-care-finance-administration")
BEGRIFFE = ('"prospective payment system"', '"physician fee schedule"')
TITEL = re.compile(r"prospective payment|physician fee schedule", re.I)
# Berichtigungen, Fristverlaengerungen, Sitzungen usw. setzen keine neuen Saetze.
NEBEN = re.compile(r"correct|delay|extension|reopen|meeting|intent|confirm|withdraw|advance notice", re.I)
FILED = re.compile(r"\[FR Doc\.?\s*([\w-]+)\s+Filed\s+(\d{1,2})-(\d{1,2})-(\d{2,4})", re.I)
NACHDRUCK = re.compile(r"[RCZX]\d")  # Nachdruck oder Berichtigung einer schon gezaehlten Regel
MIN_SEITEN = 10
START = datetime.date(1996, 1, 1)  # 1995 fehlt bei einer Regel (X95-11208) der Auslegungstag
MIN_DOKUMENTE = 300


def hole(url, kopf=None):
    for versuch in range(3):
        try:
            req = urllib.request.Request(url, headers=dict({"User-Agent": UA}, **(kopf or {})))
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            if e.code < 500 or versuch == 2:
                raise
        except OSError:
            if versuch == 2:
                raise
        time.sleep(3)


def dokumente():
    gefunden = {}
    for begriff in BEGRIFFE:
        for amt in AMT:
            seite = 1
            while True:
                q = [("conditions[agencies][]", amt), ("conditions[type][]", "RULE"),
                     ("conditions[type][]", "PRORULE"), ("conditions[term]", begriff),
                     ("per_page", "1000"), ("page", seite)]
                q += [("fields[]", f) for f in ("document_number", "publication_date", "title", "action", "page_length")]
                j = json.loads(hole(API + "documents.json?" + urllib.parse.urlencode(q)))
                for d in j.get("results", []):
                    gefunden[d["document_number"]] = d
                if seite >= j.get("total_pages", 1):
                    break
                seite += 1
    return [d for d in gefunden.values()
            if TITEL.search(d["title"]) and not NEBEN.search((d["action"] or "") + " " + d["title"])
            and (d["page_length"] or 0) >= MIN_SEITEN and not NACHDRUCK.match(d["document_number"])
            and d["publication_date"] >= START.isoformat()]


def auslegungstag(d):
    url = TEXT % (d["publication_date"], d["document_number"])
    for laenge in (900, 6000):
        treffer = FILED.findall(hole(url, {"Range": "bytes=-%d" % laenge}).decode("latin1"))
        treffer = [t for t in treffer if t[0] == d["document_number"]]
        if treffer:
            _, m, t, j = treffer[-1]
            j = int(j)
            j += 0 if j > 99 else (1900 if j > 90 else 2000)
            tag = datetime.date(j, int(m), int(t))
            abstand = (datetime.date.fromisoformat(d["publication_date"]) - tag).days
            if not 0 <= abstand <= 60:
                raise SystemExit("Auslegungstag unplausibel: %s %s" % (url, tag))
            return tag.isoformat()
    raise SystemExit("Kein Auslegungstag im Dokument: %s" % url)


def main():
    gestern = datetime.datetime.now(datetime.timezone.utc).date() - datetime.timedelta(days=1)
    docs = dokumente()
    if len(docs) < MIN_DOKUMENTE:
        raise SystemExit("Unvollstaendige Liste: nur %d Dokumente" % len(docs))
    os.makedirs(OUT_DIR, exist_ok=True)
    cache = {}
    if os.path.isfile(CACHE):
        with open(CACHE, encoding="utf-8") as f:
            cache = json.load(f)
    try:
        offen = [d for d in docs if d["document_number"] not in cache]
        with ThreadPoolExecutor(4) as pool:
            auftraege = [(d["document_number"], pool.submit(auslegungstag, d)) for d in offen]
            fehler = []
            for nr, a in auftraege:
                try:
                    cache[nr] = a.result()
                except (Exception, SystemExit) as e:
                    fehler.append("%s: %s" % (nr, e))
        if fehler:
            raise SystemExit("%d Dokumente ohne Auslegungstag, z.B. %s" % (len(fehler), fehler[:12]))
    finally:
        with open(CACHE, "w", encoding="utf-8") as f:
            json.dump(cache, f, indent=0, sort_keys=True)
    regeln = {d["document_number"]: cache[d["document_number"]] for d in docs}
    # Bereits ausgelegt, aber noch nicht gedruckt: sonst stuende dort zuerst faelschlich 0.
    for x in json.loads(hole(API + "public-inspection-documents/current.json"))["results"]:
        if x.get("filed_at") and "centers-for-medicare-medicaid-services" in [a.get("slug") for a in x["agencies"]] \
                and x.get("type") in ("Rule", "Proposed Rule") and TITEL.search(x["title"] or "") \
                and not NEBEN.search(" ".join(str(x.get(k) or "") for k in ("title", "toc_doc", "subject_1"))) \
                and (x.get("num_pages") or 0) >= 3 * MIN_SEITEN:
            regeln.setdefault(x["document_number"], x["filed_at"][:10])
    anzahl = {}
    for tag in regeln.values():
        anzahl[tag] = anzahl.get(tag, 0) + 1
    text = "datum,wert\n"
    for i in range((gestern - START).days + 1):
        t = (START + datetime.timedelta(days=i)).isoformat()
        text += "%s,%d\n" % (t, anzahl.get(t, 0))
    ziel = os.path.join(OUT_DIR, "regeln_ausgelegt.csv.gz")
    with open(ziel + ".tmp", "wb") as f:
        with gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0) as g:
            g.write(text.encode("utf-8"))
    os.replace(ziel + ".tmp", ziel)
    meta = {"regeln_ausgelegt": {
        "einheit": "Anzahl Regeln je Tag",
        "beschreibung": "Zahl der Medicare-Verguetungsregeln (Entwurf oder Endfassung; Spital stationaer und ambulant, "
                        "Aerzte, Heimpflege, Pflegeheime, Reha, Psychiatrie, Langzeitpflege, Dialyse), die an diesem Tag "
                        "beim Office of the Federal Register oeffentlich ausgelegt wurden; 0 an allen anderen "
                        "Kalendertagen. Ohne Berichtigungen, Fristverlaengerungen und Dokumente unter %d Seiten." % MIN_SEITEN,
        "quelle_url": "https://www.federalregister.gov/agencies/centers-for-medicare-medicaid-services",
        "verdichtung": "Anzahl je Auslegungstag («Filed» im Dokument), nicht je Drucktag",
        "verfuegbar_nach_tagen": 1,
        "publikation": "taeglich (44 U.S.C. 1503: Dokumente werden mit Tag und Stunde der Einreichung sofort oeffentlich "
                       "ausgelegt; in einer Stichprobe von 60 Regeln 43-mal ab 16 Uhr Ostkueste, darum 1 Tag)",
        "revidiert": False}}
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
