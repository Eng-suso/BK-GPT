# B3.3: control flow sound

Generato da `tests/simulation/benchmark/b3_3/report.py`. Distanze di B2 (ore, NGD in [0, 1]), media ±
semiampiezza IC 95% su 10 repliche; (NV) = NOT VALIDATED. Più basso è meglio.

## Verdetti

| Scheda | Regola | Fase | Verdetto | NGD V / P / P | Motivi |
| --- | --- | --- | --- | --- | --- |
| Control flow sound (B3.3-1) | meta di PLAN.md | validation_complete | **INCOMPLETO** | 13 / 5 / 4 | mancano risultati su bpic2012; NGD perde su Loan_Application, Loan_Application_1_timer, Loan_Application_3_timers, Loan_Application_5_timers_after; guardia W1 perde su 3 log (BPIC_2017_W, Loan_Application_3_timers, Loan_Application_5_timers_after); guardia RED perde su 2 log (BPIC_2017_W, Loan_Application_5_timers_after); guardia AED perde su 3 log (AcademicCredentials, BPIC_2017_W, Loan_Application_5_timers_after); guardia CED perde su 6 log (Insurance_Claims, Insurance_Claims_1_timer, Insurance_Claims_3_timers, Insurance_Claims_5_timers_after, Procure_to_Pay, Procure_to_Pay_5_timers_after) |
| Control flow sound (B3.3-1) | §7 standard (informazione) | validation_complete | NO-GO | 13 / 5 / 4 | contro simod_extr: NGD perde su Loan_Application, Loan_Application_1_timer, Loan_Application_3_timers, Loan_Application_5_timers_after; contro simod_extr: guardia W1 perde su 3 log; contro simod_extr: guardia RED perde su 2 log; contro simod_extr: guardia AED perde su 3 log; contro simod_extr: guardia CED perde su 6 log |
| Ordini osservati come scelta (B3.3-2) | meta di PLAN.md | validation_complete | **INCOMPLETO** | 17 / 4 / 1 | mancano risultati su bpic2012; NGD perde su Loan_Application_1_timer; guardia W1 perde su 2 log (BPIC_2012_W, BPIC_2017_W); guardia RED perde su 2 log (BPIC_2017_W, Insurance_Claims_5_timers); guardia AED perde su 2 log (BPIC_2017_W, Insurance_Claims_5_timers); guardia CED perde su 7 log (BPIC_2012_W, BPIC_2017_W, Insurance_Claims, Insurance_Claims_1_timer, Insurance_Claims_3_timers, Insurance_Claims_5_timers, Insurance_Claims_5_timers_after) |
| Ordini osservati come scelta (B3.3-2) | §7 standard (informazione) | validation_complete | NO-GO | 17 / 4 / 1 | contro simod_extr: NGD perde su Loan_Application_1_timer; contro simod_extr: guardia W1 perde su 2 log; contro simod_extr: guardia RED perde su 2 log; contro simod_extr: guardia AED perde su 2 log; contro simod_extr: guardia CED perde su 7 log |
| Memoria 2 e cambio di regime (B3.3-3) | meta di PLAN.md | validation_complete | **INCOMPLETO** | 16 / 6 / 0 | mancano risultati su bpic2012; guardia AED perde su 3 log (AcademicCredentials, BPIC_2017_W, Insurance_Claims_5_timers); guardia CED perde su 2 log (BPIC_2012_W, Insurance_Claims_5_timers) |
| Memoria 2 e cambio di regime (B3.3-3) | §7 standard (informazione) | validation_complete | NO-GO | 16 / 6 / 0 | contro simod_extr: guardia AED perde su 3 log; contro simod_extr: guardia CED perde su 6 log |

## Metriche, fase validation_complete

