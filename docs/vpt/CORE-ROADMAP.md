# Motori generici: roadmap CORE (M0-M8)

Direzione di Sohayb, 2026-12-24: riprodurre le analisi del team vincitore della BPI Challenge 2019, poi superarle,
con **motori che non conoscono il dominio**. Una fattura è configurazione, non codice. Si estendono i motori che ci sono:
nessun refactoring completo, nessun servizio nuovo, stesso stack. I blocchi si chiamano `CORE-Mx` per non confonderli con M1-M7 di
[`MATRICE-BPIC19.md`](./MATRICE-BPIC19.md), che restano validi.

| Blocco | Motore | Da dove si parte | Cosa manca | Stato |
| --- | --- | --- | --- | --- |
| CORE-M0 | Benchmark riproducibile | `scripts/published_reference.py`, `bench-storico/` | casi conclusi, annullati e aperti come popolazioni distinte; eventi di documento e di riga | riproduzione e scelta sulle righe uguali fatte |
| CORE-M1 | Discovery gerarchica | `discovery.py`, `split.py` (una colonna) | gruppi da più colonne insieme (6 invece di 4); misura su casi non usati per il disegno | da fare |
| CORE-M2 | Regole dichiarative | `rules.py`, sei forme | esclusione fra passi e sequenze immediate; frasi con più condizioni o con il conteggio, da provare sul modello vero | in corso: un passo distinto per ogni occorrenza e fino a cinque condizioni insieme, fatti |
| CORE-M3 | Tempi e segmenti | `comparisons.py` | tutti gli indicatori del report con popolazione e filtri dichiarati | da fare |
| CORE-M4 | Abbinamento fra entità | `documents.py`, già con tipi scelti dal consulente | 1:N e N:M su valori e date, con le alternative | da fare |
| CORE-M5 | Vincoli su quantità | — | tolleranze, cumulati, annullamenti | da fare, dipende da M4 |
| CORE-M6 | Diagnosi | `comparisons.py`, DRIFT-01 | ricorrenze nel tempo (lotti), priorità delle anomalie | da fare |
| CORE-M7 | Simulazione | `backend/simulation/` | frequenza dei lotti, sensibilità ai parametri | da fare |
| CORE-M8 | Prova con un consulente | — | un consulente vero, senza aiuto | Sohayb |

## Quando un blocco è finito

Nessun nome di attività o documento nel motore, contratti generici, scelta accessibile al consulente, prove su **almeno due
domini**, risultati tracciabili fino alle righe, correttezza e scala misurate, dati mancanti dichiarati. Più le tre prove della MATRICE.

## Cosa dicono i dati (2026-12-24, dataset intero, MD5 verificato)

**1. Le regole del vincitore si riproducono: 16 su 16**, violazioni e percentuali, senza nessun filtro sui casi.

Dal 2026-12-24 le dà anche **il motore di DeliR**, con le regole che un consulente compone dalle scelte: stessi casi
su 16 regole su 16, tenendo tutte le righe. Dove due passi hanno la stessa ora DeliR non indovina l'ordine: 71 esiti
«non si può sapere» in tutto, al massimo 58 su una regola.

**2. Togliere le righe uguali non è neutro.** DeliR ne esclude 132.748. Senza di loro coincidono 9 regole su 16: cambiano la
3, 4, 5, 6, 11, 13 e 15. Gli autori le hanno quindi tenute. 120.846 sono «Record Service Entry Sheet» e 10.981 «Record Goods Receipt».
Il file non dice se siano copie o registrazioni distinte fatte nello stesso minuto: ora lo decide il consulente («Mantieni tutte le righe»).
Il predefinito resta l'esclusione. I numeri di `benchmark-bpic2019.md` sono calcolati così e restano validi con quella scelta.

**3. Il report conta violazioni, non casi.** 6.135 pagamenti senza consegna è la somma delle regole 1, 4, 9 e 13; i casi sono 5.362.
Nelle conclusioni gli sblocchi sono 54.534, ma la sua tabella 2 dà 101 + 54.532 = 54.633.

**4. I tempi si riproducono solo in parte.** Il report dà giorni interi e non dice come tratta più eventi uguali nello stesso caso.
Qui: dal primo evento al primo successivo, casi con date fra gennaio 2018 e gennaio 2019.

| Gruppo | Tempo | Report, media / mediana | Trovato |
| --- | --- | --- | --- |
| fattura prima, non EC | ordine → consegna | 15 / 10 | 15,3 / 9,8 |
| fattura prima, non EC | registrazione → pagamento | 49 / 42 | 49,2 / 43,0 |
| fattura prima, non EC | emissione → registrazione | 20 / 9 | 17,8 / 9,3 |
| fattura prima, non EC | consegna → pagamento | 63 / 56 | 66,0 / 63,0 |
| fattura prima, EC | ordine → consegna | 13 / 7 | 16,5 / 7,0 |
| conto deposito | ordine → consegna | 20 / 16 | 23,6 / 20,0 |

Molti valori alti del report sono multipli di 7: forse lo strumento arrotonda alle settimane. È un'ipotesi, da chiarire in CORE-M3.

**5. Gli importi di questo dataset non bastano per i vincoli economici.** Ogni evento porta il valore della riga d'ordine, non quello
del documento. In 247.102 casi su 251.734 è lo stesso su tutti gli eventi. Nei 6.565 casi con più pagamenti gli importi dei
pagamenti non differiscono **mai**; nei 9.642 con più fatture, in 252. Quindi CORE-M4 e CORE-M5 si dimostrano su dati con
abbinamenti noti; qui si può solo dichiarare «possibile», non «verificato».

## Ripetere la prova

```bash
uv run python scripts/fetch_datasets.py bpic2019
```

```bash
uv run python -m scripts.published_reference docs/vpt/bench-storico/bpic2019.json <percorso>/BPI_Challenge_2019.xes
```

```bash
uv run python -m scripts.published_reference_delir docs/vpt/bench-storico/bpic2019.json <percorso>/BPI_Challenge_2019.xes
```

La seconda prova usa il motore di DeliR e dura circa due minuti e mezzo. Il risultato della prima, con commit, MD5 e macchina, va in `bench-storico/bpic2019.result.json`. Un altro studio è un altro file di configurazione.
La libreria degli autori (github.com/bptlab/bpic19) non ha licenza: consultata per capire la definizione delle regole, nessun codice copiato.
