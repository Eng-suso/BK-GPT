# KD-M1: dataset e protocollo sperimentale

Versione 1, 25 dicembre 2026. Scritta e pubblicata prima di misurare qualunque motore di DeliR.
Se una definizione cambia, si cambia qui la versione, si dice perché e si rimisurano tutte le baseline.

**KDB** (Knowledge Discovery Benchmark) è il nome interno di questa raccolta. Non è un benchmark
ufficiale e non va presentato come tale, né come BPI o PDC.

## 1. I dataset

Il catalogo macchina è `datasets/manifest.json` (URL, versione o commit, MD5, licenza). Si scaricano con:

```bash
uv run python scripts/fetch_datasets.py fetch --collection kdb
```

| Dataset | Istanze | Lingua | Verità che porta | Licenza | Dove |
| --- | --- | --- | --- | --- | --- |
| Casi golden DeliR | 2 | it | attività, decisioni, flussi, corsie, eccezioni, prove, contraddizioni, lacune | interna, dati sintetici | `tests/golden/` |
| PMo 1.0.0, [10.5281/zenodo.15857589](https://doi.org/10.5281/zenodo.15857589) | 55 | en | un BPMN per testo | CC BY 4.0 | nel repo |
| PET ([Bellan et al. 2022](https://arxiv.org/abs/2203.04860)) | 45 | en | menzioni, entità e relazioni sul testo | MIT | cache |
| Kourani et al. ([2412.00023](https://arxiv.org/abs/2412.00023)) | 20 × 3 lunghezze | en | rete e log di verità, modelli e punteggi di 16 LLM | non dichiarata | cache |
| Mangler, Klievtsova, [10.5281/zenodo.7783492](https://doi.org/10.5281/zenodo.7783492) | 24 | en | più BPMN disegnati da persone per testo, con voto 0–5 | CC BY 4.0 | cache |
| Ambiguità, [10.5281/zenodo.15586881](https://doi.org/10.5281/zenodo.15586881) | 71 | en | quali frasi sono ambigue | CC BY 4.0 | cache |
| Open BPMN Exercise Corpus 1.1.0, [10.5281/zenodo.24363972](https://doi.org/10.5281/zenodo.24363972) | non aperto | de, en | testo e BPMN | CC BY 4.0 | **chiuso** |
| DECON, ATDP, Flow-Bench | registrati | en | vincoli, workflow | vedi manifest | cache, per KD-M5 e KD-M9 |

**Non raggiungibili da questo ambiente** (rete bloccata, 403): MaD e BPMN-IT-Dataset su
`huggingface.co`, i dati di BEF4LLM su `gitlab-iwi.dfki.de`, la copia di PET su `pdi.fbk.eu`
(PET è stato preso dal repository di Neuberger et al.). Non sono nei numeri.

Chi non dichiara una licenza si usa in cache per la ricerca e non si ripubblica: nel repo entrano solo i
punteggi, non i testi.

## 2. Sovrapposizioni

I dataset si contengono a vicenda. Contarli come indipendenti gonfierebbe il campione.

- PMo 01–20 sono i testi lunghi di Kourani, 25–48 sono i testi di Mangler, 49–54 sono documenti PET.
- PMo 20 è PET `doc-1.3`; PMo 49 è PET `doc-1.2` ed è anche una descrizione del dataset sulle ambiguità.
- PMo 52 e 53 hanno lo stesso disegno, tolti i nomi.

Una **famiglia** è un processo con tutti i suoi racconti. Due testi sono nella stessa famiglia se la
provenienza lo dichiara, se il 20% delle sequenze di 5 parole è in comune, o se il coseno TF-IDF arriva a 0,5.
Il codice è `tests/evals/kdb/families.py`, il risultato `tests/evals/kdb/splits.json`.

## 3. Gli split

La famiglia intera va in un solo split. L'assegnazione è un ordinamento per SHA-256 con sale fisso, dentro
strati omogenei per origine. Nessuno ha scelto quale processo finisce dove.

| Split | A cosa serve | PMo | PET | Ambiguità |
| --- | --- | --- | --- | --- |
| A | sviluppo: si guarda tutto | 31 | 28 | 36 |
| B | validazione: si misura, non si legge caso per caso per correggere il motore | 11 | 9 | 17 |
| C | holdout, chiuso | 13 | 8 | 18 |

A C si aggiunge per intero l'Open BPMN Exercise Corpus, pubblicato il 19 novembre 2026.

**Limiti dichiarati del holdout.** I BPMN di PMo, compresi quelli in C, sono già stati usati nel repo per
verificare il compilatore (`scripts/bpmn_round_trip.py`), senza i testi. I dataset pubblici possono stare
nell'addestramento dei modelli. L'Exercise Corpus è la prova più pulita che abbiamo.

## 4. Regole

1. Il motore riceve `Instance.sources` e niente altro. Un BPMN di riferimento non entra mai nella discovery.
2. Le definizioni del §5 non cambiano dopo aver visto un risultato.
3. Una dimensione che il riferimento non annota non si misura, e la tabella dice su quanti processi poggia ogni numero.
4. C si carica solo con `open_holdout=True` e l'Exercise Corpus si scarica solo con `--open-holdout`. Si apre una
   volta, dopo il congelamento dell'algoritmo (KD-M9), e ogni apertura si registra in questo file.
5. Un motore che non consegna un BPMN prende zero su tutto e si conta fra i falliti. Non sparisce dalla media.
6. Nessuna regola del motore cita un dataset, un processo o un'etichetta di un dataset.
7. Le differenze fra due motori si leggono a coppie, sullo stesso processo, con un intervallo bootstrap al 95%
   sulle famiglie. Se l'intervallo contiene lo zero, la differenza non è dimostrata.
8. Ogni esperimento registra: commit, dataset, split, configurazione, modello, versione dell'algoritmo, seme,
   metriche per processo, tempo, costo, errori, ipotesi scartate.
9. Un numero pubblicato da altri si confronta solo a parità di dataset, istanze e protocollo. Altrimenti si cita
   come contesto e lo si dice.
10. Gli holdout PDC 2023 e 2024 non si aprono.

## 5. Le metriche

### Abbinamento delle etichette

Uno a uno, assegnamento ottimo, somiglianza a radici di parola (la stessa di BEF4LLM). Nessun id e nessun LLM
giudice. La soglia, **0,30**, è quella che ritrova meglio 71 abbinamenti letti a mano su dieci processi di A
(`tests/evals/kdb/calibration.json`): precisione 0,81, richiamo 0,79. Quindi **un quinto degli abbinamenti può
essere sbagliato**, e nessun motore può arrivare a 1 se usa altre parole. Vettori di parole (GloVe) e distanza
di Levenshtein sono stati provati sulle stesse coppie e vanno peggio (F1 0,73 e 0,70 contro 0,80).

Gli abbinamenti a mano li ha fatti Claude: **vanno ricontrollati da una persona**.

DeliR scrive le etichette in italiano, i riferimenti sono in inglese. Le etichette prodotte si traducono con un
LLM che vede solo l'etichetta e non il riferimento; la traduzione si congela con i risultati.

### Struttura (precision, recall, F1)

| Dimensione | Cosa conta come giusto |
| --- | --- |
| Activity | attività abbinata |
| Control flow | coppia «viene subito dopo», saltando gateway ed eventi, inizio e fine compresi |
| Gateway role | gateway che divide o unisce, con almeno metà delle attività intorno in comune |
| Gateway type | come sopra, e stesso tipo (XOR, AND, OR) |
| Decision | solo i punti di scelta (XOR, OR, evento) |
| Loop | attività che si possono ripetere |
| Lane | coppia attività–esecutore; su PET è `actor performer` |
| Participant, Message flow | pool, e coppie di pool che si scrivono |
| Actor, Object type, Object relationship, Business rule | solo su PET, dalle sue annotazioni |
| Exception, Contradiction, Missing | solo sui casi golden |

**Micro F1** somma gli elementi di tutti i processi. **Macro F1** è la media dei processi. Un processo dove non c'è
niente da trovare e niente è stato trovato non entra.

### Comportamento

Dal riferimento si estraggono fino a 30 sequenze valide e, mutandole, fino a 30 non valide. L'etichetta la dà il
riferimento rieseguito, e una sequenza senza verdetto si scarta. **TPR** è la quota di valide accettate, **TNR** la
quota di non valide rifiutate. L'**F1** consueto e la **media armonica** di TPR e TNR sono due colonne diverse.

- *Severo*: il motore deve fare tutto il lavoro del riferimento e nient'altro.
- *Proiettato*: solo sulle attività in comune, almeno tre. Si legge sempre accanto al recall delle attività.

L'esecutore è stato controllato con due giudici che non abbiamo scritto noi: i log pubblicati da Kourani et al.
(tutte le tracce provate accettate, nessuna delle nostre «non valide» presente) e PM4Py (1.862 sequenze su 35
modelli, 0 disaccordi, `scripts/kdb_pm4py.py`).

### Qualità del BPMN

Conformità allo schema OMG, solidità con il token game (nodi irraggiungibili, stalli, giri senza uscita, rami non
sincronizzati), gateway 1→1, gateway ridondanti, elementi isolati, attività duplicate, complessità (CFC), `Q_syn` e
`Q_prag` di BEF4LLM.

### Conoscenza

| Metrica | Definizione |
| --- | --- |
| Evidence coverage | elementi del piano che dichiarano almeno una citazione |
| Provenance literal / supported | elementi la cui citazione si trova parola per parola / almeno parafrasata in una fonte |
| Unsupported | elementi che nessuna fonte regge |
| Hallucinated steps | passi che nessuna fonte regge e che nemmeno il riferimento conosce |
| Steps lost | passi del piano assenti dal disegno |
| Told edges kept | «A poi B» del piano ancora vero nel disegno: la soddisfazione dei vincoli misurabile oggi |
| Ambiguity | frasi ambigue per i lettori umani su cui il piano fa una domanda |

**Scoperto oggi:** nessun dataset annota i data object in BPMN; la *precision* delle contraddizioni non è misurabile,
perché il piano non distingue una contraddizione da un altro rilievo e solo i due casi golden ne dichiarano. Entrambe
arrivano con i casi sintetici di KD-M8.

### Operative

Tempo per fase, P50, P95, P99 (nearest-rank), chiamate, token e costo del modello.

## 6. Come si rifà

```bash
uv run python -m tests.evals.kdb.families                 # gli split sono quelli congelati
uv run pytest tests/evals/l0_deterministic/test_kdb_corpus.py tests/evals/l0_deterministic/test_kdb_evaluator.py
```

## 7. Aperture dell'holdout

Nessuna.

## 8. Precisazioni scritte prima di misurare DeliR

Aggiunte il 25 dicembre 2026, dopo le baseline pubblicate e **prima** di qualsiasi punteggio di DeliR sul KDB.
Nessuna definizione del §5 è cambiata.

- **I sottoprocessi si leggono aperti.** DeliR ne disegna quando il processo è lungo. Letti come un'attività sola, come fa
  BEF4LLM, il lavoro che contengono sparirebbe. Vale per i modelli prodotti e per i riferimenti. I punteggi Qsyn e
  Qprag restano sulla lettura di BEF4LLM, perché si confrontano con i loro.
- **Il modello linguistico delle corse** è quello dei test, non quello di produzione. È stato scelto su un solo processo di A
  guardando se il piano rispettava lo schema, non i punteggi. Le corse con un modello scartato non si contano e non si tengono.
- **I limiti del fornitore non sono errori del prodotto.** Le richieste seguono un passo comune e un rifiuto per troppe
  richieste si riattende. I tempi massimi sono più larghi di quelli di produzione e stanno scritti in ogni esito.
- **Il tetto umano.** PMo prende i riferimenti di 18 processi da uno dei modelli umani di Mangler e Klievtsova. Quella
  copia si riconosce dalle etichette identiche (oltre un terzo in comune) e si esclude: senza, le persone sembrerebbero
  concordare molto più di quanto fanno.
