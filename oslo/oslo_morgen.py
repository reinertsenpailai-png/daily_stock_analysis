"""Morgenrapport før Oslo Børs åpner, på enkelt norsk. Bare lekepenger, ingen handel.

Uten --send vises den bare på skjermen. Med --send går den til Telegram på dager børsen er åpen.
--alltid sender også når børsen er stengt.
"""
import datetime as dt, json, os, pathlib, sys, time, urllib.parse, urllib.request
import oslo_rapport as o

FORKLAR = {
    "INNSIDEINFORMASJON": "Viktig nyhet som kan flytte kursen",
    "MELDEPLIKTIG HANDEL FOR PRIMÆRINNSIDERE": "Noen i ledelsen, eller deres nærmeste, har handlet aksjer",
    "UTSTEDERS MELDEPLIKT VED HANDEL I EGNE AKSJER": "Selskapet handler sine egne aksjer",
    "ANNEN INFORMASJONSPLIKTIG REGULATORISK INFORMASJON": "Pliktig informasjon fra selskapet",
    "HALVÅRSRAPPORT": "Nytt regnskap",
    "ÅRSRAPPORT": "Nytt regnskap",
    "EKS.DATO": "Fra i dag følger ikke neste utbytte med aksjen",
    "FLAGGING": "En stor eier har kjøpt eller solgt mye",
}
MAKS_MELDINGER = 8

def paske(y):
    a = y % 19; b, c = divmod(y, 100); d, e = divmod(b, 4); g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30; i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7; m = (a + 11 * h + 22 * l) // 451
    mnd, dag = divmod(h + l - 7 * m + 114, 31)
    return dt.date(y, mnd, dag + 1)

def stengt(d):
    faste = {(1, 1), (5, 1), (5, 17), (12, 24), (12, 25), (12, 26), (12, 31)}
    return d.weekday() > 4 or (d.month, d.day) in faste or (d - paske(d.year)).days in (-3, -2, 1, 39, 50)

def forrige_slutt(na):
    """Tidspunktet Oslo Børs sist stengte før i dag."""
    d = na.date() - dt.timedelta(1)
    while stengt(d):
        d -= dt.timedelta(1)
    kl = dt.time(13, 0) if (d - paske(d.year)).days == -4 else dt.time(16, 20)
    return dt.datetime.combine(d, kl, o.OSLO)

def hent_json(url):
    for forsok in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=20) as r:
                return json.load(r)
        except (OSError, ValueError):
            if forsok == 2:
                raise
            time.sleep(3)

def yahoo(symbol, periode, intervall):
    return hent_json(f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}"
                     f"?range={periode}&interval={intervall}")["chart"]["result"][0]

def bors_ute(symbol, navn, na, slutt):
    """Endring i siste handelsdag på en utenlandsk børs."""
    try:
        m = yahoo(symbol, "1d", "1d")["meta"]
        sist = dt.datetime.fromtimestamp(m["regularMarketTime"], o.OSLO)
        if sist < slutt:
            return f"{navn}: stengt siden sist"
        apen = m["currentTradingPeriod"]["regular"]["start"] <= na.timestamp() < m["currentTradingPeriod"]["regular"]["end"]
        return f"{navn}: {o.pst(m['regularMarketPrice'] / m['chartPreviousClose'] - 1)}{' så langt i dag' if apen else ''}"
    except Exception:
        return f"{navn}: fant ingen tall"

def siden_slutt(symbol, navn, enhet, slutt):
    """Pris nå, og endring siden Oslo Børs stengte sist."""
    try:
        r = yahoo(symbol, "10d", "15m")
        for_slutt = [k for t, k in zip(r["timestamp"], r["indicators"]["quote"][0]["close"])
                     if k is not None and t + 900 <= slutt.timestamp() + 600]
        pris = r["meta"]["regularMarketPrice"]
        return f"{navn}: {o.tall(pris)} {enhet} ({o.pst(pris / for_slutt[-1] - 1)})"
    except Exception:
        return f"{navn}: fant ingen tall"

