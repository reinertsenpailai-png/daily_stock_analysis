"""Morgenrapport før Oslo Børs åpner, på enkelt norsk. Bare lekepenger, ingen handel.

Uten --send vises den bare på skjermen. Med --send går den til Telegram på dager børsen er åpen.
--alltid sender også når børsen er stengt. --vent 07:30 venter til klokkeslettet først.
"""
import datetime as dt, sys, urllib.parse
import oslo_felles as f

def yahoo(symbol, periode, intervall):
    return f.hent_json(f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}"
                       f"?range={periode}&interval={intervall}")["chart"]["result"][0]

def bors_ute(symbol, navn, na, slutt):
    """Endring i siste handelsdag på en utenlandsk børs."""
    try:
        m = yahoo(symbol, "1d", "1d")["meta"]
        sist = dt.datetime.fromtimestamp(m["regularMarketTime"], f.OSLO)
        if sist < slutt:
            return f"{navn}: stengt siden sist"
        apen = m["currentTradingPeriod"]["regular"]["start"] <= na.timestamp() < m["currentTradingPeriod"]["regular"]["end"]
        return f"{navn}: {f.pst(m['regularMarketPrice'] / m['chartPreviousClose'] - 1)}{' så langt i dag' if apen else ''}"
    except Exception:
        return f"{navn}: fant ingen tall"

def siden_slutt(symbol, navn, enhet, slutt):
    """Pris nå, og endring siden Oslo Børs stengte sist."""
    try:
        r = yahoo(symbol, "10d", "15m")
        for_slutt = [k for t, k in zip(r["timestamp"], r["indicators"]["quote"][0]["close"])
                     if k is not None and t + 900 <= slutt.timestamp() + 600]
        pris = r["meta"]["regularMarketPrice"]
        return f"{navn}: {f.tall(pris)} {enhet} ({f.pst(pris / for_slutt[-1] - 1)})"
    except Exception:
        return f"{navn}: fant ingen tall"

def lag(liste, na):
    slutt, d = f.forrige_slutt(na), na.date()
    nar = f.nar_sist(slutt, na)
    if f.stengt(d):
        apning = "Oslo Børs er stengt i dag."
    elif (d - f.paske(d.year)).days == -4:
        apning = "Oslo Børs åpner kl. 09.00 og stenger tidligere enn vanlig i dag."
    else:
        apning = "Oslo Børs åpner kl. 09.00."
    ut = [f"☀️ God morgen! {f.dato(d).capitalize()}", apning]
    ut += ["", f"📰 Nytt fra selskapene dine siden {nar}", *f.vis_meldinger(f.meldinger(liste, slutt, na))]
    ut += ["", *f.vis_regnskap(f.neste_regnskap(liste, d), d, len(liste["aksjer"]))]
    ut += ["", "🌍 Børsene ute", bors_ute("^GSPC", "USA (S&P 500)", na, slutt), bors_ute("^N225", "Japan (Nikkei)", na, slutt),
           "Oslo åpner ofte i samme retning som USA sluttet, men ikke alltid."]
    ut += ["", f"🛢️ Siden Oslo stengte {nar}", siden_slutt("BZ=F", "Olje (Brent)", "dollar fatet", slutt),
           siden_slutt("NOK=X", "Én dollar", "kr", slutt)]
    try:
        start = sum(a["antall"] * a["startkurs"] for a in liste["aksjer"])
        verdi = sum(a["antall"] * [k for dag, k in f.hent(a["symbol"]) if dag < d][-1] for a in liste["aksjer"])
        ut += ["", f"💼 Lekeporteføljen {nar}: {f.tall(verdi, 0)} kr ({f.kr(verdi - start)} siden start)"]
    except (RuntimeError, IndexError):
        ut += ["", "💼 Lekeporteføljen vises ikke, fordi en kurs mangler."]
    return "\n".join(ut + ["", "Øving med lekepenger, ikke råd om å kjøpe eller selge."])

def main():
    na = dt.datetime.now(f.OSLO)
    if "--send" in sys.argv and f.stengt(na.date()) and "--alltid" not in sys.argv:
        print("Oslo Børs er stengt i dag, sender ingenting.")
        return
    if f.valgt_ventetid(sys.argv):
        f.vent_til(f.valgt_ventetid(sys.argv))
        na = dt.datetime.now(f.OSLO)
    tekst = lag(f.les_liste(), na)
    if "--send" in sys.argv:
        f.send(tekst)
        print("Morgenrapporten er sendt.")
    else:
        print(tekst)

if __name__ == "__main__":
    main()
