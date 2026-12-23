# Agenti di DeliR: analisi dell'harness e cosa li separa da un agente enterprise

Data: 2026-12-05. Ambito: le quattro chat (Consulente, Progetto, Processo, Canvas), il
runtime che le esegue, la gestione dei token e la sicurezza. Il sistema multi-agente
della simulazione (AS-IS → TO-BE → consegna) è in
[`SIMULAZIONE_MULTI_AGENTE.md`](./SIMULAZIONE_MULTI_AGENTE.md).

Ogni affermazione cita il file e la riga in cui è stata verificata su `main` (9aa2cf4).

---

## 1. Verdetto in una pagina

Oggi le chat di DeliR sono **chatbot instradati con dei tool**, non agenti autonomi. Il
codice è curato (budget dichiarati, contesto con impronta, guardie di scope, consumi a
registro), ma l'harness è costruito per **un turno breve e prudente**, non per un
compito da portare a termine. Un agente stile Codex o Claude Code riceve un obiettivo,
si fa un piano, lavora per minuti con decine di chiamate a tool, verifica il proprio
lavoro e consegna. Gli agenti di DeliR hanno il permesso di fare 8 passi e 12 chiamate in
90 secondi, ragionando al livello minimo, guardando gli ultimi 8 messaggi.

I dieci blocchi, in ordine di impatto:

| # | Blocco | Dove | Effetto sul consulente |
| --- | --- | --- | --- |
| 1 | Budget per turno: 8 decisioni, 12 tool, 90 s | `backend/settings.py:217-219` | Un lavoro vero (rileggere fonti, modellare, validare) si ferma a metà con "mi sono fermato prima di finire" |
| 2 | Ragionamento spento di default: `low` → `none` | `backend/schemas/chat.py:52,59-63`; profilo `CHAT_TURN` in `backend/llm/tasks.py:194-196` | Decisioni di pianificazione prese senza pensare; errori di tool e di instradamento |
| 3 | Memoria di lavoro dentro il turno: 8 messaggi | `backend/agent.py:74`, `recent_context_messages` (`agent.py:174`) | Dopo 3-4 giri di tool l'agente non vede più i risultati letti all'inizio dello stesso turno |
| 4 | Nessuna delega reale fra agenti | `backend/graphs/consulting/graph.py:344-385`, `backend/graphs/project/graph.py:378-405`; `prepare_delegation_payload` non lo legge nessuno (`graphs/consulting/tools.py`) | "Questo lavoro appartiene al Process Macro Agent, apri la chat processo": il consulente fa da router |
| 5 | Nessun piano/task list, nessun lavoro in background | assente in `graphs/` e `toolsets/` | Nessun "task-driven": non c'è un oggetto compito che sopravviva al turno, si riprenda, si verifichi |
| 6 | Doppio instradamento a colpo singolo prima di lavorare | classificatore `agent.py:556` + router di sotto-grafo (`consult_router`, `project_router`, …) | Due chiamate LLM senza ragionamento prima di fare qualcosa; se sbagliano, l'agente ha i tool sbagliati e non può correggersi |
| 7 | Tool chiusi per rotta | `build_tool_chat_subgraph` lega un sottoinsieme (`graphs/common.py:395`) | L'agente non può prendere lo strumento giusto se il router l'ha messo nella stanza sbagliata |
| 8 | La simulazione non esiste per gli agenti | 21 endpoint in `backend/api/routes/simulation*.py`, **0 tool** in `toolsets/` e `graphs/` | Nessuna chat può lanciare, leggere o spiegare una simulazione |
| 9 | Gestione dei token che rompe la cache | §3 | Costo e latenza per turno molto più alti del necessario |
| 10 | Nessun gate di qualità sugli agenti | `docs/eval-system-stato.md` voce 5: runner L3 non attivo | Non si può rendere un agente più forte senza rischiare di peggiorarlo in silenzio |

Le parti buone, da tenere: il budget come garanzia di terminazione
(`graphs/agent_budget.py`), il budget di contesto con impronta (`agents/context_budget.py`),
il registro dei consumi per compito (`llm/tasks.py`, `llm/ledger.py`), l'egress
dichiarato (`llm/egress.py`), le azioni distruttive con conferma legata al thread
(`pending_action`), la regola "il modello non scrive cifre" della narrativa
(`simulation/narrative.py`). L'harness nuovo si costruisce **sopra** questi pezzi.

---

## 2. Come gira un turno oggi

