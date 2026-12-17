# B3.1: arrivi non stazionari

Generato da `tests/simulation/benchmark/b3_1/report.py` dai file in `results/`. Schede in
`docs/vpt/LOG.md`. Distanze di B2 (tempi in ore, NGD in [0, 1]): media ± semiampiezza IC 95%
su 10 repliche; (NV) = NOT VALIDATED (PROTOCOL.md §4). Più basso è meglio.

## Verdetti

| Scheda | Fase | Regola | Verdetto | Motivi |
| --- | --- | --- | --- | --- |
| B3.1-C1 arrivi di A rigiocati | validation | regola delle schede | **INCOMPLETO** | contro simod_extr: base mancante su Procure_to_Pay_5_timers; contro simod_extr: CAR vince su 9/22 log; contro simod_extr: CAR perde su 9 log (BPIC_2017_W, Loan_Application, Loan_Application_1_timer, ...); contro simod_extr: guardia W1 perde su 9 log; contro simod_extr: guardia RED perde su 9 log; contro simod_extr: guardia AED perde su 6 log; contro naive: CAR perde su bpic2012, Procure_to_Pay_5_timers; contro naive: guardia W1 perde su 15 log; contro naive: guardia NGD perde su 17 log; contro naive: guardia RED perde su 15 log; contro naive: guardia AED perde su 13 log; contro naive: guardia CED perde su 7 log; candidato non misurato (fallito, fuori budget o non applicabile) su bpic2012, Procure_to_Pay_5_timers, Procure_to_Pay_5_timers_after; contro simod_extr: AED vince su 11/24 log; contro simod_extr: AED perde su 6 log (BPIC_2012_W, BPIC_2017_W, Loan_Application, ...); contro simod_extr: guardia CAR perde su 9 log; contro naive: AED vince su 11/24 log; contro naive: AED perde su 13 log (bpic2012, bpic2013_incidents, Insurance_Claims, ...); contro naive: guardia CAR perde su 2 log |
| B3.1-C1 arrivi di A rigiocati | validation | meta del 2026-11-27 | **INCOMPLETO** | contro simod_extr: base mancante su Procure_to_Pay_5_timers; contro simod_extr: CAR vince su 9/21 log; contro simod_extr: CAR perde su 9 log (BPIC_2017_W, Loan_Application, Loan_Application_1_timer, ...); contro simod_extr: guardia W1 perde su 9 log; contro simod_extr: guardia RED perde su 9 log; contro simod_extr: guardia AED perde su 6 log; candidato non misurato (fallito, fuori budget o non applicabile) su Procure_to_Pay_5_timers, Procure_to_Pay_5_timers_after; esclusi, base non misurata: bpic2012 |
| B3.1-C2 giorni dell'input ricampionati | validation | regola delle schede | **INCOMPLETO** | contro simod_extr: base mancante su Procure_to_Pay_5_timers; contro simod_extr: CAR vince su 9/22 log; contro simod_extr: guardia W1 perde su 4 log; contro simod_extr: guardia RED perde su 4 log; contro simod_extr: guardia AED perde su 2 log; contro naive: CAR perde su 7 log (bpic2012, Pharmacy, Pharmacy_1_timer, ...); contro naive: guardia W1 perde su 15 log; contro naive: guardia NGD perde su 17 log; contro naive: guardia RED perde su 15 log; contro naive: guardia AED perde su 14 log; contro naive: guardia CED perde su 7 log; candidato non misurato (fallito, fuori budget o non applicabile) su bpic2012, Procure_to_Pay_5_timers, Procure_to_Pay_5_timers_after; contro simod_extr: AED vince su 4/24 log; contro simod_extr: AED perde su BPIC_2017_W, bpic2013_incidents; contro naive: AED vince su 10/24 log; contro naive: AED perde su 14 log (AcademicCredentials, bpic2012, bpic2013_incidents, ...); contro naive: guardia CAR perde su 7 log |
| B3.1-C2 giorni dell'input ricampionati | validation | meta del 2026-11-27 | **INCOMPLETO** | contro simod_extr: base mancante su Procure_to_Pay_5_timers; contro simod_extr: CAR vince su 9/21 log; contro simod_extr: guardia W1 perde su 4 log; contro simod_extr: guardia RED perde su 4 log; contro simod_extr: guardia AED perde su 2 log; candidato non misurato (fallito, fuori budget o non applicabile) su Procure_to_Pay_5_timers, Procure_to_Pay_5_timers_after; esclusi, base non misurata: bpic2012 |
| B3.1-C4 giorni delle ultime 4 settimane | validation_complete | regola delle schede | **NO-GO** | contro simod_extr: CAR vince su 10/23 log; contro simod_extr: CAR perde su BPIC_2012_W; contro simod_extr: guardia W1 perde su 4 log; contro simod_extr: guardia RED perde su 4 log; contro naive: CAR perde su 5 log (Pharmacy, Pharmacy_1_timer, Pharmacy_3_timers, ...); contro naive: guardia W1 perde su 15 log; contro naive: guardia NGD perde su 17 log; contro naive: guardia RED perde su 16 log; contro naive: guardia AED perde su 10 log; contro naive: guardia CED perde su 7 log; candidato non misurato (fallito, fuori budget o non applicabile) su bpic2012; contro simod_extr: AED vince su 5/23 log; contro naive: AED perde su 10 log (Insurance_Claims, Insurance_Claims_1_timer, Insurance_Claims_3_timers, ...); contro naive: guardia CAR perde su 5 log |
| B3.1-C4 giorni delle ultime 4 settimane | validation_complete | meta del 2026-11-27 | **NO-GO** | contro simod_extr: CAR vince su 10/23 log; contro simod_extr: CAR perde su BPIC_2012_W; contro simod_extr: guardia W1 perde su 4 log; contro simod_extr: guardia RED perde su 4 log; candidato non misurato (fallito, fuori budget o non applicabile) su bpic2012 |
| B3.1-C5 giorni dell'ultima settimana | validation_complete | regola delle schede | **NO-GO** | contro simod_extr: CAR vince su 11/23 log; contro simod_extr: CAR perde su AcademicCredentials, Procure_to_Pay, Procure_to_Pay_5_timers_after; contro simod_extr: guardia W1 perde su 4 log; contro simod_extr: guardia RED perde su 4 log; contro naive: CAR perde su 5 log (Pharmacy, Pharmacy_1_timer, Pharmacy_3_timers, ...); contro naive: guardia W1 perde su 15 log; contro naive: guardia NGD perde su 17 log; contro naive: guardia RED perde su 16 log; contro naive: guardia AED perde su 10 log; contro naive: guardia CED perde su 7 log; candidato non misurato (fallito, fuori budget o non applicabile) su bpic2012; contro simod_extr: AED vince su 5/23 log; contro simod_extr: AED perde su AcademicCredentials; contro simod_extr: guardia CAR perde su 3 log; contro naive: AED perde su 10 log (Insurance_Claims, Insurance_Claims_1_timer, Insurance_Claims_3_timers, ...); contro naive: guardia CAR perde su 5 log |
| B3.1-C5 giorni dell'ultima settimana | validation_complete | meta del 2026-11-27 | **NO-GO** | contro simod_extr: CAR vince su 11/23 log; contro simod_extr: CAR perde su AcademicCredentials, Procure_to_Pay, Procure_to_Pay_5_timers_after; contro simod_extr: guardia W1 perde su 4 log; contro simod_extr: guardia RED perde su 4 log; candidato non misurato (fallito, fuori budget o non applicabile) su bpic2012; contro simod_extr: AED perde su AcademicCredentials |

## Primarie contro ogni base

Vince / pari / perde sui log dove la primaria è identificabile.

| Scheda | Fase | Primaria | Base | Vince / pari / perde | Perde su |
| --- | --- | --- | --- | --- | --- |
| B3.1-C1 arrivi di A rigiocati | validation | CAR | simod_extr | 9 / 3 / 9 | BPIC_2017_W, Loan_Application, Loan_Application_1_timer, Loan_Application_3_timers, Loan_Application_5_timers, Loan_Application_5_timers_after, Procure_to_Pay, Procure_to_Pay_1_timer, Procure_to_Pay_3_timers |
| B3.1-C1 arrivi di A rigiocati | validation | CAR | naive | 20 / 0 / 2 | bpic2012, Procure_to_Pay_5_timers |
| B3.1-C1 arrivi di A rigiocati | validation | AED | simod_extr | 11 / 6 / 6 | BPIC_2012_W, BPIC_2017_W, Loan_Application, Procure_to_Pay, Procure_to_Pay_1_timer, Procure_to_Pay_3_timers |
| B3.1-C1 arrivi di A rigiocati | validation | AED | naive | 11 / 0 / 13 | bpic2012, bpic2013_incidents, Insurance_Claims, Insurance_Claims_1_timer, Insurance_Claims_3_timers, Insurance_Claims_5_timers, Insurance_Claims_5_timers_after, Pharmacy, Pharmacy_1_timer, Pharmacy_3_timers, Pharmacy_5_timers, Pharmacy_5_timers_after, Procure_to_Pay_5_timers |
| B3.1-C2 giorni dell'input ricampionati | validation | CAR | simod_extr | 9 / 12 / 0 | — |
| B3.1-C2 giorni dell'input ricampionati | validation | CAR | naive | 14 / 1 / 7 | bpic2012, Pharmacy, Pharmacy_1_timer, Pharmacy_3_timers, Pharmacy_5_timers, Pharmacy_5_timers_after, Procure_to_Pay_5_timers |
| B3.1-C2 giorni dell'input ricampionati | validation | AED | simod_extr | 4 / 17 / 2 | BPIC_2017_W, bpic2013_incidents |
| B3.1-C2 giorni dell'input ricampionati | validation | AED | naive | 10 / 0 / 14 | AcademicCredentials, bpic2012, bpic2013_incidents, Insurance_Claims, Insurance_Claims_1_timer, Insurance_Claims_3_timers, Insurance_Claims_5_timers, Insurance_Claims_5_timers_after, Pharmacy, Pharmacy_1_timer, Pharmacy_3_timers, Pharmacy_5_timers, Pharmacy_5_timers_after, Procure_to_Pay_5_timers |
| B3.1-C4 giorni delle ultime 4 settimane | validation_complete | CAR | simod_extr | 10 / 12 / 1 | BPIC_2012_W |
| B3.1-C4 giorni delle ultime 4 settimane | validation_complete | CAR | naive | 17 / 1 / 5 | Pharmacy, Pharmacy_1_timer, Pharmacy_3_timers, Pharmacy_5_timers, Pharmacy_5_timers_after |
| B3.1-C4 giorni delle ultime 4 settimane | validation_complete | AED | simod_extr | 5 / 18 / 0 | — |
| B3.1-C4 giorni delle ultime 4 settimane | validation_complete | AED | naive | 13 / 0 / 10 | Insurance_Claims, Insurance_Claims_1_timer, Insurance_Claims_3_timers, Insurance_Claims_5_timers, Insurance_Claims_5_timers_after, Pharmacy, Pharmacy_1_timer, Pharmacy_3_timers, Pharmacy_5_timers, Pharmacy_5_timers_after |
| B3.1-C5 giorni dell'ultima settimana | validation_complete | CAR | simod_extr | 11 / 9 / 3 | AcademicCredentials, Procure_to_Pay, Procure_to_Pay_5_timers_after |
| B3.1-C5 giorni dell'ultima settimana | validation_complete | CAR | naive | 17 / 1 / 5 | Pharmacy, Pharmacy_1_timer, Pharmacy_3_timers, Pharmacy_5_timers, Pharmacy_5_timers_after |
| B3.1-C5 giorni dell'ultima settimana | validation_complete | AED | simod_extr | 5 / 17 / 1 | AcademicCredentials |
| B3.1-C5 giorni dell'ultima settimana | validation_complete | AED | naive | 13 / 0 / 10 | Insurance_Claims, Insurance_Claims_1_timer, Insurance_Claims_3_timers, Insurance_Claims_5_timers, Insurance_Claims_5_timers_after, Pharmacy, Pharmacy_1_timer, Pharmacy_3_timers, Pharmacy_5_timers, Pharmacy_5_timers_after |