### AcademicCredentials

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo | VAL-01 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| simod_extr | 65.7 ± 10 (NV) | 0.302 ± 0.012 (NV) | 35.2 ± 8.1 (NV) | 47.6 ± 6.8 | 5.2 ± 0.19 | 27.5 ± 4.5 | 242 s, 1135 MB, 0.1 s/replica | supera |
| b33_flow | 178 ± 77 (NV) | 0.429 ± 0.021 (NV) | 78.6 ± 17 (NV) | 81.4 ± 17 | 5.29 ± 0.26 | 19.3 ± 4.3 | 68 s, 1052 MB, 0.1 s/replica | supera |
| b33_seq | 61.3 ± 11 (NV) | 0.383 ± 0.026 (NV) | 34.2 ± 5.9 (NV) | 51.1 ± 8.1 | 5.27 ± 0.23 | 35.5 ± 11 | 242 s, 1135 MB, 0.1 s/replica | supera |
| b33_m2 | 110 ± 20 (NV) | 0.316 ± 0.021 (NV) | 46.2 ± 8.3 (NV) | 73.6 ± 19 | 5.18 ± 0.21 | 37.1 ± 11 | 242 s, 1135 MB, 0.1 s/replica | supera |

### BPIC_2012_W

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo | VAL-01 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| simod_extr | 53.2 ± 5.7 | 0.492 ± 0.011 | 63.8 ± 3 | 59.6 ± 3.8 | 4.95 ± 0.041 | 5.74 ± 0.9 | 755 s, 1246 MB, 0.9 s/replica | supera |
| b33_flow | 65.9 ± 12 | 0.152 ± 0.02 | 54 ± 6.3 | 58 ± 7.5 | 5.01 ± 0.037 | 6.75 ± 1.3 | 273 s, 1141 MB, 1.0 s/replica | supera |
| b33_seq | 70.6 ± 9.1 | 0.154 ± 0.016 | 67.1 ± 11 | 71.1 ± 13 | 5.07 ± 0.045 | 6.69 ± 1.3 | 753 s, 1246 MB, 0.7 s/replica | supera |
| b33_m2 | 69.2 ± 14 | 0.148 ± 0.025 | 56.5 ± 14 | 60.4 ± 16 | 5.07 ± 0.07 | 6.66 ± 1.3 | 754 s, 1246 MB, 0.9 s/replica | supera |

### BPIC_2017_W

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo | VAL-01 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| simod_extr | 31.7 ± 3.8 | 0.346 ± 0.0041 | 20 ± 2.5 | 26.2 ± 3.2 | 1.9 ± 0.019 | 25.8 ± 2.8 | 2547 s, 6694 MB, 2.1 s/replica | supera |
| b33_flow | 88.6 ± 4.3 | 0.206 ± 0.0039 | 56.1 ± 7.2 | 66.2 ± 6 | 1.83 ± 0.023 | 29.5 ± 2.8 | 918 s, 1288 MB, 2.7 s/replica | supera |
| b33_seq | 61.6 ± 5.5 | 0.208 ± 0.0037 | 60.3 ± 7.8 | 50.4 ± 6.7 | 1.94 ± 0.027 | 25.8 ± 2.5 | 2547 s, 6694 MB, 2.1 s/replica | supera |
| b33_m2 | 31 ± 1.5 | 0.055 ± 0.0058 | 22.3 ± 2.6 | 33.2 ± 3.6 | 1.92 ± 0.022 | 25.5 ± 2.5 | 2554 s, 6694 MB, 3.0 s/replica | supera |