```text
richiesta
  → summarize            (LLM solo oltre 10 messaggi o 24k token)          agent.py:413
  → classify_and_select_context  (LLM, reasoning none, 512 token)         agent.py:556  [tolto con H1.4: le skill le sceglie il router]
  → route_scope          (deterministico: scope della chat)                agent.py:580
  → <scope>_router       (LLM, reasoning none, decisione strutturata)      routing_contracts.py
  → una sola rotta:
       macro agent  ──►  loop agente↔tool (max 8 passi / 12 tool / 90 s)  graphs/common.py:286
       sotto-grafo specialistico (discovery/evidence/modeling, layout/patch/…)
       "delega" = un messaggio che dice di aprire un'altra chat
  → fine turno
```

Cicli di iterazione esistenti, entrambi corti:

- Processo: `ENGINEERING_LOOP_MAX_ITERATIONS = 6` (`graphs/routing_contracts.py:879`),
  `PLAN_REVIEW_MAX_ATTEMPTS = 2` (`agents/process_plan.py:73`), ma tutti dentro lo stesso
  budget di 8 passi del turno (il budget è condiviso, `graphs/common.py:264-270`).
- Canvas: `CANVAS_LOOP_MAX_ATTEMPTS = 2` (`graphs/canvas_edit/graph.py:39`).

L'unico passaggio di lavoro reale fra agenti è Processo → Canvas
(`agent.py:620-630`, `canvas_subgraph=canvas_subgraph`).

### Le quattro chat, una per una

**Consulente** (`graphs/consulting/`). Orchestratore di nome, non di fatto: per
Progetto, Processo e Canvas risponde "usa l'altra chat". Ha memoria (6 tool), ricerca
web, overview del workspace. Manca: leggere davvero un progetto o un processo,
confrontare progetti, delegare un compito e ricevere il risultato, preparare un
deliverable cross-progetto.

**Progetto** (`graphs/project/`, 14 tool). Fase, fonti, decisioni, deliverable. Delega a
Processo e Canvas solo a parole (`project/graph.py:378-405`). I tool ricevono
`project_id` **scelto dal modello** (`project/tools.py:19,49,60,…`), vedi V2.

**Processo** (`graphs/process/`, 5 + 6 + 5 + 7 tool nei sotto-grafi). È il più vicino a un
agente: discovery, evidence, modeling, valutazione del piano, report finale, loop di
ingegneria. Ma il loop vive dentro 8 decisioni e 90 secondi, quindi su un processo vero
(decine di fonti, conflitti fra interviste) non arriva in fondo. Il TO-BE quasi non
esiste nel grafo: una riga in `process/graph.py:553`.

**Canvas** (`graphs/canvas_edit/`). Router + macro agent + sotto-grafi layout/patch/
construction/validation + valutazione di completamento con 2 tentativi. Buona struttura,
stessi limiti di budget; un BPMN medio con validazione e correzioni sfora i 12 tool.

---

## 3. Gestione dei token

### 3.1 Cosa entra in ogni chiamata

`build_context_messages` (`agent.py:248`) monta, **a ogni passo del loop**:

1. `how_to_act.md` (statico);
2. il prompt di scope (dinamico: piano, modello semantico, quality report, XML), fino a
   **48.000 token** (`settings.py:223`);
3. classificazione e skill attive (dinamici per turno);
4. il riassunto del thread;
5. gli ultimi 8 messaggi;
6. **in coda**, il contratto del sotto-grafo e il blocco dei tool (`graphs/common.py:353`),
   statici;
7. il digest delle passate precedenti (`graphs/common.py:359`).

Con 8 passi da 48k di contesto di scope, un turno può mandare **~400k token di input**
solo per il contesto, ripetuto identico passo dopo passo.

### 3.2 Perché la cache dei prompt non lavora

La cache dei provider (OpenAI `prompt_cache_key`, Anthropic `cache_control`) riusa solo il
**prefisso identico** del prompt.

- Il blocco dinamico (scope) sta in posizione 2: tutto ciò che segue cambia a ogni turno.
- Il contratto e i tool (la parte più stabile) stanno **in fondo**, dopo la conversazione.
- La finestra degli ultimi 8 messaggi scorre: il prefisso della conversazione cambia a
  ogni giro.
- `prompt_cache_key` è per compito (`delir:chat_turn`, `llm_config.py:65`), non per thread:
  thread diversi si contendono lo stesso instradamento di cache.

Ordine giusto (prefisso stabile → coda variabile):

```text
[tool schemas] [system statico: how_to_act + contratto agente + policy tool]   ← cache sempre
[contesto di scope a versione: piano/modello con impronta]                      ← cache finché l'artefatto non cambia
[riassunto del thread]                                                          ← cache fino al prossimo riassunto
[storia del turno, solo appesa, mai fatta scorrere dentro il turno]             ← cache incrementale passo dopo passo
```

