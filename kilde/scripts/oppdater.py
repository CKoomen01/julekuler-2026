#!/usr/bin/env python3
"""Julekuler 2026 – henter kurser og bygger nettsidene.

Kjør fra hvor som helst:
    python kilde/scripts/oppdater.py              # hent kurser + bygg HTML
    python kilde/scripts/oppdater.py --kun-bygg   # bygg HTML fra lagrede kurser

Leser   kilde/data/innstillinger.json og kilde/data/picks.json
Skriver kilde/data/kurser.json, julekuler-2026.html og admin.html (i rotmappen)

Tickere skrives slik de står på børsen (EQNR, NOVO B, VOLV B …) sammen med en
børskode (OSL, CPH, STO …). Skriptet finner selv riktig kurskilde hos Yahoo Finance.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROT = Path(__file__).resolve().parents[2]
DATA = ROT / "kilde" / "data"
MALER = ROT / "kilde" / "mal"
KURSER = DATA / "kurser.json"
SIDER = {"dashboard.html": ROT / "julekuler-2026.html", "admin.html": ROT / "admin.html"}

UA = {"User-Agent": "Mozilla/5.0 (julekuler-dashboard)"}

# kode, navn, Yahoo-endelse, Yahoo sine børskoder (for søk)
BORSER = [
    ("OSL", "Oslo Børs", ".OL", ["OSL"]),
    ("STO", "Nasdaq Stockholm", ".ST", ["STO"]),
    ("CPH", "Nasdaq København", ".CO", ["CPH"]),
    ("HEL", "Nasdaq Helsinki", ".HE", ["HEL"]),
    ("ICE", "Nasdaq Island", ".IC", ["ICE"]),
    ("XETRA", "Xetra (Tyskland)", ".DE", ["GER"]),
    ("FRA", "Börse Frankfurt", ".F", ["FRA"]),
    ("PAR", "Euronext Paris", ".PA", ["PAR"]),
    ("AMS", "Euronext Amsterdam", ".AS", ["AMS"]),
    ("BRU", "Euronext Brussel", ".BR", ["BRU"]),
    ("LIS", "Euronext Lisboa", ".LS", ["LIS"]),
    ("DUB", "Euronext Dublin", ".IR", ["ISE"]),
    ("MIL", "Borsa Italiana (Milano)", ".MI", ["MIL"]),
    ("MAD", "Bolsa de Madrid", ".MC", ["MCE"]),
    ("LSE", "London Stock Exchange", ".L", ["LSE"]),
    ("SIX", "SIX Swiss Exchange", ".SW", ["EBS"]),
    ("VIE", "Wiener Börse", ".VI", ["VIE"]),
    ("WSE", "Warszawa (GPW)", ".WA", ["WSE"]),
    ("ATH", "Athen", ".AT", ["ATH"]),
    ("PRA", "Praha", ".PR", ["PRA"]),
    ("BUD", "Budapest", ".BD", ["BUD"]),
]
BORS = {b[0]: b for b in BORSER}
# Kjente tilfeller der Yahoo bruker et annet symbol enn børsen
ALIAS = {("SIX", "ROG"): "ROP.SW"}
# Valutaer Yahoo oppgir i "små enheter" (pence o.l.) -> (hovedvaluta, faktor)
SMAA_ENHETER = {"GBp": ("GBP", 0.01), "GBX": ("GBP", 0.01), "ILA": ("ILS", 0.01), "ZAc": ("ZAR", 0.01)}


def norm_ticker(t: str) -> str:
    return re.sub(r"\s+", " ", (t or "").strip().upper())


def pos_id(p: dict) -> str:
    return f"{p['bors']}:{norm_ticker(p['ticker'])}"


def fingeravtrykk(spillere: list[dict]) -> str:
    """Må gi samme resultat som fingeravtrykk() i admin.html og dashboard.html."""
    linjer = []
    for s in spillere:
        linjer.append(s["navn"].strip())
        for retning in ("long", "short"):
            for p in s.get(retning, []):
                linjer.append(f"{retning}:{p['bors']}:{norm_ticker(p['ticker'])}")
    return hashlib.sha256(("\n".join(linjer) + "\n").encode("utf-8")).hexdigest()


def les_json(p: Path, standard):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else standard


def les_picks(innst: dict) -> tuple[dict, list[dict], list[str]]:
    raa = les_json(DATA / "picks.json", {"laast": False, "spillere": []})
    advarsler: list[str] = []
    spillere = []
    navn_sett = set()
    for s in raa.get("spillere", []):
        navn = (s.get("navn") or "").strip()
        if not navn:
            continue
        if navn.lower() in navn_sett:
            advarsler.append(f"Navnet {navn} er brukt to ganger")
        navn_sett.add(navn.lower())
        ut = {"navn": navn, "long": [], "short": []}
        sett = set()
        for retning in ("long", "short"):
            for p in s.get(retning, []):
                t = norm_ticker(p.get("ticker"))
                b = (p.get("bors") or "").strip().upper()
                if not t:
                    continue
                if b not in BORS:
                    advarsler.append(f"{navn}: ukjent børs '{b}' for {t}")
                    continue
                pid = f"{b}:{t}"
                if pid in sett:
                    advarsler.append(f"{navn}: {t} er valgt to ganger")
                    continue
                sett.add(pid)
                ut[retning].append({"id": pid, "ticker": t, "bors": b, "yahoo": (p.get("yahoo") or "").strip() or None})
        for retning, maal in (("long", innst["antall_long"]), ("short", innst["antall_short"])):
            if len(ut[retning]) != maal:
                advarsler.append(f"{navn} har {len(ut[retning])} {retning}-aksjer (skal ha {maal})")
        spillere.append(ut)

    laas = {"laast": bool(raa.get("laast")), "tid": raa.get("laast_tid"), "fingeravtrykk": raa.get("fingeravtrykk"),
            "beregnet": fingeravtrykk(raa.get("spillere", [])) if raa.get("spillere") else None}
    laas["ok"] = (not laas["laast"]) or laas["fingeravtrykk"] == laas["beregnet"]
    if not laas["ok"]:
        advarsler.insert(0, "ADVARSEL: Porteføljene er endret etter at de ble låst! Fingeravtrykket stemmer ikke.")
    return laas, spillere, advarsler


# ---------------------------------------------------------------- Yahoo
def hent_url(url: str) -> dict:
    siste_feil = None
    for forsok in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=25) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise LookupError("ikke funnet")
            siste_feil = f"HTTP {e.code}"
        except Exception as e:
            siste_feil = str(e)
        time.sleep(1.5 * (forsok + 1))
    raise RuntimeError(siste_feil or "ukjent feil")


def hent_chart(symbol: str, fra: dt.date, til: dt.date) -> dict:
    p1 = int(dt.datetime.combine(fra, dt.time(), dt.timezone.utc).timestamp())
    p2 = int(dt.datetime.combine(til, dt.time(), dt.timezone.utc).timestamp())
    svar = hent_url(f"https://query2.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}"
                    f"?period1={p1}&period2={p2}&interval=1d")
    res = (svar.get("chart") or {}).get("result")
    if not res:
        raise LookupError("ikke funnet")
    return res[0]


def sok_yahoo(ticker: str, bors: str) -> str | None:
    """Fallback: søk hos Yahoo og velg treff på riktig børs med samme ticker."""
    try:
        svar = hent_url("https://query2.finance.yahoo.com/v1/finance/search?quotesCount=20&newsCount=0&q="
                        + urllib.parse.quote(ticker))
    except Exception:
        return None
    rent = re.sub(r"[^A-Z0-9]", "", ticker)
    for q in svar.get("quotes", []):
        sym = q.get("symbol") or ""
        if q.get("exchange") in BORS[bors][3] and re.sub(r"[^A-Z0-9]", "", sym.split(".")[0].upper()) == rent:
            return sym
    return None


def kandidater(p: dict) -> list[str]:
    ut = []
    if p.get("yahoo"):
        ut.append(p["yahoo"])
    if (p["bors"], p["ticker"]) in ALIAS:
        ut.append(ALIAS[(p["bors"], p["ticker"])])
    base = re.sub(r"[\s.]+", "-", p["ticker"].rstrip(".")).strip("-")
    ut.append(base + BORS[p["bors"]][2])
    return list(dict.fromkeys(ut))


def til_dagskurser(res: dict, til: dt.date) -> dict[str, float]:
    meta = res.get("meta", {})
    offset = int(meta.get("gmtoffset") or 0)
    stamps = res.get("timestamp") or []
    closes = ((res.get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
    kurser: dict[str, float] = {}
    for ts, c in zip(stamps, closes):
        if c is None:
            continue
        d = dt.datetime.fromtimestamp(ts + offset, dt.timezone.utc).date()
        if d <= til:
            kurser[d.isoformat()] = round(float(c), 6)
    # Dagens bar kan mangle close midt i handelsdagen – bruk siste omsatte kurs
    pris, rmt = meta.get("regularMarketPrice"), meta.get("regularMarketTime")
    if pris and rmt:
        d = dt.datetime.fromtimestamp(rmt + offset, dt.timezone.utc).date()
        if d <= til and d.isoformat() not in kurser:
            kurser[d.isoformat()] = round(float(pris), 6)
    return dict(sorted(kurser.items()))


def hent_aksje(p: dict, fra: dt.date, til: dt.date, slutt: dt.date) -> dict:
    forsokt = []
    for sym in kandidater(p):
        forsokt.append(sym)
        try:
            return lag_aksje(p, sym, hent_chart(sym, fra, til), slutt)
        except LookupError:
            continue
    sym = sok_yahoo(p["ticker"], p["bors"])
    if sym and sym not in forsokt:
        return lag_aksje(p, sym, hent_chart(sym, fra, til), slutt)
    raise LookupError(f"Fant ikke {p['ticker']} på {BORS[p['bors']][1]}. Sjekk tickeren og børsen.")


def lag_aksje(p: dict, sym: str, res: dict, slutt: dt.date) -> dict:
    m = res.get("meta", {})
    kurser = til_dagskurser(res, slutt)
    if not kurser:
        raise LookupError("ingen kurser")
    return {"ticker": p["ticker"], "bors": p["bors"], "yahoo": sym,
            "navn": m.get("longName") or m.get("shortName") or p["ticker"],
            "valuta": m.get("currency") or "NOK", "kurser": kurser, "feil": None}


def hent_fx(v: str, fra: dt.date, til: dt.date, slutt: dt.date) -> dict[str, float]:
    """NOK per 1 enhet av valuta v. Prøver direkte kurs, invertert kurs og kryss via EUR."""
    try:
        direkte = til_dagskurser(hent_chart(f"{v}NOK=X", fra, til), slutt)
        if direkte:
            return direkte
    except Exception:
        pass
    try:
        inv = til_dagskurser(hent_chart(f"NOK{v}=X", fra, til), slutt)
        if inv:
            return {d: round(1 / x, 8) for d, x in inv.items() if x}
    except Exception:
        pass
    mot_eur = til_dagskurser(hent_chart(f"{v}EUR=X", fra, til), slutt)
    eurnok = til_dagskurser(hent_chart("EURNOK=X", fra, til), slutt)
    ut, siste = {}, None
    for d in sorted(set(mot_eur) | set(eurnok)):
        siste = eurnok.get(d, siste)
        if d in mot_eur and siste:
            ut[d] = round(mot_eur[d] * siste, 8)
    if not ut:
        raise RuntimeError("fant ingen valutakurs")
    return ut


def hent_alt(innst: dict, spillere: list[dict], gammel: dict) -> dict:
    basis = dt.date.fromisoformat(innst["basisdato"])
    slutt = dt.date.fromisoformat(innst["sluttdato"])
    fra, til = basis - dt.timedelta(days=12), slutt + dt.timedelta(days=2)
    unike: dict[str, dict] = {}
    for s in spillere:
        for p in s["long"] + s["short"]:
            unike.setdefault(p["id"], p)

    aksjer: dict[str, dict] = {}
    for pid, p in sorted(unike.items()):
        try:
            aksjer[pid] = hent_aksje(p, fra, til, slutt)
            a = aksjer[pid]
            print(f"  ok   {pid:<16} -> {a['yahoo']:<12} {a['valuta']:<4} {len(a['kurser'])} dager  {a['navn']}")
        except Exception as e:
            forrige = (gammel.get("aksjer") or {}).get(pid)
            if forrige and forrige.get("kurser") and not isinstance(e, LookupError):
                aksjer[pid] = {**forrige, "feil": f"Siste henting feilet ({e}); viser lagrede kurser"}
            else:
                aksjer[pid] = {"ticker": p["ticker"], "bors": p["bors"], "yahoo": None, "navn": p["ticker"],
                               "valuta": None, "kurser": {}, "feil": str(e)}
            print(f"  FEIL {pid:<16} {e}")
        time.sleep(0.3)

    valutaer = {SMAA_ENHETER.get(a["valuta"], (a["valuta"], 1))[0] for a in aksjer.values() if a.get("valuta")}
    valutaer.discard("NOK")
    fx: dict[str, dict] = {}
    for v in sorted(valutaer):
        try:
            fx[v] = hent_fx(v, fra, til, slutt)
            print(f"  ok   {v}NOK            {len(fx[v])} dager")
        except Exception as e:
            fx[v] = (gammel.get("fx") or {}).get(v, {})
            print(f"  FEIL {v}NOK  {e}")
        time.sleep(0.3)

    return {"oppdatert": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "aksjer": aksjer, "fx": fx,
            "smaa_enheter": {k: {"valuta": v[0], "faktor": v[1]} for k, v in SMAA_ENHETER.items()}}


# ---------------------------------------------------------------- bygg
def bygg(innst: dict, laas: dict, spillere: list[dict], advarsler: list[str], kurser: dict) -> None:
    offentlig = [{"navn": s["navn"], "long": [p["id"] for p in s["long"]], "short": [p["id"] for p in s["short"]]}
                 for s in spillere]
    manifest = les_json(ROT / "bilder" / "bilder.json", {})
    bilder = {k: f"bilder/{v}" for k, v in manifest.items() if (ROT / "bilder" / v).exists()}
    data = {"innstillinger": innst, "laas": laas, "spillere": offentlig, "advarsler": advarsler,
            "borser": [{"kode": b[0], "navn": b[1]} for b in BORSER], "bilder": bilder, **kurser}
    admin = {k: data[k] for k in ("innstillinger", "laas", "borser", "oppdatert")}
    for mal, ut in SIDER.items():
        js = json.dumps(admin if mal == "admin.html" else data, ensure_ascii=False,
                        separators=(",", ":")).replace("</", "<\\/")
        tekst = (MALER / mal).read_text(encoding="utf-8")
        if "/*__DATA__*/null" not in tekst:
            sys.exit(f"Fant ikke plassholderen /*__DATA__*/null i {mal}")
        ut.write_text(tekst.replace("/*__DATA__*/null", js), encoding="utf-8")
        print(f"Skrev {ut.relative_to(ROT)} ({ut.stat().st_size // 1024} kB)")


def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    innst = les_json(DATA / "innstillinger.json", {})
    laas, spillere, advarsler = les_picks(innst)
    gammel = les_json(KURSER, {})
    if "--kun-bygg" in sys.argv:
        kurser = gammel or {"oppdatert": None, "aksjer": {}, "fx": {}, "smaa_enheter": {}}
    else:
        print(f"Henter kurser for {len(spillere)} spillere …")
        kurser = hent_alt(innst, spillere, gammel)
        KURSER.write_text(json.dumps(kurser, ensure_ascii=False, indent=1), encoding="utf-8")
    for a in advarsler:
        print("  ADVARSEL", a)
    bygg(innst, laas, spillere, advarsler, kurser)


if __name__ == "__main__":
    main()
