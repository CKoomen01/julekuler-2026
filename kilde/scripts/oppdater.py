#!/usr/bin/env python3
"""Julekuler 2026 – henter kurser og bygger dashboardet.

Kjør fra hvor som helst:
    python kilde/scripts/oppdater.py              # hent kurser + bygg HTML
    python kilde/scripts/oppdater.py --kun-bygg   # bygg HTML fra lagrede kurser

Leser   kilde/data/innstillinger.json og kilde/data/picks.csv
Skriver kilde/data/kurser.json og julekuler-2026.html (i rotmappen)
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROT = Path(__file__).resolve().parents[2]
DATA = ROT / "kilde" / "data"
MAL = ROT / "kilde" / "mal" / "dashboard.html"
UT = ROT / "julekuler-2026.html"
KURSER = DATA / "kurser.json"

UA = {"User-Agent": "Mozilla/5.0 (julekuler-dashboard)"}
# Valutaer Yahoo oppgir i "små enheter" (pence o.l.) -> (hovedvaluta, faktor)
SMAA_ENHETER = {"GBp": ("GBP", 0.01), "GBX": ("GBP", 0.01), "ILA": ("ILS", 0.01), "ZAc": ("ZAR", 0.01)}


def les_innstillinger() -> dict:
    return json.loads((DATA / "innstillinger.json").read_text(encoding="utf-8"))


def les_picks(innst: dict) -> tuple[list[dict], list[str]]:
    spillere: dict[str, dict] = {}
    advarsler: list[str] = []
    with (DATA / "picks.csv").open(encoding="utf-8-sig", newline="") as f:
        for nr, rad in enumerate(csv.DictReader(f), start=2):
            navn = (rad.get("spiller") or "").strip()
            retning = (rad.get("retning") or "").strip().lower()
            ticker = (rad.get("ticker") or "").strip().upper()
            if not navn or navn.startswith("#"):
                continue
            if retning not in ("long", "short"):
                advarsler.append(f"picks.csv linje {nr}: retning må være 'long' eller 'short' (fikk '{retning}')")
                continue
            if not ticker:
                advarsler.append(f"picks.csv linje {nr}: mangler ticker")
                continue
            s = spillere.setdefault(navn, {"navn": navn, "long": [], "short": []})
            if ticker in s["long"] or ticker in s["short"]:
                advarsler.append(f"{navn}: {ticker} er valgt to ganger")
                continue
            s[retning].append(ticker)
    for s in spillere.values():
        for retning, mål in (("long", innst["antall_long"]), ("short", innst["antall_short"])):
            if len(s[retning]) != mål:
                advarsler.append(f"{s['navn']} har {len(s[retning])} {retning}-aksjer (skal ha {mål})")
    return list(spillere.values()), advarsler


def hent_chart(symbol: str, fra: dt.date, til: dt.date) -> dict:
    p1 = int(dt.datetime.combine(fra, dt.time(), dt.timezone.utc).timestamp())
    p2 = int(dt.datetime.combine(til, dt.time(), dt.timezone.utc).timestamp())
    url = (f"https://query2.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}"
           f"?period1={p1}&period2={p2}&interval=1d")
    siste_feil = None
    for forsøk in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=25) as r:
                svar = json.load(r)
            res = (svar.get("chart") or {}).get("result")
            if not res:
                feil = (svar.get("chart") or {}).get("error") or {}
                raise ValueError(feil.get("description") or "ukjent ticker")
            return res[0]
        except urllib.error.HTTPError as e:
            siste_feil = "fant ikke ticker hos Yahoo" if e.code == 404 else f"HTTP {e.code}"
            if e.code == 404:
                break
        except Exception as e:  # nettverksfeil, timeout o.l.
            siste_feil = str(e)
        time.sleep(1.5 * (forsøk + 1))
    raise RuntimeError(siste_feil or "ukjent feil")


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
    pris = meta.get("regularMarketPrice")
    rmt = meta.get("regularMarketTime")
    if pris and rmt:
        d = dt.datetime.fromtimestamp(rmt + offset, dt.timezone.utc).date()
        if d <= til and d.isoformat() not in kurser:
            kurser[d.isoformat()] = round(float(pris), 6)
    return dict(sorted(kurser.items()))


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
    tickers = sorted({t for s in spillere for t in s["long"] + s["short"]})

    aksjer: dict[str, dict] = {}
    for t in tickers:
        try:
            res = hent_chart(t, fra, til)
            m = res.get("meta", {})
            aksjer[t] = {
                "navn": m.get("longName") or m.get("shortName") or t,
                "valuta": m.get("currency") or "NOK",
                "bors": m.get("fullExchangeName") or m.get("exchangeName") or "",
                "kurser": til_dagskurser(res, slutt),
                "feil": None,
            }
            print(f"  ok   {t:<14} {aksjer[t]['valuta']:<4} {len(aksjer[t]['kurser'])} dager  {aksjer[t]['navn']}")
        except Exception as e:
            forrige = (gammel.get("aksjer") or {}).get(t)
            if forrige and forrige.get("kurser"):
                aksjer[t] = {**forrige, "feil": f"Siste henting feilet ({e}); viser lagrede kurser"}
            else:
                aksjer[t] = {"navn": t, "valuta": None, "bors": "", "kurser": {}, "feil": str(e)}
            print(f"  FEIL {t:<14} {e}")
        time.sleep(0.3)

    valutaer = set()
    for a in aksjer.values():
        v = a.get("valuta")
        if v:
            valutaer.add(SMAA_ENHETER.get(v, (v, 1))[0])
    valutaer.discard("NOK")

    fx: dict[str, dict] = {}
    for v in sorted(valutaer):
        try:
            fx[v] = hent_fx(v, fra, til, slutt)
            print(f"  ok   {v}NOK       {len(fx[v])} dager")
        except Exception as e:
            fx[v] = (gammel.get("fx") or {}).get(v, {})
            print(f"  FEIL {v}NOK  {e}")
        time.sleep(0.3)

    return {
        "oppdatert": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "aksjer": aksjer,
        "fx": fx,
        "smaa_enheter": {k: {"valuta": v[0], "faktor": v[1]} for k, v in SMAA_ENHETER.items()},
    }


def bygg_html(innst: dict, spillere: list[dict], advarsler: list[str], kurser: dict) -> None:
    data = {"innstillinger": innst, "spillere": spillere, "advarsler": advarsler, **kurser}
    js = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    mal = MAL.read_text(encoding="utf-8")
    if "/*__DATA__*/null" not in mal:
        sys.exit("Fant ikke plassholderen /*__DATA__*/null i malen")
    UT.write_text(mal.replace("/*__DATA__*/null", js), encoding="utf-8")
    print(f"Skrev {UT.relative_to(ROT)} ({UT.stat().st_size // 1024} kB)")


def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    innst = les_innstillinger()
    spillere, advarsler = les_picks(innst)
    gammel = json.loads(KURSER.read_text(encoding="utf-8")) if KURSER.exists() else {}
    if "--kun-bygg" in sys.argv:
        kurser = gammel or {"oppdatert": None, "aksjer": {}, "fx": {}, "smaa_enheter": {}}
    else:
        print(f"Henter kurser for {len(spillere)} spillere …")
        kurser = hent_alt(innst, spillere, gammel)
        KURSER.write_text(json.dumps(kurser, ensure_ascii=False, indent=1), encoding="utf-8")
    for a in advarsler:
        print("  ADVARSEL", a)
    bygg_html(innst, spillere, advarsler, kurser)


if __name__ == "__main__":
    main()
