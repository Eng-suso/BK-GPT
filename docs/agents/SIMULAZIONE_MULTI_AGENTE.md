# Simulazione: il sistema multi-agente AS-IS → TO-BE → consegna

Data: 2026-12-05. Segue [`ANALISI_HARNESS_AGENTI.md`](./ANALISI_HARNESS_AGENTI.md): gli
agenti qui sotto girano sul kernel descritto lì (task list, verifica obbligatoria, budget
per compito, `delegate()` con artefatti tipizzati). Non sostituisce il piano del Verified
Process Twin (`docs/vpt/PLAN.md`): lo **usa**. Gli agenti orchestrano i componenti che il
VPT misura; nessun agente abbassa una meta del VPT o presenta come validato ciò che il VPT
non ha validato.

---

## 1. Dove siamo

Il motore c'è ed è ricco, gli agenti no.

| Cosa esiste | Dove |
| --- | --- |
| Run con ripetizioni e seed figli, gruppi di replica | `simulation/service.py:368-389` |
| Rapporto di compatibilità BPMN ↔ motore | `simulation/compatibility.py`, `POST …/simulation-compatibility` |
| Template dello scenario dal BPMN, IR, soundness | `simulation/scenario_builder.py`, `simulation/ir/` |
| Provenienza dei parametri | `simulation/provenance.py`, `POST …/simulation-provenance` |
| Affermazioni dei file come fonte dei parametri (proposte) | `simulation/claims.py`, `claim_matching.py` |
| Sensitività (tornado) | `simulation/sensitivity.py` |
| Esperimenti suggeriti sul collo di bottiglia (euristica, M/M/c) | `simulation/advisor.py` |
| What-if in linguaggio naturale → modifiche tipizzate | `simulation/whatif.py` (LLM, un colpo) |
| Lettura per il cliente con cifre solo dai run (`[K#]`) | `simulation/narrative.py` (LLM, un colpo) |
| Scenari baseline/alternativi con esito | `api/routes/simulation_scenarios.py` |
| Event log, KPI, conformance, discovery in corso (B3) | `backend/eventlog/`, `docs/vpt/PLAN.md` V2 |

Cosa manca:

- **Nessuna chat può usare la simulazione**: 21 endpoint, 0 tool per gli agenti.
- I tre pezzi con LLM (what-if, narrativa) sono **chiamate singole** dal pannello, non
  agenti: non pianificano, non verificano, non iterano.
- L'advisor è un'euristica a un passo: propone, ma nessuno lancia, confronta, scarta e
  ripropone.
- Il passaggio AS-IS → TO-BE → consegna lo fa il consulente a mano, pannello per pannello.

---

## 2. La squadra

Sei agenti, ognuno con un mestiere, un insieme di tool stretto, un verificatore
deterministico e un artefatto di uscita tipizzato. Gli agenti si passano **artefatti**, non
conversazioni.

```text
                       ┌──────────────────────────────┐
  consulente  ───────► │  Simulation Lead (orchestra) │ ◄── task list visibile in UI
                       └──────┬───────────┬───────────┘
                 delegate()   │           │   delegate()
        ┌─────────────────────┘           └───────────────────────┐
        ▼                                                         ▼
┌───────────────┐   TwinReport   ┌───────────────┐  Portfolio  ┌───────────────┐
│ AS-IS Twin    │ ─────────────► │ TO-BE Design  │ ──────────► │ Experiment    │
│ (calibrazione)│                │ (alternative) │ ◄────────── │ Runner        │
└───────┬───────┘                └───────┬───────┘  Verdicts   └───────────────┘
        │                                │
        ▼                                ▼
┌──────────────────────────────────────────────┐
│ Critic (statistica e provenienza, può bloccare)│
└──────────────────────┬───────────────────────┘
                       ▼
               ┌───────────────┐
               │ Delivery      │ ──► DeliveryPack (per il cliente)
               └───────────────┘
```

### 2.1 Simulation Lead (orchestratore)

- **Mestiere**: capisce l'obiettivo del consulente ("ridurre il tempo di approvazione
  sotto i 3 giorni senza assumere"), lo traduce in KPI e vincoli, scrive il piano, delega,
  decide quando si consegna.
- **Tool**: `delegate`, `plan_update`, lettura di workspace/processo/scenari, domande al
  consulente (interrupt).
- **Uscita**: `SimulationBrief` (obiettivo, KPI con unità, vincoli, orizzonte, criteri di
  successo) e, alla fine, l'ok alla consegna.
- **Verifica**: il brief ha KPI misurabili dal motore e vincoli esprimibili come modifiche
  dello scenario; altrimenti chiede al consulente, non inventa.

### 2.2 AS-IS Twin Agent (calibrazione)

