# Motori generici: roadmap CORE (M0-M11)

Direzione di Sohayb, 2026-12-24: riprodurre le analisi del team vincitore della BPI Challenge 2019, poi superarle,
con **motori che non conoscono il dominio**. Una fattura è configurazione, non codice. Si estendono i motori che ci sono:
nessun refactoring completo, nessun servizio nuovo, stesso stack. I blocchi si chiamano `CORE-Mx` per non confonderli con M1-M7 di
[`MATRICE-BPIC19.md`](./MATRICE-BPIC19.md), che restano validi.

Stato al 2026-12-24. Ogni numero è letto dalle schermate di DeliR (`bench-core/*.json`, immagini in `ux/CORE-Mx/`).

| Blocco | Cosa fa il consulente | Misura sul prodotto | Limite dichiarato | Stato |
| --- | --- | --- | --- | --- |
| CORE-M0 Dati e popolazioni | sceglie se tenere le righe uguali; casi conclusi, annullati, aperti | BPI 2019 intero: 183.385 / 8.592 / 59.486 casi | file fino a 200 MB: con tutte le colonne BPI 2019 (227-324 MB) è rifiutato | fatto |
| CORE-M1 Modelli per gruppo | sceglie fino a tre colonne; un processo disegnato per gruppo | 7 processi in 258 s; aderenza 71-97%, fitness 0,986-1,000 | precision da 1,000 a 0,128 secondo il gruppo: diversi disegni ammettono troppo | fatto |
| CORE-M2 Regole | compone la regola dalle scelte: ordine, presenza, incompatibilità, evento subito dopo, una per ogni occorrenza, fino a cinque condizioni | 16 regole pubblicate su 16; una regola nuova in 3-4 s sull'intero dataset | la frase scritta a parole non copre ancora le forme nuove (credito OpenAI finito, prompt non toccato) | fatto |
| CORE-M3 Tempi e segmenti | sceglie due attività, popolazione, fino a tre segmenti | ordine→merce 15g 11h media, 10g mediana; registrazione→pagamento 48g / 42g | i tempi del report tornano solo in parte (punto 4 sotto) | fatto |
| CORE-M4 Abbinamento documenti | sceglie i documenti, il numero, l'importo; uno a molti e molti a molti quando la combinazione è una sola | acquisti: 1.941 su 1.941; ordini cliente: dal 12% al 78% con l'importo | combinazioni ambigue segnalate, non scelte | fatto |
| CORE-M5 Importi e quantità | tolleranza in percento e valore, documenti ripetuti contati una volta | acquisti: 927 casi su 927 (328 senza contarli una volta); ordini cliente 2.000 su 2.000 | BPI 2019 non ha l'importo del singolo documento (punto 5) | fatto |
| CORE-M6 Diagnosi | scostamenti ordinati per casi × durata aggiuntiva, a parità di segmento; lotti e ricorrenze | «Remove Payment Block» 50.521 casi, +16g 23h; «Clear Invoice» 99% in lotti, giovedì 75% | differenza osservata, non causa | fatto |
| CORE-M7 Lotti nella simulazione | giorni e ora di partenza di un'attività | attraversamento 8h 31m → 1g 13h → 3g 8h (mai, ogni giorno, solo giovedì) | provato su un processo di acquisto disegnato da DeliR | fatto |
| CORE-M8 Prova con un consulente | — | — | serve un consulente vero, senza aiuto | Sohayb |

## Dopo M7: dalle analisi alla decisione (M9, M10, M11, fonti)

Direzione di Sohayb, 2026-12-24: DeliR serve i consulenti BPM e Operations. Il ciclo da completare è comprendere, diagnosticare,
**quantificare**, simulare, decidere. Una funzione entra se risolve un problema del consulente e del suo cliente, non perché l'aveva
un partecipante alla BPI Challenge. L'ordine di lavoro chiesto è quello della tabella; M8 resta di Sohayb e non blocca gli altri.

| Ordine | Blocco | Domanda del cliente | Meta | Stato |
| --- | --- | --- | --- | --- |
| 1 | CORE-M10 Impatto economico | Quanto ci costa questa inefficienza, e quanto vale ridurla? | tempi, costi, capacità liberata e risparmio di cassa distinti; funziona con un event log e **senza**, da interviste, documenti e stime dichiarate; ogni valore porta la sua origine; totali uguali a un calcolo indipendente | in corso |
| 2 | CORE-FONTI Interviste, documenti ed event log | Come funziona il processo, quando i dati sono pochi? | i percorsi raccontati nelle fonti entrano negli stessi motori dell'event log; misurato se con pochi dati il processo ricostruito migliora (è un'ipotesi: vale anche la risposta «no») | da fare |
| 3 | CORE-M11 Costrutti BPMN | Stiamo rappresentando bene il processo? | solo dove il limite attuale rende sbagliata un'analisi o una simulazione, con la prova di quale e di quanto | da fare |
| 4 | CORE-M9 Previsioni sui casi aperti | Quali casi supereranno la scadenza? | durata residua con intervallo; batte la media semplice su mesi mai visti; sotto i dati sufficienti non prevede e lo dice | da fare |

