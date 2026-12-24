# La matrice BPI Challenge 2019: da qui al verde

Decisione di Sohayb (2026-12-22): la colonna DeliR della matrice competitiva deve
diventare tutta verde.

**Quando una riga è verde:** un consulente ottiene il risultato dalle schermate,
senza codice, e il numero coincide con un calcolo indipendente
(`scripts/benchmark_bpic2019*`). La meta non si abbassa. Ogni funzione vale per
qualsiasi processo: niente è costruito su questo dataset.

## Stato al 2026-12-23, controllato nel codice

| Riga | Stato | Cosa c'è oggi | Cosa la rende verde | Blocco |
|---|---|---|---|---|
| Import su scala completa | verde | 251.734 casi e 1.595.923 righe dalle schermate, in sottofondo e con avanzamento: 1.463.175 eventi usati più 132.748 doppi indicati; 5 prove, 14-18 s di analisi, al massimo 1,7 GB | già raggiunto; dettagli in `bench-bpic2019/` | M2 fatto |
| Modelli per le 4 categorie | verde | il consulente sceglie la colonna e DeliR crea un processo per gruppo: disegno BPMN 2.0 ricavato dai casi, dati già collegati, correggibile nel canvas; 4 disegni dai 251.734 casi in 48 s | già raggiunto; un disegno tiene al massimo 60 passi, gli esclusi si elencano | M4 fatto |
| Conformance checking | verde | 3.427 casi, stessa risposta del calcolo indipendente su ognuno; sulle 4 categorie intere i casi che seguono il disegno (154.688, 7.634, 11.739, 1.007) sono gli stessi contati da PM4Py | già raggiunto; a schermo si controllano i 2.000 percorsi più frequenti e si dichiarano gli esclusi (6.097 e 1.688 casi in due categorie) | M4 fatto |
| Fitness | verde | token-based replay, metodo scritto a schermo; sul processo di acquisto 0,984, uguale a PM4Py | già raggiunto; su 347 reti di prova 340 entro 0,001, le altre 7 al massimo a 0,005 (percorsi silenziosi equivalenti, PM4Py ne sceglie un altro) | M3 fatto |
| Precision | verde | escaping edges, spiegata come "strade previste che nessuno prende"; uguale a PM4Py su 347 reti su 347 | già raggiunto | M3 fatto |
| Tempi di ciclo | verde | durata totale e tempo fra due passi scelti: mediana, media, P90 | già raggiunto; dettagli in `bench-bpic2019/` | M1 fatto |
| Fatture multiple | verde | passo «Consegne e fatture»: ogni consegna, fattura e pagamento è abbinato, con la forza della prova, oppure segnalato con il motivo; ogni segnale apre i casi sulle righe che lo provano | già raggiunto: 47 valori su 47 uguali al calcolo indipendente sui 251.734 casi. Il dataset non ha il numero di fattura: gli abbinamenti sono dedotti e lo si dichiara; con il numero diventano certi | M5a fatto |
| Dipendenze fra processi | verde | ogni freccia della mappa è confermata, smentita, da verificare con il motivo, oppure trovata solo nei dati; con quanti casi passano, quanto si aspetta e i casi che lo provano. Il codice comune lo riconosce DeliR, il consulente può cambiarlo | già raggiunto sul calcolo: 42 valori su 42 uguali a quello indipendente sui 251.734 ordini, divisi in quattro file come se fossero quattro uffici. È un dataset solo: su un'azienda intera la prova serve ancora, con un cliente vero | M5b fatto |
| To-Be misurato | verde | la proposta disegnata diventa uno scenario: DeliR chiede solo i valori che oggi non esistono, simula e dice l'effetto su tempi, costi, regole e processi a valle. Sugli acquisti reali: 94,6 giorni oggi, 84,3 con il controllo automatico; registrando la fattura senza aspettare la merce 91,8, ma con una regola violata nel 12,9% dei casi, e lo dice | già raggiunto: tempi e quote di violazione uguali al calcolo indipendente entro l'errore di campionamento (`bench-bpic2019/to-be.json`). A valle si assume che l'attesa fra i processi resti quella di oggi; le regole su persone o su certi importi sono «da verificare» | M7 fatto |
| Regole di compliance | verde | sei forme di regola scritte a parole o composte con le scelte, rilette e confermate; quattro esiti con il motivo; ogni violazione apre il caso sulla riga che la prova | già raggiunto; 7 regole e 28 esiti uguali al calcolo indipendente, sull'estratto e sui 251.734 casi | M3 fatto |
| Fornitori e rework | verde | gruppi per qualunque colonna del file, passi ripetuti, quota di casi con un passo scelto (anche un annullamento), confronto "a parità di" | già raggiunto | M1 fatto |
| Analisi predittiva | manca | — | sui casi aperti, durata residua con intervallo; batte la media semplice su mesi mai visti | M6 |
| Qualità dei dati | verde | righe doppie, date illeggibili, valori mancanti o in conflitto, date fuori periodo e casi tagliati ai bordi, con la scelta al consulente | già raggiunto | M1 fatto |
| Simulazione To-Be | verde | tre scenari; 91 giorni reali contro 95 simulati su mesi mai usati | già raggiunto sull'estratto; le ipotesi restano dichiarate | — |
| ROI realizzato dal cliente | manca | — | **non si ottiene col codice:** serve un cliente vero, con misura prima e dopo l'intervento | V1 |

