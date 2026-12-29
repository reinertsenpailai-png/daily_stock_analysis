"""Daglig Oslo Børs-rapport på enkelt norsk, sendt til Telegram. Bare lekepenger, ingen handel.

Listen leses fra OSLO_LISTE (JSON) eller oslo_liste.json ved siden av denne filen.
Uten --send vises rapporten bare på skjermen. --send krever TELEGRAM_BOT_TOKEN og TELEGRAM_CHAT_ID.
"""
import datetime as dt, json, os, pathlib, sys, time, urllib.error, urllib.parse, urllib.request
from zoneinfo import ZoneInfo

OSLO = ZoneInfo("Europe/Oslo")
INDEKS = "OSEBX.OL"
UKEDAG = "mandag tirsdag onsdag torsdag fredag lørdag søndag".split()
MND = "januar februar mars april mai juni juli august september oktober november desember".split()
ORD = [
    ("Sluttkurs", "Prisen på én aksje da børsen stengte for dagen."),
    ("OSEBX", "Hovedindeksen. Den viser hvordan Oslo Børs har gått samlet."),
    ("Utbytte", "Penger selskapet betaler ut til eierne. Eier du 100 aksjer og utbyttet er 2 kr, får du 200 kr før skatt."),
    ("P/E", "Prisen på aksjen delt på det selskapet tjener per aksje i året. P/E 15 betyr at du betaler 15 kr for hver krone i årlig overskudd."),
    ("Kurtasje", "Gebyret du betaler for å kjøpe eller selge. Handler du ofte, spiser det av gevinsten."),
    ("Spredning", "Å fordele pengene på flere selskaper, så ett dårlig selskap ikke ødelegger alt."),
    ("Omsetning", "Alt selskapet har solgt for, før kostnadene er trukket fra."),
    ("Resultat", "Det selskapet sitter igjen med når kostnadene er betalt."),
    ("Kvartalsrapport", "Regnskapet selskapet legger fram fire ganger i året. Kursen kan svinge mye den dagen."),
    ("Volatilitet", "Hvor mye kursen svinger. Store svingninger betyr større risiko på kort sikt."),
]

def hent(symbol):
    """Sluttkurser som [(dato, kurs)], eldste først."""
    feil = None
    for forsok in range(3):
        for vert in ("query1", "query2"):
            url = f"https://{vert}.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}?range=3mo&interval=1d"
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=20) as r:
                    res = json.load(r)["chart"]["result"][0]
                serie = {}
                for t, k in zip(res["timestamp"], res["indicators"]["quote"][0]["close"]):
                    if k is not None:
                        serie[dt.datetime.fromtimestamp(t, OSLO).date()] = k
                # Yahoo legger ofte siste handelsdag bare i meta, med tom sluttkurs i serien.
                m = res["meta"]
                if m.get("regularMarketPrice") and m.get("regularMarketTime"):
                    serie[dt.datetime.fromtimestamp(m["regularMarketTime"], OSLO).date()] = m["regularMarketPrice"]
                if len(serie) < 2:
                    raise ValueError("for få kurser")
                return sorted(serie.items())
            except (urllib.error.URLError, OSError, KeyError, TypeError, IndexError, ValueError) as e:
                feil = type(e).__name__
        time.sleep(3 * (forsok + 1))
    raise RuntimeError(f"{symbol}: {feil}")

def endring(serie, dager):
    return serie[-1][1] / serie[-1 - dager][1] - 1 if len(serie) > dager else None

def tall(x, des=2):
    return f"{x:,.{des}f}".replace(",", " ").replace(".", ",")

def pst(x):
    if x is None:
        return "–"
    x = round(x * 100, 1) + 0.0
    return ("+" if x > 0 else "−" if x < 0 else "") + tall(abs(x), 1) + " %"