def meldinger(tegn, fra, til):
    """Børsmeldinger fra selskapene. None betyr at de ikke kunne hentes."""
    ut, d = {}, fra.date()
    try:
        while d <= til.date():
            svar = hent_json(f"https://api3.oslo.oslobors.no/v1/newsreader/list?fromDate={d}&toDate={d}")["data"]
            if svar.get("overflow"):
                return None
            for m in svar["messages"]:
                tid = dt.datetime.fromisoformat(m["publishedTime"].replace("Z", "+00:00")).astimezone(o.OSLO)
                if m["issuerSign"] in tegn and fra <= tid <= til and not m["test"] and not m["correctedByMessageId"]:
                    ut[m["id"]] = (tid, tegn[m["issuerSign"]], m["title"].strip(), [c["category_no"] for c in m["category"]], m["id"])
            d += dt.timedelta(1)
    except Exception:
        return None
    return sorted(ut.values(), reverse=True)

def lag(liste, na):
    slutt = forrige_slutt(na)
    d = na.date()
    nar = "i går" if (d - slutt.date()).days == 1 else o.UKEDAG[slutt.weekday()]
    ut = [f"☀️ God morgen! {o.UKEDAG[d.weekday()].capitalize()} {d.day}. {o.MND[d.month - 1]}"]
    if stengt(d):
        ut.append("Oslo Børs er stengt i dag.")
    elif (d - paske(d.year)).days == -4:
        ut.append("Oslo Børs åpner kl. 09.00 og stenger tidligere enn vanlig i dag.")
    else:
        ut.append("Oslo Børs åpner kl. 09.00.")
    ut += ["", "🌍 Børsene ute", bors_ute("^GSPC", "USA (S&P 500)", na, slutt), bors_ute("^IXIC", "USA, mest teknologi (Nasdaq)", na, slutt),
           bors_ute("^N225", "Japan (Nikkei)", na, slutt), "Oslo åpner ofte i samme retning som USA sluttet, men ikke alltid."]
    ut += ["", f"🛢️ Olje og kroner, endring siden Oslo stengte {nar}", siden_slutt("BZ=F", "Olje (Brent)", "dollar fatet", slutt),
           siden_slutt("NOK=X", "Én dollar", "kr", slutt), siden_slutt("EURNOK=X", "Én euro", "kr", slutt)]
    ut += ["", f"📰 Nytt fra selskapene dine siden {nar}"]
    ms = meldinger({a["symbol"].removesuffix(".OL"): a["navn"] for a in liste["aksjer"]}, slutt, na)
    if ms is None:
        ut.append("⚠️ Fikk ikke hentet børsmeldingene. Se newsweb.oslobors.no.")
    elif not ms:
        ut.append("Ingen nye børsmeldinger.")
    else:
        for tid, navn, tittel, kat, nr in ms[:MAKS_MELDINGER]:
            hva = FORKLAR.get(kat[0].strip().upper(), kat[0].strip().capitalize()) if kat else "Børsmelding"
            ut += [f"• {navn}: {tittel[:160]}", f"  {hva}. newsweb.oslobors.no/message/{nr}"]
        if len(ms) > MAKS_MELDINGER:
            ut.append(f"… og {len(ms) - MAKS_MELDINGER} til på newsweb.oslobors.no")
    try:
        start = sum(a["antall"] * a["startkurs"] for a in liste["aksjer"])
        verdi = sum(a["antall"] * [k for dag, k in o.hent(a["symbol"]) if dag < d][-1] for a in liste["aksjer"])
        ut += ["", f"💼 Lekeporteføljen da børsen stengte {nar}: {o.tall(verdi, 0)} kr ({o.pst(verdi / start - 1)} siden start)"]
    except (RuntimeError, IndexError):
        ut += ["", "💼 Lekeporteføljen vises ikke, fordi en kurs mangler."]
    return "\n".join(ut + ["", "Dette er øving med lekepenger, ikke råd om å kjøpe eller selge."])

def main():
    na = dt.datetime.now(o.OSLO)
    if "--send" in sys.argv and stengt(na.date()) and "--alltid" not in sys.argv:
        print("Oslo Børs er stengt i dag, sender ingenting.")
        return
    liste = json.loads(os.environ.get("OSLO_LISTE") or (pathlib.Path(__file__).parent / "oslo_liste.json").read_text())
    tekst = lag(liste, na)
    if "--send" in sys.argv:
        o.send(tekst)
        print("Morgenrapporten er sendt.")
    else:
        print(tekst)

if __name__ == "__main__":
    main()
