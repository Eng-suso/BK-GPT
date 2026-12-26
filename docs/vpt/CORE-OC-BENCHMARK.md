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

| Log | Righe lette | Eventi tenuti | Casi | Casi abituali | Fitness | Precision | Tempo | Memoria |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| BPI 2019 demo | 19.476 | 19.466 | 3.427 | 3.070 | 0,995 | 0,818 | 3 s | 0,2 GB |
| BPI 2017 | 1.202.267 | 475.306 | 31.509 | 30.086 | 0,999 | 0,728 | 142 s | 5,6 GB |
| BPI 2019 | 1.595.923 | 1.595.923 | 251.734 | 218.302 | 0,990 | 0,713 | 319 s | 7,6 GB |

Giudica il modello di riferimento, qualunque livello mostri il disegno (dal 2026-12-26). Tempo e memoria sono ancora quelli di OC-M0. Tempo e memoria su 4 processori con altre misure in corso: sono un ordine di grandezza. Il confronto del 10% di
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

## 7. OC-M3: legami fra tabelle e fra documenti

`scripts/link_truth.py` trasforma due log pubblici in tabelle come quelle di un gestionale. Il motore riceve solo le tabelle. `links.json` tiene l'esito.

| Versione | Che cosa manca al motore | Order Management: legami certi, F1 | Procure to Pay: legami certi, F1 |
| --- | --- | --- | --- |
| com'erano | niente | 15 su 15, 1,000 | 16 su 16, 1,000 |
| codici sporchi | 3% di codici inesistenti, 1% di righe doppie, scritture diverse | 15 su 15, 1,000 | 16 su 16, 1,000 |
| righe d'ordine | un codice solo: servono ordine e numero di riga | 16 su 16, 1,000 | 18 su 18, 1,000 |
| numeri da 1 a n | codici che dicono da soli di che cosa si parla | 11 su 15, 0,982 | 16 su 16, 1,000 |
| senza nomi | nomi utili di tabelle e colonne | 14 su 15, 0,938 | 0 su 16 |
| numeri senza nomi | tutti e due | 0 su 15 | 0 su 16 |

- **Legami certi sbagliati: nessuno**, in tutte e dodici le prove. Dove il legame non è certo, quello vero è sempre fra le scelte offerte.
- Codici mancanti, codici ripetuti, righe ripetute con dati diversi e cardinalità: uguali alla verità.
- «Senza nomi» non ha una meta di F1: due tabelle con gli stessi codici non dicono quale delle due li descrive, e la scelta passa al consulente. Una prima
  versione dava 1,000 su Order Management, ma indovinava: su quattro tabelle caricate dal browser aveva preso i prelievi per la tabella degli ordini.

**Importi fra documenti, molti a molti** (`amounts.py`, verità generata: 4.000 casi per riga, da uno a tre gruppi uno a molti e molti a uno mescolati).

| Importi | Documenti mancanti | Precisione prima | Precisione ora | Richiamo prima | Richiamo ora |
| --- | --- | --- | --- | --- | --- |
| al centesimo | nessuno | 1,000 | 1,000 | 1,000 | 1,000 |
| al centesimo | un caso su tre | 1,000 | 1,000 | 0,946 | 0,946 |
| tondi (centinaia) | nessuno | 0,997 | 1,000 | 0,553 | 0,682 |
| tondi (centinaia) | un caso su tre | 0,998 | 1,000 | 0,521 | 0,620 |

Prima il motore si fermava al primo verso in cui i conti tornavano e non guardava se tornavano anche in un altro modo.

**Tempo e memoria.** Tre tabelle, 1,75 milioni di righe, 75 MB (il massimo su 16 GB): 12,8 s e 0,9 GB, in un processo a parte. Un Excel di 40 fogli: 1,1 s. Una tabella di 20.000
righe e 120 colonne senza una chiave: 2,8 s.

**Regressione.** BPI 2017, BPI 2019 intero e l'estratto pubblico: stesse risposte dai 10 motori.

## 8. OC-M4: dichiarato e osservato

Tre aziende inventate (`tests/golden/oggetti/`): interviste da una parte, verità in `verita.json`, che il motore non riceve. `scripts/concept_truth.py`.

| Prova | Tipi: precisione, richiamo | Cardinalità: precisione, richiamo | Fatti vietati |
| --- | --- | --- | --- |
| lettura scritta a mano, officina: prova il metro, non il modello | 1,00, 1,00 | 1,00, 1,00 | nessuno |
| lettura con il modello vero, tre casi (meta: almeno 0,90 e 0,80) | **non misurata** | **non misurata** | **non misurata** |