Ottimizzato per l'AS-IS: il suo lavoro è un gemello del processo attuale **di cui si
conosce la fedeltà**.

- **Passi**: compatibilità BPMN → template dello scenario → parametri da log (discovery,
  quando B3 è chiuso) e da fonti (claims, sempre come proposte) → provenienza di ogni
  parametro → run replicato della baseline → confronto con il log reale (conformance e
  metriche del protocollo VPT) → elenco delle lacune con il loro peso.
- **Tool**: `sim_compatibility`, `sim_template`, `sim_provenance`, `sim_claims_propose`,
  `eventlog_kpi`, `eventlog_conformance`, `sim_run(replications)`, `sim_validate_twin`
  (confronto simulato vs osservato con le metriche già definite nel protocollo).
- **Uscita**: `TwinReport` — parametri con fonte e fiducia, fedeltà misurata con IC,
  lacune ordinate per impatto sul KPI del brief, stato `validato` / `da calibrare` /
  `insufficiente`.
- **Verifica**: lo stato `validato` lo decide il codice sulle soglie del VPT, mai il
  modello. Senza log, il gemello resta `da fonti` e lo dice.
- **Domande attive**: le lacune diventano domande per il consulente ordinate per quanto
  riducono l'incertezza sul KPI (è il punto V4/VPT-04 del piano: finché non è chiuso,
  l'ordine è quello della sensitività, dichiarato come tale).

### 2.3 TO-BE Design Agent (alternative)

Ottimizzato per il TO-BE: genera alternative **realizzabili** e le porta al confronto.

- **Fonti delle idee**: esperimenti dell'advisor (risorsa in più, automazione,
  riallocazione, passo senza valore), what-if del consulente, cambi di struttura del BPMN
  (via Canvas Agent con `delegate`), attività svolte da agenti AI (VPT-09 quando chiuso).
- **Tool**: `sim_advisor_experiments`, `sim_whatif_translate`, `sim_scenario_create`
  (baseline invariata, alternativa come patch tipizzata), `sim_sensitivity`, `delegate`
  al Canvas Agent per le modifiche strutturali.
- **Uscita**: `ScenarioPortfolio` — alternative con patch, ipotesi, costo di
  implementazione dichiarato dal consulente o marcato come assente.
- **Verifica**: ogni alternativa passa soundness e compatibilità prima di essere
  proposta; le patch fuori scala si scartano e si contano (stessa regola di `whatif.py`).

### 2.4 Experiment Runner

Puramente operativo, quasi senza LLM: esegue i confronti come esperimenti.

- **Tool**: `sim_run` con seed accoppiati baseline/alternativa, ripetizioni fino a IC
  sotto una larghezza obiettivo o al budget, `sim_compare`.
- **Uscita**: `ComparisonVerdict` per alternativa — Δ di ogni KPI con IC, metodo,
  numero di ripetizioni, esito `migliora` / `peggiora` / `non distinguibile`.
- **Verifica**: niente verdetto senza IC; `non distinguibile` quando l'IC contiene zero.

### 2.5 Critic (statistica e provenienza)

Il verificatore indipendente. Non scrive alternative: le può **bloccare**.

- **Controlli**: ogni numero nel testo viene da un run (segnaposto `[K#]`, come in
  `narrative.py`); nessun guadagno dichiarato con IC che contiene zero; finestre di misura
  compatibili; parametri `Manual` o `declared` dichiarati nelle ipotesi; gemello non
  validato → la raccomandazione dice "stima su gemello non validato".
