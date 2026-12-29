"""Kveldsrapport for Oslo Børs på enkelt norsk, sendt til Telegram. Bare lekepenger, ingen handel.

Listen leses fra OSLO_LISTE (JSON) eller oslo_liste.json ved siden av denne filen.
Uten --send vises rapporten bare på skjermen. --send krever TELEGRAM_BOT_TOKEN og TELEGRAM_CHAT_ID.
--alltid sender også når det ikke har vært handel i dag. --vent 17:00 venter til klokkeslettet først.
"""
import datetime as dt, sys
import oslo_felles as f, oslo_rsi

INDEKS = "OSEBX.OL"
ORD = {
    "Sluttkurs": "Prisen på én aksje da børsen stengte for dagen.",
    "OSEBX": "Hovedindeksen. Den viser hvordan Oslo Børs har gått samlet.",
    "Utbytte": "Penger selskapet betaler ut til eierne. Eier du 100 aksjer og utbyttet er 2 kr, får du 200 kr før skatt.",
    "P/E": "Prisen på aksjen delt på det selskapet tjener per aksje i året. P/E 15 betyr at du betaler 15 kr for hver krone i årlig overskudd.",
    "Kurtasje": "Gebyret du betaler for å kjøpe eller selge. Handler du ofte, spiser det av gevinsten.",
    "Spredning": "Å fordele pengene på flere selskaper, så ett dårlig selskap ikke ødelegger alt.",
    "Omsetning": "Alt selskapet har solgt for, før kostnadene er trukket fra.",
    "Resultat": "Det selskapet sitter igjen med når kostnadene er betalt.",
    "Kvartalsrapport": "Regnskapet selskapet legger fram fire ganger i året. Kursen kan svinge mye den dagen.",
    "Volatilitet": "Hvor mye kursen svinger. Store svingninger betyr større risiko på kort sikt.",
    "Prosentpoeng": "Forskjellen mellom to prosenttall. Går du opp 3 % og børsen 2 %, ligger du 1 prosentpoeng foran.",
}
# Ord som bare vises når dagens nyheter handler om dem.
ORD_NYHET = {
    "EKS.DATO": ("Ex-dato", "Kjøper du aksjen fra og med denne dagen, får du ikke det neste utbyttet. Kursen faller ofte omtrent like mye som utbyttet."),
    "HALVÅRSRAPPORT": ("Kvartalsrapport", ORD["Kvartalsrapport"]),
    "INNSIDEINFORMASJON": ("Innsideinformasjon", "Viktige nyheter som kan flytte kursen. Selskapet må dele dem med alle samtidig, så ingen får et forsprang."),
    "UTSTEDERS MELDEPLIKT VED HANDEL I EGNE AKSJER": ("Tilbakekjøp", "Selskapet kjøper sine egne aksjer. Slettes de etterpå, eier hver gjenværende aksje litt mer av selskapet."),
    "MELDEPLIKTIG HANDEL FOR PRIMÆRINNSIDERE": ("Primærinnsider", "En i ledelsen eller styret. De må melde fra offentlig når de handler aksjer i eget selskap."),
    "FLAGGING": ("Flagging", "En eier må melde fra når andelen passerer visse grenser, for eksempel 5 eller 10 % av selskapet."),
}

def endring(serie):
    return serie[-1][1] / serie[-2][1] - 1 if len(serie) > 1 else None

def hvor_uvanlig(serie):
    """Andelen av årets andre handelsdager som hadde minst like stor bevegelse som den siste."""
    b = [abs(ny / gammel - 1) for (_, gammel), (_, ny) in zip(serie, serie[1:])]
    return sum(x >= b[-1] for x in b[:-1]) / len(b[:-1]) if len(b) > 100 else None

def merkelapp(andel):
    if andel is None:
        return ""
    return ", uvanlig mye" if andel <= 0.03 else ", mer enn vanlig" if andel <= 0.10 else ", vanlig"

def snitt(k, i, n):
    return sum(k[i - n + 1:i + 1]) / n

def nadde_snittet(k, i):
    """Kursen gikk ned til 50-dagers snittet denne dagen, mens den lange trenden var opp."""
    s50 = snitt(k, i, 50)
    return k[i] <= s50 < k[i - 1] and s50 > snitt(k, i, 200)