Per ogni blocco: unità, integrazione con PostgreSQL vero, API fra interfaccia e server, sicurezza e isolamento fra aziende, code e worker,
persistenza dopo il riavvio, latenza e disponibilità sotto carico, percorso intero nel browser. Poi CI verde e unione.

## Prove, da M0 a M7

| | Unità | Integrazione e API | Interfaccia | Casi generati |
| --- | --- | --- | --- | --- |
| M0 | `test_eventlog_import.py`, `test_timings.py` | `test_eventlog_api.py`, `test_large_logs.py` | `EventLogPanel.test.tsx` | `test_secret.py` |
| M1 | `test_split.py`, `test_discovery.py` | `test_split_api.py` | `DrawingStep.test.tsx` | `test_secret.py` |
| M2 | `test_rules.py`, `test_published_reference.py` | `test_compliance_api.py` | `RulesStep.test.tsx`, `ruleView.test.ts` | `test_secret.py` |
| M3 | `test_timings.py` | `test_eventlog_api.py` | `SegmentTimes.test.tsx` | `test_secret.py` |
| M4, M5 | `test_documents.py`, `test_amounts.py` | `test_documents_api.py` | `DocumentsStep.test.tsx` | `test_secret.py` |
| M6 | `test_diagnostics.py` | `test_eventlog_load.py` | `LogDiagnostics.test.tsx` | `test_secret.py` |
| M7 | `test_simulation_batch.py`, `test_drawing_effects.py` | `test_simulation_ir_contract.py` | `TaskBatch.ui.test.tsx` | — |

Comuni a tutti i blocchi, a ogni modifica:

- **dal browser a Postgres**, nessuna rete simulata: `e2e-fullstack/event-log.spec.ts`, da M0 a M7 su un processo che non è un acquisto;
- **sicurezza**: `tests/server/test_eventlog_security.py`, ogni rotta senza accesso, con l'id di un'altra azienda, con testo ostile;
- **carico**: `tests/server/test_eventlog_load.py`, più aziende insieme con risposte note; in grande, `scripts/load_test/eventlog.py`;
- **prestazioni**: `docs/load-test/README.md`.

### CORE-M1 con il metodo adattivo della PR #299

BPI 2019 intero, stesse schermate, prima e dopo (2026-12-24). Segue più casi, ma il disegno è meno preciso e crearlo costa 2,5 volte tanto.

| Gruppo | Casi | Aderenza prima → ora | Precision prima → ora |
| --- | --- | --- | --- |
| 3-way, fattura prima · Standard | 220.180 | 72% → 82% | 1,000 → 0,917 |
| Consignment · Standard | 14.498 | 81% → 81% | 0,994 → 1,000 |
| 3-way, fattura dopo · Standard | 14.077 | 55% → 83% | 0,363 → 0,282 |
| 2-way · Framework | 1.044 | 96% → 90% | 0,845 → 0,752 |

Gli altri tre gruppi (829, 611, 494 casi) hanno ora precision 0,391, 0,240 e 0,128. I 7 processi si creano in 258 s, prima 105 s.

## Rifarlo su un altro processo

Stesso percorso, nessuna modifica al codice. `scripts/benchmark_core_any_process.mjs` lo fa fare a **due persone insieme** su ogni file e
confronta le schermate; intanto carica il file due volte, crea il processo da due schede, salva due volte la regola.
Su quattro processi (rimborsi assicurativi, crediti universitari, richieste di prestito BPI 2012, ordini cliente): nessuna differenza,
nessun doppione (`bench-core/any-process.json`). Un log a oggetti si indica con il tipo da cui guardarlo, per esempio `ordini.json#orders`
(`bench-oc/any-process.json`).

```bash
node scripts/benchmark_core_any_process.mjs --file <file.csv> --file <altro.csv> --out <cartella>
```

Richieste uguali nello stesso istante, difetti trovati e corretti:

| Richiesta | Prima | Ora |
| --- | --- | --- |
| stesso processo creato da due schede | due processi | uno, anche fra server diversi |
| stessa simulazione inviata più volte | due o tre simulazioni | una; vale anche per un invio entro tre secondi |
| stessa regola salvata due volte | regola ripetuta | una, con avviso |
| analisi rimpiazzata da una nuova | la vecchia poteva sovrascriverla | il risultato vecchio non si scrive |
| analisi in attesa quando il processo di calcolo cade | falliva anche lei | riparte da sola |

## Quando un blocco è finito

Nessun nome di attività o documento nel motore, contratti generici, scelta accessibile al consulente, prove su **almeno due
domini**, risultati tracciabili fino alle righe, correttezza e scala misurate, dati mancanti dichiarati. Più le tre prove della MATRICE.

## Cosa dicono i dati (2026-12-24, dataset intero, MD5 verificato)

**1. Le regole del vincitore si riproducono: 16 su 16**, violazioni e percentuali, senza nessun filtro sui casi.

Dal 2026-12-24 le dà anche **il motore di DeliR**, con le regole che un consulente compone dalle scelte: stessi casi
su 16 regole su 16, tenendo tutte le righe. Dove due passi hanno la stessa ora DeliR non indovina l'ordine: 71 esiti
«non si può sapere» in tutto, al massimo 58 su una regola.

**2. Togliere le righe uguali non è neutro.** DeliR ne esclude 132.748. Senza di loro coincidono 9 regole su 16: cambiano la
3, 4, 5, 6, 11, 13 e 15. Gli autori le hanno quindi tenute. 120.846 sono «Record Service Entry Sheet» e 10.981 «Record Goods Receipt».
Il file non dice se siano copie o registrazioni distinte fatte nello stesso minuto: ora lo decide il consulente («Mantieni tutte le righe»).
Il predefinito resta l'esclusione. I numeri di `benchmark-bpic2019.md` sono calcolati così e restano validi con quella scelta.

**3. Il report conta violazioni, non casi.** 6.135 pagamenti senza consegna è la somma delle regole 1, 4, 9 e 13; i casi sono 5.362.
Nelle conclusioni gli sblocchi sono 54.534, ma la sua tabella 2 dà 101 + 54.532 = 54.633.

**4. I tempi si riproducono solo in parte.** Il report dà giorni interi e non dice come tratta più eventi uguali nello stesso caso.
Qui: dal primo evento al primo successivo, casi con date fra gennaio 2018 e gennaio 2019.

| Gruppo | Tempo | Report, media / mediana | Trovato |
| --- | --- | --- | --- |
| fattura prima, non EC | ordine → consegna | 15 / 10 | 15,3 / 9,8 |
| fattura prima, non EC | registrazione → pagamento | 49 / 42 | 49,2 / 43,0 |
| fattura prima, non EC | emissione → registrazione | 20 / 9 | 17,8 / 9,3 |
| fattura prima, non EC | consegna → pagamento | 63 / 56 | 66,0 / 63,0 |
| fattura prima, EC | ordine → consegna | 13 / 7 | 16,5 / 7,0 |
| conto deposito | ordine → consegna | 20 / 16 | 23,6 / 20,0 |

Molti valori alti del report sono multipli di 7: forse lo strumento arrotonda alle settimane. È un'ipotesi, da chiarire in CORE-M3.

**5. Gli importi di questo dataset non bastano per i vincoli economici.** Ogni evento porta il valore della riga d'ordine, non quello
del documento. In 247.102 casi su 251.734 è lo stesso su tutti gli eventi. Nei 6.565 casi con più pagamenti gli importi dei
pagamenti non differiscono **mai**; nei 9.642 con più fatture, in 252. Quindi CORE-M4 e CORE-M5 si dimostrano su dati con
abbinamenti noti; qui si può solo dichiarare «possibile», non «verificato».

## Ripetere la prova

```bash
uv run python scripts/fetch_datasets.py bpic2019
```

```bash
uv run python -m scripts.published_reference docs/vpt/bench-storico/bpic2019.json <percorso>/BPI_Challenge_2019.xes
```

```bash
uv run python -m scripts.published_reference_delir docs/vpt/bench-storico/bpic2019.json <percorso>/BPI_Challenge_2019.xes
```

La seconda prova usa il motore di DeliR e dura circa due minuti e mezzo. Il risultato della prima, con commit, MD5 e macchina, va in `bench-storico/bpic2019.result.json`. Un altro studio è un altro file di configurazione.
La libreria degli autori (github.com/bptlab/bpic19) non ha licenza: consultata per capire la definizione delle regole, nessun codice copiato.
