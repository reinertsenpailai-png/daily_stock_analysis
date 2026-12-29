"""Felles deler for morgen- og kveldsrapporten: kurser, børsmeldinger, regnskapsdatoer og sending."""
import datetime as dt, json, os, pathlib, re, sys, time, urllib.error, urllib.parse, urllib.request
from zoneinfo import ZoneInfo

OSLO = ZoneInfo("Europe/Oslo")
UKEDAG = "mandag tirsdag onsdag torsdag fredag lørdag søndag".split()
MND = "januar februar mars april mai juni juli august september oktober november desember".split()
NEWSWEB = "https://api3.oslo.oslobors.no/v1/newsreader/"
MAKS_MELDINGER = 8
FORKLAR = {
    "INNSIDEINFORMASJON": "Viktig nyhet som kan flytte kursen",
    "MELDEPLIKTIG HANDEL FOR PRIMÆRINNSIDERE": "Noen i ledelsen, eller deres nærmeste, har handlet aksjer",
    "UTSTEDERS MELDEPLIKT VED HANDEL I EGNE AKSJER": "Selskapet handler sine egne aksjer",
    "ANNEN INFORMASJONSPLIKTIG REGULATORISK INFORMASJON": "Pliktig informasjon fra selskapet",
    "IKKE-INFORMASJONSPLIKTIGE PRESSEMELDINGER": "Pressemelding fra selskapet",
    "KAPITAL- OG STEMMERETTSENDRINGER": "Antall aksjer i selskapet er endret",
    "HALVÅRSRAPPORT": "Nytt regnskap",
    "ÅRSRAPPORT": "Nytt regnskap",
    "EKS.DATO": "Fra i dag følger ikke neste utbytte med aksjen",
    "FLAGGING": "En stor eier har kjøpt eller solgt mye",
}
SKJUL = {"RENTEREGULERING"}
NORSKE_ORD = set("og av på mot til ny nye med fra for finansiell kalender resultater sterk vekst flaggemelding utbytte tredje fjerde første andre kvartal".split()) - {"for"}

# ---------- tall og datoer ----------
def tall(x, des=2):
    return f"{x:,.{des}f}".replace(",", " ").replace(".", ",")

def pst(x):
    if x is None:
        return "–"
    x = round(x * 100, 1) + 0.0
    return ("+" if x > 0 else "−" if x < 0 else "") + tall(abs(x), 1) + " %"

def kr(x):
    x = round(x) + 0
    return ("+" if x > 0 else "−" if x < 0 else "") + tall(abs(x), 0) + " kr"

def dato(d):
    return f"{UKEDAG[d.weekday()]} {d.day}. {MND[d.month - 1]}"

def og(navn):
    return navn[0] if len(navn) == 1 else ", ".join(navn[:-1]) + " og " + navn[-1]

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
    return dt.datetime.combine(d, kl, OSLO)

def nar_sist(slutt, na):
    return "i går" if (na.date() - slutt.date()).days == 1 else UKEDAG[slutt.weekday()]

# ---------- henting ----------
def hent_json(url):
    for forsok in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=20) as r:
                return json.load(r)
        except (OSError, ValueError):
            if forsok == 2:
                raise
            time.sleep(3)

def hent(symbol):
    """Sluttkurser for det siste året som [(dato, kurs)], eldste først."""
    feil = None
    for forsok in range(3):
        for vert in ("query1", "query2"):
            url = f"https://{vert}.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}?range=1y&interval=1d"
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

def er_norsk(tittel):
    t = tittel.lower()
    return bool(re.search("[æøå]", t)) or len(NORSKE_ORD & set(re.findall(r"\w+", t))) > 0

def uten_dobler(ms):
    """Samme melding legges ofte ut på norsk og engelsk samtidig. Behold den norske."""
    norske = [m for m in ms if er_norsk(m[2])]
    return [m for m in ms if er_norsk(m[2]) or not any(
        n[1] == m[1] and n[3] == m[3] and abs((n[0] - m[0]).total_seconds()) <= 120 for n in norske)]

def meldinger(liste, fra, til):
    """Børsmeldinger som (tid, selskap, tittel, kategorier, nummer), nyeste først. None betyr at de ikke kunne hentes."""
    tegn = {a["symbol"].removesuffix(".OL"): a["navn"] for a in liste["aksjer"]}
    ut, d = {}, fra.date()
    try:
        while d <= til.date():
            svar = hent_json(f"{NEWSWEB}list?fromDate={d}&toDate={d}")["data"]
            if svar.get("overflow"):
                return None
            for m in svar["messages"]:
                tid = dt.datetime.fromisoformat(m["publishedTime"].replace("Z", "+00:00")).astimezone(OSLO)
                kat = [c["category_no"].strip().upper() for c in m["category"]]
                if (m["issuerSign"] in tegn and fra <= tid <= til and not m["test"] and not m["correctedByMessageId"]
                        and not (kat and set(kat) <= SKJUL)):
                    ut[m["id"]] = (tid, tegn[m["issuerSign"]], m["title"].strip(), kat, m["id"])
            d += dt.timedelta(1)
    except Exception:
        return None
    return uten_dobler(sorted(ut.values(), reverse=True))

