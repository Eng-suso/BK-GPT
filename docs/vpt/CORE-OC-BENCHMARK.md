# Object-Centric: numeri di partenza

Misure di OC-M0, 2026-12-24, sul codice di `main` `b5122a4f` (il motore non è cambiato durante le misure). I file stanno in `bench-oc/`.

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
interno diverso danno le stesse impronte (verificato su tutti e dieci i motori con BPI 2019).

| Log | Righe lette | Eventi tenuti | Casi | Casi che seguono il disegno | Fitness | Precision | Tempo | Memoria |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| BPI 2019 demo | 19.476 | 19.466 | 3.427 | 2.844 | 0,990 | 0,970 | 2 s | 0,2 GB |
| BPI 2017 | 1.202.267 | 475.306 | 31.509 | 29.363 | 0,999 | 0,472 | 187 s | 5,6 GB |
| BPI 2019 | 1.595.923 | 1.595.923 | 251.734 | 201.277 | 0,995 | 0,893 | 283 s | 7,6 GB |

Disegno al livello «Equilibrato». Tempo e memoria su 4 processori con altre misure in corso: sono un ordine di grandezza. Il confronto del 10% di
OC-M1 va fatto a macchina libera, prima e dopo.

- **BPI 2017 perde metà delle righe.** 598.734 hanno uno stato che DeliR non conosce (sospensione, ripresa, assegnazione) e 86.365 sono inizi senza
  fine. DeliR lo dichiara. È la prima cosa da risolvere in OC-M2.
- **BPI 2019, regole pubblicate:** in misura sul nuovo `main`.
- Popolazioni di BPI 2019: 183.646 conclusi, 8.593 annullati, 59.495 aperti. `CORE-ROADMAP.md` dice 183.385, 8.592 e 59.486 perché lì si escludono i
  casi fuori periodo.
- I due XES superano i 25 MB ammessi dal caricamento: qui si misurano gli stessi motori, senza passare dallo schermo. Il percorso dallo schermo
  resta quello di `bench-core/`.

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

In misura sul nuovo `main`; i numeri precedenti sono in `HANDOFF.md`, BENCH-PDC.

Le edizioni non si confrontano fra loro. Un campione prende un log ogni N nell'ordine del concorso: dà un ordine di grandezza, non il punteggio
dell'edizione. Per confrontare una modifica si rifanno gli stessi log e si usa `compare`. La PR #302 cambia questo metodo: quando si unisce, si ricongela.

## 5. Limiti

- La baseline fissa le risposte, non dice che siano giuste. Quelle verificate con un calcolo indipendente sono in `bench-bpic2019/`,
  `bench-storico/` e `tests/eventlog/pm4py_reference.json`.
- Lo schema ufficiale OCEL 2.0 non è stato usato: `www.ocel-standard.org` è bloccato dalla rete dell'ambiente.
- Nessuna misura sui database o sul carico a oggetti: non c'è ancora un log a oggetti nel prodotto. Per le dimensioni in Postgres vedi ADR-003 D3.
