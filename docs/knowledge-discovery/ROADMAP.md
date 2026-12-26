# Knowledge Discovery: stato delle milestone

Ricostruire l'AS-IS da interviste, documenti e procedure, con un motore che verifica la struttura invece di affidarla al
modello linguistico. Roadmap di Sohayb del 2026-12-25, da KD-M0 a KD-M10.

| Milestone | Contenuto | Stato |
| --- | --- | --- |
| KD-M0 | repository, miner, pipeline, componenti riusabili | fatto: [M0-ARCHITETTURA.md](./M0-ARCHITETTURA.md) |
| KD-M1 | dataset, provenienza, divisioni A/B/C, protocollo | fatto: [M1-PROTOCOLLO.md](./M1-PROTOCOLLO.md), [SOTA.md](./SOTA.md) |
| KD-M2 | benchmark KDB: metriche, comportamento, test dell'evaluator | fatto: [M2-KDB.md](./M2-KDB.md) |
| KD-M3 | baseline congelate del prodotto e dello stato dell'arte | fatto: [M3-BASELINE.md](./M3-BASELINE.md) |
| KD-M4 | evidenze comportamentali in `ProcessUnderstanding` | si rinforza (giri, singole azioni): [M4-EVIDENZE.md](./M4-EVIDENZE.md) |
| KD-M5 | miner sui vincoli dichiarati | da fare |
| KD-M6 | riconciliazione e conflitti | da fare |
| KD-M7 | qualità strutturale del BPMN | da fare |
| KD-M8 | generalizzazione su processi mai visti | da fare |
| KD-M9 | integrazione e regressioni | da fare |
| KD-M10 | prova con il consulente | da fare |

## Un solo miner, esteso (Sohayb, 2026-12-26)

Da KD-M4 in poi non si costruisce un secondo miner: si estende quello dei log. Una modifica che ne copia un pezzo non passa la revisione.

| Pezzo | Dai log | Dai racconti |
| --- | --- | --- |
| Relazioni fra attività | contate sui casi (`Follows.of`) | dalle prove di KD-M4 (`backend/behaviour`), con chi le sostiene: **da costruire in KD-M5** |
| Scelta, sequenza | `discovery.alternatives`, `in_order` | gli stessi: leggono solo il grafo |
| Parallelo, ciclo | frequenze (`_evidence_of_order`) | relazioni dichiarate; se mancano, una domanda e non un'ipotesi muta |
| Struttura e disegno | `Block`, `tidy`, `drawing.plan_of` | gli stessi |
| Quote, casi tenuti da parte, abitudini | sì | no: un racconto non ha frequenze |

**L'innesto è provato in piccolo** (31 processi di sviluppo, 211 passi, 2026-12-26). Riempiendo `Follows` con le prove di KD-M4 invece che con i casi, e usando
`alternatives` e `in_order` senza cambiarli, 197 passi su 211 trovano posto in sequenze e rami. Dice che la struttura si trova, non che sia quella giusta: quello
lo misura KD-M5. Che cosa manca:

1. **Dividere il grafo e non i casi.** `split_choice`, `split_order` e `split_together` lavorano sulle tracce: serve la stessa divisione sulle relazioni.
2. **Scelta o parallelo.** Nel solo ordine sono uguali: due rami scollegati. `alternatives` li chiamerebbe tutti scelte. Su 29 diramazioni le prove dicono
   «scelta» in 10 e «insieme» in 4; per 15 oggi non dicono niente. Lì serve la prova o una domanda al consulente.
3. **Pezzi che non si dividono**: 2, con 14 passi. Per i log c'è `_path`; per i racconti è da decidere.

Dare i racconti al miner come casi di log non basta: sull'ordine è alla pari su A e perde su B, 174 contro 270 (`M4-EVIDENZE.md`).
Il ramo PDC lavora sulla colonna di mezzo; qui si aggiunge quella di destra. Un cambio a `discovery.py` si misura **anche** sui log, che devono dare lo stesso disegno.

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
| KD-M3 | Le azioni consecutive dello stesso ruolo diventano una sola attività e il loro dettaglio finisce in una descrizione libera: fra 123 e 173 delle 260 attività mancanti su PMo | KD-M4, terza passata: scritta, in misura |
| KD-M3 | Due frasi ambigue su tre passano senza una domanda al consulente (39 testi) | KD-M6 |