def vis_meldinger(ms):
    if ms is None:
        return ["⚠️ Fikk ikke hentet børsmeldingene. Se newsweb.oslobors.no."]
    if not ms:
        return ["Ingen nye børsmeldinger."]
    ut = []
    for tid, navn, tittel, kat, nr in ms[:MAKS_MELDINGER]:
        if re.search("financial calendar|finansiell kalender", tittel, re.I):
            hva = "Datoer for kommende regnskap"
        else:
            hva = FORKLAR.get(kat[0], kat[0].capitalize()) if kat else "Børsmelding"
        ut += [f"• {navn}: {tittel[:160]}", f"  {hva}. newsweb.oslobors.no/message/{nr}"]
    if len(ms) > MAKS_MELDINGER:
        ut.append(f"… og {len(ms) - MAKS_MELDINGER} til på newsweb.oslobors.no")
    return ut

def les_kalender(tekst):
    """Datoene for kvartals- og halvårsregnskap i selskapets egen kalender."""
    ut = set()
    for d, m, y, hva in re.findall(r"(\d{2})\.(\d{2})\.(\d{4})\s*-\s*([^\r\n]+)", tekst):
        if re.search("quarterly|half", hva, re.I):
            ut.add(dt.date(int(y), int(m), int(d)))
    return sorted(ut)

def neste_regnskap(liste, i_dag):
    """{selskap: neste dato}. Selskaper uten kjent dato er ikke med."""
    ut = {}
    for a in liste["aksjer"]:
        try:
            ms = hent_json(f"{NEWSWEB}list?issuer={int(a['utsteder'])}&fromDate={i_dag - dt.timedelta(400)}&toDate={i_dag}")["data"]["messages"]
            kal = [m for m in ms if "financial calendar" in m["title"].lower() and not m["test"] and not m["correctedByMessageId"]
                   and m["issuerSign"] == a["symbol"].removesuffix(".OL")]
            nyeste = max(kal, key=lambda m: m["publishedTime"])["id"]
            kommende = [d for d in les_kalender(hent_json(f"{NEWSWEB}message?messageId={nyeste}")["data"]["message"]["body"]) if d >= i_dag]
            ut[a["navn"]] = kommende[0]
        except Exception:
            continue
    return ut

def vis_regnskap(datoer, i_dag, antall):
    """Nærmeste regnskapsdag, og alle de neste to ukene."""
    if not datoer:
        return ["📅 Fant ikke datoene for neste regnskap."]
    grupper = {}
    for navn, d in datoer.items():
        grupper.setdefault(d, []).append(navn)
    ut = []
    for nr, (d, navn) in enumerate(sorted(grupper.items())):
        om = (d - i_dag).days
        if nr and om > 14:
            break
        nar = "i dag" if om == 0 else "i morgen" if om == 1 else f"{dato(d)} (om {om} dager)"
        ut.append(f"📅 {'Neste regnskap' if not nr else 'Deretter'}: {og(navn)} {nar}." + (" Kursen kan svinge mye." if om <= 1 else ""))
    if len(datoer) < antall:
        ut.append("Jeg mangler datoen for ett eller flere selskaper.")
    return ut

# ---------- kjøring ----------
def les_liste():
    return json.loads(os.environ.get("OSLO_LISTE") or (pathlib.Path(__file__).parent / "oslo_liste.json").read_text())

def vent_til(klokke):
    """Sov til klokkeslettet i dag, norsk tid. Er det passert, fortsett med én gang."""
    t, m = map(int, klokke.split(":"))
    na = dt.datetime.now(OSLO)
    sek = (dt.datetime.combine(na.date(), dt.time(t, m), OSLO) - na).total_seconds()
    if sek > 0:
        print(f"Venter til kl. {klokke}.", flush=True)
        time.sleep(sek)

def valgt_ventetid(argv):
    return argv[argv.index("--vent") + 1] if "--vent" in argv else None

def del_opp(tekst, maks=4000):
    """Telegram tar høyst 4096 tegn per melding. Del ved linjeskift."""
    deler = [""]
    for linje in tekst.split("\n"):
        if len(deler[-1]) + len(linje) + 1 > maks:
            deler.append("")
        deler[-1] += linje + "\n"
    return [d.strip() for d in deler if d.strip()]

def send(tekst):
    for d in del_opp(tekst):
        send_en(d)

def send_en(tekst):
    token, chat = os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_CHAT_ID"]
    data = urllib.parse.urlencode({"chat_id": chat, "text": tekst, "disable_web_page_preview": "true"}).encode()
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data, timeout=20) as r:
            assert json.load(r)["ok"]
    except urllib.error.HTTPError as e:
        sys.exit(f"Telegram svarte med feil {e.code}")
    except Exception as e:
        sys.exit(f"Fikk ikke sendt til Telegram ({type(e).__name__})")
