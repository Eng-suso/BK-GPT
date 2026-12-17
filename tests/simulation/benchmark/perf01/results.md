# PERF-01: costo accanto alla fedeltà

Generato da `tests/simulation/benchmark/perf01/report.py`. Macchina: 4 vCPU, 15 GB.

## Scalabilità su BPIC 2019

I primi N casi per inizio, divisi a metà per inizio: la discovery vede la prima metà, la simulazione
produce 10 repliche con tanti casi quanti la seconda. Budget del §6: discovery 2 h e 12 GB, replica 10 minuti.

| Casi | Casi della discovery | Eventi della discovery | Casi previsti | Eventi previsti |
| --- | --- | --- | --- | --- |
| 1000 | 498 | 3047 | 502 | 5310 |
| 10000 | 4921 | 38788 | 5079 | 32995 |
| 100000 | 49999 | 333181 | 50001 | 324727 |

### Costo

Discovery in secondi · replica (mediana) in secondi · picco in MB.

| Configurazione | 1000 | 10000 | 100000 |
| --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 0 · 0.002 · — | 0.014 · 0.033 · — | 0.2 · 0.383 · — |
| SIMOD, calendari fissi | 168 · 0.489 · 1112 | fuori budget (2017 s, 13738 MB) | fuori budget (1950 s, 12290 MB) |
| SIMOD con ritardi estranei | 296 · 0.526 · 1112 | fuori budget (2017 s, 13738 MB) | fuori budget (1950 s, 12290 MB) |
| SIMOD con ritardi estranei + arrivi AT-KDE | non applicabile (4.3 s, 201 MB) | fuori budget (2017 s, 13738 MB) | fuori budget (1950 s, 12290 MB) |
| SIMOD con ritardi estranei + arrivi di A rigiocati (diagnosi) | 296 · 0.472 · 1112 | fuori budget (2017 s, 13738 MB) | fuori budget (1950 s, 12290 MB) |
| SIMOD con ritardi estranei, calendari 24/7 (ablazione) | 296 · 0.429 · 1112 | fuori budget (2017 s, 13738 MB) | fuori budget (1950 s, 12290 MB) |
| ProSiT con regole (profondita' 3) | fallito (13.7 s, 1047 MB) | fuori budget (890 s, 12291 MB) | fuori budget (2251 s, 12289 MB) |
| ProSiT senza regole (profondita' 0) | 5.97 · 0.212 · 1002 | fuori budget (810 s, 12292 MB) | fuori budget (2165 s, 12289 MB) |
| AgentSimulator (scelta automatica) | 21.6 · 1.54 · 752 | fuori budget (146 s, 15391 MB) | fuori budget (1022 s, 21890 MB) |

### Fedeltà

W1 (ore) · NGD, media su 10 repliche; fra parentesi vince / pari / perde contro "B = A".

| Configurazione | 1000 | 10000 | 100000 |
| --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 241 · 0.40 | 311 · 0.18 | 103 · 0.08 |
| SIMOD, calendari fissi | 5782 · 0.48 (0 / 1 / 1) | fuori budget | fuori budget |
| SIMOD con ritardi estranei | 5791 · 0.48 (0 / 1 / 1) | fuori budget | fuori budget |
| SIMOD con ritardi estranei + arrivi AT-KDE | non applicabile | fuori budget | fuori budget |
| SIMOD con ritardi estranei + arrivi di A rigiocati (diagnosi) | 5791 · 0.48 (0 / 1 / 1) | fuori budget | fuori budget |
| SIMOD con ritardi estranei, calendari 24/7 (ablazione) | 1742 · 0.48 (0 / 1 / 1) | fuori budget | fuori budget |
| ProSiT con regole (profondita' 3) | fallito | fuori budget | fuori budget |
| ProSiT senza regole (profondita' 0) | 1206 · 0.65 (1 / 1 / 0) | fuori budget | fuori budget |
| AgentSimulator (scelta automatica) | 846 · 0.55 (1 / 1 / 0) | fuori budget | fuori budget |

### Crescita

Esponente k di tempo ∝ casi^k fra la dimensione più piccola e la più grande misurate
(1 = lineare). Tempo = discovery + somma delle repliche.

| Configurazione | k | Dimensioni misurate |
| --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 1.21 | 3 |
| SIMOD, calendari fissi | — | 1 |
| SIMOD con ritardi estranei | — | 1 |
| SIMOD con ritardi estranei + arrivi AT-KDE | — | 0 |
| SIMOD con ritardi estranei + arrivi di A rigiocati (diagnosi) | — | 1 |
| SIMOD con ritardi estranei, calendari 24/7 (ablazione) | — | 1 |
| ProSiT con regole (profondita' 3) | — | 0 |
| ProSiT senza regole (profondita' 0) | — | 1 |
| AgentSimulator (scelta automatica) | — | 1 |

## Costo e fedeltà di G3b (fase test, 25 log di sviluppo)

Discovery e simulazione in secondi, picco in MB (mediana e massimo sui log); fedeltà = vince / pari /
perde contro "B = A" sommando log × metriche identificabili (sei distanze di B2).

| Configurazione | Misurati | Fuori budget | Altro | Discovery med / max | Replica med / max | Picco med / max | Contro "B = A" |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 25 | 0 | 0 | 0.005 / 0.382 | 0.004 / 0.561 | — / — | base |
| SIMOD, calendari fissi | 24 | 1 | 0 | 153 / 7200 | 0.595 / 120 | 1087 / 11496 | 17 / 13 / 113 |
| SIMOD con ritardi estranei | 23 | 1 | 1 | 279 / 7200 | 0.753 / 14.1 | 1087 / 11496 | 24 / 14 / 105 |
| SIMOD con ritardi estranei + arrivi AT-KDE | 13 | 1 | 11 | 350 / 7200 | 0.888 / 13.1 | 1100 / 11496 | 25 / 4 / 114 |
| SIMOD con ritardi estranei + arrivi di A rigiocati (diagnosi) | 23 | 1 | 1 | 279 / 7200 | 0.673 / 12.6 | 1087 / 11496 | 30 / 16 / 97 |
| SIMOD con ritardi estranei, calendari 24/7 (ablazione) | 23 | 1 | 1 | 279 / 7200 | 0.712 / 13.7 | 1087 / 11496 | 15 / 18 / 110 |
| ProSiT con regole (profondita' 3) | 24 | 1 | 0 | 8.9 / 7215 | 0.209 / 11.1 | 942 / 11726 | 14 / 55 / 74 |
| ProSiT senza regole (profondita' 0) | 24 | 1 | 0 | 4.4 / 13200 | 0.137 / 5.83 | 902 / 11051 | 17 / 42 / 84 |
| AgentSimulator (scelta automatica) | 16 | 2 | 7 | 32.4 / 1461 | 1.58 / 43.9 | 721 / 2132 | 19 / 14 / 110 |