- **Uscita**: `CriticReport` con esito `ok` / `da correggere` (con l'elenco) / `blocca`.
- **Regola**: un `blocca` torna al Lead, che non può consegnare finché il Critic non dà
  `ok` o il consulente non accetta esplicitamente il rischio (registrato).

### 2.6 Delivery Agent (consegna al cliente)

- **Mestiere**: scrive il pacchetto finale nel linguaggio del cliente, senza tecnicismi
  nel percorso ordinario (regola di prodotto del VPT): situazione attuale, cosa cambia,
  quanto (con incertezza detta in parole), cosa serve per farlo, rischi e ipotesi, cosa
  misurare dopo.
- **Tool**: `sim_narrative` (cifre solo per segnaposto), lettura degli artefatti,
  esportazione (documento, slide) con le tabelle generate dal codice.
- **Uscita**: `DeliveryPack` con la tracciabilità di ogni numero (run, scenario, revisione,
  seed).
- **Verifica**: passa dal Critic prima di arrivare al consulente.

---

## 3. Contratti fra agenti

Artefatti Pydantic salvati e versionati, con impronta. Sono la memoria condivisa della
squadra: un agente riparte dall'artefatto, non dalla chat.

| Artefatto | Prodotto da | Letto da | Campi chiave |
| --- | --- | --- | --- |
| `SimulationBrief` | Lead | tutti | obiettivo, KPI (nome, unità, direzione), vincoli, orizzonte, soglie di successo |
| `TwinReport` | AS-IS | TO-BE, Critic, Delivery | scenario baseline e revisione, parametri con fonte/fiducia, fedeltà con IC, stato, lacune |
| `ScenarioPortfolio` | TO-BE | Runner, Critic | alternative: patch, ipotesi, costo di implementazione, origine dell'idea |
| `ComparisonVerdict` | Runner | TO-BE, Critic, Delivery | KPI, Δ, IC, metodo, ripetizioni, seed, esito |
| `CriticReport` | Critic | Lead | esito, problemi con riferimento all'artefatto e al campo |
| `DeliveryPack` | Delivery | consulente | testo, tabelle, ipotesi, rischi, tracciabilità |

---

## 4. Regole non negoziabili

1. **Il modello non scrive numeri.** Ogni cifra rivolta al cliente è un segnaposto
   risolto dal codice sui run (estende la regola di `narrative.py` a tutta la squadra).
2. **Validato lo decide il codice**, sulle soglie del VPT.
3. **Nessun run parte da testo letto.** Un'alternativa nasce dal brief, dall'advisor o
   dal consulente; un documento del cliente può proporre un parametro (claims), mai
   lanciare un esperimento (V1 dell'analisi).
4. **Le approvazioni del consulente** (parametri `declared`, accettazione di un rischio)
   sono interrupt registrati, con chi e quando.
5. **Budget di calcolo**: il Runner ha un tetto di ripetizioni e di tempo per
   esperimento, dichiarato nel brief; oltre, consegna con IC più largo e lo dice.

---

## 5. Piano

| Punto | Cosa | Meta | Dipende da |
| --- | --- | --- | --- |
| **S0** | Tool di sola lettura sulla simulazione per le chat Processo e Consulente (run, scenari, esiti, compatibilità, provenienza) | Il set L3 "spiegami l'ultima simulazione" passa senza aprire il pannello; 0 cifre non tracciate (test) | H0.1-H0.3 |
| **S1** | AS-IS Twin Agent + `TwinReport` | Su 3 processi del set di sviluppo il `TwinReport` coincide con lo stato calcolato dal codice in 3/3; ogni parametro ha fonte | H1.1, S0 |
| **S2** | Experiment Runner + `ComparisonVerdict` con seed accoppiati | Su un caso con effetto noto (risorsa in più su collo di bottiglia sintetico) il verdetto è `migliora` con IC che esclude zero; su effetto nullo `non distinguibile` | S1 |
| **S3** | TO-BE Design Agent + `ScenarioPortfolio` | Sui sintetici con collo di bottiglia noto, l'alternativa migliore del portafoglio sta nell'IC della migliore a posteriori in ≥ 80% dei casi | S2 |
| **S4** | Critic | Set di 15 consegne con errori seminati (cifra inventata, IC che contiene zero, gemello non validato presentato come validato): 15/15 bloccate | S2 |
| **S5** | Delivery Agent + Lead | E2E: dal brief al `DeliveryPack` senza toccare JSON; gate UX (screenshot desktop e mobile in `docs/vpt/ux/S5/`) | S1-S4, H1.3 |

Stato S0 (2026-12-05): fatto, tool `read_simulation` e controllo delle cifre nel kernel
(dettagli in `ANALISI_HARNESS_AGENTI.md`, sezione 8); il set L3 resta da misurare con il
modello vero.

Stato S1 (2026-12-05): fatto lato codice, misura con il modello vero da fare.

- `simulation/twin.py`: il `TwinReport` (stato, ragioni, parametri con fonte, fedeltà,
  lacune in ordine di peso). Lo stato lo decide `twin_status`, sulle soglie qui sotto.
- `eventlog/fidelity.py`: il confronto log reale contro repliche, uscito dalla route di
  validazione perché lo usa anche il gemello.
- `toolsets/simulation_twin.py`: `assess_twin` per gli agenti. Il testo per l'agente ha le
  cifre scritte dal codice; il `TwinReport` viaggia come artefatto del tool, intatto, e
  `delegate` lo passa a chi ha delegato. Il controllo della risposta segna un rapporto che
  chiama validato un gemello che non lo è, o che non dice lo stato del codice.
- L'agente è un destinatario della delega (`target="twin"`) da Consulente, Progetto e
  Processo, in sola lettura; il suo mestiere è nel contratto `TWIN_AGENT_CONTRACT`.
- Meta: sui 3 processi di `tests/simulation/test_twin.py` (senza log, log uguale alla
  simulazione, casi lunghi il doppio) il rapporto è `da_fonti`, `validato`, `da_calibrare`
  come calcolato dal codice, 3/3, e ogni parametro ha una fonte (un valore di partenza del
  motore lo dice ed è una lacuna). Il rapporto è del codice per costruzione; quello che resta
  da misurare con il modello vero è che l'agente lo riporti senza promuoverlo (il controllo
  lo segna; serve il limite di spesa OpenAI alzato).
- Lacune ordinate per quota del tempo dei casi nell'ultimo run: euristica dichiarata nel
  rapporto finché VPT-04 non chiude.

Stato S2 (2026-12-06): fatto, meta raggiunta sul motore vero; la misura con il modello vero
(che l'agente riporti l'esito senza promuoverlo) resta da fare come per S1.

- `simulation/experiment.py`: il `ComparisonVerdict`. Le stesse regole del pannello
  (SIM-04): differenze a coppie sugli stessi seed (Welch se le coppie non ci sono, e lo
  dice), intervallo al 95% con la t di Student (`student_t.py`, la stessa di `studentT.ts`),
  Bonferroni sulle alternative confrontate insieme, `migliora` / `peggiora` solo se
  l'intervallo esclude lo zero, niente verdetto con meno di due ripetizioni per parte.
  Precisione: intervallo del KPI principale entro il 5% della baseline; se no, le ripetizioni
  che servono (la mezza ampiezza va con 1/√n), fino al tetto di 20 per parte, e oltre lo dice.
- `simulation/experiment_runner.py`: l'esperimento su un'alternativa salvata nel workspace
  degli scenari. AS-IS e alternativa in coda con il seed comune e le stesse ripetizioni (la
  ripetizione i di tutti e due parte da seed + i); un gruppo già fatto sulle revisioni di
  oggi si riusa. Il verdetto si legge dalle ultime ripetizioni sulla revisione di oggi dello
  scenario, dell'AS-IS e del BPMN; mancanti o in corso, lo dice. Le ripetizioni non fanno
  più parte della bozza salvata: sono il budget dell'esperimento.
- `toolsets/simulation_experiment.py`: `run_experiment` e `compare_scenario`, il verdetto come
  artefatto intatto (anche attraverso `delegate`), le cifre scritte dal codice. Il controllo
  della risposta segna chi presenta come miglioramento un'alternativa non distinguibile, o
  non dice l'esito.
- L'Experiment Runner è un destinatario della delega (`target="experiment"`) da Consulente,
  Progetto e Processo. È l'unico specialista che mette in coda simulazioni: solo di scenari
  salvati dal consulente, senza cambiare scenari o parametri (regola 3).
- Meta, motore vero (`tests/simulation/test_simulation_ir_engine.py`, job
  `prosimos-runner`): collo di bottiglia sull'approvazione (un approvatore, 1100 s di media,
  un arrivo ogni 1200 s), cinque ripetizioni per parte con gli stessi seed. Un approvatore in
  più: `migliora`, tempo medio di un caso da 5107 s a 4458 s, differenza −650 s con intervallo
  da −1122 a −177 s. Costo dell'approvatore cambiato: `non distinguibile` (differenza 0).
  La stessa meta passa dal workspace con un motore finto (`tests/simulation/test_experiment.py`).