def varsel(serie):
    """(utløst, nivå, avstand, trend opp) for siste dag. Varsler bare første gang på 20 handelsdager."""
    k = [x for _, x in serie]
    i = len(k) - 1
    if len(k) < 222:
        return None
    s50 = snitt(k, i, 50)
    utlost = nadde_snittet(k, i) and not any(nadde_snittet(k, j) for j in range(i - 20, i))
    return utlost, s50, s50 / k[i] - 1, s50 > snitt(k, i, 200)

def lag_varsler(liste, serier, dag, ms, regnskap):
    """(linjer til rapporten, egne varselmeldinger) for aksjene på varslingslisten."""
    navn = {a["symbol"]: a["navn"] for a in liste["aksjer"]}
    linjer, egne = [], []
    for symbol in liste.get("varsler", []):
        s, n = serier.get(symbol), navn.get(symbol, symbol)
        v = varsel(s) if s and s[-1][0] == dag else None
        if v is None:
            linjer.append(f"👀 {n}: kunne ikke sjekke varselet i dag.")
            continue
        utlost, niva, avstand, opp = v
        if utlost:
            linjer.append(f"🔔 {n}: varselet er utløst, se egen melding.")
            m = [f"🔔 {n} har nådd varslingsnivået", "",
                 f"Kursen endte på {f.tall(s[-1][1])} kr. Snittet for de siste 50 dagene er {f.tall(niva)} kr.",
                 "Aksjen har altså falt tilbake, mens den lange trenden fortsatt er opp."]
            if any(x[1] == n for x in ms or []):
                m.append("⚠️ Det har kommet nytt fra selskapet. Les det først, for fallet kan ha en god grunn.")
            elif ms is None:
                m.append("⚠️ Fikk ikke sjekket børsmeldingene. Se newsweb.oslobors.no først.")
            else:
                m.append("Ingen nye børsmeldinger fra selskapet.")
            if n in regnskap and (regnskap[n] - dag).days <= 14:
                m.append(f"⚠️ Regnskapet kommer {f.dato(regnskap[n])}. Kursen kan svinge mye da.")
            egne.append("\n".join(m + ["", "Dette er et tegn på at det er verdt å se nærmere, ikke et råd om å kjøpe. Kursen kan falle videre."]))
        elif not opp:
            linjer.append(f"👀 {n}: venter. Den lange trenden er ikke opp, så varselet er på pause.")
        elif avstand < 0:
            linjer.append(f"👀 {n}: venter. Varsler ved ca. {f.tall(niva)} kr, {f.tall(-avstand * 100, 1)} % under dagens kurs.")
        else:
            linjer.append(f"👀 {n}: venter. Kursen er allerede under nivået på ca. {f.tall(niva)} kr, og må først opp igjen.")
    return linjer, egne

def velg_ord(dag, ms, uvanlige, regnskap):
    for kat in ORD_NYHET:
        if any(kat in m[3] for m in ms or []):
            return ORD_NYHET[kat]
    if uvanlige:
        return "Volatilitet", ORD["Volatilitet"]
    if any((d - dag).days <= 7 for d in regnskap.values()):
        return "Kvartalsrapport", ORD["Kvartalsrapport"]
    return list(ORD.items())[dag.toordinal() % len(ORD)]

