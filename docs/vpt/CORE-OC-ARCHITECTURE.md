# Object-Centric: com'è fatto oggi e che cosa cambia

Audit di OC-M0, commit `b5122a4f`, aggiornato alla PR #302 (`aca73d69`), 2026-12-24. Decisioni: [ADR-003](../architecture/adr-003-object-centric-log.md).
Milestone: [`CORE-OC-ROADMAP.md`](./CORE-OC-ROADMAP.md).

## 1. Da dove passa il caso

```
file CSV/XES ─ readers ─► Table ─ mapping(case_id obbligatorio) ─► EventLog(CanonicalEvent.case_id)
                            │                                          │
                            │  cella: table.rows[source_row - 2]       │  EventLog.cases()
                            ▼                                          ▼
              diagnosi, documenti, regole,            kpi, confronti, tempi, disegno, conformità, regole,
              confronti, dettaglio del caso           documenti, diagnosi, divisione, export, validazione
                                                                       │
                                            API /event-logs ◄──────────┴──► parametri misurati ─► simulazione
```

| Dipendenza | Dove | Peso |
| --- | --- | --- |
| Un caso per evento | `eventlog/model.py` (`CanonicalEvent.case_id`) | è il modello: si cambia qui |
| Colonna del caso obbligatoria | `eventlog/mapping.py` (19 righe), `eventLogMapping.ts` | il mapping impara tipi di oggetto e ruoli |
| Raggruppamento per caso | `EventLog.cases()`, usato da quasi tutti i motori | la proiezione lo riempie: i motori non cambiano |
| Cella del file dalla riga dell'evento | `comparisons`, `diagnostics`, `documents`, `rules`, `questions`, `links` | un solo punto di lettura, fornito dalla proiezione |
| Log sotto un processo | `workspace_event_logs.process_id` | ADR-003 D4 |
| Caso nella simulazione | `simulation/engine` (`LogEvent.case_id`), `horizon`, `sla`, `log_processor` | fino a OC-M9 resta: un modello, un flusso di arrivi |
| Parole di dominio nel motore | fuori da OC-M3: `eventlog/vocabulary.json`. Restano gli esempi nel prompt di `rule_language.py` | si tolgono in OC-M6, con le nuove forme di regola |

## 2. Inventario dei componenti

**Riusa**: non cambia. **Estendi**: stesso componente, nuova capacità. **Sostituisci**: il vecchio percorso si elimina.

