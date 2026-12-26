# Object-Centric: prove

## Regressione, a ogni PR

| Che cosa protegge | Prova | Dove gira |
| --- | --- | --- |
| Risposte dei dieci motori sul log del repository | `tests/eventlog/test_case_baseline.py` | CI |
| Risposte su BPI 2017 e BPI 2019 interi | `scripts/case_baseline.py check docs/vpt/bench-oc/bpic2017.json` (e `bpic2019.json`) | a mano, prima di unire una milestone |
| Conteggi dei log a oggetti | `tests/eventlog/test_ocel_reference.py`; `scripts/ocel_reference.py measure --all` | CI; a mano |
| Disegno sul Process Discovery Contest | `scripts/benchmark_pdc.py run` e `compare` con `bench-pdc/pdc*.json` | a mano, se cambia il disegno |
| Le 16 regole pubblicate | `tests/eventlog/test_published_reference.py`; `scripts/published_reference_delir.py` | CI; a mano |
| Conformità contro PM4Py | `tests/eventlog/pm4py_reference.json` | CI |
| Log con risposta nota, generati a caso | `test_secret.py` | CI |
| Rotte senza accesso, altra azienda, testo ostile | `tests/server/test_eventlog_security.py` | CI |
| Più aziende insieme | `tests/server/test_eventlog_load.py` | CI |
| Dal browser a Postgres | `e2e-fullstack/event-log.spec.ts` | CI |
| Dataset: licenza, MD5, uso | `tests/simulation/test_dataset_manifest.py` | CI |

Le prove della CI non provano i log interi: per questo `check` a mano è obbligatorio, e il suo esito si scrive nel `LOG.md`.

## Prove nuove per milestone

Le sette prove di chiusura della [roadmap](./CORE-OC-ROADMAP.md) valgono per tutte, comprese persistenza e più consulenti insieme. La tabella
dice che cosa si aggiunge milestone per milestone; un trattino indica che bastano quelle.

| | Unità | Integrazione e API | Sicurezza | Interfaccia | Riferimento indipendente |
| --- | --- | --- | --- | --- | --- |
| M1 | integrità, cardinalità, proiezioni contate a mano, casi generati | migrazione, rilettura identica | RLS fra clienti sulle tabelle nuove | oggetti collegati, desktop e mobile | `ocel_reference.py` |
| M2 | tre formati, ciclo di vita, stesso istante, doppioni, id mancanti | andata e ritorno OCEL | file ostili: XML con entità, SQLite manomesso, JSON enorme | caricamento e mapping | esempio e vincoli della specifica, PM4Py fuori dal prodotto |
| M3 | chiavi composte, N:M, conflitti, ambiguità | conferma e rifiuto salvati | id di un'altra azienda | legami da confermare | legami scritti nel file, nascosti al motore |
| M4 | dichiarato contro osservato, nomi unificati, scelte tolte e rimesse | dalla fonte al concetto, storia e cancellazione | fonti e scelte di un altro cliente, nomi ostili | contraddizioni, correzioni, dati che arrivano dopo | casi con verità a parte (`concept_truth.py`) |
| M5 | conti a mano, dodici log casuali, passi saltati insieme | il ciclo di vita diventa un processo, il caso cambia, più consulenti insieme | log di un altro cliente, nomi ostili nel BPMN | `lifecycles.spec.ts`, desktop e mobile | PM4Py, ocpa, `ocel_reference.py` |
| M6 | conti a mano, 250 log casuali, violazioni inserite | dalla frase alla violazione e alle prove, sei colleghi sulle stesse regole | log di un altro cliente, regole ostili | `object-rules.spec.ts`, desktop e mobile, due consulenti | SQL (`object_rules_reference.py`) |
| M7 | conti a mano, 300 log casuali, un evento contato una volta, parità con i KPI | orario, conclusioni e SLA salvati sul processo, letture mentre un altro salva | log di un altro cliente, orari impossibili | `object-performance.spec.ts`, desktop e mobile, due consulenti | SQL (`performance_reference.py`), ocpa |
| M7, seconda parte | cambiamenti di sei specie datati e nominati, volumi che crescono, casi aperti, durata oltre l'osservazione, esecutori contati a mano | tipi di esecutore salvati sul processo, due salvataggi insieme | log di un altro cliente, tipi e date impossibili | `changes-over-time.spec.ts`, desktop e mobile, due consulenti | 72 log con cambiamenti noti, SQL (`change_reference.py`) |
| M8 | ogni specie di anomalia con il suo evento, casi aperti, causa e caratteristica che l'accompagna, log senza niente da dire | regole e conclusioni salvate, letture mentre altri salvano | log di un altro cliente, scelte impossibili | `anomalies-causes.spec.ts`, desktop e mobile, due consulenti; «associata», mai «causa» | anomalie inserite in log generati e veri, SQL (`anomaly_reference.py`) |
| M9 | stesso seme, stesso risultato | — | limiti di calcolo | — | SimOC |
| M10 | nessun dato futuro nelle colonne | — | — | incertezza mostrata | separazione degli autori |
| M11 | totali che quadrano | — | — | — | SQL |
| M12 | — | carico | isolamento | desktop, mobile, consulente | Kubernetes, aperto una volta |
