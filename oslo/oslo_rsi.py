"""Finner større aksjer på Oslo Børs der RSI falt under 30 i dag, med siste børsmelding."""
import csv, datetime as dt, io, json, pathlib, re, statistics, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
import oslo_felles as f

GRENSE = 30
MIN_OMSETNING = 10e6   # kroner på en vanlig dag
MAKS = 5
RESERVE = pathlib.Path(__file__).parent / "borsliste.json"
EURONEXT = "https://live.euronext.com/en/pd_es/data/stocks/download?mics="

def borsliste():
    """Alle tickere på Oslo Børs, Expand og Growth. Bruker lagret liste hvis børsens side ikke svarer."""
    try:
        ut = []
        for marked in ("XOSL", "XOAS", "MERK"):
            data = urllib.parse.urlencode({"args[fType]": "csv", "args[fSeparator]": ";", "args[dSeparator]": ".", "args[dFormat]": "d/m/Y"}).encode()
            with urllib.request.urlopen(urllib.request.Request(EURONEXT + marked, data, {"User-Agent": "Mozilla/5.0"}), timeout=30) as r:
                ut += [rad[2] for rad in csv.reader(io.StringIO(r.read().decode("utf-8-sig")), delimiter=";") if len(rad) > 10 and rad[0] != "Name"]
        if len(ut) > 150:
            return ut, "børsen"
    except Exception:
        pass
    return json.loads(RESERVE.read_text()), "reservelisten"

def rsi(c, n=14):
    """RSI med Wilders glatting for de to siste dagene: (i går, i dag)."""
    d = [b - a for a, b in zip(c, c[1:])]
    opp, ned = sum(max(x, 0) for x in d[:n]) / n, sum(max(-x, 0) for x in d[:n]) / n
    ut = []
    for x in d[n:]:
        opp, ned = (opp * (n - 1) + max(x, 0)) / n, (ned * (n - 1) + max(-x, 0)) / n
        ut.append(100 - 100 / (1 + opp / ned) if ned else 100.0)
    return ut[-2], ut[-1]

def hent_kurs(ticker):
    """(ticker, navn, [(dato, kurs, omsetning)]). None hvis kursen ikke kunne hentes."""
    for vert in ("query1", "query2"):
        try:
            url = f"https://{vert}.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(ticker + '.OL')}?range=1y&interval=1d"
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=15) as r:
                x = json.load(r)["chart"]["result"][0]
            q, m = x["indicators"]["quote"][0], x["meta"]
            serie = {dt.datetime.fromtimestamp(t, f.OSLO).date(): (k, k * (v or 0)) for t, k, v in zip(x["timestamp"], q["close"], q["volume"]) if k}
            if m.get("regularMarketPrice") and m.get("regularMarketTime"):
                d = dt.datetime.fromtimestamp(m["regularMarketTime"], f.OSLO).date()
                serie[d] = (m["regularMarketPrice"], serie.get(d, (0, 0))[1])
            return ticker, m.get("longName") or m.get("shortName") or ticker, [(d, *v) for d, v in sorted(serie.items())]
        except Exception:
            continue
    return None

def hent_alle():
    tickere, kilde = borsliste()
    with ThreadPoolExecutor(8) as p:
        kurser = [k for k in p.map(hent_kurs, tickere) if k]
    print(f"RSI-sjekk: {len(kurser)} av {len(tickere)} aksjer hentet, liste fra {kilde}.")
    return kurser, len(tickere)

def finn(kurser, dag):
    """Større aksjer der RSI gikk fra 30 eller mer til under 30 på denne dagen, mest omsatt først."""
    ut = []
    for ticker, navn, serie in kurser:
        s = [x for x in serie if x[0] <= dag]
        if len(s) < 60 or s[-1][0] != dag:
            continue
        omsetning = statistics.median(x[2] for x in s[-61:-1])
        if omsetning < MIN_OMSETNING:
            continue
        for_, na = rsi([x[1] for x in s])
        if na < GRENSE <= for_:
            ut.append((omsetning, ticker, re.sub(r"^P/F\s+|\s+(ASA|AS|A/S|S\.A\.|Ltd\.?|Limited|plc|SE|AB \(publ\))$", "", navn), na, s[-1][1], s[-1][1] / s[-22][1] - 1))
    return sorted(ut, reverse=True)

def siste_melding(tickere, dag):
    """{ticker: (dato, tittel, nummer)} for de siste sju dagene, og om alle dagene kunne leses."""
    ut, hele = {}, True
    for n in range(8):
        d = dag - dt.timedelta(n)
        try:
            svar = f.hent_json(f"{f.NEWSWEB}list?fromDate={d}&toDate={d}")["data"]
        except Exception:
            hele = False
            continue
        hele = hele and not svar.get("overflow")
        for m in sorted(svar["messages"], key=lambda m: m["publishedTime"], reverse=True):
            kat = {c["category_no"].strip().upper() for c in m["category"]}
            if (m["issuerSign"] in tickere and m["issuerSign"] not in ut and not m["test"] and not (kat and kat <= f.SKJUL)
                    and not m["title"].upper().startswith("OSLO BØRS")):
                ut[m["issuerSign"]] = (d, m["title"].strip(), m["id"])
    return ut, hele

def linjer(kurser, antall, dag):
    ut = ["", "📉 Lav RSI blant større aksjer på børsen"]
    if len(kurser) < antall * 0.8:
        return ut + ["⚠️ Fikk ikke hentet nok kurser til å sjekke dette i dag."]
    funn = finn(kurser, dag)
    if not funn:
        return ut + ["Ingen nye under 30 i dag."]
    nytt, hele = siste_melding({x[1] for x in funn[:MAKS]}, dag)
    for _, ticker, navn, verdi, kurs, mnd in funn[:MAKS]:
        ut.append(f"• {navn}: RSI {f.tall(verdi, 1)}, {f.tall(kurs)} kr ({f.pst(mnd)} siste måned)")
        if ticker in nytt:
            d, tittel, nr = nytt[ticker]
            ut.append(f"  Siste melding {d.day}. {f.MND[d.month - 1]}: {tittel[:110]}. newsweb.oslobors.no/message/{nr}")
        else:
            ut.append("  Ingen børsmelding siste uke." if hele else "  Fikk ikke sjekket alle børsmeldingene.")
    if len(funn) > MAKS:
        ut.append(f"… og {len(funn) - MAKS} til. Når mange faller samtidig, er det ofte hele børsen som faller.")
    return ut + ["Aksjen har falt fort. Finn ut hvorfor før du ser på det som en mulighet."]
