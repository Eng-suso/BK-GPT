# KD-M2: il banco di misura

Il KDB è un banco interno, non un benchmark ufficiale. Misura quanto il processo ricostruito da un testo somiglia, si comporta
ed è fondato come quello vero. Definizioni e regole stanno nel [protocollo](./M1-PROTOCOLLO.md); qui c'è come è fatto e
come si sa che misura bene.

## Come è fatto

| Pezzo | File | Cosa fa |
| --- | --- | --- |
| Istanze | `tests/evals/kdb/corpus.py`, `families.py`, `splits.json` | carica i sei dataset in una forma sola; C resta chiuso |
| Struttura | `structure.py`, `pet.py` | abbina le etichette e conta attività, flussi, gateway, corsie |
| Comportamento | `behaviour.py` | esegue i due modelli e confronta le sequenze ammesse e quelle vietate |
| Qualità | `quality.py`, `reading.py` | validità OMG, blocchi, gateway inutili, elementi isolati |
| Conoscenza | `evaluate.py` | copertura delle prove, passi inventati, passi raccontati e persi |
| Numeri altrui | `published.py`, `scripts/kdb_pm4py.py` | ricalcola i punteggi pubblicati con la loro misura |
| Corsa dal vivo | `live.py`, `scripts/kdb_pace.py` | testo, prodotto intero, esito congelato |
| Motori | `engines.py`, `baselines.py` | B0-B3 e il concorrente sugli stessi esiti |

I valutatori che il repo aveva già (`graph_metrics`, `bef4llm`, `omg_conformance`, `xml_behavior`, `plan_provenance`) sono
stati riusati, non riscritti.

## Perché ci si può fidare

- Ogni riferimento di PMo in A e B, confrontato con se stesso, prende 1 su ogni misura.
- Chi esegue il BPMN concorda con PM4Py su 1.862 sequenze di 35 modelli, senza un disaccordo.
- I punteggi pubblicati su PET tornano entro 0,01.
- I test introducono un errore alla volta (attività tolta, ordine scambiato, XOR al posto di AND) e controllano che
  scenda la misura giusta.

## Dove misura male

- Un abbinamento di etichette su cinque può essere sbagliato, e le coppie di taratura le ha lette Claude, non una persona.
- **Un riferimento solo non è la verità.** Le persone, sullo stesso testo, contro lo stesso riferimento prendono 0,56 sulle
  attività, 0,16 sul flusso e 0,10 sul comportamento (149 modelli di 18 processi). Un motore vicino a questi numeri è
  indistinguibile da una persona, e sopra di loro la misura non dice chi è migliore. Conta la differenza a coppie fra due
  motori, non il valore assoluto.

## Come si rifà

```bash
uv run python -m scripts.benchmark_kdb published-pet
uv run python -m scripts.benchmark_kdb human
uv run python -m scripts.benchmark_kdb baselines --engine B0
uv run python -m scripts.benchmark_kdb compare
```
