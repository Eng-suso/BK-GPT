# DeliR alla prova su dati pubblici: BPI Challenge 2019

**In una frase:** abbiamo usato DeliR come lo userebbe un consulente, dalle
schermate, su acquisti veri e pubblici. Abbiamo poi rifatto i conti da zero con un
altro programma. **187 valori su 187 coincidono**: 173 letti a schermo, 14 controllati anche prima
dell'arrotondamento.

Prova del 22 dicembre 2026. Chiunque può ripeterla: i comandi sono in fondo. Dal 25 dicembre le righe uguali in ogni
colonna restano nel conto finché il consulente non sceglie di toglierle: per ritrovare questi numeri va scelto «Escludi le copie».

## Cosa abbiamo fatto

1. Aperto DeliR e creato cliente, progetto e processo.
2. Importato il disegno del processo come lo si racconta: ordine, consegna,
   fattura, pagamento ([schermata](../vpt/bench-bpic2019/1-disegno.jpg)).
3. Caricato l'export del gestionale: 19.476 righe, 3.427 righe d'ordine.
4. Letto i risultati **sullo schermo** e confrontati con un calcolo indipendente,
   che non usa codice di DeliR.

DeliR ha riconosciuto da solo separatore, colonne e formato delle date: nessuna
correzione a mano. Dal file caricato ai risultati sono passati meno di 3 secondi di
attesa della macchina; un consulente impiega di più, perché legge.

## Cosa mostra DeliR

| Domanda | Risposta a schermo | Conto indipendente |
|---|---|---|
| Quanti eventi sono buoni? | 19.466; 10 righe doppie escluse e indicate | uguale |
| Quanto dura in media un ordine? | 93 giorni e 9 ore | uguale |
| Entro quando si chiudono 9 ordini su 10? (P90) | 128 giorni e 5 ore | uguale |
| Quanti ordini seguono il disegno? (conformance) | 1.907 su 3.427, il 56% | uguale |
| Quanto dura di solito un ordine con "Sblocca pagamento", che nel disegno non c'è? (mediana) | 105 giorni e 16 ore, contro 84 senza | uguale |
| Quanto passa dalla consegna alla fattura registrata? | di solito 22 giorni e 3 ore, in media 31 giorni e 20 ore | uguale |
| E dalla fattura registrata al pagamento? | di solito 41 giorni e 4 ore, in media 42 giorni e 5 ore | uguale |
| Quanti ordini hanno passi ripetuti? Quali? | 277 su 3.427; "Registra fattura" si ripete in 200 ordini | uguale, passo per passo |
| Quali fornitori sono più lenti? | 22 fornitori a confronto, con durata, ripetizioni e sblocchi | uguale, fornitore per fornitore |
| I giorni in più di "Sblocca pagamento" restano a parità di fornitore? | no, si riducono di più della metà: da 21 giorni a circa zero di solito, da 26 a 11 in media (± 3 giorni, margine al 95%) | uguale |
| E a parità di fornitore e categoria insieme? | di solito quasi 2 giorni in più, in media 13 (± 3 giorni e mezzo) | uguale |
| Il disegno prevede strade che nessuno prende? (precision) | no: tutto quello che permette succede davvero, 1,000 | uguale, anche in PM4Py |
| Quanto i casi rispettano il disegno, in un indice? (fitness) | 0,984 | uguale in PM4Py |
| Le regole del cliente sono rispettate? | 7 regole scritte a parole, sotto | uguale, esito per esito |
| Ci sono ordini ancora aperti alla fine dell'export? | 43, segnalati; il consulente sceglie se toglierli | uguale |
| Quanto durano attesa e lavorazione? | "Non misurabile" | giusto: il file non ha gli orari di inizio |

[Qualità e KPI](../vpt/bench-bpic2019/3-qualita.jpg) ·
[Aderenza al processo](../vpt/bench-bpic2019/4-aderenza.jpg) ·
[Passi fuori dal disegno](../vpt/bench-bpic2019/5-passi-fuori.jpg) ·
[Tempo fra due passi](../vpt/bench-bpic2019/7-fra-due-passi.jpg) ·
[A parità di fornitore](../vpt/bench-bpic2019/8-a-parita-di.jpg) ·
[Fornitori](../vpt/bench-bpic2019/9-fornitori.jpg) ·
[A parità di due colonne](../vpt/bench-bpic2019/18-a-parita-di-due.jpg) ·
[tutti i 187 valori](../vpt/bench-bpic2019/results.json)