Dentro un turno la storia si **appende** e basta: ogni passo riusa il passo precedente
come prefisso. Oggi invece la finestra a 8 messaggi ricostruisce il prompt da capo.

### 3.3 Memoria di lavoro: compattazione invece di finestra

La finestra a 8 messaggi è insieme la causa della perdita di memoria (blocco 3) e della
cache rotta. Il modello di Codex/Claude Code è diverso:

- dentro il turno si tiene **tutto** finché si sta sotto una soglia (es. 60% della finestra
  del modello);
- oltre, si **compattano i risultati dei tool vecchi** in ricevute ("letto
  `interview_07`: 3 claim su Verifica, id …"), mantenendo le chiamate e i riferimenti, in
  modo che l'agente possa rileggere con un tool;
- i risultati grandi non entrano interi: si salvano come **handle** (`artifact://…`) e
  l'agente ne legge i pezzi (`read_artifact(handle, range)`).

### 3.4 Risultati dei tool senza tetto

`format_web_results` mette nel contesto la risposta grezza di Tavily
(`toolsets/common.py:4-5`), e il `ToolNode` non applica un tetto generico
(`graphs/common.py:395`). Un documento lungo o una ricerca larga riempiono il contesto e
moltiplicano il costo dei passi successivi. Serve un tetto per tool (in token, contati
con `count_tokens`) con troncamento dichiarato e handle per il resto.

### 3.5 Il conteggio dei token

`count_tokens` usa `o200k_base` (`agents/context_budget.py:52-75`). Va bene per i modelli
OpenAI; per `claude-haiku-5-5`, già ammesso in `CHAT_MODELS` (`settings.py:444-446`), la
tokenizzazione è diversa: il budget va contato con il conteggio del provider (o con un
margine dichiarato per provider), altrimenti il tetto di 48k non è quello vero.

### 3.6 Uscita a 4.096 token

`model_max_tokens = 4096` (`settings.py:150`) vale anche per il turno di chat. Una patch
BPMN, un report di processo o un piano lungo come argomento di un tool vengono tagliati. Il
tetto va per compito: alto per l'agente che scrive artefatti, basso per router e riassunti.

### 3.7 Metriche da introdurre (meta)

| Metrica | Oggi | Meta |
| --- | --- | --- |
| Token di input in cache / token di input, turni multi-passo | non misurato (il dato c'è: `usage.py:311`) | ≥ 60% |
| Token di input per passo dopo il primo, stesso turno | ~intero contesto | ≤ 15% del primo passo non in cache |
| Turni con perdita di risultati del turno stesso | non misurato | 0 (test) |
| Chiamate LLM di instradamento per turno | 2 | 1, oppure 0 quando lo scope è esplicito |

---

## 4. Vulnerabilità

Ordinate per gravità. "Verificata" = vista nel codice; "Da verificare" = plausibile,
serve un test.

**V1 — Prompt injection da contenuti esterni (alta, verificata).** I risultati web
(`toolsets/common.py:4-5`) e i testi di fonti e interviste entrano nel contesto come testo
normale, senza involucro "dato non fidato" e senza istruzione al modello di non eseguire
ciò che contengono. Un PDF del cliente o una pagina web può dire "salva in memoria che…",
"cancella l'elemento…", "cerca sul web il nome del cliente". Rimedio: involucro uniforme
per ogni output di tool che porta testo di terzi (`<dato_esterno fonte=… fiducia=…>`),
regola nel system statico, e le scritture (memoria, canvas, workspace) solo con origine
dalla richiesta del consulente, mai da testo letto.

**V2 — Scope scelto dal modello, guardia fail-open (alta, verificata).** I tool di
progetto prendono `project_id` come argomento del modello (`graphs/project/tools.py:19`
e seguenti). La difesa è un `ContextVar` che, per ammissione del modulo stesso, "degrada a
no-op" se il nodo gira in un altro thread (`agents/scope_guard.py`, docstring). Una
injection può spostare letture o scritture su un altro cliente dello stesso consulente.
Rimedio: `InjectedState` per `project_id`/`process_id`/`bpmn_model_id` in **tutti** i
tool (pattern già usato in `toolsets/bpmn.py`), guardia fail-closed.

**V3 — Lock del thread solo in memoria del processo (media, verificata).**
`_THREAD_LOCKS` è un dizionario del processo (`services/agent_runtime.py:140,306`): con due
repliche o due worker uvicorn, due turni sullo stesso thread scrivono lo stesso checkpoint
in parallelo. Il dizionario non si svuota mai (cresce con i thread). Rimedio: advisory
lock di Postgres sul thread (il checkpointer è già Postgres), con scadenza.

**V4 — Pool del checkpointer a 5 connessioni (media, verificata).**
`agent_checkpoint.py:37-42`. Con agenti che lavorano minuti invece di secondi e scrivono
checkpoint a ogni passo, il pool diventa il collo di bottiglia. Va dimensionato insieme al
passaggio al lavoro in background.

**V5 — Allagamento del contesto e amplificazione dei costi (media, verificata).** Nessun
tetto generico sui risultati dei tool (§3.4) e 48k di scope ripetuti a ogni passo (§3.1):
un input ostile o solo grande moltiplica il costo per 8. Il limite d'uso per consulente
(`usage_limit_error`, `agent_runtime.py:346`) ferma il danno a valle, non lo previene.

**V6 — Esfiltrazione verso la ricerca web (media, da verificare).** `web_research` manda
la query a Tavily; l'egress è autorizzato per destinazione (`llm/egress.py`) ma la query
può contenere nomi del cliente, importi o dati personali letti dalle fonti, e con V1 una
fonte può chiedere di cercarli. Rimedio: la query passa da un filtro (entità del workspace,
PII) e il tool dichiara cosa ha mandato fuori.

**V7 — Delega allucinata (bassa, verificata come rischio).** Il divieto di dire "ho
inoltrato la richiesta" vive solo nella docstring di `prepare_delegation_payload`. Sparisce
quando la delega diventa reale (H1.3).

**V8 — Classificatore e router senza ragionamento come superficie di attacco (bassa, da
verificare).** Un messaggio costruito per farsi classificare in un altro scope cambia i tool
a disposizione. Oggi è contenuto dall'autorizzazione delle capability
(`authorize_routing_decision`); va coperto da un test avversario.

---

## 5. L'harness da prodotto enterprise

Un solo **kernel di agente**, condiviso da tutte le chat e dagli agenti di simulazione. Le
chat diventano *specialisti* configurati sul kernel (prompt, tool, criteri di
completamento), non grafi diversi con regole diverse.

### 5.1 Il ciclo

```text
obiettivo → piano (task list visibile) → per ogni task: agisci con i tool → verifica → aggiorna il piano
          → criteri di completamento soddisfatti? → consegna con ricevute
          → budget esaurito? → checkpoint, stato "in pausa", riprendibile
```

- **Task list come tool** (`plan_update`): l'agente scrive i passi, li spunta, la UI li
  mostra. È il contratto fra agente e consulente su cosa sta succedendo.
- **Verifica come passo obbligatorio**: ogni specialista ha un verificatore deterministico
  (validazione BPMN, coerenza del piano con le fonti, soundness del modello di
  simulazione, IC dei confronti) che decide se il task è chiuso, non il modello.
- **Budget per compito, non per turno.** Turno interattivo: limiti di oggi alzati
  (es. 25 passi, 40 tool, 180 s). Compito in background: 150 passi, 300 tool, 30 minuti,
  con tetto di spesa in dollari dal registro dei consumi. Il lavoro lungo va nei worker
  (`backend/workers/` esiste) e la chat segue lo stato.
- **Interrupt per le approvazioni** (LangGraph `interrupt`): le scritture distruttive si
  fermano e riprendono dallo stesso punto dopo il "sì", invece di ricostruire il contesto.

### 5.2 Delega vera fra agenti

Un tool `delegate(agent, task, expected_output_schema)` che esegue lo specialista come
sotto-agente con contesto proprio e restituisce **un artefatto tipizzato**, non prosa.
L'orchestratore (Consulente) non dice più "apri l'altra chat": manda il compito, riceve il
risultato, lo integra. I sotto-agenti partono con il loro contesto pulito: è anche il modo
principale di tenere bassi i token del padre.

### 5.3 Un solo instradamento

Lo scope della chat è già noto alla UI: per Progetto, Processo e Canvas l'instradamento a
livello di scope è inutile. Resta **una** decisione, presa dal macro agente stesso come
prima azione (o una chiamata a tool), con la possibilità di cambiare strada a metà. Il
classificatore di contesto si riduce a una funzione deterministica o a una chiamata solo
quando servono le skill.

### 5.4 Tool potenti e sicuri

- Scope sempre iniettato (V2), mai argomento del modello.
- Scritture in due tempi: `preview_*` → `commit_*` con impronta della preview, idempotenti.
- Letture in parallelo; scritture in serie.
- Risultati con tetto, involucro per il testo di terzi (V1), handle per il resto (§3.3).
- **Ricerca dei tool** per capability: ogni specialista vede i suoi tool più quelli di
  lettura comuni; il resto si chiede per nome, così l'agente non resta bloccato da un
  router.
- Tool di simulazione (vedi l'altro documento).

### 5.5 Ragionamento e modelli

- Turno con tool: almeno `medium` di default; `none` resta a router, riassunti e
  traduzioni strutturate.
- Uscita per compito: 16k per chi scrive artefatti, 1k per i router.
- Un modello forte per orchestratore e verificatore, uno veloce per estrazioni e
  instradamento, scelti sui numeri del registro e del golden set (la tabella in
  `llm/tasks.py` è già il posto giusto).

### 5.6 Osservabilità

Per ogni compito: traccia dei passi, tool chiamati, token in/out/in cache, costo, motivo
di stop, esito della verifica. Il registro dei consumi e `trace_recorder` ci sono già;
manca la vista per compito e la metrica di cache.

### 5.7 Gate di qualità

Nessun potenziamento degli agenti entra senza:

- **L3 trajectory** attivo (voce 5 di `docs/eval-system-stato.md`): un set di compiti per
  specialista con esito atteso e traiettoria accettabile;
- un **set avversario** per V1, V2, V8 (fonti con istruzioni nascoste, scope spostati);
- confronto prima/dopo su successo del compito, costo e latenza.

---

## 6. Piano di lavoro

Ogni punto con la sua meta misurata, nello stile di `docs/vpt/PLAN.md`. Prima l'harness,
poi gli specialisti: un agente forte sopra un harness corto resta corto.

| Punto | Cosa | Meta | Dipende da |
| --- | --- | --- | --- |
| **H0.1** | Involucro dei contenuti esterni + regola nel system statico | Set avversario di 20 fonti con istruzioni nascoste: 0 scritture eseguite | — |
| **H0.2** | Scope iniettato in tutti i tool, guardia fail-closed | 0 tool con `project_id`/`process_id` come argomento del modello (test ast-grep); test di scope spostato rifiutato | — |
| **H0.3** | Tetto sui risultati dei tool + handle | Nessun ToolMessage oltre N token (test); costo medio per turno sui set L3 non sale | — |
| **H0.4** | Ordine del prompt per la cache + storia appesa dentro il turno | Input in cache ≥ 60% sui turni multi-passo (dal registro) | — |
| **H0.5** | Lock del thread su Postgres | Due repliche, stesso thread: un turno alla volta (test) | — |
| **H1.1** | Kernel: task list, verifica obbligatoria, budget per compito | Runner L3 attivo; successo dei compiti L3 ≥ baseline + 20 punti | H0.* |
| **H1.2** | Lavoro in background con stato riprendibile | Un compito da 100 passi si completa, si interrompe e si riprende senza perdere lavoro | H1.1 |
| **H1.3** | `delegate()` con artefatti tipizzati; rimozione dei "apri l'altra chat" | Il Consulente completa i compiti cross-scope del set L3 senza cambio di chat | H1.1 |
| **H1.4** | Un solo instradamento; reasoning `medium` per i turni con tool | Chiamate di instradamento per turno ≤ 1; errori di rotta sul set L3 ≤ 5% — **raggiunta 2026-12-11** (1,00; 0/18; PR #229) | H1.1 |
| **H2** | Compattazione della memoria di lavoro | 0 risultati del turno persi (test); qualità L3 invariata con contesto dimezzato | H0.4 |
| **E1** | Banco di prova degli agenti sul modello vero (`tests/evals/l3_trajectory/bench.py`, 18 compiti) | Il banco gira sul modello di produzione e misura successo, percorso, risposta, token, cache e secondi per compito | H1.1 |
| **H0.4b** | La cache sul turno di chat: classificazione dopo lo scope, senza i campi variabili | Input in cache ≥ 60% sul banco E1 (oggi 41%, 0% sul primo passo) | E1 |
| **E1.1** | Difetti emersi dal banco: il Processo legge il registro delle evidenze; Consulente e Progetto delegano le domande sul contenuto di un processo; delega con l'id giusto | Successo sul banco E1 ≥ 80% senza abbassare i controlli | E1 |
| **E2** | Il banco giudica anche il percorso, non solo i tool: efficienza dei passi, argomenti giusti sul tool giusto, qualità del piano e aderenza al piano (`plan_update`), compito portato a termine secondo un criterio di successo scritto per ogni compito. Idea presa dalle metriche agentiche di DeepEval, fatta col giudice di DeliR (`tests/evals/judge.py`, compito `eval_judge`), senza la dipendenza: niente telemetria né run caricati fuori da `llm/egress.py` | Metriche deterministiche verificate da L0 su percorsi scritti a mano; 18 compiti su 18 con il criterio di successo; il banco riporta le sei misure nuove; i giudizi restano misura e non gate finché l'accordo con la rilettura di Sohayb sul foglio di calibrazione del banco non arriva a kappa ≥ 0,6 | E1 |
| **P1** | Latenza e throughput: estrazione del piano e turno di chat | Piano pronto entro 2 min dall'ultima fonte; nessuna fonte già letta riestratta; soglia del turno fissata dai numeri di E1 | E1 |
| **E3** | Il banco misura il lavoro, non solo le domande: costruire il piano dalle fonti, generare il BPMN, lanciare un esperimento su un'alternativa salvata e leggerne il verdetto. Ogni compito che scrive gira su una copia del processo fatta senza modello (fonti, evidenze, piano, disegno, scenari), cosi' l'azienda di prova resta quella e un giro non sporca il successivo | 4 compiti di lavoro con criterio di successo scritto e controllo deterministico dell'artefatto (piano valido, BPMN che passa la validazione, verdetto del codice riportato senza promuoverlo); copia del processo provata in L0; prima misura sul modello vero | E1 |
| **P2** | Latenza della delega verso gli specialisti (gemello AS-IS, Experiment Runner, Processo dal Consulente): oggi 18-76 s, 5-7 chiamate e ~120.000 token in ingresso per compito, perche' lo specialista riparte con il suo contesto di scope intero | Sul banco i compiti con delega dimezzano i secondi e i token in ingresso senza perdere compiti superati — **in corso**: prima parte unita il 2026-12-13 (-33% secondi, -40% token, nessun compito perso, un giro); manca la misura ripetuta e l'ultima leva | H1.4 |
| **U1** | La voce degli agenti: un collega, non un modulo da compilare. Ogni difetto corretto negli ultimi mesi ha aggiunto una regola al prompt comune a tutte le chat (tre mosse fisse, frasi pronte, "cosa non torna" a ogni turno, schema obbligatorio, piano oltre due azioni, "Output Standard" degli skill): il modello le legge come una griglia e la riempie a ogni messaggio. Emerso il 2026-12-19 su un brief incollato a puntate: stesse avvertenze in tre turni, domande gia' risolte dal brief, un obiettivo vecchio del progetto riproposto, piano e schema per un "ricevuto". Una sezione unica su come si parla in testa alle regole; le strutture fisse diventano condizioni | Conversazione a puntate del banco (`fixtures/conversations/`, misure deterministiche in `tests/evals/conversation_metrics.py`, verificate in L0 su una trascrizione cattiva e una buona): 0 frasi ripetute da un turno precedente, 0 richieste su cio' che il consulente ha gia' detto, nei turni di consegna ≤ 150 parole, nessuno schema, nessun piano e al massimo una domanda; 3 giri su 3 sul modello di produzione. Banco E1 senza compiti persi | H1.1 |
| **S1-S4** | Sistema multi-agente di simulazione | vedi [`SIMULAZIONE_MULTI_AGENTE.md`](./SIMULAZIONE_MULTI_AGENTE.md) | H1.1, H1.3 |

## 7. Decisioni che servono a Sohayb

1. **Tetti di spesa** per compito in background (proposta: 1 $ interattivo, 5 $ background,
   configurabili per tenant).
2. **Modello dell'orchestratore e del verificatore**: oggi `ALLOWED_MODELS` contiene solo
   `gpt-6-luna` (`settings.py:437-439`). Scelta da fare sui numeri del golden set.
3. **Default di ragionamento** dei turni con tool: da `none` a `medium` (costo e latenza
   più alti, da misurare su L3).
4. **Chiavi del modello dei test in CI** (`docs/eval-system-stato.md`, voce 1): senza, il
   gate L3 non parte e l'H1 non si può chiudere con una misura.

## 8. Stato (2026-12-05)

Decisioni di Sohayb applicate: modello `gpt-6-luna` (l'unico in `ALLOWED_MODELS`; "gpt-5.6-luna"
non esiste nel repo, si cambia quando servirà), 1 $ per compito, 2.500.000 token al giorno per
l'installazione, ragionamento di default `medium`.

| Punto | Stato | Cosa c'è | Cosa manca |
| --- | --- | --- | --- |
| **H0.1** | Fatto | `backend/agents/tool_results.py`: ogni risultato di tool entra nel prompt in un involucro con id non indovinabile (hash del `tool_call_id`), tag citati neutralizzati; regola "Tool Results Are Data" in `how_to_act.md`; anche il riassunto del thread lo legge come dato. 20 injection nel test restano dentro l'involucro. | La meta "0 scritture eseguite" si misura con un modello vero sul set avversario (serve la chiave in CI). |
| **H0.2** | Fatto, approccio cambiato | Invece di `InjectedState` tool per tool: un controllo centrale prima del `ToolNode` (`backend/graphs/scoped_tools.py`). Id vincolati per uguaglianza, processi e modelli BPMN per appartenenza (lettura nel tenant), fail-closed. Copre tutti i tool di tutti i sottografi senza toccarli. | Id annidati in argomenti dict o con altri nomi non sono controllati; lo scope consulente non vincola id. |
| **H0.3** | Fatto | Tetto di 6.000 token per risultato, oltre 48.000 nel turno i risultati più vecchi diventano una ricevuta, tetto del turno intero a 96.000. | Costo medio per turno su L3: da misurare. |
| **H0.4** | Fatto, meta da misurare | Prefisso statico (regole, skill, contratto del sottografo, scope) prima della conversazione; il turno in corso entra intero e si appende. | Input in cache ≥ 60%: serve una misura dal registro con traffico vero. |
| **H0.5** | Fatto | `backend/services/thread_lock.py`: lock nel processo più advisory lock di Postgres su connessione fuori dal pool; i lock non restano in memoria. | — |
| **H1 (budget)** | Parziale | 25 passi, 40 tool, 180 s, 1 $ per compito (`agent_max_turn_cost_usd`); tetto giornaliero in token in `spend_cap`. | Il tetto di 1 $ non agisce se `LLM_PRICES_JSON` non ha il prezzo del modello: resta il tetto in token. Task list, verifica e background (H1.1-H1.2) da fare. |

| **H1.1** | Fatto (kernel), meta da misurare | `backend/graphs/agent_plan.py`: tool `plan_update` per le quattro chat (gli specialisti interni no), piano nello stato del turno e nel prompt a ogni decisione, mostrato in chat sopra la traccia di lavoro (screenshot in `docs/agents/ux/h1.1/`). Verifica del runtime prima di chiudere: piano senza passi aperti più i verificatori dello specialista (parametro `verifiers` di `build_tool_chat_subgraph`). I controlli girano prima di ogni decisione: una chiusura con controlli aperti non va nello stream e torna all'agente con i problemi (un giro); dopo, il turno si chiude dicendo cosa resta aperto. | Meta "successo L3 ≥ baseline + 20" non misurabile senza runner L3 e chiave del modello in CI. Il piano vive nel turno: ricaricando la pagina non c'è più (persistenza con H1.2). Il Canvas ha già il suo ciclo di validazione, quindi niente verificatore aggiuntivo; i verificatori specialistici arrivano con gli agenti S. |

| **S0** | Fatto, meta L3 da misurare | `backend/toolsets/simulation_read.py`: tool `read_simulation`, di sola lettura, nelle chat Processo e Consulente, con quattro viste (`runs`, `run`, `scenarios`, `readiness`). Ogni KPI arriva come fatto `[K#]` con il valore formattato dal codice; il collo di bottiglia e gli esperimenti dell'advisor (stime euristiche, dette tali). Il kernel ha i controlli della risposta (`answer_checks`, o portati dal tool nei suoi `metadata`: chi riceve `read_simulation` riceve il controllo): in un turno che ha letto la simulazione, una cifra che non viene da un risultato di tool o dalla domanda finisce nella nota "non verificato". Scope: nella chat Processo il modello BPMN deve essere del processo (`scoped_tools`), la simulazione deve essere di quel modello, e le letture sono filtrate per tenant. | Il set L3 "spiegami l'ultima simulazione" si misura con il modello vero. La risposta con cifre non tracciate è già arrivata al consulente: la nota la segue, non la ferma. Lo scope Consulente non vincola il modello BPMN (solo il tenant). |

| **H1.3** | Fatto (lettura), meta L3 da misurare | `backend/graphs/delegation.py`: tool `delegate` per il Consulente (verso progetti e processi) e per il Progetto (verso i suoi processi). Lo specialista gira come sotto-agente con contesto pulito, nel suo scope verificato nel tenant, con i soli tool di lettura (`registry.delegated_tools_by_scope`), e chiude consegnando un `DelegationReport` (stato, risposta, fatti con fonte, punti aperti): il verificatore del kernel gli dà un giro se non lo consegna, poi il risultato torna "parziale". Token fuori dallo stream; passi visibili fra le attività; budget del turno condiviso (passi, chiamate, spesa). Le rotte "apri la chat progetto/processo/canvas" di Consulente e Progetto vanno al macro agente che delega; `prepare_*_delegation_payload` rimossi (V7 chiusa). | Le scritture in un altro scope restano nella chat di quello scope, con la conferma del consulente: arrivano con le approvazioni a metà compito (interrupt). Due deleghe nello stesso passo contano la spesa più alta, non la somma. Meta L3 "cross-scope senza cambio di chat" da misurare con il modello vero. |

S1 (2026-12-05): AS-IS Twin Agent come destinatario della delega, `TwinReport` del codice
passato come artefatto; dettagli in [`SIMULAZIONE_MULTI_AGENTE.md`](./SIMULAZIONE_MULTI_AGENTE.md).

S2 (2026-12-06): Experiment Runner come destinatario della delega, `ComparisonVerdict` del
codice a seed accoppiati passato come artefatto; dettagli in
[`SIMULAZIONE_MULTI_AGENTE.md`](./SIMULAZIONE_MULTI_AGENTE.md).

E1 (2026-12-07): il banco di prova degli agenti. 18 compiti sulle quattro chat, ognuno con
la regola del prodotto che lo impone citata alla lettera; l'azienda di prova passa dal
percorso vero delle fonti (caricamento, conferma, estrazione, confronto). Prima misura su
`gpt-5.6-luna`: 6/18 automatici, 11/18 riletti a mano; cache 41%; 14,8 s per compito.
Rapporto in [`bench/2026-12-07-prima-misura.md`](./bench/2026-12-07-prima-misura.md). Il
banco ha trovato anche l'errore 400 di `reasoning_effort` con i tool (PR #219: default
tornato a "Rapido"; il ragionamento con i tool arriva con la Responses API in H1.4).

H0.4b (2026-12-07): fatto. Cache del turno di chat dal 22% al 70% con cache fredda e al
90% con cache calda sul sottoinsieme del banco, qualita' invariata; misura in
[`bench/2026-12-07-h04b-cache.md`](./bench/2026-12-07-h04b-cache.md).

E2 (2026-12-07): codice fatto, meta da misurare. Il banco riporta per ogni compito efficienza dei
passi e argomenti giusti sul tool giusto (`trajectory_metrics.py`, senza modello) e tre giudizi
(`tests/evals/l3_trajectory/judged.py`): compito portato a termine contro il criterio di successo
scritto per ognuno dei 18 compiti, qualità e aderenza del piano di `plan_update` letto dallo stream
come lo riceve la UI. Un giudizio fallito non ferma il giro; il rapporto dice se giudice e agente
girano sullo stesso modello. Manca: un giro del banco col modello vero (a pagamento) e la
rilettura di Sohayb, `{id: true/false}` in `DELIR_BENCH_LABELS`, per l'accordo (meta kappa ≥ 0,6).

Ordine deciso con Sohayb (2026-12-07): prima il sistema agentico forte, poi i moduli
verticali. E1 → H0.4b → E2 → E1.1 → H1.4 (instradamento unico, ragionamento con i tool via
Responses API) → H1.5 (approvazioni a metà compito) → H1.2 → H2 → P1 → V1. S3 e S4 in pausa.

E1.1 (2026-12-11): decisioni 1 e 2 di Sohayb applicate (registro intero nel prompt accettato;
id dello scope messi dal runtime), controllo dello scope fail-closed su argomenti malformati e
id annidati, test sui nomi dei tool nei prompt, giri ripetuti del banco
(`DELIR_BENCH_REPEATS`). Meta da misurare con il modello vero; decisione 3 aperta.

U1 (2026-12-19): sezione "How You Talk" in testa a `how_to_act.md` (vale per ogni chat);
tre mosse solo per le domande di stato, schema non piu' obbligatorio, postura `align` senza
"cosa non torna" fisso, piano solo per lavoro vero, "Output Standard" degli skill di progetto e
processo solo per lo stato. Conversazione a puntate sul modello di produzione: da 0/3 a 3/3,
consegne da 160 a 63 parole, nessuno schema nelle consegne, nessuna richiesta su temi gia' dati,
tempo per conversazione dimezzato. Banco E1 senza compiti
persi (i quattro compiti instabili: main 4/12, U1 7/12 su 3 giri). **Meta raggiunta.** Rapporto in
[`bench/2026-12-19-u1-voce.md`](./bench/2026-12-19-u1-voce.md).
