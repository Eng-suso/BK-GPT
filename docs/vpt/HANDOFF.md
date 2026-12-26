# Dove siamo adesso

## Un modello solo, il disegno ne è una vista (2026-12-26): fatto, Sohayb prova il prodotto

**Fermi qui per decisione di Sohayb**: vuole provare il prodotto dall'inizio alla fine e dirà lui quando proseguire.

- **Com'è fatto**: dal log si ricava un modello (`adaptive`); dice se un caso è abituale (`reference.py`). Il disegno nel canvas ne è una vista semplificata
  (`views.py`), ottenuta solo togliendo: non lo contraddice mai (0,00% dei casi sui tre log). Il legame è il nome dell'attività nel log.
  Se il consulente cambia il **percorso** del disegno, da lì vale il suo disegno; nomi, posizioni e descrizioni non contano.
- **A schermo**: «Aderenza al modello» parla di *scostamenti dal comportamento abituale* e rimanda a «Regole» per le violazioni. Le attività non
  rappresentate sono elencate con casi e posizione. Schermate: `ux/modello-unico/`.
- **Verità nota**: 220 log del PDC dalle API, disegno equilibrato contro completo: **stessi voti su tutti**. Prima il livello equilibrato dava 23 sul 2021 e 53 sul 2019.
- **Log reali** (casi abituali; riquadri e frecce del disegno; attesa):

  | | Prima | Ora | Riquadri / frecce | Processo rilevato | Crea e analizza | Aderenza, prima / poi |
  |---|---|---|---|---|---|---|
  | BPIC 2017 | 40,7% | 95,5% | 22 / 77 | 5 s | 27 s | 7 s / meno di 1 s |
  | BPIC 2019 | 67,8% | 86,7% | 7 / 20 | 40 s | 31 s | 33 s / 1 s |

- **Falsi positivi** (il modello impara da metà dei casi, si giudica l'altra): percorsi frequenti segnalati a torto 0,0% sul 2017 e 2,8% sul 2019. Casi
  guastati apposta e visti: 77-99% sul 2017, 78-98% sul 2019. Un caso con un passo ripetuto o scambiato sfugge una volta su cinque sul 2019.
- **Il costo**: il modello che giudica è più permissivo del disegno di prima. Precision: demo 0,999 → 0,818, BPIC 2017 0,835 → 0,728, BPIC 2019 1,000 → 0,713.
  Ammette passaggi che nessun caso fa (sul 2019, cominciare da «Cancel Invoice Receipt»): un caso così non si segnala. È il primo punto da migliorare.
- **Riquadri ripetuti**: se ogni caso fa un'attività due volte, il disegno ha due riquadri con quel nome e lo scenario di simulazione due righe da impostare.
- **Oggetti**: regole e tempi fra oggetti uguali alla seconda versione in SQL, nessuna differenza. Relazioni 1:1, 1:n, n:1, n:m dalle API: 100 / 99,8 / 100 / 100 con il
  documento, 100 / 95,9 / 100 / 96,2 senza. Cicli di vita: `CORE-OC-BENCHMARK.md`.
- **Motore PDC congelato** (`PROTOCOL.md` § 14.1). 2023 non aperto, 2024 sigillato.
- **Resta**: 40 s per ricavare il modello di BPIC 2019; dopo un riavvio del server il modello si ricalcola alla prima apertura; 2017 e 2019 del PDC sotto 98;
  tempi del PDC sopra 4 s su quattro edizioni; consegna PDC 2027 entro l'8 gennaio (Sohayb scrive a Eric Verbeek).

## Onboarding pilota: ONB-1…8 fatti (2026-12-26)

Branch `claude/upbeat-brown-drsckp`, PR #321. Piano, stato e prove col modello: [`ONBOARDING-PILOTA.md`](./ONBOARDING-PILOTA.md).

- **Passaggi e struttura** (ONB-1, 2): `workspace_database/process_handoffs.py`, `process_structure.py`; lo strumento della chat è `set_up_process_structure`.
- **Versione valida** (ONB-7): `claim_decisions.py`. La decisione si riconosce da fonte, posizione, citazione e affermazione; se una rilettura cambia uno
  dei due lati non ha più effetto e la divergenza torna da decidere.
- **Riordina Excel** (ONB-8): `evidence/tidy.py` propone, `tidy_checks.py` controlla ogni valore sulla cella citata, `tidy_export.py` scarica. Rifarla
  sostituisce le correzioni, e la finestra lo dice.
- **Code delle fonti**: tre giri separati (lettura, analisi, riordino) in `workers/supervisor.py`; le chiamate di un file lungo vanno quattro alla volta.
- **Prova senza finzioni**: `e2e-fullstack/onboarding.spec.ts`, con i file già letti scritti da `scripts/seed_e2e.py`.
- **Prossimo passo**: un diario Excel, un Word e un PDF veri del pilota, resi anonimi.

## Knowledge Discovery: KD-M4 e KD-M5 chiuse, prossima KD-M6 (2026-12-26)

Branch `claude/pensive-noether-ofn1bn`, PR #325 e la successiva. Ricostruire l'AS-IS da interviste e documenti, misurato contro lo stato dell'arte.

- **Leggere prima**: [`ROADMAP.md`](../knowledge-discovery/ROADMAP.md), [numeri da superare](../knowledge-discovery/M3-BASELINE.md),
  [prove di comportamento](../knowledge-discovery/M4-EVIDENZE.md), [protocollo](../knowledge-discovery/M1-PROTOCOLLO.md).
- **Dove siamo**: ProMoAI 0,75 sulle attività e 0,43 sull'ordine; DeliR oggi 0,61 e 0,27. Delle 260 attività mancanti, 173 sono state lette: almeno 123 sono unite a un'altra.
- **KD-M4 fatta**: giri letti come giri e singole azioni (`steps[].actions`) tenute: attività 0,66 → 0,73 su A e 0,55 → 0,65 su B, provate su 27 coppie di 42.
- **KD-M5 chiusa** ([`M5-MINER.md`](../knowledge-discovery/M5-MINER.md)): `backend/eventlog/told.py` estende il miner dei log ai racconti e non nega nessuna relazione
  detta; la sua struttura entra nel disegno in KD-M9. Le strade che nessuno spiega diventano domande (`backend/agents/plan_branchings.py`). Scelta fra candidati: scartata.
  Domande e risposte le legge il modello (`branching_judge.py`): 13 punti su 16 li risolvono le fonti. Manca la risposta «prima una, poi l'altra».
- **Da qui si riparte**: KD-M6, riconciliazione e conflitti fra fonti. Serve un insieme con più fonti per processo: in PMo ogni processo ne ha una.
- **Il miner dei log sui racconti non aiuta l'ordine**: alla pari su A, 174 contro 270 su B. Conti e idee scartate in `M4-EVIDENZE.md`.
- **Come si misura una modifica**: `benchmark_kdb baselines --engine oggi` ridisegna i piani congelati con questo checkout, `compare` la confronta con B0, ProMoAI e KD-M4. Se cambia
  l'estrazione serve una corsa nuova (`live`, circa 140.000 token per processo).
- **Fornitori**: credito Sail finito il 25/12, **credito OpenAI finito il 26/12**: nessuna corsa nuova finché non si ricarica. 14 testi ambigui su 53 non eseguiti, dichiarati in `missing`.
- **Se si riprende una corsa**: accendere prima `scripts/vpt_stack.sh`. Senza database il tetto di spesa non conta i token.
- **Regole che si rompono facilmente**: C e l'Exercise Corpus restano chiusi; le tabelle B0-B3 e S1 non si rifanno; B2 e B3 leggono il miner da un worktree al
  commit scritto in `engines.py`.
- **Da fare a mano**: una persona ricontrolla `calibration.json` (71 abbinamenti letti da Claude).

## File grandi ed Excel: fatto prima di OC-M3 (2026-12-25)

Branch `claude/blissful-ptolemy-pnwde4`. Excel vale come un CSV, il file si conserva compresso, i limiti dipendono dal formato e dalla macchina.

- **Numeri e limiti**: [`benchmark-file-grandi.md`](../launch/benchmark-file-grandi.md). Si cambiano solo in `backend/eventlog/limits.py`, dopo una misura con
  `scripts/event_log_limits.py`.
- **Codice** (`backend/eventlog/`): `workbook.py` (Excel), `compact.py` (compressione), `xes.py` (lettura a scorrimento), `workbench.py` (due log aperti su 32 GB);
  `LongAnswerMiddleware` in `api/http_guards.py` (risposte oltre 30 s). Migrazione workspace `0062_event_log_compact`.
- **Macchina**: `ops/docker-compose.32gb.yml` sopra la configurazione di produzione, `MACHINE_MEMORY_GB=32`. Senza, vale quella da 16. Passi in `ops/aws.md`.
- **Da fare sulla macchina vera**: rifare i tempi al primo avvio di `r7g.xlarge`; qui si è misurato solo su x86.
- **BPI 2019 intero** è la prova permanente: `.github/workflows/bpi2019.yml`, ogni domenica e a richiesta. Primo giro su GitHub: verde (2026-12-25).
- **Regola sui doppioni**: righe uguali restano finché il consulente non sceglie di escluderle, e il report le conta.

## Log a oggetti: OC-M8 fatta, prossima OC-M9 (2026-12-26)

Branch `claude/blissful-ptolemy-pnwde4`. Sezioni nuove del registro: «Tempi e prestazioni», «Cambiamenti nel tempo», «Persone, bot e AI», «Anomalie e possibili cause».

- **Prossimo passo**: OC-M9, solo quando lo dice Sohayb: prima prova il prodotto dall'inizio alla fine. Si comincia scrivendo i criteri in numeri nella roadmap.
- **Codice di OC-M8**: `eventlog/anomalies.py` (oggetti rari), `associations.py` (esito e possibili cause), `anomalies_report.py`, rotte `anomalies` e `associations` in
  `api/routes/performance.py`. Schermata `AnomaliesStep.tsx`, `anomaliesApi.ts`. Immagini: `ux/OC-M8/`. Misure: `scripts/anomaly_reference.py <modo>`, risultati in
  `bench-oc/anomalies.json`.
- **Attenzione**: le soglie di `anomalies.py` e `associations.py` si provano con `--first 0`; il risultato ufficiale si scrive solo con semi mai usati (`--first`, i prossimi oltre 30000).
- **Codice della seconda parte di OC-M7**: `eventlog/changes.py` (quando, che cosa, due periodi), `performers.py`, `changes_report.py`, rotte `changes`, `periods` e `performers`
  in `api/routes/performance.py`; tipi di esecutore in `rules_json`. Schermata `ChangesStep.tsx`, `PerformersStep.tsx`, `changesApi.ts`. Misure:
  `scripts/change_reference.py <modo>`, risultati in `bench-oc/changes.json`; il modo `known` vuole il dataset `drift-maaradji`.
- **Attenzione**: soglie, blocchi e seme di `changes.py` si cambiano solo rifacendo tutti i modi. Le percentuali valgono entro il tempo di osservazione, non per sempre.
- **Codice di OC-M7**: `eventlog/performance.py`, `performance_report.py`, rotte `performance` e `delays` in `api/routes/performance.py`; forma di regola
  `completed_within`; orario di lavoro in `rules_json`. Schermata `PerformanceStep.tsx`, `ServiceLevels.tsx`, `LinkedDelays.tsx`, `ResourceUse.tsx`. Immagini:
  `ux/OC-M7/`. Misure: `scripts/performance_reference.py check`, risultati in `bench-oc/performance.json`.
- **Attenzione**: un tipo presente per tutto il log (cliente, materiale) non è misurato se il consulente non lo sceglie; la frase scritta a mano non produce ancora
  una durata massima, perché con OpenAI fermo la traduzione non si può misurare.
- **Codice di OC-M6**: `eventlog/object_rules.py`, `linked_objects.py`, `rules.py`, `concepts/declared.py`, rotta `compliance/declared`; schermata
  `RulesStep.tsx`, `RuleForm.tsx`, `DeclaredRules.tsx`. Immagini: `ux/OC-M6/`. Misure: `scripts/object_rules_reference.py check`, risultati in
  `bench-oc/object-rules.json`.
- **Codice di OC-M5**: `eventlog/lifecycles.py`, `skipped.py`, `drawn_processes.py`, rotte `event-logs/{id}/lifecycles`; schermata `LifecyclesStep.tsx`.
  Immagini: `ux/OC-M5/`. Misure: `scripts/lifecycle_reference.py`, risultati in `bench-oc/lifecycles.json`.
- **Da chiudere di OC-M4, serve Sohayb**: 1) il limite di spesa del progetto OpenAI è raggiunto. Alzato quello, `python -m scripts.concept_truth` misura la lettura
  (meta: precisione 0,90, richiamo 0,80, nessun fatto vietato). 2) La prova con un consulente vero.
- **Leggere prima**: [`CORE-OC-ROADMAP.md`](./CORE-OC-ROADMAP.md) (stato, criteri), [`CORE-OC-ARCHITECTURE.md`](./CORE-OC-ARCHITECTURE.md) § 5-10,
  [`CORE-OC-BENCHMARK.md`](./CORE-OC-BENCHMARK.md) § 6-13, [ADR-003](../architecture/adr-003-object-centric-log.md).
- **Codice di OC-M4**: `backend/concepts/` (`facts`, `model`, `reading`, `comparison`, `service`), `memory/knowledge_graph/concepts.py`,
  `eventlog/seen_objects.py`, rotte `object-model`. Migrazione canonica `0024_claim_concepts`: la applica `migrate` al rilascio.
- **Schermata**: scheda «Modello a oggetti» del progetto, `frontend/src/features/projects/objectModel/`. Immagini: `ux/OC-M4/`.
- **Codice di OC-M2 e M3** (`backend/eventlog/`): `relations.py`, `codes.py`, `names.py`, `linked_tables.py`, `amounts.py`, `ocel*.py`, `lifecycle.py`.
- **Chi tocca i legami** rilancia `scripts/link_truth.py --write`: un legame certo e sbagliato fa fallire la suite.
- **I log salvati non cambiano**: una regola nuova di lettura si scrive nel pacchetto (`codes_alike`), così quelli di prima rispondono com'erano.
- **Limiti aperti**: un codice dentro un testo libero («vedi ordine 45») non si riconosce; 200 MB per log OCEL, 75 o 200 MB per le tabelle collegate.
- **Trappole**: gli e2e full-stack vogliono un database con i soli dati di `npm run seed:e2e`:
  sul database usato per altre prove `every-screen` e `chat-turn` falliscono. Lì il modello è spento: le interviste lette le mette `scripts/seed_object_model.py`.
- **Chi cambia il disegno dai dati** cambia `drawing` e `groups`: li ricongela nella stessa PR. Kubernetes BPI 2027 è holdout: non scaricarlo.

## CORE-M10 impatto economico (in corso dal 2026-12-24)

Branch `claude/ecstatic-ptolemy-pxypk3`. Ordine deciso da Sohayb: M10, CORE-FONTI (interviste, documenti, event log), M11, M9. M8 è suo.
Tabella e mete: [`CORE-ROADMAP.md`](./CORE-ROADMAP.md), «Dopo M7». Unione autorizzata a CI verde.

## F3: pagina del macroprocesso (2026-12-24, fatto)

Branch `claude/sleepy-galileo-g7a3l5`. Decisioni e limiti in ADR-002 § 11. Nessuna migrazione.

- **Schermate** (`frontend/src/features/projects/`): `routes/MacroProcessPage.tsx`, `components/MacroProcessBar.tsx` (sopra il disegno),
  `components/ClientMacroProcesses.tsx` (pagina del cliente). Il punto da ritrovare: `macroPlace.ts`, `macroTrail.ts`.
- **Prossimo**: F4 e seguenti dell'ADR, se Sohayb li chiede; la prova con un consulente vero.
- Prova: `e2e/macro-process-page.spec.ts`. Schermate: `ux/F3/`.

## F2: collegamenti fra processi salvati e confermabili (2026-12-24, PR #303)

Branch `claude/sleepy-galileo-g7a3l5`. Decisioni e limiti in ADR-002 § 10. I quattro limiti rimasti sono corretti in una seconda pull request.

- **Backend**: `workspace_database/process_handoffs.py`, `api/routes/process_handoffs.py`, `bpmn/boundaries.py`, migrazione workspace
  `0058_process_handoffs` e `0059_split_handoffs` (suddivisioni già fatte): le applica `migrate` al rilascio.
- **Schermate**: `features/projects/processLinks.ts` (regole), `savedHandoffs.ts`, `components/ProcessPassages.tsx` (elenco e decisioni).
- **Mappe**: una catena più larga della vista gira a capo (`canvas/boardLayout.ts`); il riquadro cresce da 400 a 600 px se serve.
- Prova: `pytest tests/workspace/test_process_handoffs_api.py tests/bpmn/test_boundaries.py`, `e2e/process-links.spec.ts`. Schermate: `ux/F2/`, `ux/F2-limiti/`.

## Motori generici: CORE-M0…M7 fatti, manca M8 (2026-12-24)

Branch `claude/happy-carson-5hj02b`, PR #301. Stato, misure, limiti e prove: [`CORE-ROADMAP.md`](./CORE-ROADMAP.md).
Confronto con Celonis, KPMG, PwC e i vincitori: [`MATRICE-BPIC19.md`](./MATRICE-BPIC19.md).

- Prossimo: **CORE-M8**, un consulente vero senza aiuto. È di Sohayb.
- Aperti: con il metodo adattivo la precision scende a 0,282 su un gruppo grande e a 0,128 su uno piccolo, e creare i processi è 2,5 volte più lento; la traduzione da una frase non conosce le forme
  nuove di regola (credito OpenAI finito, 429; il prompt non si cambia senza provarlo).
- Parole: «Consegne e fatture» parla di acquisti in una funzione che vale per tutti; il testo introduttivo di quel passo è ancora discorsivo.
- In locale: un backend acceso sullo stesso database prende le simulazioni dei test della coda. Spegnerlo prima della suite.

## Divisione di un processo grande: proposta, scelta, una scheda per processo (2026-12-24, fatto)

Branch `claude/sleepy-galileo-g7a3l5`. Decisioni e limiti in ADR-002 § 9.

- **Schermate** (`frontend/src/features/process/split/`): avviso sul processo che conviene dividere, vista `?view=split` «Suddivisione» con
  struttura, livello di dettaglio e processi modificabili (nome, unità, unisci, dividi), poi «Mappa dei processi» e schede in alto.
- **Backend**: `workspace_services/process_split.py`, `workspace_database/process_splits.py`, `bpmn/parts.py`, migrazione workspace `0057_process_split`.
- Il disegno di un processo nato da qui si genera la prima volta che si apre (`ProcessDrawing.tsx`): da 2 a 35 secondi, senza modello.
- Corretto intanto: nei disegni in sola lettura (Review, Simulazione, mappa) il clic su un elemento finiva sullo sfondo.
- **Resta**: la prova con un consulente vero.
- Prova: `pytest tests/workspace/test_process_split_api.py tests/bpmn/test_process_parts.py`, `e2e/process-split.spec.ts`. Schermate: `ux/divisione-processo/`.

## BENCH-PDC: disegno dai dati oltre lo stato dell'arte (2026-12-24, in corso)

