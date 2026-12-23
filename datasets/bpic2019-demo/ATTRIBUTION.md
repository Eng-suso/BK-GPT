# BPI Challenge 2019, estratto per la demo

Fonte: Boudewijn van Dongen, *BPI Challenge 2019*, 4TU.ResearchData,
[doi:10.4121/uuid:d06aff4b-79f0-45e6-8ec8-e19730c248f1](https://doi.org/10.4121/uuid:d06aff4b-79f0-45e6-8ec8-e19730c248f1).
Dati reali e anonimizzati degli acquisti di una multinazionale.

Licenza: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Ridistribuiti
qui con attribuzione e con le modifiche elencate.

| File | Origine | Modifiche |
| --- | --- | --- |
| `acquisti-imballaggi.csv` | `BPI_Challenge_2019.xes` (MD5 `4eb909242351193a61e1c15b9c3cc814`) | solo la categoria "Packaging", controllo a tre vie con fattura dopo la consegna, ordini creati prima del 1 ottobre 2018: 3.427 righe d'ordine, 19.476 eventi. Nomi delle attività e delle colonne tradotti in italiano, tenute 9 colonne, formato CSV |
| `processo-raccontato.bpmn` | scritto per la demo | non viene dall'azienda: è il processo atteso ricavato dalla descrizione del dataset |

In DeliR serve alla demo degli acquisti: `scripts/demo_acquisti.py` e
[`docs/launch/demo-acquisti.md`](../../docs/launch/demo-acquisti.md).