## Metriche, fase validation

### AcademicCredentials

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 97.5 ± 23 (NV) | 0.237 ± 0.011 (NV) | 45.1 ± 20 (NV) | 201 ± 28 | 2.43 ± 0.17 | 153 ± 12 (NV) | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 106 ± 2.2 (NV) | 0.295 ± 0.023 (NV) | 40.1 ± 0.83 (NV) | 258 ± 12 | 5.78 ± 0.15 | 210 ± 12 (NV) | 207 s, 1082 MB, 0.3 s/replica |
| SIMOD con ritardi estranei + arrivi di A rigiocati (diagnosi) | 99.1 ± 2.7 (NV) | 0.308 ± 0.02 (NV) | 38.3 ± 1.5 (NV) | 159 ± 10 | 5.61 ± 0.14 | 149 ± 11 (NV) | 206 s, 1082 MB, 0.1 s/replica |
| SIMOD con ritardi estranei + giorni dell'input ricampionati (B3.1-C2) | 103 ± 2.5 (NV) | 0.301 ± 0.022 (NV) | 40.1 ± 0.94 (NV) | 253 ± 18 | 5.29 ± 0.44 | 208 ± 18 (NV) | 207 s, 1082 MB, 0.2 s/replica |

### BPIC_2012_W

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 118 ± 6 | 0.292 ± 0.017 | 109 ± 7.1 | 179 ± 8 | 3.33 ± 0.73 | 133 ± 3.4 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 118 ± 6.4 | 0.584 ± 0.0047 | 58.7 ± 4.8 | 62 ± 2.1 | 4.73 ± 0.031 | 81.7 ± 4.3 | 906 s, 1210 MB, 1.4 s/replica |
| SIMOD con ritardi estranei + arrivi di A rigiocati (diagnosi) | 115 ± 5.7 | 0.582 ± 0.0065 | 58.3 ± 4.7 | 151 ± 8 | 4.6 ± 0.029 | 82.8 ± 4.2 | 904 s, 1210 MB, 1.1 s/replica |
| SIMOD con ritardi estranei + giorni dell'input ricampionati (B3.1-C2) | 113 ± 7.6 | 0.582 ± 0.008 | 57.2 ± 7.5 | 56.1 ± 6.4 | 4.73 ± 0.028 | 67.6 ± 6.9 | 906 s, 1210 MB, 1.4 s/replica |

### BPIC_2017_W

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 106 ± 3 | 0.143 ± 0.0026 | 76.9 ± 2.6 | 257 ± 5.4 | 0.654 ± 0.018 | 251 ± 6.1 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 98.4 ± 5 | 0.362 ± 0.0052 | 68.8 ± 5.3 | 51.2 ± 2.8 | 1.98 ± 0.02 | 67.9 ± 3.6 | 4526 s, 8965 MB, 3.2 s/replica |
| SIMOD con ritardi estranei + arrivi di A rigiocati (diagnosi) | 101 ± 3.9 | 0.364 ± 0.0044 | 70.4 ± 3.2 | 220 ± 7.8 | 1.9 ± 0.021 | 167 ± 3.4 | 4524 s, 8965 MB, 3.3 s/replica |
| SIMOD con ritardi estranei + giorni dell'input ricampionati (B3.1-C2) | 100 ± 5 | 0.365 ± 0.0043 | 72.8 ± 4.3 | 74.2 ± 14 | 1.88 ± 0.031 | 35 ± 9.3 | 4521 s, 8965 MB, 3.2 s/replica |

### bpic2012

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 10.4 ± 1.8 | 0.0505 ± 0.005 | 9.28 ± 1.9 | 196 ± 5.1 | 0.382 ± 0.028 | 250 ± 3.2 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | fuori budget | fuori budget | fuori budget | fuori budget | fuori budget | fuori budget | 818 s, 12553 MB, 0.0 s/replica |
| SIMOD con ritardi estranei + arrivi di A rigiocati (diagnosi) | fuori budget | fuori budget | fuori budget | fuori budget | fuori budget | fuori budget | 818 s, 12553 MB, 0.0 s/replica |
| SIMOD con ritardi estranei + giorni dell'input ricampionati (B3.1-C2) | fuori budget | fuori budget | fuori budget | fuori budget | fuori budget | fuori budget | 818 s, 12553 MB, 0.0 s/replica |

### bpic2013_incidents

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 467 ± 23 (NV) | 0.349 ± 0.01 (NV) | 202 ± 13 (NV) | 381 ± 42 | 1.84 ± 0.095 | 345 ± 23 (NV) | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 397 ± 22 (NV) | 0.811 ± 0.0055 (NV) | 798 ± 86 (NV) | 861 ± 86 | 3.33 ± 0.031 | 63.6 ± 3.4 (NV) | 6114 s, 1769 MB, 6.4 s/replica |
| SIMOD con ritardi estranei + arrivi di A rigiocati (diagnosi) | 420 ± 21 (NV) | 0.814 ± 0.0021 (NV) | 859 ± 1e+02 (NV) | 913 ± 1e+02 | 3.31 ± 0.029 | 54.4 ± 1.7 (NV) | 6122 s, 1769 MB, 7.0 s/replica |
| SIMOD con ritardi estranei + giorni dell'input ricampionati (B3.1-C2) | 589 ± 39 (NV) | 0.813 ± 0.0059 (NV) | 1.08e+03 ± 1.7e+02 (NV) | 3.54e+03 ± 1.3e+03 | 3.32 ± 0.048 | 2.46e+03 ± 1.2e+03 (NV) | 6122 s, 1769 MB, 6.4 s/replica |

### Insurance_Claims

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 0 ± 0 | 0.0534 ± 0.017 | 0 ± 0 | 1.32 ± 0.027 | 0.189 ± 0.0038 | 1.44 ± 0.028 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 0 ± 0 | 0.162 ± 0 | 0 ± 0 | 163 ± 1.1 | 0.281 ± 0.0013 | 163 ± 1.1 | 131 s, 1040 MB, 0.2 s/replica |
| SIMOD con ritardi estranei + arrivi di A rigiocati (diagnosi) | 42.7 ± 1.1 | 0.162 ± 0 | 13 ± 0.077 | 13 ± 0.077 | 0.0443 ± 0.00013 | 0.25 ± 0 | 131 s, 1040 MB, 0.2 s/replica |
| SIMOD con ritardi estranei + giorni dell'input ricampionati (B3.1-C2) | 65.8 ± 1.5 | 0.162 ± 0 | 24.2 ± 0.89 | 25 ± 1.3 | 0.0623 ± 0.0022 | 0.856 ± 0.63 | 131 s, 1040 MB, 0.1 s/replica |

### Insurance_Claims_1_timer

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 0 ± 0 | 0.0644 ± 0.015 | 0 ± 0 | 1.33 ± 0.032 | 0.19 ± 0.0046 | 1.44 ± 0.028 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 0 ± 0 | 0.127 ± 0 | 0 ± 0 | 146 ± 1.9 | 0.263 ± 0.003 | 146 ± 1.9 | 218 s, 1038 MB, 0.1 s/replica |
| SIMOD con ritardi estranei + arrivi di A rigiocati (diagnosi) | 65.8 ± 1.3 | 0.127 ± 0 | 22.1 ± 1.2 | 22.2 ± 1.2 | 0.0959 ± 0.0021 | 0.94 ± 8.4e-17 | 218 s, 1038 MB, 0.1 s/replica |
| SIMOD con ritardi estranei + giorni dell'input ricampionati (B3.1-C2) | 84.3 ± 3.2 | 0.127 ± 0 | 32.7 ± 1.9 | 32.8 ± 1.9 | 0.0966 ± 0.0028 | 0.065 ± 0.025 | 218 s, 1038 MB, 0.1 s/replica |

