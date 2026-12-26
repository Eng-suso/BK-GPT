# Ricerca sulla discovery del comportamento osservato

Programma chiesto da Sohayb il 2026-12-25: almeno 98 su ogni edizione del Process Discovery Contest e oltre lo stato dell'arte, con prove che
un altro può rifare. Regole del voto e delle prove cieche: [`PROTOCOL.md`](./PROTOCOL.md) § 14. Numeri correnti: [`HANDOFF.md`](./HANDOFF.md), BENCH-PDC.

## Stato delle fasi

| Fase | Stato | Dove |
|---|---|---|
| R0 inventario di codice e log | fatto | [`registry.json`](../../datasets/registry.json), qui sotto |
| R1 baseline e divisioni congelate | fatto | commit `2c39c576`, [`bench-pdc/`](./bench-pdc), [`splits.json`](../../datasets/splits.json) |
| R2 log pubblici nuovi | in corso | BPI 2013 completo, scalabilità, cerniere e basi relazionali sono nel manifest; da scaricare e misurare |
| R3 generatore con almeno 1.000 processi e tre famiglie | in corso | alberi di processo più tre famiglie di reti (`generated_nets.py`): automi, ordini parziali, reti con attese e scelte lontane; mancano rumore per tipo, orari e casi interrotti veri |
| R4 analisi degli errori | in corso | registro delle ipotesi |
| R5 letteratura e confronto con altri miner | da fare | |
| R6 miglioramento | in corso | registro delle ipotesi |
| R7 tempi | in corso | |
| R8–R10 congelamento, prova cieca, documenti finali | da fare | |

## Quattro classifiche, mai sommate

| | Che cosa misura | Log |
|---|---|---|
| A | F, positivi, negativi e tempo con la regola del concorso | PDC |
| B | Casi veri ammessi e casi impossibili rifiutati, verità nota | processi generati |
| C | Fitness su casi mai visti, precision, semplicità, tempo, memoria. **Mai i negativi**: nei log reali non ci sono casi sbagliati certi | log reali |
| D | Eventi, oggetti e legami conservati, ordine fra i passi | OCEL |

## Che cosa si può aprire

- **Sviluppo**: si guarda. **Convalida**: si misura, non si guarda dentro. **Finale** e **chiuso**: `fetch_datasets.py` si rifiuta di scaricarli senza
  un motivo scritto, che finisce in [`access_log.jsonl`](../../datasets/access_log.jsonl).
- Limite: il blocco ferma gli errori, non chi vuole aggirarlo. Chi sviluppa e chi valuta oggi sono la stessa sessione; per R9 serve un valutatore separato.
- **Due log chiusi sono stati aperti per errore** il 2026-12-24 e 25 durante lo sviluppo: BPI 2015 Municipality 1 e Road Traffic Fines, sigillati per
  la simulazione (`PROTOCOL.md` §§ 2 e 10). Lette solo le sequenze di attività, non orari o risorse. Non sono più
  prove cieche: li sostituiscono SHP e Techmaster (`PROTOCOL.md` § 15).
- La raccolta di *Review and Benchmark* contiene copie filtrate di quei due log: resta chiusa. Per confrontarsi con i suoi numeri servono i soli log non chiusi.
- Tutto ciò che è stato scelto finora viene dal PDC e dai semi 0–8999: 98 lì non prova che valga altrove.

## Che cosa bisogna battere

