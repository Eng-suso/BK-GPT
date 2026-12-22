# DeliR alla prova su dati pubblici: BPI Challenge 2019

**In una frase:** abbiamo usato DeliR come lo userebbe un consulente, dalle
schermate, su acquisti veri e pubblici. Abbiamo poi rifatto i conti da zero con un
altro programma. **145 valori su 145 coincidono**: 131 letti a schermo, 14 controllati anche prima
dell'arrotondamento.

Prova del 22 dicembre 2026. Chiunque può ripeterla: i comandi sono in fondo.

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
| Ci sono ordini ancora aperti alla fine dell'export? | 48, segnalati; il consulente sceglie se toglierli | uguale |
| Quanto durano attesa e lavorazione? | "Non misurabile" | giusto: il file non ha gli orari di inizio |

[Qualità e KPI](../vpt/bench-bpic2019/3-qualita.jpg) ·
[Aderenza al processo](../vpt/bench-bpic2019/4-aderenza.jpg) ·
[Passi fuori dal disegno](../vpt/bench-bpic2019/5-passi-fuori.jpg) ·
[Tempo fra due passi](../vpt/bench-bpic2019/7-fra-due-passi.jpg) ·
[A parità di fornitore](../vpt/bench-bpic2019/8-a-parita-di.jpg) ·
[Fornitori](../vpt/bench-bpic2019/9-fornitori.jpg) ·
[tutti i 145 valori](../vpt/bench-bpic2019/results.json)

I 145 valori: 9 su qualità e tempi, 1 sull'aderenza, 16 sugli 8 passi fuori dal
disegno, 40 sui confronti e sugli ordini ancora aperti, 2 sugli ordini recenti,
63 sui file più grandi. Tre dei primi 9 sono risposte "non misurabile" o "non nel log".

Gli ultimi 14 non si leggono a schermo. Lì una durata è tagliata all'ora ("84g"), e
una differenza più piccola non si vedrebbe. Per medie, mediane, P90 e margini
confrontiamo quindi anche i secondi interi, presi dalla funzione che risponde alle
schermate: la differenza è sotto il milionesimo di secondo.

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
| 25.000 | 179.527 | 13,5 MB | 2,8 s | 2,4 s |
| 50.000 | 340.324 | 25,5 MB | 4,0 s | 3,4 s |
| 251.734 (tutti) | 1.595.923 | 120 MB | 10,8 s | 16,5 s |

**L'intero dataset si carica e si analizza dalle schermate**
([avanzamento](../vpt/bench-bpic2019/12-avanzamento.jpg),
[risultati](../vpt/bench-bpic2019/13-file-intero.jpg)). Nessuna riga si perde in
silenzio: 1.463.175 eventi usati e 132.748 righe doppie escluse e indicate fanno
esattamente le 1.595.923 righe del file.

L'analisi va avanti anche se si chiude la pagina. Cinque prove di fila sul file intero:

| Prova | Caricamento | Analisi | Memoria massima del server |
|---|---|---|---|
| 1 | 10,4 s | 17,3 s | 1,67 GB |
| 2 | 11,4 s | 17,5 s | 1,66 GB |
| 3 | 11,4 s | 14,5 s | 1,70 GB |
| 4 | 12,5 s | 16,5 s | 1,63 GB |
| 5 | 11,5 s | 14,5 s | 1,65 GB |

Il file lo apre un servizio separato, come in produzione: usa fino a 0,4 GB in più, contati a parte.
Una macchina con 4 processori e 15 GB di memoria, browser e server insieme: da un
ufficio il caricamento dipende dalla connessione (il browser comprime i 120 MB in circa 10).

Nel file intero ci sono date sbagliate, la più vecchia del 1948. DeliR segnala i 102
ordini che le contengono e propone il periodo giusto; il consulente decide
([schermata](../vpt/bench-bpic2019/11-date-fuori-periodo.jpg)).

## Cosa DeliR oggi non fa

- **Non dice la causa.** I 22 giorni in più con "Sblocca pagamento" sono un legame,
  e la schermata lo scrive. A parità di fornitore la differenza
  tipica sparisce e in media ne restano 11 giorni: potrebbero dipendere da altro
  (importo, periodo): il confronto tiene fermo un solo attributo alla volta.
- **Il risultato dipende da cosa vuol dire "concluso", e lo decide il consulente.** Contando
  anche "Cancella ordine" come finale, gli 11 giorni in media diventano 18. DeliR elenca
  gli altri passi a cui i casi si fermano e chiede.
- **Un passo ripetuto non è per forza uno spreco**: può essere una consegna parziale
  prevista. DeliR conta le ripetizioni; quali sono rilavorazioni lo sa il cliente.
- **Non carica CSV oltre 200 MB, XES oltre 25 MB**, né Excel.
- **Non misura attese e costi** se l'export non li contiene.

## Cosa non sosteniamo

- **Non è una classifica.** Non abbiamo provato altri strumenti sullo stesso
  percorso, quindi non diciamo di essere migliori di qualcuno.
- **"56%" dipende dal disegno.** Con un altro disegno il numero cambia.
- **L'indice tecnico di fitness non coincide con PM4Py**: 0,986 contro 0,974. I due
  programmi contano passaggi diversi del disegno. I casi che lo seguono sono invece
  gli stessi 1.907.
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

Il secondo comando stampa "82 valori su 82 coincidono" ed elenca ogni differenza.
Gli altri 63 richiedono il dataset originale (728 MB, da 4TU):

```bash
uv run python scripts/benchmark_bpic2019.py scale BPI_Challenge_2019.xes scala
```

Poi si ripetono i due comandi sopra aggiungendo `--scale scala`.

Impronte SHA-256 dei file usati:
`acquisti-imballaggi.csv` `c18f607821412947384427f662123831a6c0cf40f00f94eb963d79359869904a`,
`processo-raccontato.bpmn` `464276a938af451db3536db5c3232a0b7ba134cbb1553923b2b901a28c40d01e`.

Dati: van Dongen, B.F., *BPI Challenge 2019*, 4TU.ResearchData,
doi:10.4121/uuid:d06aff4b-79f0-45e6-8ec8-e19730c248f1, CC BY 4.0. Nomi delle attività
tradotti e un solo tipo di acquisto estratto
([dettagli](../../datasets/bpic2019-demo/ATTRIBUTION.md)).
