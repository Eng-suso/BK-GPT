# Object-Centric: migrazione

Regola: a ogni PR DeliR funziona e le risposte congelate restano uguali (`scripts/case_baseline.py check`). Una risposta che cambia apposta si
ricongela nella stessa PR, scrivendo nel `LOG.md` che cosa cambia e perché.

## Passi

| Passo | Che cosa | Prova che non rompe | Si torna indietro |
| --- | --- | --- | --- |
| 1 (M1) | un solo punto per leggere la cella di un evento | baseline identica | revert della PR |
| 2 (M1) | log a oggetti e `project()`; CSV e XES passano da lì, con un tipo di oggetto | baseline identica su tre log | revert: nessun dato cambiato |
| 3 (M1) | tabelle per tipi, ruoli e legami confermati, con RLS | migrazione avanti e indietro, prova di isolamento | downgrade: tabelle nuove, niente si perde |
| 4 (M2) | OCEL 2.0 in entrata e in uscita, dal pulsante di caricamento | conteggi di `ocel-reference.json` | il formato si rifiuta come oggi |
| 5 (M2) | ciclo di vita completo | log senza ciclo di vita: identici. Con: differenza misurata e spiegata | scelta nel mapping |
| 6 (M2) | si elimina `scripts/core_flat_logs.py` | `any-process` rifatto con le proiezioni | — |
| 7 (M3) | l'abbinamento documenti scrive legami con la loro certezza | 1.941 su 1.941 e 2.000 su 2.000 di CORE-M4/M5 | — |
| 8 (M5–M7) | «dal punto di vista di» nelle schermate; il valore di partenza è quello di oggi | e2e di oggi senza modifiche | il selettore non compare con un solo tipo |

I log già caricati non si migrano: la lettura nuova del loro file dà un tipo di oggetto e le stesse risposte.

## Ordine e dipendenze

```
M1 ─► M2 ─► M3 ─► M5 ─► M6 ─► M7 ─► M8
 └──► M4 ──┘             └──► M9    └─► M10, M11 ─► M12
```

M4 può partire dopo M1, ma la prova con un consulente vero è di Sohayb (come CORE-M8).

## Lavori aperti di altri che toccano questi file

| PR | Tocca | Che cosa fare |
| --- | --- | --- |
| [#302](https://github.com/eng-suso/bk-gpt/pull/302) disegno dai dati | `discovery`, `adaptive`, livello «Equilibrato» | quando si unisce, `drawing` e `groups` cambiano apposta: ricongelare lì |
| [#305](https://github.com/eng-suso/bk-gpt/pull/305) impatto economico | `backend/financial`, migrazione `0060` | OC-M1 usa il numero di migrazione successivo; OC-M11 parte da lì |
| [#306](https://github.com/eng-suso/bk-gpt/pull/306) macroprocesso | mappa e canvas | nessun conflitto previsto |
| [#307](https://github.com/eng-suso/bk-gpt/pull/307) event log sul canvas | `eventlog/*` nel frontend | unirla prima di toccare il selettore di OC-M5 |

## Che cosa si elimina

Un percorso si elimina nella PR che lo sostituisce, non dopo. Oggi: `core_flat_logs.py` (M2), le parole di dominio in `documents.py` (M3).
