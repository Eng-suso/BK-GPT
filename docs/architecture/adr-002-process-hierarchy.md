# ADR-002: dal singolo processo all'architettura dei processi

Data: 23 dicembre 2026
Stato: **confermata da Sohayb il 23 dicembre 2026**, con le tre decisioni del § 7. F0-F3 sono fatti; F4-F7 da fare.

## In breve

- La diagnosi è giusta: ogni BPMN, simulazione e scenario appartiene a un processo solo.
- DeliR però non parte da zero. La mappa di aree e macroprocessi è già su `main` (PR #279), ma usa etichette di testo e
  frecce dedotte dai nomi: non sono dati su cui simulare.
- **La simulazione integrata si può fare con il motore attuale.** Tre processi separati, uniti in un modello solo, hanno
  attraversato tutta la catena di DeliR e Prosimos 2.1.
- **Mancava un requisito: le risorse condivise.** Nella prova, simulare la sola approvazione dà circa 4 ore; con gli stessi
  responsabili impegnati anche sui pagamenti sono circa 29.
- I collegamenti fra processi vanno anticipati da P1 a P0: servono a mappa, simulazione e scenari.

## 1. Gap analysis

| Componente | Cosa c'è oggi | Cosa manca |
|---|---|---|
| Database | area e macroprocessi come testo sul processo (`workspace_storage.py`, migrazione `0050`); un processo può stare in più macroprocessi | macroprocesso come oggetto con responsabile, ordine e padre; collegamenti salvati |
| Frontend | aree, macroprocessi, catena e salto al canvas (`CompanyProcessLandscape.tsx`, `ProjectProcessArchitecture.tsx`) | pagina del macroprocesso, conferma dei collegamenti, ritorno dal canvas |
| Collegamenti | calcolati nel browser quando un evento finale e uno iniziale hanno lo stesso nome (`processHandoffs.ts`) | stato confermato o rifiutato, origine e prova |
| BPMN | sottoprocessi e `callActivity` riconosciuti; `calledElement` scritto e riletto | il riferimento a un processo vero: oggi è il testo scritto dal modello AI |
| AI Discovery | l'agente di progetto crea processi; l'event log crea un processo per gruppo (`drawn_processes.py`) | proposta dei confini. `identify_cross_process_dependencies` non salva nulla e lo dichiara |
| Knowledge Graph | nodi `Process`; gap, contraddizioni e impatti toccano più processi (`catalog.py`) | archi fra processi e nodo macroprocesso |
| RAG | confini per cliente, progetto e processo (`memory/gateway/scope.py`) | lettura per macroprocesso: oggi un processo non legge le affermazioni degli altri, salvo fonti autorizzate |
| Simulatore | un BPMN per run, un solo flusso di arrivi; sottoprocessi incorporati srotolati, `callActivity` come attività unica | composizione, risorse comuni, KPI per sottoprocesso |
| Scenari | AS-IS e alternative legati a un `bpmn_model_id` | scenario che cambia un processo e misura l'intera catena |

Il dataset MecNova non è nel repository: questa analisi riguarda il codice, non quei dati.

## 2. La prova

Tre processi sintetici: richiesta e approvazione, ordine, ricevimento e pagamento. 100 richieste al giorno, 85% approvate.
I responsabili approvano sia le richieste sia i pagamenti. 2.000 casi (circa 20 giorni lavorativi), 10 semi, media ± IC 95%.

| Misura | Solo approvazione | Catena intera |
|---|---:|---:|
| Con 5 responsabili: dall'arrivo all'approvazione | 4,0 ± 0,4 h | **29,3 ± 5,3 h** |
| Con 5 responsabili: loro utilizzo | 86% | **99%** |
| Con 7 responsabili (+40%): dall'arrivo all'approvazione | 2,8 ± 0,2 h | 3,1 ± 0,2 h |
| Con 7 responsabili: attesa per scegliere il fornitore | non visibile | **da 0,8 a 1,5 h** |
| Con 7 responsabili: utilizzo dell'Ufficio acquisti | non visibile | **da 84% a 91%** |

Le ore sono di orologio, notti e weekend compresi. Con 5 responsabili la coda cresce per tutto il periodo: le 29 ore
dipendono dalla durata simulata, il verso del risultato no. È l'ipotesi del messaggio di Sohayb: la capacità aggiunta
all'approvazione funziona, e l'Ufficio acquisti diventa la risorsa più carica.

**Costo:** 25.000 casi sulla catena, 156.000 eventi, circa 15 secondi per run. Il motore non è il limite a questa scala.

**Difetti trovati**

1. **Attività con lo stesso nome.** Il log si ricollega al disegno per nome e vince la prima
   (`log_processor.activity_name_to_element_id`). Il secondo «Approva» perde i suoi KPI. Può succedere già oggi in un BPMN solo.
2. **Figlio con due esiti.** «Approvata / Respinta» non si srotola: `expandable_subprocess_ids` vuole una fine sola.
   Incorporare i figli non basta per processi reali.
3. **`calledElement` non valido.** Un nome con spazi, come «Processo incassi» nei nostri test, non supera l'XSD BPMN. Dal codice,
   il controllo prima del salvataggio (`omg_conformance.py`) rifiuterebbe il disegno dell'agente.

Per rifarla: `ops/prosimos/spike/process_composition/`.

## 3. Decisioni proposte

### D1. Tre concetti separati

| Concetto | Significato | Rappresentazione |
|---|---|---|
| **Contiene** | il P2P comprende Richieste, Ordini, Ricevimento | gerarchia; non è un flusso e non ha un BPMN |
| **Consegna** | l'esito di un processo avvia il successivo | collegamento da evento finale a evento iniziale |
| **Richiama** | un passo esegue un processo riusabile e ne aspetta la fine | `callActivity` |

Il P2P è soprattutto una catena di **consegne**: ordine e ricevimento sono separati da giorni e da eventi esterni.
`callActivity` resta per i processi davvero richiamati, come una verifica fornitore. I sottoprocessi incorporati restano
validi dentro un singolo disegno.

### D2. Modello dati

```mermaid
erDiagram
    CLIENT ||--o{ MACRO_PROCESS : possiede
    MACRO_PROCESS ||--o{ MACRO_PROCESS : "padre di"
    MACRO_PROCESS ||--o{ MACRO_MEMBER : ordina
    PROCESS ||--o{ MACRO_MEMBER : "sta in"
    PROCESS ||--o{ PROCESS_LINK : "consegna o richiama"
    CLIENT ||--o{ CLIENT_RESOURCE : possiede
    CLIENT_RESOURCE ||--o{ PROCESS_RESOURCE : "corrisponde a"
    PROCESS ||--o{ PROCESS_RESOURCE : usa
```

- **`macro_processes`**: cliente, padre facoltativo, nome, responsabile, posizione, codice di riferimento facoltativo.
  Ricorsivo nei dati; l'interfaccia mostra due livelli.
- **`macro_process_members`**: macroprocesso, processo, posizione. Un `parent_id` sul processo non basta: lo stesso processo
  può stare in più macroprocessi, come già oggi.
- **`process_links`**: tipo (consegna o richiamo), processo ed elemento di partenza e di arrivo, stato (`suggested`,
  `confirmed`, `rejected`), origine (nome, agente, event log, consulente), prova.
  Come è fatto in F2: `workspace_process_handoffs`, una riga per coppia ordinata di processi, vedi § 10.
- **`client_resources`** e **`process_resources`**: organico, costo e calendario una volta sola per cliente, e quale risorsa
  di ogni processo vi corrisponde.

Regole: tutto nello stesso tenant e cliente, con RLS come in `0047`; niente cicli nella gerarchia e nei richiami, controllati
in transazione; cicli ammessi fra le consegne (un ordine respinto torna indietro). Se un salvataggio toglie l'evento collegato,
il collegamento torna da verificare. La cancellazione di un processo toglie i suoi collegamenti.

Il pilota parte da un database vuoto: convertire le etichette attuali serve solo agli ambienti di sviluppo.

### D3. Il collegamento è la fonte, `calledElement` è derivato

I disegni iniziati da un canvas vuoto hanno tutti lo stesso id (`Process_Workspace`, `initialProcessDiagram.ts`) e quelli importati
portano il loro: l'id nell'XML non identifica un processo in modo affidabile.
La verità sta in `process_links`; all'esportazione `calledElement` si ricava dall'id del workspace, in forma valida per l'XSD.

### D4. Simulazione: comporre prima del motore

Un compositore produce **un BPMN e un Simulation IR temporanei**: prefisso agli id, consegne confermate trasformate in archi,
risorse unificate, nomi univoci per il motore. Normalizzazione, soundness, coda, repliche e confronto restano quelli di oggi.

- Il run salva versione del BPMN e revisione dello scenario di ogni membro, per poterlo rifare.
- I KPI locali e globali vengono dallo stesso log, divisi per prefisso.
- Solo collegamenti confermati. Se manca una consegna, il prodotto la chiede.
- Un processo simulato da solo con risorse condivise mostra un avviso: l'attesa può essere sottostimata.

**Limiti della prima versione, da dichiarare a schermo**

- Una richiesta segue un caso solo. Più richieste in un ordine, o un ordine con più consegne, non si rappresentano
  fedelmente. È il confine con VPT-07 e OC-01 (object-centric), già in piano.
- Un solo flusso di arrivi. Ingressi aggiuntivi a metà catena sono gestibili solo con arrivi esponenziali, uniti all'inizio
  con una decisione. Questo caso non è stato provato.
- Processi con calendari a disponibilità fissa e probabilistica non si uniscono nello stesso run.

### D5. AI e contesto

- **Discovery:** l'agente propone processi, confini e consegne con la citazione della fonte. Tutto nasce `suggested`; il
  consulente conferma prima che si generino i BPMN, uno per processo.
- **Contesto:** la chat di un processo legge i suoi dati e le interfacce dei vicini (cosa riceve, cosa consegna). La chat del
  macroprocesso legge l'unione dei membri. Le affermazioni dei fratelli non entrano da sole nella chat di processo.
- **Knowledge Graph:** archi `CONTAINS`, `HANDS_OFF_TO` e `CALLS` proiettati da Postgres. Neo4j non diventa una seconda fonte.

### D6. APQC come riferimento facoltativo

`framework_code` basta per ora. Le condizioni d'uso cambiano secondo l'edizione: alcune concedono una licenza gratuita con
attribuzione, una (Utilities 2020) vieta di chiedere compensi a terzi per il PCF. Prima di includere il catalogo nel prodotto
va verificata l'edizione scelta.
Fonti: [Consumer Products 7.2.1](https://www.apqc.org/system/files/K09366_Consumer%20Products_v721_011619.pdf),
[Utilities 7.2.1](https://www.apqc.org/system/files/resource-file/2020-04/Utilities%20Process_v721_040920.pdf).

## 4. Percorso del consulente

1. Apre **Procure-to-Pay** e vede i sottoprocessi in ordine, con responsabile, stato e consegne.
2. Le consegne da verificare mostrano la prova: conferma, corregge o rifiuta.
3. Entra in un sottoprocesso: il canvas è quello di oggi, con percorso di ritorno e accesso al precedente e al successivo.
4. Su «+40% di capacità» legge due risposte: effetto sul sottoprocesso ed effetto sull'intera catena, con la risorsa più carica.

Le forme del canvas non cambiano. Si riusano `ProjectProcessArchitecture` e `CompanyProcessLandscape`.

## 5. Ordine di realizzazione

| Fase | Contenuto | Priorità | Si chiude quando |
|---|---|---|---|
| F0 (fatto 2026-12-23) | nomi duplicati nel log; `calledElement` valido | P0, prima della beta | due attività omonime hanno KPI distinti; un disegno con processo richiamato si salva |
| F1 (fatto 2026-12-23) | macroprocessi e membri | P0 | processo in due macroprocessi, tre livelli, ciclo rifiutato e isolamento fra tenant provati su PostgreSQL |
| F2 | collegamenti salvati e confermabili | P0 (era P1) | conferma e rifiuto restano dopo il ricaricamento; togliere l'evento riporta il collegamento da verificare |
| F3 (fatto, § 11) | pagina del macroprocesso e drill-down | P0 | gate UX desktop e mobile; da macroprocesso a canvas e ritorno senza perdere il punto |
| F4 | discovery dei confini | P1 | confini e consegne confrontati con un P2P annotato a mano; soglia da fissare prima della misura |
| F5 | risorse condivise e simulazione integrata | P1 (era P2) | catena composta uguale al modello unico scritto a mano, entro l'IC; KPI locali che tornano col totale |
| F6 | scenario su tutta la catena | P2 | un cambio locale mostra effetto locale e globale con intervallo |
| F7 | ottimizzazione globale | dopo un cliente vero | da definire |

Incastro con il piano: F2 prepara **M5b** (frecce confermate dai dati), F6 estende **M7** (To-Be misurato). M5b richiede più log
della stessa azienda con un codice comune.

## 6. MecNova adesso

- Usare **Purchase Requisition & Approval** nella configurazione attuale. La beta non aspetta F1-F7.
- Prima del test chiedere se gli approvatori lavorano anche su altri processi. In quel caso inserire la **capacità
  disponibile per questo processo**, non l'organico intero.
- Le attività omonime ora hanno KPI separati; nomi diversi restano più chiari per chi legge.
- Tenere il P2P intero come benchmark di F4 e F5, e annotarne confini e consegne attese **prima** di far girare l'AI.

## 7. Decisioni di Sohayb (23 dicembre 2026: confermate tutte)

1. D1: consegne come collegamento principale, `callActivity` solo per i processi richiamati.
2. Nuovo ordine: collegamenti a P0, simulazione integrata a P1.
3. F0 subito; F1-F3 al posto di M6 (previsioni) nell'ordine della matrice. M6 viene dopo.

## 8. Lasciato da F0 alle fasi successive

- **F2**: il titolo del processo richiamato sta nella documentazione del passo e `calledElement` è un nome tecnico ricavato da
  quello. Con `process_links` la tabella diventa la verità e questa lettura si toglie.
- **F5**: il log del motore identifica ancora le attività per nome, reso unico da `ir/activity_names.py`. Il compositore può usare
  l'id dell'elemento come nome per il motore; non va aggiunto un secondo schema di suffissi.

## 9. Richiesta di Sohayb del 24 dicembre 2026: dividere, chiedere, aprire

DeliR riconosce quando un lavoro è più processi, lo propone al consulente e apre ogni processo in una scheda sua. F4 (confini)
sale quindi accanto a F1-F3. Quale simbolo BPMN usare dipende dalla scelta:

| Scelta del consulente | Simbolo | Perché |
|---|---|---|
| Processi separati | **Call Activity** (`callActivity`) nella mappa del macroprocesso | richiama un processo che esiste da solo: ha disegno, chat e simulazione propri |
| Un processo solo | **Sub-Process** chiuso (`subProcess`), come le fasi di oggi | è un pezzo dello stesso processo, si apre nello stesso disegno |
| Solo evidenziare | **Group** (`group`) | cornice visiva: non contiene passaggi e non si apre, quindi non divide nulla |

Precisa D1: la mappa del macroprocesso mostra Call Activity; le consegne fra processi restano i collegamenti salvati.
Riscontro sugli schemi ufficiali OMG già nel repository (`backend/bpmn/xsd/Semantic.xsd`): `tSubProcess` contiene `flowElement`,
`tCallActivity` ha solo il riferimento `calledElement`, `tGroup` è un `tArtifact` senza contenuto. Il testo della specifica 2.0.2 non
è stato letto: il sito OMG rifiuta l'accesso automatico.

**Confini.** `backend/agents/process_split.py` unisce le fasi vicine guidate dalla stessa unità interna; dove l'unità cambia
propone un confine. Non chiama il modello. Sulle dieci interviste sintetiche: nove fasi, sei processi. Non è una misura di
F4: manca un riferimento scritto a mano prima della prova.

**Framework (APQC e altri).** Risolve D6 per un'edizione: il PCF Consumer Products 7.2.1 (gennaio 2019) concede copia, modifica e
pubblicazione con attribuzione, letta nel PDF ufficiale. I suoi 1.995 elementi stanno in `backend/frameworks/` e li consultano le chat di
consulente e progetto (`look_up_standard_processes`). **Al consulente DeliR non nomina mai il
catalogo** (Sohayb, 24 dicembre 2026): il testo letto dal modello non ne contiene il nome. L'attribuzione sta nel file; per il prodotto
va scelto dove mostrarla. L'edizione intersettoriale non è inclusa: la sua
pagina non è leggibile in automatico.

**Fatto il 24 dicembre 2026: proposta, scelta e apertura.**

- `PUT /v1/workspace/processes/{id}/split` applica la scelta in una transazione. Il processo di partenza resta com'è («Processo
  completo»); accanto ne nasce uno per parte, con piano, fonti e disegno propri, in ordine in un macroprocesso con il suo nome.
- `backend/bpmn/parts.py` taglia il piano. Dove il lavoro passa a un altro processo c'è una fine «Prosegue in «X»», dove
  arriva un inizio o un ingresso «Arriva da «X»». Nessun passaggio si perde o si ripete. Nessuna chiamata al modello.
- Le fonti dei processi nati sono **estratti** (`workspace_sources.extract_of`): le frasi che reggono quella parte. Non compaiono
  nell'elenco delle fonti del progetto e si eliminano con l'originale.
- Ripetere la scelta non crea niente. Cambiarla riusa i processi con gli stessi passaggi e archivia gli altri.
- Il livello di dettaglio sta nel piano (`ProcessStructure.detail`): `phases` mostra le fasi, `steps` tutti i passaggi.
- La mappa usa Call Activity e mostra l'ordine del lavoro; i ritorni li dice ogni processo con le sue fini.

**Non fatto.** Una modifica al processo completo non passa da sola ai processi separati: la schermata lo segnala.

## 10. F2: collegamenti salvati e confermabili (24 dicembre 2026)

- **Che cosa si salva.** `workspace_process_handoffs`: processo di partenza, processo di arrivo, stato (`suggested`, `confirmed`,
  `rejected`), origine (`split`, `name`, `consultant`), se il lavoro torna indietro, gli eventi su cui poggia. Una freccia suggerita dai
  nomi o vista negli event log si ricalcola ogni volta e ha una riga solo quando il consulente decide.
- **Suddivisione.** I collegamenti nascono insieme ai processi, prima dei disegni. Ripetere o cambiare la scelta aggiorna i suggeriti e
  lascia le decisioni.
- **Evento tolto.** Una conferma vale finché almeno uno dei suoi eventi è nei disegni. Si controlla leggendo i disegni, non salvandoli: vale
  per ogni strada che li cambia, e rimettere l'evento riporta la conferma. Un rifiuto non dipende dai disegni.
- **Consulente e dati.** I dati che mostrano il collegamento prevalgono sull'etichetta del consulente. Una conferma toglie «non sono collegati».
  Un collegamento rifiutato non si disegna e non porta l'effetto di una proposta agli altri processi.
- **Interfaccia.** `GET`, `PUT` e `DELETE /v1/workspace/clients/{id}/process-handoffs`; Conferma, Annulla conferma, Rifiuta e Ripristina
  nell'elenco sotto le mappe.

**Non fatto.** Il collegamento unisce due processi, non due elementi. Non c'è il tipo «richiamo»: `calledElement` si ricava ancora come in F0.

**Completato lo stesso giorno.** «Aggiungi collegamento» nell'elenco sotto le mappe, per ciò che nessuno ha suggerito; se il lavoro arriva già
dall'uno all'altro, il collegamento opposto si salva come ritorno. La migrazione `0059_split_handoffs` dà i collegamenti alle suddivisioni
già fatte, leggendoli dalle fini «Prosegue in…» dei loro piani. Le migrazioni le applica il servizio `migrate` a ogni rilascio, prima dell'app.

## 11. F3: pagina del macroprocesso (24 dicembre 2026)

- **Pagina.** `/clients/:clientId/macro-processes/:macroId`: mappa dei suoi processi con i collegamenti, elenco nell'ordine in cui si
  lavora (responsabile, stato, da chi riceve, a chi consegna, a chi rimanda), macroprocessi contenuti, collegamenti da confermare.
  I processi dei macroprocessi contenuti stanno in fondo; un processo diviso lo rappresentano le sue parti.
- **Dal disegno.** L'indirizzo porta `?macro=`: sopra il disegno ci sono il macroprocesso e gli altri suoi processi. Se il processo non sta più
  in quel macroprocesso, l'indirizzo vale come prima, con le schede della suddivisione.
- **Ritorno.** Scorrimento, ingrandimento e ultimo processo aperto si tengono in memoria, non nel server: sono di chi guarda, in quella scheda.
- **Riquadri.** Le posizioni stanno nella vista `inside`, separate per macroprocesso. Nessuna migrazione.
- **Si arriva** dalla pagina del cliente, dalla mappa «Macroprocessi» del progetto e dalla «Mappa dei processi» di una suddivisione.

**Non fatto.** Ricaricando la pagina il punto si perde. Passando da Simulazione o Consegna, il ritorno di quelle pagine porta al processo senza
il macroprocesso; il tasto Indietro del browser lo ritrova.