La seconda riga aspetta: il progetto OpenAI ha raggiunto il limite di spesa. Con il limite alzato si lancia `python -m scripts.concept_truth`.

- **Contraddizioni**: 60 ordini generati con una fattura, nessuna o più d'una. Le contraddizioni trovate, i codici e i conteggi sono uguali a quelli
  contati generando i dati (`test_object_model_api.py`).
- **Tempo e memoria**: 1,59 milioni di eventi generati con le dimensioni di BPI 2019 e tre tipi di oggetto, contati in 4,3 s con 221 MB in più. Il
  conteggio resta pronto: una correzione al modello non rilegge il file.

## 9. OC-M5: un ciclo di vita per tipo di oggetto

`scripts/lifecycle_reference.py` misura i disegni di DeliR e quelli pubblicati con gli stessi programmi, che stanno fuori dal prodotto: PM4Py 2.7.23.18 e
ocpa 1.3.4. Risultati in `bench-oc/lifecycles.json`: solo conteggi e punteggi, nessun evento.

**Conteggi uguali a PM4Py.** Attività, inizi, fini e passaggi di ogni tipo, contro l'object-centric directly-follows graph.

| Log | Numeri confrontati | Differenze |
| --- | ---: | ---: |
| Procure-to-Pay | 74 | 0 |
| Order Management | 284 | 0 |
| Camunda Modeler | 2.200 | 0 |

Nel log di Camunda 61.242 eventi su 134.883 condividono l'istante con altri. I due programmi ricevono lo stesso ordine, quello del file: con ordini
diversi cambiano i passaggi, non le attività.

**Sincronizzazione, convergenza, divergenza.** 88 numeri uguali a quelli di `ocel_reference.py` sui tre log, nessuna differenza.

**Qualità per tipo.** Media armonica di fitness e precision, dagli allineamenti di PM4Py. Fino a 200 oggetti per tipo, 30 per i tre tipi più lunghi di
Camunda. «Inductive» è l'algoritmo che PM4Py usa per la rete a oggetti; «filtrato» scarta il 20% di rumore.

| Log | Tipo | DeliR | Inductive | Inductive filtrato | Oggetti misurati |
| --- | --- | ---: | ---: | ---: | ---: |
| Procure-to-Pay | goods receipt | 0,976 | 0,731 | 0,810 | 200 |
| Procure-to-Pay | invoice receipt | 0,972 | 0,875 | 0,875 | 200 |
| Procure-to-Pay | material | 1,000 | 1,000 | 1,000 | 200 |
| Procure-to-Pay | payment | 1,000 | 1,000 | 1,000 | 200 |
| Procure-to-Pay | purchase_order | 0,979 | 0,979 | 0,979 | 200 |
| Procure-to-Pay | purchase_requisition | 1,000 | 1,000 | 1,000 | 200 |
| Procure-to-Pay | quotation | 0,979 | 0,979 | 0,987 | 200 |
| **Procure-to-Pay** | **media** | **0,987** | **0,938** | **0,950** | |
| Order Management | orders | 1,000 | 1,000 | 1,000 | 200 |
| Order Management | items | 0,980 | 0,598 | 0,614 | 200 |
| Order Management | packages | 0,999 | 0,999 | 0,999 | 200 |
| **Order Management** | **media** | **0,993** | **0,865** | **0,871** | |
| Camunda Modeler | commit | 0,991 | 0,838 | 0,838 | 200 |
| Camunda Modeler | external_issue | 0,961 | 0,649 | 0,739 | 200 |
| Camunda Modeler | issue_type | 0,683 | 0,537 | 0,895 | 4 |
| Camunda Modeler | project | 1,000 | 1,000 | 1,000 | 1 |
| Camunda Modeler | release | 1,000 | 1,000 | 1,000 | 122 |
| Camunda Modeler | team | 0,796 | 0,796 | 0,856 | 2 |
| **Camunda Modeler** | **media** | **0,905** | **0,803** | **0,888** | |

Rifatta il 2026-12-26 sul disegno che è una vista del modello di riferimento. In media DeliR è avanti su tutti e tre i log. **Dove perde** contro il filtrato:
«quotation» di 0,008, «team» di 0,060 e «issue_type» di 0,212, che però ha 4 oggetti. **Rispetto al 2026-12-24** salgono «goods receipt» (0,927 → 0,976) e «items»
(0,972 → 0,980); scendono «external_issue» (0,984 → 0,961) e «issue_type» (0,903 → 0,683). «pull_request», che era a 0,871, non si misura più: la media di
Camunda (0,935 con quel tipo) non si confronta con quella di prima.