### bpic2013_incidents

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo | VAL-01 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| simod_extr | 3.8e+03 ± 3.3e+02 (NV) | 0.693 ± 0.01 (NV) | 3.45e+03 ± 7.6e+02 (NV) | 4.6e+03 ± 7.7e+02 (NV) | 8.3 ± 0.1 (NV) | 1.16e+03 ± 1.3e+02 (NV) | 240 s, 1057 MB, 0.2 s/replica | supera |
| b33_flow | 3.22e+03 ± 2.3e+02 (NV) | 0.378 ± 0.021 (NV) | 2.73e+03 ± 4.7e+02 (NV) | 3.68e+03 ± 5.9e+02 (NV) | 8.35 ± 0.082 (NV) | 968 ± 1.5e+02 (NV) | 82 s, 984 MB, 0.2 s/replica | supera |
| b33_seq | 3.36e+03 ± 5.3e+02 (NV) | 0.383 ± 0.028 (NV) | 2.83e+03 ± 6.9e+02 (NV) | 3.86e+03 ± 7e+02 (NV) | 8.16 ± 0.087 (NV) | 1.08e+03 ± 1.4e+02 (NV) | 240 s, 1057 MB, 0.1 s/replica | supera |
| b33_m2 | 3.44e+03 ± 7.3e+02 (NV) | 0.356 ± 0.036 (NV) | 2.49e+03 ± 9.6e+02 (NV) | 3.59e+03 ± 1e+03 (NV) | 8.17 ± 0.077 (NV) | 1.08e+03 ± 1.4e+02 (NV) | 240 s, 1057 MB, 0.2 s/replica | supera |

### Insurance_Claims

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo | VAL-01 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| simod_extr | 0 ± 0 | 0.162 ± 0 | 0 ± 0 | 163 ± 1.1 | 0.281 ± 0.0013 | 163 ± 1.1 | 169 s, 1041 MB, 0.2 s/replica | supera |
| b33_flow | 0 ± 0 | 0.0409 ± 0.015 | 0 ± 0 | 162 ± 1.3 | 0.289 ± 0.0024 | 163 ± 1.1 | 63 s, 1034 MB, 0.1 s/replica | supera |
| b33_seq | 0 ± 0 | 0.041 ± 0.016 | 0 ± 0 | 162 ± 1.2 | 0.286 ± 0.0021 | 163 ± 1.1 | 169 s, 1041 MB, 0.1 s/replica | supera |
| b33_m2 | 0 ± 0 | 0.041 ± 0.016 | 0 ± 0 | 162 ± 1.2 | 0.286 ± 0.0021 | 163 ± 1.1 | 169 s, 1041 MB, 0.1 s/replica | supera |

### Insurance_Claims_1_timer

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo | VAL-01 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| simod_extr | 1.14 ± 0.86 | 0.127 ± 0 | 0.206 ± 0.18 | 148 ± 3.1 | 0.25 ± 0.0045 | 148 ± 3 | 191 s, 1041 MB, 0.1 s/replica | supera |
| b33_flow | 0 ± 0 | 0.0746 ± 0.016 | 0 ± 0 | 149 ± 3.1 | 0.278 ± 0.0049 | 148 ± 3 | 77 s, 1033 MB, 0.1 s/replica | supera |
| b33_seq | 0.756 ± 0.81 | 0.0651 ± 0.015 | 0.154 ± 0.16 | 149 ± 3.2 | 0.262 ± 0.0045 | 148 ± 3 | 191 s, 1041 MB, 0.1 s/replica | supera |
| b33_m2 | 0.756 ± 0.81 | 0.0651 ± 0.015 | 0.154 ± 0.16 | 149 ± 3.2 | 0.262 ± 0.0045 | 148 ± 3 | 191 s, 1041 MB, 0.1 s/replica | supera |

### Insurance_Claims_3_timers

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo | VAL-01 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| simod_extr | 0.17 ± 0 | 0.177 ± 0 | 0.0472 ± 0 | 161 ± 1 | 0.282 ± 0.0014 | 161 ± 1 | 195 s, 1040 MB, 0.1 s/replica | supera |
| b33_flow | 0.17 ± 0 | 0.0285 ± 0.0097 | 0.0472 ± 0 | 161 ± 1.3 | 0.307 ± 0.0019 | 161 ± 1 | 92 s, 1041 MB, 0.1 s/replica | supera |
| b33_seq | 0.17 ± 0 | 0.0271 ± 0.012 | 0.0472 ± 0 | 160 ± 1 | 0.291 ± 0.0017 | 161 ± 1 | 195 s, 1040 MB, 0.1 s/replica | supera |
| b33_m2 | 0.17 ± 0 | 0.0271 ± 0.012 | 0.0472 ± 0 | 160 ± 1 | 0.291 ± 0.0017 | 161 ± 1 | 195 s, 1040 MB, 0.1 s/replica | supera |

