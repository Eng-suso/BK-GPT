# Object-Centric: numeri di partenza

Misure di OC-M0, 2026-12-24, sul codice di `main` dopo la PR #302 (`aca73d69`). I file stanno in `bench-oc/` e `bench-pdc/`.

## 1. Dataset

| Dataset | Natura | Licenza | Uso |
| --- | --- | --- | --- |
| BPI 2019 | reale, acquisti | CC BY 4.0 | sviluppo |
| BPI 2017 | reale, prestiti | 4TU, non ridistribuibile: nel repository solo conteggi | sviluppo |
| BPI 2017 e 2019 in OCEL 2.0 | gli stessi due log **convertiti** da altri | CC BY 4.0 | sviluppo; nessun legame fra oggetti e nessun attributo che cambia, quindi non provano OC-M3 |
| Order Management, Procure-to-Pay | **sintetici** | CC BY 4.0 | sviluppo; verità sui legami |
| BPI 2027 Camunda Modeler | reale, sviluppo software | CC BY 4.0 | sviluppo |
| BPI 2027 Kubernetes | reale | CC BY 4.0 | **holdout**: non scaricato, si apre in OC-M12 a configurazione congelata |
| Process Discovery Contest 2016-2022 e 2025 | sintetici | nel catalogo | sviluppo; 2023 e 2024 restano holdout |

MD5 di tutti i file verificati allo scarico. Gli estratti (`bpic2019-demo`) non valgono come dataset intero: servono alla prova veloce in CI.

## 2. Risposte congelate dei motori

`scripts/case_baseline.py` fa rispondere i dieci motori con le stesse scelte e ne salva l'impronta e i valori. Due esecuzioni con un ordinamento
interno diverso danno le stesse impronte (provato su BPI 2019 intero, tutti e dieci i motori).

| Log | Righe lette | Eventi tenuti | Casi | Casi che seguono il disegno | Fitness | Precision | Tempo | Memoria |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| BPI 2019 demo | 19.476 | 19.466 | 3.427 | 2.879 | 0,991 | 0,999 | 3 s | 0,2 GB |
| BPI 2017 | 1.202.267 | 475.306 | 31.509 | 15.611 | 0,976 | 0,835 | 142 s | 5,6 GB |
| BPI 2019 | 1.595.923 | 1.595.923 | 251.734 | 170.672 | 0,972 | 1,000 | 319 s | 7,6 GB |

Disegno al livello «Equilibrato». Tempo e memoria su 4 processori con altre misure in corso: sono un ordine di grandezza. Il confronto del 10% di
OC-M1 va fatto a macchina libera, prima e dopo.

- **BPI 2017 perde metà delle righe.** 598.734 hanno uno stato che DeliR non conosce (sospensione, ripresa, assegnazione) e 86.365 sono inizi senza
  fine. DeliR lo dichiara. Risolto in OC-M2 (§ 6).
- **BPI 2019, regole pubblicate:** 16 su 16 uguali al calcolo indipendente, tenendo le righe uguali.
- Popolazioni di BPI 2019: 183.646 conclusi, 8.593 annullati, 59.495 aperti. `CORE-ROADMAP.md` dice 183.385, 8.592 e 59.486 perché lì si escludono i
  casi fuori periodo.
- **Che cosa ha cambiato la PR #302:** solo il disegno e i gruppi; gli altri otto motori danno le stesse impronte sui tre log. Il disegno segue meno
  casi per intero ed è più preciso: su BPI 2017 da 29.363 a 15.611 casi, con la precision da 0,472 a 0,835. È la scelta del livello «Equilibrato».
- Dal 2026-12-25 i log interi passano dalla strada di un caricamento (compressi, letti a scorrimento) e la memoria scende: BPI 2019 da 7,6 a 1,6 GB,
  BPI 2017 da 5,6 a 1,2 GB. Le risposte sono le stesse; cambiano solo il conto delle persone (627, «NONE» non è una persona) e i campi nuovi della
  conformità, che dicono quanti eventi il disegno non mostra. Sulla demo restano anche le 10 righe uguali, che non si tolgono più da sole.

Rifarlo (serve `eval "$(scripts/vpt_stack.sh env)"`):

