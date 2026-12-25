# Prova: il discovery miner sulle interviste (2026-12-25)

Esperimento, non prodotto: nessun file di `backend/` cambia. Domanda di Sohayb: le interviste ricongiunte possono
passare dallo stesso miner degli event log?

`python experiments/miner_interviste/prova.py --out DIR` (servono le DSN; nessuna chiamata al modello). Per il miner
del concorso si lancia lo stesso file con `PYTHONPATH` su un worktree di `claude/amazing-cerf-r1fvwc`.

Dati: 8 piani estratti da modelli veri (`tests/fixtures/extracted_plans`) su 2 processi, 174 passi. Riferimenti non
ancora validati da un consulente.

| Media su 8 piani | Oggi | Uniti, senza miner | Miner (`main`) | Miner (concorso) |
| --- | --- | --- | --- | --- |
| Passi persi | 53 | 9 | 9 | 9 |
| XOR 1→1 | 9 | 0 | 2 | 3 |
| Gateway in tutto | 54 | 148 | 218 | 244 |
| Attività trovate | 0,67 | 0,79 | 0,79 | 0,79 |
| Attività giuste fra le disegnate | 0,56 | 0,52 | 0,49 | 0,49 |
| Decisioni trovate | 0,42 | 0,63 | 0,63 | 0,63 |
| Eccezioni trovate | 0,33 | 0,63 | 0,63 | 0,63 |
| Ordine trovato | 0,34 | 0,24 | 0,32 | 0,33 |
| Ordine giusto fra i legami disegnati | 0,35 | 0,36 | 0,34 | 0,33 |

- Sui 2 piani ideali il miner ritrova attività, decisioni ed eccezioni (1,00) e l'ordine (0,97), con legami in più (0,89).
- «Uniti» è il controllo: gli stessi legami dati al miner, disegnati senza miner. Il guadagno viene dalla ricongiunzione.
- «miner+» unisce i racconti di persone diverse con la mappa di riferimento: l'ordine non migliora (0,27).
- «Ordine trovato» conta solo le coppie di attività trovate: chi trova più attività è misurato su più coppie.
- Limite: ogni caso raccontato pesa 1. Un piano non dice quante volte succede una strada, ed è ciò su cui il miner decide.
