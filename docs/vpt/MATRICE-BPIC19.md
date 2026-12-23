# La matrice BPI Challenge 2019: da qui al verde

Decisione di Sohayb (2026-12-22): la colonna DeliR della matrice competitiva deve
diventare tutta verde.

**Quando una riga è verde:** un consulente ottiene il risultato dalle schermate,
senza codice, e il numero coincide con un calcolo indipendente
(`scripts/benchmark_bpic2019*`). La meta non si abbassa. Ogni funzione vale per
qualsiasi processo: niente è costruito su questo dataset.

## Stato al 2026-12-23, controllato nel codice

| Riga | Stato | Cosa c'è oggi | Cosa la rende verde | Blocco |
|---|---|---|---|---|
| Import su scala completa | verde | 251.734 casi e 1.595.923 righe dalle schermate, in sottofondo e con avanzamento: 1.463.175 eventi usati più 132.748 doppi indicati; 5 prove, 14-18 s di analisi, al massimo 1,7 GB | già raggiunto; dettagli in `bench-bpic2019/` | M2 fatto |
| Modelli per le 4 categorie | verde | il consulente sceglie la colonna e DeliR crea un processo per gruppo: disegno BPMN 2.0 ricavato dai casi, dati già collegati, correggibile nel canvas; 4 disegni dai 251.734 casi in 48 s | già raggiunto; un disegno tiene al massimo 60 passi, gli esclusi si elencano | M4 fatto |
| Conformance checking | verde | 3.427 casi, stessa risposta del calcolo indipendente su ognuno; sulle 4 categorie intere i casi che seguono il disegno (154.688, 7.634, 11.739, 1.007) sono gli stessi contati da PM4Py | già raggiunto; a schermo si controllano i 2.000 percorsi più frequenti e si dichiarano gli esclusi (6.097 e 1.688 casi in due categorie) | M4 fatto |
| Fitness | verde | token-based replay, metodo scritto a schermo; sul processo di acquisto 0,984, uguale a PM4Py | già raggiunto; su 347 reti di prova 340 entro 0,001, le altre 7 al massimo a 0,005 (percorsi silenziosi equivalenti, PM4Py ne sceglie un altro) | M3 fatto |
| Precision | verde | escaping edges, spiegata come "strade previste che nessuno prende"; uguale a PM4Py su 347 reti su 347 | già raggiunto | M3 fatto |
| Tempi di ciclo | verde | durata totale e tempo fra due passi scelti: mediana, media, P90 | già raggiunto; dettagli in `bench-bpic2019/` | M1 fatto |
| Fatture multiple | manca | ripetizioni contate solo come scostamento | ogni consegna, fattura e pagamento associati, oppure "non associabile" con il motivo | M5 |
| Regole di compliance | verde | sei forme di regola scritte a parole o composte con le scelte, rilette e confermate; quattro esiti con il motivo; ogni violazione apre il caso sulla riga che la prova | già raggiunto; 7 regole e 28 esiti uguali al calcolo indipendente, sull'estratto e sui 251.734 casi | M3 fatto |
| Fornitori e rework | verde | gruppi per qualunque colonna del file, passi ripetuti, quota di casi con un passo scelto (anche un annullamento), confronto "a parità di" | già raggiunto | M1 fatto |
| Analisi predittiva | manca | — | sui casi aperti, durata residua con intervallo; batte la media semplice su mesi mai visti | M6 |
| Qualità dei dati | verde | righe doppie, date illeggibili, valori mancanti o in conflitto, date fuori periodo e casi tagliati ai bordi, con la scelta al consulente | già raggiunto | M1 fatto |
| Simulazione To-Be | verde | tre scenari; 91 giorni reali contro 95 simulati su mesi mai usati | già raggiunto sull'estratto; le ipotesi restano dichiarate | — |
| ROI realizzato dal cliente | manca | — | **non si ottiene col codice:** serve un cliente vero, con misura prima e dopo l'intervento | V1 |

Verdi 10, parziali 0, mancanti 3.

## Ordine

1. **M1 Confronti e tempi fra i passi. Fatto il 2026-12-22.** Prima di tutto: gli attributi si importano già, e risponde alla domanda che
   oggi ci smentisce (i 22 giorni dello sblocco, a parità di fornitore, quasi spariscono).
2. **M2 Dataset intero. Fatto il 2026-12-22.** File grandi letti in un processo a parte, in sottofondo, con avanzamento.
3. **M3 Regole, precision e fitness. Fatto il 2026-12-22.** Qui anche due limiti trovati rivedendo i confronti: "a parità di" su più colonne
   insieme, e finali alternativi nell'avviso dei casi tagliati ai bordi.
4. **M4 Un disegno per categoria, ricavato dal log. Fatto il 2026-12-23.**
5. **M5 Consegne, fatture e pagamenti multipli.**
6. **M6 Previsioni.** Ultimo: vale poco se i passi prima non sono solidi.

V1 va in parallelo e non dipende dallo sviluppo: un consulente con un cliente vero.

Ogni blocco è una PR a sé, con gate UX, code review e nuova misura della matrice.

## Cosa non diremo

- Verde vuol dire "DeliR lo sa fare ed è verificato", non "meglio di Celonis": per
  quello serve lo stesso lavoro fatto su entrambi i prodotti.
- Nessun risparmio simulato presentato come ottenuto.