### Insurance_Claims_3_timers

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 0.158 ± 0.0056 | 0.0387 ± 0.012 | 0.0404 ± 0.0009 | 1.36 ± 0.024 | 0.194 ± 0.0034 | 1.45 ± 0.028 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 0.17 ± 0 | 0.177 ± 0 | 0.0472 ± 0 | 161 ± 1 | 0.302 ± 0.0011 | 161 ± 1 | 154 s, 1037 MB, 0.2 s/replica |
| SIMOD con ritardi estranei + arrivi di A rigiocati (diagnosi) | 25.7 ± 0.6 | 0.177 ± 0 | 8.9 ± 0.044 | 9.18 ± 0.043 | 0.0622 ± 7.5e-05 | 0.26 ± 0 | 154 s, 1037 MB, 0.1 s/replica |
| SIMOD con ritardi estranei + giorni dell'input ricampionati (B3.1-C2) | 60.7 ± 1.3 | 0.177 ± 0 | 21.6 ± 0.84 | 21.8 ± 0.83 | 0.0815 ± 0.0014 | 0.009 ± 0.0053 | 155 s, 1037 MB, 0.2 s/replica |

### Insurance_Claims_5_timers

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 0.045 ± 0.026 | 0.0387 ± 0.012 | 0.0944 ± 0.0071 | 1.36 ± 0.04 | 0.195 ± 0.0057 | 1.48 ± 0.03 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 60 ± 3.4 | 0.185 ± 0 | 19.2 ± 0.9 | 19.4 ± 0.9 | 0.0811 ± 0.0017 | 0 ± 0 | 224 s, 1035 MB, 0.2 s/replica |
| SIMOD con ritardi estranei + arrivi di A rigiocati (diagnosi) | 45.4 ± 1.7 | 0.185 ± 0 | 12.1 ± 0.38 | 12.2 ± 0.38 | 0.0703 ± 0.001 | 0 ± 0 | 224 s, 1035 MB, 0.1 s/replica |
| SIMOD con ritardi estranei + giorni dell'input ricampionati (B3.1-C2) | 57.7 ± 3.1 | 0.185 ± 0 | 18.8 ± 1.3 | 19 ± 1.3 | 0.0807 ± 0.0023 | 0 ± 0 | 225 s, 1035 MB, 0.2 s/replica |

### Insurance_Claims_5_timers_after

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 0.038 ± 0.024 | 0.062 ± 0.014 | 0.0049 ± 0.0015 | 1.33 ± 0.028 | 0.19 ± 0.004 | 1.51 ± 0.036 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 0.246 ± 0.048 | 0.213 ± 2.1e-17 | 0.0585 ± 0.0072 | 166 ± 0.006 | 0.283 ± 0.00086 | 166 ± 0 | 162 s, 1037 MB, 0.1 s/replica |
| SIMOD con ritardi estranei + arrivi di A rigiocati (diagnosi) | 79.4 ± 0.02 | 0.213 ± 2.1e-17 | 28.8 ± 0.71 | 28.7 ± 0.71 | 0.0768 ± 0.0018 | 0 ± 0 | 162 s, 1037 MB, 0.1 s/replica |
| SIMOD con ritardi estranei + giorni dell'input ricampionati (B3.1-C2) | 78.9 ± 0.018 | 0.213 ± 2.1e-17 | 29.5 ± 0.9 | 29.6 ± 0.91 | 0.0741 ± 0.0023 | 0 ± 0 | 162 s, 1037 MB, 0.1 s/replica |

### Loan_Application

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 31.2 ± 1.9 | 0.108 ± 0.023 | 22.4 ± 2.2 | 110 ± 7.1 | 0.501 ± 0.065 | 96.6 ± 4.8 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 30.7 ± 3.2 | 0.168 ± 0.02 | 21.6 ± 2.4 | 16.2 ± 2.9 | 0.65 ± 0.052 | 4.97 ± 1.8 | 229 s, 1071 MB, 0.3 s/replica |
| SIMOD con ritardi estranei + arrivi di A rigiocati (diagnosi) | 22.7 ± 3.4 | 0.157 ± 0.012 | 17.8 ± 2.5 | 21 ± 1.3 | 0.526 ± 0.042 | 22.5 ± 0.77 | 229 s, 1071 MB, 0.3 s/replica |
| SIMOD con ritardi estranei + giorni dell'input ricampionati (B3.1-C2) | 31.3 ± 2.2 | 0.17 ± 0.014 | 21.8 ± 1.9 | 16.7 ± 2.7 | 0.644 ± 0.069 | 3.81 ± 1.1 | 229 s, 1071 MB, 0.3 s/replica |

### Loan_Application_1_timer

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 32.1 ± 1.3 | 0.213 ± 0.014 | 20.6 ± 1.7 | 105 ± 6.1 | 0.555 ± 0.074 | 97.1 ± 4.8 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 19.4 ± 3 | 0.129 ± 0.036 | 15.4 ± 3.1 | 13.1 ± 4.5 | 0.507 ± 0.084 | 4.08 ± 1.6 | 988 s, 1928 MB, 0.3 s/replica |
| SIMOD con ritardi estranei + arrivi di A rigiocati (diagnosi) | 15 ± 1.2 | 0.128 ± 0.023 | 10.1 ± 0.9 | 11.5 ± 1.7 | 0.552 ± 0.052 | 22.2 ± 0.69 | 987 s, 1928 MB, 0.3 s/replica |
| SIMOD con ritardi estranei + giorni dell'input ricampionati (B3.1-C2) | 19.3 ± 2.8 | 0.119 ± 0.022 | 12.9 ± 2.3 | 10.2 ± 2.4 | 0.433 ± 0.057 | 1.3 ± 0.71 | 987 s, 1928 MB, 0.3 s/replica |

### Loan_Application_3_timers

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 34.3 ± 2.7 | 0.148 ± 0.014 | 23.9 ± 2.6 | 107 ± 6.3 | 0.603 ± 0.076 | 96.9 ± 4.6 | 0 s, 0 MB, 0.1 s/replica |
| SIMOD con ritardi estranei | 31.9 ± 2.1 | 0.182 ± 0.021 | 18.2 ± 2.8 | 11.1 ± 4.3 | 0.684 ± 0.086 | 8.17 ± 1.7 | 260 s, 1070 MB, 0.3 s/replica |
| SIMOD con ritardi estranei + arrivi di A rigiocati (diagnosi) | 22.6 ± 2.2 | 0.159 ± 0.013 | 13.5 ± 1.9 | 16.3 ± 2.5 | 0.639 ± 0.038 | 22.6 ± 0.73 | 260 s, 1070 MB, 0.4 s/replica |
| SIMOD con ritardi estranei + giorni dell'input ricampionati (B3.1-C2) | 32.9 ± 2.9 | 0.172 ± 0.017 | 18.6 ± 2.6 | 14.1 ± 2.8 | 0.708 ± 0.077 | 3.34 ± 1.5 | 259 s, 1070 MB, 0.3 s/replica |

### Loan_Application_5_timers

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 36.3 ± 0.58 | 0.0835 ± 0.015 | 23.1 ± 1.5 | 109 ± 6.3 | 1.28 ± 0.92 | 97.5 ± 4.9 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 19.7 ± 2.3 | 0.247 ± 0.014 | 17.2 ± 1.6 | 19.6 ± 2.9 | 1.09 ± 0.09 | 2.94 ± 1.2 | 262 s, 1081 MB, 0.2 s/replica |
| SIMOD con ritardi estranei + arrivi di A rigiocati (diagnosi) | 18 ± 1.8 | 0.239 ± 0.019 | 16 ± 1.8 | 17.4 ± 2.2 | 1.79 ± 1 | 23.2 ± 0.69 | 262 s, 1081 MB, 0.2 s/replica |
| SIMOD con ritardi estranei + giorni dell'input ricampionati (B3.1-C2) | 20.9 ± 2.7 | 0.239 ± 0.021 | 18.8 ± 1.5 | 19.9 ± 1.7 | 1.04 ± 0.14 | 0.573 ± 0.28 | 262 s, 1081 MB, 0.1 s/replica |

### Loan_Application_5_timers_after

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 33.7 ± 2.2 | 0.102 ± 0.013 | 25 ± 3.6 | 106 ± 5.7 | 0.559 ± 0.058 | 97.7 ± 4.8 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 24.2 ± 2.2 | 0.191 ± 0.011 | 20.3 ± 3.2 | 16.9 ± 3.6 | 0.635 ± 0.067 | 5.85 ± 2 | 206 s, 1075 MB, 0.4 s/replica |
| SIMOD con ritardi estranei + arrivi di A rigiocati (diagnosi) | 22.9 ± 3 | 0.19 ± 0.015 | 19.8 ± 3 | 22.9 ± 2.8 | 0.677 ± 0.052 | 23.7 ± 0.55 | 205 s, 1075 MB, 0.3 s/replica |
| SIMOD con ritardi estranei + giorni dell'input ricampionati (B3.1-C2) | 25.7 ± 4.2 | 0.176 ± 0.023 | 22.4 ± 3 | 18.9 ± 2.9 | 0.621 ± 0.051 | 5.04 ± 1.7 | 205 s, 1075 MB, 0.3 s/replica |

### Pharmacy

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 0.24 ± 0.11 | 0.0365 ± 0.0095 | 0.117 ± 0.062 | 18.1 ± 0.34 | 3.68 ± 0.017 | 18.3 ± 0.33 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 12.1 ± 1.7 | 0.0394 ± 0.0042 | 5.52 ± 1.4 | 119 ± 1.2 | 3.51 ± 3.3e-16 | 113 ± 0.43 | 162 s, 1033 MB, 0.1 s/replica |
| SIMOD con ritardi estranei + arrivi di A rigiocati (diagnosi) | 143 ± 0.082 | 0.0386 ± 0.0059 | 94.2 ± 4.1 | 93.5 ± 4.1 | 3.51 ± 3.3e-16 | 1.5 ± 0 | 162 s, 1033 MB, 0.1 s/replica |
| SIMOD con ritardi estranei + giorni dell'input ricampionati (B3.1-C2) | 12 ± 1.4 | 0.0375 ± 0.0047 | 5.19 ± 1.2 | 118 ± 1.3 | 3.51 ± 3.3e-16 | 113 ± 1.4 | 162 s, 1033 MB, 0.1 s/replica |