### Insurance_Claims_5_timers

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo | VAL-01 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| simod_extr | 69.3 ± 0.04 | 0.185 ± 0 | 28.5 ± 0.66 | 28.6 ± 0.67 | 0.0719 ± 0.0015 | 0 ± 0 | 199 s, 1039 MB, 0.1 s/replica | supera |
| b33_flow | 26.5 ± 2.7 | 0.0435 ± 0.015 | 10.3 ± 1.2 | 10.5 ± 1.2 | 0.0689 ± 0.002 | 0 ± 0 | 81 s, 1034 MB, 0.1 s/replica | supera |
| b33_seq | 68.8 ± 0.49 | 0.0445 ± 0.013 | 31.3 ± 1.6 | 31.4 ± 1.6 | 0.0924 ± 0.0051 | 0 ± 0 | 199 s, 1039 MB, 0.1 s/replica | supera |
| b33_m2 | 68.8 ± 0.49 | 0.0445 ± 0.013 | 31.3 ± 1.6 | 31.4 ± 1.6 | 0.0924 ± 0.0051 | 0 ± 0 | 199 s, 1039 MB, 0.1 s/replica | supera |

### Insurance_Claims_5_timers_after

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo | VAL-01 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| simod_extr | 0.58 ± 0 | 0.213 ± 2.1e-17 | 0.113 ± 0 | 166 ± 0.0042 | 0.312 ± 0.00061 | 166 ± 0 | 171 s, 1038 MB, 0.1 s/replica | supera |
| b33_flow | 0.58 ± 0 | 0.0508 ± 0.0079 | 0.113 ± 0 | 166 ± 0.017 | 0.32 ± 0.0024 | 166 ± 0 | 75 s, 1037 MB, 0.1 s/replica | supera |
| b33_seq | 0.58 ± 0 | 0.0471 ± 0.015 | 0.113 ± 0 | 166 ± 0.013 | 0.318 ± 0.0019 | 166 ± 0 | 171 s, 1038 MB, 0.1 s/replica | supera |
| b33_m2 | 0.58 ± 0 | 0.0471 ± 0.015 | 0.113 ± 0 | 166 ± 0.013 | 0.318 ± 0.0019 | 166 ± 0 | 171 s, 1038 MB, 0.1 s/replica | supera |

### Loan_Application

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo | VAL-01 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| simod_extr | 32.2 ± 3.1 | 0.163 ± 0.0094 | 20.8 ± 2.8 | 15.1 ± 3.2 | 0.631 ± 0.047 | 4.83 ± 1.8 | 217 s, 1070 MB, 0.2 s/replica | supera |
| b33_flow | 32.7 ± 0.98 | 0.235 ± 0.019 | 21.8 ± 2 | 17.7 ± 2.7 | 0.629 ± 0.051 | 5.19 ± 1.7 | 109 s, 1072 MB, 0.3 s/replica | supera |
| b33_seq | 30.8 ± 1.8 | 0.105 ± 0.013 | 21.1 ± 2.3 | 16.1 ± 3 | 0.615 ± 0.045 | 5.08 ± 1.7 | 217 s, 1070 MB, 0.2 s/replica | supera |
| b33_m2 | 32.3 ± 2.7 | 0.0726 ± 0.016 | 20.7 ± 1.5 | 15.6 ± 3.4 | 0.613 ± 0.038 | 5.05 ± 1.7 | 217 s, 1070 MB, 0.2 s/replica | supera |