Verdi 13, parziali 0, mancanti 2. Le due righe su dipendenze e To-Be sono state aggiunte il 2026-12-23
(decisione di Sohayb): il BPI Challenge contiene solo acquisti, quindi non bastano i suoi dati per provarle.

## Ordine

1. **M1 Confronti e tempi fra i passi. Fatto il 2026-12-22.** Prima di tutto: gli attributi si importano già, e risponde alla domanda che
   oggi ci smentisce (i 22 giorni dello sblocco, a parità di fornitore, quasi spariscono).
2. **M2 Dataset intero. Fatto il 2026-12-22.** File grandi letti in un processo a parte, in sottofondo, con avanzamento.
3. **M3 Regole, precision e fitness. Fatto il 2026-12-22.** Qui anche due limiti trovati rivedendo i confronti: "a parità di" su più colonne
   insieme, e finali alternativi nell'avviso dei casi tagliati ai bordi.
4. **M4 Un disegno per categoria, ricavato dal log. Fatto il 2026-12-23.**
5. **M5a Consegne, fatture e pagamenti. Fatto il 2026-12-23.**
6. **M5b Le frecce della mappa confermate dai dati. Fatto il 2026-12-23.** Un log solo non può confermare una freccia fra due processi: servono
   più log della stessa azienda, collegati da un codice comune. Dentro ci sono anche l'attesa fra un processo e l'altro e i
   processi creati dal log (M4) che entrano nella mappa con area, macroprocesso e collegamenti.
7. **M7 To-Be misurato. Fatto il 2026-12-23.** La modifica disegnata diventa lo scenario simulato: effetto su tempi, costi e processi a valle, e
   nessuna regola di M3 violata senza dirlo.
8. **F1-F3 Gerarchia, collegamenti e navigazione fra processi** (decisione di Sohayb, 2026-12-23: al posto di M6). Vedi
   `docs/architecture/adr-002-process-hierarchy.md`.
9. **M6 Previsioni.** Ultimo: vale poco se i passi prima non sono solidi. Comprende l'effetto a valle di un ritardo.

Per provare M5b e M7 su un'azienda intera serve un cliente vero, come per V1: finché non c'è, si dichiara.

V1 va in parallelo e non dipende dallo sviluppo: un consulente con un cliente vero.

Ogni blocco è una PR a sé, con gate UX, code review e nuova misura della matrice.

## Prove di ogni blocco

Un blocco si chiude solo con tutte e tre (richiesta di Sohayb, 2026-12-23):

- **unità**: una regola alla volta, con dati scritti a mano;
- **integrazione**: dalle API, con PostgreSQL vero;
- **segrete**: casi mai visti, generati a caso a ogni giro e confrontati con un secondo calcolo. Se una fallisce, il
  messaggio dà il seme per ripeterla (`DELIR_SECRET_SEED`, `DELIR_SECRET_ROUNDS`).

