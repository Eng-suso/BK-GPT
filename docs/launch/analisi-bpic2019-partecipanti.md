# BPI Challenge 2019: chi ha partecipato, cosa ha fatto, cosa avrebbe consegnato DeliR

Analisi del 24 dicembre 2026. Fonti: i documenti consegnati alla sfida, collegati sotto, e le misure salvate in questo repository.

**In una frase:** alle tre domande dell'azienda DeliR risponde per intero, dalle schermate e senza codice. Sui due punti che si
possono misurare con lo stesso metro contro il vincitore, i disegni e le regole, è pari o davanti. Se avrebbe vinto non si può dire: decideva una giuria.

## La sfida

Un'azienda di vernici con circa 60 filiali ha dato i suoi acquisti del 2018: 251.734 righe d'ordine, 1.595.923 eventi.
Ha fatto [tre domande](https://icpmconference.org/2019/?p=302):

1. Quali modelli, insieme, descrivono bene il processo? Almeno quattro, scelti in base alle caratteristiche della riga.
2. Quanto passa fra consegna, fattura e pagamento? E quando ce ne sono più d'uno, quale va con quale?
3. Quali ordini si scostano, e quanto è grave?

La giuria ha premiato completezza, utilità, professionalità e originalità del documento. **Non ha pubblicato punteggi.**

## Cosa hanno fatto i nove gruppi professionali

| Chi | Cosa ha fatto | Risultato principale |
| --- | --- | --- |
| [Diba, Remy, Pufahl](https://icpmconference.org/2019/wp-content/uploads/sites/6/2019/07/BPI-Challenge-Submission-6.pdf), **vincitori** | 6 modelli BPMN rifiniti a mano, 16 regole con un programma Python | fitness 83-97%; 54.534 sblocchi di pagamento senza blocco registrato; 6.135 pagamenti senza consegna |
| [Celonis](https://icpmconference.org/2019/wp-content/uploads/sites/6/2019/07/BPI-Challenge-Submission-4.pdf) | modello di riferimento, tempi, cause, raccomandazioni | 155 mila casi conformi e 96,7 mila no; «buona la prima» 60,7%; sblocco pagamento in 58.839 casi, +26 giorni |
| [PwC](https://icpmconference.org/2019/wp-content/uploads/sites/6/2019/07/BPI-Challenge-Submission-2.pdf) | esplorazione, processo, modelli statistici su tre famiglie di ordini | mediana 72 giorni; attività che allungano i tempi; raccomandazioni sugli ordini ancora aperti |
| [KPMG](https://icpmconference.org/2019/wp-content/uploads/sites/6/2019/07/BPI-Challenge-Submission-3.pdf) | 4 modelli, con Celonis, ProM e Python, sui 189.587 casi completi | conformità 74-92%; durata media 81 giorni; rilavorazioni 7,5% |
| [CKM Analytix](https://icpmconference.org/2019/wp-content/uploads/sites/6/2019/07/BPI-Challenge-Submission-8.pdf) | conformità, automazione, fornitori, separazione dei compiti | pagamenti a intervalli fissi; 9,16 milioni di euro di sconti possibili (stima loro) |
| [DFKI e Università del Saarland](https://icpmconference.org/2019/wp-content/uploads/sites/6/2019/07/BPI-Challenge-Submission-7.pdf) | 7 modelli, anomalie con reti neurali | 1.406 casi anomali |
| [Agilos](https://icpmconference.org/2019/wp-content/uploads/sites/6/2019/07/BPI-Challenge-Submission-9.pdf) | app su ProcessGold, un giro di fatturazione alla volta | chi parte da una richiesta d'acquisto è più veloce; controlli sulla separazione dei compiti |
| [akquinet](https://icpmconference.org/2019/wp-content/uploads/sites/6/2019/07/BPI-Challenge-Submission-5.pdf) | process mining più strumenti di BI | durata media 64 giorni; 73% delle fatture saldate |
| [Lorenzo Botti](https://icpmconference.org/2019/wp-content/uploads/sites/6/2019/07/BPI-Challenge-Submission-1.pdf) | lettura critica dei dati | a gennaio 2019 7.868 casi chiusi senza un utente registrato |

Fra gli studenti ha vinto il gruppo [Meyer zu Wickern](https://icpmconference.org/2019/wp-content/uploads/sites/6/2019/07/BPI-Challenge-Student-Submission-4.pdf):
11 gruppi, fitness 93% e precision 99% su 189.584 casi filtrati, e una previsione dei casi non conformi.

## Cosa avrebbe consegnato DeliR

### Domanda 1: i modelli

Sette modelli, uno per tipo di controllo e di documento. Contro i disegni del vincitore, trascritti dalle sue figure e misurati con lo stesso
programma su tutti i casi (equilibrio fra casi spiegati e strade inutili evitate, su 100):

| Gruppo | Casi | Vincitore | DeliR in `main` il 24 dicembre | DeliR, PR #302 |
| --- | --- | --- | --- | --- |
| Fattura prima della merce | 220.180 | 95,2 | 92,6 | 96,1 |
| Fattura dopo la merce | 14.571 | 83,5 | 61,4 | 84,5 |
| Conto deposito | 14.498 | 98,7 | 97,1 | 98,8 |
| Senza controllo della consegna | 1.044 | 78,9 | 85,3 | 91,3 |
| Fattura prima, ordini EC | 829 | 94,2 | 56,1 | 96,6 |
| Fattura dopo, ordini EC | 611 | 74,3 | 38,6 | 84,8 |

Con la PR #302 DeliR è davanti in cinque gruppi e pari in uno; in due dei cinque il margine è al massimo di un punto. Queste misure vengono dal
motore; la prova completa nelle schermate, sullo stesso file, crea i 7 disegni e ne legge la conformità. Il vincitore non ha pubblicato la precision: l'abbiamo calcolata noi.

### Domanda 2: i tempi

| Tempo, in giorni | Celonis, media / mediana | DeliR, media / mediana |
| --- | --- | --- |
| ordine → merce | 19,9 / 9,8 | 15,5 / 10 |
| fattura registrata → pagamento | 47,9 / 41,9 | 48,2 / 42 |
| merce → pagamento | — | 65,8 / 63 |

Con più consegne e fatture per riga, DeliR abbina i documenti e dichiara quando l'abbinamento è dedotto: questo file non ha il numero di fattura.

### Domanda 3: gli scostamenti

- **Le 16 regole del vincitore: 16 su 16**, stessi casi, composte dalle scelte invece che in Python.
- Ogni violazione si apre sulle righe del file che la provano. Se due eventi hanno la stessa ora, DeliR scrive «non determinabile».
- Lo sblocco del pagamento: 50.521 casi conclusi, +17 giorni a parità di gruppo. Celonis dice +26 giorni, su altri casi e senza quel confronto.
- **I pagamenti a lotti:** il vincitore li lascia come ipotesi da studiare. DeliR li misura: 99% dei pagamenti in lotti, 75% di giovedì.
  CKM Analytix aveva già trovato gli intervalli fissi per fornitore.

### Oltre le domande

DeliR porta i lotti nella **simulazione** e prova un cambiamento prima di farlo. Nei documenti letti non abbiamo trovato una simulazione del processo.

## Dove DeliR sarebbe stato più debole

- **Costrutti di modellazione.** La giuria ha lodato istanze multiple ed eventi nei BPMN del vincitore. I disegni ricavati dai dati da DeliR non li usano.
- **Previsione.** Gli studenti premiati prevedono i casi non conformi; PwC usa modelli statistici sulle durate. DeliR non ha previsioni.
- **Valore economico.** CKM stima un risparmio in euro. DeliR non lo ha calcolato per questa sfida.
- **Il documento.** Si consegnava un rapporto scritto. DeliR dà le analisi; interpretazione e raccomandazioni le scrive il consulente.
- **Copertura dei nuovi disegni.** Con la PR #302 meno casi seguono il disegno per intero: 74% nel gruppo principale nelle schermate, prima 84%.
  Nel gruppo «fattura dopo, Framework» (494 casi) lo segue il 13%.

## Se avesse partecipato

| Criterio | Valutazione nostra |
| --- | --- |
| Completezza | forte: tre domande su tre |
| Correttezza | forte: regole uguali a quelle pubblicate, tempi principali vicini a Celonis |
| Originalità | media: la simulazione sì, i costrutti BPMN premiati no |
| Professionalità del rapporto | non valutabile: dipende da chi lo scrive |

**Sarebbe stato fra i candidati credibili. Che avrebbe vinto non si può sostenere.** È anche un confronto favorevole a noi: arriviamo sette
anni dopo, con le soluzioni pubblicate davanti e lavorando proprio su questi dati.

## Cosa si può dire a un cliente

- «Sui dati pubblici della BPI Challenge 2019 DeliR riproduce le 16 regole del gruppo vincitore, caso per caso, senza scrivere codice.»
- «Risponde alle tre domande dell'azienda dalle schermate, su tutti i 251.734 ordini.»
- Dopo l'unione della PR #302: «Con lo stesso metro, i disegni sono pari o migliori di quelli del vincitore in tutti e sei i gruppi.»

Da non dire: «meglio di Celonis», «meglio di PwC», «avremmo vinto». Confrontiamo documenti del 2019, non i prodotti di oggi.

## Cosa manca per la validazione commerciale

Questa prova dice che i calcoli reggono. **Non dice che un consulente ci riesce da solo, né che un cliente ne ricava valore**: è CORE-M8.
Un solo dataset, di acquisti, non basta per dire che vale ovunque.

## Rifare le misure

- Disegni: `uv run python -m scripts.benchmark_bpic2019_winner <BPI_Challenge_2019.xes>`
- Regole: `docs/vpt/CORE-ROADMAP.md`, «Ripetere la prova»; esiti in `docs/vpt/bench-core/screen-rules.json`
- Tempi, scostamenti, lotti: `docs/vpt/bench-core/screen-times.json`, `screen-diagnostics.json`
