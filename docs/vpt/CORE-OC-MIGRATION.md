# Object-Centric: migrazione

Regola: a ogni PR DeliR funziona e le risposte congelate restano uguali (`scripts/case_baseline.py check`). Una risposta che cambia apposta si
ricongela nella stessa PR, scrivendo nel `LOG.md` che cosa cambia e perché.

## Passi

| Passo | Che cosa | Prova che non rompe | Si torna indietro |
| --- | --- | --- | --- |
| 1 (M1) | un solo punto per leggere la cella di un evento | baseline identica | revert della PR |
| 2 (M1) | log a oggetti e `project()`; CSV e XES passano da lì, con un tipo di oggetto | baseline identica su tre log | revert: nessun dato cambiato |
| 3 (M1) | tabella dei tipi di oggetto con i conteggi, con RLS (`0061`) | migrazione avanti e indietro, prova di isolamento | downgrade: tabella nuova, si ricalcola dal file |
| 4 (M2) | OCEL 2.0 in entrata e in uscita, dal pulsante di caricamento | conteggi di `ocel-reference.json` | il formato si rifiuta come oggi |
| 5 (M2) | ciclo di vita completo | log senza ciclo di vita: identici. Con: differenza misurata e spiegata | scelta nel mapping |
| 6 (M2) | eliminato lo script che appiattiva due OCEL a mano | `any-process` rifatto con le proiezioni | — |
| 7 (M3) | fatto senza una tabella nuova: i legami confermati stanno nelle scelte salvate con il log, sotto la sua RLS; le prove si ricalcolano dai file | 1.941 su 1.941 e 2.000 su 2.000 di CORE-M4/M5 | — |
| 8 (M5–M7) | «dal punto di vista di» nelle schermate; il valore di partenza è quello di oggi | e2e di oggi senza modifiche | il selettore non compare con un solo tipo |

I log già caricati non si migrano: la lettura nuova del loro file dà un tipo di oggetto e le stesse risposte.

I passi da 1 a 6 sono fatti (1-3 il 2026-12-24, 4-6 il 2026-12-25). La tabella dei legami confermati era nel passo 3: è passata a M3, perché in M1 niente la riempie.

## Ordine e dipendenze

```
M1 ─► M2 ─► M3 ─► M5 ─► M6 ─► M7 ─► M8
 └──► M4 ──┘             └──► M9    └─► M10, M11 ─► M12
```

M4 può partire dopo M1, ma la prova con un consulente vero è di Sohayb (come CORE-M8).

## Lavori di altri che toccano questi file

Le PR #305, #306 e #307 sono entrate in `main` il 2026-12-24. La migrazione `0061` di OC-M1 viene dopo la `0060` della #305; OC-M11 parte da lì.

La PR #302 (disegno dai dati) è entrata durante l'audit: la baseline è congelata dopo. Una PR che cambia il disegno ricongela `drawing` e `groups`.

## Che cosa si elimina

Un percorso si elimina nella PR che lo sostituisce, non dopo. Oggi: le parole di dominio in `documents.py` (M3).
