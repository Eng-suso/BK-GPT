# KD-M3: le baseline congelate

Quattro versioni di DeliR e ProMoAI, il metodo pubblicato, sugli stessi testi e con lo stesso modello linguistico. Solo gruppi A e B; C resta chiuso.
Regole e definizioni: [protocollo](./M1-PROTOCOLLO.md). Da qui in poi una modifica vale se supera questi numeri.

## In breve

1. **ProMoAI ricostruisce meglio di DeliR**: 0,75 contro 0,56 sulle attività, 0,43 contro 0,26 sull'ordine. La differenza è provata.
2. **Il miner rende il disegno solido, non più fedele.** Con B2 sono solidi tutti i 42 disegni di PMo; con B0 lo sono 22 su 42. Su attività, ordine e
   decisioni B2 non supera B1, che non usa nessun miner.
3. **Il miner PDC (B3) non aggiunge niente su questi testi.** È fatto per migliaia di casi; qui i racconti sono pochi.
4. **La perdita sta nella lettura.** Il piano ha 307 passi dove i riferimenti ne hanno 512. Un motore migliore non recupera un'attività che il piano non ha.

## PMo, 42 processi (A e B)

Micro F1; fra parentesi precision e recall. B0 è il prodotto di partenza, commit `c09c3e83`.

| | B0 prodotto | B1 senza miner | B2 miner di `main` | B3 miner PDC | S1 ProMoAI |
| --- | --- | --- | --- | --- | --- |
| Disegnati | 35 | 42 | 42 | 42 | 42 |
| Attività | 0,56 (0,83 / 0,43) | 0,61 (0,82 / 0,49) | 0,61 (0,82 / 0,49) | 0,61 (0,82 / 0,49) | **0,75** (0,74 / 0,77) |
| Ordine dei passi | 0,26 | 0,26 | 0,25 | 0,25 | **0,43** |
| Decisioni | 0,29 | 0,26 | 0,26 | 0,24 | **0,50** |
| Gateway, ruolo | 0,20 | 0,28 | 0,29 | 0,29 | **0,50** |
| Cicli | 0,35 | 0,34 | 0,31 | 0,30 | **0,51** |
| Partecipanti | **0,33** | 0,33 | 0,33 | 0,33 | 0 |
| Corsie | **0,42** | 0,43 | 0,43 | 0,42 | 0 |
| Comportamento proiettato (media armonica) | 0,23 | 0,30 | 0,30 | 0,30 | **0,40** |
| Disegni solidi / non solidi / senza verdetto / mancanti | 22 / 9 / 4 / 7 | 25 / 16 / 1 / 0 | **42** / 0 / 0 / 0 | **42** / 0 / 0 / 0 | 40 / 0 / 2 / 0 |

**Differenze provate** (a coppie, intervallo al 95% sulle famiglie, [`confronto.json`](./results/confronto.json)): ProMoAI supera B1, B2 e B3 su attività
(circa +0,16), ordine (+0,22), decisioni, gateway e cicli. DeliR supera ProMoAI sui partecipanti (+0,29). Sul comportamento proiettato il distacco fra ProMoAI e
B1-B3 **non** è provato. Le corsie poggiano su troppo pochi processi per dire qualcosa.

**Per split.** Il distacco c'è in tutti e due: attività 0,80 contro 0,63 su A e 0,66 contro 0,58 su B (S1 contro B2).

## Le persone, sugli stessi 18 processi

| | Attività | Ordine | Decisioni | Cicli |
| --- | --- | --- | --- | --- |
| Persone | 0,56 | 0,15 | 0,21 | 0,32 |
| ProMoAI | 0,58 | 0,21 | 0,34 | 0,41 |
| DeliR, B2 | 0,52 | 0,19 | 0,21 | 0,34 |

Contro un riferimento solo, due persone sullo stesso testo concordano poco. DeliR sta vicino alle persone. Su questi 18 anche ProMoAI
scende (0,58 contro 0,75 su tutti): sugli altri 24 il distacco è più largo.

## PET, 37 documenti

| | B0 | B1 | B2 | B3 |
| --- | --- | --- | --- | --- |
| Disegnati | 33 | 37 | 37 | 37 |
| Attività | 0,66 | 0,71 | 0,71 | 0,71 |
| Ordine dei passi | 0,29 | 0,29 | 0,26 | 0,25 |
| Attori | 0,69 | 0,69 | 0,69 | 0,69 |
| Tipi di oggetto | 0,59 | 0,59 | 0,59 | 0,59 |
| Relazioni con gli oggetti | 0,23 | 0,27 | 0,27 | 0,27 |
| Regole | 0,42 | 0,42 | 0,42 | 0,42 |

ProMoAI non è stato eseguito su PET. I numeri pubblicati su PET chiedono le parole esatte del testo e non si confrontano con questi.

## Casi golden e frasi ambigue

- **Golden** (2 casi, in italiano): recall delle attività 0,86 e 0,93, precision 0,48 e 0,45. Due casi sono pochi: servono a guardare, non a concludere.
- **Frasi ambigue** (39 processi su 53): F1 0,15, recall 0,31. Due frasi ambigue su tre passano senza una domanda. La misura guarda solo il piano, quindi è
  uguale per ogni motore.

## Dove si perdono le attività

