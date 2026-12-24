# Test di carico: 10 persone nello stesso momento

Domanda: DeliR regge **10 persone diverse, ognuna col suo account, che lavorano
nello stesso momento**? Risposta del 27 novembre 2026: **sì, con margine**.
Con 10 e con 20 persone non c'è stato nessun errore, e i tempi sono quelli di
una persona sola. I limiti veri stanno altrove (vedi *Cosa non misura*).

## Risultati

Ogni persona, per 5 minuti, ripete lo stesso giro:

1. un turno di chat;
2. l'elenco dei progetti, dei clienti e delle chat, più il contatore d'uso;
3. una volta ogni tre giri, una simulazione Prosimos da 200 casi, seguita fino alla fine.

Fra un'azione e l'altra c'è una pausa da persona di 2–5 secondi. Tutte partono
insieme.

| | 1 persona (base) | 10 persone | 20 persone |
|---|---:|---:|---:|
| Operazioni riuscite | 89 | 1.481 | 2.941 |
| Errori | 0 | 0 | 0 |
| Turno di chat, mediana (p50) | 6,6 s | 6,6 s | 6,7 s |
| Turno di chat, 95 su 100 entro (p95) | 10,4 s | 10,8 s | 10,8 s |
| Simulazione da 200 casi, p95 | 2,0 s | 2,1 s | 2,1 s |
| Elenco progetti, p95 | 0,01 s | 0,03 s | 0,03 s |
| Memoria del processo dell'app, picco | 574 MB | 575 MB | 586 MB |
| Connessioni Postgres, picco | 19 | 19 | 17 |

Il turno di chat dura quanto dura il modello: il finto modello impiega da solo
circa 6 s per turno (classificazione, router, risposta). Con 20 persone il p95
cresce di 0,4 s rispetto a una persona sola, quindi l'attesa dovuta al carico
è trascurabile. La memoria resta sotto il tetto di 1,5 GB che il compose di
produzione dà all'app.

Dettaglio per operazione, con gli esempi di errore se ce ne fossero:
[1 persona](2026-11-27-1-persona/results.md),
[10 persone](2026-11-27-10-persone/results.md),
[20 persone](2026-11-27-20-persone/results.md).

## Come è fatto

- **App come in produzione.** Un solo processo uvicorn, worker delle code
  nello stesso processo, login per persona con Supabase (token ES256 verificati
  sul JWKS), `DELIR_ALLOWED_EMAILS`, limiti di spesa accesi con listino, Postgres
  16 con pgvector, Neo4j 5, Mem0 e il runner Prosimos 2.1 veri.
- **Dieci account veri.** Ogni persona virtuale ha il suo `sub` e il suo token,
  quindi lavora nel suo spazio `acct-<sub>`, con la sua memoria e il suo
  registro dei consumi.
- **Modello finto con tempi veri** (`scripts/load_test/fake_openai.py`). Primo
  token dopo 0,8 s, poi 40 token al secondo; 1,2 s per le risposte strutturate;
  0,15 s per gli embedding. Si misura DeliR, non OpenAI, e non si spende niente.
  Le risposte strutturate si riempiono dallo schema JSON richiesto, con i
  default dello schema, cioè il percorso normale del router.
- **Macchina:** 4 CPU e 15 GB, più della VM di produzione prevista (2 OCPU e
  12 GB). L'app ha usato meno di 600 MB.

## Cosa non misura

1. **Il fornitore vero.** Con 10 persone il limite reale saranno i limiti di
   velocità dell'account OpenAI: un turno vero fa 3–6 chiamate al modello più
   gli embedding. Va verificato il livello dell'account (decisione di Sohayb).
2. **La lettura dei documenti.** docling non c'era in questo ambiente, quindi i
   caricamenti di PDF non sono nel giro. docling converte un documento alla
   volta: più caricamenti insieme si mettono in coda.
3. **La VM vera.** Qui c'erano 4 CPU invece di 2. Va rifatto il test sulla VM
   prima di aprire alle persone.

## Difetto trovato e corretto: la risposta non arrivava parola per parola

Nelle prime misure il primo pezzo di risposta arrivava insieme all'ultimo:
`chat_first_token` era uguale a `chat_turn`.

**Causa.** Le risposte di consulente, progetto, processo e canvas si scrivono
dentro un sotto-grafo LangGraph, e `agent.stream(...)` in
`backend/services/agent_runtime.py` non chiedeva gli eventi dei sotto-grafi. Il
browser riceveva un solo `delta`, a risposta finita, dopo tutto il turno.

