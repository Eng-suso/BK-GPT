# Knowledge Discovery: stato delle milestone

Ricostruire l'AS-IS da interviste, documenti e procedure, con un motore che verifica la struttura invece di affidarla al
modello linguistico. Roadmap di Sohayb del 2026-12-25, da KD-M0 a KD-M10.

| Milestone | Contenuto | Stato |
| --- | --- | --- |
| KD-M0 | repository, miner, pipeline, componenti riusabili | fatto: [M0-ARCHITETTURA.md](./M0-ARCHITETTURA.md) |
| KD-M1 | dataset, provenienza, divisioni A/B/C, protocollo | fatto: [M1-PROTOCOLLO.md](./M1-PROTOCOLLO.md), [SOTA.md](./SOTA.md) |
| KD-M2 | benchmark KDB: metriche, comportamento, test dell'evaluator | fatto: [M2-KDB.md](./M2-KDB.md) |
| KD-M3 | baseline congelate del prodotto e dello stato dell'arte | fatto: [M3-BASELINE.md](./M3-BASELINE.md) |
| KD-M4 | evidenze comportamentali in `ProcessUnderstanding` | fatto, riletto con i numeri di KD-M3: [M4-EVIDENZE.md](./M4-EVIDENZE.md) |
| KD-M5 | miner sui vincoli dichiarati | da fare |
| KD-M6 | riconciliazione e conflitti | da fare |
| KD-M7 | qualità strutturale del BPMN | da fare |
| KD-M8 | generalizzazione su processi mai visti | da fare |
| KD-M9 | integrazione e regressioni | da fare |
| KD-M10 | prova con il consulente | da fare |

## Regole aggiunte da Sohayb durante il lavoro (2026-12-25)

- **Il termine di paragone è lo stato dell'arte**, non solo la versione precedente di DeliR: stessi dataset, stesse divisioni e
  stesse metriche dei lavori pubblicati, baseline riprodotte dove si può. Sta dentro M1, M2 e M3: nessuna roadmap parallela.
- **Ogni milestone si chiude con prove unitarie, di integrazione, di sicurezza ed end-to-end.**
- **PR aperta subito**, commit piccoli, merge su `main` a intervalli con CI verde. Sostituisce il divieto di PR e merge del testo iniziale.

## Regole che restano

Il motore non si ottimizza prima che esista una misura affidabile. Le metriche non cambiano dopo aver visto i risultati. Il
set C resta chiuso fino al congelamento dell'algoritmo. Le edizioni 2023 e 2024 del Process Discovery Contest non si aprono. Il
ramo dell'agente PDC si legge e non si tocca.

## Difetti del prodotto trovati misurando

| Trovato in | Difetto | Dove si corregge |
| --- | --- | --- |
| KD-M3 | Un piano con più pool e un collegamento di sequenza fra due pool faceva cadere il disegno. Successo a 24 piani su 53 nella prima corsa: il consulente vedeva «La compilazione del BPMN dal piano non è riuscita» | Corretto (`backend/bpmn/topology.py`): i pool attraversati dal lavoro diventano corsie di un processo solo. I 24 piani ora si disegnano, validi OMG e con tutti i passi. Le baseline restano congelate col difetto dentro |
| KD-M3 | Con il pool principale non primo nell'elenco, un messaggio fra due pool era scartato come «dello stesso pool» | Corretto insieme al precedente |
| KD-M3 | Un passo che il piano dichiara compensazione di un altro perde i flussi che lo raccontano (2 piani su 24: il rimborso dopo la disdetta) | Corretto (`backend/bpmn/graph_mode.py`): resta sul percorso se un flusso ci entra e ne esce |
| KD-M4 | Un piano con un solo passo che nessun flusso raggiunge passa dal compilatore che ricuce, e quello può lasciarne fuori altri che i flussi li hanno (`pmo:34`: 3 passi su 8). Un avviso c'è solo per i collegamenti, non per i passi persi | KD-M7 |
| KD-M3 | Le azioni consecutive dello stesso ruolo diventano una sola attività e il loro dettaglio finisce in una descrizione libera: fra 123 e 173 delle 260 attività mancanti su PMo | KD-M5, dopo la scelta di Sohayb |
| KD-M3 | Due frasi ambigue su tre passano senza una domanda al consulente (39 testi) | KD-M6 |
