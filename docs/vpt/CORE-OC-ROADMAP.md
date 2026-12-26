# Object-Centric: roadmap OC-M0…M12

Direzione di Sohayb, 2026-12-24: DeliR passa da un caso solo per processo a processi fatti di oggetti collegati (1:1, 1:N, N:1, N:M).
Si fa evolvere il prodotto che c'è. Il caso resta una vista utilizzabile. L'obiettivo non è vincere una challenge, è un motore generale.

Continua [`CORE-ROADMAP.md`](./CORE-ROADMAP.md). Com'è fatto: [`CORE-OC-ARCHITECTURE.md`](./CORE-OC-ARCHITECTURE.md). Come ci si arriva:
[`CORE-OC-MIGRATION.md`](./CORE-OC-MIGRATION.md). Numeri: [`CORE-OC-BENCHMARK.md`](./CORE-OC-BENCHMARK.md). Prove:
[`CORE-OC-TEST-MATRIX.md`](./CORE-OC-TEST-MATRIX.md).

## Regole

- Un modello canonico solo; nessun motore duplicato; il percorso sostituito si elimina.
- Nessun algoritmo per una challenge, nessuna parola di dominio nel motore.
- Dichiarato, osservato, dedotto e simulato restano distinti. Nessun legame, causa, durata o importo inventato.
- Ogni funzione si raggiunge dal prodotto. Isolamento per cliente, fonti, ripetibilità e sicurezza a ogni passo.
- Un algoritmo che funziona da solo non chiude una milestone.

## Stato

| Milestone | Fatta quando | Dati di prova | Stato |
| --- | --- | --- | --- |
| **OC-M0** Audit e baseline | ogni componente classificato; risposte di oggi congelate e ricontrollabili | BPI 2017, BPI 2019, PDC | fatta |
| **OC-M1** Modello canonico | integrità dei riferimenti, cardinalità giuste, nessuna perdita silenziosa, stesse risposte sulle proiezioni equivalenti | baseline di M0 | fatta |
| **OC-M2** Importazione | OCEL 2.0 JSON, XML, SQLite validati contro lo standard in entrata e uscita; più tabelle collegate; ciclo di vita intero; conteggi uguali al riferimento; dal browser al database | Order Management, BPI 2017, BPI 2019, Camunda Modeler | fatta |
| **OC-M3** Entità e legami | precisione, richiamo e F1 su verità nota; nessun legame ambiguo mostrato come certo | Order Management, P2P | fatta |
| **OC-M4** Interviste e Knowledge Graph | tipi, cardinalità dichiarate e regole con la frase che le prova; contraddizioni col log visibili | casi sintetici con verità a parte, poi un consulente | costruita; restano la misura con il modello vero (limite di spesa OpenAI) e la prova con un consulente |
| **OC-M5** Disegno a oggetti | un disegno per tipo, interazioni e sincronizzazioni; nessun BPMN unico forzato; nessuna regressione | tutti | fatta 2026-12-25 |
| **OC-M6** Conformità a oggetti | regole di cardinalità, tempo, sincronizzazione, stati incompatibili e separazione dei compiti, fino all'evento e alla fonte; le 16 di BPI 2019 intatte | BPI 2019, P2P | fatta 2026-12-25 |
| **OC-M7** Tempi a oggetti, cambiamenti nel tempo | tempi per tipo, sincronizzazione e attesa fra oggetti, ogni evento contato una volta; verificati con SQL o un altro programma. Più i criteri 7.a–7.c | Order Management, Camunda | fatto 2026-12-26: tempi (1–10), poi cambiamenti, periodi ed esecutori (11–16, 7.a–7.c) |
| **OC-M8** Anomalie e cause possibili | associazione separata da causa; tasso di falsi allarmi misurato; dieci criteri sotto | dati con anomalie note | fatto 2026-12-26 |
| **OC-M9** Simulazione a oggetti | confronto fra Prosimos e SimOC; il motore cambia solo con prove | Order Management | da fare |
| **OC-M10** Previsioni (riprende CORE-M9) | dati senza fughe, addestramento, validazione e prova separati; MAE, RMSE, F1, PR-AUC, calibrazione, tempo. Più i criteri 10.a–10.c | BPI 2027 parte senza fughe | da fare |
| **OC-M11** Impatto economico (riprende CORE-M10 e M11) | totali che quadrano, nessun doppio conteggio | BPI 2019, P2P | da fare; parte dalla PR #305 |
| **OC-M12** Prova finale | configurazione congelata, poi Kubernetes; carico, isolamento, desktop e mobile, prova con un consulente. Più i criteri 12.a–12.c | tutti, più l'holdout | da fare |