Punteggi pubblicati, da E. Verbeek, [ProM 6.15 Xcavator](https://hverbeek.win.tue.nl/prom-6-15-xcavator-plugin-scores-well-on-pdc-data-sets/), letti il
2026-12-25. Fino al 2019 il voto è la quota di casi classificati bene, dal 2020 è F. Le nostre misure sono in `HANDOFF.md`.

| Edizione | Vincitore | Xcavator |
|---|---:|---:|
| 2016 | 96,5 | 89,0 |
| 2017 | **98,5** | 84,0 |
| 2019 | **99,8** | 90,8 |
| 2020 | 76,2 | 89,1 |
| 2021 | 96,2 | **97,8** |
| 2022 | 89,5 | 89,5 |
| 2023 | 84,0 | 92,3 |
| 2024 | 90,9 | 92,9 |
| 2025 | 91,8 | **92,9** |

Il riferimento sul 2025 è quindi 92,9, non il 91,9 di Pyrrhus. I vincitori fino al 2019 erano fatti a mano sui singoli log.

## Consegna al PDC 2027

[Regolamento](https://icpmconference.org/2027/process-discovery-contest/) letto il 2026-12-25: consegna entro l'**8 gennaio 2027**, dati pubblici dal 9.

- Si scrive a Eric Verbeek, che manda il link per caricare: lo può fare solo Sohayb.
- `Discover.bat <log> <modello>`: percorsi senza estensione. Se il modello è solo PNML o BPMN basta questo. Le abitudini non stanno in un disegno, quindi
  serve anche `Classify.bat <prova> <base> <modello> <risultato>`, che scrive `pdc:isPos` su ogni caso. Si gira su Windows.
- 288 log da 1.000 casi, 96 coppie di prova. Un terzo dei log ha errori (20% dei casi: un evento tolto 40%, spostato 20%, copiato 40%); un terzo porta 20 casi
  segnati giusti e 20 segnati sbagliati, che si possono usare. Oltre 10 minuti in media per log la consegna è nulla.
- Si possono consegnare più algoritmi e più configurazioni.

## Registro delle ipotesi

Ogni riga: errore visto, ipotesi, prova su ciò che si può guardare, conferma su ciò che non si è guardato, decisione. «Prima → dopo» è F.

| # | Errore | Ipotesi | Sviluppo | Conferma | Decisione |
|---|---|---|---|---|---|
| H1 | 2025: con rami paralleli un caso strano non spicca | La rarità si legge ramo per ramo | metà A | 2025 intero 98,0 → 98,6 (comprende altre modifiche) | tenuta |
| H2 | Generati con errori e scelte legate: 90,3 | La regola è provata ma si spegne: i casi alterati dell'esame non la violano mai. A pari valore resta, e in un log con errori pochi casi contrari sono errori | semi 4000–4039: 96,2 → 98,4; A 2017: 97,3 → 99,1; A 2021: 98,2 → 98,1 | B 2020: 99,0 → 99,2; B 2021: 98,5 → 98,9; 2016, 2017, 2019 uguali; semi 9000–9059: 98,8 → 98,9 | tenuta, dopo le tre correzioni sotto |
| H2b | come H2 | Tolleranza doppia o quadrupla | A 2021: 97,4 e 95,4 | | scartata |
| H2c | come H2 | A pari valore solo la soglia più severa | A 2017: 97,3, nessun guadagno | | scartata |
| H2d | come H2 | Imparare le combinazioni dai soli casi che il disegno ammette | semi 4000–4039: 96,6 come senza | | scartata: più codice, nessun guadagno |
| H3 | Reti: con errori nel log passano casi sbagliati | Gli errori superano la soglia «mai» delle combinazioni (2%): alzarla a 5, 10, 20% | ordini parziali 96,5 → 96,6 / 96,3 / 96,3; reti 98,4 → 98,5 / 98,5 / 98,2; automi 99,0 → 99,1 / 99,0 / 98,9 | | scartata |
| H4 | Reti e alberi: con doppioni passano casi sbagliati | Distinguere la prima e la seconda volta della stessa attività nelle combinazioni | semi 0–39: alberi 97,9 → 98,5, reti 98,4 → 98,6, altre uguali; PDC metà A: 2016, 2017, 2019 uguali, 2020 98,6 → 98,7, 2021 98,1 → 97,9 | semi 9100–9139: alberi 98,8 → 99,1, ordini parziali 96,2 → 96,3, altre uguali | sospesa: il guadagno sui generati si conferma ma sul PDC è nullo, e imparare passa da 0,6 a 2,0 s sul 2020. Si riprende se costa meno |
| H7 | Test: casi sbagliati contati come giusti | Chi rompe un'abitudine provata vale almeno una correzione | A 2025: +0,02 | | scartata |
| H8 | 2025: in 9 voti sbagliati su 10 il disegno ammette ciò che dipende da passi lontani | Un nodo del percorso si divide in copie quando, secondo la provenienza, un seguito atteso almeno 16 volte non capita mai (`memory_paths.py`) | i 18 log peggiori di A: 96,5 → 97,8 | B 2025, 25 log: 99,07 → **99,66** | **tenuta** |
| H8b | 2020: con le copie passano più casi sbagliati | Ricordare può solo restringere: un passaggio fra copie vale se vale fra i nodi, e le copie nate da errori spariscono | 2020: 99,3 → 99,7; copie da 58 a 36 nodi | 2021: 98,7 → 98,8; 2022: 97,1 → 98,8 | **tenuta** |
| H8c | come H8b | Tenere le copie solo se l'esame interno migliora | B 2025 torna a 99,07: gli alterati cambiano un passo solo e non vedono i legami lontani | | scartata |
| H9 | `pdc2021_0010012`: 30 casi veri rifiutati per 0,003 di vantaggio | Il limite alla sorpresa si tiene solo se supera un errore standard (Breiman, 1984); le regole provate restano | 86,1 → 99,6; 2020 senza la seconda parte perdeva 2 punti su due log | altre uguali | **tenuta** |
| H10 | `pdc_2017_5`: due passi mai insieme (attesi 109 casi) ma combinazioni spente | Alle combinazioni la stessa tolleranza dello 0,3% delle regole | 2017: 97,3 → 97,8 | 2016: 98,4 → 97,8; 2021: 98,8 → 98,5 | scartata |
| H11 | 2021: 40 log con 63 attività, le 3 più rare (4–9% dei casi) fuori dal disegno; un caso vero su quattro rifiutato | Al livello dettagliato il tetto passa da 60 a 100 attività se il processo è regolare (il 95% dei passaggi in non più di 4 coppie per attività: qui 1,4–1,9, in un log irregolare 14, dove impaginare durerebbe minuti) | Metà A (20 log): 80,7 → 96,9; metà B (20): 86,8 → 98,4; 2021 intero 97,3 → 98,5 | Nessuno: gli altri 1.430 log ne hanno al massimo 60 | Tenuta |
| H12 | 2022: con il 20% di errori la ricerca non propone il disegno giusto, che l'esame preferirebbe in 13 log su 16 (metà A) | Si cerca anche senza i casi a un solo errore da un caso 10 volte più frequente (`slips.py`); vince solo se supera l'esame e quello largo | 2022, 384 log con errori: A 97,1 → 97,9, B 98,0 → 98,5; 2022 intero 97,7 → 98,2 | Rapporti 5 e 20 peggiori di 10 (97,7 e 97,1 contro 97,9 su 110 log di A); 34 log peggiorano, 66 migliorano; BPIC 2017 e demo da ricontrollare | Tenuta |

**H2 sul prodotto**, stessi log prima e dopo (`ed738d43` → `9d10bd4d`):

| Edizione | Log | F prima | F dopo | Log peggiori / migliori |
|---|---:|---:|---:|---:|
| 2016, 2019 | 20 | 97,84 e 97,06 | uguali | 0 / 0 |
| 2017 | 10 | 96,14 | 97,25 | 0 / 1 (`pdc_2017_8`) |
| 2020 | 17 | 99,55 | 99,45 | 5 / 0 |
| 2021 | 21 | 98,18 | 97,78 | 4 / 2 |

Il guadagno sul 2017 è un log solo; su 2020 e 2021 calano i positivi. In laboratorio la metà B del 2021 saliva: il laboratorio non basta, si decide
sul prodotto. Prossima prova: capire quali casi veri rifiuta su `pdc2021_1110111`, `_0200111`, `_0201013`, `_1111111`.

**Perché le combinazioni costavano casi veri, e che cosa si è corretto** (2026-12-25):

1. Il limite era scelto su 800 casi e applicato a prove calcolate su 1.000, che sono più alte. Ora è riportato al numero di casi.
2. **I limiti dipendevano dalla fortuna.** I 200 casi tenuti da parte si estraevano una volta sola, dopo averli ordinati per nome. Cambiando solo i nomi
   dei passi, lo stesso log oscillava fino a 4,6 punti (`pdc2021_1110111`: da 94,2 a 98,8). Per questo laboratorio e prodotto, che chiamano i passi in
   modo diverso, non andavano d'accordo. Ora i gruppi da parte sono tre e si giudica sul totale; cinque non aggiungono niente.
3. Un solo caso registrato male su 600 spegneva una regola vera. Nel giudizio vale ora la stessa quota di errori, 0,3%, con cui le regole si imparano.

Laboratorio, F con un gruppo → con tre: metà A 2016 96,7 → 99,3, 2019 95,4 → 96,7, 2021 98,6 → 98,1, altre uguali; metà B 2019 97,0 → 97,4,
2020 99,2 → 99,4, 2021 98,9 → 98,7, altre uguali. **Una differenza sotto mezzo punto su dieci log non è un segnale.**

## Percorsi che ricordano: prima e dopo

Stessi log, stesso esame, F. «Prima» è `aed1e883` misurato sul prodotto; «dopo» è `942ee4bf`, misurato con le stesse funzioni del prodotto, senza server.

| Edizione | Log | Prima | Dopo | P | N |
|---|---:|---:|---:|---:|---:|
| 2016 | 10 | 98,4 | 98,4 | 97,0 | 100,0 |
| 2017 | 10 | 97,3 | 97,3 | 99,0 | 96,0 |
| 2019 | 10 | 97,3 | 97,0 | 97,1 | 97,1 |
| 2020 | 17 | 99,5 | 99,7 | 99,9 | 99,5 |
| 2021 | 21 | 98,6 | 98,8 | 98,8 | 98,8 |
| 2022 | 11 | 97,1 | 98,8 | 98,8 | 98,8 |
| 2025 A, i 18 peggiori | 18 | 96,5 | 97,8 | 97,8 | 97,8 |
| 2025 B, uno su tre | 25 | 99,1 | 99,7 | 99,7 | 99,6 |

Il campione del 2022 deve quasi tutto a un log (`pdc2022_1100014`, 81 → 99). Con attività in comune fra due rami le correzioni si contano ora
esatte quasi sempre (`sharing.py`): prima erano una stima per eccesso.

## Prima misura fuori dalla forma che DeliR sa disegnare

40 processi per famiglia, semi 0–39 (sviluppo), livello dettagliato, algoritmo con H2, 2026-12-25. Un log su due ha il 20% di casi con un errore.

| Famiglia | P | N | F | Log sotto 98 |
|---|---:|---:|---:|---:|
| Automi | 99,1 | 99,1 | 99,0 | 4 |
| Reti con attese e scelte lontane | 99,0 | 97,9 | 98,4 | 13 |
| Ordini parziali | 98,3 | 95,3 | **96,5** | 20 |

Dove si perde: senza doppioni né errori ogni famiglia sta sopra 99; con tutti e due insieme gli ordini parziali scendono a 93,7. L'errore è quasi
sempre un caso sbagliato ammesso, di solito un ordine fra due passi che da solo è normale e diventa sbagliato solo insieme a un terzo.

La metà B è già servita a molte conferme: ogni riuso la rende un po' meno indipendente. La prova che conta è 2023, una volta sola.
