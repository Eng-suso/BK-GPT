# DeliR Verified Process Twin — piano operativo

Questo file è il punto di partenza di ogni sessione che lavora sul VPT. La
strategia (tesi, ipotesi, architettura, letteratura) sta nel doc
[DeliR Verified Process Twin — Product & Research Master Plan V2](https://claude.ai/artifact/YDeL5nCYLmkDet5UwPjfbU);
qui ci sono i blocchi da eseguire, la meta di ognuno e come si misura. Dataset e repository
di ricerca aggiuntivi: [`RESEARCH_RADAR.md`](./RESEARCH_RADAR.md). Lo stato
delle voci SIM è in [`../simulation-plan.md`](../simulation-plan.md), i dataset in
[`../../datasets/README.md`](../../datasets/README.md).

## Come si lavora

Le regole complete sono in [`WORKFLOW.md`](./WORKFLOW.md). In breve:

1. leggi [`HANDOFF.md`](./HANDOFF.md), questo file e le ultime voci di [`LOG.md`](./LOG.md);
2. prendi un punto `da fare` con dipendenze chiuse e mettilo `in corso`;
3. itera finché il comando di misura raggiunge la meta, aggiornando `HANDOFF.md` a ogni misura;
4. test, e gate UX con screenshot se il punto tocca ciò che il cliente vede;
5. PR con commit piccoli, CI verde, merge su `main`, branch allineato;
6. punto `fatto`, `HANDOFF.md` riscritto, voce in `LOG.md`, sessione chiusa.

La meta non si abbassa per chiudere. Le mete marcate *proposta* vanno confermate da
Sohayb. Regola di prodotto: DeliR mangia la complessità del cliente.

Binari: **Prod** = serve per vendere in sicurezza; **Ric** = ricerca, vantaggio
tecnologico; **PV** = validazione con i clienti. Un risultato di ricerca non
diventa automaticamente una funzione di prodotto.

## UX-SIM — continuità del lavoro (2026-12-13, in corso)

Sul branch `codex/simulation-consultant-flow` verificare su desktop e mobile la richiesta agli specialisti, l’alternativa con risorsa AI, il passaggio di una simulazione completata alla consegna e la ripresa della misura. Verificare anche la scelta sul cruscotto cliente e l’isolamento dei processi. Questa integrazione non chiude VPT-09 né le misure scientifiche S1–S5.

## Blocchi

Stato: `da fare` · `in corso` · `bloccato` · `fatto`.

### V0 — Fondamenta

| Blocco | Branch | Binario | Meta | Misura | Dipende da | Stato |
| --- | --- | --- | --- | --- | --- | --- |
| B0 parità del motore | `fix/sim-engine-parity` | Prod | Nessun run `completed` senza KPI; runner con token, limiti, scadenza | test del runner e della coda in CI | — | fatto (2026-11-23) |
| D0 dataset nel repo | `claude/funny-babbage-cw4b84` | Prod | Tutti i dataset nel manifest; ogni dataset scaricabile verifica l'MD5 | `uv run python scripts/fetch_datasets.py verify` e `fetch --all` | — | fatto (2026-11-23) |
| B1a import Prosimos lato server | `feat/sim-prosimos-import` | Prod | 19/19 scenari di `datasets/extraneous-delays/inputs` importati nell'IR, metadati SIMOD compresi; ricompilati, ritrovano gli stessi parametri (durate per risorsa, probabilità, arrivi, calendari, organici, costi, attese); ogni differenza dichiarata nel report d'import | `uv run pytest --noconftest tests/simulation/test_prosimos_import.py` | — | fatto (2026-11-24) |
| B1b import dal frontend tramite il server | `feat/sim-prosimos-import-ui` | Prod | Uno scenario che l'editor non sa rappresentare (oggi tutti quelli SIMOD) si importa dal server e si simula così com'è; il report d'import si legge in linguaggio di business; gate UX | `tests/simulation/test_prosimos_import_api.py` + e2e + gate UX | B1a | fatto (2026-11-24) |
| SEC-ADMIN admin implicito | `ccr-9b6e10c9-jmjsbm` | Prod | Fuori da dev/local/test, senza `DELIR_ADMIN_TOKEN` nessun client è amministratore e le cancellazioni rispondono 403 | `tests/server/test_app.py` | — | fatto (2026-11-24) |
| CAL-01 calendari probabilistici (FUZZY) di SIMOD | `feat/sim-fuzzy-calendars` | Prod | Uno scenario SIMOD con calendari FUZZY si importa senza perdere la disponibilità probabilistica delle risorse, si ricompila identico e gira sul runner Prosimos 2.1; nessun rifiuto per FUZZY | test di import e round trip su uno scenario FUZZY scoperto da SIMOD sul dataset + run sul runner | B1a | fatto (2026-11-24) |
| IMP-01 avviso sugli arrivi troncati | `feat/sim-import-expon-warning` | Prod | Importando uno scenario con arrivi `expon` la cui media è vicina al massimo (Prosimos 2.1 li tronca: arrivi più fitti e code più lunghe del log), DeliR avvisa il consulente in linguaggio di business, con cosa cambia e cosa fare; lo scenario resta com'era. Avvisano le 4 varianti di Procure_to_Pay, nessuno dei 15 altri scenari di `datasets/extraneous-delays/inputs`; gate UX | test di import sui 19 scenari + e2e + gate UX | B1a | fatto (2026-11-24, #185): 4/4 Procure_to_Pay avvisano, 0/15 altri; e2e 4/4, screenshot in `docs/vpt/ux/imp-01/` |
| SEC-01 episodi per spazio di lavoro | `claude/gifted-mayer-5dtcja` | Prod | Due account: lettura, ricerca, modifica e cancellazione incrociate degli episodi bloccate, dallo store, dai tool dell'agente e dal database (RLS) | `uv run pytest tests/memory/test_episodic_tenant_isolation.py tests/memory/test_evidence_scope_refusal.py tests/workspace/test_episode_tenant_migration.py` | — | fatto (2026-12-22), PR #259 |
| SEC-02…05 accesso, checkpoint, cancellazione, token | `claude/gifted-mayer-5dtcja` | Prod | La produzione non parte con il token condiviso; ogni spazio ha la sua memoria dell'agente; cancellare una chat, un processo, un progetto o un cliente toglie anche i checkpoint; nessun token nel bundle | `uv run pytest tests/chat/test_chat_erasure.py tests/server/test_startup_guard.py` e `npx vitest run src/lib/http.test.ts` | SEC-01 | su `main` (2026-12-22, PR #260) |
| SEC-06 il database separa gli spazi | `claude/gifted-mayer-5dtcja` | Prod | Una query senza filtro vede solo le righe di chi la fa; una connessione senza proprietario non ne vede nessuna; ogni tabella con `tenant_id` ha la policy | `uv run pytest tests/workspace/test_workspace_rls.py` | SEC-01 | su `main` (2026-12-22, PR #262) |
| SEC-11 ogni password in un solo servizio | `claude/gifted-mayer-5dtcja` | Prod | L'app non ha le password di `delir_migrator` e `delir_worker`; vede solo le proprie code, mai i payload; nessuna tabella canonical leggibile dall'app senza RLS | `uv run pytest tests/memory/test_app_queue_views.py tests/server/test_canonical_worker.py tests/server/test_prod_compose.py tests/server/test_backup_restore.py` | SEC-06 | su `main` (2026-12-22, PR #265) |
| SEC-13, 14, 28, 30 e cancellazione completa | `claude/gifted-mayer-5dtcja` | Prod | Due account non leggono mai la memoria l'uno dell'altro; l'app non può togliere la RLS del workspace; di un'intervista eliminata non resta testo in memoria, Mem0, code, grafo e Fonti | `uv run pytest tests/evidence/test_episode_delete_erases_evidence.py tests/evals/l0_deterministic/test_recall_two_accounts.py tests/workspace/test_workspace_app_role.py` | SEC-11 | su `main` (2026-12-22, PR #267) |
| SEC-17 file caricati | `claude/gifted-mayer-5dtcja` | Prod | Un file costruito per esaurire la memoria, rinominato o rovinato si rifiuta con un motivo e l'app resta in piedi; file onesti fino a 150.000 celle o 25 MB di log si leggono | `uv run pytest tests/evidence/test_untrusted_files.py tests/server/test_prod_compose.py` e `npx playwright test e2e/client-page.spec.ts` | SEC-11 | su `main` (2026-12-22, PR #270) |
| SEC-18 link del cliente | `claude/gifted-mayer-5dtcja` | Prod | Dal link escono solo le parti che la pagina mostra; vale 30 giorni, si disattiva, uno solo attivo | `uv run pytest tests/workspace/test_owner_dashboard.py` e `npx playwright test e2e/process-handover.spec.ts` | SEC-17 | su `main` (2026-12-22, PR #272) |
| SEC-21 container e supply chain | `claude/gifted-mayer-5dtcja` | Prod | Impronte fisse, nessun container con privilegi, chi apre i file non raggiunge niente, scansione in CI | `ops/container_check.sh` e `uv run pytest tests/server/test_prod_compose.py tests/evidence/test_reader_service.py` | SEC-17 | su `main` (2026-12-22, PR #273) |
| SEC-25 invii, log e tracing | `claude/gifted-mayer-5dtcja` | Prod | Nessun testo dei clienti nei log, ogni client dove dice il registro, nessuna uscita fuori dal varco | `ops/container_check.sh` e `uv run pytest tests/server/test_private_logs.py tests/server/test_egress_gate.py tests/llm/test_egress.py` | SEC-21 | su `main` (2026-12-23, PR #277) |
| SEC-26 abuso e limiti | `claude/gifted-mayer-5dtcja` | Prod | Un account o un indirizzo non ferma il servizio agli altri: ritmo, posti insieme, spazio e code hanno un tetto per account | `uv run pytest tests/server/test_rate_limits.py tests/llm/test_spend_cap.py tests/simulation/test_simulation_queue.py` | SEC-25 | su `main` (PR #280) |
| SEC-27 sessione | `claude/gifted-mayer-5dtcja` | Prod | Dopo l'uscita un token copiato non apre niente; un computer lasciato aperto si chiude dopo un'ora | `uv run pytest tests/server/test_login_sessions.py` e `npm run test:e2e:auth` | SEC-26 | su `main` (2026-12-23, PR #282) |
| Prova con due account | `claude/gifted-mayer-5dtcja` | Prod | Con ogni rotta dell'app e con gli id di un altro, un account non legge, non cambia e non scopre niente | `uv run pytest tests/server/test_two_accounts_every_route.py` e `npm run test:e2e:auth` | SEC-27 | fatto, su `main` (PR #285) |
| SEC-15 cancella solo la persona | `claude/gifted-mayer-5dtcja` | Prod | Un turno che chiama ogni tool con ogni conferma inventata non elimina niente; la persona elimina dalla chat esattamente l'elenco mostrato | `uv run pytest tests/chat/test_person_confirmed_deletion.py tests/memory/test_memory_lifecycle.py` e `npx playwright test e2e/consulting-chat.spec.ts` | SEC-02…05 | su `main` (2026-12-22, PR #261) |
| SEC review: 27 controlli a PASS | un branch per blocco, vedi `HANDOFF.md` § SEC | Prod | Ogni controllo SEC-01…27 PASS con la sua prova (decisione di Sohayb, 2026-12-22) | tabella in `HANDOFF.md` § SEC | SEC-19, 20, 22, 23, 24 chiedono la VM e i contratti: Sohayb | in corso |
| Track B isolamento tenant | vedi `docs/deployment-and-tenancy.md` | Prod | Test cross-tenant su API, worker, memoria e checkpoint verdi | suite cross-tenant | VM e dominio: Sohayb li sblocca (deciso il 2026-11-24) | bloccato |

### UX — Leggibilità (regola: mangiare la complessità)

| Blocco | Branch | Binario | Meta | Misura | Dipende da | Stato |
| --- | --- | --- | --- | --- | --- | --- |
| LOG-01 tempi e doppioni dei log importati | `claude/sweet-hopper-l0d8xk` | Prod | Un tempo che il log non registra è "Non misurabile", mai zero; nessuna riga diversa tolta senza la scelta del consulente; i log con inizio e fine danno gli stessi numeri di prima | `uv run pytest tests/eventlog` e `e2e/simulation-eventlog.spec.ts` | — | fatto (PR #263) |
| LOG-02 quanto pesano i passi fuori dal disegno | `claude/sweet-hopper-l0d8xk` | Prod | Per ogni passo reale assente dal disegno il consulente vede la durata tipica dei casi conclusi con e senza; sotto 10 casi per parte nessun confronto | `uv run pytest tests/eventlog` e `e2e/simulation-eventlog.spec.ts` | LOG-01 | fatto 2026-12-22 (PR #266) |
| UX-KPI analisi sulla tela come domande | `claude/sweet-hopper-l0d8xk` | Prod | Il consulente sceglie una domanda e DeliR sceglie grafico, unità e assi; obiettivo con esito; termine tecnico e metodo di calcolo sempre a un passo; vale per ogni processo | `npx vitest run src/features/process/simulation` e `e2e/simulation-workspace.spec.ts` | LOG-02 | fatto (PR #268) |
| BENCH-01 benchmark pubblico BPIC 2019 | `claude/sweet-hopper-l0d8xk` | Prod | Percorso intero dalle schermate del prodotto; ogni valore letto a schermo uguale a un calcolo indipendente; limiti e assenze dichiarati | `node scripts/benchmark_bpic2019_screen.mjs` e `python scripts/benchmark_bpic2019.py compare` | UX-KPI | fatto (PR #269) |
| MATRICE-BPIC19 (M1-M7) | un branch per blocco | Prod | Le righe di `MATRICE-BPIC19.md` ottenute dalle schermate e uguali al calcolo indipendente; il ROI del cliente solo con un cliente vero | `docs/vpt/MATRICE-BPIC19.md` | BENCH-01 | M1-M5 e M7 fatti (187/187, 4 disegni su 4 uguali a PM4Py, 47/47 sui documenti, 42/42 sui passaggi fra processi, To-Be uguale al calcolo indipendente); poi F1-F3 (riga sotto), M6; 13 verdi, 2 mancanti |
| CORE-M0…M8 motori generici | `claude/happy-carson-5hj02b` | Prod | Le analisi del vincitore BPI 2019 riprodotte con motori senza nomi di dominio, poi superate; ogni motore provato su almeno due domini | `CORE-ROADMAP.md` | MATRICE-BPIC19 | M0-M7 fatti e misurati dalle schermate (2026-12-24, PR #301); M8 richiede un consulente vero |
| CORE-OC (OC-M0…M12) log a oggetti | un branch per milestone | Prod | Da un caso solo a oggetti collegati, un modello canonico solo, stesse risposte sulle viste equivalenti | `CORE-OC-ROADMAP.md`, `scripts/case_baseline.py check` | CORE-M0…M8 | OC-M0 e OC-M1 fatte 2026-12-24 (audit e baseline; log a oggetti, oggetti collegati); OC-M2 fatta 2026-12-25 (OCEL 2.0, tabelle collegate, ciclo di vita); Excel, compressione e file fino a 1 GB 2026-12-25 (`docs/launch/benchmark-file-grandi.md`); OC-M3 fatta 2026-12-25 (legami fra tabelle trovati e misurati, quelli dubbi al consulente); OC-M4 costruita 2026-12-25 (modello a oggetti da interviste e documenti, confrontato con i dati), aperta la misura con il modello vero; OC-M5 fatta 2026-12-25 (un ciclo di vita per tipo di oggetto, attività condivise, stessi conteggi di PM4Py); OC-M6 fatta 2026-12-25 (regole fra oggetti collegati, stesse violazioni di una seconda versione in SQL, fonte su ogni regola); OC-M7 prima parte 2026-12-26 (tempi, SLA e attese di ogni tipo di oggetto, utilizzo delle risorse, stessi numeri di una seconda versione in SQL); OC-M7 seconda parte 2026-12-26 (quando e che cosa cambia nel processo, due periodi a confronto, lavoro di persone, bot e AI); OC-M8 fatta 2026-12-26 (oggetti anomali con il motivo e la rarità, possibili cause di un esito separate da ciò che è solo associato); prossima OC-M9 |
| ARCH-02 processi collegati (F0-F3) | `claude/charming-curie-n0h52e` | Prod | F0: due attività omonime hanno KPI distinti e un disegno con un processo richiamato si salva. F1-F3: le condizioni del § 5 dell'ADR | `docs/architecture/adr-002-process-hierarchy.md` | F1-F3 dopo M7 | F0 fatto 2026-12-23 (PR #288); F1 fatto 2026-12-23 (PR #293); divisione di un processo grande fatta 2026-12-24 (ADR § 9); F2 fatto 2026-12-24 (ADR § 10); F3 fatto 2026-12-24 (ADR § 11) |
| SIM-PRE simulazione precompilata | `claude/sweet-hopper-l0d8xk` | Prod | Dal caricamento delle interviste al primo risultato utile in meno di 10 minuti, senza compilare campi a mano; una modifica del consulente non viene mai sovrascritta; nessuna funzione tolta | misura sul percorso vero, `tests/simulation/test_parameter_proposals.py`, `e2e/simulation-parameter-review.spec.ts` | Prima di F2 (Sohayb, 2026-12-24) | Punti 1, 2 e 3 costruiti 2026-12-24 (revisione, event log dalle Fonti, dichiarato e misurato, PR #298); manca la prova col modello vero con il tempo del percorso |
| CANVAS-FASI processi grandi letti a fasi | `claude/sleepy-galileo-g7a3l5` | Prod | La dimensione di ciò che si legge non cresce con le interviste: sopra 30 elementi vista d'insieme e un foglio per fase, corsie per ruolo; stesse fonti, stesso disegno | `pytest tests/bpmn/test_process_phases.py tests/plan tests/conformance/test_same_sources_same_drawing.py` e `e2e/process-phases.spec.ts` | — | fatto (PR #290); manca la prova con il modello vero |
| UX-01 reale contro simulato leggibile | `fix/ux-real-vs-simulated` | Prod | Nel percorso ordinario nessun termine tecnico (IC 95%, P50/P90, 2-grammi, warm-up, errore assoluto medio, "repliche" al plurale con 1): ognuno diventa una frase o va nei dettagli per specialisti; plurali corretti; su mobile il pannello si legge senza scorrere oltre il canvas; gate UX superato | screenshot in `docs/vpt/ux/complete-only-log/` come "prima", nuovi screenshot desktop e mobile, prova del consulente | — | fatto (2026-11-24, #173) |
| UX-02 leggibilità di canvas ed Event log | `feat/simulation-canvas-eventlog` | Prod | Event log leggibile a piena larghezza e con BPMN affiancato, KPI con gerarchia e replay sulla freccia anche nei gruppi numerosi | `e2e/simulation-eventlog.spec.ts`, test mirati in `e2e/simulation-workspace.spec.ts` e schermate in `ux/canvas-controls/`, `ux/canvas-kpi/`, `ux/event-log-layout/`, `ux/kpi-trends/` | UX-01 | verificato in ambiente di sviluppo |

### V1 — Misura

| Blocco | Branch | Binario | Meta | Misura | Dipende da | Stato |
| --- | --- | --- | --- | --- | --- | --- |
| B2 harness di valutazione | `feat/sim-eval-harness` | Ric | (1) Riproducibile: con lo stesso seed i 19 scenari danno lo stesso `baseline.json`, bit per bit. (2) Allineato al paper sui 3 log reali (AcademicCredentials, BPIC 2012 W, BPIC 2017 W): lo scenario SIMOD simulato così com'è sullo stack reale (import, database, coda, runner Prosimos 2.1) e confrontato con il log di test, con lo stesso numero di repliche del paper; per RED, AED e W1 del cycle time la differenza fra la nostra media e la riga `original` di `paper-results` è minore della somma dei due intervalli di confidenza. Ogni metrica fuori resta aperta finché la causa non è trovata e corretta o spiegata con una prova in `LOG.md`. (3) Baseline sui 16 sintetici: W1, NGD, RED, AED, CED, CAR con i loro intervalli, riferimento per B3 e B5 | il comando dell'harness, consegna di B2, su `scripts/vpt_stack.sh`; metriche calcolate come `log-distance-measures` 2.2 (la libreria del paper), confrontate con `datasets/extraneous-delays/paper-results` | B1 | fatto (2026-11-24): riproducibile bit per bit, 9/9 metriche dentro sui 3 reali, baseline dei 16 sintetici in `tests/simulation/benchmark/b2/` |
| SIM-36 baseline pubblica | `feat/sim-benchmark-baseline` | Ric | Baseline "B = A" misurata su BPIC 2012 e BPIC 2013 e salvata | `run_baseline.py bpic2012`, `run_baseline.py bpic2013_incidents` | D0 | fatto (2026-11-24, #178): metriche di B2 con IC 95% in `tests/simulation/benchmark/sim36/` |
| SIM-36b baseline sui log train/test | `feat/sim-benchmark-train-test` | Ric | "B = A" (impara dal train, prevede il test) misurata sui 3 log reali del paper (AcademicCredentials, BPIC 2012 W, BPIC 2017 W) con le metriche, le repliche e il formato di B2, salvata nel repo con il comando per rifarla; BPIC 2013 incidents marcato nel benchmark come non adatto al confronto A→B (è una foto degli incidenti aperti: con ogni taglio B è troncato al 100%) | `run_baseline.py` sui 3 log train/test | SIM-36 | fatto (2026-11-24): W1 28,8 / 28,1 / 30,6 h; contro SIMOD di B2 "B = A" vince 17/18 confronti; `tests/simulation/benchmark/sim36/` |
| VPT-10 regimi stazionari | `feat/sim-steady-state` | Ric | Ogni riga del benchmark riporta il regime di A e di B; errore riportato anche solo sulle coppie nello stesso regime | campo `regime` in `baseline.json` | B2 | da fare |

### P0 — Programma di ricerca (Master Plan V2, decisione di Sohayb del 2026-11-24)

Prima protocollo, audit e G3b; nessun candidato si implementa prima. Ogni punto qui sotto
ha criteri quantitativi, test riproducibili, dipendenze e condizioni di go/no-go scritti
prima della misura. Le mete marcate *proposta* vanno confermate da Sohayb.

| Blocco | Branch | Binario | Meta | Misura | Dipende da | Stato |
| --- | --- | --- | --- | --- | --- | --- |
| LIC-01 audit delle licenze (P0) | `chore/license-audit` | Prod | Inventario di ogni componente di simulazione e discovery con versione e commit effettivamente in uso (Prosimos 2.1.0 nel runner, SIMOD, pm4py, …) e di tutte le dipendenze transitive dei venv del runner, del backend e della discovery; per ognuna licenza, compatibilità con un prodotto commerciale chiuso e strada (sostituzione o implementazione indipendente); nessun contatto con i titolari del codice (*proposta*) | report generato da uno script ripetibile, rivisto da Sohayb | — | in revisione (2026-12-16): report e script pronti, manca la rilettura di Sohayb; `docs/vpt/lic-01/` |
| PROTO-01 protocollo sperimentale (P0) | `docs/vpt-protocol` | Ric | `docs/vpt/PROTOCOL.md`: log divisi in osservabilità completa, parziale e sintetici con verità nota; per ogni log e metrica, identificabile oppure NOT VALIDATED con il motivo; nessun log escluso (BPIC 2013 resta, con le metriche non identificabili dichiarate); log holdout indipendenti scelti e congelati per hash prima di G3b; divisione train / validazione / test; budget di calcolo; modello di go/no-go per componente (confermata da Sohayb il 2026-11-25) | il documento + un test che fallisce se il codice di selezione legge un log holdout | — | fatto (2026-11-25, #190): 6 holdout congelati per hash, guardia e test 124/124, identificabilità dei 25 log di sviluppo |
| G3b benchmark dei motori scientifici (P0) | `spike/sim-g3b-ablation` | Ric | Sui log del protocollo, holdout esclusi: "B = A", SIMOD, SIMOD con ritardi estranei, ProSiT, AgentSimulator, SIMOD con arrivi AT-KDE e ablazione per componente; metriche di B2 con IC 95% più tempo di discovery, tempo di simulazione e picco di memoria; codice esterno solo nell'ambiente di ricerca, mai nel prodotto finché LIC-01 non lo ammette (*proposta*) | harness B2 | PROTO-01 | fatto (2026-11-26, #195): 25 log × 2 fasi × 9 configurazioni, 12/12 schede NO-GO; `tests/simulation/benchmark/g3b/` |
| VAL-01 validazione formale all'import (P0) | `feat/sim-formal-validation` | Prod | All'import nessun deadlock né livelock, terminazione raggiungibile da ogni stato, probabilità di uscita da ogni ciclo maggiore di zero e numero atteso di ripetizioni finito; lo scenario SIMOD di AcademicCredentials con il ciclo a uscita 0 (G3) è rifiutato; i 19 scenari di `datasets/extraneous-delays/inputs` e gli scenari SIMOD validi di G3 passano; il messaggio dice in linguaggio di business cosa non torna; gate UX (meta confermata da Sohayb il 2026-11-25) | test sull'IR + e2e + gate UX | — | fatto (2026-11-25, #189): 19/19 dataset e 8/8 G3 validi passano, AcademicCredentials `_diff`/`_fuzz` rifiutati; verifica anche al run; e2e 6/6, screenshot in `docs/vpt/ux/val-01/` |
| ENG-01 Simulation Engine Interface (P0) | `feat/sim-engine-interface` | Prod | Fra l'IR e il motore una sola interfaccia (valida, compila, esegue, annulla, risultati); Prosimos è un adattatore e nessun modulo fuori dall'adattatore lo importa (regola ast-grep bloccante); canvas, agenti, API pubbliche e modelli invariati: suite `tests/simulation` ed e2e verdi senza modificarli (confermata da Sohayb il 2026-11-25) | regola ast-grep + suite | — | fatto (2026-11-25): regola bloccante a 0 rilievi, `tests/simulation` invariati e verdi, harness B2 identico bit per bit |
| ENG-02 motore di esecuzione proprio o alternativa permissiva (P1, dopo l'MVP) | `feat/sim-native-engine` | Prod | Prosimos resta il motore per l'MVP e i test con le aziende; dopo l'MVP si sostituisce: dopo LIC-01, scelta scritta fra un motore con licenza permissiva e un motore nativo; il motore scelto sta sull'IR, dietro ENG-01, con le metriche di B2 entro gli IC di Prosimos sui 19 scenari (*proposta*) | harness B2 sui due motori | LIC-01, ENG-01 | da fare |
| PERF-01 benchmark computazionale (P1) | `spike/sim-perf-benchmark` | Ric | Per ogni configurazione di G3b: tempo di discovery, tempo di simulazione, picco di memoria e scalabilità (1.000, 10.000, 100.000 casi, fino a BPIC 2019 intero), riportati accanto alla fedeltà (*proposta*) | script di misura | G3b | fatto (2026-12-17): `tests/simulation/benchmark/perf01/`, da 10.000 casi tutti gli strumenti esterni fuori budget di memoria |
| CF-01 validazione controfattuale (P3) | `spike/sim-counterfactual` | Ric | Su sintetici con verità nota e interventi noti (risorse ±30%, arrivi +20%, un'attività tolta), l'IC 95% della variazione prevista dei KPI contiene quella vera in almeno il 90% dei casi; in più si riportano ampiezza media dell'intervallo, errore puntuale sul Δ KPI, bias, direzione dell'effetto corretta e classi della verità con la quota di inconclusivi, al margine δ provvisorio dell'1% e in sensibilità a 0,5%, 2%, 5% (PROTOCOL.md §11), su GT-01, SimBank e ProCause (*proposta*; la validità reale richiede i pilot PV) | harness B2 sui sintetici con interventi | PROTO-01, B3, GT-01 | da fare |

### R — Research Radar (decisione di Sohayb del 2026-11-25)

Più dati e più processi indipendenti per il miglior simulatore e predittore. Catalogo, regole,
Ground Truth Benchmark e scorecard in [`RESEARCH_RADAR.md`](./RESEARCH_RADAR.md); voci del
manifest con `"collection": "radar"`. Il radar è una collezione separata: i 6 holdout di
PROTO-01 restano congelati e non si toccano.

| Blocco | Branch | Binario | Meta | Misura | Dipende da | Stato |
| --- | --- | --- | --- | --- | --- | --- |
| RAD-00 radar nel manifest | `claude/delir-dataset-research-1a7xd5` | Ric | 21 dataset e 12 repository di ricerca nel manifest con URL e MD5 o commit, scaricati e verificati; `fetch --all` invariato, il radar con `fetch --collection radar` | `fetch_datasets.py fetch --collection radar` + `tests/simulation/test_dataset_manifest.py` | D0 | fatto (2026-11-25) |
| RAD-01 inventario e deduplica | `chore/radar-inventory` | Ric | Per ogni log del radar: casi, eventi, attività, periodo, risorse, inizio e fine presenti, osservabilità; ogni file confrontato per hash e per nome con i log di sviluppo e holdout, sovrapposizioni dichiarate; nessun holdout aperto (la guardia resta attiva) (*proposta*) | script ripetibile → `tests/simulation/benchmark/radar/inventory.md` | RAD-00 | fatto (2026-11-25, #194, `claude/vpt-radar-inventory-j14bbw`): 33/33 voci, 2.205 log, 8 file con i nomi del primo set e 34 del secondo marcati e mai aperti, sovrapposizioni dichiarate in PROTOCOL.md §10 |
| PROTO-02 seconda collezione e protocollo corretto | `docs/vpt-protocol-2` | Ric | `PROTOCOL.md` dichiara per ogni log del radar: sviluppo, nuovo holdout o escluso, con il motivo; un secondo set di holdout indipendenti congelato per hash prima di usarlo; aggiunti i confronti appaiati accanto agli IC non sovrapposti e le metriche di CF-01 (ampiezza, errore puntuale, direzione), senza modificare il benchmark congelato (*proposta*) | il documento + estensione di `test_protocol.py` | RAD-01 | fatto (2026-11-25, #194): ruolo di ogni voce nel §10, secondo set congelato (`24974f9b…`: CallCenter, Road Traffic Fines), confronti appaiati, capacità e due livelli di separazione (§0), CF-01 con classi e margine provvisorio dell'1% (§11), 42 test nuovi; confermato da Sohayb |
| RAD-02 generalizzazione cross-industry | `spike/sim-g3b-radar` | Ric | Sui log di sviluppo di PROTO-02 (procurement, assistenza, sanità, pubblica amministrazione): "B = A" e le configurazioni di G3b con le metriche di B2 e IC 95%, risultato per settore; nessun settore lasciato fuori senza motivo scritto; alla fine, una volta, il secondo set di holdout (PROTOCOL.md §10) (*proposta*) | harness B2 | G3b, PROTO-02 | da fare |
| ANA-01 verità analitica del motore | `feat/sim-analytic-truth` | Ric → Prod | Su M/M/1, M/M/c e una rete di Jackson il simulatore riproduce tempo medio in coda, in sistema e utilizzo della formula entro 3 errori standard Monte Carlo, su Prosimos e su ogni motore di ENG-02; QueueSim come comparatore indipendente (*proposta*) | `tests/simulation/benchmark/analytic/` | — | fatto (2026-12-17, PR #246): 34 misure su 34 entro 3 SE su Prosimos e QueueSim; i motori di ENG-02 si aggiungono a `run.py` |
| GT-01 DeliR Ground Truth Benchmark | `feat/sim-ground-truth` | Ric | Generatore indipendente dal motore di DeliR (SimPy) con le 8 dimensioni del radar; almeno 50 aziende sintetiche × 3 interventi con To-Be nascosto; almeno 2 generatori non derivati da Prosimos (SimBank, Declare); cause delle attese e parametri veri salvati; scenari di sviluppo separati da scenari riservati alla validazione finale, congelati per hash prima dell'uso (PROTOCOL.md §0, §10) (*proposta*) | test del generatore + manifest dei casi | PROTO-02 | fatto (2026-12-18): 64 aziende x 3 interventi, SimPy + Declare + SimBank, 26 finali congelate in `protocol/gt01.lock.json` |
| DRIFT-01 benchmark del drift | `spike/sim-drift-benchmark` | Ric | Su `existential-drifts`, `cdrift-set` e `cdlg-drift-val` con `cdrift-evaluation`: F1 del rilevamento con tolleranza dichiarata, ritardo medio, falsi allarmi per 1.000 casi; baseline pubblicate riprodotte prima di misurare DeliR (*proposta*) | script dello spike | PROTO-02 | fatto (2026-12-18) |
| OC-01 simulazione object-centric | `spike/sim-ocel-simulation` | Ric | Con SimOC sugli OCEL del radar: perdita della simulazione appiattita contro quella object-centric, misurata con le metriche di B2 per tipo di oggetto; decisione scritta (*proposta*) | script dello spike | VPT-07 | assorbito in OC-M9 (`CORE-OC-ROADMAP.md`) |

### V2 — Twin dai dati

| Blocco | Branch | Binario | Meta | Misura | Dipende da | Stato |
| --- | --- | --- | --- | --- | --- | --- |
| G3 spike SIMOD | `spike/sim-simod-discovery` | Ric | SIMOD scopre i 3 log reali dal train, valutati sul test; lo scenario prodotto si importa in DeliR; decisione G3 scritta in `LOG.md` | harness B2 sugli scenari SIMOD | B1, B2 | fatto (2026-11-24): SIMOD sì a condizioni, vedi `LOG.md` |
| B3 discovery dei parametri (SIM-16) | `feat/sim-discovery-core` | Ric → Prod | Sui sintetici: probabilità dei gateway entro ±0,05 e media delle durate entro ±10% della verità; sui 3 log reali train/test il twin scoperto dal train batte "B = A" di SIM-36b su W1 del cycle time, RED e AED, con intervalli al 95% che non si sovrappongono (H1); e batte SIMOD con ritardi estranei su AED (requisito spostato qui da B3.1 il 2026-11-27, decisione di Sohayb) | harness B2 + baseline SIM-36b | G3b, B3.1-B3.3 | da fare |
| B3.1 arrivi non stazionari (P1) | `feat/sim-discovery-arrivals` | Ric → Prod | Il componente degli arrivi batte gli arrivi di SIMOD (`simod_extr`) su CAR (vince sulla maggioranza dei log dove è identificabile, non perde su nessuno) e **non peggiora AED** (non perde su nessun log), prima sulla validazione e poi sul test, con IC 95% separati; guardie W1, NGD, RED, CED; go/no-go scritto prima. Meta cambiata da Sohayb il 2026-11-27 (prima: "batte su CAR e AED"): AED dipende anche da attese, percorso e durate, e il requisito "vince su AED" passa al twin intero (B3) | harness B2 | G3b | in corso (2026-11-27, `claude/sleepy-dijkstra-3m7c5n`): schede C1-C3 e cambio di meta in `LOG.md` |
| B3.2 discovery delle attese (P1) | `feat/sim-discovery-waiting` | Ric → Prod | Le attese si attribuiscono alla causa (indisponibilità, congestione, sospensioni, batching, ritardi esterni); sui sintetici con verità nota la causa giusta in almeno il 90% delle attese; sui reali batte SIMOD con ritardi estranei su W1 e RED (*proposta*) | harness B2 | G3b | chiuso NO-GO sui reali (2026-12-17, decisione di Sohayb): sintetici GO (95,0% val, 95,65% test); reali NO-GO anche con la validazione su casi completi del §5 (schede 4 e 5: l'attribuzione arriva solo alla pari con SIMOD); la meta non è stata abbassata, voci del 2026-12-15, 2026-12-16 e 2026-12-17 di LOG.md |
| B3.3 control flow sound (P1) | `feat/sim-discovery-control-flow` | Ric → Prod | Ogni modello scoperto supera VAL-01; fedeltà sui percorsi (NGD) pari o migliore di SIMOD sui log del protocollo (*proposta*) | harness B2 + VAL-01 | G3b, VAL-01 | sospeso NO-GO (2026-12-17): schede 1-3 NO-GO in validazione (la 3 senza sconfitte su NGD, perde le guardie AED e CED per i tempi della base); si rimisura `b33_m2n` sugli arrivi di B3.1 quando chiude GO (decisione di Sohayb) |
| B3.4 risorse sensibili al contesto (P2) | `feat/sim-discovery-resources` | Ric → Prod | Assegnazione e durate dipendenti dal contesto battono le risorse di SIMOD su W1 e RED dove G3b mostra che le risorse contano (*proposta*) | harness B2 | B3.1-B3.3 | da fare |
| SEL-01 Automatic Model Selection (P2) | `feat/sim-model-selection` | Ric | Per ogni processo la configurazione si sceglie da sola sulla validazione; sui log holdout la scelta sta nell'IC della migliore configurazione a posteriori in almeno l'80% dei log (*proposta*) | harness B2 sui log holdout | B3 | da fare |
| VPT-08 traccia di derivazione | `feat/sim-derivation-trace` | Prod | 100% dei parametri non Manual risale al passaggio esatto della fonte o all'osservazione | test sul contratto dei candidati | B3 | da fare |
| B4 checklist del twin (SIM-18) | `feat/sim-discovery-ui` | Prod | E2E: un log porta a un twin validato senza toccare JSON; gate UX superato con la prova del consulente | Playwright | B3 | da fare |
| B5 ritardi estranei | `feat/sim-extraneous-delays` | Ric | Sui sintetici con 1, 3, 5 timer, distanza pari o migliore di quella del paper in `paper-results` | harness B2 | B3 | da fare |
| VPT-07 spike object-centric | `spike/sim-ocel` | Ric | Su ≥ 2 log OCEL pubblici misurata la perdita da appiattimento; decisione scritta | `scripts/ocel_reference.py` | B2 | fatto 2026-12-24 in OC-M0: perdita misurata su 5 log (`CORE-OC-BENCHMARK.md` § 3), decisione in ADR-003 |

### Conformance delle esecuzioni (emersa dall'audit del 2026-11-23)

| Blocco | Branch | Binario | Meta | Misura | Dipende da | Stato |
| --- | --- | --- | --- | --- | --- | --- |
| CONF-01 token replay log ↔ BPMN | `ccr-9b6e10c9-jmjsbm` | Prod | Fitness per log e per variante, casi conformi, elementi eseguiti fuori ordine e rimasti in attesa; log simulato dal modello → fitness 1 | `tests/eventlog/test_conformance.py` (LoanApp: 500/500 conformi; 3 perizie tolte → 3 deviazioni trovate) | — | fatto (backend + API) |
| CONF-02 vista di conformance | `ccr-9b6e10c9-jmjsbm` | Prod | Il consulente vede fitness, casi fuori processo e deviazioni sul BPMN senza leggere JSON; gate UX superato | `e2e/simulation-eventlog.spec.ts` (desktop e mobile, axe) + screenshot in `docs/vpt/ux/conformance/` | CONF-01 | fatto (2026-11-24) |
| CONF-03 allineamenti ottimi | da aprire | Ric | Per ogni caso non conforme la sequenza minima di correzioni (A*), confrontata con il replay | test su log con deviazioni note | CONF-01 | da fare |

### V3 — Incertezza

| Blocco | Branch | Binario | Meta | Misura | Dipende da | Stato |
| --- | --- | --- | --- | --- | --- | --- |
| VPT-01/02 belief e simulazione a due livelli | `feat/sim-parameter-belief` | Ric | Copertura empirica degli IC 90% fra 80% e 95% su held-out (H3) | harness B2, coppie A → B | B3 | da fare |
| VPT-03 prior dalle interviste | `feat/sim-claim-priors` | Ric | Con log troncati al 25%, errore minore del solo log (H2) | harness B2 su log troncati | VPT-01 | da fare |

### V4 — Active Discovery

| Blocco | Branch | Binario | Meta | Misura | Dipende da | Stato |
| --- | --- | --- | --- | --- | --- | --- |
| VPT-04/05 domande per valore dell'informazione | `feat/sim-active-discovery` | Ric → Prod | Riduzione della varianza del Δ KPI per domanda migliore dell'ordine euristico (H4) | esperimento simulato con fonti a affidabilità diversa | VPT-01, B2 | da fare |

### V5 — Decisione

| Blocco | Branch | Binario | Meta | Misura | Dipende da | Stato |
| --- | --- | --- | --- | --- | --- | --- |
| B6 throughput (G2) | `spike/sim-throughput` | Prod | Misurati i run al minuto; what-if < 60 s (10 repliche × 1.000 casi) | script di carico | B0 | fatto |
| B7 ottimizzazione (SIM-26) | `feat/sim-optimization` | Prod | Frontiera di Pareto; raccomandazione finale sempre ri-simulata con IC | test + harness | B6, V3 | da fare |
| VPT-09 attività svolte da agenti AI | `feat/sim-agent-tasks` | Prod | What-if "automatizziamo con un agente" con IC che include l'incertezza sull'agente | test | VPT-01 | da fare |

### V6 — Ciclo chiuso

| Blocco | Branch | Binario | Meta | Misura | Dipende da | Stato |
| --- | --- | --- | --- | --- | --- | --- |
| B8 drift e ricalibrazione (SIM-29) | `feat/sim-recalibration` | Prod | Un twin con drift rilevato perde lo stato "validato" e propone la ricalibrazione | test su log con cambio di regime | VPT-10, B3 | da fare |
| VPT-06 track record | `feat/sim-track-record` | Prod | Errore previsto contro osservato registrato per ogni twin | test | SIM-28 | da fare |

### Trasversale

| Blocco | Binario | Meta | Stato |
| --- | --- | --- | --- |
| BENCH-PDC disegno dai dati | Ric → Prod | F, positivi e negativi ≥ 98% su tutte le edizioni PDC; ≤ 4 s per log (`PROTOCOL.md` § 14). Obiettivo di ricerca, senza scadenza | in corso: media 98,3, 2017 e 2019 sotto 98; nel prodotto dal 2026-12-26 (un modello, il disegno ne è una vista) |
| PV-01…04 | PV | 10 interviste a consulenti; formato pilot; willingness to pay; tempo al primo insight misurato | da fare (Sohayb) |

## Ordine consigliato

B1 → B2 → SIM-36 → SIM-36b e G3 → **P0: LIC-01, PROTO-01, VAL-01, ENG-01 in parallelo → G3b** →
B3.1-B3.3 → B3.4 e SEL-01 → VPT-01/02 → B8 e VPT-10 → CF-01. ENG-02 dopo LIC-01 ed ENG-01;
PERF-01 dopo G3b. **Radar** (2026-11-25): RAD-01 e ANA-01 in parallelo al P0 (non toccano
gli holdout) → PROTO-02 prima di usare un log del radar → GT-01 e DRIFT-01 → RAD-02 dopo G3b;
OC-01 dopo VPT-07; GT-01 prima di CF-01. Non si apre un filone nuovo finché quelli aperti non chiudono. Finché B2 non ha una baseline misurata,
nessuna affermazione di fedeltà entra in materiali commerciali.