**Correzione.**

- `agent.stream(..., subgraphs=True)`.
- Le chiamate che non sono la risposta escono dallo stream alla fonte, con il
  tag `nostream` di LangGraph (`unstreamed_config` in `backend/llm_streaming.py`).
  Sono le passate degli specialisti (`findings_channel`) e la prima stesura di
  `process_report`, che il controllo delle fonti può far riscrivere.
- `tests/agents/test_subgraph_streaming.py` lo prova su un grafo LangGraph vero:
  la risposta arriva a pezzi, mentre la passata muta e la bozza scartata non
  arrivano mai.

**Misura** con 10 persone per 5 minuti
([dettaglio](2026-11-27-10-persone-streaming/results.md)): 1.400 operazioni,
zero errori.

| | Prima | Dopo |
|---|---:|---:|
| Primo pezzo di risposta, p50 | 6,6 s | 3,6 s |
| Primo pezzo di risposta, p95 | 10,8 s | 8,0 s |
| Turno intero, p95 | 10,8 s | 11,2 s |

La stessa correzione ha chiuso un buco nella spesa. Le chiamate al modello fatte
dentro i sotto-grafi non arrivavano al conteggio del turno, quindi nemmeno al
limite di spesa della persona. Ora arrivano: quelle in streaming dallo stream,
quelle tenute fuori (`nostream`) da `UnstreamedUsageMeter`. I router dei
sotto-grafi vanno nel registro come instradamento.

Su consulente, progetto, processo e canvas il testo salvato è identico, carattere
per carattere, a quello arrivato in streaming. Il p50 di 3,6 s è quasi tutto
lavoro del modello finto prima della risposta (classificazione 1,2 s, router
1,2 s, primo token 0,8 s).

## Rifarlo

```bash
scripts/vpt_stack.sh start                        # Postgres + Prosimos
# Neo4j 5 sulla porta 7687, password ci-neo4j (in CI lo alza docker compose)
uv run python -c "from pathlib import Path; from scripts.load_test.run import make_keys; make_keys(Path('/var/tmp/delir-load'))"
FAKE_JWKS_FILE=/var/tmp/delir-load/jwks.json uv run python -m scripts.load_test.fake_openai --port 8099 &
set -a; source scripts/load_test/app.env.example; set +a
uv run uvicorn backend.app:app --host 127.0.0.1 --port 8000 --workers 1 &
uv run python -m scripts.load_test.run --users 10 --minutes 5 \
  --pg-dsn postgresql://delir_super:ci-super@127.0.0.1:5432/postgres \
  --out docs/load-test/<data>-10-persone
```

# Event log: aziende diverse insieme, ogni risposta controllata

Misura del 24 dicembre 2026, `scripts/load_test/eventlog.py`, tre worker uvicorn, stessa macchina di sviluppo. Ogni azienda ha un file suo con
violazioni e importi noti: una risposta sbagliata, o di un'altra azienda, conta come errore. Nessuna pausa fra una richiesta e l'altra, quindi il
carico è più alto di quello di altrettante persone. All'inizio ognuna invia insieme due volte lo stesso file, tre volte lo stesso processo e tre
volte la stessa simulazione: ne resta sempre uno.

| | 10 aziende | 25 aziende | 1 azienda, file grande |
|---|---:|---:|---:|
| Eventi per azienda | circa 5.900 | circa 5.900 | 1.592.282 |
| Richieste | 410 | 764 | 70 |
| Errori o risposte sbagliate | 0 | 0 | 0 |
| Gruppi e modelli (M1), p95 | 1,3 s | 3,0 s | 1,0 s |
| Aderenza (M2), p95 | 1,3 s | 2,9 s | 7,4 s |
| Regole (M2), p95 | 1,2 s | 3,0 s | 3,0 s |
| Tempi (M3), p95 | 1,2 s | 3,0 s | 20,1 s |
| Documenti e importi (M4, M5), p95 | 1,3 s | 3,3 s | 26,7 s |
| Diagnosi (M6), p95 | 1,2 s | 2,8 s | 8,5 s |
| Simulazione a lotti, 100 casi (M7), p95 | 1,4 s | 3,3 s | — |

Sul file grande ogni lettura è misurata una volta sola, a freddo. Il processo di calcolo arriva a circa 1,1 GB. Oltre 25 aziende insieme non è stato misurato.