### Loan_Application_1_timer

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo | VAL-01 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| simod_extr | 20.7 ± 2.5 | 0.116 ± 0.025 | 12.8 ± 2.8 | 9.61 ± 3.3 | 0.442 ± 0.073 | 3.96 ± 1.6 | 1024 s, 1944 MB, 0.2 s/replica | supera |
| b33_flow | 17.9 ± 3.3 | 0.346 ± 0.019 | 14.4 ± 3.3 | 11.8 ± 2.5 | 0.443 ± 0.083 | 4.06 ± 1.6 | 107 s, 1079 MB, 0.3 s/replica | supera |
| b33_seq | 19.5 ± 2.6 | 0.217 ± 0.015 | 12.6 ± 2.7 | 9.48 ± 3.5 | 0.451 ± 0.081 | 3.93 ± 1.7 | 1024 s, 1944 MB, 0.2 s/replica | supera |
| b33_m2 | 21 ± 4.5 | 0.0937 ± 0.022 | 14.5 ± 3.8 | 11.1 ± 2.7 | 0.443 ± 0.056 | 4.06 ± 1.6 | 1024 s, 1944 MB, 0.2 s/replica | supera |

### Loan_Application_3_timers

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo | VAL-01 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| simod_extr | 30.7 ± 4 | 0.165 ± 0.02 | 20.1 ± 2.4 | 18.8 ± 3.7 | 0.664 ± 0.047 | 3.15 ± 1.3 | 205 s, 1072 MB, 0.2 s/replica | supera |
| b33_flow | 42.9 ± 3.6 | 0.239 ± 0.015 | 25 ± 3.9 | 22 ± 5.3 | 0.701 ± 0.08 | 4.42 ± 1.8 | 104 s, 1068 MB, 0.3 s/replica | supera |
| b33_seq | 31.9 ± 2.9 | 0.122 ± 0.015 | 21.4 ± 3.5 | 20.6 ± 4.6 | 0.671 ± 0.055 | 3.06 ± 1.1 | 206 s, 1072 MB, 0.3 s/replica | supera |
| b33_m2 | 32.9 ± 2.5 | 0.0668 ± 0.0097 | 21.4 ± 2.8 | 20.6 ± 4.5 | 0.679 ± 0.048 | 2.98 ± 1.2 | 206 s, 1072 MB, 0.2 s/replica | supera |

### Loan_Application_5_timers

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo | VAL-01 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| simod_extr | 18.6 ± 2.7 | 0.228 ± 0.013 | 19 ± 1.7 | 18.5 ± 2.1 | 3.28 ± 0.84 | 3.11 ± 1.5 | 208 s, 1079 MB, 0.2 s/replica | supera |
| b33_flow | 21.1 ± 3.7 | 0.224 ± 0.019 | 18.7 ± 3.2 | 17.5 ± 3 | 2.31 ± 1.1 | 3.1 ± 1.4 | 115 s, 1074 MB, 0.3 s/replica | supera |
| b33_seq | 17.8 ± 3.1 | 0.0982 ± 0.014 | 14.3 ± 2.4 | 13.2 ± 4.1 | 3.2 ± 0.8 | 3.25 ± 1.4 | 209 s, 1079 MB, 0.2 s/replica | supera |
| b33_m2 | 19 ± 3.2 | 0.0806 ± 0.012 | 17.8 ± 1.8 | 17.2 ± 1.7 | 3.24 ± 0.84 | 3.19 ± 1.4 | 209 s, 1079 MB, 0.2 s/replica | supera |

### Loan_Application_5_timers_after

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo | VAL-01 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| simod_extr | 23.1 ± 4.2 | 0.16 ± 0.0068 | 13.9 ± 3.7 | 10 ± 2.6 | 0.735 ± 0.046 | 8.25 ± 1.7 | 210 s, 1071 MB, 0.2 s/replica | supera |
| b33_flow | 45.3 ± 2.6 | 0.267 ± 0.018 | 29.6 ± 3.3 | 28.2 ± 4.7 | 0.633 ± 0.043 | 4.56 ± 1.9 | 122 s, 1070 MB, 0.4 s/replica | supera |
| b33_seq | 25.9 ± 3.2 | 0.109 ± 0.016 | 14.5 ± 2.3 | 9.59 ± 2.3 | 0.709 ± 0.052 | 8.21 ± 1.8 | 210 s, 1071 MB, 0.2 s/replica | supera |
| b33_m2 | 24 ± 4.7 | 0.0934 ± 0.014 | 11.9 ± 2.9 | 7.47 ± 1.5 | 0.712 ± 0.041 | 8.41 ± 1.6 | 210 s, 1071 MB, 0.2 s/replica | supera |