### Pharmacy_1_timer

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 0.264 ± 0.11 | 0.0425 ± 0.0063 | 0.0926 ± 0.046 | 18.1 ± 0.37 | 3.68 ± 0.017 | 18.3 ± 0.33 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 10.4 ± 1.7 | 0.0598 ± 0.0077 | 4.46 ± 0.71 | 118 ± 0.62 | 3.51 ± 0 | 114 ± 0 | 149 s, 1033 MB, 0.1 s/replica |
| SIMOD con ritardi estranei + arrivi di A rigiocati (diagnosi) | 143 ± 0.057 | 0.0523 ± 0.0059 | 87.1 ± 4.5 | 86.3 ± 4.5 | 3.51 ± 0 | 1.5 ± 0 | 149 s, 1033 MB, 0.1 s/replica |
| SIMOD con ritardi estranei + giorni dell'input ricampionati (B3.1-C2) | 11.2 ± 1.7 | 0.0472 ± 0.0078 | 5.11 ± 0.83 | 118 ± 1.1 | 3.51 ± 0 | 113 ± 1.5 | 149 s, 1033 MB, 0.1 s/replica |

### Pharmacy_3_timers

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 0.504 ± 0.17 | 0.0414 ± 0.0082 | 0.274 ± 0.099 | 18 ± 0.41 | 3.7 ± 0.017 | 18.3 ± 0.33 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 15.6 ± 1.4 | 0.0496 ± 0.0049 | 7.18 ± 1.1 | 121 ± 1 | 3.53 ± 0.0015 | 114 ± 0 | 152 s, 1020 MB, 0.1 s/replica |
| SIMOD con ritardi estranei + arrivi di A rigiocati (diagnosi) | 143 ± 0.08 | 0.0506 ± 0.0092 | 88.5 ± 4.2 | 87.7 ± 4.2 | 3.52 ± 0.0008 | 1.5 ± 0 | 152 s, 1020 MB, 0.1 s/replica |
| SIMOD con ritardi estranei + giorni dell'input ricampionati (B3.1-C2) | 16.2 ± 2.8 | 0.0498 ± 0.0061 | 7.65 ± 2 | 120 ± 1.1 | 3.53 ± 0.0021 | 112 ± 1.3 | 152 s, 1020 MB, 0.2 s/replica |

### Pharmacy_5_timers

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 0.622 ± 0.22 | 0.0285 ± 0.0076 | 0.23 ± 0.1 | 18.1 ± 0.34 | 3.69 ± 0.017 | 18.3 ± 0.33 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 10.1 ± 1.6 | 0.0392 ± 0.0028 | 4.58 ± 0.91 | 118 ± 0.82 | 3.53 ± 3.3e-16 | 113 ± 0.43 | 201 s, 1033 MB, 0.2 s/replica |
| SIMOD con ritardi estranei + arrivi di A rigiocati (diagnosi) | 143 ± 0.039 | 0.0418 ± 0.0054 | 87.4 ± 5.5 | 86.6 ± 5.5 | 3.53 ± 3.3e-16 | 1.5 ± 0 | 201 s, 1033 MB, 0.1 s/replica |
| SIMOD con ritardi estranei + giorni dell'input ricampionati (B3.1-C2) | 11.1 ± 2 | 0.0454 ± 0.0055 | 5.37 ± 1.2 | 118 ± 0.81 | 3.53 ± 3.3e-16 | 112 ± 1.3 | 201 s, 1033 MB, 0.1 s/replica |

### Pharmacy_5_timers_after

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 0.42 ± 0.16 | 0.0384 ± 0.0094 | 0.198 ± 0.092 | 18.1 ± 0.38 | 3.7 ± 0.016 | 18.3 ± 0.33 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 8.8 ± 1.2 | 0.0624 ± 0.0068 | 3.82 ± 0.76 | 117 ± 0.77 | 3.52 ± 0 | 114 ± 0 | 154 s, 1034 MB, 0.1 s/replica |
| SIMOD con ritardi estranei + arrivi di A rigiocati (diagnosi) | 143 ± 0.032 | 0.0589 ± 0.0057 | 84.9 ± 4.1 | 84.1 ± 4.1 | 3.52 ± 0 | 1.5 ± 0 | 154 s, 1034 MB, 0.1 s/replica |
| SIMOD con ritardi estranei + giorni dell'input ricampionati (B3.1-C2) | 9.93 ± 1.8 | 0.0619 ± 0.0033 | 4.45 ± 0.84 | 117 ± 0.68 | 3.52 ± 0.00011 | 112 ± 1.3 | 153 s, 1034 MB, 0.1 s/replica |

### Procure_to_Pay

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 13.1 ± 2.8 | 0.127 ± 0.013 | 3.9 ± 0.77 | 164 ± 5.1 | 0.25 ± 0.024 | 165 ± 5.5 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 117 ± 13 | 0.28 ± 0.0033 | 46.1 ± 8.4 | 45.9 ± 7.5 | 0.272 ± 0.023 | 1.99 ± 0.89 | 171 s, 1076 MB, 0.3 s/replica |
| SIMOD con ritardi estranei + arrivi di A rigiocati (diagnosi) | 128 ± 13 | 0.277 ± 0.002 | 43.9 ± 4.4 | 106 ± 4.6 | 0.282 ± 0.029 | 78.6 ± 5.3 | 170 s, 1076 MB, 0.2 s/replica |
| SIMOD con ritardi estranei + giorni dell'input ricampionati (B3.1-C2) | 101 ± 9.9 | 0.278 ± 0.0049 | 37 ± 6.4 | 38.4 ± 6.2 | 0.278 ± 0.022 | 0.913 ± 0.6 | 170 s, 1076 MB, 0.3 s/replica |

### Procure_to_Pay_1_timer

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 8.37 ± 1.5 | 0.0838 ± 0.019 | 3.06 ± 0.38 | 155 ± 5.4 | 0.206 ± 0.043 | 165 ± 5.5 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 91 ± 9.3 | 0.275 ± 0.008 | 28.7 ± 3.8 | 33.9 ± 3.3 | 0.254 ± 0.034 | 1.65 ± 0.64 | 243 s, 1086 MB, 0.3 s/replica |
| SIMOD con ritardi estranei + arrivi di A rigiocati (diagnosi) | 114 ± 16 | 0.278 ± 0.0055 | 34.7 ± 4.9 | 103 ± 4.5 | 0.281 ± 0.035 | 78.4 ± 5.4 | 243 s, 1086 MB, 0.4 s/replica |
| SIMOD con ritardi estranei + giorni dell'input ricampionati (B3.1-C2) | 92.9 ± 8.1 | 0.276 ± 0.0032 | 27 ± 4.7 | 35.7 ± 4.6 | 0.244 ± 0.03 | 2.54 ± 0.37 | 243 s, 1086 MB, 0.4 s/replica |

### Procure_to_Pay_3_timers

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 7.07 ± 1.9 | 0.0539 ± 0.013 | 4.1 ± 1.2 | 165 ± 8.7 | 0.232 ± 0.032 | 165 ± 5.5 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 124 ± 13 | 0.237 ± 0.0024 | 46.1 ± 7 | 44.7 ± 7.5 | 0.217 ± 0.024 | 2.38 ± 1.6 | 224 s, 1079 MB, 0.5 s/replica |
| SIMOD con ritardi estranei + arrivi di A rigiocati (diagnosi) | 128 ± 12 | 0.239 ± 0.0031 | 47.9 ± 4.3 | 111 ± 4.2 | 0.217 ± 0.026 | 78.1 ± 5.3 | 222 s, 1079 MB, 0.3 s/replica |
| SIMOD con ritardi estranei + giorni dell'input ricampionati (B3.1-C2) | 102 ± 9.3 | 0.24 ± 0.003 | 36.6 ± 5.8 | 38.2 ± 6 | 0.223 ± 0.029 | 1.12 ± 0.64 | 223 s, 1079 MB, 0.4 s/replica |

### Procure_to_Pay_5_timers

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 7.7 ± 2.3 | 0.0727 ± 0.013 | 3.11 ± 0.92 | 155 ± 6.6 | 0.227 ± 0.025 | 165 ± 5.5 | 0 s, 0 MB, 0.0 s/replica |


## Metriche, fase validation_complete

### AcademicCredentials

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 55.3 ± 11 (NV) | 0.287 ± 0.017 (NV) | 34.9 ± 11 (NV) | 124 ± 12 | 4.01 ± 0.49 | 129 ± 10 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 65.7 ± 10 (NV) | 0.302 ± 0.012 (NV) | 35.2 ± 8.1 (NV) | 47.6 ± 6.8 | 5.2 ± 0.19 | 27.5 ± 4.5 | 242 s, 1135 MB, 0.1 s/replica |
| SIMOD con ritardi estranei + giorni delle ultime 4 settimane dell'input ricampionati (B3.1-C4) | 70 ± 9.3 (NV) | 0.302 ± 0.013 (NV) | 34.9 ± 5.1 (NV) | 46.2 ± 4 | 5.03 ± 0.16 | 18.1 ± 3.5 | 242 s, 1135 MB, 0.1 s/replica |
| SIMOD con ritardi estranei + giorni dell'ultima settimana dell'input ripetuti (B3.1-C5) | 71.7 ± 12 (NV) | 0.308 ± 0.012 (NV) | 35.8 ± 7.4 (NV) | 71.8 ± 6.2 | 5.03 ± 0.13 | 60.3 ± 0.055 | 242 s, 1135 MB, 0.2 s/replica |

