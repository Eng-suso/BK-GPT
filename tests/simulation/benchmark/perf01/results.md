# PERF-01: costo accanto alla fedeltà

Generato da `tests/simulation/benchmark/perf01/report.py`. Macchina: 4 vCPU, 15 GB.

## Scalabilità su BPIC 2019

I primi N casi per inizio, divisi a metà per inizio: la discovery vede la prima metà, la simulazione
produce 10 repliche con tanti casi quanti la seconda. Budget del §6: discovery 2 h e 12 GB, replica 10 minuti.

| Casi | Casi della discovery | Eventi della discovery | Casi previsti | Eventi previsti |
| --- | --- | --- | --- | --- |
| 1000 | 498 | 3047 | 502 | 5310 |
| 10000 | 4921 | 38788 | 5079 | 32995 |

### Costo

Discovery in secondi · replica (mediana) in secondi · picco in MB.

| Configurazione | 1000 | 10000 |
| --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 0 · 0.002 · — | 0.014 · 0.033 · — |

### Fedeltà

W1 (ore) · NGD, media su 10 repliche; fra parentesi vince / pari / perde contro "B = A".

| Configurazione | 1000 | 10000 |
| --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 241 · 0.40 | 311 · 0.18 |

### Crescita

Esponente k di tempo ∝ casi^k fra la dimensione più piccola e la più grande misurate
(1 = lineare). Tempo = discovery + somma delle repliche.

| Configurazione | k | Dimensioni misurate |
| --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 1.51 | 2 |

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