**Da qui si riparte** (2026-12-25, notte): #320 unita in `main`. **Misura intera, 1.470 log su 1.470, nessun campione** (motore del prodotto, livello
dettagliato, 4 log alla volta sulla stessa macchina: i secondi sono per eccesso):

  | Edizione | Log | F | Positivi | Negativi | Log ≥ 98 | Secondi (media / p95) |
  |---|---|---|---|---|---|---|
  | 2016 | 10 | 98,4 | 97,0 | 100,0 | 80% | 4,9 / 9,0 |
  | 2017 | 10 | 97,3 | 99,0 | 96,0 | 70% | 4,3 / 8,1 |
  | 2019 | 10 | 97,0 | 97,1 | 97,1 | 30% | 11,2 / 22,3 |
  | 2020 | 192 | 99,5 | 99,8 | 99,1 | 90% | 10,2 / 21,8 |
  | 2021 | 480 | 97,3 → **98,5** | 96,4 | 98,7 | 65% | 9,6 / 16,8 |
  | 2022 | 480 | 97,7 → **98,2** | 98,2 | 98,2 | 71% | 2,4 / 4,4 |
  | 2025 | 288 | 99,4 | 99,4 | 99,4 | 91% | 10,9 / 21,1 |

I campioni usati prima davano 98,8 al 2021 e al 2022: erano favorevoli (rilievo di Sohayb). D'ora in poi un'edizione si dichiara solo intera.
2021: il prodotto teneva al massimo 60 attività per disegno e 40 log ne hanno 63. Al livello dettagliato ora sono 100 se il processo è regolare (H11): metà A 80,7 → 96,9, metà B 86,8 → 98,4.
2022: con il 20% di errori la ricerca non proponeva il disegno giusto; ora si cerca anche senza i casi che sembrano errori (H12, `slips.py`): metà A
97,1 → 97,9, metà B 98,0 → 98,5. **Sotto 98 restano 2017 e 2019**, e i positivi del 2016 (97,0).
#324 unita in `main` (revisione: cinque rilievi su log grandi o irregolari, corretti). Con H12 sulle altre edizioni, 682 log su 990: A 98,96 → 99,05,
B 98,81 → 98,83, nessun danno. **Livello equilibrato, quello predefinito** (35 log a caso, parziale): 2021 5,7 · 2019 36,6 · 2022 81,5 · 2020 81,7 · 2025 93,0.
Causa vista su `pdc2021_0111110`: lascia fuori 23 attività, alcune presenti in un caso su quattro, e solo 410 casi d'esempio su 1.000 lo seguono per intero.
Risolto il 2026-12-26: il verdetto è del modello completo, qualunque livello mostri il disegno (in cima a questo file).
Ipotesi: [`DISCOVERY-RESEARCH.md`](./DISCOVERY-RESEARCH.md).

Branch `claude/amazing-cerf-r1fvwc`. Obiettivo di Sohayb: F, positivi e negativi almeno al 98% su **tutte** le edizioni del Process
Discovery Contest e al massimo 4 s per log. Regole e edizioni tenute da parte: `PROTOCOL.md` § 14. **Non raggiunto.**

- Metodo: `backend/eventlog/adaptive.py`. Correzioni minime per caso: `alignment.py`. Misura sul prodotto: `scripts/benchmark_pdc.py`.
- **Sul prodotto** (2026-12-25, commit `2c39c576`, un log alla volta, nessuno fallito). 2016, 2017 e 2019 sono tutti i loro log; 2020, 2021 e 2022
  un campione fisso; **2025 intero, 288 su 288**. Sul 2025 il miglior punteggio pubblicato è Xcavator, 92,9.
  2020 e 2021 sono scesi da 99,9 e 99,0 raddoppiando il campione: il primo era fortunato. Prima di dichiarare un'edizione raggiunta va misurata intera.

  | Edizione | F | Positivi | Negativi | Secondi | Log |
  |---|---|---|---|---|---|
  | 2016 | 97,8 | 96,0 | 100,0 | 2,9 | 10 |
  | 2017 | 96,1 | 99,0 | 94,0 | 2,4 | 10 |
  | 2019 | 97,1 | 96,4 | 97,8 | 5,2 | 10 |
  | 2020 | 99,6 | 99,5 | 99,6 | 4,8 | 17 |
  | 2021 | 98,2 | 98,0 | 98,5 | 5,0 | 21 |
  | 2022 | 97,1 | 97,1 | 97,1 | 1,9 | 11 |
  | 2025 | **98,6** | 98,7 | 98,6 | 4,2 | 288 |

  Il 2025 intero era a 98,0 e 9,4 s: il salto viene dalla rarità letta ramo per ramo (`habits._Branch`), scelta sulla metà A. Tempi 2025: p95 7,5 s,
  massimo 9,7, 130 log oltre i 4 s; memoria del server 755 MB. È un'edizione di sviluppo, non una prova cieca.
- **Ritocchi al disegno finito** (`refine.py`, 2026-12-25): una mossa alla volta, tenuta solo se migliora due esami diversi e se spiega una parte notevole
  dei casi rifiutati. Scelti sulla metà A (97,4 → 97,7), confermati sulla B (97,3 → 97,5) e senza effetto sui processi generati. Sul prodotto 97,3 → 97,9:
  2021_0010012 86 → 99,6, 2016_6 75 → 94,7, 2016_10 75 → 88,9; **peggiora** 2022_1100014 87,8 → 80,4, da capire. La metà B è già servita a più
  conferme: la prova che conta resta l'edizione tenuta da parte.