I 187 valori: 9 su qualità e tempi, 3 sull'aderenza, 16 sugli 8 passi fuori dal
disegno, 28 sulle regole, 2 sul caso aperto, 41 sui confronti e sugli ordini ancora aperti,
2 sugli ordini recenti, 72 sui file più grandi. Tre dei primi 9 sono risposte "non misurabile" o "non nel log".

Gli ultimi 14 non si leggono a schermo. Lì una durata è tagliata all'ora ("84g"), e
una differenza più piccola non si vedrebbe. Per medie, mediane, P90 e margini
confrontiamo quindi anche i secondi interi, presi dalla funzione che risponde alle
schermate: la differenza è sotto il milionesimo di secondo.

## Le regole del cliente

Il consulente scrive la regola come la direbbe. DeliR la ripete come la controllerà, il consulente
conferma, e il controllo lo fa il codice, caso per caso
([schermata](../vpt/bench-bpic2019/16-regole.jpg)):

| Frase scritta | Violano | Rispettano | Non si può sapere | Non riguarda |
|---|---|---|---|---|
| Non si paga una fattura se la merce non è ancora arrivata | 0 | 3.278 | 0 | 149 |
| Sopra i 1000 euro la fattura si registra solo dopo la consegna | 0 | 892 | 3 | 2.532 |
| Dopo che la fattura è registrata il pagamento deve arrivare entro 60 giorni | 949 | 2.346 | 28 | 104 |
| La consegna si registra al massimo una volta | 150 | 3.129 | 148 | 0 |
| Chi registra la consegna non può essere chi registra la fattura | 0 | 3.323 | 0 | 104 |
| In ogni ordine la fattura deve essere registrata | 0 | 3.323 | 104 | 0 |
| Il prezzo non si modifica mai | 205 | 3.081 | 141 | 0 |

"Non si può sapere" ha sempre un motivo: l'ordine è ancora aperto, oppure il suo valore passa da
sotto a sopra i 1.000 euro durante il caso. Ogni numero apre i suoi ordini, e ogni ordine mostra le
righe del file che provano l'esito ([schermata](../vpt/bench-bpic2019/17-caso-aperto.jpg)).

Le regole le abbiamo scelte noi per la prova: non sono quelle dell'azienda del dataset, e una
violazione qui non è un'accusa.

Le stesse sette regole sul dataset intero, 251.734 ordini: **28 esiti su 28** coincidono
([valori](../vpt/bench-bpic2019/rules-whole.json)). Questi vengono dalla funzione che risponde alle
schermate, non da una lettura dello schermo.

## La simulazione somiglia alla realtà?

Costruita sugli ordini fino a maggio 2018, confrontata con 1.301 ordini partiti da
giugno, mai usati per costruirla ([schermata](../vpt/bench-bpic2019/6-reale-simulato.jpg)):

| | Reale | Simulato |
|---|---|---|
| Durata media | 91 giorni e 4 ore | 94 giorni e 16 ore |
| 9 ordini su 10 entro | 125 giorni e 20 ore | 132 giorni e 14 ore |

È un solo processo e un solo periodo: un buon segno, non una garanzia.

## Con file più grandi

Primi ordini del dataset originale, stesso percorso nelle schermate:

| Ordini | Righe | File | Caricamento | Analisi |
|---|---|---|---|---|
| 10.000 | 79.305 | 6,0 MB | 1,3 s | 1,4 s |
| 25.000 | 179.527 | 13,5 MB | 1,9 s | 2,4 s |
| 50.000 | 340.324 | 25,5 MB | 2,3 s | 3,4 s |
| 251.734 (tutti) | 1.595.923 | 120 MB | 7,9 s | 12,4 s |

**L'intero dataset si carica e si analizza dalle schermate**
([avanzamento](../vpt/bench-bpic2019/12-avanzamento.jpg),
[risultati](../vpt/bench-bpic2019/13-file-intero.jpg)). Nessuna riga si perde in
silenzio: 1.463.175 eventi usati e 132.748 righe doppie escluse e indicate fanno
esattamente le 1.595.923 righe del file.

L'analisi va avanti anche se si chiude la pagina. Cinque prove di fila sul file intero:

| Prova | Caricamento | Analisi | Memoria massima del server |
|---|---|---|---|
| 1 | 8,4 s | 13,2 s | 1,90 GB |
| 2 | 8,4 s | 13,4 s | 1,78 GB |
| 3 | 8,4 s | 12,5 s | 1,82 GB |
| 4 | 8,4 s | 12,4 s | 1,81 GB |
| 5 | 8,3 s | 12,4 s | 1,89 GB |

