# Julekuler 2026

Aksjekonkurranse: hver spiller velger 5 europeiske aksjer long og 5 short. Perioden er 2.–24. desember 2026, med sluttkurs 1. desember som start. Hver posisjon er 10 000 kr fiktivt, og alt regnes om til NOK.

**Live:** https://ckoomen01.github.io/julekuler-2026/

## Mapper

| Sti | Hva |
|---|---|
| `julekuler-2026.html` | Det ferdige dashboardet. Én fil som kan åpnes direkte i nettleseren. Genereres automatisk. |
| `kilde/data/picks.csv` | **Spillernes valg.** Én linje per aksje: `spiller,retning,ticker` |
| `kilde/data/innstillinger.json` | Datoer, innsats per posisjon og GitHub-repo |
| `kilde/data/kurser.json` | Hentede kurser og valuta. Genereres automatisk. |
| `kilde/mal/dashboard.html` | Malen for dashboardet. Design og beregninger ligger her. |
| `kilde/scripts/oppdater.py` | Henter kurser fra Yahoo Finance og bygger HTML-filen |
| `.github/workflows/oppdater.yml` | Kjører skriptet hver time i børstiden og publiserer på GitHub Pages |

## Legge inn eller endre picks

1. Gå til *Legg inn picks* på nettsiden og fyll inn navn og tickere. Linjene lages automatisk.
2. Åpne `kilde/data/picks.csv` på GitHub (blyant-ikonet), lim inn linjene nederst og trykk *Commit changes*.
3. Etter 1–2 minutter er siden oppdatert. Tickere som ikke finnes vises som varsel øverst på siden.

Tickere følger Yahoo Finance, f.eks. `EQNR.OL`, `ASML.AS`, `NOVO-B.CO`, `SAP.DE`, `SHEL.L` og `RO.SW`.

## Kjøre lokalt

```
python kilde/scripts/oppdater.py            # hent kurser og bygg
python kilde/scripts/oppdater.py --kun-bygg # bygg på nytt fra lagrede kurser
```

Skriptet bruker bare Pythons standardbibliotek.