### BPIC_2012_W

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 59.9 ± 7.2 | 0.151 ± 0.013 | 22.9 ± 6.3 | 83.7 ± 5.4 | 3.73 ± 0.04 | 156 ± 3.7 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 53.2 ± 5.7 | 0.492 ± 0.011 | 63.8 ± 3 | 59.6 ± 3.8 | 4.95 ± 0.041 | 5.74 ± 0.9 | 757 s, 1246 MB, 1.2 s/replica |
| SIMOD con ritardi estranei + giorni delle ultime 4 settimane dell'input ricampionati (B3.1-C4) | 57.3 ± 6.2 | 0.489 ± 0.007 | 60.1 ± 2.8 | 46.6 ± 3 | 4.98 ± 0.042 | 21.6 ± 3.2 | 756 s, 1246 MB, 1.1 s/replica |
| SIMOD con ritardi estranei + giorni dell'ultima settimana dell'input ripetuti (B3.1-C5) | 61.8 ± 9 | 0.492 ± 0.008 | 61.1 ± 3.1 | 57.7 ± 2.9 | 4.87 ± 0.058 | 1.69 ± 0.13 | 756 s, 1246 MB, 1.1 s/replica |

### BPIC_2017_W

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 32.2 ± 5.9 | 0.0732 ± 0.0057 | 28.7 ± 3.8 | 142 ± 4.7 | 0.638 ± 0.022 | 196 ± 4.1 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 31.7 ± 3.8 | 0.346 ± 0.0041 | 20 ± 2.5 | 26.2 ± 3.2 | 1.9 ± 0.019 | 25.8 ± 2.8 | 2552 s, 6694 MB, 2.8 s/replica |
| SIMOD con ritardi estranei + giorni delle ultime 4 settimane dell'input ricampionati (B3.1-C4) | 31.2 ± 2.1 | 0.347 ± 0.0031 | 18.5 ± 1.8 | 28.9 ± 5.7 | 1.84 ± 0.012 | 14.6 ± 4.1 | 2550 s, 6694 MB, 2.6 s/replica |
| SIMOD con ritardi estranei + giorni dell'ultima settimana dell'input ripetuti (B3.1-C5) | 32.2 ± 3.7 | 0.345 ± 0.0058 | 19 ± 2.6 | 19.5 ± 1.7 | 1.84 ± 0.024 | 10.2 ± 0.31 | 2547 s, 6694 MB, 2.1 s/replica |

### bpic2013_incidents

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 2.72e+03 ± 4.6e+02 (NV) | 0.347 ± 0.019 (NV) | 765 ± 1.5e+02 (NV) | 2e+03 ± 3.8e+02 (NV) | 7.91 ± 0.76 (NV) | 2.14e+03 ± 3.5e+02 (NV) | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 3.8e+03 ± 3.3e+02 (NV) | 0.693 ± 0.01 (NV) | 3.45e+03 ± 7.6e+02 (NV) | 4.6e+03 ± 7.7e+02 (NV) | 8.3 ± 0.1 (NV) | 1.16e+03 ± 1.3e+02 (NV) | 241 s, 1057 MB, 0.2 s/replica |
| SIMOD con ritardi estranei + giorni delle ultime 4 settimane dell'input ricampionati (B3.1-C4) | 3.8e+03 ± 6.1e+02 (NV) | 0.689 ± 0.018 (NV) | 3.47e+03 ± 9.8e+02 (NV) | 3.58e+03 ± 9.9e+02 (NV) | 8.21 ± 0.097 (NV) | 105 ± 42 (NV) | 240 s, 1057 MB, 0.1 s/replica |
| SIMOD con ritardi estranei + giorni dell'ultima settimana dell'input ripetuti (B3.1-C5) | 3.41e+03 ± 4.3e+02 (NV) | 0.69 ± 0.021 (NV) | 3.29e+03 ± 8.3e+02 (NV) | 3.27e+03 ± 8.3e+02 (NV) | 8.29 ± 0.13 (NV) | 34.2 ± 0.016 (NV) | 240 s, 1057 MB, 0.1 s/replica |

### Insurance_Claims

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 0 ± 0 | 0.0534 ± 0.017 | 0 ± 0 | 1.32 ± 0.027 | 0.189 ± 0.0038 | 1.44 ± 0.028 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 0 ± 0 | 0.162 ± 0 | 0 ± 0 | 163 ± 1.1 | 0.281 ± 0.0013 | 163 ± 1.1 | 169 s, 1041 MB, 0.1 s/replica |
| SIMOD con ritardi estranei + giorni delle ultime 4 settimane dell'input ricampionati (B3.1-C4) | 66 ± 1.5 | 0.162 ± 0 | 24 ± 0.96 | 24.9 ± 1.3 | 0.0621 ± 0.0022 | 0.856 ± 0.63 | 169 s, 1041 MB, 0.1 s/replica |
| SIMOD con ritardi estranei + giorni dell'ultima settimana dell'input ripetuti (B3.1-C5) | 66 ± 1.5 | 0.162 ± 0 | 24 ± 0.96 | 24.9 ± 1.3 | 0.0621 ± 0.0022 | 0.856 ± 0.63 | 169 s, 1041 MB, 0.2 s/replica |

### Insurance_Claims_1_timer

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 0 ± 0 | 0.0644 ± 0.015 | 0 ± 0 | 1.33 ± 0.032 | 0.19 ± 0.0046 | 1.44 ± 0.028 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 1.14 ± 0.86 | 0.127 ± 0 | 0.206 ± 0.18 | 148 ± 3.1 | 0.25 ± 0.0045 | 148 ± 3 | 191 s, 1041 MB, 0.1 s/replica |
| SIMOD con ritardi estranei + giorni delle ultime 4 settimane dell'input ricampionati (B3.1-C4) | 120 ± 3.1 | 0.127 ± 0 | 50.9 ± 2 | 50.9 ± 2 | 0.128 ± 0.0031 | 0.065 ± 0.025 | 191 s, 1041 MB, 0.2 s/replica |
| SIMOD con ritardi estranei + giorni dell'ultima settimana dell'input ripetuti (B3.1-C5) | 120 ± 3.1 | 0.127 ± 0 | 50.9 ± 2 | 50.9 ± 2 | 0.128 ± 0.0031 | 0.065 ± 0.025 | 191 s, 1041 MB, 0.1 s/replica |

### Insurance_Claims_3_timers

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 0.158 ± 0.0056 | 0.0387 ± 0.012 | 0.0404 ± 0.0009 | 1.36 ± 0.024 | 0.194 ± 0.0034 | 1.45 ± 0.028 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 0.17 ± 0 | 0.177 ± 0 | 0.0472 ± 0 | 161 ± 1 | 0.282 ± 0.0014 | 161 ± 1 | 195 s, 1040 MB, 0.2 s/replica |
| SIMOD con ritardi estranei + giorni delle ultime 4 settimane dell'input ricampionati (B3.1-C4) | 115 ± 3 | 0.177 ± 0 | 44 ± 1.3 | 44.1 ± 1.2 | 0.12 ± 0.0022 | 0.009 ± 0.0053 | 195 s, 1040 MB, 0.1 s/replica |
| SIMOD con ritardi estranei + giorni dell'ultima settimana dell'input ripetuti (B3.1-C5) | 115 ± 3 | 0.177 ± 0 | 44 ± 1.3 | 44.1 ± 1.2 | 0.12 ± 0.0022 | 0.009 ± 0.0053 | 195 s, 1040 MB, 0.1 s/replica |

### Insurance_Claims_5_timers

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 0.045 ± 0.026 | 0.0387 ± 0.012 | 0.0944 ± 0.0071 | 1.36 ± 0.04 | 0.195 ± 0.0057 | 1.48 ± 0.03 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 69.3 ± 0.04 | 0.185 ± 0 | 28.5 ± 0.66 | 28.6 ± 0.67 | 0.0719 ± 0.0015 | 0 ± 0 | 199 s, 1039 MB, 0.2 s/replica |
| SIMOD con ritardi estranei + giorni delle ultime 4 settimane dell'input ricampionati (B3.1-C4) | 69.3 ± 0.044 | 0.185 ± 0 | 28.4 ± 0.85 | 28.5 ± 0.86 | 0.0713 ± 0.0022 | 0 ± 0 | 199 s, 1039 MB, 0.1 s/replica |
| SIMOD con ritardi estranei + giorni dell'ultima settimana dell'input ripetuti (B3.1-C5) | 69.3 ± 0.044 | 0.185 ± 0 | 28.4 ± 0.85 | 28.5 ± 0.86 | 0.0713 ± 0.0022 | 0 ± 0 | 199 s, 1039 MB, 0.1 s/replica |

### Insurance_Claims_5_timers_after

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 0.038 ± 0.024 | 0.062 ± 0.014 | 0.0049 ± 0.0015 | 1.33 ± 0.028 | 0.19 ± 0.004 | 1.51 ± 0.036 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 0.58 ± 0 | 0.213 ± 2.1e-17 | 0.113 ± 0 | 166 ± 0.0042 | 0.312 ± 0.00061 | 166 ± 0 | 171 s, 1038 MB, 0.1 s/replica |
| SIMOD con ritardi estranei + giorni delle ultime 4 settimane dell'input ricampionati (B3.1-C4) | 52.9 ± 2.7 | 0.213 ± 2.1e-17 | 16.3 ± 1.3 | 16.5 ± 1.3 | 0.0693 ± 0.0025 | 0 ± 0 | 171 s, 1038 MB, 0.1 s/replica |
| SIMOD con ritardi estranei + giorni dell'ultima settimana dell'input ripetuti (B3.1-C5) | 52.9 ± 2.7 | 0.213 ± 2.1e-17 | 16.3 ± 1.3 | 16.5 ± 1.3 | 0.0693 ± 0.0025 | 0 ± 0 | 171 s, 1038 MB, 0.1 s/replica |