```bash
uv run python -m scripts.case_baseline check docs/vpt/bench-oc/bpic2019.json
```

## 3. Che cosa si perde con un caso solo

Conteggi diretti sui file, senza motori di DeliR (`scripts/ocel_reference.py`). Su Order Management, Procure-to-Pay e Camunda Modeler eventi, oggetti,
legami evento-oggetto e legami fra oggetti coincidono con PM4Py 2.7.23.18.

| Log | Eventi | Oggetti | Legami evento-oggetto | Legami fra oggetti |
| --- | --- | --- | --- | --- |
| Order Management | 21.008 | 10.840 | 147.463 | 28.391 |
| Procure-to-Pay | 14.671 | 9.054 | 35.927 | 16.757 |
| Camunda Modeler | 134.883 | 18.611 | 297.742 | 41.494 |
| BPI 2017 convertito | 1.202.267 | 106.162 | 2.404.534 | 0 |
| BPI 2019 convertito | 1.595.923 | 330.685 | 5.984.602 | 0 |

| Log, visto per | Eventi che spariscono | Righe in più | Casi che mescolano storie separate |
| --- | --- | --- | --- |
| Order Management, ordini | 14.442 (69%) | 0 | — |
| Order Management, articoli | 0 | 39.927 (+190%) | — |
| Order Management, clienti | 17.008 (81%) | 0 | 15 su 15, per ordini diversi |
| Procure-to-Pay, ordini d'acquisto | 6.267 (43%) | 826 | 1.253 su 1.598, per consegne diverse |
| Procure-to-Pay, consegne | 5.581 (38%) | 1.271 | 1.241 su 1.941, per ordini diversi |
| Camunda, richieste di modifica | 70.525 (52%) | 471 | 926 su 2.785, per commit diversi |
| Camunda, segnalazioni | 61.024 (45%) | 2.072 | 355 su 3.556, per richieste di modifica diverse |
| BPI 2019, ordini d'acquisto | 0 | 0 | 28.249 su 76.349, per righe d'ordine diverse |
| BPI 2017, offerte | 1.008.418 (84%) | 0 | — |

Nessun tipo di oggetto va bene per tutto: chi non perde eventi li conta più volte o mescola storie. Molti legami che servono (ordine e pacco)
stanno solo fra oggetti e non sull'evento: la proiezione deve dire che cosa ha lasciato fuori.

Camunda ha 3.447 oggetti che nessun evento tocca, quasi tutti file: contano nel modello, non in una vista per eventi. Il file principale ha i legami
fra oggetti senza data; le date stanno in una tabella a parte.

## 4. Disegno: Process Discovery Contest

Dal prodotto (API, database, disegno, conformità), livello «Dettagliato», `scripts/benchmark_pdc.py`.

| Edizione | Log | Positivi % | Negativi % | F | Tempo mediano per log |
| --- | --- | --- | --- | --- | --- |
| 2016 | 10 su 10 | 90,0 | 100,0 | 94,1 | 7,2 s |
| 2017 | 10 su 10 | 97,0 | 81,0 | 86,0 | 7,9 s |
| 2019 | 10 su 10 | 94,4 | 95,1 | 94,6 | 11,5 s |
| 2020 | 9 su 192 | 96,9 | 94,2 | 95,2 | 14,4 s |
| 2021 | 11 su 480 | 94,3 | 99,1 | 96,5 | 9,6 s |
| 2022 | 11 su 480 | 92,9 | 93,6 | 93,2 | 12,4 s |
| 2025 | 10 su 288 | 90,0 | 89,3 | 89,6 | 17,8 s |

Le edizioni non si confrontano fra loro. Un campione prende un log ogni N nell'ordine del concorso: dà un ordine di grandezza, non il punteggio
dell'edizione. Per confrontare una modifica si
rifanno gli stessi log e si usa `compare`.

## 5. OC-M1: stesse risposte, tempo e memoria

`case_baseline.py check` prima (`cce836f6`) e dopo (`a70de518`), uno alla volta sulla stessa macchina, 2026-12-24.

