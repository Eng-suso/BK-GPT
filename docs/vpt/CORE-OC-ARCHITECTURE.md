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
| Parole di dominio nel motore | `documents.py` (`_KIND_WORDS`, `_CANCEL_WORDS`), esempi nel prompt di `rule_language.py` | fuori dal motore in OC-M3 |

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
| `documents.py` | Estendi | M3 | l'abbinamento diventa scoperta di legami; le parole di dominio diventano configurazione |
| `amounts.py` | Riusa | M3, M11 | non conosce il dominio e dichiara le ambiguità |
| `links.py`, `process_links.py` | Estendi | M3 | i codici comuni fra due log diventano legami fra oggetti |
| `export.py` | Estendi | M2 | OCEL 2.0 in uscita |
| `measured.py`, `fidelity.py`, `validation.py`, `synthetic.py` | Riusa | M9 | per tipo di oggetto |
| `simulation/engine`, adattatore Prosimos | Riusa | M9 | si cambia solo con prove |
| API `eventlog.py`, `compliance.py` | Estendi | M1–M6 | un parametro «dal punto di vista di»; stesse risposte se manca |
| `EventLogPanel.tsx` e passi, `SourceUploadDialog.tsx` | Estendi | M2, M5 | scelta del punto di vista; colonne riconosciute come oggetti |
| `eventLogMapping.ts`, `eventLogIntake.ts` | Estendi | M2 | bozza con più entità invece del solo `caseId` |
| `ProcessPassages.tsx`, `processLinks.ts` | Riusa | M5 | i passaggi confermati fra processi (ADR-002) |
| `kg_entity`, `kg_relation`, `kg_claim`, `catalog.py`, `entity_resolution.py` | Estendi | M4 | tipo di oggetto, cardinalità, ciclo di vita; validità nel tempo |
| `process_understanding.py` | Estendi | M4 | `ProcessDataObject` e `multiplicity` dicono già che cosa scorre e quante volte |
| Fonti, evidenze, RAG, confini per cliente | Riusa | M4 | prove e frasi citate |
| `scripts/core_flat_logs.py` | Sostituisci | M2 | la proiezione vera |
| `backend/financial` (PR #305, non unita) | Riusa | M11 | non si scrive un secondo motore economico |

## 3. Che cosa manca davvero

1. Il ciclo di vita: il mapping conosce solo inizio e fine. Su BPI 2017 esclude 598.734 righe su 1.202.267 (sospensioni, riprese, assegnazioni) e
   altre 86.365 come inizi senza fine. Lo dice, ma i tempi di attesa e di lavoro ne risentono. È il primo lavoro di OC-M2.
2. Il formato: nessun OCEL in entrata o in uscita.
3. La dimensione: 200 MB per un CSV e 25 MB per un XES. BPI 2019 intero (728 MB) si misura con gli stessi motori, ma fuori dal caricamento.
4. I legami nel tempo: né il log né il grafo li datano.

## 4. Che cosa non cambia mai

Isolamento per cliente con RLS, processo isolato per leggere i file, risposte ripetibili dallo stesso file, numeri con la loro origine
(dichiarato, osservato, dedotto, simulato), nessuna riga scartata senza dirlo.
