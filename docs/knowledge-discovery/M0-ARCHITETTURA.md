# KD-M0: punto di partenza

Lettura del repository al 2026-12-25. Nessun file di prodotto cambiato.

## Versioni analizzate

| Cosa | Ramo | Commit |
| --- | --- | --- |
| Prodotto | `main` | `05fc9fd2` |
| Miner del concorso | `claude/amazing-cerf-r1fvwc`, 59 commit avanti e 28 indietro; la PR #299 è già unita, i 59 commit no | `10529f20` |
| Esperimento sulle interviste | `claude/prova-miner-interviste` | `31a31bbd` |

**L'esperimento si riproduce.** Rilanciato sui due miner, tutte le celle della tabella coincidono con quelle dichiarate. Mancano nel
ramo i BPMN prodotti (solo due immagini): i numeri si rigenerano in 13 secondi con `prova.py`.

## Le due pipeline

```
DESCRITTO                                                      OSSERVATO
fonte (intervista, documento)                                  log (CSV, XES, OCEL)
  │ evidence/documents.py, canonical.py   porzioni ancorate      │ eventlog/mapping.py, objects.py
  ▼                                                              ▼
claim ── evidence/claims.py [LLM], reconcile.py [LLM]          varianti: sequenza di passi → numero di casi
  │ (registro delle fonti; NON alimenta il piano)                │ discovery.Follows: chi segue chi
  ▼                                                              ▼
estrazione PER FONTE ── build_process_understanding [LLM]      discover_adaptive / discover_balanced
  │ agents/process_synthesis.py                                  │ albero di Block
  ▼                                                              ▼
fusione ── process_plan.merge (codice)                         drawing.plan_of ──► ProcessUnderstanding
consolidamento ── plan_consolidation [LLM + codice]                              │
coerenza ── plan_coherence (codice), plan_structure [LLM]                        │
  ▼                                                                              ▼
ProcessUnderstanding ───────────► bpmn/compiler.build_bpmn_semantic_model ► validation, soundness ► serializer ► Canvas
  ▲                                                                                                      │
  └── conformance_audit [LLM] rilegge disegno e fonti, repair_plan_from_audit ◄──────────────────────────┘
```

Le due strade si incontrano in `ProcessUnderstanding`. Il punto d'innesto esiste quindi già: `drawing.plan_of(Block)`.

## Chi decide la struttura, oggi

| Elemento | Descritto | Osservato |
| --- | --- | --- |
| Sequenze | LLM (`flow_edges`, `main_success_path`); il codice riordina i percorsi parziali (`derive_path_order`) | `in_order` |
| Gateway e tipo | LLM (`decisions.gateway_type`) | `alternatives` → XOR, `_independent` → AND |
| Parallelismi | LLM, solo se la fonte dice «insieme»; il compilatore aggiunge il join | prova statistica sui due ordini |
| Loop | LLM (`loops`); il compilatore chiude il giro (`_add_loop_flows`) | `_single`, `_path`, giri interi nel ramo PDC |
| Opzionali | nessun campo dedicato: diventano rami o si perdono | quota di casi senza il passo |
| Dipendenze lontane | nessun campo | `habits` (fuori dal disegno) |
| Eccezioni | LLM (`exceptions`) → eventi di bordo del compilatore | non esistono: sono varianti rare |
| Oggetti | LLM (`data_objects`) | `objects.py`, dal file |
| Attori e corsie | LLM, poi `plan_coherence.one_company`, `bpmn/topology.py`, `plan_structure` | risorse, fuori dal disegno |
| Legami fra processi | consulente (`process_handoffs`), `bpmn/boundaries.py` | `linked.py` |

**L'asimmetria.** Nel percorso osservato ogni gateway nasce da una prova. In quello descritto nasce dalla risposta del modello, e
nessun componente controlla che la struttura rispetti insieme tutti i vincoli raccontati. Tre conseguenze nel codice:

1. L'ordine raccontato diventa subito un arco «subito dopo». «A viene prima di B» e «B segue immediatamente A» non si distinguono.
2. `ProcessFlowEdge` non dice se il legame è dichiarato, dedotto o contraddetto. `certainty` esiste solo su regole ed esiti.
3. I claim con ancora verificata (`evidence/claims.py`) e il piano sono due letture LLM separate delle stesse fonti: non si incrociano.

## Il miner: cosa si riusa senza un log

| Componente | Bisogno | Riuso con sole evidenze |
| --- | --- | --- |
| `discovery.Block`, `tidy` | nessuno | **sì**: è la forma della struttura |
| `drawing.plan_of` | solo `Block`; stampa quote di casi | **sì**, senza le quote |
| `discovery.Follows` | relazioni; i conteggi sono pesi | **sì**, riempito da vincoli invece che da tracce |
| `alternatives`, `in_order` | solo il grafo | **sì**, provato il 2026-12-26; ma `alternatives` non distingue scelta e parallelo: lo dicono le prove ([ROADMAP](./ROADMAP.md)) |
| `_together`, `_repeating` | solo il grafo, ma vogliono visti entrambi gli ordini | **in parte**: chi racconta non elenca gli ordini |
| `alignment.Corrections`, `paths.Paths` | un `Block` e una sequenza | **sì**: dicono se un racconto sta nel disegno |
| `split_choice`, `split_order`, `split_together` | tracce | **solo** per i racconti che sono tracce |
| `touch_up` | un `Block` e una misura | **sì**, con la misura sui vincoli |
| `adaptive._independent`, `_evidence_of_order` | frequenze | **no**: con peso 1 per racconto la prova non ha senso |
| `adaptive._best_share`, `trial`, `habits`, `balance` | centinaia di casi | **no** |
| ramo PDC: `roles`, `passes`, `combinations`, `unfinished`, `ordered`, `refine` | frequenze o casi tenuti da parte | **no**; `verdicts` (ammissibilità) **sì** |

Conclusione: la parte statistica del miner decide sulle frequenze, che un racconto non ha. La parte strutturale non ne ha bisogno. Un
secondo miner non serve; serve una sorgente diversa per le relazioni e un modo di dire «non determinato». È l'ipotesi di KD-M5.

Il ramo PDC cambia `plan_of` e `discover_adaptive` senza cambiarne la firma: l'innesto resta valido quando sarà unito.

## Compilatore

`compiler.py` (2.297 righe) legge un piano con percorso principale e percorsi alternativi, oppure in modo «grafo» (`graph_mode.py`) quando
il piano porta tutti gli archi. Nell'esperimento 53 passi su 174 spariscono dal disegno di oggi: sono nel piano, ma nessun percorso li
raggiunge. È un difetto della ricongiunzione, non del modello linguistico, e va misurato da solo (B0 contro B1).

## Misura già presente

`tests/evals/graph_metrics.py` (confronto con un riferimento scritto a mano), `bef4llm.py` (39 metriche del framework pubblicato),
`bpmn_equivalence.py` (uguaglianza strutturale), `backend/bpmn/soundness.py`, `omg_conformance.py`. Mancano: comportamento, dataset
esterni, divisioni, confronto con i lavori pubblicati. KDB (KD-M2) aggiunge questo e riusa il resto.