### Loan_Application

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 31.2 ± 1.9 | 0.108 ± 0.023 | 22.4 ± 2.2 | 110 ± 7.1 | 0.501 ± 0.065 | 96.6 ± 4.8 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 32.2 ± 3.1 | 0.163 ± 0.0094 | 20.8 ± 2.8 | 15.1 ± 3.2 | 0.631 ± 0.047 | 4.83 ± 1.8 | 217 s, 1070 MB, 0.2 s/replica |
| SIMOD con ritardi estranei + giorni delle ultime 4 settimane dell'input ricampionati (B3.1-C4) | 32.1 ± 2.6 | 0.166 ± 0.016 | 22 ± 1.6 | 16.7 ± 1.8 | 0.639 ± 0.044 | 3.99 ± 1 | 217 s, 1070 MB, 0.2 s/replica |
| SIMOD con ritardi estranei + giorni dell'ultima settimana dell'input ripetuti (B3.1-C5) | 30.3 ± 2.6 | 0.169 ± 0.011 | 20.5 ± 2 | 16.4 ± 2.8 | 0.643 ± 0.067 | 1.98 ± 0.26 | 217 s, 1070 MB, 0.3 s/replica |

### Loan_Application_1_timer

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 32.1 ± 1.3 | 0.213 ± 0.014 | 20.6 ± 1.7 | 105 ± 6.1 | 0.555 ± 0.074 | 97.1 ± 4.8 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 20.7 ± 2.5 | 0.116 ± 0.025 | 12.8 ± 2.8 | 9.61 ± 3.3 | 0.442 ± 0.073 | 3.96 ± 1.6 | 1024 s, 1944 MB, 0.3 s/replica |
| SIMOD con ritardi estranei + giorni delle ultime 4 settimane dell'input ricampionati (B3.1-C4) | 22.5 ± 3.2 | 0.102 ± 0.024 | 14.7 ± 2.2 | 11.1 ± 2.5 | 0.498 ± 0.077 | 1.36 ± 0.77 | 1024 s, 1944 MB, 0.2 s/replica |
| SIMOD con ritardi estranei + giorni dell'ultima settimana dell'input ripetuti (B3.1-C5) | 21.3 ± 4.6 | 0.131 ± 0.033 | 14 ± 2.7 | 10.7 ± 3.3 | 0.493 ± 0.08 | 1.54 ± 0.34 | 1024 s, 1944 MB, 0.2 s/replica |

### Loan_Application_3_timers

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 34.3 ± 3.3 | 0.131 ± 0.015 | 22.7 ± 2.4 | 99.4 ± 6.8 | 0.658 ± 0.089 | 96.5 ± 5.5 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 30.7 ± 4 | 0.165 ± 0.02 | 20.1 ± 2.4 | 18.8 ± 3.7 | 0.664 ± 0.047 | 3.15 ± 1.3 | 206 s, 1072 MB, 0.3 s/replica |
| SIMOD con ritardi estranei + giorni delle ultime 4 settimane dell'input ricampionati (B3.1-C4) | 34.1 ± 2.5 | 0.163 ± 0.013 | 21.1 ± 2.5 | 20 ± 2.9 | 0.69 ± 0.058 | 1.27 ± 0.59 | 206 s, 1072 MB, 0.2 s/replica |
| SIMOD con ritardi estranei + giorni dell'ultima settimana dell'input ripetuti (B3.1-C5) | 30.7 ± 2 | 0.179 ± 0.017 | 18.1 ± 1.9 | 17.8 ± 2.4 | 0.658 ± 0.076 | 0.644 ± 0.23 | 206 s, 1072 MB, 0.4 s/replica |

### Loan_Application_5_timers

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 35.6 ± 2.1 | 0.0851 ± 0.013 | 21.1 ± 2.3 | 98.1 ± 8.8 | 0.734 ± 0.096 | 96.4 ± 5.6 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 18.6 ± 2.7 | 0.228 ± 0.013 | 19 ± 1.7 | 18.5 ± 2.1 | 3.28 ± 0.84 | 3.11 ± 1.5 | 208 s, 1079 MB, 0.2 s/replica |
| SIMOD con ritardi estranei + giorni delle ultime 4 settimane dell'input ricampionati (B3.1-C4) | 19.4 ± 3.7 | 0.231 ± 0.015 | 19 ± 2 | 20.5 ± 2.2 | 3.06 ± 0.99 | 0.389 ± 0.18 | 208 s, 1079 MB, 0.2 s/replica |
| SIMOD con ritardi estranei + giorni dell'ultima settimana dell'input ripetuti (B3.1-C5) | 19.7 ± 2.9 | 0.228 ± 0.0079 | 19.8 ± 1.6 | 21.5 ± 1.7 | 3.09 ± 0.94 | 0.499 ± 0.083 | 208 s, 1079 MB, 0.2 s/replica |

### Loan_Application_5_timers_after

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 33.7 ± 2.2 | 0.102 ± 0.013 | 25 ± 3.6 | 106 ± 5.7 | 0.559 ± 0.058 | 97.7 ± 4.8 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 23.1 ± 4.2 | 0.16 ± 0.0068 | 13.9 ± 3.7 | 10 ± 2.6 | 0.735 ± 0.046 | 8.25 ± 1.7 | 210 s, 1071 MB, 0.2 s/replica |
| SIMOD con ritardi estranei + giorni delle ultime 4 settimane dell'input ricampionati (B3.1-C4) | 15.6 ± 2.1 | 0.167 ± 0.014 | 7.4 ± 1.6 | 7.83 ± 2 | 0.721 ± 0.033 | 1.83 ± 0.41 | 209 s, 1071 MB, 0.2 s/replica |
| SIMOD con ritardi estranei + giorni dell'ultima settimana dell'input ripetuti (B3.1-C5) | 18.2 ± 2.2 | 0.155 ± 0.01 | 10.8 ± 1.9 | 11.9 ± 2 | 0.729 ± 0.041 | 1.61 ± 0.3 | 210 s, 1071 MB, 0.2 s/replica |

### Pharmacy

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 0.24 ± 0.11 | 0.0365 ± 0.0095 | 0.117 ± 0.062 | 18.1 ± 0.34 | 3.68 ± 0.017 | 18.3 ± 0.33 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 10.2 ± 2.6 | 0.0353 ± 0.0041 | 5.13 ± 0.77 | 118 ± 0.6 | 3.51 ± 3.3e-16 | 113 ± 0.43 | 137 s, 1035 MB, 0.1 s/replica |
| SIMOD con ritardi estranei + giorni delle ultime 4 settimane dell'input ricampionati (B3.1-C4) | 10.6 ± 1.7 | 0.0388 ± 0.005 | 4.51 ± 0.53 | 117 ± 1.1 | 3.51 ± 3.3e-16 | 113 ± 1.3 | 137 s, 1035 MB, 0.1 s/replica |
| SIMOD con ritardi estranei + giorni dell'ultima settimana dell'input ripetuti (B3.1-C5) | 10.6 ± 1.7 | 0.0388 ± 0.005 | 4.51 ± 0.53 | 117 ± 1.1 | 3.51 ± 3.3e-16 | 113 ± 1.3 | 137 s, 1035 MB, 0.1 s/replica |

### Pharmacy_1_timer

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 0.22 ± 0.09 | 0.0393 ± 0.011 | 0.0441 ± 0.022 | 18 ± 0.42 | 3.67 ± 0.014 | 18 ± 0.42 | 0 s, 0 MB, 0.1 s/replica |
| SIMOD con ritardi estranei | 10.9 ± 1.7 | 0.0519 ± 0.0079 | 5.26 ± 0.89 | 109 ± 0.87 | 3.48 ± 0 | 104 ± 0.44 | 152 s, 1034 MB, 0.1 s/replica |
| SIMOD con ritardi estranei + giorni delle ultime 4 settimane dell'input ricampionati (B3.1-C4) | 9.75 ± 2.9 | 0.0508 ± 0.0075 | 4.58 ± 1.8 | 109 ± 2.4 | 3.48 ± 0 | 105 ± 3.2 | 152 s, 1034 MB, 0.1 s/replica |
| SIMOD con ritardi estranei + giorni dell'ultima settimana dell'input ripetuti (B3.1-C5) | 9.75 ± 2.9 | 0.0508 ± 0.0075 | 4.58 ± 1.8 | 109 ± 2.4 | 3.48 ± 0 | 105 ± 3.2 | 152 s, 1034 MB, 0.1 s/replica |

### Pharmacy_3_timers

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 0.412 ± 0.13 | 0.0385 ± 0.0064 | 0.199 ± 0.069 | 17.9 ± 0.49 | 3.69 ± 0.011 | 18.1 ± 0.49 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 10.9 ± 1.9 | 0.0416 ± 0.0056 | 4.51 ± 1 | 110 ± 0.84 | 3.5 ± 0 | 106 ± 1.1e-14 | 171 s, 1034 MB, 0.2 s/replica |
| SIMOD con ritardi estranei + giorni delle ultime 4 settimane dell'input ricampionati (B3.1-C4) | 11 ± 3.3 | 0.0424 ± 0.0051 | 5.79 ± 1.6 | 111 ± 1.9 | 3.5 ± 0.00014 | 106 ± 2.9 | 171 s, 1034 MB, 0.1 s/replica |
| SIMOD con ritardi estranei + giorni dell'ultima settimana dell'input ripetuti (B3.1-C5) | 11 ± 3.3 | 0.0424 ± 0.0051 | 5.79 ± 1.6 | 111 ± 1.9 | 3.5 ± 0.00014 | 106 ± 2.9 | 171 s, 1034 MB, 0.2 s/replica |

