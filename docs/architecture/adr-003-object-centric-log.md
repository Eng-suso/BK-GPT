# ADR-003: il log a oggetti

Data: 24 dicembre 2026
Stato: **confermata** con OC-M1 (24 dicembre 2026), con le precisazioni di § «Che cosa ha precisato OC-M1». Le decisioni si cambiano qui, non nel codice.

## In breve

- DeliR passa da «ogni evento ha un caso» a «ogni evento tocca uno o più oggetti». Il caso resta: è la vista del log dal punto di
  vista di un tipo di oggetto.
- Esiste **un solo modello canonico**. I motori di oggi non si riscrivono: ricevono la vista di un tipo di oggetto.
- Il file caricato resta la verità. Il log a oggetti si ricostruisce dal file e dalle scelte del consulente, come oggi.
- In Postgres vanno le decisioni e i conteggi, non una riga per evento.

## Perché

Con un caso solo si perde informazione, misurata su cinque log ([`CORE-OC-BENCHMARK.md`](../vpt/CORE-OC-BENCHMARK.md) § 3). Due esempi:

- ordini cliente, visti per ordine: 14.442 eventi su 21.008 spariscono, perché riguardano solo articoli o pacchi;
- gli stessi dati visti per articolo: 39.927 righe in più, e ogni somma le conterebbe più volte.

## D1. Un modello canonico, compatibile con OCEL 2.0

Evento, oggetto, tipo di evento, tipo di oggetto, legame evento-oggetto e oggetto-oggetto con ruolo, attributi degli oggetti nel tempo.
Il modello di OCEL 2.0 basta per quasi tutto. DeliR aggiunge tre cose che lo standard non ha:

| Aggiunta | Perché | All'esportazione OCEL 2.0 |
| --- | --- | --- |
| periodo di validità sui legami fra oggetti | nella tabella `object_object` dello standard non c'è una data; BPI 2027 la consegna in un file a parte | il legame resta, le date vanno in un file accanto e l'esportazione lo dice |
| certezza del legame: scritto nel file, dedotto, ambiguo, non determinabile | un legame dedotto non si mostra mai come certo | si esportano i legami scritti e quelli confermati |
| prova: file, riga, colonna, frase dell'intervista | ogni legame si deve poter ricondurre alla fonte | file accanto |

Un evento con più oggetti è **un evento solo** con più legami. Nessuna copia nel modello.

## D2. I motori leggono una proiezione

`project(tipo di oggetto) -> EventLog` produce la vista di oggi: un caso per oggetto di quel tipo. Con la vista arrivano sempre tre conteggi:
eventi lasciati fuori, eventi presenti in più casi, casi che mescolano storie separate. L'evento conserva la sua identità, così chi somma
conta ogni evento una volta sola.

Oggi i motori hanno **due** dipendenze dal caso, non una:

1. `event.case_id` e `EventLog.cases()`;
2. la riga del file: diagnosi, documenti, regole, confronti e dettaglio del caso leggono la cella `table.rows[event.source_row - 2]`.

La proiezione deve quindi fornire anche le colonne. In OC-M1 la lettura della cella passa da un punto solo; altrimenti
i motori funzionerebbero solo con i file CSV e XES.

Un log CSV o XES è il caso più semplice: un tipo di oggetto, un oggetto per caso. La sua proiezione deve dare **le stesse risposte di oggi**,
e lo si controlla con la baseline congelata.

## D3. In Postgres le decisioni, non gli eventi

Prova del 24 dicembre 2026, Postgres 16 della macchina di test, dimensioni di BPI 2019 a oggetti (1.595.923 eventi, 330.685 oggetti,
5.984.602 legami), valori generati, tabelle senza WAL:

| | Una riga per evento, oggetto e legame | File e scelte, come oggi |
| --- | --- | --- |
| Spazio per un log | 1.127 MB, indici compresi | il file: 88 MB compresso |
| Scrittura | 16 s in SQL puro, senza lettura del file | nessuna |
| Rischio | due verità: file e tabelle possono divergere | rilettura quando il log non è in memoria |

Si salvano, con `tenant_id` e RLS come la migrazione `0047`: tipi, ruoli, conteggi, legami confermati o rifiutati dal consulente, regole di
collegamento, versione della lettura. Gli eventi si ricostruiscono nel processo di calcolo (`workbench.py`), che tiene l'ultimo log.