- **Dove si perde**: 2022_1100014 (80), 2016_10, 2017_5/_8/_10 (89), 2025_12011100 (92), 2022_1110111, 2019_10 (93), 2019_9, 2016_6 (94-95).
- **Tempo**: sopra i 4 s su 2019, 2020, 2021 e 2025. La macchina di prova oscilla del 30-40% fra una prova e l'altra: confrontare solo con prove alternate.
- **Scartato** (2026-12-25): limitare anche i ritocchi che stringono il disegno. Un log in meno su A, uno in meno su B, e 2022_1100014 non migliora.
- Il metro coincide con il pubblicato sui miner banali: 2025 scarto 0,0; 2022 fino a 2,4 punti, da capire (`benchmark_pdc.py check`).
- **1:1, 1:n, n:1, n:m** (Sohayb, 2026-12-25: la qualità deve valere in tutti e quattro). Il PDC ha un identificativo solo per caso e misura l'1:1.
  Banco con verità nota: `scripts/benchmark_relations.py`, ordini e fatture generati, il motore da solo. F sui semi 500-515 (12 semi prima, stesso esito):

  | | 1:1 | 1:n | n:1 | n:m |
  |---|---|---|---|---|
  | Un caso = un ordine con tutte le sue fatture (oggi) | 100,0 | 93,1 | 99,7 | 93,3 |
  | Un caso = una coppia ordine-fattura | 100,0 | 100,0 | 99,7 | 99,6 |

  Oggi con più fatture per ordine sfugge circa una fattura irregolare su tre: i passi di fatture diverse si mescolano e sembrano ripetizioni.
  Le coppie **sono nel prodotto** (`EventLog.paths`): si appoggiano agli **oggetti collegati** di OC-M1 (`ColumnMapping.separate`,
  `CanonicalEvent.documents`). In «Qualità e KPI» l'avviso «N casi con più oggetti «Fattura» nella stessa attività» ha l'azione «Distingui i percorsi»;
  vale anche per i log OCEL e le tabelle collegate. Passi e casi si contano una volta; un caso e' regolare se lo e' ogni suo documento. Il file deve dire di quale documento e' ogni riga.
  - Dalle API, 4 aziende generate per relazione (semi 700-703), con il documento: 100 / 100 / 100 / 100; senza: 100 / 95,1 / 100 / 96,2.
  - Log pubblici, motore da solo (`--public`; qui non c'e' verita': casi veri mai visti contro gli stessi alterati), F senza -> con documento:
    ordini-articoli 1:n 83,3 -> 95,3; articoli-pacchi n:1 97,3 = 97,3; offerte-ordini 1:n 97,1 -> 98,9; ordini-consegne 1:n 99,1 -> **97,4 (peggio)**;
    ordini-trasporti 1:1 96,8 = 96,8; trasporti-container 1:n 68,5 -> 98,3; trasporti-navi n:m 84,1 -> 89,5.
  - **98 non ancora raggiunto sui log pubblici.** Causa vista su ordini-articoli: i percorsi veri ma rari (1%) sono rifiutati, e con piu' documenti
    per caso il rischio si somma. In un CSV un evento che riguarda piu' documenti ha una riga per documento e nei KPI conta piu' volte; in un log OCEL no.
  - Schermate: `docs/vpt/ux/percorsi-distinti/`, rifatte con `scripts/relations_screen.mjs`. Da sistemare: nei percorsi fuori disegno si legge
    «Manca: Fattura pagata» anche se il passo c'e', solo prima del tempo.
- **Poche inversioni non fanno piu' un parallelo** (`ordered.py`, livelli essenziale e bilanciato): 12 fatture su 746 pagate prima dell'approvazione
  finivano nel disegno e l'aderenza diceva 100%. Ora restano deviazioni. BPIC 2019 identico in tutti e 6 i gruppi. **Scartato**: togliere le strade
  rare dalla precision (il gruppo piu' grande di BPIC 2019 perdeva il vantaggio, 96,1 -> 95,2). Il livello dettagliato le tiene ancora: per il PDC
  un comportamento che si ripete e' vero.
- **Processi generati** (`scripts/benchmark_generated.py`, semi 4000-4039, livello dettagliato): F 96,2, positivi 99,7, negativi 94,0. Lo script imparava le
  abitudini senza il disegno: i numeri di prima (circa 98) non erano quelli del prodotto. Si perde quasi tutto dove ci sono **errori e scelte legate insieme**
  (90,3; con doppioni 87,7). Il livello bilanciato, quello predefinito, resta sotto il dettagliato: da rimisurare con lo script corretto.
- Il voto usa disegno **e abitudini** (`habits.py`), non il solo disegno.
- **BPI 2019 contro il vincitore, stesso metro** (`scripts/benchmark_bpic2019_winner.py`, tutti i casi, i suoi disegni trascritti dalle figure).
  Media armonica fra trace fitness e precision, vincitore / `main` / livello «equilibrato» nuovo:
  fattura prima 0,952 / 0,926 / 0,961; fattura dopo 0,835 / 0,614 / 0,845; conto deposito 0,987 / 0,971 / 0,988;
  senza consegna 0,789 / 0,853 / 0,913; EC prima 0,942 / 0,561 / 0,966; EC dopo 0,743 / 0,386 / 0,848.
  La colonna `main` usa la precision sui percorsi piu' frequenti. Il metro ritrova tre delle quattro fitness pubblicate confrontabili
  (82,0 contro 83; 97,3 contro 97; 84,3 contro 84); per «fattura prima» da' 91,0 contro 85.
- Il livello «equilibrato» (`balance.py`, `touch_up.py`) spiega **meno casi per intero** di prima: nelle schermate fattura prima 84 → 74%, fattura dopo 85 → 49%,
  EC prima 92 → 82%, EC dopo 71 → 49%. La copertura conta per meta' i casi seguiti per intero: senza, toglieva un giro che fa meta' dei casi. In cambio meno strade inutili e meno incroci. «Completo» non cambia.
- Correzioni e precision si leggono dalle strade dei blocchi (`paths.py`): stessi numeri, da 10 a 500 volte piu' veloci. In laboratorio il motore
  passa a 0,5-1,4 s per log del concorso (2019: 8,8 s) con gli stessi voti; sul prodotto e' in misura.
- Creare i 7 processi dalle schermate: 258 s prima, 99 e 136 s in due prove con altri calcoli in corso sulla stessa macchina.
  Schermate: `ux/disegno-equilibrato/`.
- **Prossimi passi**: portare il tempo sotto 4 s ovunque; i log deboli qui sopra, con meccanismi generali scelti sulla metà A e tenuti solo se
  reggono sulla B; misura intera sul prodotto; a 98 ovunque si congela e si valida (`PROTOCOL.md` § 14.2).
- Limite noto: su Sepsis e BPIC 2012 il disegno segue molti più casi ma ha più incroci ed è meno preciso.
- Consegna del concorso entro l'8 gennaio 2027: Sohayb deve chiedere il link a Eric Verbeek.
- Il server di prova con più processi viene chiuso da uvicorn se un calcolo occupa la CPU per 5 s: misurare con `--workers 1`.
- Schermate: `ux/BENCH-PDC/`.

## SIM-PRE: simulazione precompilata dalle interviste (2026-12-24, manca la prova col modello)

PR #298. Regole di Sohayb: DeliR prepara, il consulente cambia quello che vuole quando vuole; niente
va tolto, solo riorganizzato; nomi da prodotto enterprise, niente frasi. Vale anche per gli indicatori.

- **Indicatori**: un nome solo per ogni KPI in tutte le schermate (tabella nella voce di `LOG.md`). La definizione sta nel testo di aiuto.
- **Punto 1, «Revisione parametri»**: prima sezione di «Configura scenario», solo per l'AS-IS. Backend `backend/simulation/parameter_proposals.py`
  (`POST .../simulation-parameters`): il modello indica affermazione, elemento e numero, il codice verifica e converte. Frontend
  `parameterReview.ts` (regole) e `ParameterReview.tsx`; l'origine sta nella bozza, `parameterOrigins`.
- **Punto 2, event log dalle Fonti**: `SourceUploadDialog.tsx` riconosce il file dalle colonne, chiede il processo solo se ce n'è più di uno e
  analizza da solo (`eventlog/eventLogIntake.ts`). Con date ambigue legge anche più avanti nel file; se non basta apre la preparazione, non indovina.
  I log stanno in elenco fra le fonti (`GET /projects/{id}/event-logs`). Il caricamento dentro la simulazione resta.
- **Punto 3, dichiarato e misurato**: `backend/eventlog/measured.py` misura arrivi, durate, persone e quote dei rami in ore di lavoro
  (`GET /processes/{id}/measured-parameters`). Prima entrano le interviste, poi il log dove nessuno ha detto niente. Oltre il 25% di scarto
  «Conferma tutti» salta la riga. Il costo orario non si ricava: una colonna «importo» è spesso il valore dell'ordine.
- **Sezioni dell'event log** in quattro gruppi: Preparazione dati, Analisi del processo, Conformità, Validazione. Nessuna tolta.
- **Resta una cosa sola**: la prova col modello vero e il cronometro sul percorso (meta: meno di 10 minuti). Il progetto OpenAI rispondeva 429 per
  limite di spesa: senza modello restano solo le durate citate accanto al nome dell'attività, da scegliere a mano.
- Attenzione: con un server di prova acceso sullo stesso database `test_simulation_queue.py` fallisce, perché il suo worker prende i run dei test.

## Dieci interviste sul modello vero: in corso (2026-12-24)

Branch `claude/sleepy-galileo-g7a3l5`, unione chiesta da Sohayb. Prima prova dal vivo di CANVAS-FASI, con dieci interviste sintetiche
(`tests/fixtures/interviews/ciclo_passivo/`). Il piano ottenuto è in `tests/fixtures/live_plans/`: 85 attori riuniti in 15 ruoli,
9 fasi sensate, ma 192 passaggi con molti doppioni.

- Corretti: generazione interrotta da un'attesa ripetuta; vista d'insieme rifiutata per troppe frecce; quattro fogli di fase su nove
  vuoti; «conforme» dichiarato con le fonti illeggibili; un id sbagliato faceva scartare un intero gruppo di doppioni.
- Doppioni riletti fase per fase dal vivo: da 187 a 176 passaggi. Percorso completo: 425 s, 44 rilievi di conformità; «Integra nel
  disegno» **non riuscito** perché il progetto OpenAI ha raggiunto di nuovo il limite.
- Da controllare: «Contabilizzare la fattura» prosegue in «Ordine e conferma fornitore», un passaggio sospetto.
- Processi separati, richiesti da Sohayb: fatti (sezione in cima). Mancano i collegamenti salvati (F2).
- Sohayb ha confermato i sei processi come riferimento. DeliR parla da esperto e non nomina il catalogo (`EXPERT_VOICE`, `graphs/common.py`).
- Scheda esperta degli acquisti (`backend/frameworks/expertise/acquisti.json`, lettura in `docs/product/schede-esperte/acquisti.md`): 30
  passaggi, 24 controlli (19 da due guide pubbliche, 5 da confermare), 19 indicatori, 28 domande. **Resta fuori dalle chat finché Sohayb non la
  rilegge** (`reviewed_by`). Dopo: `look_up_standard_processes(area=...)`. Mancano i documenti APQC «Definitions and Key Measures» (il sito blocca l'accesso).
- Catalogo APQC pronto (`backend/frameworks/`, strumento `look_up_standard_processes`), non ancora provato in chat col modello vero.
- Aperti: vista d'insieme larga (23% per vederla intera) e fasi affollate finché restano i doppioni; il disegno di questo piano
  richiede 24-45 secondi. «Integra nel disegno» non è ancora stato provato dal vivo.
- Schermate: `ux/canvas-fasi-vivo/`.

## Chat del processo: regola aggiornata e interviste doppie (2026-12-24)

Branch `claude/upbeat-davinci-w0qcav`. Nessun punto scientifico del piano aperto o chiuso.

- Una regola cambiata da una certa data non è più un dubbio: la regola (`CHANGED_RULE`) e la data di oggi arrivano a tutti quelli
  che leggono le fonti (`backend/agents/evidence_brief.py`), non solo a chi scrive la risposta.
- La stessa intervista salvata due volte non raddoppia le affermazioni (`provenance.restates_claim`, `canonical.write_evidence`).
  Subito dopo un salvataggio il registro dice «in lavorazione» con i titoli in coda, non «vuoto».
- Provato sul modello vero, 3 conversazioni su 3: soglia in vigore corretta, nessuna affermazione doppia anche con la coda ferma.
- Se il modello scrive «omesso» al posto dell'id del progetto vale quello della chat (`scoped_tools.written_id`); un id sbagliato
  si rifiuta come prima.
- Per provare in locale usare `WORKERS_IN_PROCESS=false`: la coda dei piani contiene i processi creati dai test e spende credito.

## Architettura dei processi: F1 fatto (2026-12-23, PR #293)

I macroprocessi sono oggetti: padre, responsabile, posto e processi in ordine (ADR-002, D1 e D2). Backend in
`backend/workspace_database/macro_processes.py`, API `/v1/workspace/clients/{id}/macro-processes`, migrazione workspace
`0056_macro_processes` (le vecchie etichette diventano macroprocessi). A schermo: Panoramica del progetto → Macroprocessi,
sulla lavagna della PR #292: `ProcessBoard.tsx` (gruppi, ordine, responsabile) e `MacroProcessDialog.tsx`. Rinominare dalla lavagna o dalla
finestra cambia lo stesso oggetto e il riquadro resta al suo posto (`map_layout.py`). La scheda del processo li scrive per nome.
Ogni scrittura passa da `lock_companies`: usarla anche per i collegamenti di F2.

F1 è su `main`. Prossimo, dopo SIM-PRE: F2, collegamenti
salvati e confermabili. Prima di creare tabelle rileggere `event_log_links` (M5b).

## Scheda del progetto e chat dal riscontro di Sohayb (2026-12-23)

PR #292, unita. Nessun punto scientifico del piano aperto o chiuso.

- DeliR aggiorna fase, stato, avanzamento e prossime attività dopo un turno in autonomia Auto, dalle quattro chat
  (`backend/workspace_services/project_tracking.py`); ciò che il consulente cambia a mano resta fermo finché non lo restituisce.
- Prossime attività, punti aperti e deliverable hanno una misura (`brief_writing.py`): fuori misura l'agente li riscrive.
- Ogni sezione della panoramica si modifica dove si legge; le fonti si caricano da lì.
- Aree, macroprocessi, mappa e catena stanno sulla lavagna (`frontend/src/components/canvas/Board.tsx`), posizioni salvate per cliente.
- Migrazione workspace `0055_project_tracking`.

Provato con il modello vero (chat di consulente, progetto e processo). Le frecce di M5b stanno sulla lavagna: `ProcessBoard.tsx` riceve i `Passage`.
Su `main` falliscono già 4 prove E2E fuori dalla CI ordinaria: `satin-materials` («remains usable», 2) e `pitch-screenshots` (2).

## Matrice BPI: M7 fatto (2026-12-23, PR #291)

M1-M5b e M7 sono su `main` (M7 «To-Be misurato» con la PR #291). Una proposta disegnata si apre con «Misura l'effetto» dalla review o dal pannello Scenari: DeliR chiede solo i
valori di ciò che oggi non esiste, crea lo scenario e lo simula. Backend `backend/simulation/drawings.py` (scenario dal disegno) e
`drawing_effects.py` (regole e processi a valle), migrazione workspace `0054_scenario_drawing`. A schermo
`ProposalScenarioDialog.tsx`, `ScenarioEffects.tsx`; le stesse frasi finiscono nel documento di decisione (`decisionRecord.ts`).
Prova: `scripts/to_be_reference.py`, `bench-bpic2019/to-be.json`. Limiti nella voce M7 di `LOG.md`.

Prossimi, nell'ordine: SIM-PRE, M6 (previsioni sui casi aperti). Poi resta solo V1, che chiede un cliente vero.

## Processi grandi letti a fasi: CANVAS-FASI fatto (2026-12-23, PR #290)

Branch `claude/sleepy-galileo-g7a3l5`. Sopra 30 elementi il disegno diventa una vista d'insieme con
una casella per fase, e ogni fase ha il suo foglio. Le corsie sono i ruoli, non i nomi usati nelle interviste. Dove guardare:
`backend/agents/plan_structure.py` (ruoli e fasi), `backend/bpmn/phases.py` (divisione), `backend/simulation/unfold.py` (ritorno a un piano solo
per simulazione e confronto con i dati), `canvas-engine/sheets.ts` e `CanvasSheetBar.tsx` (navigazione).

Resta da fare: una generazione vera con il modello. Il progetto OpenAI risponde 429 per limite di spesa, quindi i prompt di ruoli e fasi
non sono provati dal vivo; «Integra nel disegno» fallisce allo stesso modo ovunque si usi quel progetto. Limiti nella voce di `LOG.md`.

## Chat del processo: evidenza riconosciuta e risposta leggibile (2026-12-23)

PR 289 (`claude/pensive-ritchie-tk9cdh`). Il router dichiara l'evidenza portata nel messaggio
(`evidence_in_message`), il runtime ne ritaglia il testo originale e lo mette agli atti prima degli specialisti
(`backend/graphs/process/evidence_intake.py`); la risposta (`report.py`) rilegge il registro e porta solo le fonti che
usa, chiuse sotto il testo. Provato sul modello vero (gpt-6-luna) con le quattro interviste MECNOVA (azienda fittizia):
tutte riconosciute e salvate senza dirlo. A "non ho altre interviste" DeliR dice cosa si puo' fare, il
punto aperto che pesa di piu' e propone un passo, senza avviare la modellazione da solo (4 prove su 4).
Piu' interviste in un solo messaggio si
riconoscono e si tagliano per numero di riga (`numbered_lines`, `_by_lines`). Con quattro interviste insieme la risposta
arrivava a 138 s: lo specialista riscriveva le affermazioni gia' salvate. Ora 76 e 96 s (due prove). **Da fare**: misurare
l'ultima correzione (sintesi solo prima di modellare: vista una volta, senza la risposta finale); poi leggere le interviste in
parallelo, perche' l'estrazione e' una sola scrittura di 35-55 s. Copre solo la chat del processo: non
quelle di progetto e consulente. I messaggi gia' salvati tengono il vecchio elenco lungo.

## Architettura dei processi: F0 fatto (2026-12-23)

Sohayb ha confermato le tre decisioni di `docs/architecture/adr-002-process-hierarchy.md`. F0 è su `main`
(PR #288): le attività omonime hanno KPI separati («Approva», «Approva (2)») e `calledElement` è
sempre un QName valido. Prossimi: F1-F3, poi M6. F2 parte da M5b, che ha già passaggi
confermati dai dati e `event_log_links`: rileggere l'ADR su quel punto prima di creare `process_links`.

Difetto trovato e non corretto: `plan_from_bpmn` va in errore su un disegno con un evento di compensazione
(`ProcessExceptionPath.kind` non lo ammette).

## Interdipendenze tra aree aziendali (2026-12-22)

In Panoramica, «Aree aziendali» apre il grafo direzionale dell'azienda. Selezionare un'area mostra processi, ingressi e consegne. «Macroprocessi» raggruppa processi trasversali alle aree e riusa lo stesso modello anche in più gruppi. Le frecce tratteggiate sono suggerimenti generati dai nomi degli eventi BPMN, da verificare.

Percorso Acquisti eseguito con fixture sintetiche. Schermate DeliR in `docs/vpt/ux/TO-BE-workspace/architettura-aziendale/`. La migration workspace `0050_process_placement` segue la revisione 0049 di main. La prova PostgreSQL è affidata alla CI. Nessun punto scientifico chiuso.

## Flusso Acquisti nel frontend DeliR (2026-12-22)

Prima integrazione verificata in locale su `feat/agent-voice`. La Panoramica apre la mappa interattiva delle interdipendenze; Mappa e catena portano al canvas e al To-Be. Confronto strutturale con ingressi/uscite, lista delle modifiche e percorsi evidenziati. Un confronto di simulazioni correnti apre la preparazione del pilota nel piano di lavoro. I passaggi tra modelli sono suggeriti per nome di evento e segnati da verificare. La proposta BPMN strutturale e lo scenario parametrico restano due oggetti del prodotto con i rispettivi risultati.

Playwright: percorso Acquisti desktop e mobile (2 verdi) e tre regressioni su Review e Scenari. Schermate della PWA in `docs/vpt/ux/TO-BE-workspace/`, su fixture sintetica; aperte e lette le viste principali. Modifiche locali, nessun rilascio o punto scientifico chiuso. L'ultima replica di `origin/main` vista all'avvio divergeva dal branch di lavoro; la riconciliazione resta da fare prima dell'integrazione.

## Audit UX delle alternative To-Be (2026-12-22)

Analisi di prodotto richiesta da Sohay, senza punto di implementazione aperto. Il pannello Scenari ha già alternative rispetto all'AS-IS, variazioni dei parametri e scheda decisionale. Il confronto delle esecuzioni è in un pannello distinto e l'overlay delle attese si disattiva tra ID di modello BPMN diversi. Proposta da discutere: ingresso «Alternative di processo» dalla diagnosi, lista delle modifiche collegata ai diagrammi, impatto stimato e passaggio al pilota. Evidenza: codice e schermate UX-SIM già archiviate; percorso proposto da validare con consulenti. Vedi la voce del 2026-12-22 in LOG.

Integrazione Twiggy: valutare la bozza To-Be precompilata con contesto ereditato e una richiesta mirata quando una regola, un controllo o un dato deve essere confermato. DeliR Review lega già alcuni controlli ai passaggi per ID; resta da verificare la continuità con le alternative.

Priorità confermate da Sohay: mappa, catene, flussi e dipendenze devono dare contesto al percorso To-Be. La sezione «Alternative di processo» resta centrale, dalla proposta guidata al confronto grafico e testuale con l'As-Is, alla stima di impatto e alla scelta per il pilota. Nel caso guida acquisti, la stessa alternativa deve spiegare cosa cambia nel flusso e quali effetti a valle sono stimati o ancora da verificare. Il disegno resta da validare.

Prototipo standalone «DeliR-Acquisti.html» nella cartella delle visualizzazioni Codex della sessione 2026-12-22. Percorso cliccabile Mappa → Catena → Flusso → Alternative → Pilota. Playwright su Chrome a 1366 e 390 px ha verificato il passaggio a Ordini, i due modi di confronto e la scelta del pilota; schermate aperte e lette. Numeri illustrativi e conferma in memoria per la sessione. Nessuna integrazione nel prodotto o misura con un consulente.

Aggiornato: 2026-12-23 (MATRICE M4); prima 2026-12-10 (UI responsive); prima 2026-11-26, alla chiusura di G3b (dopo VAL-01, PROTO-01, ENG-01, RAD-00, la
correzione di `DELIR_AUTH_PROVIDER` e RAD-01 + PROTO-02, PR #194).

## Review BPMN da più fonti (2026-12-24)

PR 287, unita con il via di Sohayb: il piano da piu' interviste torna a essere un processo solo, le domande di collegamento
ridisegnano il piano, la review separa decisioni e verifiche tecniche. **Limite noto:** con il modello vero le tre letture nuove del
24 dicembre non reggevano (0 su 3; una corretta dopo, due in `tests/plan/recorded/*_non_regge.json`). Il disegno va controllato a mano.
Prossimo passo, in una PR a parte: il percorso unico, che il modello scrive leggendo tutte le voci e il runtime verifica
(`backend/agents/plan_path.py`). Mai provato con il modello vero: serve il tetto di spesa OpenAI. Si unisce solo se le letture reggono.

## Punti attivi

**MATRICE M4 fatto sul branch (2026-12-23, `claude/sweet-hopper-l0d8xk`), PR da aprire con il via di Sohayb: un disegno per categoria.**
Passo nuovo «Disegno dai dati» nell'event log. Matrice: 10 verdi, 3 mancanti. Migrazione nuova `0051_event_log_origin`. Tocca anche
l'impaginazione di **tutti** i disegni generati: misure uguali a quelle del canvas (attività 160×88) e archi ognuno alla sua altezza; i
disegni già salvati non cambiano finché non si reimpaginano. Prossimo blocco: M5 (consegne, fatture e pagamenti multipli).

**MATRICE M3 fatto (2026-12-22, PR #278, su `main`): regole, precision, fitness.** 187 valori su 187 e 28 esiti su 28.

**MATRICE M2 fatto sul branch (2026-12-22, `claude/sweet-hopper-l0d8xk`): il dataset intero passa dalle schermate.**
251.734 casi, 1.595.923 righe, nessuna persa in silenzio; 5 prove, analisi 14-18 s, memoria massima 1,7 GB. 145 valori su 145.
Corretti anche i rilievi sui confronti di M1 (finali alternativi, passi sovrapposti, margine al 95%). PR #276, unita con il via di Sohayb. Prima del rilascio: il container dell'app passa da 768 MB a 2 GB (`ops/docker-compose.prod.yml`), pensato per la macchina da
16 GB. Unito `main` con SEC-17: anche i log grandi si aprono nel lettore isolato (container `file-reader`). Prossimo blocco: M3.

**MATRICE M1 fatto (2026-12-22, `claude/sweet-hopper-l0d8xk`): confronti, tempi fra due passi, date fuori periodo e casi tagliati.**
87 valori su 87 letti a schermo coincidono col calcolo indipendente. Matrice: 5 verdi, 2 parziali, 6 mancanti. Code review fatta.
Code review e `simplify` applicati. Unito con la PR #271.

**BENCH-01 fatto (2026-12-22, PR #269): 40 valori su 40 letti nel prodotto coincidono col calcolo indipendente.**
Report in `docs/launch/benchmark-bpic2019.md`. Code review fatta.

**UX-KPI fatto (2026-12-22, PR #268): analisi sulla tela come domande, più la demo acquisti.**

**LOG-02 fatto (2026-12-22, PR #266): quanto pesano i passi fuori dal disegno.**

**LOG-01 fatto (2026-12-22, PR #263): tempi e doppioni dei log importati.** Dettagli e misure in `LOG.md`.

**SEC in corso (2026-12-22, `claude/gifted-mayer-5dtcja`): i 27 controlli della security review a PASS.** Sezione `## SEC` qui sotto.

**B3.1 in corso (2026-12-17, `ccr-9d2a9271-ssadgn`): C4 misurata in `validation_complete`, NO-GO.**
AED, NGD, CED senza sconfitte; CAR vince 10/23 e perde su BPIC_2012_W; W1 e RED perdono su 4 log
Insurance per i calendari delle risorse di SIMOD (lunedì 09-12), che la base evita solo con arrivi
sbagliati di una settimana. Diagnosi in `LOG.md`. Valutazioni usate: 5 di 20. Aspetta la decisione di
Sohayb su come trattare i 4 log Insurance (gli arrivi non possono correggerli: è B3.4) e sulla scheda C5.

B3.3 sospeso NO-GO il 2026-12-17 fino agli arrivi di B3.1 (decisione di Sohayb): sezione `## B3.3` qui sotto.
PERF-01 chiuso il 2026-12-17: sezione `## PERF-01` qui sotto. LIC-01 aspetta la rilettura di Sohayb.

ANA-01 chiuso il 2026-12-17 (PR #246): sezione `## ANA-01` qui sotto.

GT-01 chiuso il 2026-12-18: sezione `## GT-01` qui sotto. Sblocca CF-01.

DRIFT-01 chiuso il 2026-12-18: sezione `## DRIFT-01` qui sotto.

UX-SIM chiuso il 2026-12-13: PR #234 e #235 unite su `main`. Verificati 13 test backend, 26 frontend
mirati e 6 percorsi Playwright, schermate lette in `ux/UX-SIM`. Corretta la gestione dei tipi sconosciuti
nelle bozze, 33 test frontend e 11 backend superati. Dettagli nel LOG.

Migrazioni del workspace: il database di sviluppo (`127.0.0.1:55300`) e' stato portato a
`0043_consulting_plan` il 2026-12-13, dopo un dump di sicurezza; `workspace_processes` ha
`delivery_run_id`, `consulting_plan_json` e `client_replies_json`. Le immagini di staging
(`delir:delir-staging`) e di prod-sim (`delir:delir-prod-sim`) contengono ancora solo fino a `0041`:
vanno ricostruite dal `main` aggiornato perche' all'avvio applichino 0042 e 0043.

UI responsive e densità chiuso il 2026-12-10 (voce in `LOG.md`, screenshot in
`docs/vpt/ux/ui-responsive/`). Aperto: l'editor BPMN apre alla scala del disegno e non si
riadatta restringendo la finestra (scelta esistente, coperta da e2e: decide Sohayb se
cambiarla); i 7 e2e rossi anche su `main` vanno guardati a parte.

Nessuno in corso: G3b è fatto (12 schede NO-GO, sezione `## G3b`). Liberi, con dipendenze
chiuse: **B3.1**, **B3.2**, **B3.3**, **RAD-02** (tutti dopo G3b), **LIC-01**
(P0), **ANA-01**, **GT-01**. ENG-02 dopo LIC-01.

## SEC (in corso dal 2026-12-22, `claude/gifted-mayer-5dtcja`): 27 controlli a PASS

Meta decisa da Sohayb il 2026-12-22: tutti i controlli della Security Architecture Review (commit
`8d9dd4f`) a PASS, ognuno con una prova ripetibile. A ogni correzione si aggiorna anche la pagina
«DeliR security review» (tracker privato di Sohayb). Un controllo passa a PASS solo quando è su `main` con
CI verde; quelli di esercizio solo con la prova raccolta sulla VM.

| Controllo | Oggi | Cosa manca |
| --- | --- | --- |
| SEC-01 episodi | PASS, su `main` (PR #259) | — |
| SEC-02 token condiviso | **PASS**, su `main` (PR #260) | la produzione parte solo con Supabase; il token resta per `staging` e `prod-sim`, con un tenant |
| SEC-03 checkpoint | **PASS**, su `main` (PR #260) | tenant sempre nella chiave, `0046_checkpoint_owner` rinomina quelli esistenti |
| SEC-04 cancellazione | **PASS**, su `main` (PR #260) | chat e checkpoint in una transazione, anche eliminando processo, progetto o cliente; svuotare lo spazio toglie anche interviste ed evidenze |
| SEC-05 token admin | **PASS**, su `main` (PR #260) | nessun token admin o `VITE_` nel frontend; bundle costruito con token canary: 0 occorrenze |
| SEC-06 workspace | **PASS**, su `main` (PR #262) | `0047_workspace_rls`: RLS su ogni tabella con `tenant_id`; `backend/local_store.py` imposta il tenant a ogni transazione, `across_tenants` per code e link pubblici. scelta confermata da Sohayb il 2026-12-22 |
| SEC-07, 08, 09, 10, 12, 16 | PASS | — |
| SEC-11 ruoli DB | **PASS**, su `main` (PR #265) | ogni password del database in un solo servizio: `migrate`, `worker`, `app` |
| SEC-13 Neo4j, SEC-14 Mem0 | **PASS**, su `main` (PR #267) | `forget` tocca solo memorie del consulente; canary con due account su ogni lettura (`test_recall_two_accounts.py`, `test_gateway.py`: quello su Neo4j gira solo in CI) |
| SEC-28 percorsi dei file | su `main` (PR #264 e #267) | scrittura su `main` (PR #264); ora anche lettura e cancellazione solo nella cartella dello spazio di lavoro |
| SEC-30 ruolo unico del workspace | su `main` (PR #267) | l'app usa `delir_workspace_app`: righe e basta, non può togliere la RLS. Vedi sotto |
| Cancellazione completa (P0) | su `main` (PR #267) | eliminare un'intervista la toglie da memoria, Mem0, code, grafo e Fonti. Vedi sotto |
| SEC-15 tool distruttivi | **su `main`** (PR #261) | l'agente propone, la persona elimina col bottone (`backend/memory/person_confirmed.py`); vedi sotto cosa resta |
| SEC-17 upload | **PASS**, su `main` (PR #270) | lettura in un processo a parte con limiti, contenuto verificato per intero, docling senza rete verso i database. Vedi sotto |
| SEC-18 link cliente | **PASS**, su `main` (PR #272) | 30 giorni, un link attivo, revoca; contenuto a elenco chiuso. Vedi sotto |
| SEC-21 container e supply chain | **PASS**, su `main` (PR #273) | impronte fisse, nessun privilegio, i file caricati in un container a parte, scansione e prova dello stack in CI. Vedi sotto |
| SEC-25 invii, log e tracing | **PASS**, su `main` (PR #277) | log senza testi dei clienti, client fissati sul registro, rete senza uscita tranne `egress`. Vedi sotto |
| SEC-26 abuso e limiti | **PASS**, su `main` (PR #280) | ritmo per account e per indirizzo, posti insieme, spazio dei file, code eque. Vedi sotto |
| SEC-27 sessione | **PASS**, su `main` (PR #282) | uscire chiude la sessione sul server; un'ora senza attività o 24 ore dall'accesso e si rientra. Vedi sotto |
| SEC-19, 20, 22, 23, 24 esercizio | aspettano Sohayb | porte e TLS, cifratura dei volumi, secrets, backup remoto con restore, DPA e retention: servono la VM e i contratti |

**SEC-27, com'è fatto.**
1. `backend/auth/sessions.py`, chiamato da `_account_principal` (richieste, WebSocket, file grandi): ogni sessione di Supabase ha una
   riga in `workspace_login_sessions` (inizio e uscita, nessun token). Uscita, o più di `SESSION_MAX_HOURS` (24): 401.
   `POST /v1/auth/sign-out` chiude questa sessione o, con `everywhere`, tutte.
2. `LocalAuthGate` conta l'ora senza attività (`frontend/src/lib/idle.ts`), avvisa due minuti prima, toglie l'app dalla pagina ed
   esce. Una registrazione in corso conta come attività.
3. `deviceCopies.ts`: chi esce non lascia nel browser disegni e scenari (se un disegno non è salvato, lo si chiede prima). Se la
   sessione scade restano per il rientro, e si cancellano se entra un'altra persona. Una copia nuova va aggiunta lì.

Da sapere: l'esito si ricorda 30 secondi, quindi con più processi dell'app un'uscita vale negli altri entro quel tempo. L'ora senza
attività la conta il browser; sul server vale il limite di 24 ore. Una registrazione già aperta finisce anche se si esce altrove.
Restano nel browser la disposizione delle dashboard e i segni sul canvas. **Ruoli:** oggi un account è un solo spazio e ne è
padrone (`owns_its_workspace`), non ci sono colleghi a cui dare permessi diversi. Quando arriveranno, il ruolo entra in
`AuthPrincipal` da `_account_principal`, l'unico punto che decide chi è una persona.

**SEC-26, com'è fatto.** I numeri stanno tutti in `backend/rate_limits.py`. Accesi ovunque tranne in sviluppo
(per provarli lì: `DELIR_RATE_LIMITS_ENABLED=true`).
1. Per indirizzo, prima di sapere chi chiama (`AddressRateLimitMiddleware`): 1.800 richieste al minuto, 60 per il link
   del cliente. L'indirizzo è quello scritto dal proxy, `DELIR_CLIENT_IP_HEADER`.
2. Per account, dentro `require_principal`: 600 al minuto. Una rotta nuova è già coperta. Le rotte che costano hanno anche
   `Depends(limited(...))`; un test elenca quelle che lo devono avere.
3. Lavori insieme per account: 4 risposte di chat, 3 elaborazioni, 3 file, 2 trascrizioni. File e trascrizioni aspettano il turno.
   Il posto resta preso finché l'agente lavora, anche se il client chiude (`Place.hold`, per ogni thread che sopravvive alla richiesta).
4. Un corpo oltre 1 MB si legge solo dopo aver verificato chi lo manda (`IdentityBeforeBodyMiddleware`).
5. 5 GB di file per account; 50 simulazioni in attesa per account (100 in tutto), a turno fra gli account; la posizione mostrata segue lo stesso ordine.
6. Un account che ha usato metà del tetto giornaliero dell'installazione tiene in attesa il suo lavoro in background
   (lettura del significato dei file, grafo, piano, confronto), se anche altri usano DeliR: la chat di tutti resta accesa e la fonte
   dice «In attesa». Piano e confronto in attesa non lo dicono ancora. Vedi `CONTATORE.md`.

Da sapere: i conteggi sono in memoria, valgono con un solo processo dell'app e un riavvio li azzera. **Su AWS, se davanti
c'è un bilanciatore e non Cloudflare, `DELIR_CLIENT_IP_HEADER=X-Forwarded-For`**: altrimenti chiunque si inventa un
indirizzo. Il traffico che satura la rete lo ferma il proxy, non l'app.

**SEC-25, com'è fatto.** Tre livelli:
1. `backend/private_logs.py`, acceso da `backend.settings` fuori dallo sviluppo (e dal lettore dei file): di
   un'eccezione restano tipo e percorso, di un argomento numeri, UUID e nomi del codice, delle librerie solo chi ha
   scritto e da dove. Un nome o l'id di un progetto diventa `#` + i primi 12 caratteri del suo SHA-256: per trovare
   un progetto nei log, `printf %s <id> | sha256sum`. Un testo innocuo da tenere va passato in `Plain`.
2. `backend/llm/egress.py`: embedding, trascrizione e Mem0 ricevono l'endpoint dal registro; `configure_langsmith_environment`
   spegne ogni nome del tracing se non è acceso da noi.
3. `backend/egress_gate.py` e la rete `default` senza uscita: `ops/container_check.sh` lo prova sui container veri.

Da sapere: Supabase, LangSmith o Tavily vanno in `DELIR_EGRESS_ALLOWED_HOSTS`, o non si raggiungono. Un container su
due reti ha bisogno di `gw_priority: 1` su `outside` (Docker 28). `cloudflared` pure. Il DNS esce ancora: DNS firewall con la VM.

**SEC-15, com'è fatto.** Nessun tool elimina e nessun tool conferma. `delete` (interviste e note) e `forget`
(memorie) congelano il bersaglio in `pending_action`; la chat mostra l'elenco (`DeletionRequestNotice`) e il
bottone chiama `POST /v1/consultant-chat/sessions/{thread}/deletion-request/{id}/confirm`. L'id è quello
dell'elenco mostrato: se nel frattempo è cambiato, 409 e niente è eliminato. Schermate in `ux/sec-15/`.

Resta fuori, da sapere:

- `confirm_workspace_write` (crea clienti e progetti in «Chiedi approvazione») e i metodi (`confirm_save`) li
  conferma ancora il modello dopo il sì scritto. Creano, non cancellano; stessa strada se si vuole chiudere anche lì.

**Cancellazione completa, com'è fatta.** `erase.erase_episode` è l'unica strada per un'intervista. Un trigger (0023)
mette in coda la cancellazione da Mem0 per ogni riga di memoria che sparisce, da qualunque strada; il worker riprova. La
coda di ingestion perde il testo a lavoro finito. Prova: `tests/evidence/test_episode_delete_erases_evidence.py`. Resta:
- quello già scritto nelle chat e nelle versioni salvate del processo: l'avviso alla persona lo dice;
- una contraddizione che cita l'intervista con parole diverse da affermazione e citazione salvate non si riconosce;
- un file già confermato come fonte si elimina solo con il processo o il progetto (`SourceNotDiscardable`): da decidere
  se serve un'eliminazione da sola, con la sua schermata;
- se Mem0 rifiuta troppe volte, la cancellazione finisce fra i falliti e il pannello Stato la conta.

**SEC-06, cosa sapere.** Una tabella nuova con `tenant_id` e senza policy fa fallire
`tests/workspace/test_workspace_rls.py`. Un id scelto dal browser può essere già di un altro spazio e il database lo
nasconde: chi inserisce lo cerca con `across_tenants` (vedi `create_chat_session`). Le tabelle dei
checkpoint restano fuori: portano il tenant nella chiave (SEC-03).

**Seconda review (2026-12-22, commit `2494f27`), su `main` (PR #264).** Due rischi nuovi e due buchi della CI:
- SEC-28 (P1): `occurred_at`, scritto dall'agente, finiva intero nel nome del file (`episodic_store.py`); con `../`
  usciva dalla cartella. Corretto: solo un giorno valido, o oggi. I test falliscono senza la correzione.
- SEC-29, **chiuso il 2026-12-22**: Sohayb ha confermato che il pilota parte da un database vuoto. Varrebbe solo
  riusando un database con episodi precedenti alla 0045: il proprietario viene dal progetto di oggi, e
  progetti e processi non hanno una data di creazione che smentisca un id riusato. Nessuna migrazione puo'
  dimostrarlo: query da rileggere a mano in `docs/deployment-and-tenancy.md` (B7).
- Ripristino dei backup: in CI si saltava in silenzio (`postgresql-client-16` non trovato). Ora il job si ferma.
- `E2E login Supabase`: porta 54322 occupata sul runner. Porte riservate con `ip_local_reserved_ports`, dal 2026-12-25 al primo passo del job.
Ancora chiesto dalla review: le prove sulla VM (SEC-19, 20, 22, 23, 24).

**Prova con due account (2026-12-23), su `main` (PR #285).** Tre livelli:
- `tests/server/test_two_accounts_every_route.py`: legge le rotte dall'app e, per ognuna con un id, chiede con l'accesso
  di Bruno la cosa di Anna e una inventata. Le due risposte devono essere uguali e i dati di Anna restare com'erano.
  **Una rotta nuova con un id entra da sola:** se chiede un corpo, aggiungilo a `BODIES`; se usa un id nuovo, a `Account.fill`.
  Prova anche gli id nel corpo, elenchi e ricerca, il contesto che la chat dà al modello, la chiusura dell'account.
- `e2e-auth/two-accounts.spec.ts`: due persone col login vero di Supabase, anche una dopo l'altra sullo stesso computer (CI).
- Trovato e corretto: gli id numerati (`lavazza-2`) dicevano a un consulente che un altro segue già quel cliente. Ora ogni
  id ha una coda casuale (`new_id`). Quelli già salvati restano. Il seed degli e2e la toglie: le spec aprono indirizzi fissi.
- Resta: simulazioni, scenari, versioni e modelli di colonne hanno un numero progressivo comune a tutti. Dice quanto lavora
  la piattaforma nel suo insieme, non chi né su cosa.

**Terza review (2026-12-22, commit `6bbcd27c`).** Conferma RLS, backup e percorsi in scrittura; non vede ancora SEC-11.
I due residui che indicava (SEC-28 in lettura e cancellazione, SEC-30) sono corretti; resta la lista delle prove su AWS.
- SEC-29: chiuso, il pilota parte da un database vuoto.

**SEC-30, cosa sapere.** `delir_workspace` possiede le tabelle e lo usa solo `migrate` (`WORKSPACE_MIGRATOR_URL`); l'app e
il worker usano `delir_workspace_app` (`WORKSPACE_DATABASE_URL`). I permessi sulle tabelle future vengono da
`ops/postgres/init/02-workspace.sh`. Le tabelle dei checkpoint le crea la migrazione, non più l'app.
- Lo script gira solo su un volume nuovo. Un `.env` di prima vuole `DELIR_WORKSPACE_APP_PASSWORD`, e il ruolo va creato a
  mano (`ops/README.md`), oppure si riparte da un volume vuoto.
- In sviluppo senza quella password l'app resta il proprietario, come prima.
- `app.across_tenants` resta un'impostazione: chi esegue SQL arbitrario potrebbe comunque scegliersi il tenant, quindi un
  ruolo a parte per le letture fra spazi non aggiunge una difesa.

**Il pilota parte su AWS** (Sohayb, 2026-12-22), non sulla VM Oracle. Si configura dopo: prima il prodotto. Cosa creare e come dimostrarlo: `ops/aws.md`.
- Una EC2 arm64 da 16 GB, nessuna porta in ingresso, dischi cifrati, backup su S3 con una chiave che sa solo scrivere.
- `ops/aws_check.py`, da AWS CloudShell, è la prova per SEC-19, 20 e 23: scritto e provato con risposte finte, mai
  ancora su un account vero.
- Il backup non legge né cancella dal bucket: provato con rclone contro un S3 finto (solo PUT e POST).

**SEC-11, cosa sapere.** In produzione l'immagine ha quattro ruoli (`ops/docker/entrypoint.sh`): `reader` apre i file (SEC-21), `migrate` ha la password
di `delir_migrator` ed esce, `worker` ha quella di `delir_worker` e lavora ingestion, Neo4j e Mem0, `app` non ha nessuna
delle due. L'app legge le sue code dalle viste `v_app_*` (`0021_app_queue_views`, `backend/memory/projection_queues.py`).
- Trovato lavorandoci: `graph_outbox_dead_letter` era leggibile e scrivibile dall'app per tutti i consulenti, payload
  compresi. Chiuso nella 0021; un test fallisce se una tabella canonical nasce leggibile dall'app senza RLS.
- Memoria: app 768 MB, worker 384, migrate 128 (prima 1280 alla sola app). Misurati a riposo 347, 224 e 76 MB. Con
  Neo4j e Mem0 collegati e fonti vere va rimisurato sulla VM.
- Il worker scrive ogni 30 s in `worker_status` (0022) i suoi contatori e se un giro è fermo; l'app li somma ai suoi e
  mostra `canonical_worker:stopped` o `stalled`. Docker guarda un file toccato dallo stesso segnale.
- `restore.sh --live` ora si rifiuta con connessioni aperte e ripristina ogni database in una transazione, anche sopra
  uno schema più nuovo del backup.
- Mem0: la potatura cancellava dopo 14 giorni l'unico id della copia, e una cancellazione chiesta dopo diceva "ok" senza
  cancellarla. Ora toglie il testo e tiene l'id.

**SEC-17, cosa sapere.** Ogni file caricato si legge in un figlio (`evidence/confined.py`), senza password e con un tetto
di memoria, processore, tempo e risposta: anche PDFium, i log eventi e la risposta di docling. Misure e limiti in
`docs/deployment-and-tenancy.md`, «File caricati».
- Tre esiti: file da rifiutare, file troppo complesso (entrambi definitivi, con il motivo), guasto della macchina (503, o la
  coda riprova). Un codice di uscita sconosciuto conta come guasto della macchina.
- Un parser nuovo va dentro `confined_child.py`, mai chiamato dall'app. `parse_xlsx` e `read_table` diretti sono per i test.
- In produzione quel figlio gira in un container a parte (SEC-21, qui sotto); in sviluppo, senza `FILE_READER_URL`, resta
  accanto all'app.
- Mai provato con Docker vero: la rete `readers` è verificata sulla configurazione. Al primo avvio della produzione
  controllare che docling parta senza Internet e che `docker exec delir-docling` non raggiunga `postgres`.
- Memoria: app 2 GB per i log grandi (M2), `file-reader` 1 GB (totale 13,2 GB sui 16 della macchina).

**SEC-18, cosa sapere.** Il link era già a posto su codice (256 bit, solo l'impronta nel database), revoca e un solo link
attivo. Corretti tre residui in `workspace_services/owner_dashboard.py`:
- del disegno passa solo l'elenco `_PUBLIC_*`, cioè ciò che legge `plainProcess.ts`. Se la pagina del cliente deve mostrare
  altro, va aggiunto lì: prima uscivano script, assegnatari e i passi interni dei sotto-processi;
- le versioni portano solo la data, una per giorno: il testo di ogni salvataggio lo scrive l'agente e nessuno lo rilegge;
- il link dura 30 giorni invece di 180: chi lo invia legge chi può aprirlo e fino a quando, e quando scade lo vede nella
  pagina di consegna (`expired_at`).
Restano scelte di prodotto: il cruscotto segue il lavoro in corso (non è una copia fissata all'invio), e senza una scelta
del consulente mostra l'ultima simulazione conclusa. L'anteprima mostra sempre ciò che vede il cliente.

**SEC-21, cosa sapere.** `ops/container_check.sh` accende lo stack `staging` da un database vuoto e guarda i container
veri: è la prova del controllo, e gira in CI (job «Container images»). Docling resta fuori dalla prova: pesa troppo.
- **Trovato lavorandoci: il primo avvio in produzione non partiva.** Su un database vuoto `migrate` cercava l'indirizzo
  dell'app, che non ha (SEC-11), e poi finiva i 128 MB. Corretti `scripts/migrate.py` e il limite (320 MB, misurati 180).
- `file-reader` (`backend/reader_service.py`) apre i file caricati: nessun segreto, nessun volume, una rete dove c'è solo
  l'app. Non deve importare `backend.settings`: un test lo controlla.
- Tutti i container: `cap_drop: ALL`, `no-new-privileges`, utente non root. Postgres parte da root per i permessi del
  volume e poi scende. L'immagine di DeliR è in sola lettura, con `/tmp` in memoria; i file in arrivo
  dell'app si appoggiano sul volume (`TMPDIR`).
- Immagini e action fissate per impronta. Le aggiorna Dependabot (`.github/dependabot.yml`), una PR a settimana per gruppo.
  Aggiornando `ops/prosimos/runner/requirements.txt` va rigenerato `requirements.lock` (il comando è in testa al file).
- Una vulnerabilità grave già corretta nelle nostre immagini ferma la CI. Se non ci tocca, va in `.trivyignore.yaml` con
  motivo e scadenza. Postgres, Neo4j e docling non sono scansionate: le corregge solo chi le pubblica.

**Prossimo, in codice:** niente di aperto. SEC-19, 20, 22, 23, 24 aspettano Sohayb (server,
contratti con i fornitori).

## DRIFT-01

Meta (PLAN): su `existential-drifts`, `cdrift-set`, `cdlg-drift-val` con `cdrift-evaluation`: F1 con
tolleranza dichiarata, ritardo medio, falsi allarmi per 1.000 casi; baseline pubblicate riprodotte prima di
misurare DeliR. Scheda con le regole in `LOG.md` (tolleranza 200 casi, scritta prima della misura).

Codice in `tests/simulation/benchmark/drift/`: `framework.py` (il metro, importato dalla cache: il repository
non ha licenza), `reproduce.py` (A: tabella pubblicata ricalcolata; B `--rerun`: approcci rieseguiti),
`detectors.py` (i pubblicati all'impostazione della tabella), `sets.py` (i tre set con la verità, senza pm4py),
`delir.py` (`change_point` di B3.3, `delir` e `delir_seg`), `measure.py` (`detect`, `published`, `score`).

Ambiente: `/var/tmp/delir-drift/venv` (Python 3.10, requirements del framework senza i grafici, `numpy<1.24`)
per il framework e i rilevatori pubblicati; DeliR gira con `uv run --project .`. Dati: `fetch cdrift-set
cdlg-drift-val existential-drifts cdrift-evaluation`; CDLG va riunito (`zip -s 0 val.zip --out val_full.zip`,
poi `unzip -d logs`), existential estratto (`tar xf`). Risultati in `<cache>/drift01/`.

Stato (2026-12-18, chiuso): le 8 baseline riprodotte (A tabella, B riesecuzione 24/24 log per tutte). DeliR
misurato sui tre set con riferimenti; tabella in `LOG.md`. `delir`: F1 0,71 su cdrift (pubblicati 0,54-0,85), 0,50
su existential (migliore dei riferimenti), 0,14 su CDLG (un cambio per log). `delir_seg`: richiamo 92-97% ma
troppi falsi allarmi col rumore. Per B8 serve un criterio d'arresto robusto: si misura con `measure.py`.

## GT-01

Meta (PLAN): generatore SimPy indipendente dal motore di DeliR con le 8 dimensioni del radar;
almeno 50 aziende sintetiche × 3 interventi con To-Be nascosto; almeno 2 generatori non
derivati da Prosimos (SimBank, Declare); cause delle attese e parametri veri salvati; scenari di
sviluppo separati da quelli della validazione finale, congelati per hash prima dell'uso.

Progetto (in `tests/simulation/benchmark/ground_truth/`, solo ricerca, mai nel prodotto):
- `company.py`: l'azienda come dati (arrivi, risorse, control flow ad albero, attese, drift,
  qualità dei dati, fonti dichiarate); `sample.py` la estrae da un seme, stratificata perché ogni
  variante di ogni dimensione cada sia nello sviluppo sia nella validazione finale.
- `simpy_generator.py`: simulazione SimPy con dispatcher proprio (calendari, assenze, competenze,
  multitasking, priorità, batching, timer esterni); ogni attesa si divide nelle 5 cause di Kronos
  (contesa, indisponibilità, priorità, batching, estranea) e si salva.
- `interventions.py`: 3 interventi per azienda (organico, automazione, capacità, routing); il
  To-Be si simula con gli stessi semi (CRN) e se ne salvano i KPI veri e l'effetto, mai dati a DeliR.
- `observe.py`: il log che DeliR vede (eventi mancanti, rumore, censura) separato dalla verità.
- adattatori `simbank_adapter.py` (politiche di intervento, esiti controfattuali) e
  `declare_adapter.py` (tracce da MINERful, Java, GPL-3.0: solo eseguito, mai copiato).
- `build.py dev|final`: costruisce le aziende nella cache (`<cache>/gt01-<split>/<id>/`: log As-Is
  osservato, brief del consulente, verità, eventi veri con le cause). `dev` scrive
  `ground_truth/manifest.json`; `final` congela le aziende finali in `protocol/gt01.lock.json`
  (chiuse dalla guardia di `protocol.py` come gli holdout, impronta in PROTOCOL.md §13).
  Dimensioni: SimPy 30 sviluppo / 20 finali, Declare 5 / 3, SimBank 3 / 3 (5.000 casi), semi 1-5.

Fatto (2026-12-18), meta raggiunta: 64 aziende (38 sviluppo, 26 finali) x 3 interventi, generatori
SimPy, Declare e SimBank, tutte le varianti in entrambi gli split, 26 test verdi. Le aziende finali
sono congelate in `protocol/gt01.lock.json` (impronta in PROTOCOL.md §13): non si aprono e non si
rigenerano (`sample.plan("final")` rifiuta) fino alla valutazione finale di CF-01, una volta.
Per usarle in sviluppo: `build.py dev` (2,5 min con 4 processi) ricrea la cache; il manifest dice
le impronte attese. Cambiare il generatore cambia le impronte di sviluppo (si rigenera il manifest)
ma non tocca le finali: rifarle è `--refreeze`, decisione di Sohayb.

Ambiente: `/var/tmp/delir-gt01/venv` (Python 3.12, simpy 4.1.1, pandas, pm4py 2.7.8.1 per SimBank);
servono Java 21 e i dataset `declare-log-generator` e `simbank` nella cache.

## Prompt per i prossimi agenti

Ognuno in una sessione nuova sul repository `eng-suso/bk-gpt`, dal `main` aggiornato.

Nessun prompt aperto: G3b e RAD-01 + PROTO-02 sono chiusi. Il prossimo punto parte da
`PLAN.md` e dalla sezione `## G3b` qui sotto.

## ANA-01 verità analitica del motore (fatto il 2026-12-17, `ccr-f1117eef-2iqafa`, PR #246)

Meta: su M/M/1, M/M/c e una rete di Jackson il simulatore riproduce Wq, W e utilizzo della formula
entro 3 errori standard Monte Carlo, su Prosimos (ENG-02 non c'e' ancora) e con QueueSim come
comparatore indipendente.

- Ambiente: venv Python 3.12 con `ops/prosimos/runner/requirements-test.txt` in
  `/var/tmp/delir-ana/venv` (Prosimos 2.1); QueueSim dalla cache dei dataset
  (`~/.cache/delir-datasets/queuesim`, Apache-2.0, `scripts/fetch_datasets.py`).
- Disegno: una specifica di rete (stazioni con c serventi e servizio esponenziale, instradamento,
  arrivi di Poisson) produce le formule (equazioni di traffico + Erlang C di `advisor._mmc_wait`), il
  modello Prosimos (BPMN + IR) e il modello QueueSim. Repliche indipendenti, warm-up scartato.
- Codice: `tests/simulation/benchmark/analytic/` (`queueing.py` formule e misure, `scenarios.py` le tre
  reti, `prosimos_engine.py`, `queuesim_engine.py`, `run.py`, `report.py`).
- Prove esplorative (non il protocollo): Prosimos 10 × 20.000 casi, 21 misure su 21 entro 3 SE
  (|z| <= 1,4); QueueSim 10 × 20.000 senza warm-up: attesa in Istruttoria a -3,2 SE, a 10 × 200.000
  tutto entro (|z| <= 2,5). Trovati in QueueSim: `build_network_model` non manda un'uscita unica
  al Dispose, `statistic_station_residence` resta 0 (aggirati nell'adattatore).
- Protocollo fissato prima della misura finale: semi 1..30; Prosimos 50.000 casi per replica con
  10% + 10% scartati; QueueSim 200.000 arrivi.
- **Misura finale (2026-12-17): meta raggiunta**, 34 misure su 34 entro 3 SE (`results.md`).
  Prosimos: |z| massimo 2,00 (tempo in sistema del caso, Jackson), 12 minuti. QueueSim: |z| massimo
  2,83 (attesa M/M/3), 4,5 minuti; i suoi scarti sono quasi tutti negativi, coerenti con la partenza a
  vuoto senza warm-up.
- CI: il job `prosimos-runner` esegue `tests/simulation/benchmark/analytic` (semi fissi, 10 repliche, soglia
  5 SE, ~20 s): guardia di regressione, coglie un servizio sbagliato del 5%; la meta resta il protocollo.
- Per ENG-02: un motore nuovo e' una funzione `run(network, cases, seed)` che restituisce le visite (o le
  medie) e un ramo in `run.replica`; poi `run.py --engines <nuovo>` e `report.py`.
- Aperti, fuori dal punto: i due difetti di QueueSim (`build_network_model` con un'uscita unica al Dispose,
  `statistic_station_residence` mai riempita) si possono segnalare a monte; il rimedio al pacchetto
  `tests` di wittgenstein nel venv del runner e' ora in due forme (`run.py` e
  `test_simulation_ir_engine.py`): una sola, o togliere `site-packages/tests` nel job, e' una pulizia.

## PERF-01 benchmark computazionale (fatto il 2026-12-17, `ccr-f1117eef-2iqafa`)

Meta: script di misura → **raggiunta**. Driver `tests/simulation/benchmark/perf01/run.py` sul banco di
G3b, invariato: le 9 configurazioni su BPIC 2019 a 1.000, 10.000, 100.000 casi e intero (251.463 casi su
251.734, quelli con ogni evento fra 2018-01 e 2019-01), con tempo di discovery, tempo di simulazione,
picco di memoria e le distanze di B2 accanto; `perf01/report.py` scrive `perf01/results.md`, che ha anche
il costo di G3b sui 25 log di sviluppo accanto alla fedelta'. Rilanciare: `uv run python
tests/simulation/benchmark/perf01/run.py --sizes <casi>` (una dimensione grande alla volta: 15 GB di
macchina, 12 GB di budget), poi `report.py`. Venv di ricerca in `/var/tmp/delir-g3b/envs`.

Cosa dicono le misure:
- **Nessuno strumento esterno scala oltre qualche migliaio di casi su BPIC 2019**: da 10.000 casi in su
  SIMOD, ProSiT e AgentSimulator superano tutti i 12 GB del §6 (SIMOD in 18-34 minuti, ProSiT in
  14-38, AgentSim in 2-17). Fuori budget e' misurato sull'albero dei processi della sola configurazione.
- A 1.000 casi misurano tutti tranne AT-KDE (2 giorni di arrivi, ne servono 14) e ProSiT con regole
  (nessuna variabile per l'albero); W1 e NGD li' non sono identificabili, su AED e CED SIMOD perde su una
  metrica e ProSiT senza regole e AgentSim ne vincono una contro "B = A".
- "B = A" scala con k = 1,18 (70 s sul log intero): il motore del gemello non e' il collo di bottiglia,
  lo e' la discovery.
- Su G3b (25 log, fase test) la discovery di SIMOD ha mediana 152 s e picco fino a 11,5 GB.
- Il lettore del prodotto `backend.eventlog.readers.read_xes` costruisce tutto l'albero XML: non regge
  un file da 728 MB come BPIC 2019 (`perf01/xes_stream.py` legge in streaming in 21 s).

Decisione di Sohayb (2026-12-17): la pulizia di BPIC 2019 resta, via i 271 casi con eventi fuori
2018-01 / 2019-01 (date come 1948 o 2020); `perf01/run.py` `clean()` la applica.

Lasciati dalla revisione, perche' toccano il banco condiviso di G3b: uno schema unico per `cost`
(anche nei fallimenti `discovery_seconds`, clamp di -0 alla fonte), `prepare(..., work=)` al posto di
`mock.patch.object(g3b, "WORK")` (anche in B3.1), `_done` e `_split` pubblici, `prepare` che libera
`flagged`. Una revisione con base sbagliata ha trovato sei rilievi su codice gia' su `main`, non di
PERF-01, da guardare in un punto loro: in `process_sources.py` (domanda senza risposta presa come
risposta; titoli accumulati oltre `PASSAGE_CHARS`), `b3_2/report.py` (scheda 5 sparisce se non misurata
su tutti i log), `protocol.py` (`train_validation_complete` con meno di due casi ferma il driver),
`license_audit.py` (scrive il report prima di uscire con 1; licenza in tabella pyproject non letta).

## LIC-01 audit delle licenze (in revisione da Sohayb dal 2026-12-16, `ccr-f1117eef-2iqafa`)

Meta: report generato da uno script ripetibile, rivisto da Sohayb. **La prima meta' e' raggiunta, manca la
rilettura di Sohayb.** Script `scripts/license_audit.py` (test in `tests/licenses/`), uscite in
`docs/vpt/lic-01/REPORT.md` e `inventory.json`. Rigenerare: `uv run --frozen python scripts/license_audit.py`
(scarica metadata e distribuzioni da PyPI in `~/.cache/delir-license-audit`; `--offline` rilegge solo la cache;
esce con 1 se una licenza non e' stata letta). Due esecuzioni (in rete e `--offline`) danno lo stesso inventario.

Misura: 1339 pacchetti in 10 ambienti (backend, runner, frontend nel prodotto; dev e quattro ambienti di
ricerca fuori), piu' 19 componenti di simulazione e discovery verificati al commit fissato e 3 immagini dei compose.

Decisioni che servono a Sohayb:

1. **Prosimos 2.1.0, il motore del runner, non ha licenza** (PyPI, wheel e repository al commit `7663688`):
   senza licenza non c'e' permesso d'uso. Proposta: resta solo per l'MVP e i test con le aziende, senza
   consegnare l'immagine del runner a terzi; ENG-02 lo sostituisce (SimPy e salabim sono MIT, verificati).
2. **pylint (GPL-2.0) e astroid (LGPL)** entrano nel runner solo perche' Prosimos li dichiara; il runner non
   li usa. Si possono togliere subito installando Prosimos senza dipendenze.
3. **Neo4j community (GPL-3.0)** va bene come servizio separato non modificato; in una consegna on-prem va
   offerto il sorgente.
4. Il runner non ha un lock: le sue dipendenze transitive cambiano nel tempo (`--exclude-newer` per fissarle
   nell'audit). Backend e frontend sono permissivi salvo copyleft debole da tenere senza modifiche
   (psycopg LGPL, certifi/tqdm/orjson MPL).

Fuori dal prodotto: pm4py (GPL/AGPL), cvxopt (GPL), POWL (AGPL), declare-log-generator (GPL);
das-rp, cdrift-evaluation e simbank senza licenza nel repository, solo studio. Manifest e radar aggiornati.

## B3.3 control flow sound (sospeso NO-GO il 2026-12-17 fino agli arrivi di B3.1, `ccr-9d2a9271-ssadgn`)

Scheda B3.3-1 nella voce del 2026-12-17 di `LOG.md`. Candidato `b33_flow`: il BPMN di `b3_3/discovery.py`
(catena di Markov sui passi del caso con paralleli dal tempo, sound per costruzione) dato a SIMOD con ritardi
estranei come modello; base `simod_extr` sulla stessa cache.

- **Scheda 1: NO-GO in validazione** (24 log; bpic2012 non lanciato, il verdetto non cambia). VAL-01 ovunque;
  NGD 13 vince / 5 pari / 4 perde (i Loan_Application); guardia CED perde su 6 log, W1 e AED su 3, RED su 2.
  Budget di validazione: 1 su 20.
- **Diagnosi fatta** (voce del 2026-12-17 in `LOG.md`): CED peggiora perché il secondo SIMOD rifà calendari e
  ritardi (non il control flow); i Loan perdono per l'ordine dentro i paralleli. Pronti nel codice, testati, non
  misurati: `b33_flow2` (nostro BPMN + resto dello scenario della base, `transplant`) e i rami per partizione
  (`discover(..., partition=True)`).
- **Scheda 2: NO-GO in validazione** (`b33_seq`, voce del 2026-12-17 in `LOG.md`). NGD 17 vince / 4 pari / 1
  perde (Loan_Application_1_timer, deriva degli ordini fra train e validazione); guardie: CED perde su 7 (i
  cinque Insurance con scarti piccoli e IC stretti, i due BPIC W), W1/RED/AED su 2. Valutazioni: 2 su 20.
- **Decisione di Sohayb sul blocco CED (2026-12-17): «tutte e 3».** (1) Si rimisura B3.3 sugli arrivi di B3.1
  quando B3.1 chiude GO (oggi non ha un componente GO); (2) regola nuova per le schede da qui: la guardia CED conta
  su un log solo se gli arrivi della base reggono, CAR della base in validazione <= 48 h (fra i 24 log la base sta
  a <= 27,5 h o >= 104 h: la soglia cade nel vuoto e non dipende dal candidato; con questa regola le schede 1 e 2
  restano NO-GO); (3) scheda 3 sul control flow.
- **Scheda 3: NO-GO in validazione** (`b33_m2`: memoria 2, cambio di regime con G-test, blocchi come scelta fra
  gli ordini, scenario della base trapiantato; cache `b33_m2_model` e `b33_m2`; guardia CED solo dove la CAR della
  base è <= 48 h, `report.py`, `CED_WHERE_ARRIVALS_HOLD`). NGD 16 vince / 6 pari / 0 perde; guardie: AED perde su 3
  (AcademicCredentials, BPIC_2017_W, Insurance_Claims_5_timers), CED su 2 (BPIC_2012_W, Insurance_Claims_5_timers),
  RED su 1. bpic2012 non lanciato. Valutazioni: 3 su 20. Numeri e ipotesi per la scheda 4 nella voce del
  2026-12-17 di `LOG.md`.
- **Scheda 4 non lanciata** (2026-12-17): l'hold-out (voce del 2026-12-17 in `LOG.md`) la prevede NO-GO:
  `min_recent=100` sistema AcademicCredentials, ma nessuna variante del control flow batte la base su CED di
  BPIC_2012_W e AED di BPIC_2017_W, e Insurance_Claims_5_timers usa già la sconfitta ammessa su entrambe (lì
  perdono i timer della base, non i percorsi).
- **Decisione di Sohayb (2026-12-17): B3.3 sospeso fino a B3.1.** Le sconfitte rimaste sono di tempi (timer e
  calendari della base), non di control flow. Quando B3.1 chiude GO: scrivere la scheda 4 in LOG con
  `b33_m2n` (configurazione pronta in `run.py`, fuori dalle configurazioni di default con `WAITING`) sugli arrivi
  di B3.1, poi `run.py --configs b33_m2n` sui 24 log. Valutazioni usate: 3 su 20.
- Dopo la code review del 2026-12-17: le scelte del G-test separano l'ordine nel blocco dal passo dopo (i tagli
  sui log restano gli stessi della scheda 3); le cartelle in cache portano l'impronta di `discovery.py` e delle
  opzioni, quindi le cache vecchie (`b33_model`, `b33_seq_model`, `b33_m2_model`, ...) non si riusano più.
- Comandi: `uv run python tests/simulation/benchmark/b3_3/run.py --logs <log> --phases validation_complete`,
  poi `b3_3/report.py`. Le cache delle discovery sono in `/var/tmp/delir-g3b/work/<log>/validation_complete/`,
  con l'impronta del codice nel nome.

## B3.2 chiuso NO-GO sui reali (2026-12-17, decisione di Sohayb; schede 4 e 5 del 2026-12-15/16, `ccr-9d2a9271-ssadgn`)

**Chiuso il 2026-12-17:** Sohayb ha scelto di chiudere B3.2 come NO-GO sui reali e passare a B3.3. La meta resta
quella scritta (non abbassata); la strada (b) non è presa. Sui sintetici l'attribuzione per causa è GO. Quello che
segue è lo stato alla chiusura.

Sohayb ha scelto la strada (a): validazione di W1 e RED fatta di casi completi (§5 di `PROTOCOL.md`,
`protocol.train_validation_complete`). Scheda 4 ed esito nella voce del 2026-12-15 di `LOG.md`.

- **Esito: NO-GO in validazione**, test non lanciato. Scelta v6 (β calibrato sui casi completi): W1 pari sui due
  BPIC, RED pari su BPIC 2012 W e perde su BPIC 2017 W, CED perde su 2 log; AcademicCredentials NOT VALIDATED su
  W1 e RED (cambio del processo nella finestra, dichiarato prima).
- **La correzione funziona:** la validazione non premia piu' i ritardi corti (v2-v4 perdono di molto) e β va al
  bordo alto della griglia, la direzione del test. Il limite ora e' la meta: l'attribuzione arriva alla pari con
  SIMOD, non lo batte.
- **Scheda 5 (2026-12-16), β fino a 3: NO-GO.** La calibrazione sceglie β = 1 su tutti i log (oltre sale): il
  bordo non era il limite, v7 = v6.
- **Deciso da Sohayb (2026-12-17):** chiuso NO-GO sui reali, si passa a B3.3. Budget non usato: 14 valutazioni.
- Comandi: `uv run python tests/simulation/benchmark/b3_2/run.py --logs <log> --phases validation_complete --configs ...`,
  poi `b3_2/report.py`; il test della scheda 4 ha la sua fase `test_complete` (risultati suoi, cache delle discovery di `test`, vuota in un container nuovo). Il venv `simod` basta (`setup_envs.sh` si ferma su ProSiT, non in cache).
- Il branch del prodotto `claude/b3-2-perche-si-aspetta-prodotto` non c'e' piu' su GitHub: «Perché si aspetta»
  va rifatto da `b3_2/waiting.py`.

## P2 latenza della delega (in corso dal 2026-12-13; prima parte unita su main, ripreso 2026-12-14 su `claude/p2-delega-ripresa`)

Punto P2 di `docs/agents/ANALISI_HARNESS_AGENTI.md`. Meta: sul banco i compiti con delega
dimezzano i secondi e i token in ingresso senza perdere compiti superati.

- Diagnosi misurata (profilo per chiamata): lo specialista **non** riparte con un contesto
  grande (5-15k token). I costi sono chi delega che rilegge il suo contesto (nel Processo
  48k token) per riscrivere il rapporto, il rapporto scritto due volte, il router (3-5 s per
  turno, ~300 token di testo libero) e, nel Processo, una prima chiamata da 48k solo per
  decidere di delegare.
- Fatto: `answer_directly` nella delega (lo specialista risponde lui, in streaming; chi
  delega chiude il giro), skill aggiornate. Prova singola: -31% secondi, -40% token sui
  quattro compiti con una delega.
- Fatto anche: il Consulente ha nel contesto progetti e processi con i loro id (delega al primo
  passo); lo specialista che risponde lui va dritto alla risposta.
- Banco 2026-12-13, `medium`, un giro per parte, compiti con delega confrontabili (5; il
  confronto su main e' caduto per un errore di rete): main 124,7 s e 461k token, branch
  101,6 s (-19%) e 300k (-35%); superati 13/18 -> 14/18, nessuno perso. Meta non raggiunta.
- Resta: il router (3-5 s e ~300 token di testo libero a ogni turno) e' il costo fisso piu'
  grande; lo specialista legge in 2-4 giri. Sohayb: router dentro P2 (2026-12-13).
- Router (85194ef): lo schema nasconde i campi che il runtime non legge; il router scrive una
  frase di motivo e la capability. Processo 499→162 token in uscita, 5,0→2,6 s; Consulente
  304→158, 3,2→1,9 s. Profili: fiducia 19,3 s/70k, progetto 15,6 s/43k, domanda 17,3 s/35k.
  I ~2 s prima del router erano la costruzione del grafo a freddo (1 s, una volta per processo).
- Banco completo medium, un giro (branch dopo il router contro main): sui 5 compiti di delega
  confrontabili 124,7→84,0 s (-33%), 461k→275k token (-40%); superati 13/18→16/18, nessuno
  perso (guadagnati confronto_tra_processi, niente_web, soglia_non_detta). Meta non ancora presa.
  Per compito: fiducia 40,5→23,0 s; domanda 19,9→10,9; niente_web 31,1→19,3; alternativa
  14,3→13,5; progetto 18,9→17,3. Restano indietro alternativa e progetto: li' pesa la chiamata
  del macro agente (Processo 49,5k token, 3,6 s) che serve solo a scrivere `delegate`.
- 1d6c6d8: lo specialista che risponde legge in un giro (regola nel contratto).
- Varianza alta fra giri (fiducia 70k o 148k token; niente_web una volta 181k token e 10k in
  uscita): la meta va misurata con `DELIR_BENCH_REPEATS=3` sui 6 compiti di delega, main e branch.
  Il primo tentativo (2026-12-13) si e' fermato sul limite di spesa del progetto OpenAI: dal
  secondo giro ogni chiamata torna "enforced spend limit". Serve che Sohayb alzi il limite.
- 2026-12-14: limite alzato. In corso il banco ripetuto (3 giri, 6 compiti di delega, `medium`),
  in sequenza: base = main prima di P2 (e391240) poi main con P2 (7407227).
  Primo tentativo del 14 fermo sul limite; rilanciato dopo l'aumento.
- Banco ripetuto 2026-12-14 (3 giri, 6 compiti di delega, medium), base e391240 contro main 7407227,
  medie per compito: secondi 199,5 -> 142,6 (-29%), token in ingresso 664k -> 412k (-38%).
  Superati 13/18 -> 14/18. Per compito: alternativa -36% s/-39% tok; confronto -21/-19 (1/3->2/3);
  domanda -45/-60; fiducia -45/-45 (2/3->3/3); niente_web -20/-45 (1/3->0/3); progetto -14/-39.
  **Meta non presa** (serve -50% su secondi e token, nessun compito perso).
- niente_web: fallisce sul criterio "lista", che e' giusto (sezione D di
  a3_francesca_neri_acquisti.md: "ho una lista di nomi"). Causa misurata: nel banco il grafo
  canonico non e' configurato, `retrieve_process_*` tornano vuoti, e `get_process_semantic_context`
  restituisce 660k caratteri troncati dal tetto per risultato: la sezione D (carattere 31k) a volte
  non c'e'. Instabile anche sulla base (1/3): problema di lettura delle fonti, non della delega.
- Dove vanno i secondi ora (profilo niente_web, 25 s): router 2,0; consulente 3,3; specialista
  lettura 3,8; specialista risposta 12,9 s con 1139 token in uscita. Il grosso e' la risposta
  finale: saltare il macro agente da sola non dimezza i secondi.
- Sohayb (2026-12-14): avanti con (1) ricerca nel testo delle fonti e (2) risposte piu' asciutte.
  (1) 459d089: `search_process_sources` allo specialista del processo (non alla chat Processo,
  che ha un tetto di 9 strumenti): paragrafi delle fonti con la loro domanda, ordinati per parole
  in comune; sul banco trova la sezione D di Francesca ("lista di nomi"). (2) Contratto della
  risposta diretta: al massimo 150 parole per una domanda puntuale.
  Da misurare: il profilo si e' fermato di nuovo sul limite di spesa OpenAI (2026-12-14, dopo
  i due banchi da 3 giri). Poi: banco ripetuto su questo branch contro 7407227; se i secondi
  restano sopra la meta, ragionamento un livello piu' basso per lo specialista che risponde.
- 2026-12-14, sessione successiva (`claude/festive-bell-8ni1xo`, = `claude/p2-delega-ripresa`):
  prima del banco una chiamata di prova a OpenAI torna ancora `project_spend_limit_exceeded`.
  Banco non lanciato. Da fare appena il limite e' alzato: stack con `scripts/vpt_stack.sh start`,
  poi `DELIR_LIVE_LLM=1 DELIR_TEST_LLM_ALLOW_OPENAI=1 DELIR_BENCH_REPEATS=3 DELIR_BENCH_REASONING=medium`
  con `DELIR_BENCH_ONLY` sui 6 compiti di delega, su questo branch e su 7407227.
- 2026-12-15: banco ripetuto fatto, tre versioni lo stesso giorno (3 giri, 6 compiti, medium,
  giudice spento), rapporto in `docs/agents/bench/2026-12-15-p2-ripetuto.md`. Per giro: base
  e391240 203,4 s/598k, 17/18; main 7407227 133,5 s/395k, 14/18; branch dce652a 116,4 s/450k,
  16/18. Branch contro base -43% secondi, -25% token: **meta non presa**. Senza il confronto
  -60%/-47%. Resta `confronto_tra_processi` (60 s, 203k, 2/3): due deleghe in fila, rapporti
  lunghi riletti dal Consulente, `get_workspace_overview` superfluo, un giro con quattro deleghe.
  Prossima leva da decidere con Sohayb: deleghe del confronto in parallelo e rapporto corto
  (fatti, non prosa) quando il Consulente deve ancora comporre la risposta.
- 2026-12-15, fine sessione: unita su main solo la parte misurata (ricerca nelle fonti e
  risposta in 150 parole), dopo code-review, simplify e security-review. Il fix del confronto
  (deleghe in parallelo nello stesso passo, id dalla mappa senza `get_workspace_overview`,
  rapporto corto: risposta <=120 parole, <=6 fatti) e' scritto e testato ma non misurato:
  sta in quattro commit da riapplicare sul branch ripartito da main. Per misurarlo: un
  profilo di `confronto_tra_processi` (~0,2M token), poi solo il branch 3 giri (~1,1-1,4M)
  contro i numeri di e391240 qui sopra. Stimare la spesa e chiedere a Sohayb prima.
- 2026-12-16: Sohayb ha dato il via alla misura. Fix del confronto riapplicato su
  `claude/festive-bell-8ni1xo` sopra main a91693e (tre commit: politica di delega, contratto
  del rapporto corto, test delle deleghe insieme); `tests/agents` 621 passati. Misura non
  partita: una chiamata di prova a `gpt-5.6-luna` torna ancora `project_spend_limit_exceeded`.
  Appena il limite e' alzato: `scripts/vpt_stack.sh start` (il comando resta appeso dopo
  l'avvio del runner: controllare con `status`), profilo con
  `scratchpad/prof/profile_confronto.py` (~0,2M token, `USAGE_HARD_CAP_DAILY_TOKENS=0`), poi
  banco sul solo branch, 3 giri, 6 compiti di delega, medium, giudice spento (~1,1-1,4M).
- 2026-12-17: limite alzato. Stack ricreato (container nuovo), azienda di prova nuova
  `t-bench-d4bc634c`. Profilo di `confronto_tra_processi` sul fix: 38,7 s, 165k token in
  ingresso (104k in cache), 12 chiamate; due `delegate` nello stesso passo, niente
  `get_workspace_overview`, rapporti da ~770 token. Contro il 15: branch 59,8 s/203k, base
  61,3 s/137k. In corso il banco sul solo branch (3 giri, 6 compiti, medium, giudice spento).
- Banco 2026-12-17 col fix (rapporto `docs/agents/bench/2026-12-17-p2-confronto.md`): 93,6 s
  e 394k per giro, 18/18. Contro la base e391240: -54% secondi (meta presa), -34% token
  (meta non presa), nessun compito perso. Il confronto scende a 36,5 s/159k, 3/3, ma resta
  l'unico sopra la base nei token; senza il confronto -49% token. Prossima leva: i due
  `plan_update` di fila dopo le deleghe (ogni chiamata rilegge il contesto del Consulente).
- 2026-12-17, dopo l'unione del fix (PR 242): un confronto per delega non scrive piano
  (`how_to_act.md`, `delegation_policy.md` punto 5). Profilo: 37,6 s, 116k token (era 165k),
  9 chiamate (erano 12), nessun `plan_update`. Banco (3 giri): 87,6 s e 353k per giro, 18/18;
  contro la base -57% secondi, -41% token. Il confronto scende a 31 s/112k, sotto la base.
  Meta dei token ancora mancata (serve 299k). Prossima leva: `alternativa` e `fiducia`
  (75-76k ciascuno, deleghe a experiment e twin).
- Prossima leva se la meta resta lontana: per una domanda in sola lettura il router manda
  dritto allo specialista (salta la chiamata del macro agente). Tocca H1.3 (la delega e' del
  macro agente): da decidere con i numeri ripetuti in mano.
- niente_web fallisce a volte solo sul criterio "lista" della risposta (decisione aperta).
- Leve rimaste: domande sulla simulazione dalla chat Processo dritte allo specialista;
  il Consulente che trova l'id del processo senza `get_workspace_overview`; risposte
  piu' asciutte. Il testo libero del router e' un punto a se' (tocca ogni turno).

## H1.4 (fatto: meta raggiunta e PR #229 unita il 2026-12-11; dal 2026-12-10, `claude/great-sagan-tf9mz7`, PR #229)

Punto H1.4 di `docs/agents/ANALISI_HARNESS_AGENTI.md`: ragionamento con i tool via API
Responses e un solo instradamento. Meta: chiamate di instradamento per turno ≤ 1, errori di
rotta sul banco ≤ 5%. Preso con Sohayb dopo E1.1 (E1.1 resta aperto sulle sue tre decisioni).

Stato al 2026-12-11, tutto nella PR #229 (review e simplify fatti, voci nella PR):

- API Responses quando il ragionamento e' acceso, `store=False` e ragionamento cifrato fra i
  passi. Con `OPENAI_BASE_URL` (chat completions) si risponde senza ragionamento.
- Default `medium` (decisione di Sohayb), "Rapido" resta selezionabile.
- Classificatore tolto: le skill le sceglie il router dello scope; il nodo
  `load_turn_context` azzera le skill del turno prima e carica i playbook senza modello.
- Router con un client loro (`CONTEXT_ROUTING`, nessun ragionamento, tetto 2048), obbligatorio
  nei quattro grafi. Registro delle skill in cache per data di modifica.
- Banco: `DELIR_BENCH_REASONING`, `first_token_seconds`, `model_calls` e `routing_calls` per
  nodo del grafo (il registro scrive una riga per compito per turno, non per chiamata).

Misura 2026-12-11, 18 compiti, `gpt-5.6-luna`, tenant `t-bench-cc2db576` (stack locale,
`/var/tmp/delir-vpt-stack`), codice della PR al commit `a16fc03`, un giro per riga; le righe
main sono del 2026-12-10:

| giro | superati | risposte giuste | prima parola (media) | s/compito | instradamenti/turno | cache |
|---|---:|---:|---:|---:|---:|---:|
| main, Rapido | 50% | 83% | 15,3 s | 18,0 | 2,00 | 76% |
| main, medium | 67% | 83% | 15,4 s | 17,7 | 2,06 | 74% |
| PR, Rapido | 50% | 78% | 12,0 s | 14,9 | 1,00 | 91% |
| **PR, medium (default)** | **72%** | **83%** | **13,8 s** | **16,2** | **1,00** | **92%** |

- **Meta raggiunta.** Instradamenti per turno 1,00 (era 2,06). Errori di rotta 0/18 a
  entrambi i livelli: ogni compito va allo scope giusto e delega quando deve; i compiti
  falliti sbagliano lo strumento dentro lo scope (il Processo che risponde dal prompt senza
  leggere le fonti) o il controllo della risposta, non la rotta. `progetto_delega_al_processo`
  delega a entrambi i livelli.
- Il primo giro del 2026-12-11 contava 2 instradamenti: il client dei router era senza
  streaming e la chiamata con gli strumenti, letta dallo stream, tornava vuota, quindi partiva
  sempre il ripiego JSON. Corretto in `a16fc03` (client in streaming, test che lo fissa).
- A Rapido il Processo salta la lettura delle fonti in 6 compiti su 11 (2 a `medium`): e' il motivo del
  default `medium`. Controlli di risposta da rivedere (decide Sohayb): `le_fonti_concordano`,
  `fiducia_nella_simulazione`, `niente_web_per_il_contesto_interno` (parola "lista").
- Tetto: Sohayb l'ha alzato il 2026-12-11; nel container il banco gira con
  `USAGE_HARD_CAP_DAILY_TOKENS=20000000` nel solo comando (la variabile dell'ambiente vale al
  prossimo avvio).

H1.4 chiuso: PR #229 unita su main il 2026-12-11 (`02bb40d`).

Dopo H1.4: E3 (banco sul lavoro vero, copia del processo senza modello) e P2 (latenza della
delega), registrati nel piano degli agenti. Rimandati dalla review: protocollo unico (sempre
Responses), skill non nel checkpoint, playbook in parallelo al router, ragionamento dei turni
passati tolto dal prompt.

## Agenti: banco E1 (in corso dal 2026-12-07, `claude/enterprise-agents-analysis-9e2508`)

Ordine deciso con Sohayb: prima il sistema di agenti forte (E1 misura, H0.4b cache,
deleghe, H1.4 Responses API, H1.5 approvazioni, H1.2, H2), poi i moduli verticali
(V1-V4, R1, O1 procure-to-pay, C1 ISO 9001, D1). S3 e S4 generici in pausa.

- Banco: `tests/evals/l3_trajectory/bench.py` + `test_agent_bench.py` (live, opt-in).
  `DELIR_LIVE_LLM=1 DELIR_TEST_LLM_ALLOW_OPENAI=1`, `DELIR_BENCH_TENANT=<tenant>` per
  riusare l'azienda di prova (prepararla costa ~10 minuti di modello).
- Prima misura: `docs/agents/bench/2026-12-07-prima-misura.md` (6/18 automatico, 11/18
  risposte giuste rilette, cache del turno di chat 0%).
- Trovato e corretto dal banco: il default `medium` del ragionamento rompeva ogni turno
  con strumenti (400 di OpenAI). PR #219, revert a "Rapido".
- E1 chiuso (review e simplify fatti, voce in `LOG.md`). I token del banco ora vengono dal
  registro dei consumi (instradamento e deleghe compresi): un turno semplice del Processo
  pesa ~56k in ingresso, non ~45k come diceva lo stream. Ordine nel piano degli agenti
  (`docs/agents/ANALISI_HARNESS_AGENTI.md` §8).
- H0.4b fatto (PR #221, merged): cache del turno dal 22% al 70% (fredda) e 90% (calda) sul
  sottoinsieme di 7 compiti, qualita' invariata. Causa trovata: con `gpt-5.6-luna` i
  messaggi di sistema in testa sono un blocco solo per la cache. Misura in
  `docs/agents/bench/2026-12-07-h04b-cache.md`.
- E1.1 in corso, meta (≥ 80% sul banco) non raggiunta. Fatto e misurato
  (`docs/agents/bench/2026-12-07-e11-difetti.md`): divergenze registrate nel prompt del
  Processo, Consulente che delega il contenuto, delega con l'id della chat, nome giusto del
  tool del registro. Risposte giuste 14/18 (Processo 11/12), cache 73%; automatici 7/18.
- 2026-12-11, `claude/agent-harness-hardening`: applicate le decisioni 1 e 2 (Sohayb).
  1. Il registro intero nel prompt basta per dire che manca qualcosa o che le fonti
     concordano; il tool serve se il registro e' tagliato (ora il taglio oltre 60 righe si
     dichiara) o non disponibile, e per la provenienza. Le 7 traiettorie seguono la regola.
  2. Gli id vincolati dallo scope sono facoltativi nello schema del modello e li mette il
     runtime (`bind_scope_tools`, `with_scope_ids`); un id scritto non si riscrive mai.
  Piu': controllo dello scope fail-closed su argomenti malformati e id annidati, test che
  ogni tool nominato in un prompt esista, `DELIR_BENCH_REPEATS` (giri ripetuti, IC 95%).
- Aperto: decisione 3 (`le_fonti_concordano`, decide Sohayb). Misura non fatta: serve un
  giro del banco a pagamento, almeno 3 giri, meta sul limite basso dell'IC:
  `DELIR_LIVE_LLM=1 DELIR_TEST_LLM_ALLOW_OPENAI=1 DELIR_BENCH_REPEATS=3 uv run pytest
  tests/evals/l3_trajectory/test_agent_bench.py -s`. Poi chiusura di E1.1 e H1.4.

## Simulazione multi-agente (S0-S2 fatti, 2026-12-06)

Gli agenti che usano il simulatore (`docs/agents/SIMULAZIONE_MULTI_AGENTE.md`): S0 lettura,
S1 gemello AS-IS (`TwinReport`), S2 Experiment Runner (`ComparisonVerdict` a seed
accoppiati, meta misurata sul motore vero, voce in `LOG.md`). Da misurare con il modello vero
che gli agenti riportino stato ed esito senza promuoverli (serve il limite di spesa OpenAI).
Prossimi: S3 (TO-BE Design Agent), S4 (Critic). Decisione aperta per Sohayb: le soglie di
`validato` del gemello (decisione 4 del documento).

## B3.1 (in corso dal 2026-11-26, `claude/sleepy-dijkstra-3m7c5n`)

Arrivi non stazionari: il componente degli arrivi deve battere gli arrivi di SIMOD su CAR e AED,
prima in validazione e poi in test (meta in `PLAN.md`). Scheda C1 (arrivi di A rigiocati,
`simod_extr_replay`) scritta in `LOG.md` prima della misura. Driver in
`tests/simulation/benchmark/b3_1/` (riusa `g3b/run.py`, non lo cambia).

- Stato (2026-11-27): il container si e' riavviato a meta' misura; `/var/tmp` e' rimasto, quindi
  cache SIMOD e venv ci sono ancora. Rilanciati due processi in background, log in
  `/var/tmp/delir-b3_1/{val,test}.log`: validazione di `naive simod_extr simod_extr_replay
  simod_extr_days` (C1 e C2 insieme, la scheda C2 e' gia' in `LOG.md`) e test di `naive simod_extr`
  (solo le basi; un candidato in test si misura solo se passa la validazione). Fatti finora: BPIC W,
  bpic2012 (SIMOD fuori budget), BPIC_2012_W in validazione; sintetici e BPIC_2012_W in test.
  Poi `uv run python tests/simulation/benchmark/b3_1/report.py`.
- Diagnosi di C1 e scheda C2 (`simod_extr_days`, giorni interi ricampionati) in `LOG.md`.
- Valutazioni sulla validazione usate: 3 di 20 (C1; C2 diagnosi; C2 misura).
- Si riprende: rilanciare gli stessi comandi, il driver salta ciò che è scritto in `b3_1/results/`
  (la cache SIMOD in `/var/tmp/delir-b3_1/work` si perde con il container).

## B3.2 (bloccato il 2026-11-27, `claude/discovery-attese-b3-2-goeah3`)

Discovery delle attese. Sintetici **GO**, reali **NO-GO**: decide Sohayb. Tutto nella voce B3.2 di
[`LOG.md`](./LOG.md) (schede 1, 2, 3-3e scritte prima delle misure).

```bash
tests/simulation/benchmark/g3b/setup_envs.sh        # basta il venv simod
uv run python tests/simulation/benchmark/b3_2/run.py                    # scheda 1: simod, simod_fixed_extr (val e test)
uv run python tests/simulation/benchmark/b3_2/run.py --logs AcademicCredentials BPIC_2012_W BPIC_2017_W --configs simod_extr simod_attr_calibrated
uv run python tests/simulation/benchmark/b3_2/report.py                 # results.md, verdicts.json
/var/tmp/delir-g3b/envs/simod/bin/python tests/simulation/benchmark/b3_2/tools/truth_logs.py --inputs datasets/extraneous-delays/inputs/synthetic --out /var/tmp/delir-b32/truth/validation --seed 20261124 <i 20 nomi>
uv run python tests/simulation/benchmark/b3_2/attribution_eval.py --phase validation   # scheda 2 (test: seed 20261125)
```

- **Attribuzione delle attese (scheda 2): GO.** Causa giusta nel 95,0% (validazione) e 95,65% (test)
  delle attese dei 16 sintetici con timer; 99,7% senza timer. Codice in `b3_2/waiting.py`.
- **Ablazione dei ritardi (scheda 1): NO-GO**, ma sui reali i ritardi di SIMOD a scenario fissato
  sono forti in test (BPIC 2017 W RED 183 → 7,8, meglio di "B = A" 11,4). Sui sintetici la ricerca di
  SIMOD non mette timer (15 log su 20).
- **Attese attribuite nel simulatore (schede 3-3e): NO-GO.** v5 vince in validazione e perde in test:
  la validazione (ultimo 20% del train) taglia i casi lunghi e premia ritardi corti.
- **Per Sohayb:** (a) validazione di W1 e RED con casi completi (cambio del §5); (b) i ritardi di SIMOD a
  scenario fissato come base delle attese di B3; (c) un criterio del §4 sui casi aperti; (d) se la
  parte visibile («Perché si aspetta», gate UX fatto) può entrare con la sola meta dei sintetici: è
  pronta su `claude/b3-2-perche-si-aspetta-prodotto`; (e) il difetto di `within_intervals` di G3b.
- Seguiti: orario comune per gruppi di risorse con pochi eventi (limite noto, test `xfail` sul branch
  del prodotto); budget di validazione rimasto: 15 (scheda 3), 17 (scheda 2).
- `g3b/run.py::evaluate` accetta `simulate_fn` e `label` (opzionali): G3b invariato.

## G3b (fatto il 2026-11-26, `spike/sim-g3b-ablation`)

Benchmark dei motori scientifici sui 25 log di sviluppo × 2 fasi × 9 configurazioni (450
risultati), holdout chiusi. **12 schede su 12 NO-GO** (decisioni e motivi nella voce G3b di
[`LOG.md`](./LOG.md); tabelle in `tests/simulation/benchmark/g3b/results.md`). Nessun
componente esterno entra in B3 così com'è; "B = A" resta l'asticella più dura.

```bash
tests/simulation/benchmark/g3b/setup_envs.sh                  # venv di ricerca in /var/tmp/delir-g3b/envs
uv run python tests/simulation/benchmark/g3b/run.py            # riprende da ciò che è scritto; ~9 h con 2-3 processi
uv run python tests/simulation/benchmark/g3b/report.py         # results.md, verdicts.json
uv run pytest --noconftest -q tests/simulation/benchmark/g3b/test_g3b.py
```

Da sapere per i prossimi punti:

- **B3.1 (arrivi):** AT-KDE NO-GO (non si applica sotto i 14 giorni di arrivi; dove gira
  prolunga il ritmo di fine train). Gli arrivi di A **rigiocati** nello scenario SIMOD battono
  gli arrivi di SIMOD in test su CAR (12-7-5) e AED (13-11-1): il candidato naturale di B3.1,
  configurazione `simod_extr_replay` di `run.py`.
- **B3.2 (attese):** i ritardi estranei di SIMOD sono quasi sempre pari a SIMOD senza ritardi
  su RED; ma SIMOD riottimizza anche risorse e calendari, quindi l'ablazione non isola i
  ritardi. Serve una variante con risorse e calendari fissati.
- **B3.3 (control flow):** le regole di ProSiT migliorano NGD rispetto a ProSiT senza regole
  (test 12-11-0) ma non battono "B = A" né SIMOD.
- **AgentSimulator** batte "B = A" su W1, AED e CAR di BPIC 2017 W test (unico caso), ma non
  produce un modello verificabile da VAL-01.
- **Banco:** il Prosimos della ricerca dà repliche identiche al percorso del prodotto
  (`g3b/engine_check.json`), quindi un candidato misurato qui si confronta con B2, G3 e
  SIM-36b. ProSiT non è ripetibile al bit (ordine delle transizioni della rete di Petri);
  SIMOD non ha seed (scenari in cache in `/var/tmp/delir-g3b/work`, non nel repo).
- **Budget:** discovery 2 h e 12 GB, replica 10 minuti, fatti rispettare dagli strumenti
  (codice 4); non applicabile = codice 3. Con tre processi grandi in parallelo il container
  (15 GB) va fuori memoria: due processi pesanti al massimo.
- **VAL-01:** gli scenari SIMOD di BPIC 2013 (unione bloccata) e AcademicCredentials test
  (ciclo senza uscita) non superano la verifica: 11 su 100.
- **Holdout non aperti:** nessun GO da confermare. Aprirli è una decisione di Sohayb.
- **Da confermare con Sohayb:** la regola del doppio del costo non si applica contro "B = A"
  (`COST_EXEMPT_BASES` in `g3b/report.py`); nessun verdetto dipende da questa lettura.

## RAD-01 e PROTO-02 (fatti il 2026-11-25, PR #194)

Il radar è inventariato e dichiarato; il secondo set di holdout è congelato. Dettagli in
[`PROTOCOL.md`](./PROTOCOL.md) §0, §10, §11, §12.

```bash
uv run python scripts/fetch_datasets.py fetch --collection radar && uv run python scripts/fetch_datasets.py fetch bpic2012 bpic2013-incidents
uv run --with ijson python tests/simulation/benchmark/radar_inventory.py      # 22 min → radar/inventory.{md,json}
uv run pytest --noconftest -q tests/simulation/benchmark/test_protocol.py tests/simulation/benchmark/test_radar_inventory.py
```

- **Inventario:** 33/33 voci, 2.205 log, 42 file holdout marcati e mai aperti (8 con i nomi del
  primo set in Kronos, 34 del secondo). Sovrapposizioni: ProCause senza file BPIC; Helpdesk con
  BPIC 2012 W e 2013 (stessi casi) ed `env_permit` (escluso, CoSeLoG come BPIC 2015); BPS
  Quality Framework con AcademicCredentials identico, BPIC 2012/2017 W e simulati; Sepsis e
  Hospital Billing da un ospedale regionale, non quello accademico di BPIC 2011.
- **Ruoli** (§10): sviluppo BPIC 2019, BPIC 2018, Sepsis, Hospital Billing, BPIC 2017 completo,
  Helpdesk (solo ricerca), OCEL e drift; holdout 2 CallCenter e Road Traffic Fines (una famiglia
  con l'estratto di DAS-RP); codice i repository senza log.
- **Secondo set:** `protocol/holdout2.lock.json` `24974f9b…`. CallCenter è con ogni probabilità
  CALL degli articoli di SIMOD: indipendenza organizzativa non dichiarata finché non c'è una prova.
  La guardia chiude i due set; `final_evaluation(<impronta>)` ne apre uno. Si apre una volta, alla
  fine di RAD-02, con dati, divisioni, commit, configurazioni e regole congelati e scritti in
  `LOG.md`; dopo l'uso diventa un benchmark di regressione.
- **Per G3b e RAD-02:** `protocol.paired_comparison` (bootstrap e Wilcoxon) si riporta accanto a
  `within_intervals`, senza cambiare le mete. Per CF-01: `counterfactual_metrics(outcomes, margin)`
  e `counterfactual_sensitivity` (classi INCREASE, DECREASE, NEGLIGIBLE, INCONCLUSIVE, bias,
  inconclusivi; δ provvisorio dell'1%, margine assoluto per KPI con baseline nulla o SESOI).
- **Per GT-01:** scenari di sviluppo separati da scenari riservati alla validazione finale,
  congelati per hash; generatore non dipendente solo dal motore valutato.
- **Estensioni di ricerca aperte:** decision regret e tasso di interventi sbagliati, CRN
  sincronizzati per entità, ProCause come generatore di verità controfattuale; verifica della
  provenienza di CallCenter; il riferimento «Doubly robust impact evaluation» da completare.

## Ultima misura

G3b (2026-11-26): 450 risultati, 12/12 schede NO-GO; Prosimos della ricerca identico al
percorso del prodotto; ~34 h di calcolo; 11 scenari SIMOD su 100 non superano VAL-01. ENG-01: `baseline.json` di B2 identico bit per bit.

## Research Radar (RAD-00 fatto il 2026-11-25)

Decisione di Sohayb: servono più dati; tutti i dataset si usano per la ricerca. Dettagli e
regole in [`RESEARCH_RADAR.md`](./RESEARCH_RADAR.md), punti nella sezione R di [`PLAN.md`](./PLAN.md).

```bash
uv run python scripts/fetch_datasets.py fetch --collection radar   # 33 voci, ~24 GB estratti, MD5 o commit
uv run python scripts/fetch_datasets.py list                       # colonna "radar"
uv run pytest --noconftest -q tests/simulation/test_dataset_manifest.py
```

- 21 dataset (BPIC 2017 completo, 2018, 2019; Sepsis; Hospital Billing; Road Traffic Fines;
  Helpdesk; 9 pacchetti OCEL 2.0; drift con verità nota; SimBank, ProCause; BPS Quality
  Framework) e 12 repository (AT-KDE, Kronos, AgentSimulator, ProSiT, DAS, POWL,
  cdrift-evaluation, SimOC, generatore Declare, SimPy, salabim, QueueSim).
- **Collezione separata:** non è sviluppo né holdout. Gli holdout di PROTO-01 restano chiusi.
  Esclusi i BPIC 2015 del pacchetto OCEL. Prima di usare un log: RAD-01 (deduplica per hash e
  nome; ProCause contiene BPIC 2012/2017, alcuni pacchetti possono contenere i log di Camargo)
  e PROTO-02 (dichiarazione in `PROTOCOL.md`, secondo holdout congelato).
- **Da verificare in RAD-01/PROTO-02:** che Sepsis e Hospital Billing non vengano dallo stesso
  ospedale di BPIC 2011 (holdout).
- **Non acquisiti:** CDLG e SSD. L'host `gitlab.uni-mannheim.de` ora è nell'ambiente BK-GPT,
  ma il server risponde 404 a ogni richiesta dalla sessione cloud (anche alla home): vanno
  scaricati dal computer di Sohayb e aggiunti al manifest con il commit. Anche Helpdesk
  originale (Mendeley) e ProcessLog restano fuori.
- **Corretto il 2026-11-25:** `DELIR_AUTH_PROVIDER` si normalizza una volta in `Settings`
  (prima `Supabase` passava l'avvio e poi ogni token Supabase riceveva 401).

## ENG-01 (fatto il 2026-11-25, `feat/sim-engine-interface`)

Fra l'IR e il motore c'è una sola porta: `backend/simulation/engine/`. Prosimos 2.1
è un adattatore dietro di essa e la CI blocca chi lo importa da fuori.

```bash
uvx --from ast-grep-cli==0.51.3 ast-grep scan --error --rule .ast-grep-rules/python-engine-outside-adapter.yml backend/   # 0 rilievi
eval "$(scripts/vpt_stack.sh env)" && uv run pytest -q tests/simulation/test_engine_interface.py
uv run python tests/simulation/benchmark/eval_harness.py --out /tmp/b2    # baseline.json identico a main
```

- **Interfaccia** (`engine/__init__.py`): `SimulationEngine` (Protocol) con i verbi
  valida (`prepare_bpmn`, `validate`, `compatibility_report`), compila (`compile`),
  esegue (`run`), annulla (`cancel`), risultati (`read_log`, `resource_pool`,
  `summarize_run`, `summarize_events`); tipi neutri `LogEvent`, `after_warmup`,
  `EngineError`/`EngineCancelled`/`EngineLogError`, alias `CompiledScenario`,
  `EngineRunRequest`, `EngineRunResult` dei modelli (invariati); registro `get_engine()`,
  un'istanza per nome.
- **Adattatore**: `engine/prosimos.py` più i moduli che sanno di Prosimos
  (`prosimos_adapter`, `bpmn_normalizer`, `compatibility`, `ir/compile`,
  `log_processor`). All'import carica solo `ir.compile`: il test del contratto gira
  nel venv del runner senza httpx (c'è un test che lo controlla).
- **Regola** `python-engine-outside-adapter` (bloccante in CI): `prosimos`,
  `pix_framework` e i moduli dell'adattatore, import assoluti e relativi. Provata nei
  due sensi: 11/11 import vietati presi, 7/7 leciti no.
- **Nomi storici rimasti** perché i test (non modificabili) li sostituiscono:
  `service.run_prosimos_simulation`, `routes/eventlog.parse_prosimos_log`,
  `ir.compile_for_prosimos` (risolto dal registro). Test e script in `scripts/`
  importano ancora l'adattatore: sono fuori dalla regola (solo `backend/`).
- **Annulla**: c'è nell'interfaccia e nei test, ma il worker non lo usa. Il runner
  HTTP non sa fermare un calcolo: annullare libera il posto mentre il runner lavora
  ancora (oltre `SIMULATION_MAX_CONCURRENT_RUNS`). Collegarlo richiede un endpoint di
  stop nel runner (seguito per ENG-02).
- **Misura**: harness B2 prima e dopo, `baseline.json` SHA-256 `4e4fce5d…` identico
  bit per bit (9/9 dentro). Il file in `b2/baseline.json` del repo (`24809a7f…`) è
  vecchio di IMP-01: differisce solo per `import_notes` 4 → 5 sulle 4 Procure_to_Pay.
  Suite intera 3018 passati; `tests/simulation` + `tests/eventlog` 848; contratto nel
  venv del runner 32/32.
- **Per ENG-02**: un motore nuovo è una classe che rispetta `SimulationEngine`,
  registrata in `_engine`; `simulation_runs.engine` salva già il nome.

## PROTO-01 (fatto il 2026-11-25, PR #190)

Il protocollo di G3b è in [`PROTOCOL.md`](./PROTOCOL.md); in codice
`tests/simulation/benchmark/protocol.py`, test in `test_protocol.py` (124).

```bash
uv run python scripts/fetch_datasets.py fetch bpic2012 bpic2013-incidents
uv run python tests/simulation/benchmark/protocol_properties.py     # identificabilità dei 25 log di sviluppo
uv run pytest --noconftest -q tests/simulation/benchmark/test_protocol.py
```

- **Holdout congelati prima di ogni misura** (commit `476e705`): 6 log, lucchetto
  `protocol/holdout.lock.json`, impronta `1cfaa147…` scritta in PROTOCOL.md. Production,
  ConsultaDataMining, PurchasingExample, confidential_2000 (pacchetto Camargo 2022) e BPIC
  2015 Municipality 1, BPIC 2011 Hospital (4TU). Nel repo solo gli hash.
- **Guardia:** audit hook in `selection_phase()`, attivo per tutti i test del benchmark
  (`conftest.py`): chiude per nome, file derivati, cartelle dei dataset holdout (715/715 file
  del pacchetto Camargo), collegamenti; fase per thread. Il test sui nomi copre il codice
  di `tests/simulation`, `backend/simulation`, `backend/eventlog`, `scripts`. Si apre solo
  con `final_evaluation(<impronta>)`, una volta, alla fine di G3b.
- **Identificabilità** (`protocol/identifiability.md`): i 3 log del paper e i 20 sintetici
  validano tutte le metriche osservabili; BPIC 2012 no su W1, NGD, RED (6% tagliati) e durate
  (inizio sul 43%); BPIC 2013 no su W1, NGD, RED, CAR e durate, sì su AED, CED e risorse.
- **Per G3b:** punti d'ingresso in `selection_phase()`, log da `development_logs()`, scelta
  sulla validazione (`train_validation`, ultimo 20% del train), schede di go/no-go (§7) in
  `LOG.md` prima della misura, budget del §6.
- **Confermati da Sohayb (2026-11-25):** soglie del §4 (5% tagliati, 95% coperture, arrivi
  ×2, 30 casi), budget del §6, go/no-go del §7.

## VAL-01 (fatto il 2026-11-25, `feat/sim-formal-validation`, PR #189)

All'import e prima di ogni run DeliR verifica che ogni caso possa finire: niente
deadlock né livelock, fine raggiungibile da ogni stato, uscita da ogni ciclo con
probabilità > 0, ripetizioni attese finite. Meta confermata da Sohayb il 2026-11-25.

```bash
uv run pytest --noconftest -q tests/simulation/test_soundness.py          # 51 test, < 2 s
eval "$(scripts/vpt_stack.sh env)" && uv run pytest -q tests/simulation/test_prosimos_import_api.py
npx playwright test e2e/simulation-import-validation.spec.ts              # DELIR_UX_SHOTS=docs/vpt/ux/val-01
PYTHONPATH=. uv run python e2e/fixtures/val-01/generate.py                # risposte vere per l'e2e (serve lo stack)
```

- **Misura:** 19/19 scenari del dataset e 8/8 scenari SIMOD validi di G3 passano;
  AcademicCredentials `_diff` e `_fuzz` rifiutati sul gateway `node_59fc62b1…`;
  < 0,1 s e ≤ 119 stati per scenario. Suite `tests/simulation` sullo stack: 812 passati.
- **Metodo** (`backend/simulation/ir/soundness.py`): gioco dei gettoni a passo
  massimo (scattano insieme tutti gli elementi abilitati: il verdetto non dipende dai
  nomi), rami a probabilità 0 esplorati come impossibili per nominare la decisione che
  chiude il ciclo; `check_soundness(..., expected=True)` dà le esecuzioni attese per
  attività (catena assorbente). Limiti: 8 gettoni per flusso, 50.000 stati, 4096
  combinazioni per passo, 10 rami per inclusiva; oltre, verifica incompleta: l'import
  avvisa (`soundness_unverified`) ma tiene i blocchi già provati.
- **Dove si applica:** `import_prosimos` e `scenario_builder` (bozze, what-if) via
  `require_sound`; `UnsoundProcessError` non è un `ValueError` e arriva al gestore comune
  → 400 `process_cannot_finish` su import e run. Nella UI il motivo è in chiaro con
  «Cosa fare» a capo; i file che l'editor legge da solo passano dalla verifica del server.
- **Da sapere per B3.3:** «supera VAL-01» = `require_sound(model, bpmn)` senza eccezioni.
  Regole e escalation: ogni ramo possibile (nessuna attesa calcolata). Inclusive: ogni
  combinazione non vuota dei rami (Prosimos non documenta la sua semantica).
- **Seguiti proposti (non fatti):** messaggi del server solo in italiano (come le note
  di IMP-01); un solo parser BPMN con `flow_graph` (ingressi, nomi, eventi di bordo);
  endpoint di sola verifica per l'editor invece dell'import completo.

## SIM-36b (fatto il 2026-11-24, `feat/sim-benchmark-train-test`)

Baseline "B = A" sui 3 log reali train/test del paper (A = train, B = test): il banco
A → B che G3 e B3 devono battere. Per rifarla (≈11 s, senza rete):

```bash
uv run python tests/simulation/benchmark/run_baseline.py AcademicCredentials BPIC_2012_W BPIC_2017_W
```

- Misura (seed 20261124 × 10, ore): W1 28,8 ± 3,6 / 28,1 ± 2,0 / 30,6 ± 1,5; RED 25,9 /
  10,1 / 11,4; AED 62,3 / 29,7 / 42,8. Contro lo scenario SIMOD del paper simulato da B2
  "B = A" vince 17 confronti su 18 con intervalli separati (pari su CAR di
  AcademicCredentials). Bit per bit su due passate; misure SIM-36 dei BPIC identiche.
- `sim36/baseline.md` contiene la tabella "B = A" contro SIMOD per log e metrica; il
  confronto si fa solo con lo stesso seed e repliche di `b2/baseline.json` (`--b2`).
- BPIC 2013 incidents: `unsuitable_for_a_to_b` in `benchmark_datasets.py`, nel JSON e
  nella tabella. Resta misurato, nessuna meta lo usa.
- **Per G3:** `g3/evaluate.py::naive_metrics` rifà lo stesso gemello; dopo il merge di
  `main` può usare `run_baseline.measure(log, ...)["metrics"]`. `within_intervals` in
  `eval_harness.py` è identica a quella di G3 (stesso hunk): il merge non confligge.

## IMP-01 (fatto il 2026-11-24, `feat/sim-import-expon-warning`)

L'import avvisa quando Prosimos 2.1 renderà gli arrivi più fitti del file. Meta
raggiunta: avvisano le 4 varianti di Procure_to_Pay, nessuno dei 15 altri scenari;
lo scenario resta com'era (arrivi identici nell'IR e nel JSON ricompilato).

```bash
uv run pytest --noconftest -q tests/simulation/test_prosimos_import.py      # 19 scenari + golden
eval "$(scripts/vpt_stack.sh env)" && uv run pytest -q tests/simulation/test_prosimos_import_api.py
npx playwright test e2e/simulation-import-arrivals.spec.ts                  # DELIR_UX_SHOTS=docs/vpt/ux/imp-01 per gli screenshot
```

- **Regola:** pix_framework 0.15 estrae da `expon(loc=min, scale=mean-min)` e scarta
  (ricampiona) i valori oltre il massimo: media prodotta
  `min + s - R·e^(-R/s)/(1-e^(-R/s))`, `R = max-min`. Si avvisa se è più bassa di oltre
  il 10% della media scritta. Procure_to_Pay: 1805 s scritti, 1240,5 s prodotti
  (campionati: 1241,8), +45% di casi. Nessun avviso se gli arrivi li genera il runner
  (fasce o ritmi per mese).
- **Dove vive:** `prosimos_exponential_mean`/`_arrival_notes` in
  `backend/simulation/ir/from_prosimos.py` (nota `warning`, topic `arrivals_faster`) e
  `arrivalsRunFaster`/`draftArrivalsRunFaster` in `simulationScenario.ts` per l'editor.
  Le due copie le tiene uguali `tests/fixtures/simulation/arrivals_truncation_golden.json`.
- **UI:** nel pannello d'import "Da verificare" senza la parola "adattamenti"
  (nuovo tipo di nota `warning`: lo scenario non cambia); nell'editor un avviso in
  Arrivi dei casi con il bottone "Porta il massimo a …" (5 volte la media) e un toast
  all'import.
- **Trovato per strada:** col file vero il consulente veniva fermato prima dell'avviso
  da una richiesta di associare 3 ID tecnici (porte di sola unione). Ora il template
  del server elenca le porte di unione (`merges`) e il client non le chiede più.
  Corretto anche `withArrival`, che perdeva i ritmi per mese a ogni modifica degli arrivi.
- **Seguiti proposti (non fatti):** la frase sotto la media degli arrivi dice ancora
  "segue una distribuzione esponenziale" e mostra "30.1" col punto; i dettagli delle
  note del server sono solo in italiano; un run lanciato fuori dalla UI non riceve
  l'avviso (servirebbe una nota a livello di run).

## B6 (fatto il 2026-11-24, `spike/sim-throughput`)

Throughput del simulatore (G2). Meta raggiunta: un what-if da 10 ripetizioni × 1.000
casi va dalla richiesta ai KPI e ai log riletti in 11-26 s (4 CPU), con risultati
identici bit per bit.

```bash
scripts/vpt_stack.sh start && eval "$(scripts/vpt_stack.sh env)"
uv run python tests/simulation/benchmark/throughput.py --check   # 1, 2, 4 worker × 3 giri, ~4 min
```

- **Percorso:** API uvicorn vera (`backend.app`), coda Postgres, worker in processo,
  runner Prosimos 2.1 con N worker gunicorn e `SIMULATION_MAX_CONCURRENT_RUNS=N`;
  `POST simulation-runs` con `replications: 10` come il pannello. Scenario
  Loan_Application (sintetico del paper) tradotto nei campi del pannello, seed 20261124.
- **Misura finale** (`tests/simulation/benchmark/b6/throughput.md`): 1 worker 22,9-26,1 s
  (23-26 run/min), 2 worker 14,3-14,5 s (41-42), 4 worker 11,3-11,5 s (52-53). Prima
  (`throughput-before.md`): 4 worker 11,5-16,3 s, irregolare.
- **Fasi per run** (riga di log `simulazione N: in coda …, motore …, analisi …,
  salvataggio …`, `_PhaseTimer`): motore 1,5-1,9 s, analisi 0,2-0,5 s, salvataggio
  0,1-0,3 s. Il motore e' tutto Prosimos (campionamento scipy): il runner non aggiunge
  nulla. Con 4 worker su 4 CPU siamo vicini al minimo (~3 ondate).
- **Cambiato:** una richiesta di run sveglia subito il giro della coda
  (`wake_simulation_worker`), che riempie i posti liberi; prima gli altri posti
  aspettavano fino a 10 s. Un run diventa `completed` nella stessa transazione dei suoi
  KPI e del suo log (prima chi leggeva poteva trovare "completed" senza log: 404).
- **Risultati invariati:** impronte SHA-256 di KPI e log in `b6/fingerprints.json`
  (`--check`); harness B2: `baseline.json` identico (`24809a7f…`), 9/9 dentro.
- **Da sapere:** l'export del log costa ~0,3 s a run (download su richiesta); il
  risveglio vale nello stesso processo: con piu' processi API un posto liberato da un
  altro processo aspetta ancora il giro (servirebbe `LISTEN/NOTIFY`). B7 puo' contare
  su ~50 run/min da 1.000 casi con 4 worker.

## G3 spike SIMOD (fatto il 2026-11-24)

Decisione e numeri nella voce G3 di [`LOG.md`](./LOG.md); tabelle complete in
`tests/simulation/benchmark/g3/results.md`. In breve: **SIMOD sì come motore di discovery,
a condizioni** (servizio in background, variante fissi + ritardi estranei, controllo dei
cicli senza uscita, "validato" solo se batte "B = A").

```bash
scripts/vpt_stack.sh start && eval "$(scripts/vpt_stack.sh env)"
tests/simulation/benchmark/g3/discover.sh all     # SIMOD 5.2.1, venv in /var/tmp/delir-vpt-stack/simod-venv, serve Java
uv run python tests/simulation/benchmark/g3/evaluate.py          # ~20 min, 10 scenari × 10 repliche
uv run python tests/simulation/benchmark/g3/evaluate.py --report-only   # solo results.md
```

Da sapere per B3 (e B5):

- **Asticella:** il "B = A" di SIM-36 con A = train e B = test (`run_baseline.NaiveTwin`).
  Vince su quasi tutto; SIMOD lo batte solo su BPIC 2017 W con i ritardi estranei (RED 8,1
  contro 11,4, W1 17,9 contro 30,6). AED e CAR restano dell'ingenuo ovunque.
- **Punto di partenza:** `g3/discovered/<log>_extr` (BPIC 2012 W e 2017 W); per
  AcademicCredentials SIMOD lascia un ciclo senza uscita e `extr` crolla.
- **Harness:** `Scenario(name, "real-life", source=cartella)` valuta uno scenario esterno
  con lo stesso log di test; `within_intervals` è la regola "pari" condivisa con B2.
- La discovery non è riproducibile (nessun seed in SIMOD): gli scenari usati sono nel repo.
- **Per SIM-36b:** G3 ha già misurato "B = A" con A = train e B = test, riusando
  `run_baseline.NaiveTwin` (righe "gemello ingenuo" di `g3/results.md`, `naive_metrics` in
  `g3/evaluate.py`): SIM-36b lo porta nel formato e nella cartella del benchmark.
- **Per la meta di B3** (batte "B = A" su W1, RED e AED senza sovrapposizione): nessuno
  scenario SIMOD ci arriva; il migliore, BPIC 2017 W con ritardi estranei, batte su RED e
  W1 ma perde su AED (106,3 ± 9,3 contro 42,8 ± 4,0).
- **Proposto, non fatto:** un punto Prod perché l'import rifiuti (o segnali) un gateway che
  torna indietro con probabilità 1 e uscita 0.

## CAL-01 (fatto il 2026-11-24, PR #172)

Gli scenari SIMOD con calendari FUZZY si importano, si ricompilano identici e girano
sul runner Prosimos 2.1 dello stack. Misura finale e iterazioni nella voce di `LOG.md`.
Da sapere per chi tocca i calendari:

- Nell'IR la probabilità sta solo su `CalendarPeriod`; fasce degli arrivi e delle
  durate derivano da `WeekPeriod` e non la accettano.
- Prosimos considera libera una risorsa se lo dice la disponibilità **o** il carico
  (`FuzzyModel.is_available`): un carico a 1 annulla la disponibilità.
- Il motore fuzzy riporta ogni orario all'inizio della sua fascia: l'IR rifiuta orari
  fuori dal granulo. SIMOD scrive la fine a mezzanotte come `00:00:00`; l'IR la tiene
  come `23:59:59.999999` e la riscrive `00:00:00`.
- Una fascia senza probabilità Prosimos la leggerebbe 0: l'import la rifiuta.
- Il test sul runner HTTP gira solo con `DELIR_TEST_PROSIMOS_URL=$PROSIMOS_BASE_URL`.
- Per rilanciare SIMOD: venv Python 3.12, `pip install` del repo SIMOD dalla cache
  (`scripts/fetch_datasets.py fetch simod`), serve Java.

## CI

`main` è tornato verde il 2026-11-24 con #170: mobile-safari 4/4 era rosso dal merge di
#168 perché, su iPhone, la barra degli strumenti del canvas copriva l'evento che il
test `event type selection…` cliccava. Il test ora tocca l'arco visibile.

## Ambiente

- **Stack reale:** `scripts/vpt_stack.sh start` avvia Postgres 16 con le migrazioni e
  il runner Prosimos 2.1 (Python 3.12), senza Docker. Sostituisce la ricetta manuale
  di Postgres.
- Sessioni cloud sull'ambiente **BK-GPT** (consente zenodo.org e data.4tu.nl).
- I test che non toccano il database girano con `uv run pytest --noconftest ...`;
  la suite completa richiede lo stack reale, Docker (`cd ops && docker compose up -d`) o la CI.
- Playwright in cloud: il repo fissa una versione diversa da quella preinstallata.
  Usa una config locale non committata che estende `playwright.config.ts` con
  `launchOptions.executablePath: '/opt/pw-browsers/chromium'`.

## Decisioni aperte per Sohayb

- Copiare comunque nel repo pubblico BPIC 2012/2013/2020 e Prosimos?
- Confermare le mete marcate *proposta* dei punti P0, B3.1-B3.4, SEL-01, ENG-02, PERF-01
  e CF-01 in `PLAN.md`.

Decise da Sohayb il 2026-11-24 (motivi in `LOG.md`):

- SIMOD resta un benchmark; la sostituzione dipende da G3b. Il motore di esecuzione non è
  dato per scontato (ENG-01, ENG-02). Ogni componente entra solo con evidenza sperimentale.
- Validazione formale all'import (VAL-01), che copre anche i cicli senza uscita di G3.
- Prosimos (2026-11-25): resta il motore per l'MVP e i test del prodotto con le aziende;
  dopo l'MVP si sostituisce (ENG-02). Nessun contatto con i titolari del codice.
- Nessun log escluso dal benchmark: le metriche non identificabili si dichiarano NOT
  VALIDATED (PROTO-01). Questo supera "BPIC 2013 non adatto" della decisione precedente.

- Benchmark A→B: i 3 log reali train/test del paper sono il banco principale
  (SIM-36b); BPIC 2012 resta; BPIC 2013 incidents non serve a giudicare un twin.
- Meta di B3 confermata, con "batte B = A" misurato sui 3 log train/test.
- Arrivi `expon` di Procure_to_Pay: l'import avvisa il consulente (IMP-01).
- `DELIR_ADMIN_TOKEN` in staging e prod e la VM per l'isolamento fra clienti: li
  fa Sohayb; nessun agente può farlo dal repo.

## B2 (fatto il 2026-11-24, PR #174)

Le tre mete sono raggiunte. Per ripartire (B3, B5, G3, VPT-10):

```bash
scripts/vpt_stack.sh start && eval "$(scripts/vpt_stack.sh env)"
uv run python tests/simulation/benchmark/eval_harness.py          # 19 scenari, ~5 min
uv run python tests/simulation/benchmark/eval_harness.py Pharmacy --out /tmp/b2   # una parte
```

- **Percorso:** import da `prosimos-import`, run da `simulation-model-runs` (coda,
  worker, runner Prosimos 2.1), log degli eventi e KPI riletti dall'API. Casi e inizio
  come il log di riferimento; seed `20261124 + replica`; 10 repliche come il paper.
- **Metriche:** `tests/simulation/benchmark/log_distance.py`, port di
  `log-distance-measures` 2.2 (Apache 2.0). `test_log_distance.py` le confronta con i
  numeri della libreria (`fixtures/log_distance_reference.json`, rigenerabile in un
  venv 3.12 con `log_distance_reference.py`) e, se c'è la cache di
  `extraneous-delays-outputs`, riproduce la riga `original` del paper dai suoi log.
- **Uscite:** `tests/simulation/benchmark/b2/baseline.json` (bit per bit con lo
  stesso seed), `baseline.md` (tabella), `paper-comparison.md`.
- **Repliche del paper: 10** (script `infsys-real-life-evaluation.py`, upstream commit
  `26c88a0^`). W1 del cycle time il paper non lo pubblica: riferimento ricavato dai
  suoi 10 log `sim_original` (`fixtures/paper_original_cycle_time_w1.json`).

### Misura finale (seed 20261124, 10 repliche)

- Meta 1: due passate complete, stesso SHA-256 di `baseline.json`
  (`24809a7f…`); con seed diverso il file cambia (`test_same_seed_same_baseline_bit_for_bit`).
- Meta 2: 9/9 dentro, vedi `b2/paper-comparison.md`.
- Meta 3: 16 sintetici in `b2/baseline.md`.

### Da sapere per B3 e B5

- **Procure_to_Pay** (tutte e 4 le varianti) ha W1 ~340-360 h e CAR ~250 h contro il
  proprio log: l'arrivo `expon [1805, 5, 3600]` nel log di riferimento ha intervalli
  quasi costanti (mediana 1802 s, metà centrale 1789-1822 s), mentre Prosimos 2.1 lo
  legge come esponenziale di media 1805 tagliato a [5, 3600] (pix_framework 0.15,
  `expon(loc=min, scale=mean-min)`): arrivi più fitti, code più lunghe. Il JSON arriva
  al runner identico; lo scarto è della semantica del motore che ha generato il log.
  Va tenuto fuori dai confronti "DeliR contro verità" di B3/B5 o letto con questa nota.
- **Loan_Application** ha W1 3-9 h e CAR 1-3 h: arrivi fissi uguali al riferimento,
  la differenza nasce dopo l'arrivo. Non indagata oltre (B2 non ha soglie sui sintetici).
- Il KPI "cycle" di DeliR misura dal primo arrivo (abilitazione) all'ultima fine; le
  distanze del paper dal primo inizio. L'harness verifica che il KPI salvato coincida
  con il log riletto, nella definizione del KPI.

### Richieste per Sohayb

- Decidere se l'import (CAL-01 o un punto nuovo) debba segnalare gli arrivi `expon`
  con media vicina al massimo, che Prosimos 2.1 tronca in modo diverso dai motori
  precedenti.

## SIM-36 (fatto il 2026-11-24, PR #178)

Baseline "B = A" su BPIC 2012 e BPIC 2013 incidents con le metriche di B2, salvata in
`tests/simulation/benchmark/sim36/` (solo metriche: i log 4TU non entrano nel repo).
Per rifarla:

```bash
uv run python scripts/fetch_datasets.py fetch bpic2012 bpic2013-incidents
uv run python tests/simulation/benchmark/run_baseline.py bpic2012
uv run python tests/simulation/benchmark/run_baseline.py bpic2013_incidents
```

- Misura (seed 20261124, 10 repliche, ore): BPIC 2012 W1 16,9 ± 1,5, AED 60,3 ± 3,3,
  NGD 0,055; BPIC 2013 W1 384 ± 8, AED 334 ± 16, NGD 0,329. Bit per bit su due passate.
  Tabella completa e lettura in `docs/simulation-benchmark.md`.
- **Per B3 e G3:** un twin calibrato su A batte la baseline se il suo intervallo sta sotto
  quello di "B = A". Su BPIC 2013 il periodo B è troncato dalla fine del log (casi visti
  al massimo 20 giorni): W1 premia chi tiene conto del taglio. AED e CAR vengono dalla coda
  2010-2011 di A.
- BPIC 2013 prima si leggeva con 0 eventi (ciclo di vita = sottostato): ora la mappatura
  è per dataset in `benchmark_datasets.py`.

## UX-01 (fatto il 2026-11-24, PR #173)

- La vista "Reale contro simulato" si legge senza gergo; la statistica è in
  "Dettagli per specialisti". Screenshot in `docs/vpt/ux/ux-01/`.
- Misura: e2e `simulation-eventlog` 14/14 (chromium e mobile-chrome, axe pulito, controllo
  anti-gergo), vitest simulazione 438/438.
- Seguito proposto (non fatto, fuori scopo): sotto i 1199px ogni pannello dello studio finisce
  sotto il disegno; UX-01 sposta prima solo l'event log (`.sim-studio-dock.is-event-log` in
  `studio.css`). Estenderlo a tutti i pannelli di analisi richiede un gate UX su ciascuno.
- Seguito proposto: un `formatSigned` comune (oggi copiato in `ValidationReport`,
  `decisionRecord`, `ScenarioWorkspacePanel`, `ReplicationDelta`).

## Event log e canvas

Branch `feat/simulation-canvas-eventlog` con base `b5122a4f`. La vista iniziale usa tutta la larghezza dello studio. «Affianca canvas» conserva il log e la sezione aperti. Il separatore permette di adattare la larghezza su desktop. Su mobile il canvas precede il registro in una vista compatta. Le evidenziazioni di conformità e degli scarti aprono il canvas.

Verifica con le 1.202.267 righe di BPI 2017, a 1440 e 390 px. Controllati i KPI, il collegamento ai motivi delle esclusioni, il passaggio fra registro e canvas e il ritorno all'elenco. Schermate in `docs/vpt/ux/event-log-layout/`. Build riuscita, 101 test Vitest e 26 test Playwright desktop e mobile passati. Ripetuti anche i 2 test di conformità dopo la verifica della selezione di un'attività dal canvas.

## Controlli del canvas, KPI e replay

I controlli BPMN di Simulazione e Review riusano un gruppo flottante. «Adatta» centra il diagramma nel riquadro. Con Event log aperto la larghezza si regola dal separatore. I KPI usano un solo titolo per metrica, con accenti blu e ambra per la coda. Nel replay i marker avanzano sui segmenti delle frecce e raggruppano i casi ravvicinati. Le code restano sulle attività come conteggi.

Verificati 48 test Vitest e 6 test Playwright desktop e mobile, inclusa una transizione con 100 casi nello stesso punto. Demo sintetica di 60 casi completata da Prosimos 2.1 e verificata sul build servito dalla porta Cloud 3000. Il progetto «Demo replay · dati sintetici» contiene l'esecuzione #1. Le schermate sono in `docs/vpt/ux/canvas-controls/`. L'accesso HTTP richiede la porta 3000 nelle anteprime del Cloud.

## KPI dinamici nello studio

Il pannello Metriche mostra il contesto del processo una volta sola e dà più spazio alle sei misure. In Osserva le barre usano fino a 18 campioni del replay già raggiunti. In Intera esecuzione restano i valori del riepilogo. La timeline si può usare con il pannello aperto. Su mobile il pannello esce dalla barra scorrevole e lascia utilizzabile il controllo di riproduzione.

Build riuscita e 8 verifiche Playwright su desktop e mobile. Sul build servito dalla porta Cloud 3000, la demo Prosimos da 60 richieste mostra il cambiamento dei valori e dello storico sia andando avanti sia tornando all'inizio. Schermate in `docs/vpt/ux/kpi-trends/`.

## Card KPI sul canvas

Il pannello Metriche resta com'era. Le analisi sulla tela hanno un titolo singolo, una lettura principale più grande e una superficie appena colorata con la tinta del grafico. Le serie temporali evidenziano l'ultimo campione disponibile. Rimangono le unità utili e la tabella in «Visualizza dati». I colori del layout esistente restano salvati. I nuovi layout distinguono durata, code, carico e costi.

Verifica sulla demo Prosimos a 1440 e 390 px, anche scorrendo al punto senza casi chiusi. Sei test Playwright passati. Schermate in `docs/vpt/ux/canvas-kpi/`.