Conto sui piani di PMo ([`diagnosi.json`](./results/diagnosi.json)): dove stanno le parole di ogni attività che il piano non ha.

| | A | B |
| --- | --- | --- |
| Attività del riferimento | 350 | 162 |
| Riconosciute | 177 | 75 |
| **Unite: le cita solo un passo già abbinato a un'altra attività** | **91** | **32** |
| Citate da un passo che il confronto non ha abbinato | 35 | 15 |
| In una decisione o in un evento | 22 | 6 |
| Nel testo e non nel piano | 3 | 7 |
| Il riferimento usa altre parole | 22 | 27 |

Delle 260 attività mancanti, 173 DeliR le ha lette: un passo ne cita le parole. **123 sono unite di sicuro a un'altra**; per 50 può esserci un passo proprio con
un nome troppo diverso. Il conto è automatico, basta metà delle parole: è una stima.

## Costi e tempi

| | PMo | PET | Ambigue | Golden |
| --- | --- | --- | --- | --- |
| Processi | 42 | 37 | 39 | 2 |
| Tempo per processo, P50 / P95 / P99 (s) | 241 / 591 / 1178 | 286 / 1065 / 1427 | 347 / 1089 / 1110 | 600 / 613 / 613 |
| Chiamate al modello | 313 | 274 | 280 | 62 |
| Token letti / scritti (milioni) | 2,4 / 3,5 | 2,0 / 2,7 | 2,3 / 4,0 | 0,7 / 1,4 |

ProMoAI: 37 s di mediana per processo, 72 al massimo. I tempi sono al netto dell'attesa imposta dal fornitore. Il prezzo in valuta non è registrato: il catalogo
di DeliR non ha il prezzo di questo modello, e la sua stima di ripiego è pessimista apposta.

## Errori

- **12 processi su 120 con un piano e senza disegno** (7 PMo, 4 PET, 1 ambiguo). È il collegamento fra due pool, corretto nel prodotto con la PR #316: gli 11
  di PMo e PET falliscono tutti con quel messaggio sul prodotto di partenza, e con quello di oggi si disegnano tutti e 12. Qui restano contati come zero.
- **14 processi ambigui mai eseguiti**: il credito del fornitore è finito. Sono gli ultimi dell'elenco, non scelti dal risultato, e le tabelle li dichiarano in
  `missing`. Con un altro modello non sarebbero stati la stessa corsa.

## Configurazione

- Prodotto `c09c3e83`, valutatore di questo branch, B2 dal miner `05fc9fd2`, B3 dal miner `10529f20`. Nessun seme nel prodotto; i campioni del comportamento e del
  bootstrap hanno seme fisso. Una sola corsa per processo: la varianza del modello non è misurata.
- Modello di DeliR e ProMoAI: `deepseek-ai/DeepSeek-V4.1-Flash-1214`, tempi massimi 600 e 900 s. Non è quello di produzione.
- **Traduzione delle etichette**: `gpt-5.4-mini`, tutte e 118, scelto quando è finito il credito. Le 12 già fatte con DeepSeek sono state rifatte: il
  traduttore è uno solo. Prima si erano visti solo numeri provvisori su 6 di quei processi, non usati per scegliere. Vede le etichette, non il testo né il riferimento.

## Ipotesi scartate

| Ipotesi | Perché |
| --- | --- |
| Un miner più forte rende il processo più fedele | B2 e B3 non superano B1 su attività, ordine e decisioni |
| Sono i passi persi nel disegno a costare | da 17 a 3 passi persi fra B0 e B2, e il distacco resta |
| Altri modelli linguistici per la corsa | Gemma, GLM e Qwen provati su un processo solo: piano non conforme, tempo scaduto o servizio non compatibile |
| Altri fornitori | OpenAI era al limite di spesa quando è partita la corsa; Mistral chiedeva una ricarica |

## Limiti

- DeliR scrive in italiano e si misura dopo una traduzione; ProMoAI scrive in inglese, con le parole del testo. Una parte del distacco può venire da qui. La
  precision di DeliR sulle attività è però più alta, quindi l'abbinamento funziona.
- Un abbinamento su cinque può essere sbagliato, e la taratura va ricontrollata da una persona.
- I testi sono pubblici: il modello può averli già visti.

## Come si rifà

Gli esiti stanno in `tests/fixtures/kdb/`, i BPMN accanto alle tabelle in [`results/baselines/`](./results/baselines/). `test_kdb_frozen.py` rimisura ogni BPMN e
pretende la stessa tabella. Per ridisegnare B0-B3 serve il prodotto di `c09c3e83` con il valutatore di questo branch.

```bash
uv run python -m scripts.benchmark_kdb baselines --engine oggi   # il prodotto di questo checkout
uv run python -m scripts.benchmark_kdb compare
uv run python -m scripts.benchmark_kdb diagnose
```

La tabella `KD-M4` è il prodotto di `main` al 26 dicembre, congelata: `compare` confronta tutto con B0, ProMoAI e KD-M4. Chi chiude una milestone congela la
tabella `oggi` col nome della milestone (`MILESTONES` in `baselines.py`).

Testi e modelli di riferimento: PMo e dataset sulle ambiguità CC BY 4.0, PET MIT (fonti nel [protocollo](./M1-PROTOCOLLO.md)).
