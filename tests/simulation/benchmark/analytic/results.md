# ANA-01 verità analitica del motore

Generato da `report.py` su `results/*.json` (`run.py`). Meta: ogni misura entro 3 errori standard
Monte Carlo dalla formula (Erlang C per stazione, equazioni di traffico di Jackson per la rete).

| motore | rete | repliche × casi | misure entro 3 SE | scarto massimo (SE) | tempo |
|---|---|---|---:|---:|---:|
| prosimos | M/M/1 | 30 × 50.000 | 3/3 | 0,61 | 154 s |
| prosimos | M/M/3 | 30 × 50.000 | 3/3 | 0,63 | 162 s |
| prosimos | Rete di Jackson (3 stazioni, ritorno) | 30 × 50.000 | 11/11 | 2,00 | 415 s |
| queuesim | M/M/1 | 30 × 200.000 | 3/3 | 1,51 | 64 s |
| queuesim | M/M/3 | 30 × 200.000 | 3/3 | 2,83 | 66 s |
| queuesim | Rete di Jackson (3 stazioni, ritorno) | 30 × 200.000 | 11/11 | 2,60 | 139 s |

## Prosimos 2.1 (dall'IR del prodotto)

Semi 1..30, 50.000 casi per replica, scartati il primo 10% e l'ultimo 10% per arrivo.

### M/M/1

| stazione | misura | formula | simulato ± SE | scarto (SE) | entro 3 SE |
|---|---|---:|---:|---:|:---:|
| Sportello | attesa in coda per visita (s) | 1.350,0 | 1.352,3 ± 12,8 | +0,18 | sì |
| Sportello | tempo in stazione per visita (s) | 1.800,0 | 1.802,6 ± 13,1 | +0,20 | sì |
| Sportello | utilizzo | 0,7500 | 0,7506 ± 0,0009 | +0,61 | sì |

### M/M/3

| stazione | misura | formula | simulato ± SE | scarto (SE) | entro 3 SE |
|---|---|---:|---:|---:|:---:|
| Istruttoria | attesa in coda per visita (s) | 2.106,7 | 2.114,4 ± 29,2 | +0,26 | sì |
| Istruttoria | tempo in stazione per visita (s) | 3.606,7 | 3.615,6 ± 30,1 | +0,29 | sì |
| Istruttoria | utilizzo | 0,8333 | 0,8340 ± 0,0011 | +0,63 | sì |

### Rete di Jackson (3 stazioni, ritorno)

| stazione | misura | formula | simulato ± SE | scarto (SE) | entro 3 SE |
|---|---|---:|---:|---:|:---:|
| Istruttoria | attesa in coda per visita (s) | 1.204,6 | 1.209,0 ± 9,9 | +0,44 | sì |
| Istruttoria | tempo in stazione per visita (s) | 2.004,6 | 2.008,8 ± 10,2 | +0,40 | sì |
| Istruttoria | utilizzo | 0,7752 | 0,7752 ± 0,0008 | +0,06 | sì |
| Verifica | attesa in coda per visita (s) | 1.616,4 | 1.636,3 ± 15,3 | +1,30 | sì |
| Verifica | tempo in stazione per visita (s) | 2.166,4 | 2.187,2 ± 15,6 | +1,33 | sì |
| Verifica | utilizzo | 0,7461 | 0,7473 ± 0,0011 | +1,13 | sì |
| Archivio | attesa in coda per visita (s) | 2.769,2 | 2.808,5 ± 25,9 | +1,52 | sì |
| Archivio | tempo in stazione per visita (s) | 3.969,2 | 4.008,6 ± 26,6 | +1,48 | sì |
| Archivio | utilizzo | 0,6977 | 0,6985 ± 0,0013 | +0,69 | sì |
| caso | attesa in coda del caso (s) | 3.682,4 | 3.719,5 ± 18,7 | +1,98 | sì |
| caso | tempo in sistema del caso (s) | 5.478,9 | 5.517,4 ± 19,2 | +2,00 | sì |

## QueueSim (comparatore indipendente)

Semi 1..30, 200.000 casi per replica, senza warm-up: le medie contano tutti i casi, dal sistema vuoto in poi.

### M/M/1

| stazione | misura | formula | simulato ± SE | scarto (SE) | entro 3 SE |
|---|---|---:|---:|---:|:---:|
| Sportello | attesa in coda per visita (s) | 1.350,0 | 1.343,7 ± 4,2 | -1,51 | sì |
| Sportello | tempo in stazione per visita (s) | 1.800,0 | 1.793,6 ± 4,3 | -1,51 | sì |
| Sportello | utilizzo | 0,7500 | 0,7498 ± 0,0004 | -0,65 | sì |

### M/M/3

| stazione | misura | formula | simulato ± SE | scarto (SE) | entro 3 SE |
|---|---|---:|---:|---:|:---:|
| Istruttoria | attesa in coda per visita (s) | 2.106,7 | 2.078,4 ± 10,0 | -2,83 | sì |
| Istruttoria | tempo in stazione per visita (s) | 3.606,7 | 3.577,6 ± 10,4 | -2,80 | sì |
| Istruttoria | utilizzo | 0,8333 | 0,8326 ± 0,0004 | -1,64 | sì |

### Rete di Jackson (3 stazioni, ritorno)

| stazione | misura | formula | simulato ± SE | scarto (SE) | entro 3 SE |
|---|---|---:|---:|---:|:---:|
| Istruttoria | attesa in coda per visita (s) | 1.204,6 | 1.194,2 ± 4,8 | -2,17 | sì |
| Istruttoria | tempo in stazione per visita (s) | 2.004,6 | 1.993,6 ± 4,9 | -2,26 | sì |
| Istruttoria | utilizzo | 0,7752 | 0,7742 ± 0,0004 | -2,60 | sì |
| Verifica | attesa in coda per visita (s) | 1.616,4 | 1.613,2 ± 9,1 | -0,35 | sì |
| Verifica | tempo in stazione per visita (s) | 2.166,4 | 2.163,3 ± 9,3 | -0,34 | sì |
| Verifica | utilizzo | 0,7461 | 0,7456 ± 0,0006 | -0,80 | sì |
| Archivio | attesa in coda per visita (s) | 2.769,2 | 2.770,6 ± 15,2 | +0,09 | sì |
| Archivio | tempo in stazione per visita (s) | 3.969,2 | 3.971,3 ± 15,6 | +0,13 | sì |
| Archivio | utilizzo | 0,6977 | 0,6980 ± 0,0006 | +0,57 | sì |
| caso | attesa in coda del caso (s) | 3.682,4 | 3.668,0 ± 12,9 | -1,12 | sì |
| caso | tempo in sistema del caso (s) | 5.478,9 | 5.464,0 ± 13,1 | -1,14 | sì |