In questa prova il file si apre dentro lo stesso server, e la memoria è contata tutta insieme; in produzione lo
apre un servizio separato. Le regole non ne chiedono altra.
Una macchina con 4 processori e 15 GB di memoria, browser e server insieme: da un
ufficio il caricamento dipende dalla connessione (il browser comprime i 120 MB in circa 10).

Nel file intero ci sono date sbagliate, la più vecchia del 1948. DeliR segnala i 102
ordini che le contengono e propone il periodo giusto; il consulente decide
([schermata](../vpt/bench-bpic2019/11-date-fuori-periodo.jpg)).

## Un disegno per ogni tipo di acquisto

Il dataset mescola quattro modi di comprare. Un disegno solo li descriverebbe male tutti. Nel passo «Disegno dai dati»
si sceglie la colonna che li distingue, e DeliR crea quattro processi: ognuno con il disegno BPMN 2.0
ricavato dai suoi casi e i suoi dati già collegati. Tutti e quattro in 48 secondi. Poi si correggono nel canvas.

| Tipo di acquisto | Ordini | Seguono il disegno, a schermo | Fitness | Precision |
|---|---|---|---|---|
| [Fattura prima della merce](../vpt/bench-bpic2019/19-disegno-fattura-prima-della-merce.jpg) | 221.010 | 154.679 su 214.913 controllati | 0,986 | 1,000 |
| [Fattura dopo la merce](../vpt/bench-bpic2019/20-disegno-fattura-dopo-la-merce.jpg) | 15.182 | 6.839 su 13.494 controllati | 0,969 | 0,485 |
| [Conto deposito](../vpt/bench-bpic2019/21-disegno-conto-deposito.jpg) | 14.498 | 11.739 su 14.498 | 0,987 | 0,994 |
| [Senza controllo della consegna](../vpt/bench-bpic2019/22-disegno-senza-consegna.jpg) | 1.044 | 1.007 su 1.044 | 1,000 | 0,845 |

- **A schermo si controllano i 2.000 percorsi più frequenti**, e DeliR scrive quanti ordini restano fuori: 6.097 nella prima riga,
  1.688 nella seconda.
- **Verificato con PM4Py su tutti gli ordini**, togliendo quel limite: seguono il disegno 154.688, 7.634, 11.739 e 1.007 ordini,
  gli stessi numeri per DeliR e per PM4Py.
- **Il disegno di questa prova teneva i passi che compaiono in almeno 1 caso su 20**, al massimo 60; oggi il livello consigliato li sceglie sui dati. Gli altri si elencano, con i casi in cui compaiono.
- **La seconda riga è la più debole.** Lì consegne, fatture e pagamenti arrivano in quasi ogni ordine: il disegno
  li permette tutti, e metà delle strade che apre non la prende nessuno. Il numero lo dice; il disegno va corretto con il cliente.

## Ogni consegna ha la sua fattura, e ogni fattura il suo pagamento?

Sui 251.734 ordini interi. DeliR riconosce i documenti dal nome dei passi, toglie quelli annullati e abbina il resto.
Risponde in circa 4 secondi; ogni riga si apre sugli ordini e sulle righe del file.

| | Da consegna a fattura | Da fattura a pagamento |
|---|---|---|
| Ordini con un documento per tipo: un solo abbinamento possibile | 199.998 | 172.908 |
| Ordini con più documenti, tanti quanti: abbinati nell'ordine | 3.482 | 1.521 |
| Il secondo documento è più numeroso | 1.583 | 729 |
| Il secondo c'è, il primo non è nel file | 883 | 384 |
| Il primo è stato annullato, il secondo è rimasto | 125 | 4.687 |
| Il primo c'è, il secondo manca da troppo tempo | 17.945 | 1.887 |
| Il primo c'è, il secondo può ancora arrivare | 5.977 | 26.153 |
| Il secondo è stato annullato | 1.260 | — |
| Il primo documento è più numeroso | 3.867 | 3.448 |

- **Sono segnali, non errori.** Due pagamenti per una fattura possono essere rate; una consegna senza fattura può essere
  un conto deposito. DeliR lo scrive accanto a ogni riga.
- **Questo file non ha il numero di fattura**, quindi nessun abbinamento è certo e DeliR lo dice. Con una colonna che porta
  il numero gli abbinamenti sono certi e si vede la fattura pagata due volte: provato su dati costruiti da noi, non su questi.
- **47 valori su 47 uguali al calcolo indipendente**: [elenco](../vpt/bench-bpic2019/documents-whole.json). Il confronto usa la
  funzione che risponde alla schermata; per ripeterlo: `uv run python -m scripts.documents_reference scala/categorie.csv`.