- Limiti: il controllo sulla parola "migliora" guarda il turno intero; con più alternative
  di esito diverso nello stesso turno non sa a quale si riferisce la frase (lo farà il
  Critic, S4). Un agente non aspetta le simulazioni in coda: riporta che sono in corso.

Soglie di `validato` (proposta, decisione 4 qui sotto): almeno 3 ripetizioni della baseline
sulla revisione attuale del BPMN, almeno 30 casi completi nel log reale, tempo medio di un
caso entro il 10% del reale contando il mezzo intervallo al 95%, distanza dei percorsi (NGD)
sotto 0,20 contando il suo intervallo.

S0 è utile da subito e non dipende dalla ricerca in corso (B3). S1 usa la discovery
quando B3 chiude; prima lavora con parametri da fonti e template, dichiarandolo.

## 6. Decisioni che servono a Sohayb

1. **Dove vive la squadra**: una chat "Simulazione" nuova, o la chat Processo che
   delega al Lead. Proposta: chat Processo come ingresso, Lead come sotto-agente; la UI
   mostra la task list.
2. **Budget di calcolo per esperimento** (ripetizioni massime, minuti) e se gli
   esperimenti lunghi girano nei worker.
3. **Formato della consegna**: documento, slide, o entrambi.
4. **Soglie di `validato` del gemello** (S1): la proposta sopra (10% sul tempo medio di un
   caso con l'intervallo, NGD 0,20, 3 ripetizioni, 30 casi). Stanno in un posto solo,
   `simulation/twin.py`.
