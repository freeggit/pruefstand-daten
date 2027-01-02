#!/usr/bin/env python3
# Japanisches Finanzministerium (MOF): Auktionen nominaler Staatsanleihen mit 10 bis 40 Jahren Laufzeit ab 1987.
# Historie aus der Excel-Datei des MOF, danach die Ergebnisseiten des Auktionskalenders (Datei hinkt 1 bis 2 Monate nach).
import datetime
import gzip
import json
import os
import re
import struct
import urllib.request

import vorfassung

ID = "mof_jgb_auktionen"
UA = "pruefstand-daten/1.2 (public research mirror; github.com/freeggit/pruefstand-daten)"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "neu", ID)
SEITE = "https://www.mof.go.jp/english/policy/jgbs/auction/past_auction_results/index.html"
XLS = "https://www.mof.go.jp/english/policy/jgbs/auction/past_auction_results/Auction_Results_for_JGBs.xls"
KALENDER = "https://www.mof.go.jp/jgbs/auction/calendar/%02d%02d.htm"
BLAETTER = {"10年債": 10, "20年債": 20, "30年債": 30, "40年債": 40}
START = datetime.date(1987, 9, 1)  # erste 20-jaehrige Auktion der Datei
FENSTER = 12  # Vergleich mit den letzten 12 Auktionen derselben Laufzeit
MIN_ZEILEN = 1120


