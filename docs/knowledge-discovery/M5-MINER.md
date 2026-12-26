# KD-M5: il miner dei log, esteso ai racconti

Stato al 2026-12-26: **chiusa**. Le domande sulle diramazioni sono nel prodotto; la struttura decisa dal miner no: il disegno passa di lì in KD-M9.

## In breve

- `backend/eventlog/told.py` dà ai racconti la stessa struttura dei log: stessi tagli (`alternatives`, `in_order`), stessi blocchi (`Block`, `tidy`), stesso
  disegno (`drawing.plan_of`). Non è un secondo miner. `discovery.py` non è cambiato, quindi i disegni dai log restano identici.
- **Rispetta ciò che le fonti dicono.** Su 159 relazioni fra attività ne rispetta 142, non ne nega nessuna, e 17 stanno in un pezzo indivisibile. Il miner dei
  log, con lo stesso racconto, ne nega 14 e non sa dirne 37.
- **Rispetto al prodotto di oggi** le scelte e i paralleli sono più giusti (differenza provata su sviluppo e convalida) e i disegni solidi salgono da 26 a 38 su
  42. Attività e ordine non cambiano.
- **Non supera lo stato dell'arte**: ProMoAI resta avanti su attività e ordine. Il limite è ciò che si estrae dal testo, non chi lo mette in ordine.

## Come decide

| Domanda | Risposta |
| --- | --- |
| Che cosa viene dopo | le relazioni `precedes` di KD-M4; eventi e decisioni sono punti del percorso, e alla fine si tolgono |
| Una freccia che salta un passo | è una scorciatoia solo se ha una condizione: «prima di» non vuol dire «subito prima» |
| Scelta o insieme | lo dice la prova (`exclusive`, `parallel`), non una frequenza; e deve parlare di ogni coppia di rami |
| Nessuna prova, o prove opposte | si disegna un'ipotesi e la si mette in `Told.open`: diventa una domanda. L'ipotesi è «scelta» se un ramo ha una condizione, «insieme» se no |
| Un ritorno | apre un giro; ciò che si fa solo per tornare indietro è il suo rifacimento. Giri e scorciatoie che il disegno non può contenere finiscono in `Told.undrawn` |
| Pezzi che nessuna relazione unisce | li unisce un percorso raccontato, se c'è; mai contro una relazione |
| Un pezzo che nessun taglio divide | si disegna com'è raccontato, freccia per freccia, e si chiede dove la prova non dice «scelta» |
| Una relazione contraddetta | non entra nel disegno: la contraddizione resta nelle prove (la riconciliazione è KD-M6) |

## Gli esperimenti

Stessi 42 piani congelati di PMo (31 di sviluppo A, 11 di convalida B), stesso compilatore, cambia solo chi decide la struttura. F1, A / B.

| Motore | Ordine | Tipo di gateway | Giri | Solidi | Relazioni negate |
| --- | --- | --- | --- | --- | --- |
| `oggi`: il piano com'è | 0,27 / 0,27 | 0,21 / 0,18 | 0,39 / 0,29 | 18 / 8 | – |
| `casi`: miner dei log senza estensione | 0,27 / 0,22 | 0,27 / 0,23 | 0,39 / 0,23 | 31 / 11 | 12 / 2 |
| `frequenze`: con quote inventate (controllo) | 0,27 / 0,22 | 0,27 / 0,21 | 0,37 / 0,23 | 31 / 11 | 12 / 2 |
| `percorsi`: solo percorsi parziali | 0,19 / 0,19 | 0,10 / 0,09 | 0,07 / 0,00 | 31 / 11 | 23 / 8 |
| `vincoli`: miner esteso | 0,27 / 0,26 | 0,29 / 0,25 | 0,42 / 0,24 | 28 / 8 | 0 / 0 |
| `vincoli+percorsi` | 0,28 / 0,26 | 0,30 / 0,25 | 0,42 / 0,24 | 30 / 8 | 0 / 0 |
| ProMoAI (altro estrattore) | 0,47 / 0,34 | 0,47 / 0,46 | 0,54 / 0,44 | 30 / 10 | – |