[Consegne e fatture](../vpt/ux/M5/desktop-8-dataset-intero-consegne.png) ·
[Fatture e pagamenti](../vpt/ux/M5/desktop-9-dataset-intero-pagamenti.png) ·
[Un caso aperto](../vpt/ux/M5/desktop-4-caso-aperto.png)

## Cosa DeliR oggi non fa

- **Non dice la causa.** I 22 giorni in più con "Sblocca pagamento" sono un legame,
  e la schermata lo scrive. A parità di fornitore la differenza
  tipica sparisce e in media ne restano 11 giorni: potrebbero dipendere da altro
  (importo, periodo): il confronto tiene fermi al massimo tre attributi insieme.
- **Non controlla gli importi fra due documenti**, per esempio fattura contro ordine: le regole
  parlano di passi, tempi, persone e valori di una colonna.
- **La frase la legge un modello di linguaggio, e può sbagliare.** Per questo DeliR la ripete e aspetta
  la conferma. Al modello vanno solo la frase e i nomi di passi e colonne.
- **Il risultato dipende da cosa vuol dire "concluso", e lo decide il consulente.** Contando
  anche "Cancella ordine" come finale, gli 11 giorni in media diventano 18. DeliR elenca
  gli altri passi a cui i casi si fermano e chiede.
- **Un passo ripetuto non è per forza uno spreco**: può essere una consegna parziale
  prevista. DeliR conta le ripetizioni; quali sono rilavorazioni lo sa il cliente.
- **Non carica file oltre i limiti di ogni formato**: 1 GB per CSV e XES sulla macchina da 32 GB. Le misure stanno in
  [benchmark-file-grandi.md](benchmark-file-grandi.md).
- **Non misura attese e costi** se l'export non li contiene.

## Cosa non sosteniamo

- **Non è una classifica.** Non abbiamo provato altri strumenti sullo stesso
  percorso, quindi non diciamo di essere migliori di qualcuno.
- **"56%" dipende dal disegno.** Con un altro disegno il numero cambia.
- **La fitness non è identica a PM4Py su ogni disegno possibile.** Su questo processo sì. Su 347
  disegni di prova, quasi tutti casuali, 340 stanno entro 0,001 e gli altri 7 entro 0,005. La precision è uguale su tutti.
- **Il calcolo indipendente lo abbiamo scritto noi.** È nel repository apposta:
  controllatelo, o rifatelo con lo strumento che preferite.

## Ripetere la prova

Accendi DeliR e il motore e crea la demo come in [demo-acquisti.md](demo-acquisti.md),
aggiungendo `--out demo.json` al comando della demo. Poi (se `npm run dev` stampa per
DeliR una porta diversa da 3030, usa quella):

```bash
node scripts/benchmark_bpic2019_screen.mjs --app http://127.0.0.1:3030 --demo demo.json
```

```bash
uv run python scripts/benchmark_bpic2019.py compare
```

Il secondo comando stampa "115 valori su 115 coincidono" ed elenca ogni differenza.
Gli altri 72 richiedono il dataset originale (728 MB, da 4TU):

```bash
uv run python scripts/benchmark_bpic2019.py scale BPI_Challenge_2019.xes scala
```

Poi si ripetono i due comandi sopra aggiungendo `--scale scala`. Le regole sul dataset intero:

```bash
uv run python scripts/benchmark_bpic2019.py rules scala/251734.csv
```

Il primo comando chiede la chiave del modello, per leggere le frasi delle regole.

I disegni per tipo di acquisto: il comando `scale` scrive anche `categorie.csv`. DeliR ricava i disegni, PM4Py
conta i casi che ognuno ammette (in un ambiente a parte; per la seconda categoria servono circa 15 minuti):

```bash
uv run python scripts/pm4py_reference.py export-groups scala/categorie.csv "Tipo di controllo" gruppi.json
```

```bash
uv run --no-project --python 3.12 --with pm4py==2.7.23.18 python scripts/pm4py_reference.py fits gruppi.json --seconds 3600
```

Impronte SHA-256 dei file usati:
`acquisti-imballaggi.csv` `c18f607821412947384427f662123831a6c0cf40f00f94eb963d79359869904a`,
`processo-raccontato.bpmn` `464276a938af451db3536db5c3232a0b7ba134cbb1553923b2b901a28c40d01e`.

Dati: van Dongen, B.F., *BPI Challenge 2019*, 4TU.ResearchData,
doi:10.4121/uuid:d06aff4b-79f0-45e6-8ec8-e19730c248f1, CC BY 4.0. Nomi delle attività
tradotti e un solo tipo di acquisto estratto
([dettagli](../../datasets/bpic2019-demo/ATTRIBUTION.md)).