**Non misurati**, e fuori dalla media: «customers», «products» ed «employees», con percorsi oltre i 60 passi; «pull_request», «issue» e «user», dove il programma
pubblicato non finisce nel tempo dato: su «pull_request» allinea 8 oggetti su 30, con fitness 1, e non arriva alla precision del disegno. «user» non è stato riprovato.

**Rete intera.** Fitness e precision a oggetti (Adams e van der Aalst, 2021), calcolate da ocpa sui primi eventi del log.

| Log, tipi | Eventi | DeliR | Inductive | Inductive filtrato |
| --- | ---: | ---: | ---: | ---: |
| Procure-to-Pay, tutti i sei | 40 | 0,929 | 0,954 | 0,954 |
| Order Management, orders + items + packages | 40 | non misurabile | 0,725 | 0,725 |
| Order Management, orders + items | 50 | non misurabile | 0,520 | 0,520 |

ocpa fonde gli stati con gli stessi gettoni e tiene il primo che trova: il numero dipende dall'ordine, che lo script tiene fisso. Oltre 70.000 stati
rinuncia, e quella prova non si conta: per questo le finestre sono corte. Su Procure-to-Pay DeliR perde di 0,025. Su Order Management
i riquadri ripetuti moltiplicano gli stati e ocpa rinuncia dopo 28 eventi: il numero di prima (0,722 e 0,701) non vale per il disegno di oggi.

**Che cosa ha trovato la misura.** Il disegno di «pull_request» cominciava con un passo che solo il 19% dei casi fa per primo. La precision non guarda
più un caso da dove esce dal disegno, quindi tagliare l'inizio la faceva salire. Ora un disegno che non ammette l'inizio più frequente non si sceglie:
quel tipo passa da 0 a 0,871 e gli altri disegni non cambiano.

**Regressione.** 10 motori con le stesse risposte su BPI 2017, BPI 2019 intero e l'estratto.

**Tempo.** Vista d'insieme con il file da riaprire: 14,5 s e 525 MB con 150.283 eventi (156,6 MB, limite 60 s). Un disegno: sotto i 3 s per quasi tutti i
tipi; 27 s per «issue», 60 s per «pull_request», 18 s per «user» (erano 146), 21 s per «products» (erano 53). Poi la risposta resta pronta.

## 10. OC-M6: regole fra oggetti

`scripts/object_rules_reference.py` riscrive ogni regola in SQL, senza usare il codice di DeliR, e confronta gli oggetti in violazione uno per uno.
Regole ed esiti in `bench-oc/object-rules.json`: solo conteggi.

| Log | Regole | Violazioni trovate | Oggetti diversi fra DeliR e SQL |
| --- | ---: | ---: | ---: |
| Order Management | 15 | 1.285 | 0 |
| Procure-to-Pay | 13 | 2.235 | 0 |
| BPI 2019 intero, 1.595.923 eventi | 10 | 64.610 | 0 |
| 250 log casuali | 13 ciascuno | — | 0 |
| 20 log con violazioni inserite | — | tutte e solo quelle inserite | 0 |

Quando l'ordine o il legame non si sa, DeliR risponde «non determinabile» invece di accusare. Su BPI 2019 succede a 29 ordini che per SQL sarebbero in
violazione: i due eventi hanno la stessa ora.

**Regole storiche.** Le 16 pubblicate su BPI 2019 danno gli stessi numeri, 16 su 16. 10 motori con le stesse risposte su BPI 2017, BPI 2019 intero e
l'estratto.

**Tempo.** Con 150.283 eventi e il file da riaprire: 8 s di lettura, 6 s per attività e colonne di ogni tipo, da 2 a 22 s per dieci regole secondo i tipi
scelti; 561 MB (limite 60 s). Dieci regole su BPI 2019 intero: 83 s, letture comprese.

## 11. OC-M7: tempi a oggetti

`scripts/performance_reference.py check` rifà ogni numero in SQL, senza usare i motori di DeliR: durata, attesa, lavorazione e attesa di altri oggetti per tipo,
sincronizzazione e raccolta per attività, ore di ogni risorsa, volumi per periodo, tempi fra oggetti collegati, oggetti oltre lo SLA. Risultati in
`bench-oc/performance.json`: solo conteggi.

| Log | Tipi misurati | Numeri confrontati | Diversi | Tempo del report |
| --- | ---: | ---: | ---: | ---: |
| Order Management | 3 | 222 | 0 | 5 s |
| Procure-to-Pay | 7 | 584 | 0 | 2 s |
| Camunda Modeler, 134.883 eventi | 4 | 1.110 | 0 | 22 s |
| BPI 2017 intero, 1.202.267 eventi | 2 | 126 | 0 | 23 s |
| BPI 2019 intero, 1.595.923 eventi | 2 | 422 | 0 | 68 s |
| 300 log casuali, con e senza inizi | 2 | tutti | 0 | — |