def lag(liste, serier, indeks):
    dag = max(s[-1][0] for s in serier.values())
    ut = [f"🇳🇴 Oslo Børs, {UKEDAG[dag.weekday()]} {dag.day}. {MND[dag.month - 1]}", ""]
    start = na = 0.0
    dagens = []
    for a in liste["aksjer"]:
        s = serier.get(a["symbol"])
        if not s:
            ut += [f"⚠️ {a['navn']}: fant ingen kurs i dag", ""]
            continue
        d = endring(s, 1)
        dagens.append((d, a["navn"]))
        merke = "🟢" if round(d, 3) > 0 else "🔴" if round(d, 3) < 0 else "⚪"
        gammel = "" if s[-1][0] == dag else f" (kurs fra {s[-1][0].day}. {MND[s[-1][0].month - 1]})"
        ut += [f"{merke} {a['navn']}: {tall(s[-1][1])} kr{gammel}",
               f"I dag {pst(d)} · uke {pst(endring(s, 5))} · måned {pst(endring(s, 21))}", ""]
        start += a["antall"] * a["startkurs"]
        na += a["antall"] * s[-1][1]
    if len(dagens) == len(liste["aksjer"]):
        diff, egen = na - start, na / start - 1
        ut += ["💼 Lekeporteføljen", f"Verdi nå: {tall(na, 0)} kr. Du startet med {tall(start, 0)} kr.",
               f"{'Pluss' if diff > 0 else 'Minus'} {tall(abs(diff), 0)} kr ({pst(egen)}) siden start." if round(diff) else "Ingen endring siden start."]
        if indeks:
            bors = indeks[-1][1] / liste["startindeks"] - 1
            f = round((egen - bors) * 100, 1)
            dom = "Du ligger likt med børsen." if f == 0 else f"Du ligger {tall(abs(f), 1)} prosentpoeng {'foran' if f > 0 else 'bak'} børsen."
            ut += [f"Børsen samlet (OSEBX): {pst(bors)} i samme tid.", dom]
        ut.append("")
    else:
        ut += ["💼 Lekeporteføljen vises ikke, fordi en kurs mangler.", ""]
    if indeks:
        ut += [f"📈 Hele børsen i dag: {pst(endring(indeks, 1))}"]
    if dagens:
        ut += [f"Best: {max(dagens)[1]} ({pst(max(dagens)[0])}). Svakest: {min(dagens)[1]} ({pst(min(dagens)[0])}).", ""]
    o, forklaring = ORD[dag.toordinal() % len(ORD)]
    ut += [f"📚 Dagens ord: {o}", forklaring, "", "Én dag sier lite. Dette er øving med lekepenger, ikke råd om å kjøpe eller selge. Utbytte og gebyrer er ikke regnet med."]
    return dag, "\n".join(ut)

def send(tekst):
    token, chat = os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_CHAT_ID"]
    data = urllib.parse.urlencode({"chat_id": chat, "text": tekst}).encode()
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data, timeout=20) as r:
            assert json.load(r)["ok"]
    except urllib.error.HTTPError as e:
        sys.exit(f"Telegram svarte med feil {e.code}")
    except Exception as e:
        sys.exit(f"Fikk ikke sendt til Telegram ({type(e).__name__})")

def main():
    ra = os.environ.get("OSLO_LISTE") or (pathlib.Path(__file__).parent / "oslo_liste.json").read_text()
    liste, serier = json.loads(ra), {}
    for a in liste["aksjer"]:
        try:
            serier[a["symbol"]] = hent(a["symbol"])
        except RuntimeError as e:
            print("Mangler kurs:", str(e).split(":")[-1].strip(), file=sys.stderr)
    if not serier:
        sys.exit("Fikk ingen kurser, sender ingenting.")
    try:
        indeks = hent(INDEKS)
    except RuntimeError:
        indeks = None
    dag, tekst = lag(liste, serier, indeks)
    if "--send" not in sys.argv:
        print(tekst)
    elif dag != dt.datetime.now(OSLO).date() and "--alltid" not in sys.argv:
        print("Ingen handel på Oslo Børs i dag, sender ingenting.")
    else:
        send(tekst)
        print("Rapporten er sendt.")

if __name__ == "__main__":
    main()
