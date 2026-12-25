# Quanto può essere grande un event log

Misure del 25 dicembre 2026. I limiti di `backend/eventlog/limits.py` vengono da qui: nessun numero è una stima.

## I limiti

| Formato | Macchina da 16 GB | Macchina da 32 GB |
|---|---|---|
| CSV | 200 MB | 1 GB |
| XES | 400 MB | 1 GB |
| Excel (.xlsx) | 15 MB, circa 300.000 righe per 20 colonne | 50 MB, un foglio intero: 1.048.575 righe |
| OCEL 2.0 (JSON, XML, SQLite) | 200 MB | 200 MB |
| Più tabelle collegate, tutte insieme | 75 MB | 200 MB |
| Eventi in un log | 1,6 milioni | 4 milioni |
| Log grandi aperti insieme | 1 | 2 |

- **I MB sono quelli del file sul computer del consulente.** Il browser lo comprime prima di spedirlo: compresso deve stare in 95 MB, il massimo che
  Cloudflare lascia passare. Un gestionale ripete molto e scende di 20-30 volte; un file con tanti testi sempre diversi può non starci, e DeliR lo dice.
- **Valgono insieme il peso e gli eventi.** Il primo che si supera ferma il caricamento, con il motivo e che cosa fare.
- **Excel si misura in celle, non in MB**: il file è già compresso e aperto sta intero in memoria. Lo stesso contenuto in CSV si legge a scorrimento.
- **OCEL e tabelle collegate restano a 200 MB anche su 32 GB**: oltre non è stato misurato.

## Come si è misurato

`scripts/event_log_limits.py` parte da BPI Challenge 2019 intero (1,6 milioni di righe vere, 21 colonne) e scrive un file del formato e del peso
chiesti. Poi lo porta lungo la strada di un caricamento: compressione, lettore isolato, analisi, e una alla volta le domande di tutte le schermate.
Macchina: 4 processori x86 e 15 GB. Con altre misure in corso, quindi i tempi a macchina libera sono più bassi. `r7g.xlarge` è ARM: i tempi vanno
rifatti lì al primo avvio, la memoria no.

Con «codici» si aggiungono colonne con un valore diverso a ogni riga, come il numero di registrazione di un gestionale: è il caso che pesa di più.

| File | MB | Conservato | Eventi | Lettore | Analisi | Server | Lettura e colonne | Domanda più lenta |
|---|---|---|---|---|---|---|---|---|
| **32 GB** | | | | | | | | |
| CSV | 1.023 | 34 MB | 3.850.000 | 274 MB | 3,2 GB | 0,3 GB | 89 s | 76 s |
| CSV con 3 codici | 1.026 | 128 MB | 3.070.000 | 462 MB | 3,5 GB | 2,0 GB | 96 s | 117 s |
| XES | 1.023 | 22 MB | 2.632.010 | 252 MB | 2,4 GB | 0,3 GB | 82 s | 50 s |
| Excel | 19 | 19 MB | 1.048.575 | 1,6 GB | 1,1 GB | 0,2 GB | 36 s | 27 s |
| Excel con 2 codici | 50 | 50 MB | 1.048.575 | 2,0 GB | 1,6 GB | 0,3 GB | 42 s | 37 s |
| Tabelle collegate con 3 codici | 203 | 25 MB | 610.000 | 480 MB | 2,9 GB | 0,6 GB | 36 s | 29 s |
| **16 GB** | | | | | | | | |
| CSV con 3 codici | 203 | 25 MB | 610.000 | 258 MB | 0,9 GB | 0,5 GB | 21 s | 19 s |
| XES con 3 codici | 400 | 31 MB | 729.991 | 270 MB | 1,0 GB | 0,6 GB | 30 s | 27 s |
| BPI 2019 intero, XES | 623 | 14 MB | 1.595.923 | 234 MB | 1,5 GB | 0,2 GB | 63 s | 43 s |
| Excel con 2 codici | 14 | 14 MB | 300.000 | 616 MB | 0,5 GB | 0,3 GB | 15 s | 19 s |
| OCEL JSON | 215 | 7 MB | 947.843 | 429 MB | 1,5 GB | 0,2 GB | 42 s | 27 s |
| OCEL XML | 214 | 6 MB | 703.381 | 348 MB | 1,1 GB | 0,2 GB | 34 s | 27 s |
| OCEL SQLite | 206 | 39 MB | 1.003.921 | 626 MB | 1,5 GB | 0,3 GB | 50 s | 37 s |
| Tabelle collegate con 3 codici | 80 | 10 MB | 240.000 | 227 MB | 1,3 GB | 0,4 GB | 15 s | 15 s |

«Server» conta anche i codici che tornano al server per collegare due processi: è l'unica risposta grande quanto il file. Un server acceso ne usa 130 MB
in più dello script. Un limite vale se analisi, server e questi 130 MB stanno nel container: 2 GB sulla macchina da 16, 10 GB su quella da 32 con due log
aperti insieme.

**Provati e non ammessi su 16 GB**, perché non ci stanno: CSV da 403 MB con 3 codici (1,5 + 0,8 GB), tabelle collegate da 103 MB (1,6 + 0,4 GB),
Excel da 400.000 righe (il lettore supera i suoi 768 MB). BPI 2019 intero come XES ci sta, ma pesa più dei 400 MB provati con i codici: su 16 GB si
carica in CSV, dove pesa 120 MB.

## Due consulenti insieme

Due aziende diverse, ognuna con un CSV da 1.003 MB e 3,7 milioni di eventi, dallo stesso server configurato per 32 GB:

- caricamento in 45 s e analisi in 58 s, in parallelo;
- quattro schermate a testa, alternate: circa 15 s l'una, senza rileggere il file dell'altro;
- 6,8 GB in tutto, server compreso, su 10; `/health` risponde sempre entro 0,5 s;
- nessuna risposta resta muta oltre 30 s: Cloudflare chiude dopo 100, e una risposta lunga manda un segno di vita ogni 15;
- chi chiede il log dell'altra azienda riceve 404, in lettura e in cancellazione.

## Il file conservato è identico

Il file si conserva compresso (zstd). Prima di salvarlo si riapre e se ne confronta l'impronta SHA-256 con quella dell'originale: se non coincide non si
salva. La schermata mostra il peso prima e dopo. BPI 2019 passa da 729 a 14,4 MB.

## Il controllo che resta

BPI 2019 intero è la prova di regressione permanente. Ogni settimana, e a richiesta, `.github/workflows/bpi2019.yml` controlla:

- **contenuto**: 1.595.923 eventi, 251.734 casi, 42 attività, 627 utenti (senza «NONE»), e l'impronta del file letto;
- **qualità**: le risposte di dieci motori, uguali a quelle congelate;
- **memoria e tempi**: al massimo 1.900 MB e 600 s. Misurati 1.562 MB e 214 s; prima di questo lavoro la memoria era 7,6 GB.

```bash
uv run python -m scripts.case_baseline check docs/vpt/bench-oc/bpic2019.json
```

Rifare una misura:

```bash
MACHINE_MEMORY_GB=32 DELIR_READER_LARGE_MB=3072 uv run python -m scripts.event_log_limits --format csv --mb 1023 --events 4000000 --codes 3
```