**ocpa**, il programma degli autori di OPerA: la sincronizzazione è uguale su 21 attività su 21 di Order Management e Procure-to-Pay. La raccolta è confrontata solo con
SQL, perché ocpa vi conta anche eventi che non precedono l'attività per quegli oggetti.

**Parità con i motori di prima.** Con il caso come unico oggetto, durata, attesa, lavorazione e conclusioni sono quelle dei KPI e dei confronti su 30 log casuali.
10 motori con le stesse risposte su BPI 2017, BPI 2019 intero e l'estratto; 16 regole storiche su 16; 38 regole fra oggetti senza differenze.

**Tempo.** 150.283 eventi (156,6 MB), dal server appena avviato e con il file da riaprire: 20 s (limite 60 s). Poi la risposta resta pronta.

**Che cosa hanno trovato i log veri.** BPI 2019 ha ordini con date dal 1948: non entrano nella serie dei volumi, e la schermata dice quanti sono.

## 12. Cambiamenti nel tempo (OC-M7, seconda parte)

`scripts/change_reference.py`, modi `known`, `still`, `shuffled`, `one`, `periods`, `performers`. Risultati in `bench-oc/changes.json`: solo conteggi.

| Criterio | Meta | Misura |
| --- | --- | --- |
| 11. Quando cambia: 72 log di Maaradji, nove cambiamenti ciascuno | F-score medio ≥ 0,90 | 0,923; un punto sbagliato in tutto; 3,6 casi di distanza media |
| 12. Falsi allarmi su log generati che non cambiano | ≤ 5% di almeno 200 | 3 su 216 (1,4%) |
| 12. Falsi allarmi su log veri rimescolati | ≤ 5% | 0 su 90 |
| 13. Un cambiamento solo, di sei specie | la prima differenza è quella vera ≥ 95% | 240 su 240, trovati al massimo a 0,6 giorni di media; 0 allarmi su 40 senza cambiamento |
| 14. Due periodi uguali | ≤ 5% con una differenza dichiarata | 8 su 200 (4%) |
| 14. Due periodi diversi, numeri contro SQL | nessuna differenza | 120 su 120 nominati; 3.279 numeri, 0 diversi |
| 15. Chi esegue, contro SQL dal file originale | nessuna differenza | 585 numeri su Camunda Modeler e BPI 2017 intero, 0 diversi; i totali tornano con gli eventi del log |
| 16. Report intero, 150.283 eventi, server appena avviato | ≤ 60 s | 25 s dal server appena avviato, con il file da riaprire; Camunda Modeler, 134.883 eventi, 41 s |

**Dove non arriva.** Nove log su 72 stanno sotto 0,9: cinque hanno solo 250 casi fra un cambiamento e l'altro, tre 500 o 750 e cambiano nella frequenza con cui si sceglie una strada
(`fr`) o si salta un passo (`cb`), uno sposta un pezzo di processo (`cm7.5k`). Lì DeliR trova meno cambiamenti di quelli veri; un solo punto indicato è sbagliato.

**Sui log veri nel loro ordine.** BPI 2017: luglio e settembre 2016. Camunda Modeler: maggio 2019, marzo 2023 e dicembre 2025, quando l'avvio del lavoro di Copilot passa dal
2% al 78% delle pull request. Procure-to-Pay: nessuno. Non c'è una verità pubblicata con cui confrontarli.

**Che cosa hanno trovato i log.** Le estrazioni per data facevano sembrare un cambiamento il taglio iniziale: 9,7% di falsi allarmi prima di riconoscerlo, 1,4% dopo.

## 13. Anomalie e possibili cause (OC-M8)

`scripts/anomaly_reference.py`, modi `planted`, `clean`, `real`, `nothing`, `causes`, `counts`. Risultati in `bench-oc/anomalies.json`: solo conteggi. Le soglie sono state
scelte su altri semi; i numeri qui sotto vengono da log mai guardati prima. Le anomalie sono inserite da noi: log pubblici a oggetti con anomalie segnate non ce ne sono.