## Copertura della BPI Challenge 2027 (Sohayb, 2026-12-25)

Fonte: [quesiti ufficiali](https://github.com/Romainkul/BPIC2027/blob/main/CHALLENGE_DRAFT.md), una bozza: si rilegge prima di chiudere ogni milestone
della tabella. Nessuna milestone in più: si estendono i criteri di quelle che ci sono.

| Quesito | Milestone |
| --- | --- |
| Analisi descrittiva | OC-M1, M2, M3, M7 |
| Process discovery | OC-M5 |
| Conformance checking | OC-M6 |
| Concept drift | OC-M7, esteso |
| Process model forecasting | OC-M10, esteso |
| Predictive process monitoring | OC-M10 |
| Validazione su Kubernetes | OC-M12, esteso |
| Simulazione e impatto economico | OC-M9, M11: valore aggiuntivo, la challenge non li chiede |

**OC-M7, in più**

- 7.a **Concept drift**: quando il processo è cambiato e che cosa è cambiato (attività, passaggi, tempi, oggetti collegati). Punti di cambiamento
  confrontati con log a cambiamento noto; falsi allarmi misurati su log che non cambiano.
- 7.b **Confronti temporali**: due periodi scelti dal consulente, o prima e dopo un cambiamento trovato, con le differenze che i numeri sostengono e
  quelle che possono essere solo il caso.
- 7.c **Lavoro di persone, bot e AI**: volumi, attività, tempi e passaggi di mano per tipo di esecutore, e come cambiano nel tempo. Il tipo viene dai
  dati o dal consulente; se nessuno dei due lo dice resta «non determinato».

**OC-M10, in più**

- 10.a **Previsione del processo complessivo**: come sarà il modello nei prossimi periodi (attività, passaggi e loro frequenza), non solo il singolo caso.
- 10.b Confrontata con previsioni semplici (tutto come l'ultimo periodo, media, stagionalità) su periodi mai visti. Se non le batte, si dice.
- 10.c Il periodo di prova viene sempre dopo quello di addestramento; un cambiamento trovato in OC-M7 si dichiara accanto alla previsione.

**OC-M12, in più**

- 12.a **Confronto scientifico Camunda e Kubernetes**: stesse domande, stesse misure e stessa configurazione sui due progetti, con incertezza e limiti.
  Kubernetes resta chiuso finché la configurazione non è congelata.
- 12.b **Riproducibilità**: da un log scaricato ai numeri del report con un comando solo, versioni e semi fissati, impronte dei file, e una seconda
  esecuzione da zero che dà gli stessi numeri.
- 12.c **Report per la competizione**: ogni quesito con risposta, metodo, prova e limiti; ogni numero rimanda allo script che lo produce.

Il **Process Discovery Contest** resta sul suo filone (`BENCH-PDC` nel piano): chiudere OC-M12 non sostituisce la validazione del miner per quella gara.
Le due roadmap insieme coprono i quesiti delle due challenge; il piazzamento dipende dalla qualità dei risultati.

## Milestone precedenti, verificate

CORE-M0…M7 fatte; le 16 regole pubblicate tornano 16 su 16 anche nella baseline di OC-M0. CORE-M8 aspetta un consulente vero ed è di Sohayb.
CORE-M9 diventa OC-M10; CORE-M10 (in corso, PR #305) e M11 confluiscono in OC-M11. I punti `VPT-07` e `OC-01` del piano sono assorbiti:
la perdita da appiattimento è misurata qui (OC-M0), la simulazione a oggetti è OC-M9.

## Chiusura di ogni milestone (Sohayb, 2026-12-24)

Da OC-M1 in poi nessuna milestone si chiude senza **tutte** queste prove, sulla sua funzione, con l'esito scritto nel `LOG.md`:

1. unità;
2. integrazione, con Postgres vero;
3. sicurezza: senza accesso, con l'id di un'altra azienda, con contenuto ostile;
4. end-to-end, dal browser al database;
5. chiamate API fra frontend e backend: il frontend usa la rotta vera e le due parti concordano su campi ed errori;
6. persistenza: i dati ci sono ancora, uguali, dopo aver ricaricato la pagina e riavviato il server;
7. più consulenti insieme, sullo stesso progetto e su progetti diversi: nessuna modifica persa in silenzio, nessun doppione, nessun dato di altri.

Se una milestone non ha una parte visibile, la prova passa dalla schermata che già usa quel motore.

## Come si lavora in ogni milestone

Analisi del codice; ricerca e riferimenti; criteri di accettazione; implementazione a passi; eliminazione di ciò che è sostituito; prove di unità,
integrazione, API, sicurezza, interfaccia ed end-to-end; misure di funzione e di prestazione; documenti; PR con risultati e limiti.

## OC-M1, criteri di accettazione

1. `case_baseline.py check` identico su BPI 2019 demo, BPI 2017 e BPI 2019 dopo che CSV e XES passano dal log a oggetti.
2. Un log contato a mano con legami 1:1, 1:N, N:1 e N:M: ogni proiezione dichiara eventi lasciati fuori, copiati e casi misti, uguali a
   `scripts/ocel_reference.py`.
3. Un legame verso un oggetto che non c'è si rifiuta o si segnala con il suo conteggio: mai in silenzio.
4. Tabelle nuove con RLS e prova di isolamento fra clienti; migrazione avanti e indietro.
5. Memoria e tempo su BPI 2019 non oltre il 10% sopra la baseline, sulla stessa macchina e con gli stessi processi.

## OC-M2, come si è misurata

Il sito `www.ocel-standard.org` oggi pubblica la specifica 2.1 in PDF e un esempio, ma non più gli schemi JSON e XSD (404). Lo standard si prova
quindi con: l'esempio della specifica, che è una prova del repository; il validatore relazionale di PM4Py, scritto dal gruppo che cura lo standard;
la rilettura con PM4Py dei tre formati scritti da DeliR. PM4Py resta fuori dal prodotto. Numeri: `CORE-OC-BENCHMARK.md` § 6.

## OC-M3, criteri di accettazione

Scritti prima di misurare. Order Management e Procure to Pay diventano tabelle come le esporta un gestionale (`scripts/link_truth.py`); i legami veri
stanno in un file a parte che il motore non riceve. Sei versioni di ogni log: codici e nomi com'erano; colonne e tabelle senza nome utile; codici scritti in modi diversi,
3% che non esistono e 1% di righe doppie; numeri da 1 a n in ogni tabella; gli stessi senza nomi utili; righe d'ordine riconosciute solo da ordine e numero di riga.

1. **Nessun legame sbagliato dato per certo**, in nessuna versione: precisione 100% sui legami certi.
2. F1 sulle singole associazioni almeno 0,95 dove i dati bastano: nomi utili, codici sporchi, numeri da 1 a n con nomi utili, chiavi di due colonne.
3. Dove i dati non bastano (numeri da 1 a n senza nomi) il legame resta da scegliere, e quello vero è fra le scelte almeno nel 95% dei casi.
4. Codici mancanti, codici ripetuti e righe ripetute con dati diversi si contano, uguali alla verità.
5. Cardinalità uguale alla verità per ogni legame certo.
6. Una sola regola per dire quando due codici sono lo stesso, usata fra tabelle, fra log e nei documenti.

Esito in [`CORE-OC-BENCHMARK.md`](./CORE-OC-BENCHMARK.md) § 7: tutti e sei rispettati. BPI 2017 e BPI 2019 sono una tabella sola e senza legami da scoprire:
servono da regressione.

## OC-M4, criteri di accettazione

Scritti prima di misurare. I casi sintetici stanno in `tests/golden/oggetti/`: le interviste da una parte, la verità in un file che il motore non riceve.

1. **Niente senza una frase**: ogni tipo, legame, attività, ruolo, stato, regola ed eccezione porta l'affermazione e la citazione da cui viene.
   Un nome che la frase non contiene si scarta. Senza dati non compaiono mai codici, eventi o conteggi.
2. Il modello si legge, si corregge e si completa **senza dati**. All'arrivo di un log le scelte del consulente restano e il confronto si aggiunge.
3. Cardinalità dichiarata contro osservata: ogni contraddizione è uguale al conteggio fatto a parte, con quanti oggetti la causano e quali. «Più di uno»
   mai visto nei dati si dice, ma non è una contraddizione.
4. Due fonti che dicono quantità diverse restano visibili tutte e due, finché il consulente non sceglie.
5. Nessuna tabella parallela: le letture e le scelte stanno in `kg_claim`, con autore, storia e isolamento che ha già.
6. Lettura delle interviste sintetiche con il modello vero: almeno 0,90 di precisione e 0,80 di richiamo su tipi e cardinalità; zero fatti fra quelli vietati.
7. Una prova con un consulente vero, che resta a Sohayb.

## OC-M5, criteri di accettazione

Scritti prima di misurare. Dati: Order Management, Procure-to-Pay, Camunda Modeler; per la regressione BPI 2017 e BPI 2019 interi.

1. **Un ciclo di vita per tipo di oggetto**, con il suo disegno BPMN. È lo stesso disegno che si ottiene aprendo il log da quel tipo.
2. **Attività condivise**: per ogni attività, quali tipi coinvolge, in quanti eventi e quanti oggetti per evento. Attività, passaggi, inizi e fini per tipo
   sono uguali a quelli dell'object-centric directly-follows graph di PM4Py: differenza zero.
3. **Sincronizzazione, convergenza e divergenza** si contano e tornano con `ocel_reference.py`: attività con più tipi, eventi con più oggetti dello stesso
   tipo, oggetti che ripetono un'attività per oggetti diversi.
4. **Qualità contro un algoritmo pubblicato**: la rete a oggetti di PM4Py (Inductive Miner per tipo) e quella di DeliR, misurate dallo stesso programma
   indipendente. Per tipo, fitness e precision; sulla rete intera, fitness e precision a oggetti (Adams e van der Aalst, 2021) con ocpa. Meta: la media
   armonica di DeliR non è mai peggiore in media su un log, e i casi in cui perde si dichiarano.
5. **Nessun BPMN unico forzato**: un'attività condivisa resta nel ciclo di vita di ogni oggetto e la schermata dice con quali altri. Dalla vista d'insieme
   si apre un ciclo di vita, da un'attività condivisa si passa a quello dell'altro oggetto.
6. Ogni ciclo di vita può diventare un **processo** con il suo BPMN e il suo log, che il consulente corregge come gli altri.
7. **Nessuna regressione**: stesse risposte dai 10 motori su BPI 2017, BPI 2019 intero ed estratto.
8. Tempo: sul log a oggetti più grande che si carica (150.283 eventi) la vista d'insieme arriva entro 60 s a file chiuso.

**Esito** (numeri in [`CORE-OC-BENCHMARK.md`](./CORE-OC-BENCHMARK.md) § 9): 1, 2, 3, 5, 6, 7 e 8 raggiunti. 4 raggiunto per tipo su tutti e tre i log;
sulla rete intera DeliR perde di 0,003 su Order Management con 40 eventi, è pari su Procure-to-Pay e vince con 50 eventi (0,701 contro 0,520). Cinque
tipi su ventidue non sono misurabili con i programmi pubblicati.

## OC-M6, criteri di accettazione

Scritti prima di misurare. Dati: Order Management, Procure-to-Pay, BPI 2019, log generati con violazioni note.

1. **Un motore solo.** Le otto forme di regola di oggi si applicano a ogni tipo di oggetto. Una regola senza oggetto risponde come prima.
2. **Regole fra oggetti collegati**: precedenza, attività successiva entro un termine, persone diverse, attività incompatibili, dove una delle due attività
   è sugli oggetti collegati, su tutti o almeno su uno.
3. **Forme nuove**: quanti oggetti collegati (in tutto o in un'attività); attività svolta con tutti gli oggetti collegati insieme; attività vietata finché
   un oggetto è in uno stato; importo dell'oggetto contro la somma dei collegati, con una tolleranza.
4. **Quattro esiti, nessuno indovinato.** Se il log non dice con certezza quali oggetti sono collegati, l'esito è «non determinabile», con il motivo.
5. **Correttezza**: gli stessi oggetti in violazione trovati da una seconda implementazione in SQL, sui tre log e su almeno 200 log casuali. Violazioni
   inserite apposta: precisione e richiamo 1,00.
6. **Prova**: da ogni violazione si arriva agli eventi con la riga del file, agli oggetti coinvolti e, se la regola viene da un'intervista o da un
   documento, alla frase.
7. **BPI 2019**: le 16 regole storiche danno gli stessi numeri; 10 motori con le stesse risposte sulle baseline.
8. **Schermata**: il consulente aggiunge, cambia e toglie ogni regola senza scrivere codice; le quantità dichiarate nel modello a oggetti si propongono
   come regole con la loro fonte.
9. **Tempo**: dieci regole a oggetti sul log più grande che si carica (150.283 eventi) entro 60 s a file chiuso.

**Esito** (numeri in [`CORE-OC-BENCHMARK.md`](./CORE-OC-BENCHMARK.md) § 10): 1–9 raggiunti. Le regole fra oggetti si compongono dal modulo o dalle quantità
dichiarate; l'interpretazione del testo resta alle regole su un oggetto solo.

## OC-M7, criteri di accettazione

Scritti prima di misurare. Dati: Order Management, Procure-to-Pay, Camunda Modeler, BPI 2017, BPI 2019, log generati. Due parti, due PR: i tempi (1–10),
poi i cambiamenti nel tempo (7.a–7.c, sopra).

1. **Ogni tempo dice da dove viene**: misurato (il file scrive inizio e fine), dedotto (ricavato dall'evento precedente dello stesso oggetto), non
   misurabile. Un tempo che manca non diventa mai zero.
2. **Per tipo di oggetto**: quanti ne iniziano e se ne concludono nel tempo, durata, attesa, lavorazione. Dell'attesa si dice quanta è per aspettare altri
   oggetti.
3. **Per attività condivisa**: sincronizzazione (dal primo oggetto pronto all'ultimo), raccolta (lo stesso fra oggetti di un tipo), quale tipo arriva per
   ultimo e quanto fa aspettare gli altri.
4. **Fra oggetti collegati**: tempo da un'attività di un oggetto a un'attività di quelli collegati, con le coppie che non ci arrivano e quelle in ordine
   inverso contate a parte.
5. **Ogni evento una volta**: un'attività su dieci articoli è un lavoro solo. Il report dice gli eventi e quante ripetizioni un conto per oggetto avrebbe sommato.
6. **Risorse**: ore occupate senza contare due volte i lavori sovrapposti; l'utilizzo solo con un orario di lavoro dichiarato, altrimenti non misurabile.
7. **SLA per tipo**: entro il limite, oltre, non determinabile. Un oggetto aperto già oltre il limite è in ritardo; uno aperto entro il limite non è conforme.
8. **Correttezza**: stessi numeri di una seconda versione in SQL sui log pubblici e su almeno 200 log casuali; sincronizzazione e raccolta uguali a ocpa dove
   le definizioni coincidono; con il caso come oggetto, stessi numeri del motore dei KPI. 10 motori con le stesse risposte sulle baseline.
9. **Schermata**: il consulente sceglie oggetti, attività conclusive, limiti e orario; da ogni numero in ritardo apre gli oggetti e i loro eventi.
10. **Tempo**: tutto il report sul log più grande che si carica (150.283 eventi) entro 60 s a file chiuso.

### Seconda parte: cambiamenti nel tempo

Scritti prima di costruire il modulo, dopo una prova di fattibilità fuori dal prodotto. Log con cambiamento noto: i 72 di Maaradji e altri
([4TU](https://doi.org/10.4121/uuid:aa01a720-4616-43e9-af67-370942019f48), nove cambiamenti ciascuno, usati nell'articolo
[2005.04016](https://arxiv.org/abs/2005.04016)) e log generati con un cambiamento solo.

11. **Quando è cambiato (7.a)**: F-score medio di almeno 0,90 sui 72 log. Un cambiamento è trovato se cade entro il 2,5% dei casi del log da quello vero,
    un quarto della distanza fra due cambiamenti.
12. **Falsi allarmi (7.a)**: al massimo il 5% di almeno 200 log che non cambiano, compresi quelli con giorni pieni e giorni vuoti, volumi che
    crescono e casi ancora aperti alla fine. Lo stesso sui log veri con i casi rimessi in ordine casuale.
13. **Che cosa è cambiato (7.a)**: su log con un cambiamento solo e noto (attività, passaggio, tempo, oggetti collegati), la prima differenza elencata è
    quella in almeno il 95% dei casi in cui il cambiamento è trovato.
14. **Due periodi (7.b)**: scelti dal consulente, o prima e dopo un cambiamento trovato. Ogni differenza ha il suo margine ed è detta sostenuta dai dati
    oppure compatibile con il caso. Fra due periodi uguali, al massimo il 5% dei confronti ne dichiara una sostenuta. Stessi numeri di un'altra versione.
15. **Chi esegue (7.c)**: persona, bot, AI o non determinato. Il tipo viene da una colonna del file o dal consulente; un nome che lo suggerisce è una
    proposta da confermare. Ogni evento sta in un tipo solo e i totali tornano con quelli del log; volumi, tempi e passaggi di mano uguali a un conto in SQL.
16. **Schermata e tempo**: dal cambiamento agli oggetti che lo mostrano. Tutto il report su 150.283 eventi entro 60 s a file chiuso.

## OC-M8, criteri di accettazione

Scritti prima di costruire il modulo. Log pubblici con anomalie segnate e a oggetti non ne sono stati trovati: come nei lavori sul tema
([BINet](https://arxiv.org/abs/1902.03155), [log a oggetti](https://arxiv.org/abs/2403.00775)) le anomalie si inseriscono in un log e si ritrovano.
Due parti: gli oggetti anomali (1–5) e che cosa si accompagna a un esito (6–10).

1. **Oggetti anomali**: su almeno 100 log generati, con anomalie nel 5–20% degli oggetti, F-score medio di almeno 0,90. Specie: attività saltata, estranea,
   ripetuta, anticipata o posticipata; attesa fuori misura; esecutore insolito; oggetti collegati in numero insolito.
2. **Il motivo**: fra gli oggetti trovati, il primo motivo è quello inserito in almeno il 90%, con l'evento che lo mostra.
3. **Falsi allarmi**: su almeno 200 log senza anomalie, con strade rare ma regolari, volumi che crescono e casi aperti, al massimo l'1% degli oggetti segnalato.
4. **Log veri**: anomalie inserite in Order Management, Procure-to-Pay e BPI 2017, ritrovate in almeno l'80%. Quanti oggetti erano già segnalati si dichiara.
5. **Insolito non vuol dire sbagliato**: ogni segnalazione dice quanto è raro il motivo e fra quanti oggetti. Un oggetto aperto non «salta» un'attività.
6. **Associazioni**: per un esito scelto dal consulente (durata oltre un limite, un'attività, una regola violata, un'anomalia), le caratteristiche che
   l'accompagnano, con quota, differenza e margine. Stessi numeri di una seconda versione in SQL.
7. **Associazioni false**: su almeno 200 log in cui l'esito non dipende da nulla, al massimo il 5% ne dichiara una.
8. **Associazione separata da causa**: su almeno 200 log con una causa vera e una caratteristica che la accompagna soltanto, la prima resta fra le cause possibili
   in almeno il 95% e la seconda è detta spiegata dalla prima in almeno il 95%. Ciò che accade dopo l'esito non è mai una causa possibile.
9. **Le parole**: il prodotto dice «associata» o «causa possibile», mai «causa», e ricorda che ciò che il log non registra non si può escludere.
10. **Schermata e tempo**: da una segnalazione all'evento, da un'associazione agli oggetti. Tutto il report su 150.283 eventi entro 60 s a file chiuso.

## Riferimenti

| Tema | Lavoro | A che cosa serve |
| --- | --- | --- |
| Standard | [OCEL 2.0](https://arxiv.org/abs/2403.01975), [risorse](https://arxiv.org/abs/2403.01982) | M1, M2 |
| Preparazione dei dati | [OCPM²](https://arxiv.org/abs/2503.10735) | M2 |
| Punti di vista | [Multiple Viewpoint Models](https://arxiv.org/abs/2001.02562) | M1, M5: da un punto di vista si ricava un log classico |
| Disegno, convergenza e divergenza | [Object-Centric Petri Nets](https://arxiv.org/abs/2010.02047) | M5 |
| Qualità del disegno | [Precision and Fitness](https://arxiv.org/abs/2110.05375) | M5 |
| Conformità | [Alignments](https://arxiv.org/abs/2305.05113), [con sincronizzazione](https://arxiv.org/abs/2312.08537) | M6; gli autori segnalano tempi alti sui processi grandi |
| Tempi | [OPerA](https://arxiv.org/abs/2204.10662) | M7: sincronizzazione, raccolta, ritardo fra oggetti |
| Simulazione | [SimOC](https://github.com/azizketata/SimOC), già nel catalogo | M9 |
| Panorama | [rassegna](https://arxiv.org/abs/2311.08795) | tutte |

Letti finora sommari e schede; il testo completo si legge nella milestone che lo usa.