### Pharmacy_5_timers

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 0.499 ± 0.16 | 0.028 ± 0.0083 | 0.159 ± 0.065 | 17.9 ± 0.44 | 3.68 ± 0.012 | 18 ± 0.42 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 9.85 ± 1.6 | 0.0383 ± 0.003 | 4.46 ± 0.57 | 108 ± 0.57 | 3.5 ± 0 | 104 ± 0.54 | 168 s, 1034 MB, 0.1 s/replica |
| SIMOD con ritardi estranei + giorni delle ultime 4 settimane dell'input ricampionati (B3.1-C4) | 11.8 ± 3 | 0.0427 ± 0.0035 | 5.39 ± 1.7 | 109 ± 2.4 | 3.5 ± 0 | 104 ± 3.3 | 168 s, 1034 MB, 0.1 s/replica |
| SIMOD con ritardi estranei + giorni dell'ultima settimana dell'input ripetuti (B3.1-C5) | 11.8 ± 3 | 0.0427 ± 0.0035 | 5.39 ± 1.7 | 109 ± 2.4 | 3.5 ± 0 | 104 ± 3.3 | 168 s, 1034 MB, 0.1 s/replica |

### Pharmacy_5_timers_after

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 0.4 ± 0.15 | 0.0391 ± 0.0075 | 0.157 ± 0.071 | 18.2 ± 0.36 | 3.68 ± 0.018 | 18.3 ± 0.32 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 9.9 ± 1.2 | 0.0449 ± 0.0086 | 4.44 ± 0.83 | 113 ± 0.69 | 3.51 ± 0 | 109 ± 0.0023 | 170 s, 1033 MB, 0.1 s/replica |
| SIMOD con ritardi estranei + giorni delle ultime 4 settimane dell'input ricampionati (B3.1-C4) | 10.1 ± 2.2 | 0.0406 ± 0.0089 | 4.77 ± 1.3 | 113 ± 1.2 | 3.51 ± 9.8e-05 | 108 ± 2.2 | 170 s, 1033 MB, 0.1 s/replica |
| SIMOD con ritardi estranei + giorni dell'ultima settimana dell'input ripetuti (B3.1-C5) | 10.1 ± 2.2 | 0.0406 ± 0.0089 | 4.77 ± 1.3 | 113 ± 1.2 | 3.51 ± 9.8e-05 | 108 ± 2.2 | 170 s, 1033 MB, 0.2 s/replica |

### Procure_to_Pay

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 6.04 ± 0.81 | 0.0946 ± 0.016 | 6.75 ± 1 | 162 ± 9.8 | 0.239 ± 0.03 | 159 ± 5.8 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 95.8 ± 13 | 0.253 ± 0.0042 | 30.9 ± 5.1 | 34.3 ± 4.6 | 0.224 ± 0.031 | 1.35 ± 0.65 | 245 s, 1078 MB, 0.3 s/replica |
| SIMOD con ritardi estranei + giorni delle ultime 4 settimane dell'input ricampionati (B3.1-C4) | 92 ± 6.9 | 0.251 ± 0.0029 | 30.5 ± 4.2 | 36.4 ± 4.1 | 0.219 ± 0.032 | 1.91 ± 0.86 | 245 s, 1078 MB, 0.2 s/replica |
| SIMOD con ritardi estranei + giorni dell'ultima settimana dell'input ripetuti (B3.1-C5) | 87.4 ± 6.2 | 0.251 ± 0.0018 | 27.5 ± 2.5 | 34.5 ± 2.6 | 0.225 ± 0.029 | 2.93 ± 0.26 | 245 s, 1078 MB, 0.2 s/replica |

### Procure_to_Pay_1_timer

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 11.1 ± 2.3 | 0.0624 ± 0.01 | 6.83 ± 1.2 | 151 ± 8 | 0.26 ± 0.027 | 159 ± 5.8 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 82.4 ± 9.5 | 0.219 ± 0.0057 | 33.6 ± 6.3 | 38.9 ± 5.9 | 0.33 ± 0.04 | 0.904 ± 0.58 | 217 s, 1087 MB, 0.3 s/replica |
| SIMOD con ritardi estranei + giorni delle ultime 4 settimane dell'input ricampionati (B3.1-C4) | 82.7 ± 15 | 0.219 ± 0.0038 | 32.4 ± 6.2 | 38.6 ± 6.1 | 0.331 ± 0.043 | 0.656 ± 0.48 | 217 s, 1087 MB, 0.2 s/replica |
| SIMOD con ritardi estranei + giorni dell'ultima settimana dell'input ripetuti (B3.1-C5) | 83.7 ± 7.6 | 0.217 ± 0.0068 | 33.6 ± 4.6 | 39.7 ± 4.5 | 0.336 ± 0.035 | 0.683 ± 0.3 | 217 s, 1087 MB, 0.3 s/replica |

### Procure_to_Pay_3_timers

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 5.73 ± 1.2 | 0.0582 ± 0.017 | 3.86 ± 0.79 | 162 ± 7.9 | 0.209 ± 0.037 | 159 ± 5.8 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 94.3 ± 11 | 0.243 ± 0.0035 | 34.3 ± 5.4 | 30.3 ± 5.3 | 0.21 ± 0.035 | 1.37 ± 0.8 | 228 s, 1076 MB, 0.2 s/replica |
| SIMOD con ritardi estranei + giorni delle ultime 4 settimane dell'input ricampionati (B3.1-C4) | 82.8 ± 6.4 | 0.245 ± 0.0035 | 30.2 ± 4 | 28.1 ± 3.9 | 0.188 ± 0.019 | 0.611 ± 0.36 | 228 s, 1076 MB, 0.2 s/replica |
| SIMOD con ritardi estranei + giorni dell'ultima settimana dell'input ripetuti (B3.1-C5) | 89.6 ± 15 | 0.242 ± 0.0026 | 33.1 ± 7 | 30.7 ± 6.7 | 0.201 ± 0.028 | 0.455 ± 0.31 | 228 s, 1076 MB, 0.3 s/replica |

### Procure_to_Pay_5_timers

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 7.7 ± 2.3 | 0.0727 ± 0.013 | 3.11 ± 0.92 | 155 ± 6.6 | 0.227 ± 0.025 | 165 ± 5.5 | 0 s, 0 MB, 0.1 s/replica |
| SIMOD con ritardi estranei | 102 ± 12 | 0.245 ± 0.0044 | 29.9 ± 6.2 | 30.1 ± 5.8 | 0.231 ± 0.019 | 1.84 ± 1.1 | 298 s, 1076 MB, 0.3 s/replica |
| SIMOD con ritardi estranei + giorni delle ultime 4 settimane dell'input ricampionati (B3.1-C4) | 100 ± 5.4 | 0.25 ± 0.0056 | 28 ± 3.4 | 30.8 ± 3.1 | 0.238 ± 0.0077 | 1.42 ± 0.88 | 298 s, 1076 MB, 0.2 s/replica |
| SIMOD con ritardi estranei + giorni dell'ultima settimana dell'input ripetuti (B3.1-C5) | 103 ± 9.9 | 0.248 ± 0.005 | 27.9 ± 4.6 | 29.8 ± 4.5 | 0.229 ± 0.022 | 0.575 ± 0.28 | 298 s, 1076 MB, 0.3 s/replica |

### Procure_to_Pay_5_timers_after

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 7.24 ± 2 | 0.0604 ± 0.018 | 4.63 ± 0.65 | 155 ± 7.4 | 0.202 ± 0.036 | 159 ± 5.8 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 90 ± 8.1 | 0.277 ± 0.0033 | 34.2 ± 5.5 | 38.8 ± 5.2 | 0.214 ± 0.031 | 1.57 ± 0.68 | 265 s, 1076 MB, 0.2 s/replica |
| SIMOD con ritardi estranei + giorni delle ultime 4 settimane dell'input ricampionati (B3.1-C4) | 76.1 ± 12 | 0.278 ± 0.0038 | 28.4 ± 6.8 | 36.2 ± 6.9 | 0.208 ± 0.038 | 1.99 ± 0.91 | 265 s, 1076 MB, 0.3 s/replica |
| SIMOD con ritardi estranei + giorni dell'ultima settimana dell'input ripetuti (B3.1-C5) | 86.2 ± 7.9 | 0.276 ± 0.0038 | 31.3 ± 2.9 | 39.5 ± 3 | 0.197 ± 0.024 | 2.87 ± 0.29 | 265 s, 1076 MB, 0.3 s/replica |


## Metriche, fase test

### AcademicCredentials

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 28.8 ± 3.6 | 0.179 ± 0.0056 | 25.9 ± 2.2 | 62.3 ± 6.2 | 1.39 ± 0.12 | 95.5 ± 17 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | fallito | fallito | fallito | fallito | fallito | fallito | 78 s, 1122 MB, 0.0 s/replica |

### BPIC_2012_W

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 28.1 ± 2 | 0.0831 ± 0.005 | 10.1 ± 2.6 | 29.7 ± 4.4 | 0.8 ± 0.15 | 38.2 ± 4.3 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 43.5 ± 2 | 0.504 ± 0.0038 | 64.9 ± 2.6 | 79.5 ± 8.3 | 2.05 ± 0.025 | 48.2 ± 5.9 | 1271 s, 1264 MB, 8.6 s/replica |

### BPIC_2017_W

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 30.6 ± 1.5 | 0.0788 ± 0.0015 | 11.4 ± 1.6 | 42.8 ± 4 | 0.66 ± 0.011 | 35.9 ± 3.8 | 1 s, 0 MB, 0.2 s/replica |
| SIMOD con ritardi estranei | 18.8 ± 0.97 | 0.28 ± 0.0015 | 8.17 ± 0.48 | 56.2 ± 9.9 | 2.31 ± 0.013 | 102 ± 11 | 2660 s, 4259 MB, 12.5 s/replica |

### bpic2012

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 16.9 ± 1.5 (NV) | 0.0546 ± 0.0016 (NV) | 16.6 ± 1.6 (NV) | 60.3 ± 3.3 | 0.222 ± 0.013 | 48.7 ± 2.7 | 2 s, 0 MB, 0.5 s/replica |