| Criterio | Meta | Misura |
| --- | --- | --- |
| 1. Anomalie inserite in 120 log generati, 146.462 oggetti | F-score medio ≥ 0,90 | 0,964 |
| 2. Il primo motivo è quello inserito | ≥ 90% | 99,1% |
| 3. Falsi allarmi su 200 log senza anomalie | ≤ 1% degli oggetti | 158 su 236.354 (0,07%); nel log peggiore 0,55% |
| 4. Anomalie inserite in Order Management | ≥ 80% ritrovate | 87 su 100; nessun oggetto segnalato prima |
| 4. Procure-to-Pay | ≥ 80% | 79 su 79; nessuno prima |
| 4. BPI 2017, 6.000 pratiche | ≥ 80% | 251 su 300; 441 pratiche (7,4%) già segnalate prima di inserirle |
| 6. Associazioni contro SQL | nessuna differenza | 292 numeri su BPI 2017 intero e 1.230 su 60 log generati, 0 diversi |
| 7. Esito che non dipende da nulla | ≤ 5% dei log con un'associazione | 4 su 240 (1,7%) |
| 8. La causa vera resta fra le possibili | ≥ 95% | 240 su 240 |
| 8. Chi l'accompagna soltanto è spiegata da lei | ≥ 95% | 233 su 240 (97,1%); nelle altre 7 non risulta associata |
| 8. Ciò che segue l'esito non è una possibile causa | mai | 240 su 240 |
| 10. Report intero, 150.283 eventi, server appena avviato | ≤ 60 s | 32 s, con il file da riaprire |

**Dove non arriva.** Nei log veri le attese troppo lunghe si trovano poco: 3 su 16 in Order Management, 23 su 57 in BPI 2017, benché siano il doppio della più lunga del log.
Lì le attese normali sono già molto diverse fra loro. Le altre specie si ritrovano tutte, tranne l'esecutore insolito in BPI 2017 (36 su 51).
Nei log generati si trova il 69% delle attività estranee inserite: le altre appartengono a un'altra strada dello stesso processo e da sole non bastano a distinguersi.

## 14. Limiti

- Un'associazione vale per ciò che il log registra. Una causa che non c'è nei dati non si vede, e una che c'è resta una possibilità finché non la conferma chi conosce il processo.
- Con meno di 30 oggetti giudicati, o meno di 10 con l'esito o con la caratteristica, non si dichiara nessuna associazione.

- Una differenza nelle percentuali può essere l'effetto di un'altra: se un passaggio rallenta, meno oggetti arrivano in fondo entro il tempo osservato.
- La lavorazione per tipo di esecutore è provata solo con conti a mano: nei due log confrontati con SQL mancano gli inizi.
- La raccolta e l'utilizzo delle persone non hanno un secondo programma pubblicato con la stessa definizione: li verifica solo la versione in SQL.
- Lo stesso orario di lavoro vale per tutte le persone. Ferie e turni diversi non si dichiarano ancora.
- Nessuno dei log pubblici a oggetti scrive l'inizio delle attività: attesa e lavorazione sono provate sui log casuali e su quelli contati a mano.

- La baseline fissa le risposte, non dice che siano giuste. Quelle verificate con un calcolo indipendente sono in `bench-bpic2019/`,
  `bench-storico/` e `tests/eventlog/pm4py_reference.json`.
- I limiti di ogni formato, su 16 e 32 GB, stanno in [`benchmark-file-grandi.md`](../launch/benchmark-file-grandi.md). Un processo creato da un gruppo
  con dati oltre il limite si rifiuta con il motivo.
- Una riga di totale o di appunti sotto la tabella di un foglio entra fra i dati: se ha un testo nella colonna del codice, diventa un oggetto senza date.
- I legami si cercano fra colonne di una cella, un codice. Un codice dentro un testo libero («vedi ordine 45») non si riconosce: OC-M4 non l'ha affrontato, resta aperto.
- Due nomi in lingue diverse («ordine» e «Order») non si abbinano da soli: li abbina il consulente, dalla scheda dell'oggetto.
- La precision, quella pubblicata e quella con cui DeliR sceglie, conta un caso solo finché segue il disegno.
- La qualità dei disegni con percorsi molto lunghi non è misurata: i programmi pubblicati non finiscono. Sono cinque tipi su ventidue.
- Un legame non ha una data: due oggetti collegati lo sono per tutta la loro storia.
- Una regola giudica solo oggetti con almeno un evento. Due tipi mai insieme nei dati non si collegano passando per un terzo: la regola non è verificabile.
- Gli importi si confrontano come sono scritti: valute diverse non si convertono, e un importo che cambia nel tempo è «non determinabile».
- L'interpretazione del testo non produce regole fra oggetti: si compongono dal modulo o vengono dalle quantità dichiarate.
- Tabelle collegate provate fino a 203 MB e 760.000 eventi; oltre non è misurato.
