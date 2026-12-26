# Stato dell'arte da superare

25 dicembre 2026. Raccoglie i risultati pubblicati per i tre problemi che DeliR mette insieme:
estrarre un processo da un testo, trasformare un testo in BPMN, ricostruire un processo da regole.
I numeri sono il minimo da superare, con una condizione: **stesso dataset, stesse istanze, stesso
protocollo**. Dove la condizione manca, il numero è contesto.

## 1. I bersagli

| Problema | Dataset | Misura | Migliore pubblicato | Fonte | Si può confrontare? |
| --- | --- | --- | --- | --- | --- |
| Menzioni | PET, 45 testi | F1 esatto | 0,74 (CRF con addestramento; GPT-4o e GPT-4 con 3 esempi) | [2203.04860](https://arxiv.org/abs/2203.04860), [2407.18540](https://arxiv.org/abs/2407.18540) | solo se DeliR restituisce le parole esatte: oggi no |
| Relazioni, menzioni date | PET | F1 esatto | 0,91 (Claude 3 Opus, 3 esempi) | [2407.18540](https://arxiv.org/abs/2407.18540) | come sopra |
| Testo → BPMN | PMo, 55 coppie | similarità PME | 0,54 (testo BPMN, LLaMA 3.3 70B) | [2507.11356](https://arxiv.org/abs/2507.11356) | sì, serve il loro modello di embedding (host bloccato) |
| Testo → BPMN | 105 coppie | BEF4LLM semantica | circa 0,56; persone 0,52 | [2601.21787](https://arxiv.org/abs/2601.21787) | misura sì, dati non raggiungibili |
| Testo → comportamento | Kourani, 20 processi | media armonica di fitness e precision | 0,93 (Claude 3.5 Sonnet); verità 0,98 | [2412.00023](https://arxiv.org/abs/2412.00023) | **sì**: log, reti e punteggi pubblicati |
| Testo → comportamento | Kourani | F1 dell'insieme di tracce | ≤ 0,40 per tutti i metodi provati | [2612.09756](https://arxiv.org/abs/2612.09756) | in KD-M5: è il metodo più vicino al nostro |
| Vincoli dal testo | DECON, ATDP | F1 | 0,82 e 0,64 | [2407.18540](https://arxiv.org/abs/2407.18540) | in KD-M5 |
| Discovery guidata da regole | log con regole | fitness, precision | dipende dal log | [2408.17326](https://arxiv.org/abs/2408.17326), [2408.17316](https://arxiv.org/abs/2408.17316), [2510.07161](https://arxiv.org/abs/2510.07161) | in KD-M5: partono da un log, noi no |
| Richiesta → workflow | Flow-Bench | match esatto | 0,83 | [2505.11646](https://arxiv.org/abs/2505.11646) | dominio diverso, KD-M9 |

Due avvertenze sui bersagli.

- **Kourani dà il nome esatto delle attività al modello**: i loro prompt li includono, perché il log di verità li usa.
  Misura la struttura, non il riconoscimento. DeliR legge solo il testo, quindi sullo stesso protocollo parte svantaggiato
  e il confronto va dichiarato.
- **Le persone non arrivano a 1.** Per BEF4LLM gli esperti umani stanno a 0,52 sulla semantica. Con i modelli di Mangler
  misuriamo lo stesso limite con le nostre metriche: è il riferimento onesto per dire «buono».

**Il metodo più vicino all'estensione del miner** è IMr (Norouzifar, van der Aalst e altri: 2408.17326, 2408.17316, 2510.07161). Un modello linguistico trasforma il testo in regole, e le
regole guidano le divisioni del miner. Parte sempre da un log: le regole completano i dati. Noi non abbiamo il log, quindi le relazioni raccontate devono riempire il
grafo e non solo correggerlo. Letti finora i riassunti; l'articolo 10.1016/j.datak.2025.102508 non è ancora stato trovato né letto. Si leggono per intero all'inizio di KD-M5.

## 2. Cosa è stato rifatto qui

| Baseline pubblicata | Pubblicato | Rifatto | Come |
| --- | --- | --- | --- |
| PET menzioni, Claude 3 Opus, 3 esempi | 0,73 | 0,727 | risposte grezze degli autori, ricontate da noi |
| PET relazioni, Claude 3 Opus, 3 esempi | 0,91 | 0,914 | come sopra |
| Kourani, modelli di verità | 0,984 | 0,984 | reti pubblicate rimisurate con PM4Py, 20 su 20 entro 0,005 |
| Kourani, Claude 3.5 Sonnet | 0,931 | 0,927 | reti pubblicate rimisurate con PM4Py, 11 su 20 entro 0,005 |
| Kourani, o1-preview | 0,918 | 0,918 | reti pubblicate rimisurate con PM4Py, 5 su 20 entro 0,005 |
| Kourani, GPT-4o | 0,755 | 0,717 | reti pubblicate rimisurate con PM4Py, 6 su 20 entro 0,005 |

La misura è la loro: sui modelli di verità tornano tutti e 20 i valori. Sulle reti generate dagli LLM le medie stanno a 0,04 o
meno per i sei migliori, ma i singoli processi spesso no: le reti nel loro repo non sono sempre quelle della tabella. Per questo i
confronti di DeliR useranno i numeri **rimisurati** qui. Sette reti su 338 superano il limite di tempo o memoria e non sono contate.
Tutte le righe: [`results/published/`](./results/published/).

## 3. Dove si gioca la partita

Nessuno dei lavori letti unisce più voci sullo stesso processo, tiene le prove di ogni elemento, dichiara le contraddizioni
o dice cosa manca. Lì non c'è un numero da superare: c'è da costruire una misura che altri possano rifare.
Sul comportamento, invece, il bersaglio esiste ed è alto.