def lag(liste, serier, indeks, ms, regnskap, varsellinjer=()):
    dag = max(s[-1][0] for s in serier.values())
    linjer, uvanlige, bidrag = [], [], []
    start = na = i_gar = 0.0
    for a in liste["aksjer"]:
        s = serier.get(a["symbol"])
        if not s:
            linjer.append(f"⚠️ {a['navn']}: fant ingen kurs i dag")
            continue
        kurs, fersk = s[-1][1], s[-1][0] == dag
        d = endring(s) if fersk else 0.0
        andel = hvor_uvanlig(s) if fersk else None
        if andel is not None and andel <= 0.03:
            uvanlige.append(a["navn"])
        merke = "🟢" if round(d, 3) > 0 else "🔴" if round(d, 3) < 0 else "⚪"
        hva = f"{f.pst(d)}{merkelapp(andel)}" if fersk else f"ingen handel i dag, kurs fra {s[-1][0].day}. {f.MND[s[-1][0].month - 1]}"
        linjer.append(f"{merke} {a['navn']} {f.tall(kurs)} kr ({hva})")
        start += a["antall"] * a["startkurs"]
        na += a["antall"] * kurs
        i_gar += a["antall"] * (s[-2][1] if fersk else kurs)
        bidrag.append((a["antall"] * (kurs - a["startkurs"]), a["navn"]))

    kort = []
    if indeks and indeks[-1][0] == dag:
        e = round(endring(indeks) * 100, 1)
        kort.append(f"Børsen {'steg' if e > 0 else 'falt'} {f.tall(abs(e), 1)} %." if e else "Børsen endte omtrent uendret.")
    if uvanlige:
        kort.append(f"Uvanlig stor bevegelse i {f.og(uvanlige)}.")
        med = [n for n in uvanlige if any(m[1] == n for m in ms or [])]
        uten = [n for n in uvanlige if n not in med]
        if med:
            kort.append(f"Det har kommet nytt fra {f.og(med)}, se under.")
        if uten and ms is not None:
            kort.append(f"Ingen børsmelding fra {f.og(uten)}, så årsaken er ikke klar.")
    else:
        kort.append("Ingen uvanlige bevegelser i aksjene dine.")
    ut = [f"🇳🇴 Oslo Børs, {f.dato(dag)}", "", "🔎 Kort sagt: " + " ".join(kort), "", *linjer, ""]

    if len(bidrag) == len(liste["aksjer"]):
        egen = na / start - 1
        ut += [f"💼 Lekeporteføljen: {f.tall(na, 0)} kr", f"I dag {f.kr(na - i_gar)} · siden start {f.kr(na - start)}"]
        if indeks:
            bors = indeks[-1][1] / liste["startindeks"] - 1
            p = round(round(egen * 100, 1) - round(bors * 100, 1), 1)
            ut.append(f"Siden start: du {f.pst(egen)}, børsen {f.pst(bors)}. " + ("Dere ligger likt." if p == 0 else
                      f"Du ligger {f.tall(abs(p), 1)} prosentpoeng {'foran' if p > 0 else 'bak'}."))
        best, verst = max(bidrag), min(bidrag)
        if round(best[0]) > 0:
            ut.append(f"Hjulpet mest: {best[1]} ({f.kr(best[0])})")
        if round(verst[0]) < 0:
            ut.append(f"Trukket mest ned: {verst[1]} ({f.kr(verst[0])})")
    else:
        ut.append("💼 Lekeporteføljen vises ikke, fordi en kurs mangler.")
    ut += ["", "📰 Nytt fra selskapene siden børsen stengte sist", *f.vis_meldinger(ms), ""]
    ut += f.vis_regnskap(regnskap, dag, len(liste["aksjer"]))
    ut += varsellinjer
    o, forklaring = velg_ord(dag, ms, uvanlige, regnskap)
    ut += ["", f"📚 {o}: {forklaring}", "", "Øving med lekepenger, ikke råd om å kjøpe eller selge. Utbytte og gebyrer er ikke regnet med."]
    return dag, "\n".join(ut)

def main():
    na = dt.datetime.now(f.OSLO)
    if "--send" in sys.argv and "--alltid" not in sys.argv and f.stengt(na.date()):
        print("Oslo Børs er stengt i dag, sender ingenting.")
        return
    if f.valgt_ventetid(sys.argv):
        f.vent_til(f.valgt_ventetid(sys.argv))
        na = dt.datetime.now(f.OSLO)
    liste, serier = f.les_liste(), {}
    for a in liste["aksjer"]:
        try:
            serier[a["symbol"]] = f.hent(a["symbol"])
        except RuntimeError as e:
            print("Mangler kurs:", str(e).split(":")[-1].strip(), file=sys.stderr)
    if not serier:
        sys.exit("Fikk ingen kurser, sender ingenting.")
    try:
        indeks = f.hent(INDEKS)
    except RuntimeError:
        indeks = None
    ms, regnskap = f.meldinger(liste, f.forrige_slutt(na), na), f.neste_regnskap(liste, na.date())
    linjer, egne = lag_varsler(liste, serier, max(s[-1][0] for s in serier.values()), ms, regnskap)
    try:
        linjer += oslo_rsi.linjer(*oslo_rsi.hent_alle(), max(s[-1][0] for s in serier.values()))
    except Exception as e:
        print("RSI-sjekken feilet:", type(e).__name__)
        linjer += ["", "⚠️ RSI-sjekken av børsen virket ikke i dag."]
    dag, tekst = lag(liste, serier, indeks, ms, regnskap, linjer)
    if "--send" not in sys.argv:
        print("\n\n".join([*egne, tekst]))
    elif dag != na.date() and "--alltid" not in sys.argv:
        print("Ingen handel på Oslo Børs i dag, sender ingenting.")
    else:
        for t in [*egne, tekst]:
            f.send(t)
        print("Rapporten er sendt.")

if __name__ == "__main__":
    main()