### Pharmacy

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo | VAL-01 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| simod_extr | 10.2 ± 2.6 | 0.0353 ± 0.0041 | 5.13 ± 0.77 | 118 ± 0.6 | 3.51 ± 3.3e-16 | 113 ± 0.43 | 137 s, 1035 MB, 0.2 s/replica | supera |
| b33_flow | 9.8 ± 2.2 | 0.0362 ± 0.007 | 4.43 ± 0.9 | 118 ± 0.81 | 3.51 ± 3.3e-16 | 113 ± 0.43 | 42 s, 1031 MB, 0.2 s/replica | supera |
| b33_seq | 9.51 ± 1.4 | 0.0331 ± 0.0078 | 4.83 ± 0.9 | 118 ± 1.1 | 3.51 ± 3.3e-16 | 113 ± 0.43 | 137 s, 1035 MB, 0.1 s/replica | supera |
| b33_m2 | 10.2 ± 1.3 | 0.0331 ± 0.0065 | 5.09 ± 0.87 | 118 ± 1.1 | 3.51 ± 3.3e-16 | 113 ± 0.43 | 137 s, 1035 MB, 0.1 s/replica | supera |

### Pharmacy_1_timer

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo | VAL-01 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| simod_extr | 10.9 ± 1.7 | 0.0519 ± 0.0079 | 5.26 ± 0.89 | 109 ± 0.87 | 3.48 ± 0 | 104 ± 0.44 | 152 s, 1034 MB, 0.1 s/replica | supera |
| b33_flow | 9.13 ± 1.2 | 0.0433 ± 0.0054 | 3.81 ± 0.68 | 108 ± 0.7 | 3.48 ± 0 | 104 ± 0 | 72 s, 1010 MB, 0.2 s/replica | supera |
| b33_seq | 9.56 ± 1.1 | 0.0357 ± 0.0079 | 4.54 ± 0.7 | 109 ± 0.58 | 3.48 ± 0 | 104 ± 0.44 | 152 s, 1034 MB, 0.1 s/replica | supera |
| b33_m2 | 9.42 ± 1.4 | 0.0408 ± 0.0056 | 4.26 ± 0.97 | 108 ± 0.58 | 3.48 ± 0 | 104 ± 0.44 | 152 s, 1034 MB, 0.1 s/replica | supera |

### Pharmacy_3_timers

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo | VAL-01 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| simod_extr | 10.9 ± 1.9 | 0.0416 ± 0.0056 | 4.51 ± 1 | 110 ± 0.84 | 3.5 ± 0 | 106 ± 1.1e-14 | 171 s, 1034 MB, 0.2 s/replica | supera |
| b33_flow | 9.89 ± 2.2 | 0.0381 ± 0.0053 | 3.95 ± 0.79 | 110 ± 0.69 | 3.5 ± 0 | 106 ± 1.1e-14 | 68 s, 1031 MB, 0.1 s/replica | supera |
| b33_seq | 10.7 ± 2.7 | 0.0373 ± 0.0053 | 4.1 ± 0.92 | 110 ± 1.1 | 3.5 ± 0 | 106 ± 1.1e-14 | 171 s, 1034 MB, 0.1 s/replica | supera |
| b33_m2 | 9.46 ± 1.2 | 0.0419 ± 0.0054 | 3.76 ± 0.73 | 110 ± 0.76 | 3.5 ± 0 | 106 ± 1.1e-14 | 171 s, 1034 MB, 0.1 s/replica | supera |

