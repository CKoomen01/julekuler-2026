# Julekuler 2026

Aksjekonkurranse der hver deltaker velger 5 europeiske aksjer long og 5 short.
- **Periode:** 2.–24. desember 2026. Startkurs er sluttkursen 1. desember.
- **Innsats:** 10 000 kr fiktivt i hver posisjon.
- **Valuta:** Alt regnes om til NOK.

- **Dashboard:** https://ckoomen01.github.io/julekuler-2026/
- **Admin (bare for den som har nøkkelen):** https://ckoomen01.github.io/julekuler-2026/admin.html

## Mapper

| Sti | Hva |
|---|---|
| `julekuler-2026.html` | Det ferdige dashboardet. Én fil som kan åpnes direkte i nettleseren. Genereres automatisk. |
| `admin.html` | Adminsiden for å legge inn og låse porteføljene. Genereres automatisk. |
| `kilde/data/picks.json` | Deltakere og porteføljer. Skrives av adminsiden og låses der. |
| `kilde/data/innstillinger.json` | Datoer, innsats per posisjon og GitHub-repo |
| `kilde/data/kurser.json` | Hentede kurser og valuta. Genereres automatisk. |
| `kilde/mal/` | Malene for dashboardet og adminsiden (design og beregninger) |
| `kilde/worker/` | Cloudflare Worker (`julekuler-kurser`) som henter live-kurser når siden åpnes. Deploy: `npx wrangler deploy` i mappen. |
| `kilde/scripts/oppdater.py` | Finner aksjene, henter kurser fra Yahoo Finance og bygger HTML-filene |
| `.github/workflows/oppdater.yml` | Kjører skriptet hver time i børstiden og publiserer på GitHub Pages |

## Legge inn porteføljene

1. Lag en GitHub-nøkkel (fine-grained token) med tilgang bare til dette repoet og *Contents: Read and write*. Adminsiden har en lenke og forklaring.
2. Åpne adminsiden og logg inn med nøkkelen. Bare den som har skrivetilgang til repoet kan lagre.
3. Legg inn deltakerne og skriv tickerne **slik de står på børsen**, f.eks. `EQNR` (Oslo Børs), `NOVO B` (København), `VOLV B` (Stockholm), `SAP` (Xetra), `SHEL` (London) eller `ROG` (SIX). Velg børs for hver aksje.
4. Trykk **Lagre utkast**. Etter 1–2 minutter vises ✓ og selskapsnavnet ved hver aksje som ble funnet.
5. Når alle har ✓, trykker du **Lås porteføljene** før børsåpning 2. desember.

Etter låsing kan porteføljene ikke endres fra adminsiden. Dashboardet viser tidspunktet for låsingen og et fingeravtrykk (SHA-256) av porteføljene. Hvis filen likevel endres, viser dashboardet en rød advarsel. Hele endringsloggen ligger åpent på GitHub.

## Oppdatering av kurser

Siden henter ferske kurser fra Cloudflare-Workeren hver gang den åpnes, og sjekker etter nye kurser hvert 5. minutt mens den står åpen. Svarer ikke Workeren, brukes kursene som GitHub-jobben har bygget inn (planlagte kjøringer på GitHub kan bli forsinket eller hoppet over).

## Kjøre lokalt

```
python kilde/scripts/oppdater.py            # hent kurser og bygg
python kilde/scripts/oppdater.py --kun-bygg # bygg på nytt fra lagrede kurser
```

Skriptet bruker bare Pythons standardbibliotek.
