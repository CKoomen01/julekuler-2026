/**
 * Julekuler 2026 – live-kurser.
 *
 * GET /kurser?s=EQNR.OL,MOWI.OL,EURNOK=X&fra=<unix>&til=<unix>
 * Henter daglige sluttkurser + siste kurs fra Yahoo Finance for hvert symbol
 * og svarer med JSON (CORS åpen, kun lesing). Hvert Yahoo-oppslag caches 2 min
 * på Cloudflare, så mange besøkende gir ikke mange kall til Yahoo.
 */
const SYMBOL = /^(?:[A-Z0-9][A-Z0-9-]{0,14}(?:\.[A-Z]{1,3})?|[A-Z]{6}=X)$/;
const MAKS = 45;
const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, OPTIONS",
  "Access-Control-Max-Age": "86400",
};

function svar(body, status = 200, cache = 60) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": `public, max-age=${cache}`, ...CORS },
  });
}

async function hent(sym, fra, til) {
  const sti = `/v8/finance/chart/${encodeURIComponent(sym)}?period1=${fra}&period2=${til}&interval=1d`;
  for (const vert of ["https://query2.finance.yahoo.com", "https://query1.finance.yahoo.com"]) {
    try {
      const r = await fetch(vert + sti, {
        headers: { "User-Agent": "Mozilla/5.0 (julekuler-live)", Accept: "application/json" },
        cf: { cacheTtl: 120, cacheEverything: true },
      });
      if (!r.ok) continue;
      const res = (await r.json())?.chart?.result?.[0];
      if (!res) continue;
      const m = res.meta || {};
      return {
        valuta: m.currency || null,
        gmtoffset: m.gmtoffset || 0,
        pris: m.regularMarketPrice ?? null,
        tid: m.regularMarketTime ?? null,
        ts: res.timestamp || [],
        close: res.indicators?.quote?.[0]?.close || [],
      };
    } catch (_) { /* prøv neste vert */ }
  }
  return null;
}

export default {
  async fetch(req) {
    if (req.method === "OPTIONS") return new Response(null, { status: 204, headers: CORS });
    const url = new URL(req.url);
    if (req.method !== "GET" || url.pathname !== "/kurser") return svar({ feil: "Bruk GET /kurser?s=..." }, 404, 300);

    const symboler = [...new Set((url.searchParams.get("s") || "").split(",").map(s => s.trim().toUpperCase()).filter(Boolean))];
    if (!symboler.length || symboler.length > MAKS || !symboler.every(s => SYMBOL.test(s)))
      return svar({ feil: `Oppgi 1–${MAKS} gyldige symboler i s=` }, 400, 300);

    const naa = Math.floor(Date.now() / 1000);
    const fra = Math.max(0, parseInt(url.searchParams.get("fra"), 10) || naa - 40 * 86400);
    const til = Math.min(naa + 2 * 86400, parseInt(url.searchParams.get("til"), 10) || naa + 86400);
    if (til - fra > 120 * 86400) return svar({ feil: "For langt tidsrom" }, 400, 300);

    const resultater = await Promise.all(symboler.map(s => hent(s, fra, til)));
    const data = {};
    symboler.forEach((s, i) => { if (resultater[i]) data[s] = resultater[i]; });
    return svar({ hentet: new Date().toISOString(), data }, 200, 60);
  },
};