### Pharmacy_5_timers

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo | VAL-01 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| simod_extr | 9.85 ± 1.6 | 0.0383 ± 0.003 | 4.46 ± 0.57 | 108 ± 0.57 | 3.5 ± 0 | 104 ± 0.54 | 168 s, 1034 MB, 0.1 s/replica | supera |
| b33_flow | 8.55 ± 1 | 0.0246 ± 0.0058 | 3.79 ± 0.78 | 108 ± 0.54 | 3.5 ± 0 | 104 ± 0.54 | 70 s, 1032 MB, 0.1 s/replica | supera |
| b33_seq | 10.1 ± 1.1 | 0.0305 ± 0.0056 | 4.93 ± 0.8 | 109 ± 0.57 | 3.5 ± 0 | 104 ± 0.54 | 168 s, 1034 MB, 0.1 s/replica | supera |
| b33_m2 | 10.4 ± 1.5 | 0.0305 ± 0.0073 | 5.07 ± 0.54 | 109 ± 0.51 | 3.5 ± 0 | 104 ± 0.54 | 168 s, 1034 MB, 0.1 s/replica | supera |

### Pharmacy_5_timers_after

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo | VAL-01 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| simod_extr | 9.9 ± 1.2 | 0.0449 ± 0.0086 | 4.44 ± 0.83 | 113 ± 0.69 | 3.51 ± 0 | 109 ± 0.0023 | 170 s, 1033 MB, 0.1 s/replica | supera |
| b33_flow | 8.75 ± 1 | 0.0346 ± 0.0042 | 3.8 ± 0.36 | 112 ± 0.4 | 3.51 ± 0 | 109 ± 0 | 74 s, 1024 MB, 0.2 s/replica | supera |
| b33_seq | 9.04 ± 0.69 | 0.0403 ± 0.0054 | 3.82 ± 0.66 | 113 ± 0.69 | 3.51 ± 0 | 109 ± 0 | 170 s, 1033 MB, 0.2 s/replica | supera |
| b33_m2 | 9.61 ± 2 | 0.0427 ± 0.0057 | 4.15 ± 1.2 | 113 ± 1 | 3.51 ± 0 | 109 ± 0 | 170 s, 1033 MB, 0.1 s/replica | supera |

### Procure_to_Pay

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo | VAL-01 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| simod_extr | 95.8 ± 13 | 0.253 ± 0.0042 | 30.9 ± 5.1 | 34.3 ± 4.6 | 0.224 ± 0.031 | 1.35 ± 0.65 | 245 s, 1078 MB, 0.2 s/replica | supera |
| b33_flow | 18.3 ± 3.5 | 0.077 ± 0.018 | 8.44 ± 2.5 | 10.7 ± 4 | 0.318 ± 0.036 | 2.24 ± 0.95 | 90 s, 1074 MB, 0.3 s/replica | supera |
| b33_seq | 16 ± 4.6 | 0.0871 ± 0.019 | 5.47 ± 1 | 6.53 ± 1.5 | 0.227 ± 0.027 | 1.75 ± 0.7 | 244 s, 1078 MB, 0.2 s/replica | supera |
| b33_m2 | 12.5 ± 3.7 | 0.0799 ± 0.012 | 5.23 ± 0.59 | 5.5 ± 1.5 | 0.247 ± 0.02 | 1.81 ± 0.71 | 244 s, 1078 MB, 0.2 s/replica | supera |

### Procure_to_Pay_1_timer

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo | VAL-01 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| simod_extr | 82.4 ± 9.5 | 0.219 ± 0.0057 | 33.6 ± 6.3 | 38.9 ± 5.9 | 0.33 ± 0.04 | 0.904 ± 0.58 | 217 s, 1087 MB, 0.3 s/replica | supera |
| b33_flow | 13.4 ± 3.3 | 0.083 ± 0.027 | 5.68 ± 0.8 | 8.16 ± 1.3 | 0.309 ± 0.045 | 1.47 ± 0.7 | 85 s, 1081 MB, 0.2 s/replica | supera |
| b33_seq | 12.5 ± 1.8 | 0.0812 ± 0.024 | 4.78 ± 1.4 | 7.48 ± 1.8 | 0.303 ± 0.036 | 1.11 ± 0.78 | 217 s, 1087 MB, 0.2 s/replica | supera |
| b33_m2 | 10.5 ± 2 | 0.0617 ± 0.018 | 4.77 ± 0.83 | 7.69 ± 2.8 | 0.283 ± 0.032 | 1.15 ± 0.87 | 217 s, 1087 MB, 0.2 s/replica | supera |