| Log | Risposte | Prima | Dopo | Differenza | Memoria prima e dopo |
| --- | --- | --- | --- | --- | --- |
| BPI 2019 | 10 motori su 10 identici | 343 s | 363 s | +6% | 7.643 MB, 7.643 MB |
| BPI 2017 | 10 motori su 10 identici | 159 s | 154 s | −4% | 5.645 MB, 5.645 MB |
| BPI 2019 demo | identiche, in CI | | | | |

- Una misura sola per versione. Lo stesso codice di prima ha dato anche 275 e 291 s su BPI 2019: la macchina oscilla più della differenza.
- L'unico passo che OC-M1 cambia davvero è la lettura con le colonne: 22,6 e 23,7 s su BPI 2019, 14,2 e 10,2 s su BPI 2017.
- Una prima versione superava il limite del 10%: due oggetti per riga facevano lavorare di continuo il raccoglitore di memoria. Ora sta fermo
  mentre nascono gli eventi.

## 6. OC-M2: formati, tabelle collegate, ciclo di vita

**In entrata.** Letti dal lettore del prodotto e confrontati con `ocel-reference.json`, calcolato a parte: conteggi uguali su tutti.

| Log | Eventi | Oggetti | Legami evento-oggetto | Lettura | Memoria |
| --- | --- | --- | --- | --- | --- |
| Order Management | 21.008 | 10.840 | 147.463 | non misurata | |
| Procure to Pay | 14.671 | 9.054 | 35.927 | non misurata | |
| BPI 2017 | 1.202.267 | 106.162 | 2.404.534 | 59,9 s | 2,7 GB |
| BPI 2019 | 1.595.923 | 330.685 | 5.984.602 | 87,3 s | 3,8 GB |

Anche Camunda Modeler torna uguale. BPI 2017 e BPI 2019 in OCEL pesano 2,4 e 3,5 GB: oltre il limite di 200 MB, quindi non passano dallo schermo.

**In uscita.** Order Management, Procure to Pay e l'esempio della specifica, scritti da DeliR nei tre formati e riletti da PM4Py 2.7.23: eventi,
oggetti, legami evento-oggetto e legami fra oggetti uguali nei tre formati. Il validatore relazionale di PM4Py approva 24 vincoli su 24 in tutti
e tre i SQLite. Gli schemi JSON e XSD non sono più pubblicati: su JSON e XML vale la rilettura.

**Ciclo di vita di BPI 2017.** I tempi di lavoro e di sospensione delle sei attività W sono uguali a un calcolo indipendente.

| Righe | Prima | Ora |
| --- | --- | --- |
| con uno stato sconosciuto | 598.734 | 0 |
| inizi senza fine | 86.365 | 124 |
| attività interrotte | non distinte | 85.224 |
| attività annullate prima dell'avvio | non distinte | 21.844 |
| pianificate e mai avviate | non distinte | 50 |

I casi e i completamenti restano 31.509 e 475.306. Il confronto fra durata con e senza sospensione vale solo se i casi sono gli stessi: su
BPI 2017 nessun caso ha tutti gli inizi, quindi non si mostra. La baseline di BPI 2017 è ricongelata per questo; le altre due rispondono uguale.

**Riapertura (ADR-003 D3).** 150.283 eventi, 156,6 MB, dalla schermata: caricamento 15,6 s, analisi 3,1 s. Dopo il riavvio del server i risultati
sono gli stessi e immediati, la prima domanda costa 15,7 s, la seconda 1,0 s.

**Due consulenti insieme su un processo qualsiasi**, dal punto di vista di un tipo di oggetto: Order Management per ordine (135 s) e Procure to Pay
per ordine d'acquisto (130 s), nessuna differenza e nessun doppione (`bench-oc/any-process.json`).

## 7. Limiti

- La baseline fissa le risposte, non dice che siano giuste. Quelle verificate con un calcolo indipendente sono in `bench-bpic2019/`,
  `bench-storico/` e `tests/eventlog/pm4py_reference.json`.
- I limiti di ogni formato, su 16 e 32 GB, stanno in [`benchmark-file-grandi.md`](../launch/benchmark-file-grandi.md). Un processo creato da un gruppo
  con dati oltre il limite si rifiuta con il motivo.
- Tabelle collegate provate fino a 203 MB e 760.000 eventi; oltre non è misurato.