| Componente | Classe | Milestone | Che cosa |
| --- | --- | --- | --- |
| `model.py` | Estendi | M1 | log a oggetti e proiezione; `EventLog` resta la vista |
| `readers.py` | Estendi | M2 | OCEL 2.0 JSON, XML, SQLite; più tabelle collegate; stesso processo isolato |
| `mapping.py` | Estendi | M1, M2 | tipi, ruoli, attributi, legami; ciclo di vita completo |
| `workbench.py`, `questions.py`, `jobs.py` | Estendi | M1 | la domanda dice da quale tipo di oggetto si guarda |
| `service.py`, `storage.py` | Estendi | M1, M2 | log del progetto, versione della lettura, legami confermati |
| `kpi.py`, `comparisons.py`, `timings.py`, `periods.py`, `coverage.py` | Riusa | M7 | sulle proiezioni; i tempi fra oggetti sono misure nuove accanto |
| `diagnostics.py` | Estendi | M7, M8 | tempi di sincronizzazione; associazioni con tasso di falsi allarmi |
| `discovery.py`, `adaptive.py`, `balance.py`, `habits.py`, `paths.py`, `touch_up.py`, `trial.py`, `drawing.py` | Riusa | M5 | un disegno per tipo di oggetto |
| `split.py`, `drawn_processes.py` | Estendi | M5 | un processo per tipo di oggetto oltre che per gruppo |
| `conformance.py`, `alignment.py`, `bpmn_match.py` | Riusa | M5, M6 | per tipo di oggetto; lavorano su varianti, non sul significato del caso |
| `rules.py`, `compliance.py` | Estendi | M6 | regole fra oggetti e di cardinalità; le 16 di BPI 2019 restano |
| `rule_language.py` | Estendi | M6 | nuove forme di regola; esempi senza dominio |
| `relations.py`, `codes.py` | Nuovi | M3 | chiavi e legami fra tabelle dai valori; una regola sola per dire quando due codici sono lo stesso |
| `linked_tables.py` | Estendi | M3 | codice di due colonne, tabelle di sole corrispondenze (molti a molti), date incoerenti contate |
| `documents.py` | Estendi | M3 | stessa regola per i codici; le parole del settore in `vocabulary.json` |
| `amounts.py` | Estendi | M3, M11 | certo solo ciò che vale in ogni modo di far tornare i conti, anche mescolando i versi |
| `links.py`, `process_links.py` | Riusa | M3 | fra log di processi diversi; la regola sui codici è quella di `codes.py` |
| `export.py` | Estendi | M2 | OCEL 2.0 in uscita |
| `measured.py`, `fidelity.py`, `validation.py`, `synthetic.py` | Riusa | M9 | per tipo di oggetto |
| `simulation/engine`, adattatore Prosimos | Riusa | M9 | si cambia solo con prove |
| API `eventlog.py`, `compliance.py` | Estendi | M1–M6 | un parametro «dal punto di vista di»; stesse risposte se manca |
| `EventLogPanel.tsx` e passi, `SourceUploadDialog.tsx` | Estendi | M2, M5 | scelta del punto di vista; colonne riconosciute come oggetti |
| `eventLogMapping.ts`, `eventLogIntake.ts` | Estendi | M2 | bozza con più entità invece del solo `caseId` |
| `ProcessPassages.tsx`, `processLinks.ts` | Riusa | M5 | i passaggi confermati fra processi (ADR-002) |
| `kg_claim` | Esteso in M4 | M4 | la colonna `concepts` porta i fatti che la frase dice: oggetti, relazioni, cardinalità, stati, regole. Le scelte del consulente sono sue affermazioni |
| `kg_entity`, `kg_relation`, `catalog.py`, `entity_resolution.py` | Riusa | — | restano per la ricerca nel grafo. Il modello a oggetti non ci scrive: § 5 |
| `process_understanding.py` | Riusa | — | riguarda un processo solo, il modello a oggetti tutto il progetto. `ProcessDataObject` e `multiplicity` dicono già che cosa scorre e quante volte |
| Fonti, evidenze, RAG, confini per cliente | Riusa | M4 | prove e frasi citate |
| appiattimento a mano di due OCEL | Eliminato in M2 | — | lo sostituisce la proiezione vera |
| `backend/financial` (PR #305, non unita) | Riusa | M11 | non si scrive un secondo motore economico |

## 3. Che cosa manca davvero

1. Il ciclo di vita: fatto in OC-M2 (`lifecycle.py`). Sospensioni, riprese, annullamenti e attività mai iniziate si leggono e si contano.
2. Il formato: fatto in OC-M2. OCEL 2.0 in entrata e in uscita (`ocel*.py`), più tabelle collegate (`linked_tables.py`).
3. La dimensione: 200 MB per ogni log OCEL caricato. BPI 2017 e BPI 2019 interi in OCEL (2,4 e 3,5 GB) si misurano con gli stessi motori, ma fuori dal
   caricamento.
4. I legami nel tempo: né il log né il grafo li datano.

## 4. Che cosa non cambia mai

Isolamento per cliente con RLS, processo isolato per leggere i file, risposte ripetibili dallo stesso file, numeri con la loro origine
(dichiarato, osservato, dedotto, simulato), nessuna riga scartata senza dirlo.

## 5. Il modello a oggetti dichiarato (OC-M4)

```
interviste, documenti ─► kg_claim (frase, citazione, fonte) ─ reading.py ─► kg_claim.concepts
consulente ─► kg_claim (created_by = 'consultant') ──────────────┐             │
                                                                 ▼             ▼
event log ─ seen_objects.py ─► comparison.py ◄── model.py (ricomposto a ogni lettura) ─► scheda «Modello a oggetti»
```

- **Un posto solo.** Un fatto sta accanto alla frase che lo prova: se la fonte si cancella o si rilegge, il fatto la segue. Il modello non si salva,
  quindi non può restare indietro. `kg_entity` e `kg_relation` non hanno un verso con la cardinalità né la frase di ogni affermazione: scriverci
  avrebbe creato una seconda copia da tenere allineata.
- **Niente senza una frase.** Il modello linguistico propone; il codice scarta ogni nome che la frase non contiene (`reading.py`).
- **Il consulente prevale.** La sua scelta copre le fonti, che restano visibili accanto; la precedente resta nella storia. Se un collega ha cambiato lo
  stesso punto, il server risponde 409.
- **I dati si contano, non si interpretano.** Un legame conta se il file lo scrive, o se due codici soli stanno nella stessa riga. «Più di uno» mai visto
  si dice, ma non è una contraddizione.
- I nomi del cliente restano in Postgres: a Neo4j non arrivano né i fatti né le scelte tolte.

## 6. Un ciclo di vita per tipo di oggetto (OC-M5)

```
log a oggetti ─► seen_from (il mapping con quel tipo come caso) ─► apply_mapping ─► sketch, draw ─► BPMN del tipo
                                                                       └─► eventi, oggetti per evento, percorsi distinti ─► attività condivise
```

**Che cosa si è confrontato.**

| Approccio | Che cosa dà | Che cosa manca | Uso in DeliR |
| --- | --- | --- | --- |
| [Object-Centric Directly-Follows Graph](https://arxiv.org/abs/2010.02047) | per tipo: attività, passaggi, inizi e fini | non dice che cosa è scelta e che cosa è parallelo | i conteggi: sono uguali a quelli di PM4Py |
| [Object-Centric Petri Net](https://arxiv.org/abs/2010.02047) | una rete per tipo, unite sulle attività con lo stesso nome; archi variabili per «più oggetti insieme» | la rete unita non ha una forma BPMN | la struttura: un disegno per tipo, le attività condivise come punti di sincronizzazione |
| [Multiple Viewpoint Models](https://arxiv.org/abs/2001.02562) | da un punto di vista, un log classico | un punto di vista alla volta perde eventi o li ripete | la vista di ogni tipo; ciò che si perde è contato |
| Inductive Miner per tipo (è ciò che usa PM4Py per la rete a oggetti) | blocchi sempre corretti | disegni poco precisi quando i percorsi sono molti | resta uno dei metodi provati dal disegno bilanciato (`balance.py`) |

**Decisioni.**

- **Il ciclo di vita di un tipo è, per definizione, il log aperto da quel tipo.** Stesse esclusioni, stesso disegno, stessi numeri. Nessun secondo motore.
- **Nessun BPMN unico.** Ordini, articoli e pacchi in un disegno solo ripetono eventi, ne perdono o inventano un ordine. L'attività condivisa sta nel
  disegno di ogni tipo, e da lì si passa a quello degli altri. L'ordine fra cicli di vita diversi non si disegna, perché i dati non lo dicono.
- **Un ciclo di vita diventa un processo** con il suo BPMN e i soli eventi dei suoi oggetti. Il processo ricorda di quale oggetto è, anche se poi il
  consulente cambia l'oggetto da analizzare.
- **Il disegno ha un tempo massimo.** Con casi da migliaia di passi i ritocchi si fermano prima (`_TOUCH_UP_EVENTS`).
- **I passi che si saltano sempre insieme** sono un pezzo facoltativo solo (`skipped.py`).
- Un oggetto aggiunto da una colonna a un file che dichiara i suoi oggetti non ha un ciclo di vita, e la schermata lo dice.

## 7. Le regole fra oggetti (OC-M6)

```
regola (object_type, linked) ─► seen_from: il log aperto da quel tipo ─► le otto forme di rules.py
                                                                      └─► object_rules.py + linked_objects.py ─► forme fra oggetti
interviste, documenti ─► modello a oggetti ─► declared.py ─► regole proposte, con la frase ─► consulente ─► regole del processo
```

- **Un motore solo.** Una regola parla di un tipo di oggetto, e ogni oggetto ha un esito solo. Il log si apre da quel tipo come nei cicli di vita, quindi
  le otto forme di prima valgono per ogni tipo. Una regola senza oggetto passa dal codice di prima.
- **Fra oggetti collegati**: precedenza, attività successiva entro un termine, persone diverse, attività incompatibili, attività vietata in uno stato.
  Le prime due chiedono tutti gli oggetti collegati o almeno uno. Forme nuove: numero di oggetti collegati, attività svolta con tutti insieme, importo
  contro la somma dei collegati.
- **Quali oggetti sono collegati** lo decide `linked_objects.py`, uno solo per regole e modello dichiarato: i legami scritti nel file, altrimenti gli eventi
  che toccano un solo oggetto di uno dei due tipi. Se in un evento resta un oggetto senza spiegazione, tutti quelli che potrebbero essergli legati sono
  «non determinabili»: un esito già certo resta, uno che dipende dal legame no.
- **Mai collegati nei dati** non vuol dire violazione: la regola si dichiara non verificabile.
- **La prova** è la riga del file, più gli oggetti collegati che decidono, ognuno con i suoi eventi. La frase della fonte sta sulla regola solo se la
  regola viene da quella frase.
- **La simulazione** segue un caso solo: una regola fra oggetti lì è «non simulabile», e lo dice.

**Alternativa scartata**: gli allineamenti fra log e rete a oggetti ([2305.05113](https://arxiv.org/abs/2305.05113)). Dicono quanto un'esecuzione si
allontana da un disegno, con tempi che gli autori segnalano alti; non dicono quale regola del cliente è violata né da quale evento.

## 8. I tempi a oggetti (OC-M7, prima parte)

```
log ─► object_rules.Views: il log aperto da ogni tipo ─► performance.py ─► tempi per tipo, volumi, attese fra oggetti, lavoro, risorse
                                                     └─► linked_objects.py ─► delays: tempi fra oggetti collegati
regole del processo (conclusioni, orario, SLA «completed_within») ─► gli stessi conti, uguali per tutti i consulenti
```

- **Le definizioni sono quelle di OPerA** ([2204.10662](https://arxiv.org/abs/2204.10662)): un oggetto è pronto quando finisce il suo evento precedente; la
  sincronizzazione va dal primo oggetto pronto all'ultimo; la raccolta è lo stesso fra oggetti di un tipo. In più, per ogni tipo, quanto arriva dopo tutti
  gli altri.
- **Un evento è un lavoro solo.** Le ore si sommano per evento, mai per oggetto. Il report dice quante ripetizioni avrebbe aggiunto un conto per oggetto.
- **Ogni tempo ha una base**: misurato, dedotto o non misurabile. Senza gli inizi, attesa e lavorazione non si separano e non diventano zero.
- **Le ore di una persona** si contano su tutto il log e non dipendono dagli oggetti scelti. L'utilizzo chiede un orario dichiarato, che si salva sul processo.
- **Lo SLA di un tipo è una regola**: forma `completed_within`, stesso motore, stessa prova, stessa schermata dei casi. Un oggetto aperto già oltre il limite
  è in ritardo; uno aperto entro il limite è «non determinabile».
- **Chi accompagna il processo non lo attraversa**: clienti, materiali e persone presenti per almeno metà del periodo, con attività ripetute, restano fuori dalla
  selezione iniziale. Il consulente può aggiungerli.
- **Con un oggetto solo** i numeri sono quelli di `kpi.py` e `comparisons.py`.

## 9. I cambiamenti nel tempo (OC-M7, seconda parte)

```
object_rules.Views ─► changes.py ─► segni di ogni oggetto ─► quando cambia, che cosa cambia, due periodi a confronto
colonna dell'esecutore + tipi dichiarati (rules_json) ─► performers.py ─► volumi, tempi, passaggi di consegna, andamento ─► anche un segno di changes.py
```

- **Ogni oggetto si guarda per lo stesso tempo**, dall'inizio: quanto basta a nove conclusi su dieci, al massimo un terzo del log. Chi è iniziato da meno resta fuori
  e la schermata dice quanti sono. Senza, un ordine di ieri sembrerebbe un ordine che non si incassa più.
- **I segni di un oggetto**: attività, ripetizioni, passaggi, attese, durata, quanti oggetti collegati, chi ci ha lavorato. Le percentuali valgono «entro» quel tempo.
- **Un cambiamento** è un punto in cui un segno si sposta più di quanto succede mescolando il log a blocchi di almeno un giorno, tolto il giorno della settimana, e di
  almeno 5 punti. Il seme è fisso: stesso log, stessa risposta.
- **Un'estrazione per data** mostra gli oggetti già in corso dal loro primo evento dopo il taglio. Se le prime attività sono insolite, quel tratto non si confronta.
- **Due periodi**: ogni differenza ha l'intervallo al 95% ed è sostenuta dai dati solo se supera quelle che si trovano rimescolando i due periodi.
- **Una durata mediana oltre il tempo di osservazione** non è una misura: si dice «oltre».
- **Il tipo di esecutore non si deduce.** Viene da una colonna o dal consulente, si salva sul processo e vale per ogni suo log. Il nome che lo suggerisce è una proposta. Un
  evento di esecutori di tipi diversi resta «non determinato», e ogni evento sta in un tipo solo.

## 10. Anomalie e possibili cause (OC-M8)

```
object_rules.Views ─► anomalies.py ─► oggetti rari, con motivo, rarità ed evento
esito scelto (durata, attività, regola salvata, anomalia) + Views ─► associations.py ─► possibili cause | associate per un altro motivo
```

- **Raro, non sbagliato.** Un motivo si segnala se lo hanno meno del 2% degli oggetti, con il 95% di confidenza: con pochi oggetti non si segnala niente. Ogni motivo porta quanti fanno
  così, fra quanti, e la riga del file.
- **Un oggetto aperto non «salta».** Ciò che manca si guarda solo negli oggetti conclusi e visti dall'inizio.
- **Un'attesa è anomala** oltre 2,2 volte la distanza fra il 75% e il 95% delle attese uguali, sui logaritmi, sopra il 95%. Una soglia sulla media la sposterebbero le anomalie stesse.
- **Associata** vuol dire: la differenza fra chi ha la caratteristica e chi no supera il caso, contando quante se ne sono guardate (Holm), ed è di almeno 5 punti.
- **Possibile causa** vuol dire: compare prima dell'esito in almeno nove oggetti su dieci, e la differenza resta a parità delle altre (Mantel-Haenszel). Se viene prima di quella
  che la spiega, può agire attraverso di lei: resta fra le possibili e lo dice.
- **Ciò che segue l'esito, o di cui non si sa quando**, è una possibile conseguenza. Due caratteristiche degli stessi oggetti sono una riga sola.
- **Il prodotto non dice mai «causa»**: dice «associata» o «possibile causa», e ricorda che ciò che il log non registra non si può escludere.