### bpic2013_incidents

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 384 ± 7.8 (NV) | 0.329 ± 0.0037 (NV) | 177 ± 4 (NV) | 334 ± 16 | 1.75 ± 0.079 | 291 ± 6.4 (NV) | 1 s, 0 MB, 0.3 s/replica |

### Insurance_Claims

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 0 ± 0 | 0.0145 ± 0.0048 | 0 ± 0 | 2.57 ± 0.02 | 0.367 ± 0.0028 | 2.39 ± 0.018 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 14.9 ± 1.1 | 0.187 ± 0 | 10.8 ± 0.88 | 144 ± 0.17 | 0.363 ± 0.00085 | 134 ± 1 | 228 s, 1166 MB, 0.5 s/replica |

### Insurance_Claims_1_timer

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 0.04 ± 0 | 0.034 ± 0.0045 | 0.0156 ± 0 | 2.52 ± 0.027 | 0.361 ± 0.0039 | 2.39 ± 0.018 | 0 s, 0 MB, 0.1 s/replica |
| SIMOD con ritardi estranei | 13.9 ± 0.88 | 0.206 ± 2.1e-17 | 10.7 ± 0.74 | 141 ± 0.34 | 0.372 ± 0.001 | 130 ± 0.77 | 247 s, 1078 MB, 0.3 s/replica |

### Insurance_Claims_3_timers

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 0.496 ± 0.0064 | 0.0168 ± 0.0057 | 0.136 ± 0.0011 | 2.54 ± 0.022 | 0.362 ± 0.0032 | 2.38 ± 0.018 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 13.8 ± 0.66 | 0.199 ± 0 | 10.5 ± 0.47 | 143 ± 0.17 | 0.362 ± 0.00084 | 133 ± 0.4 | 241 s, 1077 MB, 0.8 s/replica |

### Insurance_Claims_5_timers

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 0.035 ± 0.012 | 0.0228 ± 0.0053 | 0.155 ± 0.0028 | 2.56 ± 0.026 | 0.366 ± 0.0037 | 2.37 ± 0.02 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 12.2 ± 1.1 | 0.189 ± 0 | 9.67 ± 0.93 | 143 ± 0.36 | 0.371 ± 0.0011 | 134 ± 1.2 | 234 s, 1069 MB, 0.6 s/replica |

### Insurance_Claims_5_timers_after

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 0.065 ± 0.016 | 0.0171 ± 0.0038 | 0.0707 ± 0.0023 | 2.55 ± 0.026 | 0.364 ± 0.0038 | 2.36 ± 0.021 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 12.8 ± 0.79 | 0.184 ± 0 | 10 ± 0.69 | 141 ± 0.27 | 0.361 ± 0.00068 | 131 ± 0.74 | 278 s, 1074 MB, 1.0 s/replica |

### Loan_Application

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 43.4 ± 1.1 | 0.103 ± 0.0057 | 28.2 ± 1.1 | 44.6 ± 3.6 | 0.161 ± 0.034 | 9.03 ± 2.6 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 33 ± 6.6 | 0.118 ± 0.013 | 21.8 ± 4.6 | 20 ± 4.9 | 0.354 ± 0.014 | 6.37 ± 1.3 | 310 s, 1116 MB, 1.4 s/replica |

### Loan_Application_1_timer

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 40.2 ± 1.2 | 0.0761 ± 0.0061 | 28.7 ± 1.2 | 31.6 ± 4.2 | 0.174 ± 0.014 | 7.79 ± 2.8 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 23.5 ± 4 | 0.194 ± 0.012 | 17.1 ± 3.2 | 10.6 ± 2.1 | 0.151 ± 0.012 | 6.2 ± 1.7 | 1344 s, 2141 MB, 1.1 s/replica |

### Loan_Application_3_timers

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 47.2 ± 1.2 | 0.0983 ± 0.0047 | 32.4 ± 0.97 | 46.2 ± 6 | 0.205 ± 0.039 | 7.81 ± 2.1 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 32.4 ± 5.4 | 0.207 ± 0.0053 | 22.2 ± 3.1 | 15.5 ± 4.5 | 0.283 ± 0.023 | 8.25 ± 3 | 283 s, 1094 MB, 1.1 s/replica |

### Loan_Application_5_timers

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 46.6 ± 1 | 0.0548 ± 0.0057 | 29.7 ± 0.92 | 33 ± 4.6 | 0.286 ± 0.048 | 7.77 ± 2.1 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 30.3 ± 3 | 0.217 ± 0.006 | 21.8 ± 1.9 | 13.1 ± 3.1 | 0.429 ± 0.019 | 5.86 ± 1.3 | 287 s, 1104 MB, 1.0 s/replica |

### Loan_Application_5_timers_after

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 45.6 ± 1.5 | 0.0797 ± 0.0066 | 30.2 ± 0.9 | 38.5 ± 7.6 | 0.191 ± 0.033 | 8.14 ± 2.2 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 21.5 ± 2.3 | 0.175 ± 0.0092 | 16.7 ± 3.1 | 21.5 ± 2.5 | 0.284 ± 0.024 | 7.6 ± 2 | 302 s, 1104 MB, 1.4 s/replica |

### Pharmacy

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 0.0768 ± 0.025 | 0.0158 ± 0.0046 | 0.0265 ± 0.0097 | 31.9 ± 0.31 | 7.44 ± 0.011 | 32 ± 0.32 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 1.56 ± 0.17 | 0.0359 ± 0.0029 | 0.747 ± 0.15 | 133 ± 0.15 | 7.43 ± 0.0044 | 132 ± 0.12 | 168 s, 1063 MB, 0.6 s/replica |

### Pharmacy_1_timer

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 0.113 ± 0.041 | 0.0202 ± 0.0033 | 0.0365 ± 0.018 | 31.9 ± 0.3 | 7.43 ± 0.011 | 32 ± 0.32 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 2.11 ± 0.26 | 0.0331 ± 0.0016 | 0.897 ± 0.2 | 133 ± 0.15 | 7.43 ± 0.0032 | 132 ± 0.12 | 200 s, 1066 MB, 0.6 s/replica |

### Pharmacy_3_timers

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 0.149 ± 0.089 | 0.0216 ± 0.0035 | 0.0487 ± 0.029 | 32 ± 0.31 | 7.44 ± 0.011 | 32 ± 0.32 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 1.42 ± 0.14 | 0.0372 ± 0.0033 | 0.643 ± 0.11 | 133 ± 0.13 | 7.43 ± 0.0021 | 133 ± 0 | 200 s, 1063 MB, 0.6 s/replica |

### Pharmacy_5_timers

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 0.0838 ± 0.046 | 0.0228 ± 0.0024 | 0.0495 ± 0.026 | 32 ± 0.31 | 7.43 ± 0.0097 | 32 ± 0.32 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 1.23 ± 0.21 | 0.0411 ± 0.0021 | 0.578 ± 0.16 | 133 ± 0.2 | 7.44 ± 0.0023 | 133 ± 0 | 189 s, 1068 MB, 0.6 s/replica |

### Pharmacy_5_timers_after

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 0.118 ± 0.051 | 0.0248 ± 0.0033 | 0.0495 ± 0.02 | 32 ± 0.28 | 7.44 ± 0.012 | 32 ± 0.32 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 1.02 ± 0.069 | 0.0314 ± 0.0032 | 0.444 ± 0.11 | 133 ± 0.18 | 7.44 ± 0.0037 | 132 ± 0.12 | 218 s, 1064 MB, 0.7 s/replica |

### Procure_to_Pay

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 6.41 ± 1.4 | 0.0327 ± 0.01 | 4.34 ± 0.66 | 52.7 ± 9.1 | 0.107 ± 0.016 | 40.3 ± 8.9 | 0 s, 0 MB, 0.3 s/replica |
| SIMOD con ritardi estranei | 422 ± 32 | 0.241 ± 0.0012 | 221 ± 18 | 202 ± 17 | 0.166 ± 0.011 | 16.9 ± 2.3 | 390 s, 1113 MB, 0.9 s/replica |

### Procure_to_Pay_1_timer

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 3.6 ± 0.55 | 0.0253 ± 0.0069 | 1.7 ± 0.38 | 43.5 ± 9.3 | 0.108 ± 0.018 | 40.3 ± 8.9 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 324 ± 38 | 0.249 ± 0.002 | 169 ± 21 | 151 ± 19 | 0.175 ± 0.014 | 15.5 ± 2.6 | 269 s, 1118 MB, 1.4 s/replica |

### Procure_to_Pay_3_timers

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 7.8 ± 1.3 | 0.0289 ± 0.0098 | 4.23 ± 0.47 | 58.5 ± 11 | 0.104 ± 0.01 | 40.3 ± 8.9 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 360 ± 32 | 0.22 ± 0.0017 | 184 ± 18 | 164 ± 17 | 0.179 ± 0.013 | 12.7 ± 3.6 | 309 s, 1103 MB, 1.3 s/replica |

### Procure_to_Pay_5_timers

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 3.23 ± 0.66 | 0.0238 ± 0.0051 | 2.35 ± 0.51 | 39 ± 11 | 0.0897 ± 0.01 | 40.3 ± 8.9 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 436 ± 28 | 0.226 ± 0.0019 | 216 ± 16 | 215 ± 14 | 0.154 ± 0.011 | 10.9 ± 4 | 311 s, 1108 MB, 1.4 s/replica |

### Procure_to_Pay_5_timers_after

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo (tempo, picco, replica più lenta) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| "B = A" (gemello ingenuo di SIM-36) | 3.37 ± 0.84 | 0.0324 ± 0.006 | 1.66 ± 0.47 | 41.9 ± 11 | 0.104 ± 0.013 | 40.3 ± 8.9 | 0 s, 0 MB, 0.0 s/replica |
| SIMOD con ritardi estranei | 464 ± 36 | 0.249 ± 0.0028 | 248 ± 21 | 229 ± 21 | 0.247 ± 0.017 | 18.8 ± 2.2 | 277 s, 1118 MB, 1.4 s/replica |