Si torna su questa decisione se una di queste misure lo chiede: riapertura di un log grande oltre 60 s in OC-M2, o dati incrementali che non
stanno in un file per consegna. La rilettura oggi costa 65 s per BPI 2017 intero: il limite è già vicino, e OC-M2 lo deve misurare per primo.

## D4. Il log appartiene al cliente, le viste ai processi

Oggi un log sta sotto un processo (`workspace_event_logs.process_id`). Un log a oggetti ne copre diversi: ordini, consegne e pagamenti sono
processi distinti. Il log a oggetti si lega al progetto, e ogni processo indica il tipo di oggetto da cui guarda. I log già caricati non si
spostano: hanno un processo e un tipo di oggetto.

## D5. Knowledge Graph: concetti, non istanze

Tipi di oggetto, cardinalità dichiarate e cicli di vita detti nelle interviste diventano concetti in `kg_entity` e `kg_relation`, con la frase che
li prova. Gli oggetti del log (l'ordine 4507000339) non entrano nel grafo: sono milioni e sono dati, non conoscenza. Dichiarato e osservato
restano separati e si confrontano.

## Che cosa ha precisato OC-M1

- Il codice è `backend/eventlog/objects.py`: `object_log` controlla i riferimenti e conta quelli che non tornano, `project` dà la vista con la sua
  perdita, `cardinalities` conta i legami scritti fra oggetti. CSV e XES passano tutti da lì.
- **L'identità di un evento è la sua riga nel file.** La cella si legge da `Table.cell`: nessun motore calcola più la posizione da solo.
- **Gli oggetti di una riga li indica il consulente**, colonna per colonna. DeliR non li deduce e non li propone.
- **Due oggetti sulla stessa riga non sono un legame fra loro.** Un ordine e un fornitore che compaiono insieme non bastano per dire che uno
  appartiene all'altro. Per questo la tabella dei legami confermati nasce in OC-M3, con chi la riempie: vuota non proverebbe niente.
- In Postgres c'è `workspace_event_log_object_types`: tipi, colonne e conteggi di ogni log. I singoli oggetti si rileggono dal file (D3).
- Indicare altri oggetti non cambia la vista per caso, salvo i doppioni: due righe uguali su fatture diverse non sono più la stessa cosa.

## Che cosa ha precisato OC-M2

- **D3 resta.** Il log a oggetti più grande che si può caricare (150.283 eventi, 156,6 MB, una parte di BPI 2017): dopo il riavvio del server i
  risultati salvati si rivedono subito, la prima domanda che rilegge il file costa 15,7 s e la seconda 1,0 s. Il limite era 60 s.
- **D4 fatto senza spostare i log.** Un log caricato in un processo si usa negli altri dello stesso progetto, ognuno con il suo punto di vista. Il
  file si copia dentro Postgres: cancellare il log in un processo non lo toglie agli altri. Costa spazio in più.
- **Più tabelle collegate si conservano com'erano**, con le scelte del consulente. Il log si ricostruisce a ogni lettura; cambiare un collegamento
  crea un log nuovo e lascia quello di prima con le sue analisi. Un codice scritto in una colonna è un legame perché lo dice il consulente.
- **Un'attività sospesa ha due tempi**, lavoro e sospensione. Il significato di ogni stato si può cambiare; uno sconosciuto resta fuori e si conta.
- **Un processo creato da un gruppo ha il suo file OCEL**, che per le tabelle collegate pesa circa 12 volte tanto. Oltre 200 MB non si crea.

## Alternative scartate

| Alternativa | Perché no |
| --- | --- |
| Motori nuovi accanto a quelli di oggi | due risposte alla stessa domanda, due manutenzioni |
| Aggiungere a `CanonicalEvent` un elenco di casi | l'evento si duplica in ogni motore che raggruppa; le somme sbagliano senza avviso |
| PM4Py nel prodotto | licenza AGPL; resta come riferimento indipendente fuori dal prodotto, come già per la conformità |
| Database a grafo per gli eventi | Neo4j oggi è una proiezione ricostruibile di Postgres; una terza copia degli eventi non serve a nessuna domanda della roadmap |

## Conseguenze

- `workspace_event_logs` guadagna una versione della lettura; nessuna tabella di oggi si elimina in OC-M1.
- Lo script che appiattiva due OCEL a mano, e metteva sul primo ordine una fattura che ne copre più d'uno, è eliminato in OC-M2: c'è la proiezione.
- `documents.py` riconosce i documenti da parole come «fattura» e «goods»: un suggerimento scritto nel motore. Passa alla configurazione in OC-M3.