| Blocco | Unità | Integrazione | Segrete (`tests/eventlog/test_secret.py`) |
|---|---|---|---|
| M1 | `test_comparisons.py` | `test_eventlog_api.py` | fatte |
| M2 | `test_large_logs.py` | `test_eventlog_import.py` | fatte |
| M3 | `test_rules.py`, `test_conformance.py` | `test_compliance_api.py` | fatte |
| M4 | `test_split.py`, `test_discovery.py` | `test_split_api.py` | fatte |
| M5a | `test_documents.py` | `test_documents_api.py` | fatte |
| M5b | `test_links.py` | `test_process_links_api.py` | fatte |
| M7 | `tests/simulation/test_drawing_effects.py`, `proposalScenario.test.ts`, `ScenarioEffects.ui.test.tsx` | `tests/simulation/test_drawing_scenarios.py`, `test_process_links_api.py` | fatte |
| M6 | da fare con il blocco | da fare con il blocco | da fare con il blocco |

## Confronto con i lavori pubblicati su BPI 2019 (2026-12-24)

Fonti: i documenti consegnati alla sfida e due progetti pubblici. Le misure **non sono tutte confrontabili**: cambiano casi, filtri, modello
e metodo. DeliR usa token-based replay per la fitness ed escaping edges per la precision, su ogni caso del gruppo e senza filtri.

| Domanda | Altri | DeliR | Confrontabile? |
| --- | --- | --- | --- |
| Regole del vincitore ([Diba, Remy, Pufahl](https://icpmconference.org/2019/icpm-2019-awards/)) | 16 regole, con codice Python | le stesse 16, stessi casi, composte dalle scelte | sì |
| Casi conformi, un modello solo ([Celonis](https://icpmconference.org/2019/wp-content/uploads/sites/6/2019/07/BPI-Challenge-Submission-4.pdf)) | 155 mila su 252 mila, circa 62% | un modello per gruppo: 82% / 81% / 83% / 90% | no: modello scritto a mano contro ricavato dai dati |
| Conformità per categoria ([KPMG](https://icpmconference.org/2019/wp-content/uploads/sites/6/2019/07/BPI-Challenge-Submission-3.pdf)) | 92% / 74% / 92% su tre categorie, 189.587 casi completi | come sopra, su tutti i casi | no: popolazione diversa |
| Fitness e precision (studenti premiati, [Meyer zu Wickern e altri](https://icpmconference.org/2019/wp-content/uploads/sites/6/2019/07/BPI-Challenge-Student-Submission-4.pdf)) | 93% e 99%, 11 gruppi, 189.584 casi filtrati, allineamenti | fitness 0,986-1,000; precision 0,917 / 1,000 / 0,752 / **0,282** sui quattro gruppi maggiori | no: metodo e filtri diversi |
| Effetto dello sblocco pagamenti (Celonis) | 58.839 casi, +26 giorni | 50.521 casi conclusi, +17 giorni a parità di segmento | in parte: Celonis non confronta a parità di gruppo |
| Ordine → merce (Celonis) | media 19,9 g, mediana 9,8 | media 15,5 g, mediana 10 | la mediana sì; la media dipende dai casi inclusi |
| Registrazione → pagamento (Celonis) | media 47,9 g, mediana 41,9 | media 48,2 g, mediana 42 | sì |
| Simulazione di un cambiamento | non trovata nei documenti letti | sì, con i lotti ricavati dai dati | — |
| Rifarlo su un altro processo | nuovo progetto di analisi | stesso percorso, nessun codice | — |

**Dove DeliR è avanti:** le regole del vincitore senza scrivere codice; la prova fino alla riga del file; «non determinabile» detto invece di
indovinato; durata aggiuntiva a parità di segmento; dalla diagnosi alla simulazione nello stesso prodotto; ripetibile su altri processi.

**Dove è indietro:** precision del gruppo «fattura dopo la merce» (0,282) e dei gruppi piccoli (fino a 0,128); nessuna previsione sui casi aperti (M6 di questa matrice), che studenti
e [PwC](https://icpmconference.org/2019/wp-content/uploads/sites/6/2019/07/BPI-Challenge-Submission-2.pdf) hanno; file sopra 200 MB rifiutati; nessuna raccomandazione validata da un cliente.

**Quindi:** su questo dataset DeliR copre più domande dei singoli lavori pubblicati, senza codice. Non dimostra di essere «meglio di Celonis»
come prodotto: confronta i loro documenti del 2019, non lo stesso lavoro svolto oggi sui due prodotti. Quella prova è CORE-M8.

## Cosa non diremo

- Verde vuol dire "DeliR lo sa fare ed è verificato", non "meglio di Celonis": per
  quello serve lo stesso lavoro fatto su entrambi i prodotti.
- Nessun risparmio simulato presentato come ottenuto.