Che cosa dicono:

- **Vincoli contro oggi**: tipo di gateway +0,08 su A e +0,08 su B, ruolo +0,10 e +0,10: provate. Il resto non è provato in nessun verso.
- **Vincoli contro miner dei log**: giri migliori in modo provato su A (+0,16), il resto alla pari; il miner dei log ha più disegni solidi (42 contro 38). Il guadagno è la fedeltà alle fonti.
- **Le quote inventate non servono**: nessun miglioramento provato. Restano fuori dal prodotto.
- **I percorsi parziali da soli non bastano**: provato su ordine e gateway. Insieme ai vincoli aiutano solo dove il racconto è spezzato (5 processi su 42).
- **Contraddizioni**: in PMo ce ne sono 2, ogni processo ha una sola fonte. Il comportamento è coperto da test, l'effetto **non è misurabile qui**: serve KD-M6.
- **Separare estrazione, ricongiungimento e miner**: a parità di estrazione l'ordine resta fra 0,22 e 0,28 con quasi ogni motore. ProMoAI, che estrae da sé,
  arriva a 0,47 su A. Da qui la scelta di lavorare sull'estrazione (terza passata di KD-M4).

Il controllo sulle relazioni negate non usa il riferimento: `evidence_kept` in `tests/evals/kdb/diagnosis.py`, numeri in `results/diagnosi.json`.

**Onestà sulla misura.** Il miner è stato corretto guardando i casi di A. Di B si sono visti solo i totali, più volte durante il lavoro: B non è una prova
indipendente. Quella è C, ancora sigillata.

## Difetti trovati lungo la strada

- Nel disegno per fasi un'uscita lontana sembrava un giro: due fasi si incontravano dentro la prima. Corretto in `backend/bpmn/phases.py`, vale per ogni disegno.
- Gli esiti di una scelta non si escludevano se il primo elemento era un evento o un'altra decisione. Corretto in `backend/behaviour/described.py`.

- La prima stesura perdeva attività o si fermava su racconti contorti (giri incrociati, processi che non finiscono mai). Trovato in revisione con migliaia di
  racconti a caso; un test ora ne prova 600 a ogni giro. La causa comune: attraversava decisioni ed eventi invece di tenerli nel percorso.

## Che cosa dice la letteratura

- **IMr** (Norouzifar, Dees, van der Aalst, arXiv 2408.17326): parte da un log e scarta i tagli che violano una regola dichiarata. È lo stesso principio di qui:
  un taglio non può negare ciò che è detto. Noi però non abbiamo un log da cui proporre i tagli: li propongono le relazioni stesse.
- **IMr guidato da un LLM** (arXiv 2510.07161, 2408.17316): il modello linguistico estrae le regole dal testo di un esperto; il log resta necessario.
- **Rule-guided Process Discovery** (doi 10.1016/j.datak.2025.102508): **non letto**. Crossref dà solo la scheda, senza riassunto; il testo sta sul sito dell'editore, non raggiungibile, e il
  deposito RWTH chiede una verifica anti-robot. È degli stessi autori di IMr, che abbiamo letto.

## Regola per chiudere

Scritta il 2026-12-26, dopo la prima misura e prima delle prossime:

1. zero relazioni negate su A e B;
2. gateway meglio di oggi in modo provato su A e B, e niente che peggiori in modo provato;
3. nessun disegno non solido per colpa della struttura;
4. le diramazioni senza prova arrivano al consulente come domande, in parole sue;
5. i disegni dai log restano identici.

Valgono tutte e cinque:

- **1, 2 e 5**: tabella qui sopra e `results/diagnosi.json`; `discovery.py` non è cambiato.
- **3**: i 4 disegni non solidi hanno la stessa causa. La fonte nomina un'eccezione e non dice come si gestisce: il lavoro si ferma lì, e l'incontro dei rami
  aspetta. Tolte quelle eccezioni, i disegni solidi sono 42 su 42 (31 + 11). Che cosa succede dopo lo può dire solo una persona: non si inventa.
- **4**: `backend/agents/plan_branchings.py`. Da un passaggio partono più strade e nessuna decisione le spiega: il consulente legge «Emettere l'ordine»: che cosa
  succede dopo?, con le alternative *una sola*, *tutte nello stesso periodo*, *una o più*, oppure *si passa sempre a …* quando una strada porta all'altra.
  La risposta diventa una decisione del piano, cambia il disegno e resta anche quando il piano si rifà dalle fonti. Correggerla dà lo stesso disegno che darla
  subito (3.555 risposte su piani a caso). Chi parte insieme si aspetta dove le strade si ritrovano. Da 0 a 3 domande su otto piani normali,
  21 su quello da dieci interviste e 176 passaggi. Un modello già disegnato altrove non viene interrogato. Schermate: `docs/vpt/ux/kd-m5/`.
- **Chi fa che cosa** (`branching_judge.py`): l'algoritmo trova il punto e scrive la risposta nel disegno. Il modello rilegge le fonti: se una lo dice, il disegno
  si divide senza chiedere, ma solo se la frase citata c'è davvero. Altrimenti scrive la domanda con le parole di quel lavoro, e capisce anche una risposta
  scritta liberamente. Una chiamata per piano, solo se ci sono punti aperti. Senza modello restano le parole fisse.
- **Provato con il modello vero** (`gpt-6-luna`, 26/12, circa 92.000 token): 16 punti aperti in 8 piani, 5 di interviste e 3 del gruppo di sviluppo A.

  | | Detti dalle fonti | Citazione non trovata | Da chiedere |
  | --- | --- | --- | --- |
  | Prime istruzioni | 1 | 2 | 13 |
  | Istruzioni riscritte | 13 | 0 | 3 |

  Le istruzioni sono state riscritte guardando questi stessi 16 punti: non è una prova indipendente. Riletti a mano, dei 13 nessuno contraddice la fonte e 2 sono
  discutibili. Risposte libere: 8 su 10 lette come atteso; le altre 2 non cambiano il disegno. Se la risposta giusta è «prima una, poi l'altra» resta scritta e
  basta: il disegno non ha ancora modo di riceverla.
- **Limite noto**: se le frecce non coprono tutto il piano, il disegno segue i percorsi. Lì non si chiede degli eventi, e 1 risposta su 32 dei piani normali perde
  ancora una strada nel disegno. Sul piano da 176 passaggi il conto non è affidabile: il disegno è spezzato in fasi.

## La scelta fra più candidati: provata, non tenuta

Tre candidati per processo (`vincoli+percorsi`, `vincoli`, `casi`), scelti in ordine per relazioni confermate negate, relazioni negate o perse, relazioni
rispettate, ordini che nessuno ha detto, complessità. Differenze rispetto a `vincoli+percorsi`:

| | Ordine | Tipo di gateway | Giri | Solidi |
| --- | --- | --- | --- | --- |
| A | −0,00 | −0,00 | −0,04 | 28 invece di 30 |
| B | +0,00 | +0,00 | 0,00 | 9 invece di 8 |

Nessuna differenza è provata. In 34 processi su 42 vince comunque `vincoli+percorsi`. Scegliere fra varianti dello stesso racconto non aggiunge conoscenza, quindi
non c'è codice nuovo da mantenere. Si riapre se KD-M6 porta letture davvero diverse dello stesso processo.

## Come si rifà

`python -m scripts.benchmark_kdb baselines --datasets pmo --engine vincoli+percorsi` per un motore, `… diagnose` per le relazioni rispettate.