def hole(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read()


# --- Kleiner Leser fuer das alte Excel-Format (OLE2-Behaelter, BIFF8) ---
def workbook(b):
    ss=1<<struct.unpack_from('<H',b,30)[0]; ms=1<<struct.unpack_from('<H',b,32)[0]
    sec=lambda i:b[(i+1)*ss:(i+2)*ss]
    nf,=struct.unpack_from('<I',b,44); dirs,=struct.unpack_from('<I',b,48); cut,=struct.unpack_from('<I',b,56)
    mf,=struct.unpack_from('<I',b,60); dx,nd=struct.unpack_from('<II',b,68)
    dif=list(struct.unpack_from('<109I',b,76))
    while nd and dx<0xFFFFFFFA:
        x=struct.unpack('<%dI'%(ss//4),sec(dx)); dif+=x[:-1]; dx=x[-1]
    fat=[]
    for i in dif:
        if i<0xFFFFFFFA: fat+=struct.unpack('<%dI'%(ss//4),sec(i))
    def ch(i):
        o=[]
        while i<0xFFFFFFFA: o.append(sec(i)); i=fat[i]
        return b''.join(o)
    d=ch(dirs); root=None
    for p in range(0,len(d),128):
        e=d[p:p+128]; n=e[:max(0,struct.unpack_from('<H',e,64)[0]-2)].decode('utf-16le'); st,sz=struct.unpack_from('<II',e,116)
        if n in('Workbook','Book'):
            assert sz>=cut; return ch(st)[:sz]
def sst(parts):
    pi=0;pos=0;out=[]
    data=parts[0]; n=struct.unpack_from('<I',data,4)[0]; pos=8
    for _ in range(n):
        if pos>=len(data): pi+=1; data=parts[pi]; pos=0
        cc,fl=struct.unpack_from('<HB',data,pos); pos+=3; rt=ex=0
        if fl&8: rt,=struct.unpack_from('<H',data,pos); pos+=2
        if fl&4: ex,=struct.unpack_from('<I',data,pos); pos+=4
        w=fl&1; s=''
        while cc:
            k=min(cc,(len(data)-pos)>>w)
            s+=data[pos:pos+(k<<w)].decode('utf-16le' if w else 'latin-1'); pos+=k<<w; cc-=k
            if cc: pi+=1; data=parts[pi]; w=data[0]&1; pos=1
        sk=rt*4+ex
        while sk:
            k=min(sk,len(data)-pos); pos+=k; sk-=k
            if sk: pi+=1; data=parts[pi]; pos=0
        out.append(s)
    return out
def rk(v):
    x=float(struct.unpack('<i',struct.pack('<I',v))[0]>>2) if v&2 else struct.unpack('<d',struct.pack('<Q',(v&0xFFFFFFFC)<<32))[0]
    return x/100 if v&1 else x
def sheets(b):
    w=workbook(b); p=0; recs=[]
    while p+4<=len(w):
        t,l=struct.unpack_from('<HH',w,p); recs.append((p,t,w[p+4:p+4+l])); p+=4+l
    names={}; S=[]; res={}; cur=None
    for i,(p,t,d) in enumerate(recs):
        if t==0x85:
            n=d[6]; names[struct.unpack_from('<I',d)[0]]=d[8:8+n*(1+(d[7]&1))].decode('utf-16le' if d[7]&1 else 'latin-1')
        elif t==0xFC:
            parts=[d]; j=i+1
            while recs[j][1]==0x3C: parts.append(recs[j][2]); j+=1
            S=sst(parts)
        elif t==0x809 and p in names: cur=res.setdefault(names[p],{})
        elif cur is None: continue
        elif t==0xFD: r,c,_,x=struct.unpack('<HHHI',d); cur.setdefault(r,{})[c]=S[x]
        elif t==0x203: r,c,_,x=struct.unpack('<HHHd',d); cur.setdefault(r,{})[c]=x
        elif t==0x27E: r,c,_,x=struct.unpack('<HHHI',d); cur.setdefault(r,{})[c]=rk(x)
        elif t==0xBD:
            r,c=struct.unpack_from('<HH',d)
            for k in range((len(d)-6)//6): cur.setdefault(r,{})[c+k]=rk(struct.unpack_from('<I',d,4+6*k+2)[0])
        elif t==6 and d[12:14]!=b'\xff\xff': r,c,_,x=struct.unpack_from('<HHHd',d); cur.setdefault(r,{})[c]=x
    return res

# --- Auktionen ---
def aus_datei():
    erg = {}
    ende = None
    mappe = sheets(hole(XLS))
    for name, s in mappe.items():
        kopf = s.get(3, {})
        sp = [c for c, v in kopf.items() if str(v).startswith("Auction Date")]
        if not sp:
            raise SystemExit("Spaltenaufbau geaendert: Blatt %s" % name)
        for k in s:
            v = s[k].get(sp[0])
            if k > 4 and isinstance(v, float):
                t = datetime.date(1899, 12, 30) + datetime.timedelta(days=int(v))
                ende = max(ende or t, t)
                if name in BLAETTER:
                    geb = [c for c, x in kopf.items() if str(x).startswith("Amounts of Competitive Bids")]
                    zug = [c for c, x in kopf.items() if str(x).strip() == "Amounts of Bids Accepted"]
                    g, z = s[k].get(geb[0]), s[k].get(zug[0])
                    if not (isinstance(g, float) and isinstance(z, float) and z > 0):
                        raise SystemExit("Betrag fehlt: %s %s" % (name, t))
                    if (BLAETTER[name], t) in erg:
                        raise SystemExit("Doppelte Auktion: %s %s" % (name, t))
                    erg[(BLAETTER[name], t)] = (g, z)
    if set(BLAETTER) - set(mappe) or len(erg) < MIN_ZEILEN:
        raise SystemExit("Datei unvollstaendig: %d Auktionen" % len(erg))
    return erg, ende


def text(h):
    return re.sub(r"\s+", "", re.sub(r"<[^>]*>", "", h))


def betrag(t):
    """Betrag wie 2兆513億円 in 100 Mio. Yen."""
    m = re.fullmatch(r"(?:([\d,]+)兆)?(?:([\d,]+)億)?(?:[\d,]+万)?円", t)
    if not m or not (m.group(1) or m.group(2)):
        raise SystemExit("Betrag nicht lesbar: %s" % t)
    return 10000.0 * int((m.group(1) or "0").replace(",", "")) + int((m.group(2) or "0").replace(",", ""))


def aus_kalender(jahr, monat, gestern):
    seite = hole(KALENDER % (jahr % 100, monat)).decode("utf-8")
    erg, n = {}, 0
    for zeile in re.findall(r"<tr.*?</tr>", seite, re.S):
        t = text(zeile)
        m = re.match(r"(\d+)月(\d+)日（.）(\d+)年利付国債(?:\(第\d+回\)|(?=詳細))", t)  # kuenftige Auktionen noch ohne Nummer
        if not m:
            continue
        if int(m.group(1)) != monat:
            raise SystemExit("Kalenderseite %d-%02d nennt Monat %s" % (jahr, monat, m.group(1)))
        n += 1
        tag, jahre = datetime.date(jahr, monat, int(m.group(2))), int(m.group(3))
        if tag > gestern or jahre not in BLAETTER.values():
            continue
        link = re.search(r'href="\s*([^"]*/resul%s\.htm)"' % tag.strftime("%Y%m%d"), zeile)
        if not link:
            raise SystemExit("Ergebnis fehlt: %d Jahre, %s" % (jahre, tag))
        r = text(hole(link.group(1)).decode("utf-8"))
        if "%d年利付国債（第" % jahre not in r:
            raise SystemExit("Falsche Ergebnisseite: %s" % link.group(1))
        b = (re.search(r"価格競争入札について\(1\)応募額(.*?円)\(2\)募入決定額(.*?円)", r)
             or re.search(r"6．応募額(.*?円)7．募入決定額(.*?円)", r))  # 40 Jahre: Renditeauktion, anderer Aufbau
        if not b:
            raise SystemExit("Ergebnisseite nicht lesbar: %s" % link.group(1))
        erg[(jahre, tag)] = (betrag(b.group(1)), betrag(b.group(2)))
    if not n:
        raise SystemExit("Kalenderseite %d-%02d ohne Auktionen" % (jahr, monat))
    return erg


def main():
    gestern = datetime.datetime.now(datetime.timezone.utc).date() - datetime.timedelta(days=1)
    erg, ende = aus_datei()
    j, m = ende.year, ende.month
    while (j, m) <= (gestern.year, gestern.month):
        for k, v in aus_kalender(j, m, gestern).items():
            if k in erg and any(abs(a - b) > 1.01 for a, b in zip(erg[k], v)):
                raise SystemExit("Datei und Ergebnisseite widersprechen sich: %s" % (k,))
            erg.setdefault(k, v)
        j, m = (j + 1, 1) if m == 12 else (j, m + 1)
    lang, schwach = set(), set()
    for jahre in BLAETTER.values():
        q = [(t, g / z) for (l, t), (g, z) in sorted(erg.items()) if l == jahre and t <= gestern]
        for i, (t, wert) in enumerate(q):
            lang.add(t)
            if i >= FENSTER and wert < min(x for _, x in q[i - FENSTER:i]):
                schwach.add(t)
    tage = [START + datetime.timedelta(days=i) for i in range((gestern - START).days + 1)]
    pfad = {n: os.path.join(OUT_DIR, n + ".csv.gz") for n in ("auktion_lang", "schwache_auktion_lang")}
    daten = {n: [(t.isoformat(), 1 if t in e else 0) for t in tage]
             for n, e in (("auktion_lang", lang), ("schwache_auktion_lang", schwach))}
    for n in pfad:
        vorfassung.pruefe(pfad[n], daten[n], ID + ":" + n, art="ereignis")
    os.makedirs(OUT_DIR, exist_ok=True)
    for n, ziel in pfad.items():
        with open(ziel + ".tmp", "wb") as f:
            with gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0) as g:
                g.write(("datum,wert\n" + "".join("%s,%d\n" % z for z in daten[n])).encode("utf-8"))
        os.replace(ziel + ".tmp", ziel)
    pub = ("taeglich (MOF: Ergebnisseite am Auktionstag, z.B. Auktion vom 2026-12-24 mit Zeitstempel "
           "2026-12-24 03:35 UTC, also 12:35 in Tokio)")
    gemein = {"einheit": "0/1 (1 = Ereignistag)", "quelle_url": SEITE, "verfuegbar_nach_tagen": 0,
              "revidiert": False, "verdichtung": "Ereignistag 0/1"}
    herkunft = " Quelle: Ministry of Finance Japan, Public Data License 1.0, vom Projekt bearbeitet."
    meta = {
        "auktion_lang": dict(gemein, publikation=pub + "; Termine vorab im Auktionskalender",
            beschreibung="1 an Tagen mit Auktion nominaler japanischer Staatsanleihen mit 10, 20, 30 oder 40 Jahren "
                         "Laufzeit, sonst 0. Ohne inflationsindexierte, variable, GX-Anleihen und "
                         "Liquiditaetsauktionen." + herkunft),
        "schwache_auktion_lang": dict(gemein, publikation=pub,
            beschreibung="1, wenn bei einer Auktion nominaler japanischer Staatsanleihen (10, 20, 30, 40 Jahre) das "
                         "Verhaeltnis Gebote zu Zuteilung (Preiswettbewerb) unter dem tiefsten Wert der "
                         "vorangehenden 12 Auktionen derselben Laufzeit lag, sonst 0; nur Werte bis zum Auktionstag." + herkunft),
    }
    with open(os.path.join(OUT_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2, sort_keys=True)


if __name__ == "__main__":
    main()