### Procure_to_Pay_3_timers

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo | VAL-01 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| simod_extr | 94.3 ± 11 | 0.243 ± 0.0035 | 34.3 ± 5.4 | 30.3 ± 5.3 | 0.21 ± 0.035 | 1.37 ± 0.8 | 228 s, 1076 MB, 0.2 s/replica | supera |
| b33_flow | 11.5 ± 1.3 | 0.0495 ± 0.013 | 5.72 ± 0.49 | 6.75 ± 1.8 | 0.218 ± 0.032 | 1.6 ± 0.81 | 96 s, 1070 MB, 0.2 s/replica | supera |
| b33_seq | 12.2 ± 0.9 | 0.056 ± 0.013 | 6.13 ± 0.47 | 5.79 ± 1.6 | 0.187 ± 0.032 | 1.72 ± 0.87 | 228 s, 1076 MB, 0.2 s/replica | supera |
| b33_m2 | 13.2 ± 2.2 | 0.0515 ± 0.012 | 6.55 ± 1.1 | 6.85 ± 2 | 0.207 ± 0.029 | 1.69 ± 0.81 | 228 s, 1076 MB, 0.2 s/replica | supera |

### Procure_to_Pay_5_timers

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo | VAL-01 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| simod_extr | 102 ± 12 | 0.245 ± 0.0044 | 29.9 ± 6.2 | 30.1 ± 5.8 | 0.231 ± 0.019 | 1.84 ± 1.1 | 298 s, 1076 MB, 0.3 s/replica | supera |
| b33_flow | 10.1 ± 1.5 | 0.0723 ± 0.017 | 4.58 ± 1 | 6.41 ± 1.6 | 0.227 ± 0.033 | 2.72 ± 2.1 | 109 s, 1075 MB, 0.3 s/replica | supera |
| b33_seq | 17.8 ± 5.7 | 0.0802 ± 0.02 | 5.26 ± 2.1 | 7.4 ± 1.4 | 0.239 ± 0.037 | 2.87 ± 1.1 | 297 s, 1076 MB, 0.2 s/replica | supera |
| b33_m2 | 17.3 ± 3.8 | 0.0756 ± 0.015 | 5.43 ± 1.4 | 6.72 ± 1.1 | 0.216 ± 0.022 | 2.84 ± 1.1 | 298 s, 1076 MB, 0.2 s/replica | supera |

### Procure_to_Pay_5_timers_after

| Configurazione | W1 | NGD | RED | AED | CED | CAR | Costo | VAL-01 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| simod_extr | 90 ± 8.1 | 0.277 ± 0.0033 | 34.2 ± 5.5 | 38.8 ± 5.2 | 0.214 ± 0.031 | 1.57 ± 0.68 | 265 s, 1076 MB, 0.2 s/replica | supera |
| b33_flow | 21 ± 2.5 | 0.0627 ± 0.015 | 11.8 ± 1.9 | 12.6 ± 3 | 0.315 ± 0.031 | 1.69 ± 0.87 | 91 s, 1070 MB, 0.2 s/replica | supera |
| b33_seq | 10.8 ± 2.2 | 0.0611 ± 0.0094 | 6.25 ± 0.9 | 4.91 ± 1.5 | 0.208 ± 0.019 | 1.74 ± 0.87 | 265 s, 1076 MB, 0.2 s/replica | supera |
| b33_m2 | 11.4 ± 2.5 | 0.0646 ± 0.012 | 6.23 ± 1.5 | 5.66 ± 1.1 | 0.178 ± 0.025 | 1.72 ± 0.79 | 265 s, 1076 MB, 0.1 s/replica | supera |
