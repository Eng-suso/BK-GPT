# Registro del VPT

Una voce per ogni sessione che chiude o tocca un blocco di [`PLAN.md`](./PLAN.md),
**la più recente in cima**. Chi inizia legge le ultime tre.

Modello:

```markdown
## AAAA-MM-GG — <blocco> — <fatto | in corso | bloccato>

- Branch / PR: ...
- Meta: ... → misura ottenuta: ... (comando: `...`)
- Iterazioni: 1) cosa provato → numero; 2) ...
- Cosa è cambiato: ...
- Decisioni (con chi le ha prese): ...
- Prossimo passo: ...
```

---

## 2026-12-26 — OC-M8 anomalie e possibili cause (criteri 1–10) — fatto

- Branch: `claude/blissful-ptolemy-pnwde4`. Sezione nuova del registro, «Anomalie e possibili cause»: gli oggetti con un andamento raro, ognuno con motivo, rarità ed evento che lo
  mostra; e per un esito scelto dal consulente (durata oltre un limite, attività, regola salvata, anomalia) le possibili cause, separate da ciò che è solo associato.
- Meta → misura (`scripts/anomaly_reference.py`, `CORE-OC-BENCHMARK.md` § 13), su semi mai usati per scegliere le soglie: F-score ≥ 0,90 → 0,964; primo motivo giusto ≥ 90% → 99,1%;
  falsi allarmi ≤ 1% → 0,07% degli oggetti; anomalie ritrovate nei log veri ≥ 80% → 87%, 100% e 84%; associazioni false ≤ 5% → 1,7% dei log; causa vera tenuta ≥ 95% → 240 su 240;
  chi l'accompagna spiegato ≥ 95% → 97,1%; numeri uguali a SQL → 1.522, nessuna differenza; 150.283 eventi entro 60 s → 32 s.
- Iterazioni sulle attese: 1) soglia sullo scarto fra i quartili → falsi allarmi; 2) fra 50% e 95% → persi i log veri; 3) fra 95% e 99% → bastano poche anomalie a spostarla, F 0,855;
  4) fra 75% e 95%, dalla sola parte alta → 0,964.
- Decisioni: soglie fisse, dichiarate in `CORE-OC-ARCHITECTURE.md` § 10. Il limite di durata lo propone il log (lo supera un oggetto concluso su quattro) e il consulente lo cambia.
- Prove di chiusura:
  1. unità: `test_anomalies.py`, 17 casi: ogni specie con il suo evento, casi aperti, strade rare ma regolari, causa e caratteristica che l'accompagna; frontend 1.366;
  2. integrazione con Postgres: suite del backend, 7.614 prove; tre di simulazione fallite solo perché le tre parti in parallelo si dividono la coda dei lavori nello stesso database,
     passate due volte su due da sole; `test_anomalies_api.py`;
  3. sicurezza: rotte nuove con il log di un'altra azienda; attività, regole, giorni e tipi impossibili rifiutati; pagine limitate a cento oggetti;
  4. end-to-end: 41 prove full-stack, con `anomalies-causes` nuova; `onboarding` fallita una volta a macchina carica, poi 9 su 9; 13 su 13 del registro con il server finto;
  5. frontend e backend: le stesse prove usano le rotte vere;
  6. persistenza: anomalie e associazioni, anche da una regola salvata, identiche dopo il riavvio del server;
  7. più consulenti: due salvano conclusioni diverse insieme, ne passa uno e l'altro lo sa; sei letture intanto riescono; dal browser due colleghi vedono lo stesso elenco.
- Review: `code-review`, 3 rilievi, corretti: la scelta delle cause poteva girare all'infinito, esempi senza l'esito presentati come con l'esito, un esecutore insolito contato due volte.
  Qualità e sicurezza riviste a mano, regole ast-grep pulite.
- Misure di partenza: dieci motori su dieci uguali su BPI 2019, intero e demo; su BPI 2017 cambiava solo l'impronta del disegno, per la correzione `85871948` del disegno per fasi già in `main`
  (sul commit prima coincide). Vale la misura rifatta in `main` con il modello di riferimento unico.
- Resta aperto: nei log veri le attese troppo lunghe si trovano poco (3 su 16, 23 su 57).
- Gate UX: `ux/OC-M8/`, desktop e mobile, aperte e lette.
- Skill: react-ui-patterns, ui-ux-designer, frontend-dev-guidelines, accessibility-compliance-accessibility-audit, ui-visual-validator, code-review, simplify.
- Prossimo: OC-M9, quando lo dice Sohayb: prima prova il prodotto dall'inizio alla fine.

## 2026-12-26 — KD-M5 chiusa: le diramazioni senza prova diventano domande — fatto

- Branch: `claude/pensive-noether-ofn1bn`, dopo la PR #325.
- Meta: le cinque regole di chiusura di `M5-MINER.md`, scritte prima. Misura: tutte raggiunte; disegni solidi 42 su 42 tolte le eccezioni di cui nessuno dice la gestione.
- Domande: `plan_branchings.py`, con lo stesso meccanismo dei pezzi staccati. Da 0 a 3 per un processo normale, 21 su quello da dieci interviste.
- Code review: 14 rilievi, tutti corretti: giri fra strade, risposte corrette dopo, incontro dei rami paralleli, omonimi, domande superate.
- Skill: `code-review`, `simplify` e `security-review` letti a mano sul diff (nessuna rotta né permesso toccato).
- Iterazioni: 1) domande prese dal miner coppia per coppia: 352 sul processo grande, inutilizzabili; 2) una per punto, lette sul piano: tenute.
- Su richiesta di Sohayb la lingua passa al modello: rilegge le fonti, scrive la domanda, capisce la risposta libera. Corsa vera su 16 punti: 13 li dicono già le fonti, 3 da chiedere; risposte libere 8 su 10.
- Scelta fra candidati con i sei criteri: provata, nessun guadagno provato, non tenuta.
- Prove: `test_plan_branchings.py` (unità, disegno), `test_review_answers_change_the_plan.py` (database, risposta che resta dopo una rilettura).
- Gate UX: `ux/kd-m5/`, desktop e mobile, aperte e lette. La vetrina dei componenti ora carica le traduzioni.
- Prossimo passo: KD-M6, riconciliazione e conflitti fra fonti.

## 2026-12-26 — Riordina Excel provato su due diari tenuti male — fatto

- Branch: `claude/upbeat-brown-drsckp`, dopo #321 e #327. Meta: un diario confuso di sette fogli e un CSV, inventati (`tests/evidence/messy_diary.py`).
- Col modello vero, annotazioni giuste (data, codice, persona, ore e parole): primo diario da 21-24 su 27 a 27 su 27 in tre prove, CSV 5 su 5 in tre prove.
  Secondo diario, di un'altra azienda, sei prove: 99 su 102. Le istruzioni sono state corrette guardando anche quello: non è più un file mai visto.
- Corretto: regole e cose da fare senza data restavano fuori; la frase finiva sotto «Trasloco» quando il titolo non diceva «codice» (ora ogni colonna
  dichiara che cosa contiene); frasi monche; un pezzo di data o il nome di una colonna confermava una quantità.
- Limite: se il modello riporta solo una parte di una frase, nessun controllo lo segnala. Le celle intere non riportate sono elencate.
- Prossimo passo: la prova del prodotto fatta da Sohayb. Skill: nessuna, nessuna schermata cambiata.

## 2026-12-26 — OC-M7 cambiamenti nel tempo, seconda parte (criteri 11–16, 7.a–7.c) — fatto

- Branch: `claude/blissful-ptolemy-pnwde4`. Due sezioni nuove del registro. «Cambiamenti nel tempo»: quando il processo è cambiato, che cosa, due periodi a confronto,
  fino agli oggetti che lo mostrano. «Persone, bot e AI»: volumi, attività, tempi, passaggi di consegna e andamento per tipo di esecutore.
- Meta → misura (`scripts/change_reference.py`, `CORE-OC-BENCHMARK.md` § 12): F-score ≥ 0,90 su 72 log con cambiamenti noti → 0,923; falsi allarmi ≤ 5% → 1,4% su 216
  log generati, 0 su 90 log veri rimescolati; la prima differenza è quella vera ≥ 95% → 240 su 240; due periodi uguali ≤ 5% → 4% su 200; numeri uguali a SQL → 3.279
  sui periodi e 585 sugli esecutori, nessuna differenza; 150.283 eventi entro 60 s → 25 s dal server appena avviato.
- Decisioni: ogni oggetto si guarda per lo stesso tempo dall'inizio; il tipo di esecutore si salva sul processo e il nome lo propone soltanto
  (`CORE-OC-ARCHITECTURE.md` § 9).
- Iterazioni: 1) i log tagliati per data davano il 9,7% di falsi allarmi → il tratto iniziale insolito non si confronta, 1,4%; 2) un'attività tolta era nominata 25
  volte su 40 → riconosciuti i passaggi che la scavalcano, 40 su 40; 3) un evento di un bot e di una persona cambiava tipo secondo l'oggetto da cui lo si guardava →
  si leggono tutti gli esecutori della riga.
- Prove di chiusura:
  1. unità: `test_changes.py`, sei specie di cambiamento, volumi che crescono, casi aperti, esecutori contati a mano; frontend 1.359;
  2. integrazione con Postgres: suite del backend, 7.487 prove; `test_changes_api.py`;
  3. sicurezza: rotte nuove con il log di un'altra azienda, tipi e date impossibili rifiutati;
  4. end-to-end: 41 prove full-stack su 41, con `changes-over-time` nuova; 13 su 13 del registro con il server finto;
  5. frontend e backend: le stesse prove usano le rotte vere;
  6. persistenza: cambiamenti, periodi ed esecutori identici dopo il riavvio del server;
  7. più consulenti: due salvano insieme, ne passa uno e l'altro lo sa; sei letture intanto riescono; nella prova dal browser un collega dichiara i tipi per primo.
- Review: `code-review`, 5 rilievi, corretti: durata oltre l'osservazione mostrata come misura, eventi fuori periodo persi nell'andamento, tipi di altri log
  cancellati al salvataggio, periodi sovrapposti confrontati, fuoco della tastiera perso. Qualità e sicurezza riviste a mano, regole ast-grep pulite.
- Resta aperto: con 250 casi fra un cambiamento e l'altro se ne trova una parte sola; una sola colonna dell'esecutore per processo.
- Gate UX: `ux/OC-M7/`, desktop e mobile, aperte e lette.
- Skill: react-ui-patterns, ui-ux-designer, frontend-dev-guidelines, accessibility-compliance-accessibility-audit, ui-visual-validator, code-review.
- Prossimo: OC-M8, anomalie e cause possibili.

## 2026-12-26 — KD-M4 rinforzata, KD-M5 prima versione — KD-M4 fatta, KD-M5 in corso

- Branch / PR: `claude/pensive-noether-ofn1bn`, PR #325.
- Meta KD-M4: le azioni restano solo se fanno salire le attività riconosciute in modo provato, senza peggiorare il disegno. Misura: attività 0,66 → 0,73 su A
  (17 processi) e 0,55 → 0,65 su B (10), provate; disegno normale senza peggioramenti provati (`M4-EVIDENZE.md`). **Accettata.**
- Limiti: 27 coppie su 42, perché i crediti OpenAI sono finiti; etichette tradotte da un altro modello, alla cieca.
- Iterazioni KD-M4: 1) giri letti come giri: 443 ordini veri invece di 432 su A, 270 invece di 266 su B; 2) ordine dedotto dai percorsi: 5 giusti e 17 inventati,
  scartato; 3) racconti al miner dei log come casi: alla pari su A, peggio su B, scartato; 4) singole azioni: tenute.
- KD-M5: `backend/eventlog/told.py` estende il miner dei log ai racconti. 0 relazioni negate su 159, il miner dei log ne nega 14. Gateway migliori di oggi in modo
  provato su A e B, disegni solidi 38 su 42 contro 26. Attività e ordine fermi. Non è nel prodotto (`M5-MINER.md`).
- Difetti corretti: un'uscita lontana disegnata come un giro fra le fasi; esiti di una scelta che non si escludevano se passavano da un evento.
- Decisioni (Sohayb): tenere le azioni se migliorano il prodotto; un solo miner, esteso; tetto a 35 milioni di token solo per questa corsa.
- Prove: `tests/behaviour`, `test_discovery_from_told_evidence.py`, `test_process_phases.py`, `test_kdb_diagnosis.py`; integrazione, sicurezza ed end-to-end
  `test_kdb_frozen.py`. Gate UX: non applicabile, nessuna schermata cambiata.
- Revisione (`code-review`): 14 rilievi, tutti corretti: 8 sul miner esteso, 2 sulla misura, ordine delle azioni unite, descrizioni perse, fonti dette non usate, divisione
  in più processi. Skill: code-review.
- Prossimo passo: KD-M5, le domande sulle diramazioni senza prova e la scelta fra disegni candidati.

## 2026-12-26 — OC-M7 tempi a oggetti, prima parte (criteri 1–10) — fatto

- Branch: `claude/blissful-ptolemy-pnwde4`. Sezione nuova «Tempi e prestazioni»: durata, attesa, lavorazione e volumi di ogni tipo di oggetto; attese fra
  oggetti; tempi fra oggetti collegati; SLA per tipo; ore e utilizzo delle risorse. Di ogni tempo si dice se è misurato, dedotto o non misurabile.
- Meta → misura (`scripts/performance_reference.py`, `CORE-OC-BENCHMARK.md` § 11): stessi numeri di una seconda versione in SQL → 2.464 numeri su cinque log
  pubblici, nessuna differenza; almeno 200 log casuali → 300, nessuna differenza; sincronizzazione come ocpa → 21 attività su 21; parità con i KPI →
  uguali; 150.283 eventi entro 60 s → 20 s dal server appena avviato; 10 motori con le stesse risposte su BPI 2017, BPI 2019 intero e l'estratto.
- Decisioni: definizioni di OPerA; lo SLA di un tipo è una regola del processo (`completed_within`), con le stesse prove; clienti, materiali e persone presenti per
  tutto il log restano fuori dalla selezione iniziale (`CORE-OC-ARCHITECTURE.md` § 8).
- Iterazioni: 1) la fine del log di un tipo raro faceva sembrare in tempo oggetti già in ritardo → vale quella di tutto il log; 2) BPI 2019 ha ordini con date
  dal 1948, tolti in silenzio dai volumi → la schermata li conta.
- Prove di chiusura:
  1. unità: `test_performance.py`, conti a mano, log casuali, parità; frontend 1.282;
  2. integrazione con Postgres: suite del backend, 7.235 prove; `test_performance_api.py`;
  3. sicurezza: rotte nuove con il log di un'altra azienda, orari impossibili rifiutati;
  4. end-to-end: 36 prove full-stack su 36, con `object-performance` nuova;
  5. frontend e backend: le stesse prove usano le rotte vere;
  6. persistenza: tempi, orario, conclusioni, SLA e ritardi identici dopo il riavvio del server;
  7. più consulenti: due salvano insieme, ne passa uno e l'altro lo sa; dieci letture intanto riescono; un collega cambia l'orario nella prova dal browser.
- Review: `code-review`, 4 rilievi, corretti: le ore di una persona cambiavano con gli oggetti scelti; tre testi della schermata non dicevano ciò che il conto fa
  (oggetti iniziati prima del log, inizi mancanti, periodo dell'utilizzo). Qualità e sicurezza riviste a mano, regole ast-grep pulite.
- Resta aperto: un orario solo per tutte le persone; la durata massima si compone con le scelte, non ancora dal testo libero (OpenAI fermo).
- Gate UX: `ux/OC-M7/`, desktop e mobile, aperte e lette.
- Skill: react-ui-patterns, ui-ux-designer, frontend-dev-guidelines, accessibility-compliance-accessibility-audit, ui-visual-validator, code-review.
- Prossimo: OC-M7, seconda parte: concept drift, confronti fra periodi, lavoro di persone, bot e AI (7.a–7.c).

## 2026-12-26 — Onboarding del pilota: ONB-1…8 — fatto

- Branch / PR: `claude/upbeat-brown-drsckp`, #321. Meta: chiudere ciò che la prova di onboarding aveva trovato mancante → otto punti su otto.
- Misure col modello vero, file inventati: 3.810 celle lette tutte (prima 1.476) in 143 secondi, 1.270 righe su 1.270. Prima versione delle istruzioni:
  tutta la frase sotto «Ordine»; dopo tre correzioni, colonne giuste 5 volte su 5 e nessuna frase accorciata.
- Prove: unitarie, API su PostgreSQL, contratto fra frontend e backend, isolamento fra due account su ogni rotta, input ostile, end-to-end con dati finti
  (desktop e mobile, con axe) e contro backend e database veri. Schermate aperte e lette in `ux/ONB/`.
- Revisione prima dell'unione, undici difetti corretti. I più seri: una scelta scartava anche un'altra affermazione della stessa cella; una data con giorno
  e mese invertiti passava per buona; un riordino lungo fermava la lettura dei file di tutti; oltre 65.535 celle il download falliva.
- Corretto lungo la strada: due prime richieste insieme di un account nuovo potevano dare errore 500; i CSV con il punto e virgola si leggevano senza colonne.
- Skill: `react-ui-patterns`, `ui-ux-designer`, `ui-visual-validator`, `web-design-guidelines`, `accessibility-compliance-accessibility-audit`,
  `code-review`, `simplify`, `security-review` (nessun difetto di sicurezza).
- Prossimo passo: provare con i file veri del pilota, resi anonimi, compresi Word e PDF.

## 2026-12-26 — KD-M3, baseline congelate, e KD-M4 riletta — fatto

- Branch `claude/pensive-noether-ofn1bn`, PR #322. Il motore del prodotto non cambia.
- Misura: 120 processi dal vivo, 42 di ProMoAI, 118 glossari; tabelle B0-B3 e S1 su PMo, PET, golden e frasi ambigue (`M3-BASELINE.md`).
- Esito: ProMoAI supera DeliR su attività (0,75 contro 0,61) e ordine (0,43 contro 0,27). Il miner rende i disegni solidi, non più fedeli. La perdita sta nella
  lettura: 173 delle 260 attività mancanti sono state lette, e almeno 123 unite a un'altra.
- KD-M4 riletta: le prove danno meno della metà degli ordini sbagliati rispetto al solo ordine del racconto (35 contro 84 su A), ma ritrovano meno ordini veri (87%
  contro 95%). Manca un livello per le singole azioni.
- Intoppi: tetto di 20 milioni di token raggiunto, alzato a 25 da Sohayb solo per la corsa; credito Sail finito, 14 testi ambigui non eseguiti; traduzioni
  passate a OpenAI per scelta di Sohayb, tutte rifatte con un modello solo.
- Prove: unità `test_kdb_diagnosis.py`; integrazione, sicurezza ed end-to-end `test_kdb_frozen.py` (ogni BPMN rimisurato ridà la tabella; negli archivi né
  split chiuso né chiavi).
- Revisione: `code-review`, quattro rilievi corretti (attività unite contate in eccesso, nessun termine di paragone per l'ordine, tabella di KD-M4 sovrascrivibile,
  disegni solidi senza quelli mancanti). Skill: code-review.
- Gate UX: non applicabile, nessuna schermata cambiata.
- Prossimo passo: KD-M5, dopo la scelta di Sohayb sulle singole azioni.

## 2026-12-25 — OC-M6 conformità a oggetti — fatto

- Branch: `claude/blissful-ptolemy-pnwde4`. Le regole valgono per ogni tipo di oggetto e fra oggetti collegati: precedenza, termine, persone diverse,
  attività incompatibili, stati, numero di oggetti, attività svolta con tutti insieme, importo contro la somma. Le quantità dette nelle interviste si
  propongono come regole con la loro frase.
- Meta → misura (`scripts/object_rules_reference.py`, `CORE-OC-BENCHMARK.md` § 10): stessi oggetti in violazione di una seconda versione in SQL → 38
  regole su Order Management, Procure-to-Pay e BPI 2019 intero, nessuna differenza; almeno 200 log casuali → 250, nessuna differenza; violazioni
  inserite → trovate tutte e solo quelle; 16 regole storiche → 16 su 16; dieci regole entro 60 s → 36 s nel caso peggiore, lettura compresa, con 150.283
  eventi; 10 motori con le stesse risposte su BPI 2017 e BPI 2019 interi.
- Decisione: una regola è sempre di un tipo di oggetto, e il log si apre da quel tipo. Nessun allineamento fra log e rete (`CORE-OC-ARCHITECTURE.md` § 7).
- Iterazioni: 1) tipi mai collegati nei dati accusavano ogni oggetto → la regola è non verificabile; 2) 927 importi «non determinabili» perché il file
  lascia un valore vuoto al pagamento → si leggono i valori scritti.
- Prove di chiusura:
  1. unità: `test_object_rules.py`, conti a mano, log casuali, violazioni inserite; frontend 1.272;
  2. integrazione con Postgres: suite del backend, 7.134 prove; due della simulazione cadono con i gruppi in parallelo e passano da sole;
  3. sicurezza: rotte nuove con il log e le fonti di un'altra azienda, regole ostili rifiutate;
  4. end-to-end: 35 prove full-stack su 35, con `object-rules` nuova;
  5. frontend e backend: le stesse prove usano le rotte vere;
  6. persistenza: regole, fonti, attività conclusive, esiti e casi identici dopo il riavvio del server;
  7. più consulenti: sei colleghi salvano insieme sulle stesse regole, ne passa uno e gli altri lo sanno; quattro consulenti insieme, 48 richieste l'uno.
- Review: `code-review`, 3 rilievi, corretti con una prova: un legame incerto lasciava «conformi» oggetti dello stesso evento; una frase riscritta teneva
  la fonte di prima; due regole dalla stessa frase, aggiunta una spariva l'altra. Qualità e sicurezza riviste a mano, regole ast-grep pulite.
- Roadmap: i quesiti della BPI Challenge 2027 che mancavano entrano in OC-M7, M10 e M12 (Sohayb). Nessuna milestone in più.
- Resta aperto: legami senza data; importi in valute diverse; il testo libero non diventa una regola fra oggetti.
- Gate UX: `ux/OC-M6/`, desktop e mobile, aperte e lette.
- Skill: react-ui-patterns, ui-ux-designer, frontend-dev-guidelines, accessibility-compliance-accessibility-audit, ui-visual-validator, code-review.
- Prossimo: OC-M7, tempi a oggetti.

## 2026-12-25 — BENCH-PDC: programma di ricerca, registro dei log e reti generate — in corso

- #313 unita in `main`. Branch `claude/amazing-cerf-r1fvwc`. Obiettivo 98 su tutte le edizioni **non raggiunto**.
- Registro dei log con divisioni congelate; un log chiuso si scarica solo con un motivo scritto. **Due log chiusi della simulazione, BPI 2015
  Municipality 1 e Road Traffic Fines, erano stati aperti per errore** dallo sviluppo della discovery: `datasets/access_log.jsonl`, `PROTOCOL.md` § 2.
- Generatore di reti che non sono blocchi: automi 99,0, reti 98,4, ordini parziali 96,5 (40 processi ognuno, semi di sviluppo).
- Iterazioni: H2 tolleranza delle combinazioni, 2017 96,1 → 97,3 ma 2021 98,2 → 97,8, riaperta; H3 soglia «mai», scartata; H4 occorrenze, sospesa.
- Visibile al cliente solo con «Disegno dai dati» dettagliato: un passo può comparire in due punti se il seguito dipende da dove si arriva. Schermate
  aperte e lette: `ux/BENCH-PDC/memoria-desktop.png` e `memoria-mobile.png` (urgenza → corriere, ordine standard → posta, senza incroci).
- Sul prodotto: il disegno bilanciato di BPIC 2017, BPIC 2019 e del log dimostrativo è identico. Cambiano i casi insoliti: 403 invece di 520 sul
  dimostrativo. Basi `bench-oc/*.result.json` ricongelate nella stessa PR.
- Generatore con H8 e H9: automi 99,0, reti 98,4, ordini parziali 96,6: nessun peggioramento.
- Revisione prima dell'unione, tre difetti corretti: combinazioni accese senza prove se nessun caso segue il disegno; `fetch --all` in errore per i log
  chiusi; `Classify.bat` fermo su un caso senza passi. Skill: `code-review`, `simplify`.
- Decisione di Sohayb: i due log aperti sono sostituiti con due mai toccati, SHP e Techmaster dell'Università di Siviglia, congelati (`PROTOCOL.md` § 15).
- Consegna del PDC 2027: pacchetto Windows con `Discover.bat` e `Classify.bat` (`packaging/pdc2027/`), provato in CI su Windows con gli stessi punteggi.
- H8, percorsi che ricordano da dove si arriva, e H9, cautela sul limite di sorpresa: `DISCOVERY-RESEARCH.md`. Sopra 98 su 2016, 2020, 2021, 2022 e 2025;
  restano 2017 (97,3) e 2019 (97,0), dove decidono pochi casi per log.
- Prossimo passo: 2017 e 2019, tempo su 2020, 2021 e 2025, ordini parziali.

## 2026-12-25 — KD-M4, prove di comportamento nel piano — in corso, si rilegge con i numeri di KD-M3

- Branch `claude/pensive-noether-ofn1bn`, PR #318.
- Meta: esprimere le prove di comportamento senza event log, senza una seconda fonte e senza inventare numeri. Misura: 56 piani del gruppo A letti; ogni
  relazione porta al passaggio della fonte o risulta dedotta; 0 frequenze inventate; schema mostrato al modello identico a quello di KD-M3.
- Cosa è cambiato: `relations`, `presence`, `frequency` nel piano; `backend/behaviour/` (dal piano, dal log, dagli oggetti); il rimborso raccontato sul percorso
  resta sul percorso.
- Scartato: disegnare sul percorso ogni compensazione, perché nei piani incompleti faceva sparire altri passi.
- Revisione: 8 problemi trovati e corretti (compensazione di sé stessi, relazioni perse o rimaste appese, falsi contrasti, legami dati per confermati).
- Gate UX: `ux/KD-M4/`, desktop e mobile, aperte e lette.
- Skill: ui-visual-validator (criteri), code-review, simplify. Sicurezza: nessuna rotta, nessun accesso ai dati nuovo; gli adattatori leggono e basta.
- Prossimo passo: chiudere KD-M3, poi rileggere KD-M4.

## 2026-12-25 — Il lavoro che passa fra due pool si disegna — fatto

- Branch `claude/pensive-noether-ofn1bn`, PR #316. Difetto trovato dalla corsa dal vivo di KD-M3: 24 piani su 53 non si disegnavano.
- Scelta: i pool attraversati da una freccia di sequenza diventano corsie di un processo solo. Scartato: trasformare la freccia in messaggio, perché ogni
  processo tagliato avrebbe avuto bisogno di inizi, attese e fini che nessuna fonte ha raccontato, e un gateway non può mandare messaggi.
- Misura: 24 piani su 24 disegnati, validi OMG, 0 passi persi.
- Trovati e corretti insieme: chi è citato solo in una corsia finiva nel pool sbagliato; un messaggio era scartato se il pool principale non era il primo.
- Prove: unità `test_sequence_between_pools.py`; integrazione con Postgres `test_draft_across_companies.py`; prodotto acceso, dal piano al canvas.
- Gate UX: `ux/KD-pool/`, desktop e mobile, aperte e lette.
- Skill: ui-visual-validator (criteri), code-review, simplify.
- Resta: un passo dichiarato compensazione perde i flussi che lo raccontano (ROADMAP di Knowledge Discovery, KD-M4).

## 2026-12-25 — KD-M0, M1, M2: banco di misura della Knowledge Discovery — fatto

- Branch / PR: `claude/pensive-noether-ofn1bn`, #312. Roadmap di Sohayb: battere lo stato dell'arte, non solo la versione precedente di DeliR.
- Meta: una misura affidabile prima di toccare il motore. Ogni riferimento PMo contro se stesso vale 1; 1.862 sequenze concordi con PM4Py su
  35 modelli; numeri pubblicati su PET entro 0,01; i 20 modelli di verità di Kourani identici ai pubblicati.
- Trovato: due persone sullo stesso testo si somigliano poco (attività 0,56, flusso 0,16, comportamento 0,10). Un riferimento solo non basta a dire
  chi è migliore: contano le differenze a coppie. PMo prende 18 riferimenti da uno dei modelli umani: la copia è esclusa.
- Esperimento precedente riprodotto: passi persi 53 / 9 / 9 / 9, gateway 54 / 148 / 218 / 244 (oggi, legami uniti, miner di `main`, miner PDC).
- Scartato: Gemma 31B per le corse dal vivo (JSON degenere); GloVe, vettori medi e Levenshtein per abbinare le etichette (peggio delle radici).
- Review: `code-review`, 7 difetti corretti con una prova. Il più serio: B2 leggeva il miner del checkout e sarebbe cambiato da solo.
  Sicurezza: nessun rilievo.
- Skill: code-review, security-review. Nessuna schermata toccata.
- Prossimo: KD-M3, tabelle delle baseline sulle corse dal vivo.

## 2026-12-25 — OC-M5 disegno a oggetti — fatto

- Branch: `claude/blissful-ptolemy-pnwde4`. Un log con più oggetti mostra un ciclo di vita per ogni tipo, le attività che ne coinvolgono più d'uno e
  quanti oggetti insieme. Da un'attività condivisa si passa al ciclo di vita dell'altro oggetto, e ogni ciclo di vita può diventare un processo.
- Meta → misura (`scripts/lifecycle_reference.py`, `CORE-OC-BENCHMARK.md` § 9): conteggi uguali a PM4Py → 2.558 numeri, nessuna differenza;
  sincronizzazioni uguali al calcolo a parte → 88 numeri, nessuna differenza; qualità mai peggiore in media dell'algoritmo pubblicato → 0,980 contro 0,950 (Procure-to-Pay), 0,990 contro
  0,871 (Order Management), 0,935 contro 0,780 (Camunda);
  vista d'insieme entro 60 s → 14,5 s con 150.283 eventi; 10 motori con le stesse risposte su BPI 2017 e BPI 2019 interi.
- Decisione: il ciclo di vita di un tipo è il log aperto da quel tipo, senza un secondo motore. Nessun BPMN unico (`CORE-OC-ARCHITECTURE.md` § 6).
- Iterazioni: 1) su Order Management gli articoli avevano molte strade inutili → i passi che si saltano sempre insieme sono un pezzo solo; 2) con casi da
  migliaia di passi il disegno non finiva → i ritocchi hanno un tetto; 3) «pull_request» cominciava dal passo sbagliato, e la misura lo premiava → un
  disegno che non ammette l'inizio più frequente non si sceglie, da 0 a 0,871.
- Prove di chiusura:
  1. unità: `test_lifecycles.py`, `test_skipped.py`, `test_balance.py`, dodici log casuali contro `ocel_reference.py`; frontend 1.258;
  2. integrazione con Postgres: suite del backend, 6.914 prove; cinque della simulazione cadono con i gruppi in parallelo e passano da sole;
  3. sicurezza: rotte nuove senza accesso e con il log di un'altra azienda (404); nomi ostili restano testo nel BPMN e nel nuovo processo;
  4. end-to-end: 34 prove full-stack su 34, con `lifecycles` nuova;
  5. frontend e backend: le stesse prove usano le rotte vere;
  6. persistenza: vista d'insieme, disegni e processo creato identici dopo il riavvio del server;
  7. più consulenti: due che creano insieme il processo dello stesso ciclo di vita ne ottengono uno solo.
- Review: `code-review`, 2 rilievi, corretti con una prova: il processo perdeva il suo oggetto se il consulente cambiava caso; un oggetto aggiunto da una
  colonna spariva senza dirlo. Qualità e sicurezza riviste a mano, regole ast-grep pulite.
- Resta aperto: la precision conta un caso solo finché segue il disegno; un oggetto aggiunto da una colonna a un file OCEL non ha un ciclo di vita.
- Gate UX: `ux/OC-M5/`, desktop e mobile, aperte e lette.
- Skill: react-ui-patterns, ui-ux-designer, frontend-dev-guidelines, accessibility-compliance-accessibility-audit, ui-visual-validator, code-review.
- Prossimo: OC-M6, conformità a oggetti.

## 2026-12-25 — OC-M4 interviste e Knowledge Graph — costruito, due prove aperte

- Branch: `claude/blissful-ptolemy-pnwde4`. Da interviste e documenti DeliR ricava oggetti, relazioni, quantità, attività, ruoli, stati, regole ed
  eccezioni del progetto, ognuno con la frase che lo dice. Quando arriva un event log, dice quali dichiarazioni tornano e quali no, con quanti e quali
  oggetti. Il consulente aggiunge, cambia, toglie e rimette tutto, anche senza dati.
- **Aperto**: 1) la lettura con il modello vero (meta: precisione 0,90, richiamo 0,80, nessun fatto vietato) non è misurata, il progetto OpenAI ha
  raggiunto il limite di spesa: `python -m scripts.concept_truth` quando è alzato; 2) la prova con un consulente vero, di Sohayb.
- Meta → misura: contraddizioni con i dati uguali al conteggio fatto a parte su 60 ordini, stessi codici; 1,59 milioni di eventi con le dimensioni di
  BPI 2019 contati in 4,3 s con 221 MB (`CORE-OC-BENCHMARK.md` § 8).
- Decisione: nessuna tabella nuova. I fatti stanno nell'affermazione che li dice (`kg_claim.concepts`), il modello si ricompone a ogni lettura
  (`CORE-OC-ARCHITECTURE.md` § 5).
- Prove di chiusura:
  1. unità: `tests/concepts/` e `test_seen_objects.py`; frontend 1.253;
  2. integrazione con Postgres: tutta la suite, 6.879 prove passate; le tre della coda di simulazione cadono con i gruppi in parallelo e passano da sole;
  3. sicurezza: rotte senza accesso e con il progetto di un'altra azienda (404), nomi ostili trattati come testo, nessun nome del cliente verso Neo4j;
  4. end-to-end: 33 prove full-stack su 33, con `object-model` nuova;
  5. frontend e backend: le stesse prove usano le rotte vere;
  6. persistenza: modello, scelte e confronto identici dopo il riavvio del server;
  7. più consulenti: sullo stesso punto passa una scelta e l'altro riceve 409; su punti diversi si salvano tutte; due aziende insieme restano separate;
     due letture insieme non scrivono due volte.
- Review: `code-review`, 14 rilievi, tutti corretti con una prova. I più seri: dopo aver unificato due nomi una scelta non si poteva più cambiare; un
  oggetto tolto non si poteva riaggiungere; ogni correzione rileggeva tutti gli event log. Qualità e sicurezza riviste a mano, regole ast-grep pulite.
- Trovato dalla suite: il nuovo compito mancava dal documento dei fornitori AI. Aggiunto.
- Trovato dalla CI: senza il database della conoscenza la scheda rispondeva 500. Ora dice il motivo (503), e il job full-stack ha quel database.
- Resta aperto: un codice dentro un testo libero («vedi ordine 45») non si riconosce.
- Gate UX: `ux/OC-M4/`, desktop e mobile, aperte e lette.
- Skill: frontend-dev-guidelines, ui-ux-designer, react-ui-patterns, ui-visual-validator, accessibility-compliance-accessibility-audit, code-review,
  simplify.
- Prossimo: OC-M5, disegno a oggetti.

## 2026-12-25 — OC-M3 entità e legami — fatto

- Branch: `claude/blissful-ptolemy-pnwde4`. Caricate più tabelle, DeliR trova nei dati il codice di ognuna e i collegamenti con le altre. Quelli dimostrati
  sono già compilati con la prova accanto (righe trovate, codici assenti, codici ripetuti); quelli dubbi restano fuori dal log finché il consulente non li
  conferma. Il consulente può cambiare tutto.
- Meta → misura (`scripts/link_truth.py`, `CORE-OC-BENCHMARK.md` § 7): F1 ≥ 0,95 dove la risposta è nei dati → 1,000, e 0,982 con i soli numeri
  progressivi; legami certi sbagliati → nessuno in 12 prove; il legame vero fra le scelte → sempre.
- Iterazioni: 1) la proprietà di un codice decisa dai soli valori dava F1 1,000 ma indovinava: provata dal browser prendeva i prelievi per la tabella degli
  ordini → ora decide il nome, e senza nome sceglie il consulente (F1 0,938 senza nomi, dichiarato); 2) numero di riga 10 offerto come spedizione 10 →
  escluso; 3) importi tondi, 26 abbinamenti certi e sbagliati → 0, con richiamo da 0,553 a 0,682.
- Riuso: nessun secondo sistema. Una regola sola sui codici (`codes.py`) per tabelle, log e documenti; le parole del settore fuori dal motore
  (`vocabulary.json`).
- Prove di chiusura:
  1. unità: `test_relations.py`, `test_diary_workbook.py`, `test_vocabulary.py` nuove; codici doppi, molti a molti, date incoerenti;
  2. integrazione con Postgres: tutta la suite, 6.445 prove passate; frontend 597 sulla simulazione;
  3. sicurezza: rotte nuove senza accesso e con l'id di un'altra azienda (404); un codice di 5.000 cifre fermava la ricerca, ora no;
  4. end-to-end: 32 prove full-stack su 32, con `table-links` nuova;
  5. frontend e backend: le stesse prove usano le rotte vere;
  6. persistenza: scelte e prove identiche dopo il riavvio del server; i log salvati prima della regola sui codici rispondono come prima;
  7. più consulenti: due aziende con due consulenti ciascuna insieme, ognuno riceve solo le sue prove e il suo log.
- Regressione: BPI 2017, BPI 2019 intero ed estratto, stesse risposte dai 10 motori.
- Trovato provando: Excel di 40 fogli da 10,9 a 1,1 s (si apre una volta sola); tabelle da 120 colonne senza una chiave da 94 a 2,8 s.
- Review: `code-review`, 3 rilievi corretti: due Excel con un foglio dello stesso nome si collegavano alla tabella sbagliata; i log già salvati avrebbero
  cambiato risposta; lo stesso collegamento offerto due volte. Revisione di qualità e di sicurezza a mano, regole ast-grep pulite.
- Gate UX: `ux/OC-M3/`, desktop e mobile, aperte e lette.
- Skill: frontend-dev-guidelines, ui-ux-designer, react-ui-patterns, ui-visual-validator, accessibility-compliance-accessibility-audit, code-review.
- Prossimo: OC-M4, interviste e Knowledge Graph.

## 2026-12-25 — BENCH-PDC: percorsi distinti, rarità per ramo, tempi — in corso

- Branch `claude/amazing-cerf-r1fvwc`. Obiettivo 98 su tutte le edizioni **non raggiunto**: 2016 97,8, 2017 96,1, 2019 97,1, 2022 97,1; raggiunto su
  2020, 2021 e 2025 intero (98,6 su 288 log). Tabella in `HANDOFF.md`.
- Nuovo: **percorsi distinti per oggetto** (`ColumnMapping.separate`, azione «Distingui i percorsi»), per i casi con più fatture o consegne; rarità di un
  caso letta ramo per ramo; combinazioni di passi che non capitano mai; ritocchi al disegno finito; pratiche interrotte escluse dalle abitudini.
- Tempo: 2025 da 9,4 a 4,2 s per log. I file piccoli già letti restano pronti (`workbench`, sei al massimo).
- Riferimenti di `bench-oc/` ricongelati: cambiano `drawing` e `groups` perché cambia il disegno dai dati, `documents` e simili no.
- Unione di `main` (#311): aderenza con i percorsi distinti insieme ai conteggi nuovi sulle attività fuori disegno, contati sugli eventi e non sui percorsi.
- Review: `code-review`, 9 rilievi, tutti corretti con una prova. Il più serio: su un log che finisce ovunque nessun caso restava e il disegno falliva.
  `simplify` e sicurezza a mano (lettura diretta solo dei file scritti da DeliR, chiave sull'impronta del contenuto): nessun rilievo. Regole ast-grep pulite.
- `test_from_log.py` dava la stessa impronta a file diversi: corretto il test, l'impronta identifica il file anche nel percorso dei file grandi.
- Skill: frontend-dev-guidelines, react-ui-patterns, code-review, simplify. Schermate: `ux/percorsi-distinti/`, `ux/BENCH-PDC/`.
- Prossimo: programma di ricerca chiesto da Sohayb il 2026-12-25 (registro dei dataset, divisioni immutabili, generatore più largo, confronto con altri miner).

## 2026-12-25 — File grandi, Excel e macchina da 32 GB (prima di OC-M3) — fatto

- Branch: `claude/blissful-ptolemy-pnwde4`. Richiesta di Sohayb: Excel come ogni altra tabella, file più leggeri senza cambiarne il contenuto, fino a 1 GB,
  `r7g.xlarge` da 32 GB restando compatibili con 16.
- Meta → misura (`docs/launch/benchmark-file-grandi.md`):
  - CSV e XES da 1 GB → letti e analizzati con 3,2 e 2,4 GB; su 16 GB restano 200 e 400 MB, il massimo misurato che ci sta;
  - contenuto identico → impronta SHA-256 confrontata a ogni caricamento; BPI 2019 da 729 a 14,4 MB;
  - memoria di BPI 2019 intero → da 7,6 a 1,6 GB, con le stesse risposte.
- Iterazioni: 1) Excel da 20 MB nella corsia piccola → si pesa per quello che contiene; 2) codici sempre diversi, risposta da 2,1 a 1,5 GB; 3) due log
  grandi si toglievano il posto → un processo per log su 32 GB; 4) tabelle collegate da 200 MB: 3,1 GB, troppo per 16 → lì il limite è 75 MB.
- Verifiche chieste:
  - utenti senza «NONE»: 627, e il consulente può contarlo come persona;
  - doppioni: 132.748 righe uguali in BPI 2019, tutte tenute; si escludono solo su scelta, e la scelta resta scritta;
  - conformità: le attività fuori dal modello semplificato (32 su 42) si saltano, non contano come scarti; ora la schermata dice quanti eventi sono
    (220.903) e quanti casi ne hanno solo di quelle (15.010).
- Prove di chiusura:
  1. unità: compressione, Excel, limiti, risposte lunghe;
  2. integrazione con Postgres: 1.790 prove su event log, sorgenti e server; frontend 697 su simulazione, progetti, clienti;
  3. sicurezza: archivi che esplodono, Excel cifrati o con XML ostile, rotte nuove senza accesso o con l'id di un'altra azienda;
  4. end-to-end: 31 prove full-stack su 31, con `excel.spec.ts` nuova;
  5. frontend e backend: le stesse prove usano le rotte vere; un errore dopo un'attesa lunga si legge come gli altri;
  6. persistenza: i file conservati prima della compressione si aprono, e i log già analizzati tengono i conti del loro report;
  7. più consulenti: due aziende con 1 GB a testa insieme, 45 s e 58 s, 6,8 GB in tutto, 404 sui dati dell'altra.
- Trovato provando: il messaggio «troppi eventi» diventava «memoria esaurita» passando fra due processi.
- Review: `code-review`, 14 rilievi corretti, ognuno con la sua causa. I principali: attese oltre 100 s chiuse da Cloudflare; un foglio con titoli
  ripetuti bloccava tutto l'Excel; numeri di riga sbagliati con un titolo sopra i dati; log già conservati oltre il nuovo tetto non più apribili.
- `simplify` e revisione di sicurezza a mano, regole ast-grep pulite.
- Gate UX: `ux/excel-e-file-grandi/`, desktop e mobile, aperte e lette.
- Skill: frontend-dev-guidelines, ui-ux-designer, react-ui-patterns, ui-visual-validator, accessibility-compliance-accessibility-audit, code-review.
- Prossimo: OC-M3, entità e legami.

## 2026-12-25 — OC-M2 importazione a oggetti — fatto

- Branch: `claude/blissful-ptolemy-pnwde4`. Il consulente carica un log OCEL 2.0 o più tabelle collegate, sceglie da quale oggetto guardare, usa lo
  stesso log in più processi del progetto e lo esporta in OCEL 2.0. Gli stati di un'attività (sospesa, ripresa, annullata) si leggono e si correggono.
- Meta: conteggi uguali al riferimento → sì su Order Management, Procure to Pay, BPI 2017, BPI 2019 e Camunda Modeler. Standard in uscita → 24 vincoli
  su 24 e rilettura con PM4Py. BPI 2017: righe con stato sconosciuto da 598.734 a 0. Numeri in `CORE-OC-BENCHMARK.md` § 6.
- Prove di chiusura:
  1. unità: `test_ocel.py`, `test_linked_tables.py`, `test_lifecycle.py`;
  2. integrazione con Postgres: tutta la suite, 6.364 prove passate; frontend 1.222;
  3. sicurezza: ogni rotta nuova senza accesso e con l'id di un'altra azienda; XML con entità, SQLite manomesso o rovinato, migliaia di tipi, celle ostili;
  4. end-to-end: tutte le prove full-stack, con `object-log`, `linked-tables` e `lifecycle` nuove;
  5. frontend e backend: le stesse prove usano le rotte vere, errori compresi;
  6. persistenza: risultati identici dopo il riavvio del server; un log cancellato in un processo resta negli altri;
  7. più consulenti: lo stesso log condiviso da molti insieme resta uno; due che cambiano le stesse scelte, il secondo è avvisato; due persone su due
     processi interi senza differenze.
- Review: `code-review`, 7 rilievi corretti, ognuno con la sua causa. I principali: tabelle collegate oltre 10 MB rifiutate (la risposta del lettore era
  sette volte il file: ora si uniscono dopo la lettura, provato fino a 16 MB); limite di 27 MB invece di 200; log condiviso senza il suo file se un
  collega lo cancellava in quel momento; elenco dei log del progetto non aggiornato.
- La prova «ogni rotta fra due aziende» ha segnalato due rotte nuove senza una richiesta valida: aggiunte.
- `simplify` e `security-review` a mano, senza rilievi; regole ast-grep pulite.
- Gli schemi JSON e XSD non sono più sul sito dello standard: come si è provato è scritto in `CORE-OC-ROADMAP.md`.
- Gate UX: `ux/OC-M2/`, desktop e mobile, aperte e lette.
- Skill: react-ui-patterns, ui-visual-validator, accessibility-compliance-accessibility-audit, code-review, simplify.
- Prossimo: OC-M3, entità e legami.

## 2026-12-24 — Unione delle pull request aperte (#274, #302, #305, #306, #307)

- Chieste da Sohayb insieme; una sola CI sul ramo della #306. I rami delle altre sessioni non sono stati toccati.
- #305: la migrazione 0060 partiva dalla 0058, che ha già la 0059 → ora segue la 0059. Compito `financial_impact` nel documento dei
  fornitori; corpo valido per la sua rotta nella prova fra due account.
- #307: dipendenza mancante in `SimulationStudio`; la prova della Review cerca il comando con il nome nuovo.
- #274: il servizio documenti 1.43 scrive il formato 1.13, che `docling-core` 2.109 non legge → 2.110 insieme al servizio.

## 2026-12-24 — ARCH-02 F3: pagina del macroprocesso — fatto

- Branch: `claude/sleepy-galileo-g7a3l5`. Skill: `ui-ux-pro-max`, `frontend-developer`, `tailwind-design-system`; già caricate nella sessione
  `react-ui-patterns`, `ui-ux-designer`, `accessibility-compliance-accessibility-audit`, `ui-visual-validator`, `code-review`, `simplify`.
- Meta: gate UX desktop e mobile; da macroprocesso a canvas e ritorno senza perdere il punto → raggiunta. `e2e/macro-process-page.spec.ts`
  confronta scorrimento e ingrandimento prima e dopo, con la freccia in alto e con Indietro del browser, su desktop e telefono.
- Provato con il backend vero sui sei processi e 15 collegamenti del ciclo passivo.
- Iterazioni: 1) titoli dei collegamenti fuori ordine per i lettori di schermo → corretti; 2) il nome di un processo non sembrava apribile →
  freccia; 3) dopo un ritorno il tutto schermo ripartiva con l'inquadratura del riquadro piccolo → riparte intero.
- Review: 5 rilievi, corretti con la loro prova: la proposta di dividere spariva arrivando da un macroprocesso; un aggiornamento non riuscito
  toglieva la pagina; Indietro segnava il processo sbagliato; oltre 500 riquadri si perdevano le posizioni degli altri macroprocessi;
  eliminando compariva «non trovato». `security-review` non serve: nessun accesso ai dati cambiato.
- CI, Safari: al ritorno la riga era 60 px più in alto. Il punto si ripristinava prima che la mappa avesse la sua altezza → la mappa si
  misura prima di mostrarsi e il punto si ripristina al fotogramma dopo. Riprodotto con lo schermo dell'iPhone 14 in Chromium.
- Altre sessioni aperte (#302, #305): in comune solo `HANDOFF.md`.
- Limiti: ADR-002 § 11. Schermate: `docs/vpt/ux/F3/`.

## 2026-12-24 — Controlli del canvas, KPI e replay

- Il canvas BPMN in Simulazione e Review condivide i controlli flottanti. Rimossa la riga dedicata allo zoom, mantenuta la navigazione fra le fasi. Titoli dei KPI semplificati e colore riservato ai gruppi di metriche e alle code.
- Il replay segue le geometrie delle singole frecce. I casi vicini condividono un marker e restano sul tracciato nelle curve e attraverso i gateway. Con movimento ridotto il marker è statico sulla freccia.
- Build riuscita. 48 test Vitest e 6 Playwright passati. Demo Prosimos 2.1 completata con 60 casi sintetici, verificata sul build locale. Schermate in `ux/canvas-controls/`.

## 2026-12-24 — Event log leggibile con canvas affiancabile

- Branch `feat/simulation-canvas-eventlog`, base `b5122a4f`. Skill usate `ui-ux-designer`, `frontend-dev-guidelines`, `react-ui-patterns`, `web-design-guidelines`, `ui-visual-validator`, `accessibility-compliance-accessibility-audit`.
- Quattro gruppi di lavoro, un menu nelle viste strette e un comando per mostrare il canvas durante l'analisi. I tempi osservati usano una superficie del prodotto con enfasi sulla durata del caso. Le righe di esempio e il riuso delle impostazioni si aprono su richiesta.
- Prova su BPI 2017 a 1440 e 390 px, anche con canvas. Schermate in `ux/event-log-layout/`. Build riuscita, 101 test Vitest e 26 test Playwright passati su Chromium desktop e mobile. La verifica mirata di selezione di un'attività con Event log aperto passa su entrambi.

## 2026-12-24 — ARCH-02 F2: i quattro limiti rimasti — fatto

- Branch: `claude/sleepy-galileo-g7a3l5`. Skill (già caricate nella sessione): `react-ui-patterns`, `ui-ux-designer`,
  `accessibility-compliance-accessibility-audit`, `ui-visual-validator`, `code-review` (rilettura a mano, un rilievo corretto).
- Collegamento a mano: «Aggiungi collegamento», e «Rimuovi» per quelli che ha messo solo il consulente.
- Suddivisioni già fatte: la migrazione 0059 dà gli stessi collegamenti di una suddivisione fatta oggi e non tocca le decisioni
  (`pytest tests/workspace/test_split_handoffs_migration.py`).
- Mappa: sei processi e 15 collegamenti interi a 1440 px e sul telefono, senza scorrere e con i nomi leggibili.
- Migrazioni al rilascio: nessun passo a mano, il servizio `migrate` le applica prima che parta l'app.
- Rilievo corretto: un ritorno aggiunto a mano avrebbe rovesciato l'ordine della mappa → il server lo riconosce.
- Schermate: `docs/vpt/ux/F2-limiti/`. Prossimo passo: F3.

## 2026-12-24 — ARCH-02 F2: collegamenti fra processi salvati e confermabili — fatto, PR #303

- Branch: `claude/sleepy-galileo-g7a3l5`. Skill (caricate nella sessione): `react-best-practices`, `ui-ux-designer`, `react-ui-patterns`,
  `react-state-management`, `accessibility-compliance-accessibility-audit`, `ui-visual-validator`, `code-review`, `security-review`; `simplify` a mano.
- Meta: conferma e rifiuto restano dopo il ricaricamento; togliere l'evento riporta il collegamento da verificare → raggiunta
  (`pytest tests/workspace/test_process_handoffs_api.py`, `e2e/process-links.spec.ts`).
- Sulle dieci interviste sintetiche: sei processi, 15 collegamenti salvati alla scelta, visibili prima di aprire un disegno.
- Iterazioni sulle schermate: 1) i ritorni rovesciavano l'ordine della mappa → il collegamento dice se torna indietro; 2) quindici etichette
  «Da verificare» sulle frecce → lo dice il tratteggio; 3) andata e ritorno sovrapposti sembravano una linea piena → affiancati; 4) attorno al
  processo scelto tutto appariva confermato → in evidenza cambia solo lo spessore; 5) sul telefono il testo usciva dal riquadro → corretto.
- Review: 4 rilievi, corretti. Il principale: rinominare un processo nella suddivisione faceva richiedere una conferma già data. Sicurezza: nessuno.
- Limiti: ADR-002 § 10. Schermate: `docs/vpt/ux/F2/`.
- Prossimo passo: unione quando Sohayb la chiede, poi F3.

## 2026-12-24 — CORE-M0…M7 — fatto

- Branch: `claude/happy-carson-5hj02b`, PR #301. Skill: `react-ui-patterns`, `code-review`.
- Meta: le analisi del vincitore BPI 2019 dalle schermate, su almeno due domini → raggiunta; misure e limiti in `CORE-ROADMAP.md`.
- Ripetibilità (Sohayb, 2026-12-24): due persone insieme su quattro processi diversi, nessuna differenza e nessun doppione.
- Iterazioni sui doppi invii: 1) stesso processo da due schede → due processi, corretto con un turno per gruppo di casi; 2) stessa simulazione
  tre volte insieme → 5 aziende su 10 con un doppione, controllo spostato sotto il lock della coda → 0 su 10; 3) con 25 aziende ancora 2, invii
  arrivati a simulazione già finita, finestra di tre secondi → 0 su 25.
- Trovato dalla prova dal browser a Postgres: il riquadro «Cambia i documenti» si chiudeva a metà delle scelte. Corretto.
- Prove sul codice unito a `main`: 5.719 pytest, 1.174 vitest, 148 Playwright desktop e 14 mobile, percorso intero su Postgres. Nessun fallimento.
- Gate UX: `ux/CORE-M0`…`ux/CORE-M7`, `ux/CORE-ANY`. Mobile non fotografato per CORE-M7.
- Confronto con i lavori pubblicati: `MATRICE-BPIC19.md`. Non dimostra «meglio di Celonis» come prodotto.
- Trovato e non toccato: oltre 500 progetti in uno spazio l'elenco è tagliato e la ricerca guarda solo quelli mostrati.
- Prossimo passo: CORE-M8, con un consulente vero.

## 2026-12-24 — CORE-M0 e CORE-M2 — in corso

- Branch: `claude/happy-carson-5hj02b`. Skill: `react-ui-patterns`, `code-review`.
- Meta: le 16 regole della tabella 2 del vincitore BPI 2019 → 16 su 16 con il calcolo indipendente e 16 su 16 con il motore di DeliR
  (comandi in `CORE-ROADMAP.md`, dataset intero, MD5 verificato).
- Iterazioni: 1) con le righe uguali tolte → 9 su 16; 2) tenute tutte → 16 su 16; 3) motore di DeliR con conteggio e più condizioni → 16 su 16.
- Cosa è cambiato: scelta «Mantieni tutte le righe»; regole con un passo distinto per ogni occorrenza e fino a cinque condizioni.
- Gate UX: `ux/CORE-M0`, `ux/CORE-M2`. Una voce di lista era tagliata: accorciata.
- Linguaggio (Sohayb, 2026-12-24: tecnico ma chiaro, niente frasi): riscritto tutto il passo «Regole». Un'altra sessione lavora sugli indicatori e sul
  riordino dei passi dell'event log (`claude/sweet-hopper-l0d8xk`): divisione dei file concordata per iscritto, nessuna etichetta in comune.
- Limiti: i tempi del report tornano solo in parte; gli importi del dataset non bastano per i vincoli economici.
- Prossimo passo: popolazioni di casi (CORE-M0), poi CORE-M3.

## 2026-12-24 — ARCH-02: dividere un processo grande e aprire ogni processo nella sua scheda — fatto

- Branch: `claude/sleepy-galileo-g7a3l5`. Skill (caricate nella sessione): `ui-ux-designer`, `react-ui-patterns`, `react-state-management`,
  `accessibility-compliance-accessibility-audit`, `ui-visual-validator`, `code-review`, `simplify`.
- Sul piano di dieci interviste (`ciclo_passivo_dieci_interviste.plan.json`): nove fasi, sei processi proposti, nati con piano, fonti e disegno.
  Oltre metà degli elementi di ogni piano ha una frase che lo regge. Zero chiamate al modello.
- Iterazioni: 1) il disegno di una parte richiedeva 82 s → 34 s la più grande, con la memoria per riga della griglia (stessi costi su
  120.000 confronti); 2) il tocco sulla mappa non apriva niente: il canvas in sola lettura catturava il puntatore alla pressione → lo cattura
  solo trascinando; 3) sul telefono i nomi della mappa non si leggevano → il disegno resta leggibile e scorre, con l'elenco sotto;
  4) con un nome lungo le voci in alto si sovrapponevano a 1280 px → sotto 1360 px restano le icone.
- Decisioni: il processo di partenza non si tocca; una scelta cambiata archivia, non elimina; sulle mappe il processo diviso lo
  rappresentano i suoi processi.
- Limite: fra i processi nati da una suddivisione le lavagne non hanno ancora frecce (F2).
- Schermate: `docs/vpt/ux/divisione-processo/`.
- Prossimo passo: F2, collegamenti salvati e confermabili.

## 2026-12-24 — BENCH-PDC: metodo adattivo per il disegno dai dati — in corso

- Branch / PR: `claude/amazing-cerf-r1fvwc`, PR #299. Meta: 98% su tutte le edizioni → non raggiunta; numeri in `HANDOFF.md`.
- Iterazioni: 1) quota fissa per i percorsi rari → sbaglia sui log sporchi o su quelli puliti; 2) quota scelta separando casi veri e alterati;
  3) a parità la quota più alta faceva crollare il 2020 (68), quella in mezzo no (88).
- Log veri, casi che seguono il disegno: Sepsis 67% → 84%, multe 95% → 100%, BPIC 2012 43% → 100%, con più incroci e meno precisione.
- Idee prese dagli articoli, senza codice altrui: relazioni pesate (Probabilistic Inductive Miner), regole fra passi (Log Skeleton, in prova).
- Gate UX: schermate lette, `ux/BENCH-PDC/`. Etichette e fasi leggibili; la fase 2 di Sepsis è larga e va scorsa.
- Review: `code-review` (5 rilievi, corretti), `simplify` a mano, ast-grep. Skill: code-review, simplify.
- Decisioni (Sohayb): 2023 e 2024 tenuti da parte; unione subito, il lavoro sul 98% continua.
- Prossimo passo: regole di distanza e passi ripetuti, poi misura intera sul prodotto.

## 2026-12-24 — SIM-PRE: event log dalle Fonti, dichiarato e misurato — in attesa della prova col modello

- Branch: `claude/sweet-hopper-l0d8xk`, PR #298. Skill (caricate nella sessione): `ui-ux-designer`, `react-ui-patterns`,
  `react-state-management`, `accessibility-compliance-accessibility-audit`, `ui-visual-validator`; rilettura con le regole di `code-review`.
- Percorso vero nel browser, server e database veri, senza modello: l'estratto BPI (19.466 eventi) caricato dalle Fonti è riconosciuto e analizzato in
  1,4 s; un file con orari dà 6, 10, 14, 18 e 22 minuti, i valori con cui è stato costruito, e un arrivo ogni 48 minuti.
  Un milione di eventi sintetici si misura in 3,6 s.
- L'estratto BPI ha un solo orario per evento: dà gli arrivi, non le durate. Quelle restano da chiedere, e la schermata lo mostra.
- Decisioni: prima le interviste, poi il log; tempi in ore di lavoro del calendario standard; sotto 10 osservazioni un valore si vede ma non entra;
  il costo orario non si ricava dal log.
- Iterazioni: 1) un log nuovo poteva riscrivere le persone di un ruolo confermato nelle Risorse, o l'altro ramo di una decisione confermata a metà
  → fermi tutti e due; 2) «02/03/2026» nelle prime righe fermava tutto → si legge anche più avanti; 3) se la rilettura fallisce si passa alla
  preparazione a mano, non a un errore.
- Schermate: `docs/vpt/ux/SIM-PRE/`.
- Prossimo passo: prova col modello vero e misura del tempo.

## 2026-12-24 — SIM-PRE: indicatori con un nome solo e «Revisione parametri» — in corso

- Branch: `claude/sweet-hopper-l0d8xk`, PR #298. Skill (caricate nella sessione): `ui-ux-designer`, `react-ui-patterns`,
  `react-state-management`, `accessibility-compliance-accessibility-audit`, `ui-visual-validator`. `code-review` da fare prima della PR.
- Meta: meno di 10 minuti dalle interviste al primo risultato, senza compilare campi → **non misurata**: il progetto OpenAI risponde 429
  (limite di spesa). Provato con un modello finto e, nel browser, con risposte finte.
- Indicatori, stesso nome ovunque: Tempo di attraversamento medio (mediano, 90° e 95° percentile), Tempo di attesa medio, Tempo di lavorazione
  medio, Throughput / Casi completati per periodo, Casi completati, Casi in corso, Casi in coda, Utilizzo delle risorse, Costo medio per caso,
  Esecuzioni per attività. Le domande («Quanto dura un caso?») sono diventate nomi; la definizione resta nell'aiuto.
- Come si leggono i valori: il numero e l'unità devono stare nella citazione, l'elemento fra quelli mostrati; una giornata sono le ore del
  calendario standard; «200 al mese» diventa l'intervallo fra due arrivi. Scadenze, tempi trascorsi e fonti in disaccordo non si inseriscono
  da soli: si scelgono.
- Decisione (Sohayb, 2026-12-24): supera il gate G5 dell'8 ottobre, dove una durata citata era solo un riferimento. Ora entra come proposta,
  con la fonte visibile, e solo dove c'è ancora il predefinito.
- Iterazioni: 1) scrivendo, la riga cambiava gruppo alla prima cifra e il cursore si perdeva → si salva uscendo dal campo o con Invio;
  2) «Conferma» subito dopo aver scritto un costo andava perso → un valore scritto a mano è già deciso.
- Niente tolto: le sezioni dello scenario di prima ci sono tutte, dopo la nuova. La sezione aperta all'inizio cambia solo se ci sono valori letti.
- Schermate: `docs/vpt/ux/KPI/`, `docs/vpt/ux/SIM-PRE/`.
- Prossimo passo: prova col modello vero e misura del tempo, poi event log dalle Fonti.

## 2026-12-24 — CANVAS-FASI, prova sul modello vero — in corso

- Branch: `claude/sleepy-galileo-g7a3l5`. Richiesta di Sohayb: provare dal vivo dopo aver alzato il limite di spesa.
- Misura: dieci interviste sintetiche, 85 attori in 15 ruoli, 9 fasi, 192 passaggi. Vista d'insieme da 81 a 52 frecce; fogli disegnati da 5 a 9 su 9.
- Correzioni e parti aperte: `HANDOFF.md`. Simulazione equivalente con e senza strada comune: `tests/bpmn/test_process_phases.py`.
- Gate UX: schermate aperte e lette, **non superato** (doppioni, vista troppo larga). Mobile non rifatto. Code review sul diff: un rilievo (scheda acquisti agganciata a parole generiche), corretto.
- Dopo la rilettura per fase: 176 passaggi. Confini proposti fra unità: sei processi da nove fasi. Catalogo APQC: 1.995 elementi.
- Decisione di Sohayb: processi separati e collegati, con domanda al consulente e simboli BPMN corretti (ADR-002 § 9).
- Strumenti del consulente da 10 a 11 per il catalogo; processo invariato.
- Prossimo passo: collegamenti salvati e domanda al consulente.

## 2026-12-24 — Chat: attesa con piu' interviste insieme — in corso

- Branch: `claude/pensive-ritchie-tk9cdh`. Richiesta di Sohayb. Nessuna skill frontend: nessuna schermata toccata.
- Causa, misurata chiamata per chiamata (138 s): estrazione 49 s; registro riletto e trovato vuoto, perche' si riempie da una coda;
  stesse affermazioni riscritte con `extract_process_claims`, 39 s; sintesi che non salva nulla, 29 s.
- Cosa e' cambiato: il salvataggio consegna le affermazioni al turno, con le citazioni riscontrate; il rapporto non aspetta la coda
  se le ha gia'; la sintesi si fa prima di modellare, non a ogni fonte.
- Misura (gpt-6-luna, quattro interviste in un messaggio): 76 s e 96 s, quattro fonti, 31 e 29 affermazioni. Nella seconda la sintesi
  c'era ancora: istruzione chiarita dopo. Verifica interrotta dal limite di spesa OpenAI: una lettura chiusa a 65 s senza sintesi,
  risposta finale non vista.
- Prossimo passo: ripetere la misura; poi estrazione in parallelo, una chiamata per intervista.

## 2026-12-24 — Chat del processo: regola aggiornata e interviste doppie — fatto

- Branch: `claude/upbeat-davinci-w0qcav`. Skill: `code-review`, `simplify`. Nessuna schermata nuova: cambia solo ciò che la chat scrive.
- Meta: una soglia cambiata dal 1° dicembre si legge come regola in vigore; un'intervista dà ogni affermazione una volta sola.
- Iterazioni sul modello vero, due interviste inventate: 1) prima → soglia «da chiarire» in 2 prove su 2, affermazioni doppie in 1 su 2;
  2) regola e data a tutti → soglia giusta nell'unica conversazione arrivata in fondo, nessuna divergenza o lacuna falsa, ma
  nell'altra le affermazioni erano ancora doppie: lo specialista leggeva un registro «vuoto» e risalvava con un secondo strumento, con parole sue;
  3) registro «in lavorazione» e stessa fonte per i due strumenti → 3 conversazioni su 3 con la soglia
  giusta e nessun doppione, con la coda rimasta ferma per tutta la prova.
- Cause: nessun prompt diceva la data di oggi; la scrittura delle affermazioni aggiungeva sempre; la coda non seguiva l'ordine di arrivo.
- Review: due rilievi, corretti (domanda «Quale vale?» fra due file complementari; fatti diversi con la stessa citazione breve).
- Limiti: una riformulazione che aggiunge un dettaglio («a volte») resta come seconda affermazione, per non perderla.
- Trovato e corretto: lo specialista scriveva «omesso» al posto dell'id del progetto, il salvataggio veniva rifiutato e le affermazioni
  si perdevano (1 conversazione su 3). I segnaposto valgono come campo mancante; un id sbagliato si rifiuta come prima.
- Prossimo passo: F2, poi F3 e M6.

## 2026-12-24 — Chat: materiale finito e piu' interviste in un messaggio — fatto

- Branch: `claude/pensive-ritchie-tk9cdh`. Richiesta di Sohayb, fuori da PLAN. Nessuna skill frontend: cambiano solo istruzioni.
- Misura sul modello vero (gpt-6-luna): con la sola regola in `how_to_act.md`, una ripetizione su due avviava la modellazione
  senza chiedere e dopo oltre tre minuti non aveva risposto. Aggiunta la regola nel router: quattro prove su quattro (tre frasi
  diverse) rispondono in 11-20 s. Controllo: "non ho altre interviste, costruisci il modello" avvia ancora il lavoro.
- Quattro interviste in un solo messaggio: il router ne perdeva se il testo diceva "ho la quarta e ultima", e il taglio per parole
  sbagliava confini (intestazione comune, finali corti). Ora le righe sono numerate dal runtime e il router indica prima e ultima.
  Solo router: 60 letture su 60 giuste (54 con piu' interviste o una, 6 senza), 3-5 s con quattro interviste. Chat vera: 8 letture su 9
  complete; in quella con tre su quattro lo specialista ha salvato la mancante. Un livello di ragionamento piu' alto portava a 7-12 s: scartato.
- Turno completo con quattro interviste insieme (una prova): quattro fonti e 34 affermazioni nel registro, risposta corretta a 138 s.
- `simplify`: una condizione semplificata.

## 2026-12-23 — ARCH-02 F1: macroprocessi e membri — fatto (in attesa di PR)

- Branch: `claude/sweet-hopper-l0d8xk`. Skill, caricate in questa sessione: `ui-ux-designer`, `react-ui-patterns`,
  `react-state-management`, `accessibility-compliance-accessibility-audit`, `ui-visual-validator`; `code-review` in due passate.
  `simplify` e `security-review` non rilanciate: riuso e isolamento riletti a mano sul diff.
- Meta: processo in due macroprocessi, tre livelli, ciclo rifiutato e isolamento fra tenant provati su PostgreSQL → raggiunta:
  `tests/workspace/test_macro_processes.py`, dalle API. In più 60 mosse a caso contro un modello di poche righe, con seme segreto.
- Come: tabelle `workspace_macro_processes` e `workspace_macro_process_members`; le etichette dentro i processi diventano righe
  (0056, andata e ritorno provate). L'API del processo resta uguale: i nomi dei macroprocessi.
- Iterazioni: 1) l'ordine dei processi aveva una chiamata sua → un solo salvataggio; 2) sul telefono l'albero su due colonne non
  si leggeva → una colonna; 3) l'errore restava dopo aver scritto il nome → sparisce.
- Review: 7 rilievi corretti; quattro li ha riprodotti un test prima della correzione. I più seri: due consulenti insieme potevano avere un errore del server,
  o togliere senza saperlo un processo appena aggiunto dall'altro. Ora chi arriva secondo lo legge a schermo.
- Suite: workspace e server 543, eventlog 594 (prima delle correzioni della review), frontend 1.067, E2E della mappa 8 su Chromium e
  telefono; mypy, tsc ed eslint puliti.
- Unione con la PR #292 (2026-12-24): la vista a elenco lascia il posto alla lavagna, che ora mostra i macroprocessi veri: anche vuoti,
  nel loro ordine, con responsabile e «Fa parte di». Rinominare con il nome di un altro si rifiuta e lo dice, invece di fonderli. La
  migrazione diventa la 0056. Sullo schermo: due icone tagliavano il nome → una; il responsabile finiva fuori riga → sta per primo.
- Gate UX: `ux/ARCH-02-F1/`, desktop e mobile, sull'app vera con dati di prova, aperte e lette.
- Limiti: il codice di catalogo (es. APQC) si scrive solo dall'API. Un progetto che passa a un'altra azienda porta i nomi dei
  macroprocessi, non responsabile e gerarchia. La vista non dice ancora chi avvia chi: è F2.
- Prossimo passo: F2, poi F3 e M6.

## 2026-12-23 — Scheda del progetto, lavagna e chat (riscontro di Sohayb) — fatto

- Branch: `claude/upbeat-davinci-w0qcav`. Skill: `ui-ux-designer`, `react-ui-patterns`, `react-flow-node-ts`, `code-review`,
  `simplify`, `security-review`, `ui-visual-validator`, `accessibility-compliance-accessibility-audit`.
- Meta: i dieci punti del riscontro nel prodotto, verificati a schermo → frontend 1070 prove su 1070; backend verde a gruppi;
  E2E 141 superate fra desktop e mobile su Chromium, con le prove di accessibilità.
- Cosa è cambiato: DeliR tiene aggiornata la scheda dell'incarico; voci brevi; sezioni modificabili; lavagna per aree, mappa e
  catena; modalità spiegate con un esempio; risposta che parte dal messaggio; 8.000/16.000/32.000 token per Rapido, Medio, Profondo.
- Review: 10 rilievi corretti (incarico sbagliato con nomi comuni, campi non toccati rispediti, fermo perso, numeri tolti dalle voci,
  risposta intera segnata come interrotta, attività non svuotabili, quattro sulla lavagna). Sicurezza: nessun rilievo; le rotte nuove
  leggono solo righe del proprio spazio di lavoro.
- Iterazioni: un pulsante nel pannello Dettagli chiuso risultava fuori schermo su mobile → il pannello chiuso non occupa più spazio.
- Prova con il modello vero: in Scopri «ti carico le interviste che ho fatto» → «Certo, caricale pure. Le leggerò per ricostruire come
  si svolge davvero la richiesta di acquisto…». Ha scoperto tre difetti, corretti: l'evento di fine risposta non era nel contratto e ogni
  turno si chiudeva in errore; la lettura di fine turno perdeva attività ancora valide; un chiarimento ignorava ciò che era stato detto.
- Unione con M5b: le frecce confermate o smentite dai dati stanno sulla lavagna, con l'elenco delle prove sotto; la migrazione è la 0055.
- Limiti: WebKit non installato nella sessione; 4 prove E2E fallivano già su `main`.
- Gate UX: `ux/scheda-progetto/`, desktop e mobile.
- Prossimo passo: F1-F3, come nella voce di M7.

## 2026-12-23 — MATRICE M7 To-Be misurato — fatto

- Branch: `claude/sweet-hopper-l0d8xk`. Skill: `ui-ux-designer`, `react-ui-patterns`, `react-state-management`,
  `accessibility-compliance-accessibility-audit`, `ui-visual-validator`, `code-review`, `simplify`, `security-review`, senza sotto-agenti.
- Meta: la modifica disegnata diventa lo scenario simulato, con l'effetto su tempi, costi e processi a valle, e nessuna regola
  violata senza dirlo → misura: tutti i tempi e tutte le quote di violazione entro l'errore di campionamento di un secondo
  simulatore (`scripts/to_be_reference.py`, `bench-bpic2019/to-be.json`): oggi 94,55 giorni contro 94,05; controllo automatico
  84,30 contro 84,19; fattura senza aspettare la merce 91,82 contro 91,65, regola violata nel 12,9% dei casi contro 12,6%.
- Come: i passi rimasti tengono i valori di oggi, o passano al ruolo in cui li sposta il disegno. Per passi, scelte, ruoli e attese
  nuovi risponde il consulente: senza risposta lo scenario non nasce. Le regole si ricontrollano sui casi simulati di oggi e della
  proposta. I processi a valle vengono dai passaggi trovati nei dati (M5b).
- Iterazioni: 1) un'attesa nuova senza durata valeva zero in silenzio → si chiede; 2) a schermo un codice interno al posto del nome
  del ramo, il cursore sulla X, le regole violate in fondo → corretti; 3) le ipotesi si leggevano «modificato» → ora con i valori scritti dal consulente.
- Review: 10 rilievi corretti, con prove. I più seri: il documento per il cliente taceva le regole violate; due passi con lo stesso
  nome falsavano l'esito di una regola; l'agente in chat non trovava gli scenari To-Be; «1.500» minuti letti come 1,5.
  Nessun rilievo di sicurezza: processo, scenario e run controllati insieme, altro tenant 404, testi del documento con escape.
- Gate UX: `ux/M7/`, desktop e mobile, sull'app vera con l'estratto BPI; la schermata 8 (processi a valle) è su dati di prova.
- Limiti: a valle si assume che l'attesa fra i processi resti quella di oggi e che reggano il nuovo ritmo. Una regola su chi fa il
  lavoro o su certi importi resta «da verificare», perché la simulazione non conosce quel dato. I valori dei passi nuovi sono
  stime del consulente. L'effetto su un'azienda intera non è provato: serve un cliente vero.
- Unione con F0 (PR #288): due passi omonimi ora hanno KPI separati; per una regola contano insieme, salvo che il log reale li distingua.
- Prossimo passo: F1-F3, poi M6.

## 2026-12-23 — CANVAS-FASI processi grandi letti a fasi — fatto (PR #290)

- Branch: `claude/sleepy-galileo-g7a3l5`. Skill: `react-ui-patterns`, `ui-ux-designer`, `ui-visual-validator`, `code-review`,
  `simplify`, senza sotto-agenti.
- Richiesta di Sohayb: dieci interviste davano 154 attività e 50-74 corsie su un foglio solo; spostando le attività le linee
  restavano al cursore; «Integra nel disegno» falliva.
- Meta: la dimensione di ciò che si legge non cresce con le interviste → misura su un ciclo passivo sintetico raccontato da dieci
  voci (`tests/plan/big_process.py`): vista d'insieme di 1508×88 px con sei fasi, aperta intera al 78% su desktop; prima
  34.000 px di larghezza. Lo stesso processo rifatto due volte dà lo stesso disegno (`tests/bpmn/test_process_phases.py`,
  `tests/conformance/test_same_sources_same_drawing.py`).
- Come: 1) i nomi diversi della stessa funzione diventano un ruolo, e la corsia è il ruolo; un sistema non è mai una corsia; 2) sopra
  30 elementi il processo si divide in fasi, ognuna un sottoprocesso BPMN 2.0 con il suo foglio; le sceglie il modello sul piano
  intero, e senza risposta il compilatore taglia dove il flusso ha meno fili; 3) il canvas apre la vista d'insieme, da lì si entra
  in una fase e si passa alla successiva; 4) la simulazione e il confronto con i dati rimettono le fasi su un piano solo; 5) un
  verdetto già dato sulla stessa domanda si rilegge invece di richiederlo.
- Decisione da confermare con Sohayb: sottoprocessi e non BPMN Group. Un gruppo è una cornice: gli elementi sul foglio restano tutti.
- Corretti: trascinamento di più attività (`false` letto come coordinata); attività lasciata fra due corsie; nomi di eventi e
  decisioni tagliati; riparazione dai rilievi, con l'errore vero al posto di una bozza vecchia data per riuscita; utente e servizio
  dedotti da chi esegue il passaggio.
- Review: 3 rilievi corretti (due aziende con un processo ciascuna mescolate nella stessa fase; un passaggio nuovo perdeva la corsia
  entrando in una fase; gruppi e note spinti dentro una corsia). Dopo la review, la suite ha mostrato che anche i modelli BPMN
  importati si dividevano in fasi: ora si ridisegnano identici (`drawn_elsewhere`).
- Gate UX: `ux/canvas-fasi/`, desktop e mobile, dal disegno del compilatore vero.
- Limiti: ruoli e fasi scelti dal modello **non sono provati dal vivo**, il progetto OpenAI ha raggiunto il limite di spesa (429); il
  taglio senza modello è provato. Le 27 prove che chiedono Neo4j girano solo in CI. I disegni già salvati cambiano quando si
  rigenerano. Cambiando foglio la storia di «Annulla» riparte.
- Prossimo passo: una generazione vera con le dieci interviste, appena il limite di spesa è alzato.

## 2026-12-23 — Chat del processo, evidenza e forma della risposta — fatto (PR #289)

- Branch: `claude/pensive-ritchie-tk9cdh`. Fuori da PLAN: richiesta di Sohayb su una conversazione reale.
- Cause: il salvataggio dell'intervista dipendeva da una chiamata facoltativa dello specialista; la
  risposta leggeva il registro com'era all'inizio del turno; l'intero registro si ristampava a ogni
  risposta; il tetto di uscita (4.096) comprendeva il ragionamento.
- Misura sul modello vero (gpt-6-luna, medium): quattro interviste incollate, quattro salvate come fonti;
  30-60 s per intervista. Difetti emersi e corretti: la correzione delle attribuzioni consegnava la sola
  frase corretta; la soglia nuova non veniva detta (ora il registro separa il nuovo dal noto); la risposta
  partiva prima che le affermazioni nuove fossero nel registro (attesa fino a 5 s); le fonti si riempivano
  con una voce sola. Una sola ripetizione per versione: non e' una misura statistica. Test nuovi in `tests/agents/test_message_evidence_intake.py` e
  `tests/evidence/test_chat_evidence_on_record.py` (tre interviste incollate senza dire "evidenza").
- Gate UX: `docs/vpt/ux/chat-evidenza/` (desktop e mobile, fonti chiuse e aperte); testo di esempio, non
  scritto dal modello. Corretto il bordo del focus che copriva il primo nome.
- Review: `code-review` low (una trascrizione ricopiata male creava una seconda intervista: corretto).
  `simplify` non eseguito.
- Skill: react-ui-patterns, frontend-dev-guidelines, ui-visual-validator, code-review.

## 2026-12-23 — ARCH-02 F0: omonime e processo richiamato — fatto (in attesa di PR)

- Branch: `claude/charming-curie-n0h52e`. Skill: `code-review` (due passate), `simplify`.
  Skill frontend non caricate: nel frontend cambia solo il calcolo del confronto, nessun componente.
- Meta: due attività omonime hanno KPI distinti; un disegno con processo richiamato si salva.
- Misura (motore vero, 200 casi, «Approva» → «Ordina» → «Approva»): prima una riga con 400 esecuzioni, ora due con 200 ciascuna
  e lavorazione media 1.754 s e 348 s. Sei titoli di processo richiamato, anche con spazi e simboli, superano l'XSD OMG che il
  salvataggio dell'agente controlla. Il salvataggio dalla schermata non è stato provato.
- Iterazioni: la review ha trovato sei difetti, tutti corretti: titolo perso sui rami alternativi, riferimenti uguali per titoli
  diversi, id importati riscritti, confronto con un log reale peggiorato dalle omonime separate, omonima mai partita nella replica.
- Cosa è cambiato: `ir/activity_names.py` dà nomi distinti solo al BPMN del motore; contro un log con un nome solo le omonime si
  confrontano insieme, nel backend e nel frontend; il titolo del processo richiamato resta nella documentazione del passo.
- UX: `docs/vpt/ux/ARCH-02-F0/` (Heatmap desktop e mobile, fixture sintetica), aperte e lette.
- Decisioni di Sohayb: le tre dell'ADR-002, confermate. F1-F3 al posto di M6.
- Prossimo passo: PR di F0.

## 2026-12-23 — Gerarchia dei processi: gap analysis e spike — in corso (attende decisioni)

- Branch: `claude/charming-curie-n0h52e`. Nessuna skill frontend: nessuna schermata toccata.
- Meta: nessuna in `PLAN.md`; richiesta di Sohayb dopo il test MecNova. Il dataset MecNova non è nel repo.
- Misura (dati sintetici, 10 semi, `ops/prosimos/spike/process_composition/`): dall'arrivo all'approvazione 4,0 ± 0,4 h simulando il
  processo da solo, 29,3 ± 5,3 h nella catena con gli stessi responsabili. Con +40% di responsabili l'Ufficio acquisti va da 84% a 91%.
- Difetti trovati, non corretti: attività omonime perdono i KPI; un figlio con due esiti non si srotola; `calledElement` con un nome
  libero non supera l'XSD.
- Decisioni: nessuna presa. Proposte in `docs/architecture/adr-002-process-hierarchy.md`.
- Prossimo passo: conferma di Sohayb, poi F0.

## 2026-12-23 — Review BPMN da più fonti — fatto sul branch, da provare con il modello vero

- Branch: `claude/great-galileo-0k8dlw`. Skill: `react-ui-patterns`, `ui-ux-designer`, `frontend-dev-guidelines`, `code-review`, `simplify`.
- Segnalazione di Sohayb: il piano ricostruito da quattro interviste aveva titolo e perimetro dell'ultima fonte, quattro
  aziende, passaggi inventati, frecce che uscivano dalle fini e difetti tecnici presentati come domande.
- Causa: ogni fonte descrive il suo pezzo come se fosse l'intero processo, e la fusione li accostava senza ricomporli.
- Cosa è cambiato: `plan_coherence.py` ricompone il processo (un'azienda, esiti uniti, niente dopo una fine, titolo intero);
  ciò che nessuna fonte collega diventa una domanda e la risposta ridisegna il piano; la scheda Decisioni contiene solo
  decisioni, le verifiche sul disegno stanno fra i dettagli per specialisti nella scheda Qualità.
- Misura: caso sintetico `tests/plan/four_sources.py`, stesso disegno nei 24 ordini di lettura delle fonti, nessuna freccia che
  le fonti non dicano.
- Review: 2 rilievi corretti (alternative non più valide dopo un aggancio; agganci persi ricostruendo il piano).
- Gate UX: `ux/review-quattro-fonti/`, desktop e mobile, componente reale con dati sintetici.
- `simplify`: tolte le regole scritte due volte (id BPMN, stato della review, aggancio di un pezzo). Corretti due difetti emersi lì:
  una domanda risposta contava ancora fra le lacune, e un aggancio sovrascriveva un testo corretto a mano.
- Da valutare a parte: valutazione del piano chiamata con la transazione aperta (tre rotte); domande di collegamento riconosciute
  dal testo invece che da un campo; due letture del grafo in `plan_coherence` e `plan_consolidation`.
- Prova con il modello vero, una sintesi completa: lo stesso ruolo con due nomi, due voci verso lo stesso punto, la fine di una
  voce in mezzo al processo, due approvazioni fuse in una, esiti con due uscite. Corretti, e le risposte vere sono registrate in
  `tests/plan/recorded/` con `test_four_sources_recorded.py`. Il piano corretto è verificato su quelle risposte, non su letture nuove:
  la seconda prova si è fermata sul tetto di spesa OpenAI, di nuovo raggiunto.
- Unione con la PR #290 (ruoli e fasi): un piano con i ruoli tornava al compilatore dei percorsi e questo processo perdeva 25 frecce,
  un inizio e il ramo a catalogo. Ora ruoli e fasi decidono corsie e fogli, i flussi restano quelli del piano. Campione
  `e2e/fixtures/phases/purchase.bpmn` rigenerato: stesse frecce, corsie e nomi; `process-phases.spec.ts` passa.
- Limiti: la valutazione di qualità del piano corretto non è rifatta con il modello. Una
  risposta a parole libere entra nella sintesi, non nel disegno.
- 24 dicembre, tre letture nuove: il piano non reggeva. L'approvazione compariva due volte (chi la aspetta, chi la decide), la merce
  arrivava senza ordine, alcune strade si interrompevano e un piano con un solo capo sciolto perdeva i rami. Il modello non unisce
  quelle due decisioni nemmeno se glielo si chiede: ora lo prova la struttura (stesso punto di partenza, stesse risposte). Chi si ferma
  riprende dove un'altra voce continua; ciò che nessuno collega resta una domanda. Le tre letture sono prove registrate.
- Di tre letture successive, due incomplete (tempo scaduto, poi tetto di spesa) e una senza verdetto di unione: con un verdetto scritto
  a mano regge, ma non vale come prova. Resta anche un voto di qualità 2/10 dato prima di queste correzioni, da rimisurare.
- Tetto rialzato, tre letture intere e nuove: 0 su 3 reggono, voto di qualità 2/10 e 1/10 su quelle misurate. (a) L'email con l'esito
  prima della merce, e l'attesa della conferma d'ordine staccata: il ritiro finiva prima dell'ordine. Corretto. (b) La completezza
  resta raccontata due volte e il rifiuto torna alla verifica. (c) Il modello scrive due esiti opposti verso lo stesso punto e una
  decisione senza ingresso: il piano perde i rami. (b) e (c) sono aperti, registrati come `_non_regge`.
- Review: due scelte diverse con una parola in comune in tutte le risposte potevano essere unite. Corretto, con la sua prova.
- Prossimo passo: decidere se il percorso unico lo scrive il modello e il runtime lo verifica, invece di aggiungere regole.

## 2026-12-23 — MATRICE M5b frecce della mappa confermate dai dati — fatto

- Branch: `claude/sweet-hopper-l0d8xk`. Skill: `ui-ux-designer`, `react-ui-patterns`, `react-state-management`,
  `accessibility-compliance-accessibility-audit`, `ui-visual-validator`, `code-review`, `simplify`, `security-review`, senza sotto-agenti.
- Meta: ogni freccia confermata o smentita dai dati, con quanti casi e quanto si aspetta → misura: 42 valori su 42 uguali al
  calcolo indipendente sui 251.734 ordini divisi in quattro file (`python -m scripts.links_reference`,
  `bench-bpic2019/process-links.json`); gli stessi numeri letti a schermo.
- Come: DeliR riconosce il codice comune dai valori delle colonne, poi guarda chi viene prima, quanto si aspetta, chi non arriva e
  chi arriva senza origine. Un caso fuori dal periodo dell'altro file non si giudica. Un collegamento che passa da un processo in
  mezzo non si disegna. Un processo ricavato dal log prende area e macroprocesso da quello di partenza.
- Iterazioni: 1) una colonna scelta per una coppia cambiava il riconoscimento delle altre → vale solo per la sua; 2) quattro file
  interi: 15-25 s la prima volta, poi 0,02 s perché le risposte restano pronte; 3) a schermo: catena lunga in verticale,
  etichette che coprivano i riquadri, frecce nell'ordine del lavoro, codice ripetuto tolto, telefono allineato.
- Review: 2 rilievi corretti (una freccia trovata nei dati e tolta dal consulente non si poteva rimettere; «un processo già sulla
  mappa» detto anche di uno in un altro progetto). Nessun rilievo di sicurezza: azienda e RLS controllati, con prova.
- Gate UX: `ux/M5b/`, desktop e mobile, sui quattro file interi.
- Limiti: i quattro file vengono da un solo dataset di acquisti: provano il calcolo, non un'azienda intera. I disegni e i nomi
  degli eventi nelle schermate sono scritti a mano; «Reclami» non ha dati apposta. Due processi che non hanno né un nome in comune né
  un codice riconosciuto non compaiono nell'elenco: lì il codice non si può indicare. La prima apertura su file grandi si aspetta.
- Prossimo passo: M7.

## 2026-12-23 — MATRICE M5a consegne, fatture e pagamenti — fatto

- Branch: `claude/sweet-hopper-l0d8xk`. Skill: `ui-ux-designer`, `react-ui-patterns`, `react-state-management`,
  `accessibility-compliance-accessibility-audit`, `ui-visual-validator`, `code-review`, `simplify`, `security-review`.
- Meta: ogni documento abbinato oppure "non associabile" con il motivo, uguale al calcolo indipendente → misura: 47 valori su
  47 sui 251.734 casi (`python -m scripts.documents_reference <categorie.csv>`, `bench-bpic2019/documents-whole.json`); la
  schermata risponde in 4,3 s.
- Iterazioni: 1) poche date sbagliate nel futuro facevano sembrare tutto in ritardo → la fine del file è il 99,9° percentile;
  2) 4.275 casi con più pagamenti che fatture: aprendone uno si è visto che la fattura era stata annullata dopo il pagamento →
  l'annullamento che spiega la differenza ha il suo esito, ne restano 729; 3) schermata: prima la risposta, meno testo; 4) la
  prova E2E ha trovato un caso aperto fuori vista → il pannello lo porta in vista.
- Review: 2 rilievi corretti (elenco fermo su una pagina vuota quando cambiano le scelte; «è già passato il tempo» detto anche
  senza un tempo misurato). Nessun rilievo di sicurezza. Unendo `main`: M4 e SEC-27 avevano entrambe una migrazione 0051 e
  `alembic upgrade head` falliva → presa la catena unica della PR #283.
- Prove segrete aggiunte per M1-M5a: casi a caso a ogni giro contro un secondo calcolo.
- Gate UX: `ux/M5/`, desktop e mobile, demo e dataset intero (solo desktop).
- Limiti: il BPI Challenge non ha il numero di fattura e il suo importo è dell'ordine, non del documento: quale fattura copra
  quale consegna non si può sapere con certezza. Il numero di documento è provato su dati sintetici.
- Prossimo passo: M5b.

## 2026-12-23 — MATRICE M4 un disegno per categoria — fatto (PR #281, unita)

- Branch: `claude/sweet-hopper-l0d8xk`. Skill: `react-ui-patterns`, `react-state-management`, `ui-ux-designer`, `ui-visual-validator`,
  `accessibility-compliance-accessibility-audit`, `code-review`, `simplify`, `security-review` (nessun rilievo). Revisione senza sotto-agenti.
- Meta: il log si divide per categoria nel prodotto e ogni gruppo ha il suo disegno, uguale al calcolo indipendente → misura: 4 gruppi
  (221.010, 15.182, 14.498, 1.044 casi) dalle schermate, 4 disegni in 48 s; i casi che ogni disegno ammette coincidono con gli
  allineamenti esatti di PM4Py: 154.688, 7.634, 11.739, 1.007 (comandi: `scripts/benchmark_bpic2019.py scale`, poi
  `scripts/pm4py_reference.py export-groups` e `fits`). Disegni validi per l'XSD OMG e senza blocchi.
- Come: Inductive Miner (IMf) scritto dagli articoli, non PM4Py (AGPL). Il log dà il piano; il disegno lo fa il compilatore del prodotto.
- Iterazioni: 1) il primo disegno non passava dal compilatore né dal controllo OMG → ora sì (richiesta di Sohayb); 2) le attività generate
  erano 144×64, quelle messe a mano 160×88 → una misura sola, con un test che legge quella del canvas; 3) due percentuali sulla stessa
  riga e archi a 10 px → ogni arco ha la sua altezza e la sua etichetta; 4) due frecce sulla stessa linea in un caso di prova → la
  ricerca prova corridoi paralleli; 5) dalla review: 120 passi rumorosi bloccavano il disegno per minuti → tetto di 60 passi dichiarato e
  ricerca dieci volte più veloce, stesse strade su 4.362 frecce confrontate.
- Gate UX: `ux/M4/`, desktop e mobile; i quattro disegni interi in `bench-bpic2019/19-22`.
- Limiti: precision 0,485 nella categoria «invoice after GR»: molti passi in ogni ordine, il disegno è largo; l'aderenza di quella
  categoria chiede circa 26 s la prima volta; fitness fino a 0,003 da PM4Py (percorsi silenziosi equivalenti); oltre 2.000 percorsi
  diversi i casi restano fuori dal controllo e si contano a schermo (6.097 e 1.688): lì si legge 154.679 su 214.913 e 6.839 su 13.494;
  il confronto con PM4Py è fatto senza quel limite. Un caso ammesso da DeliR ha sempre una strada valida, quindi totali uguali = stessi casi.
- Prossimo passo: M5.

## 2026-12-22 — Interdipendenze tra aree aziendali — implementazione locale

- La Panoramica ora aggrega le consegne tra processi in una rete di aree, con frecce nominate e selezione sincronizzata con l'elenco dei processi e delle consegne. Le aree senza consegne rilevate conservano i loro processi. Un processo può stare in più macroprocessi trasversali e conserva un unico BPMN.
- Osservazione con REA di riferimenti pubblici. La navigazione per livelli riprende [SAP Signavio](https://learning.sap.com/courses/managing-business-processes-with-sap-signavio-solutions/explaining-process-architecture-and-lifecycle_eded7a9c-509a-4424-b275-b537550fe36d). La lettura delle consegne fra funzioni si ispira a [Twiggy](https://twiggymodeller.com/help/journeys). I riferimenti per la vista delle relazioni sono [ARIS](https://docs.aris.com/latest/yaa-architect/en-us/428386-business-architecture.html) e [Celonis](https://www.celonis.com/platform/analyze).
- Playwright su Chrome desktop e mobile con fixture degli acquisti. Schermate in `docs/vpt/ux/TO-BE-workspace/architettura-aziendale/`. Test di persistenza workspace bloccato perché PostgreSQL di test non era in ascolto e Docker non era disponibile. Il controllo della testa Alembic locale vede `0050_process_placement`.
- Skill applicate: `delir-enterprise-delivery`, `ui-ux-pro-max`, `frontend-developer`, `react-ui-patterns`, `tailwind-design-system`, `ui-visual-validator`, `accessibility-compliance-accessibility-audit`.

## 2026-12-22 — Mappa delle interdipendenze e alternative To-Be nella PWA

- Implementazione locale. La Panoramica usa il visual di DeliR per mostrare processi, responsabili e frecce direzionali con il nome del passaggio. I nodi aprono la catena del processo; i passaggi provengono dai nomi degli ingressi e delle uscite sul BPMN salvato e sono indicati come suggerimenti. Il movimento dei collegamenti rispetta la preferenza di movimento ridotto.
- Il registro To-Be parte da un'attività. L'anteprima usa il canvas DeliR per mostrare As-Is e variante con percorsi cambiati evidenziati e descritti a parole. Il workspace di simulazione espone la modifica, i KPI essenziali, le azioni di confronto e il pilota. Il piano memorizza la coppia di esecuzioni scelta dopo conferma esplicita, senza pubblicare la consegna.
- REA, sola osservazione delle pagine pubbliche: [catena Twiggy](https://twiggymodeller.com/help/process-chain), [simulazione SAP Signavio](https://learning.sap.com/courses/managing-business-processes-with-sap-signavio-solutions/basic-simulation_fbe67690-eb99-4861-9773-2b05c0144e79), [Celonis](https://www.celonis.com/platform/analyze). Applicati passaggi nominati, confronto vicino al flusso e lettura delle relazioni tra processi.
- Verifica: 2 percorsi Playwright su Chrome desktop e mobile con fixture degli acquisti, 3 regressioni esistenti su review e scenari, typecheck e lint mirato. Schermate aperte e lette in `docs/vpt/ux/TO-BE-workspace/`. Nessuna misura con log cliente o rilascio. Il progetto locale non lega automaticamente una proposta BPMN strutturale a un run parametrico.
- Skill: frontend DeliR, `ui-ux-pro-max`, `frontend-developer`, `react-ui-patterns`, `tailwind-design-system`, `ui-visual-validator`, `accessibility-compliance-accessibility-audit`; REA come strumento di osservazione.

## 2026-12-22 — Alternative To-Be — audit di prodotto

- Verificati percorso d'ingresso, pannello Scenari, Confronto, piano economico e consegna su codice e schermate UX-SIM desktop/mobile archiviate. Il pannello Scenari ha già una baseline e le revisioni delle alternative. Il confronto generico sceglie esecuzioni e l'overlay delle attese è limitato allo stesso ID di modello. Nessuna misura UX nuova.
- Confronto su documentazione pubblica: [ProcessMind](https://processmind.com/resources/docs/analyzing-processes/comparing-data), [Apromore](https://documentation.apromore.org/modeling/comparemodels.html), [SAP Signavio](https://learning.sap.com/courses/managing-business-processes-with-sap-signavio-solutions/basic-simulation_fbe67690-eb99-4861-9773-2b05c0144e79).
- Proposta: partire da un collo di bottiglia, confrontare struttura e impatto con riferimenti espliciti, spiegare assunzioni e vincoli, passare la variante scelta al pilota. Caso guida proposto: una firma sotto soglia contro lo smistamento automatico, con eccezioni umane. Da discutere prima di aprire un punto di piano.
- Skill: `delir-enterprise-delivery`, `personal-operating-brain`, `pwa-enterprise-delivery`, `ui-ux-pro-max`, `competitive-landscape`.
- Integrazione richiesta da Sohay: [Twiggy collega i passaggi a registri condivisi](https://twiggymodeller.com/help/metamodel), [manda in review le domande aperte](https://twiggymodeller.com/tour) e [rende navigabile il confronto tra versioni](https://twiggymodeller.com/help/compare). Proposta per DeliR: bozza con ruoli, controlli e regole ereditati quando disponibili, richiesta mirata alla persona competente e confronto delle modifiche collegato alla simulazione. DeliR Review lega già alcuni controlli a passaggi per ID. Continuità con il To-Be da verificare.
- Prototipo standalone del caso Acquisti con cinque viste navigabili, confronto As-Is/To-Be in diagramma ed elenco, stime illustrative e scelta del pilota. Percorso e schermate verificati con Playwright a 1366 e 390 px. Skill del prototipo: `ui-ux-pro-max`, `ui-visual-validator`, `accessibility-compliance-accessibility-audit`. Nessuna integrazione o chiusura di un punto di piano.

## 2026-12-22 — MATRICE M3 regole, precision e fitness — fatto (PR #278)

- Branch: `claude/sweet-hopper-l0d8xk`. Skill: `react-ui-patterns`, `react-state-management`, `ui-ux-designer`, `ui-visual-validator`,
  `accessibility-compliance-accessibility-audit`, `code-review`, `simplify`, `security-review` (nessun rilievo). Revisione fatta senza sotto-agenti.
- Meta: precision spiegata a parole; fitness e precision uguali a PM4Py entro 0,001 a parità di rete; regole a parole, quattro esiti, ogni
  violazione apre il caso → misura: 187 valori su 187 (comando: `scripts/benchmark_bpic2019_screen.mjs --demo ... --scale ... --runs 5`,
  poi `benchmark_bpic2019.py compare --scale`); 28 esiti su 28 su 251.734 casi (`benchmark_bpic2019.py rules`). Processo di acquisto:
  fitness 0,984 e precision 1,000, come PM4Py. 347 reti: precision uguale su tutte; fitness entro 0,001 su 340, scarto massimo 0,005.
- I 28 esiti sul dataset intero vengono dalla funzione che risponde alle schermate, non letti a schermo; quelli sull'estratto sì.
- Iterazioni nate dalla prova: 1) «si registra solo dopo la consegna» letta come obbligo, non come divieto → corretta la traduzione;
  2) tre ordini cambiano valore durante il caso: «non si può sapere» era giusto, sbagliava il calcolo indipendente; 3) i numeri con
  l'esponente (`2.8E7`) non si leggevano, nemmeno nei costi → corretto; 4) sul telefono la prova della violazione restava sotto il bordo.
- Chiusi i due limiti di M2: «a parità di» fino a tre colonne insieme, e più finali nell'avviso dei casi tagliati (48 → 43).
- Risultato che cambia il racconto: a parità di fornitore **e** categoria, «Sblocca pagamento» pesa in media 13 giorni (± 3 e mezzo),
  meno di 2 di solito.
- Errore di `main` trovato qui: con il modello predefinito dal 2026-12-19 ogni compito strutturato e Mem0 rispondevano 400. Corretto,
  provato con chiamate vere.
- Gate UX: `ux/M3/`, desktop e mobile; nessuna violazione WCAG A/AA nel pannello.
- Tempi sul dataset intero: 7 regole in circa 5 s, l'elenco dei casi in 2 s, un caso subito.
- Limiti: le regole confrontano passi e colonne del log, non importi fra due documenti (M5); la frase passa dal modello, che può sbagliare:
  per questo si rilegge e si conferma, e senza chiave si compone con le scelte; la frase si traduce, il controllo lo fa il codice.
- Prossimo passo: M4.

## 2026-12-22 — MATRICE M2 dataset intero — fatto (PR #276)

- Branch: `claude/sweet-hopper-l0d8xk`. Skill: `react-state-management`, `react-ui-patterns`, `ui-ux-designer`, `code-review`,
  `simplify`; isolamento fra tenant e limiti di invio controllati a mano e con test.
- Meta: 251.734 casi e 1.595.923 eventi dalle schermate, zero persi senza avviso, 5 prove con tempo e memoria → misura: 1.463.175
  usati + 132.748 doppi indicati = 1.595.923; analisi 14,5-17,5 s; memoria massima 1,63-1,70 GB; 145 valori su 145
  (comando: `scripts/benchmark_bpic2019_screen.mjs --scale ... --runs 5 --server-pid ...`, poi `benchmark_bpic2019.py compare --scale`).
- Iterazioni: 1) letture e calcoli più rapidi; 2) processo a parte, uno solo, che tiene pronto l'ultimo log; 3) memoria che cresceva a
  ogni prova (1.853 → 2.877 MB): le connessioni a Postgres trattenevano il file → si chiudono dopo l'uso; 4) ancora 1,4 GB a riposo:
  eliminare un log rileggeva tutto il file → cancellazione diretta, 450 MB a riposo e nessuna crescita;
  5) unito SEC-17 da `main`: il file si apre nel lettore isolato, il processo di calcolo riceve solo righe di testo (2-3 s in più al
  caricamento, misura rifatta da capo);
  6) unito SEC-21: apre i file il container `file-reader`, 663 MB al massimo col file da 199 MB; misura finale rifatta così.
- Rilievi di Sohayb sui confronti, tutti fondati: più passi possono concludere un caso, e gli altri finali si mostrano; i passi
  sovrapposti si contano a parte e non valgono più un'attesa di zero; margine al 95% sulla media; una ripetizione non è chiamata
  spreco; il benchmark confronta anche i secondi interi; "40 su 40" corretto nel report.
- Risultato che cambia il racconto: contando "Cancella ordine" come finale, il peso medio di "Sblocca pagamento" a parità di
  fornitore passa da 11 a 18 giorni.
- Gate UX: `ux/M2/`, desktop e mobile. Corretti l'avanzamento fuori vista sul telefono e i numeri grandi senza punti.
- Limiti: un file grande alla volta, gli altri aspettano; "a parità di" su una sola colonna; l'avviso dei casi tagliati assume un
  solo finale (M3); XES fino a 25 MB.
- Rilascio: l'app passa a 2 GB di memoria (i file li apre `file-reader`, SEC-21), 13,2 GB in tutto sui 16 della macchina.
- Prossimo passo: M3.

## 2026-12-22 — MATRICE M1 confronti, tempi fra i passi e qualità ai bordi — fatto

- Branch: `claude/sweet-hopper-l0d8xk`. Skill: `ui-ux-designer`, `react-ui-patterns`, `code-review` (4 rilievi, tutti corretti), `simplify`
  (percentili, periodo solito e lettura del log mappato in un punto solo). Isolamento fra tenant controllato a mano e con un test.
- Meta: righe "Tempi di ciclo", "Fornitori e rework" e "Qualità dei dati" ottenute dalle schermate e uguali al calcolo
  indipendente → misura: 87 valori su 87 (comando: `scripts/benchmark_bpic2019_screen.mjs`, poi `benchmark_bpic2019.py compare --scale`).
- Iterazioni: 1) 66 su 66 sull'estratto; 2) 86 su 87 con i file grandi: lo script leggeva prima della fine del ricalcolo → 87 su 87.
- Cosa è cambiato: passo "Confronti" nel percorso del log (non serve un disegno); scelta del periodo e dei casi tagliati nella
  qualità dei dati, valida per tutte le analisi del file e mai salvata nei template.
- Risultato che corregge il nostro racconto: i 21 giorni in più di "Sblocca pagamento" a parità di fornitore spariscono nella
  mediana; in media ne restano 11.
- Gate UX: schermate desktop e mobile aperte e lette, in `ux/M1/`. Corrette le intestazioni spezzate e una frase che affermava una causa.
- Limite: i casi tagliati si riconoscono solo se almeno metà dei casi apre o chiude con lo stesso passo.
- Prossimo passo: M2.

## 2026-12-22 — BENCH-01 benchmark pubblico BPIC 2019 — fatto (PR #269)

- Branch: `claude/sweet-hopper-l0d8xk`. Skill: `code-review` (5 rilievi, tutti corretti). Nessuna schermata cambiata; quelle del percorso sono state aperte e lette.
- Meta: ogni valore letto a schermo uguale al calcolo indipendente → misura: 40 su 40 (28 sull'estratto della demo,
  12 su 10.000 e 25.000 ordini del dataset originale).
- Iterazioni: 1) 20 su 28: gli 8 scarti erano di un'ora, perché il calcolo indipendente arrotondava e l'interfaccia
  taglia i minuti; allineata la regola di scrittura nel calcolo, non i numeri → 28 su 28; 2) prova di scala → 40 su 40.
- Decisione di Sohayb: conta solo ciò che si prova nel prodotto. Il percorso passa dalle schermate, senza API.
- Limiti trovati: file oltre 25 MB rifiutati (50.000 ordini e dataset intero); nessun confronto "a parità di" fornitore.
- Prossimo passo: PR.

## 2026-12-22 — UX-KPI analisi sulla tela come domande — fatto (PR #268)

- Branch: `claude/sweet-hopper-l0d8xk`. Skill: `dataviz`, `ui-ux-designer`, `react-ui-patterns`, `ui-visual-validator`,
  `code-review`.
- Origine: per Sohayb i KPI sulla tela erano poco intuitivi da configurare e da leggere, assi compresi. ProcessMind,
  Signavio e Celonis chiedono di scegliere metrica, grafico e dimensioni; qui si sceglie una domanda.
- Decisione di Sohayb: a prova di principiante, ma con il tenore ingegneristico. Ogni domanda porta il termine tecnico
  (cycle time, WIP, throughput) e "Come è calcolato"; nei risultati finali ci sono P50, P90 e P95.
- Un'unità leggibile per grafico (minuti, ore o giorni), date tonde sull'asse, zero sempre in vista, soglia ed esito
  se c'è un obiettivo. La tela iniziale lascia fuori le analisi che per quel processo sarebbero vuote.
- Confronti: i ritmi di una riga usano la stessa unità (prima "27 all'ora" accanto a "0,54 a settimana").
- Review: un vecchio indicatore non perdeva più il suo obiettivo; corretto con un test.
- Test: 475 frontend, 32 e2e desktop e 25 mobile. Schermate lette in `ux/kpi-domande`.
- Non toccato: "Attesa media" non somma le attese sugli eventi del disegno; "a costo invariato" anche senza costi.

## 2026-12-23 — Prova con due account — su `main` (PR #285)

- Meta: un account con in mano tutti gli id di un altro non legge, non cambia e non scopre niente.
- Trovato: il secondo consulente a creare «Lavazza» riceveva l'id `lavazza-2`, visibile nell'indirizzo, e sapeva che un altro
  lo segue già. Corretto con una coda casuale. Nessun'altra perdita su tutte le rotte con un id.
- La prova legge le rotte dall'app: ha segnalato da sola una rotta entrata lo stesso giorno con un'altra PR.
- Errore di processo, corretto con la PR #283: la #282 è entrata pochi minuti dopo la #258 con una seconda migrazione 0051, e da `main`
  il database non si aggiornava più. Prima di un merge si guarda se `main` è avanti, non solo se la CI è verde.
- Code review: 2 rilievi, corretti (due richieste insieme creavano due clienti uguali; il seed si fermava su un database usato).
- Skill: code-review. Prossimo: le prove sul server (SEC-19, 20, 22, 23, 24).

## 2026-12-23 — SEC-27 sessione — su `main` (PR #282)

- Trovato: dopo «Esci» il token restava valido fino alla scadenza e una sessione copiata si rinnovava per sempre; una scheda
  aperta restava aperta; disegni e scenari dei clienti restavano nel browser; una sessione rifiutata lasciava la pagina piena di errori.
- Fatto: sessioni chiuse sul server, uscita da tutti i dispositivi, un'ora senza attività, 24 ore dall'accesso, rientro spiegato.
- Decisione (mia, da rivedere con l'uso vero): un'ora e 24 ore.
- Code review: 5 rilievi, tutti corretti (richiesta a cavallo dell'uscita, rifiuti in sottofondo mentre si esce, servizio di accesso
  fermo preso per sessione finita, uscita senza rete lenta, `SESSION_MAX_HOURS` che non arrivava al container).
- Prova nel browser con due dispositivi dello stesso account. Trovato lì: nella conferma il fuoco andava su «Esci e cancella».
- Gate UX: `ux/sec-27/`, desktop e mobile.
- Skill: accessibility-audit, ui-visual-validator, react-ui-patterns, code-review, simplify e security-review a mano sul diff.
  Prossimo: prova da cima a fondo con due account.

## 2026-12-23 — SEC-26 abuso e limiti — su `main` (PR #280)

- Trovato provando: un anonimo faceva leggere all'app 28 MB a richiesta prima del 401; nessun limite di richieste, 300
  tentativi di fila sul link del cliente; un account poteva occupare tutti i 64 posti dell'app con la chat, tutta la coda
  delle simulazioni, il disco, e il tetto giornaliero di tutti caricando file. «Confronta ora» e la memoria non
  guardavano il limite di spesa.
- Fatto: `rate_limits.py` (ritmo e posti), identità prima del corpo, spazio dei file, code eque, quota per account.
- Decisione (mia, da rivedere con l'uso vero): i numeri. Sono larghi per una persona e stretti per uno script.
- Code review: 9 rilievi, tutti corretti (lunghezza dichiarata falsa che riapriva la lettura anonima, posto in chat liberato
  chiudendo la connessione, posizione in coda sbagliata, stesso file rifiutato a disco pieno, messaggio che consigliava una
  cosa impossibile, attesa senza spiegazione, due scenari da 20 ripetizioni rifiutati, registrazione persa, audio fuori quota).
- Limite: conteggi in memoria, per un solo processo. Piano e confronto in attesa per la quota non lo dicono ancora.
- Gate UX: `ux/sec-26/`, desktop e mobile.
- Skill: ui-visual-validator, react-ui-patterns, code-review, simplify e security-review a mano sul diff. Prossimo: SEC-27.

## 2026-12-23 — SEC-25 invii verso l'esterno, log e tracing — su `main` (PR #277)

- Trovato provando: con `OPENAI_BASE_URL` gli embedding andavano a un altro host mentre il registro diceva OpenAI; con
  `LANGSMITH_TRACING_V2` il tracing era acceso e il registro lo dava spento; un errore di Pydantic scriveva nel log il
  testo di un'intervista; ogni container usciva libero su Internet.
- Fatto: `private_logs.py`, client fissati sul registro, rete senza uscita più `egress`, log Docker con un tetto,
  tracce locali per 30 giorni, vocabolario dei token nell'immagine.
- Trovato dalla prova sui container: con due reti Docker dava a `egress` la via d'uscita chiusa. Serve `gw_priority`.
- Code review: 5 rilievi, tutti corretti (nomi di una parola e id dei progetti nei log, processi senza filtro,
  causa persa nelle degradazioni, percorsi nel log degli accessi, avvio più permissivo del varco).
- Limite: le richieste DNS escono ancora (DNS firewall, con la VM).
- Skill: code-review, simplify e security-review a mano sul diff. Prossimo: SEC-26.

## 2026-12-22 — SEC-21 container e supply chain — su `main` (PR #273)

- Branch: `claude/gifted-mayer-5dtcja`. Provato con Docker vero, stack da un database vuoto: `ops/container_check.sh`.
- Due errori che fermavano il primo avvio in produzione: `migrate` senza l'indirizzo dell'app e con troppa poca memoria.
- I file caricati si aprono in `file-reader`, che non ha segreti e non raggiunge database, motori né Internet.
- `transformers` 5.18 → 5.25 (vulnerabilità grave già corretta). Pacchetti di Prosimos bloccati per impronta.
- Code review: 4 rilievi, tutti corretti (file in arrivo nella memoria dell'app, salti di versione proposti da Dependabot,
  risposta compressa del lettore, lettore assente dal registro delle destinazioni).
- Skill: code-review, simplify e security-review a mano sul diff. Prossimo: SEC-25.

## 2026-12-22 — SEC-18 link del cliente — su `main` (PR #272)

- Branch: `claude/gifted-mayer-5dtcja`. Provato su un disegno finto: al cliente arrivavano il testo di uno script, l'email di
  un assegnatario e i passi interni di un sotto-processo, più la descrizione automatica di ogni salvataggio.
- Ora il disegno passa per un elenco di parti ammesse, le versioni portano solo la data e il link dura 30 giorni (prima 180).
- L'invio dice chi può aprire il link e fino a quando; tolto un avviso falso («il link di prima smette di funzionare») che
  compariva anche al primo link.
- Code review: 3 rilievi, tutti corretti (il sotto-processo ad hoc spariva dalla pagina, l'avviso di sostituzione poteva
  mancare, il link scaduto non si vedeva).
- Gate UX: invio, link scaduto e pagina del cliente letti su desktop e mobile, `ux/sec-18/`.
- Skill: react-ui-patterns, code-review, simplify e security-review a mano sul diff. Prossimo: SEC-21.

## 2026-12-22 — SEC-17 file caricati — su `main` (PR #270)

- Branch: `claude/gifted-mayer-5dtcja`. Un Excel di 180 KB portava l'app a 2,5 GB, un log di 400 KB oltre 3 GB; un DOCTYPE
  dopo un commento o in UTF-16 passava, come un file con l'estensione sbagliata.
- Ora i parser girano in un processo con limiti e senza password, il contenuto si controlla per intero e docling sta su una
  rete senza uscita.
- Iterazioni sulla memoria: 1) 384 MB → un Excel onesto da 100.000 celle rifiutato; 2) risposta a righe, una sola copia del
  foglio, un solo thread numpy → 150.000 celle con formule in 229 MB; 3) la risposta di docling costava 830 MB all'app →
  anche lei nel figlio, con 768 MB: 200 pagine da 300 celle l'una.
- Code review: 9 rilievi, tutti corretti (spazi prima del DOCTYPE, file onesti rifiutati, guasti della macchina attribuiti
  al file, UTF-16 senza BOM). Trovato anche un controllo quadratico sulle colonne dei log.
- Gate UX: rifiuto letto su desktop e mobile, `ux/sec-17/`.
- Skill: code-review, simplify e security-review a mano sul diff. Prossimo: SEC-18.

## 2026-12-22 — SEC-13, 14, 28, 30 e cancellazione completa — su `main` (PR #267)

- Branch: `claude/gifted-mayer-5dtcja`. Eliminare un'intervista lasciava riassunto, copia Mem0, affermazioni nel grafo,
  voce tra le Fonti e testo nelle code. Ora sparisce da ognuno di questi posti (migrazione 0023).
- SEC-30: l'app non possiede più le tabelle del workspace; un test prova che non può togliere la RLS.
- SEC-13 e 14: canary con due account su ogni lettura della memoria e del grafo.
- Code review: 4 rilievi, 3 corretti (intervista eliminata durante la lettura, contraddizioni che la citavano, nota
  breve che toglieva altre interviste dalla coda) e uno smentito dal test.
- Gate UX: avviso di eliminazione riletto su desktop e mobile, `ux/sec-15/`.
- Decisione di Sohayb: AWS si configura dopo. Pronti `ops/aws.md` e `ops/aws_check.py`, mai usati su un account vero.
- Skill: code-review, react-ui-patterns, simplify e security-review a mano sul diff. Prossimo: SEC-17.

## 2026-12-22 — LOG-02 quanto pesano i passi fuori dal disegno — fatto (PR #266)

- Branch: `claude/sweet-hopper-l0d8xk`, dopo la PR #263. Skill: `react-ui-patterns`, `ui-visual-validator`, `code-review`.
- Origine: nella demo servivano numeri che DeliR non mostrava. Decisione di Sohayb: in demo solo ciò che c'è nel prodotto.
- Per ogni attività del log che il disegno non ha: durata mediana dei casi arrivati alla fine del disegno, con e senza
  quel passo. Servono almeno 10 casi per parte; altrimenti il passo resta elencato senza confronto. La schermata dice
  che è un legame, non una causa.
- Misura sull'estratto BPIC 2019 imballaggi (3.427 casi): "Sblocca pagamento" 106 giorni contro 84; "Annulla fattura
  registrata" 175 contro 90.
- Test: 88 backend (eventlog), 44 frontend, 18 e2e su desktop e mobile. Schermate lette in `ux/steps-outside-design`.
- Code review: rilievi corretti (fra cui la lentezza con migliaia di nomi di passo diversi). `simplify` non eseguita come skill.
- Demo: `docs/launch/demo-acquisti.md` e `scripts/demo_acquisti.py`, sull'estratto `datasets/bpic2019-demo`.
- Prossimo passo proposto: la stessa lettura per fornitore o categoria (attributi già importabili, non ancora usati).

## 2026-12-22 — SEC-11 ogni password del database in un solo servizio — unito (PR #265)

- Branch: `claude/gifted-mayer-5dtcja`. Prima il container dell'app aveva anche le password di chi possiede lo schema e
  di chi legge le code di tutti. Ora stanno in `migrate` e `worker`.
- Il test sulle viste ha trovato un buco vero: i payload messi da parte erano leggibili dall'app per ogni consulente.
- Misure: worker vero avviato e fermato con SIGTERM in 1 s, 185 MB; compose risolto, ogni password in un servizio solo.
- Code review: 7 rilievi importanti e uno di sicurezza già presente, tutti corretti (stato del grafo letto per il
  consulente sbagliato, segnale di vita del worker, ripristino sopra uno schema più nuovo, id Mem0 persi).
- Gate UX: non applicabile (stessa forma dei dati; il pannello Stato conta ora solo le proprie code).
- Skill: code-review, security-review a mano sul diff. Prossimo: SEC-13 e SEC-14.

## 2026-12-22 — LOG-01 tempi e doppioni dei log importati — fatto, PR #263

- Branch: `claude/sweet-hopper-l0d8xk`. Skill: `react-ui-patterns`, `ui-visual-validator`, `code-review`.
- Origine: prova di BPIC 2019 come caso reale (richiesta di Sohayb). Regole generali, niente di specifico del dataset.
- Tempi: senza l'ora di inizio attesa e lavorazione sono assenti ("Non misurabile"), non più 0 e tutto il ciclo. Con
  gli inizi solo su una parte degli eventi si misurano sugli eventi che li hanno (per attività) e sui casi completi (per
  il processo, `timedCases`). Le analisi miste salvate prima risultano non misurabili finché non si riapplica il mapping.
- Doppioni: si toglie una riga solo se è uguale in ogni colonna del file, e conta fra le escluse. Gli eventi uguali per
  caso, attività, momento e risorsa ma con altri dati diversi restano; il consulente può unirli con un pulsante
  (`merge_repeated`, salvato con il mapping).
- Misura: BPIC 2012 W, Pharmacy, Procure to Pay e Insurance Claims con inizio e fine danno gli stessi numeri di prima.
  Estratto di BPIC 2019 (312.554 righe): eventi tenuti da 135.019 a 182.995; 129.559 righe uguali in tutte le colonne
  dell'estratto restano tolte, e dai dati non si sa se sono copie o registrazioni vere.
- Test: 937 backend (eventlog e simulazione), 459 frontend, 16 e2e su desktop e mobile. Schermate lette in
  `ux/log-times-duplicates`.
- Code review: 3 rilievi, tutti corretti. `simplify` non eseguita come skill.
- Decisione aperta: BPIC 2019 come demo di acquisti. Limite noto: file fino a 25 MB.

## 2026-12-22 — SEC-28, SEC-29 e CI, dalla seconda review — unito (PR #264)

- Branch: `claude/gifted-mayer-5dtcja`. SEC-28 riprodotto (3 percorsi su 5 uscivano dalla cartella) e corretto.
- SEC-29: provata una migrazione che confrontava le date, scartata: progetti e processi non ne hanno una.
  Resta il controllo a mano nel runbook.
- CI: prova di ripristino non piu' saltabile, porte di Supabase riservate.
- Gate UX: non applicabile. Prossimo: SEC-11.

## 2026-12-22 — SEC-06 il database separa gli spazi — unito (PR #262)

- Branch: `claude/gifted-mayer-5dtcja`, dopo la PR #261.
- Prima l'isolamento del database `workspace` stava solo nei filtri scritti in Python, salvo `episodes` e `sources`.
- Ora `0047_workspace_rls` mette la policy su ogni tabella con `tenant_id`, e ogni transazione dice di chi è.
  Code, link pubblici, registro dei consumi e migration dichiarano quando guardano fra tutti.
- Trovato dai test: scegliere un id nuovo richiede di vedere anche quelli occupati altrove (`unique_id`, chat, azioni
  di review), altrimenti il salvataggio falliva.
- `code-review`: tre rilievi, corretti. L'import dei vecchi SQLite perdeva le righe degli altri spazi e azzerava i
  contatori degli id; i conti di un solo spazio leggevano il registro di tutti. `security-review` senza rilievi.
- Migration provata avanti e indietro (0047, 0046, 0044) su un database temporaneo.
- Misura: suite backend 4.280 superati, 51 saltati. mypy e ruff puliti.
- Sohayb ha confermato la scelta (B7 di `deployment-and-tenancy.md`).
- Prossimo passo: SEC-11.

## 2026-12-22 — SEC-15 cancella solo la persona — su `main` (PR #261)

- Branch: `claude/gifted-mayer-5dtcja`, dopo la PR #260. Skill: `react-ui-patterns`, `code-review`,
  `security-review`, `simplify`.
- Prima: `delete` passava con `confirm_destructive_action=True` scritto dal modello, e `forget` si poteva
  confermare nello stesso turno. Bastava un documento con istruzioni nascoste.
- Ora i tool propongono e la persona elimina dalla chat. Il test ostile chiama ogni tool di evidenza con ogni
  conferma inventata: non sparisce niente. Una richiesta cambiata dopo essere stata mostrata è rifiutata.
- Più interviste chieste insieme finiscono in un elenco solo; eliminare toglie anche il file originale, che prima
  restava su disco.
- Misura: suite backend 4.269 superati, 51 saltati; frontend 932; 36 E2E Chromium.
- Gate UX: `ux/sec-15/`, desktop e mobile letti. Il primo giro mobile mostrava il testo una lettera per riga: era
  l'avviso condiviso `InlineNotice`, corretto per tutti gli usi.
- `code-review` ha trovato tre difetti, corretti: le proposte fatte nello stesso messaggio si scontravano (ora una
  transazione con un blocco per conversazione); l'agente poteva rinominare un'intervista prima di proporla (ora si
  legge anche il nome di salvataggio); l'avviso prometteva più di quello che elimina.
- Prossimo passo: SEC-06.

## 2026-12-22 — SEC-02…05 accesso, checkpoint, cancellazione, token — chiuso, PR #260

- Branch: `claude/gifted-mayer-5dtcja`, dopo la PR di SEC-01.
- Misura: suite backend 4.261 superati, 51 saltati; frontend 927 superati, typecheck e lint puliti. Bundle
  costruito con `VITE_DELIR_ADMIN_TOKEN` e `VITE_DELIR_API_TOKEN` canary: 0 file li contengono.
- SEC-02: con `DELIR_AUTH_PROVIDER=token` l'app parte solo in `staging` e `prod-sim`, e con un solo tenant.
- SEC-03: la chiave dei checkpoint porta sempre lo spazio di lavoro; `0046_checkpoint_owner` rinomina quelli
  esistenti dal proprietario scritto in `chat_sessions`.
- SEC-04: più ampio della review. Eliminare un processo, un progetto o un cliente lasciava le sue chat, e gli id
  si riusano: un processo ricreato con lo stesso nome le ritrovava. Ora chat e checkpoint si tolgono insieme; se
  un agente sta rispondendo la cancellazione risponde 409 e non toglie niente.
- SEC-05: via il token admin e i token `VITE_` dal frontend.
- Review: `code-review` (2 rilievi corretti: la cancellazione non vedeva un turno in corso in un altro scope dello
  stesso thread; `DELETE /v1/workspace` lasciava interviste ed evidenze), `security-review` e `simplify` a mano sul
  diff, senza agenti: nessuna modifica. `.ast-grep-rules/`: un rilievo gia' presente su `main` in `agent_runtime.py`.
- Prossimo passo: SEC-15, scheda in `HANDOFF.md` § SEC.

## 2026-12-22 — SEC-01 episodi per spazio di lavoro — fatto, PR #259

- Branch: `claude/gifted-mayer-5dtcja`. Skill: `code-review`, `security-review`, `simplify`.
- Meta: letture, ricerche, modifiche e cancellazioni incrociate degli episodi bloccate. Prima: 12 test su 14
  falliti, difetto riprodotto anche dal tool dell'agente. Dopo: 14/14; suite intera 4.246 superati, 51 saltati
  (senza Neo4j in locale).
- Cosa è cambiato: `tenant_id` su `episodes`, filtro in ogni query, RLS con FORCE su `episodes` e `sources`
  (`0045_episode_tenant`), cartelle dei testi per tenant. Gli episodi senza proprietario dimostrato restano in
  quarantena (`tenant_id` NULL): come assegnarli in `docs/deployment-and-tenancy.md`, B7.
- Trovato dalla code review: il rifiuto dei tool di progetto e processo conteneva l'intervista rifiutata.
  Corretto, 12/12 test (12/12 falliti senza la correzione).
- Security review: nessuna vulnerabilità nuova nel diff. Il backup legge dal superuser, la RLS non lo svuota.
- Decisioni: tutti i 27 controlli devono arrivare a PASS (Sohayb).
- Prossimo passo: SEC-02…05, tabella in `HANDOFF.md` § SEC.

## 2026-12-18 — DRIFT-01 benchmark del drift — fatto

- Branch: `ccr-f1117eef-2iqafa`. Codice in `tests/simulation/benchmark/drift/` (solo ricerca).
- Baseline pubblicate (Adams et al., VLDB 2023, `cdrift-evaluation`): A) dai rilevamenti pubblicati
  la tabella `evaluation_measures200.csv` rifatta con il metro del framework: F1 e ritardo degli 8
  approcci coincidono; B) RINV, PGM, LCDD, ADWIN J rieseguiti all'impostazione della tabella sui 24 log
  senza rumore: stessi cambi su 24/24 e stessa F1; poi EMD e J-Measure, anche loro 24/24 e stessa F1.
  Tutte le 8 baseline riprodotte prima di misurare DeliR.
- Meta: F1 con tolleranza dichiarata, ritardo medio, falsi allarmi per 1.000 casi sui tre set, baseline
  riprodotte. Misura ottenuta: tabella sotto (`measure.py score`, file in `<cache>/drift01/score.json`).

| Set | Rilevatore | F1 | Precisione | Richiamo | Ritardo medio (casi) | Falsi allarmi / 1.000 casi | F1 senza rumore |
| --- | --- | --- | --- | --- | --- | --- | --- |
| cdrift (90) | `delir` | 0,708 | 0,938 | 0,568 | 65,9 | 0,029 | 0,677 |
| cdrift | `delir_seg` | 0,422 | 0,274 | 0,924 | 34,7 | 1,873 | 0,667 |
| cdrift | EMD (pubbl.) | 0,849 | 0,866 | 0,833 | 53,3 | 0,098 | 0,833 |
| cdrift | Window Count | 0,771 | 0,945 | 0,652 | 67,0 | 0,029 | 0,743 |
| cdrift | PGM | 0,767 | 0,890 | 0,674 | 70,1 | 0,064 | 0,765 |
| cdrift | J-Measure | 0,763 | 0,698 | 0,841 | 59,2 | 0,278 | 0,790 |
| cdrift | ADWIN J | 0,611 | 1,000 | 0,439 | 91,6 | 0,000 | 0,750 |
| cdrift | RINV | 0,580 | 0,677 | 0,508 | 55,8 | 0,185 | 0,864 |
| cdrift | LCDD | 0,577 | 0,433 | 0,864 | 81,0 | 0,861 | 0,674 |
| cdrift | ProDrift | 0,541 | 1,000 | 0,371 | 7,0 | 0,000 | 0,596 |
| existential (44) | `delir` | 0,500 | 0,656 | 0,404 | 14,4 | 0,030 | — |
| existential | `delir_seg` | 0,571 | 0,566 | 0,577 | 21,0 | 0,063 | — |
| existential | RINV | 0,471 | 1,000 | 0,308 | 1,0 | 0,000 | — |
| existential | LCDD | 0,323 | 1,000 | 0,192 | 0,8 | 0,000 | — |
| existential | PGM | 0,282 | 0,222 | 0,385 | 77,7 | 0,191 | — |
| cdlg (1.250) | `delir` | 0,136 | 0,272 | 0,091 | 82,0 | 0,117 | 0,130 |
| cdlg | `delir_seg` | 0,486 | 0,324 | 0,972 | 28,7 | 0,980 | 0,456 |
| cdlg | PGM | 0,520 | 0,511 | 0,530 | 96,0 | 0,244 | 0,471 |
| cdlg | RINV | 0,464 | 0,383 | 0,588 | 44,2 | 0,457 | 0,655 |
| cdlg | LCDD | 0,452 | 0,329 | 0,723 | 60,0 | 0,710 | 0,665 |

- Lettura: i riferimenti sono all'impostazione migliore scelta a posteriori sui log di `cdrift` (ottimisti
  lì); DeliR ha i parametri di B3.3 fissati prima. `delir` è prudente (pochi falsi allarmi) ma trova un
  cambio al massimo per log: a metà classifica su cdrift, primo su existential, ultimo su CDLG (fino a tre
  drift per log, graduali contati due volte). `delir_seg` trova quasi tutti i cambi (92-97%) ma sul rumore
  taglia troppo (1,9 falsi allarmi ogni 1.000 casi su cdrift). Nessuno dei due è pronto per B8 senza
  lavoro: serve un criterio d'arresto della segmentazione robusto al rumore (punto da aprire, non qui).
- Tempi: `delir` circa 1-2 s per log; EMD, J-Measure, Window Count e ProDrift 200-670 s per log.
- Cosa è cambiato: `tests/simulation/benchmark/drift/` (framework, reproduce, detectors, sets, delir, measure,
  test_drift, test_framework). `cdrift-evaluation` non ha licenza: si usa dalla cache, mai copiato.
- Skill: `code-review`, `simplify` (nessuna skill frontend: punto non visibile al cliente).
- Decisioni (con chi le ha prese): tolleranza 200 e set `cdrift` = i 90 log della tabella (Claude, scritte
  nella scheda prima della misura); riferimenti su CDLG ed existential limitati a RINV, PGM, LCDD per il costo
  degli altri (Claude).
- Prossimo passo: B8 deve scegliere il rilevatore; un criterio d'arresto per `delir_seg` si misura con
  questi script.

### Scheda DRIFT-01 (scritta il 2026-12-18, prima di misurare DeliR)

- Metro: `cdrift-evaluation` (assegnazione un-a-uno entro la tolleranza). Tolleranza dichiarata:
  **200 casi** (quella della tabella pubblicata). Misure per set: precisione, richiamo, **F1**
  (sommando veri positivi e rilevamenti su tutti i log), **ritardo medio** in casi sui veri positivi,
  **falsi allarmi ogni 1.000 casi** analizzati. Anche per gruppo (sorgente, famiglia, con e senza rumore).
- Set: `cdrift` = i 90 log della tabella (atomici di Ostovar, Ceravolo non composti, Bose; gli stessi
  file di `cdrift-set`), verità di `algorithm_results.csv`; `cdlg` = i 1.250 log di `cdlg-drift-val`
  (302 senza drift), verità nell'intestazione; `existential` = i 44 log di `existential-drifts`,
  verità in `drift_info.csv`. Un drift graduale conta due cambi, inizio e fine, come nei set.
- Ordine dei casi: quello del file (come li conta il framework).
- DeliR: `delir` = `change_point` di B3.3 così com'è (G-test sulle scelte, p < 1e-6, almeno 10% e 30
  casi per parte, griglia di 40 tagli; un cambio al massimo); `delir_seg` = lo stesso test riapplicato
  a ciascuna parte finché trova cambi. Nessun parametro si ritocca dopo la misura.
- Riferimenti sugli altri set: RINV, PGM, LCDD all'impostazione della tabella (scelta sui log di
  `cdrift`, quindi ottimista lì); su `cdrift` anche i valori pubblicati di tutti gli 8.
- Meta del piano: misurare. Nessuna soglia di F1 per DeliR è fissata dal piano: il risultato decide
  se B8 può usare questo rilevatore o ne serve un altro.

## 2026-12-18 — GT-01 DeliR Ground Truth Benchmark — fatto

- Branch / PR: `ccr-f1117eef-2iqafa`.
- Meta: generatore SimPy indipendente con le 8 dimensioni; almeno 50 aziende x 3 interventi con
  To-Be nascosto; almeno 2 generatori non Prosimos; cause delle attese e parametri veri salvati;
  sviluppo separato dalla validazione finale congelata per hash. Misura ottenuta: 64 aziende (38 di
  sviluppo, 26 finali) x 3 interventi = 192 To-Be veri; generatori SimPy, Declare (MINERful) e SimBank;
  ogni azienda copre tutte le varianti delle 8 dimensioni in entrambi gli split; 26 aziende finali in
  `protocol/gt01.lock.json` (impronta in PROTOCOL.md §13), congelate prima di qualsiasi misura;
  26 test del generatore verdi (`pytest --noconftest tests/simulation/benchmark/ground_truth`).
- Iterazioni: 1) primo build di sviluppo: un modello Declare senza esecuzioni (end su un'attività che
  chiede una risposta) → filtro `_consistent` e nuova estrazione; 2) riepilogo degli effetti: il
  routing su uno XOR d'eccezione spostava metà dei casi nell'eccezione (+300 h, To-Be in sovraccarico)
  → riduce il ramo con lavoro, 102 interventi su 105 con effetto oltre 2 SE; 3) code review: aziende
  finali rigenerabili dal seme in memoria → `sample.plan`/`simbank_adapter.companies` le rifiutano fuori
  da `protocol.freezing` e `final_evaluation`; javac concorrente; classpath non portabile; 4) simplify.
  Due build di sviluppo consecutivi danno le stesse impronte per tutte le aziende SimPy e Declare.
- Cosa è cambiato: `tests/simulation/benchmark/ground_truth/` (company, simpy_generator, interventions,
  sample, truth, observe, declare_adapter + Xeger.java, simbank_adapter, build, manifest.json, test);
  `protocol.py` con il terzo lucchetto, `generated_split_open` e `freezing`; CI: step SimPy nel job Prosimos.
- Skill: `code-review`, `simplify` (nessuna skill frontend: punto non visibile al cliente).
- Decisioni (con chi le ha prese): dimensioni dello split e semi (Claude, scritte in PROTOCOL.md §13);
  un effetto controintuitivo resta verità del generatore (gt01-dev-006, una persona in più a monte
  allunga di 0,3 h il ciclo per le attese di fine turno a valle).
- Prossimo passo: CF-01 sulle aziende di sviluppo; le finali si aprono una volta a selezione congelata.

## 2026-12-17 — B3.1 arrivi non stazionari — in corso

- Branch: `ccr-9d2a9271-ssadgn` (lo stesso di B3.3, PR #247 in CI). Ripresa per decisione di
  Sohayb ("procedi con B3.1"), dopo la sospensione di B3.3 in attesa degli arrivi.
- Branch aperti rispetto a `main`: solo `claude/festive-bell-8ni1xo` (P2, lavoro aperto di
  un'altra sessione, 8 avanti / 24 indietro) ha commit non su `main`: non toccato. Il branch di
  B3.1 (`claude/sleepy-dijkstra-3m7c5n`) non esiste più; il suo lavoro è su `main`.
- **C3 non si misura com'è scritta.** La cache degli scenari SIMOD di B3.1
  (`/var/tmp/delir-b3_1`) è persa e SIMOD non ha seed: rifare la discovery darebbe una base
  diversa da quella di C1 e C2. Dal 2026-12-15 il §5 vuole poi `train_validation_complete` per
  ogni scheda nuova. C3 resta scritta e non misurata; la sostituisce C4, stesso candidato.
- **Driver.** `b3_1/run.py` ha la fase `validation_complete`. Gli scenari `simod_diff` e
  `simod_extr` si copiano dalla cache di G3b solo se l'input della discovery è identico byte per
  byte (vero su tutti i 24 log, controllato prima della misura). Sono gli stessi che B3.3 ha
  misurato come base.

### Scheda B3.1-C4 (scritta il 2026-12-17, prima della misura di C4)

Uguale a C3 (candidato, basi, primarie, guardie, letture dichiarate, misura). Cambiano tre cose.

| Campo | Contenuto |
| --- | --- |
| Ipotesi | quella di C3: estraendo i giorni donatori solo dalle ultime settimane dell'input, gli arrivi seguono l'andamento e non pescano giorni vuoti di un passato lontano |
| Candidato | `simod_extr_recent` (`recent_day_blocks`, 28 giorni interi), invariato da C3 |
| Divisione | `validation_complete` (§5 dal 2026-12-15): casi iniziati prima di fine − L, L = 95° percentile delle durate dei casi maturi; l'ultimo 20% è la validazione |
| Basi | `simod_extr` (scenario della cache di G3b), rimisurata in questa fase; `naive` per informazione |
| Regola | la meta del 2026-11-27: contro `simod_extr` CAR vince sulla maggioranza dei log dove è identificabile e non perde su nessuno; AED non perde su nessun log; W1, NGD, RED, CED non perdono su più di un log; costo al massimo il doppio; VAL-01 uguale. CED conta su tutti i log: l'esenzione di B3.3 (CAR della base > 48 h) non vale qui, perché gli arrivi sono proprio il componente sotto misura |
| Log | i 24 log di sviluppo senza bpic2012 (SIMOD oltre 12 GB, escluso dalla meta) |

- **Valutazione sulla validazione n. 4 di 20** (la stessa riservata a C3, mai usata). Se GO,
  test con la stessa regola; poi B3.3 scheda 4 (`b33_m2n`) sugli arrivi di C4.

### Esito di C4 in validazione: NO-GO (2026-12-17)

- Comando: `b3_1/run.py --phases validation_complete --configs naive simod_extr simod_extr_recent`,
  due processi, 6 minuti in tutto. La base `simod_extr` rimisurata coincide con quella di B3.3
  su tutti i 24 log e tutte le metriche (stesso scenario, stesso seed).
- **Correzione del confronto.** In G3b due risultati identici con IC nulli (0 contro 0) contano
  come sconfitta (`within_intervals` usa `<`). B3.2 lo aveva già aggirato senza toccare G3b. Ora
  B3.1 usa lo stesso aiuto (`b3_2/report.py::ties_for_identical`). Toglie sconfitte finte: CAR su
  Insurance_Claims_5_timers (0 contro 0), NGD su 4 log Insurance, CED su 2 log Pharmacy. I
  verdetti di C1 e C2 non cambiano.
- **Meta del 2026-11-27 contro `simod_extr`, 23 log** (bpic2012 escluso):
  - CAR vince su 10, pari su 12, **perde su BPIC_2012_W** (21,6 h contro 5,74).
  - **AED non perde su nessun log** (vince su 5): era il punto debole di C2.
  - NGD e CED: nessuna sconfitta.
  - **W1 e RED perdono su 4 log**: Insurance_Claims, _1_timer, _3_timers, _5_timers_after.
  - Costo e VAL-01 nella regola.
- **Valutazione n. 5 di 20 (diagnosi, sui dati di validazione).**
  - **Insurance_Claims (W1, RED).** Il log è un solo lunedì; la validazione sono i casi arrivati
    dalle 11:00 alle 11:31, finiti entro le 12:12. SIMOD ha imparato dal fit calendari delle
    risorse lunedì 09-12 (l'ultimo evento del fit finisce alle 11:39). Con gli arrivi giusti
    (CAR ~0) 41 casi su 100 escono dalle 12:00 e aspettano una settimana: W1 da 0 a 66 h.
    La base evita il problema solo perché il suo calendario degli arrivi (lunedì 09-11) manda
    tutti i casi al lunedì dopo alle 9 (CAR 163 h): giusta per la ragione sbagliata.
    Gli arrivi non possono correggerlo. Il difetto è nei calendari delle risorse (B3.4), e su
    questi 4 log blocca la meta per qualunque componente degli arrivi che metta i casi al
    momento giusto.
  - **BPIC_2012_W (CAR).** Il fit ha meno di 28 giorni interi (W42-W46 del 2011), quindi C4 è
    identico a C2. Gli arrivi del fit crescono (389, 344, 382, 488 casi a settimana). I 412
    casi della validazione arrivano in 4,4 giorni; i giorni donatori, a circa 78 al giorno,
    li spargono fino al lunedì dopo.
- **Review del codice di B3.1** (skill `code-review`, `simplify`; `backend/CODE_QUALITY.md`,
  `.ast-grep-rules/` senza segnalazioni):
  - `adopt` prende la coppia SIMOD diff/extr intera e solo se non c'è nessuna discovery locale;
    copia in una cartella temporanea e la rinomina, così `meta.json` non resta senza il resto.
  - Un solo wrapper per le schede di G3b con i pari; fase di default `validation_complete`.
  - Non applicati:
    - mappa delle fasi e aiuto dei pari in un modulo comune con B3.3/B3.2: tocca codice
      fuori dal diff;
    - `adopt` con `prepared.input_csv`: minore.
  - Falso positivo: "la cache di G3b non ha `validation_complete`". Ce l'ha: l'ha scritta B3.3.

## 2026-12-17 — B3.3 control flow sound — sospeso NO-GO (schede 1, 2 e 3) fino a B3.1

- Branch: `ccr-9d2a9271-ssadgn`, dal `main` con la PR #240. Meta di `PLAN.md`: ogni modello scoperto supera
  VAL-01; NGD pari o migliore di SIMOD sui log del protocollo.
- **Diagnosi prima della scheda** (solo sull'input della discovery di Insurance_Claims, nessun dato di
  validazione): il modello di SIMOD (Split Miner 1, 40 iterazioni sulla 2-gram distance) è una sequenza dritta
  di 7 attività, senza gateway; nel log il 40% dei casi finisce prima (C, CRD, CRDA). Tutti i casi simulati
  fanno il percorso intero: NGD 0,198 sull'input contro 0,012 del candidato qui sotto, W1 uguale (0,415). In G3b
  SIMOD non supera VAL-01 su bpic2013_incidents e su AcademicCredentials test.
- **Sovrapposizioni nel tempo** (train): 9 log hanno attività in parallelo nello stesso caso (Insurance_Claims
  tranne 3 e 5 timer, tutti i Loan_Application, bpic2012 32-71%, AcademicCredentials 32%); un modello di sole
  scelte allungherebbe lì i casi.
- **Scheda B3.3-1 — control flow sound per costruzione** (scritta prima della misura):

  | Campo | Contenuto |
  | --- | --- |
  | Ipotesi | un control flow che tiene i percorsi osservati (catena di Markov del primo ordine sui passi del caso, con le frequenze osservate, fine compresa) e i paralleli trovati dal tempo (sovrapposizione, oppure i due ordini nei casi con una esecuzione ciascuna con durata) è sound per costruzione e riproduce i percorsi meglio di Split Miner, che perde rami e a volte non chiude |
  | Candidato | `b33_flow` di `b3_3/run.py`: il BPMN di `b3_3/discovery.py` dato a SIMOD con ritardi estranei come modello (come G3b fa con il modello della variante senza ritardi), probabilità delle scelte quelle osservate. Parametri fissati qui, senza ricerca: soglia di sovrapposizione 0,3, quota di ciascun ordine 0,1, supporto 1% dei casi |
  | Base | `simod_extr` (la migliore di G3), misurata qui sulla stessa cache delle discovery. "B = A" riportato per informazione, non è una base della meta (come B3.1) |
  | Metrica primaria | NGD |
  | Guardie | W1, RED, AED, CED, CAR; tempo e memoria |
  | Log | i 25 di sviluppo; NGD conta dove è identificabile (§4). bpic2012: la base è fuori budget in G3b (oltre 12 GB, oltre 2 h): se il candidato gira, la base perde per il §6; se nemmeno il candidato gira, il log si esclude e si scrive (come B3.1) |
  | Fasi | `validation_complete` (validazione su casi completi del §5, regola per le schede nuove), poi `test` una volta se GO |
  | Regola GO | la meta di `PLAN.md` con le condizioni del §7: in validazione e poi in test (1) il modello del candidato supera VAL-01 su ogni log dove è misurato; (2) NGD non perde (IC 95% separati) su nessun log dove è identificabile; (3) nessuna guardia perde su più di un log; (4) tempo e memoria nel budget e al massimo il doppio della base. Un candidato fallito o fuori budget perde su tutte le metriche di quel log (§6). Accanto, per informazione, la regola standard del §7 (NGD vince sulla maggioranza) |

  Valutazioni in validazione: 1 su 20 per log.

- **Esito scheda B3.3-1, `validation_complete`: NO-GO** (`b3_3/results.md`, `b3_3/verdicts.json`). VAL-01 supera
  su tutti i 24 log misurati; NGD vince su 13, pari su 5, **perde su 4** (Loan_Application, _1_timer, _3_timers,
  _5_timers_after); guardie che perdono su più di un log: CED 6 (Insurance_Claims, _1, _3, _5_after,
  Procure_to_Pay, _5_after), W1 3, AED 3, RED 2; CAR mai. Costo: discovery da 2,5 a 10 volte più veloce della base
  (il modello di SIMOD differenziale non serve), picco uguale o minore. Le vittorie su NGD sono larghe: BPIC 2017 W
  0,206 contro 0,346, BPIC 2012 W 0,152 contro 0,492, Procure_to_Pay 0,05-0,08 contro 0,22-0,28, Insurance 0,03-0,08
  contro 0,13-0,21.
- **bpic2012 non lanciato**: il verdetto non può cambiare (un log in più non toglie le sconfitte), e la base
  costa oltre 2 h e 12 GB. Si lancia con la scheda che arriva a GO sugli altri 24.
- **Correzioni dopo la code review, prima del verdetto** (nessuna cambia le distanze): lo scenario di SIMOD e il
  nostro devono avere le stesse scelte; il picco della discovery del flusso si misura con `tracemalloc` (prima
  era la memoria residente del driver: rimisurato `b33_flow` sui 24 log con `--force`, solo la simulazione rifatta,
  stesse distanze); la meta controlla anche il budget del §6 sulla discovery del candidato. Il report usa la
  regola di B3.2 per i pari (due risultati identici sono pari: con quella di G3b una metrica deterministica con la
  stessa media, IC largo zero, conta come sconfitta; era così su W1 di Insurance_Claims e su CED di 4 Pharmacy).
  G3b non si tocca.
- Skill usate: `code-review`, `simplify` (alla chiusura). Nessuna superficie per il cliente: niente gate UX.
- **Diagnosi dopo la scheda 1** (dai risultati misurati e dall'input della discovery; nessuna valutazione nuova):
  - *CED non è il control flow.* SIMOD non ha seed: rilanciato sul nostro modello rifà anche calendari, risorse
    e ritardi (Procure_to_Pay: la base ha calendari 9-17, il candidato calendari spezzati; i timer dei ritardi
    cambiano su 6 log). La scheda 1 non cambiava "solo il control flow" come diceva l'ipotesi. Rimedio pronto,
    `b33_flow2`: il nostro BPMN con tutto il resto dello scenario della base (calendari, risorse, durate, arrivi,
    ritardi e i loro timer, legati per nome di attività), senza un secondo SIMOD. In-sample sull'input CED torna
    pari o migliore (Insurance_Claims 0,007 contro 0,016; Procure_to_Pay 0,116 contro 0,141).
  - *I Loan.* Due cause, dalle repliche misurate di Loan_Application_1_timer: (1) «AML Check ∥ Check credit
    history» è parallelo solo per la regola dell'ordine (12,5% dei casi nell'ordine minore, sovrapposizione 25%):
    simulato, l'ordine si inverte in metà dei casi, nei dati quasi mai; (2) il secondo parallelo (Prepare
    acceptance pack → Approve and send acceptance pack ∥ Prepare home insurance quote → Approve and post home
    insurance quote) resta una catena di Markov del primo ordine e produce percorsi che saltano «Prepare home
    insurance quote». La scheda 1 lo scartava perché «Prepare acceptance pack» viene sempre prima di «Approve and
    post»: le coppie non concorrenti uniscono i quattro in un ramo solo. Rimedio pronto: rami per partizione
    (`blocks(..., partition=True)`), la partizione che più concorda con la concorrenza.
  - *Prova in-sample sull'input* (3 repliche, parametri della base trapiantati; NGD): Loan_Application base
    0,122, scheda 1 0,142, senza regola dell'ordine e con partizione 0,110; Loan_Application_1_timer base 0,185,
    con partizione 0,128; **Loan_Application_5_timers_after base 0,164, tutte le varianti 0,27-0,30**;
    AcademicCredentials base 0,187, tutte 0,326 (NGD lì è NOT VALIDATED). Sullo stesso log la scheda 1 era migliore
    in-sample (0,145) e peggiore in validazione (0,267): l'in-sample non predice la validazione sui Loan. Nei
    paralleli l'ordine degli eventi (inizio, fine) lo decidono le durate simulate, e la NGD a 3-grammi lo conta.
  - Nessuna scheda 2 scritta: nessuna variante prova di battere la base su tutti i Loan, e misurarne una a caso
    consumerebbe budget di validazione. Domande aperte in `HANDOFF.md`.
- **Prova in-sample della scheda 2** (solo sull'input della discovery, 3 repliche, parametri della base
  trapiantati; nessuna valutazione spesa). Variante «ordini come scelta»: un blocco diventa una scelta esclusiva fra
  gli ordini osservati delle sue attività, con le loro frequenze (`to_bpmn(model, sequences=True)`), rami per
  partizione. NGD base → variante: Loan_Application 0,122 → 0,036, _1_timer 0,185 → 0,041, _3_timers 0,240 → 0,034,
  _5_timers 0,243 → 0,037, **_5_timers_after 0,164 → 0,038**; Insurance 0,19-0,21 → 0,006-0,016; Procure_to_Pay
  0,21-0,25 → 0,016-0,027; Pharmacy 0,015-0,037 → 0,012-0,016; BPIC 2017 W 0,289 → 0,154; BPIC 2012 W 0,493 → 0,053;
  bpic2013 0,693 → 0,190. Batte la base su NGD su tutti i 23 log provati (AcademicCredentials no, NGD lì NOT
  VALIDATED). **Rischio sulle guardie**: W1 peggiora in media su Loan_Application (4,3 → 9,6), _3_timers
  (12,8 → 17,8), _5_timers, i Pharmacy 3/5/5_after e soprattutto BPIC 2017 W (16,9 → 49,3); RED su Loan_Application
  e BPIC 2017 W. Diagnosi: non sono i ritardi (i timer della base su Loan hanno medie di minuti) né le
  sovrapposizioni (la variante «ondate», che tiene in parallelo chi si sovrapponeva, ha lo stesso W1 su
  Loan_Application e perde NGD su _5_timers_after, 0,191): i parametri temporali di SIMOD sono stimati per la sua
  struttura, e con la nostra la coda dei tempi di ciclo si allunga (BPIC 2017 W: 90° percentile 640 h reale, 621
  base, 737 variante). Si misura lo stesso: l'ipotesi è sul control flow e la meta di `PLAN.md` è NGD; le guardie
  con 10 repliche e gli IC decidono.
- **Scheda B3.3-2 — ordini osservati come scelta** (scritta prima della misura):

  | Campo | Contenuto |
  | --- | --- |
  | Ipotesi | il control flow della scheda 1 perde sui Loan per l'ordine degli eventi dentro i paralleli (lo decidono le durate simulate) e per i rami fusi; un blocco come scelta fra gli ordini osservati delle sue attività, con i rami per partizione, dato con tutto il resto dello scenario della base (calendari, risorse, durate, arrivi, ritardi e i loro timer), riproduce i percorsi meglio di Split Miner su ogni log e non sposta le altre distanze oltre una guardia |
  | Candidato | `b33_seq` di `b3_3/run.py`: `discover(..., partition=True)` e `to_bpmn(..., sequences=True)` di `b3_3/discovery.py`, trapiantato con `transplant` nello scenario di `simod_extr` (timer e risorse su ogni copia di un task). Parametri fissati qui, gli stessi della scheda 1, senza ricerca: soglia di sovrapposizione 0,3, quota di ciascun ordine 0,1, supporto 1% dei casi; partizione fino a 10 attività per blocco. Costo: discovery del flusso più quella della base |
  | Base | `simod_extr`, gli stessi risultati della scheda 1 (stessa cache delle discovery) |
  | Metrica primaria | NGD |
  | Guardie | W1, RED, AED, CED, CAR; tempo e memoria |
  | Log | i 25 di sviluppo, come la scheda 1; bpic2012 si lancia solo se il verdetto sugli altri 24 è GO |
  | Fasi | `validation_complete`, poi `test` una volta se GO |
  | Regola GO | la stessa della scheda 1 (`b3_3/report.py::meta`) |

  Valutazioni in validazione: 2 su 20 per log.

- **Esito scheda B3.3-2, `validation_complete`: NO-GO** (`b3_3/results.md`, `b3_3/verdicts.json`, chiavi
  `b33_seq / ...`; 24 log, bpic2012 non lanciato perché il verdetto non può cambiare). VAL-01 supera ovunque. NGD
  **vince su 17, pari su 4 (Pharmacy, _3, _5, _5_after), perde su 1: Loan_Application_1_timer** (0,217 ± 0,015
  contro 0,116 ± 0,025; scheda 1 0,346). Gli altri quattro Loan ora vincono (scheda 1: perdevano in tre). Guardie che
  perdono su più di un log: **CED 7** (i cinque Insurance, BPIC 2012 W, BPIC 2017 W), W1 2 (BPIC 2012 W, BPIC 2017
  W), RED 2 e AED 2 (BPIC 2017 W, Insurance_Claims_5_timers); CAR mai. Costo: quello della base (il flusso costa
  secondi).
- **Perché** (dai risultati e dall'input; nessuna valutazione nuova):
  - *Loan_Application_1_timer: deriva fra i periodi.* Sul train il blocco dei quattro «Prepare/Approve» compare in
    tre ordini (28%, 28%, 20% dei casi); sui 100 casi della validazione quasi sempre in uno solo (64%, l'altro 2%).
    Le frequenze osservate nel train non sono quelle della validazione; la sequenza dritta di Split Miner ci
    prende per caso.
  - *CED sugli Insurance:* differenze piccole con IC strettissimi (Insurance_Claims 0,286 ± 0,002 contro 0,281 ±
    0,001; _5_timers 0,092 contro 0,072). Lo scenario è lo stesso della base: cambia il mix dei percorsi (la base
    non ha le fini anticipate), quindi l'ora degli eventi. Anche la scheda 1, con un secondo SIMOD, perdeva CED su
    quattro Insurance.
  - *BPIC 2017 W:* W1 61,6 contro 31,7 (scheda 1 88,6): i parametri temporali di SIMOD sono stimati per la sua
    struttura (diagnosi in-sample qui sopra). Su Insurance_Claims_5_timers invece la scheda 1, con SIMOD rifatto
    sulla nostra struttura, aveva W1 26,5 contro 68,8 di questa: trapiantare i tempi non è sempre meglio.
- **Diagnosi di CED sugli Insurance** (dalle repliche già misurate, `work/<log>/validation_complete/runs/`;
  nessuna valutazione nuova). I log Insurance coprono circa tre ore di un solo giorno (Insurance_Claims: train
  9:00-11:38, validazione 10:59-12:11 UTC). Gli arrivi della base, che entrambe le schede usano, mettono gli eventi
  simulati alle 9 (87%), quelli reali sono alle 11 (89%): CED vale 0,28 per entrambe le configurazioni e lo
  scarto viene dagli arrivi (B3.1). Dentro quello scarto conta il numero di eventi per caso: la base fa sempre il
  percorso intero (7 eventi, nei dati 60-65% dei casi), noi le fini anticipate come i dati (Insurance_Claims 1/3/4/7
  eventi: dati 4/14/17/65%, candidato 8/13/16/63%, base 0/0/0/100%). Meno eventi tardi spostano la massa
  oraria verso le 9, cioè lontano dalle 11 vere: un control flow più fedele peggiora CED finché gli arrivi sono
  spostati di ore. Stesso schema su _3_timers (0,293 contro 0,284) e _5_timers (0,092 contro 0,073). Con questi
  arrivi la guardia CED sui cinque Insurance non si può superare cambiando solo il control flow: decisione chiesta a
  Sohayb.
- Valutazioni in validazione: 2 su 20. Prossimo: `HANDOFF.md`.
- **Decisione di Sohayb (2026-12-17) sul blocco CED: «tutte e 3».** (1) B3.3 si rimisura sugli arrivi di B3.1
  quando B3.1 chiude GO (oggi non c'è un componente degli arrivi GO). (2) **Regola nuova per le schede da qui in
  poi:** la guardia CED conta su un log solo se gli arrivi della base reggono: CAR di `simod_extr` in validazione
  al massimo 48 h. Fra i 24 log la base sta a ≤ 27,5 h (Procure_to_Pay, Loan, BPIC W, AcademicCredentials,
  Insurance_Claims_5_timers) o a ≥ 104 h (gli altri Insurance, Pharmacy, bpic2013): la soglia cade nel vuoto e
  non dipende dal candidato. Con questa regola le schede 1 e 2 restano NO-GO (scheda 2: CED su BPIC 2012 W,
  BPIC 2017 W, Insurance_Claims_5_timers). (3) Scheda 3 sul control flow.
- **Hold-out dentro l'input della discovery** (per scegliere la scheda 3 senza toccare la validazione): fit sul
  primo 80% dei casi per inizio, misura sull'ultimo 20%, parametri della base trapiantati, 3 repliche
  (`scratchpad` della sessione, `holdout.py`). Riproduce la sconfitta della scheda 2 su
  Loan_Application_1_timer (0,259 contro 0,110 della base; in validazione 0,217 contro 0,116). Cause trovate:
  - *cambio di regime*: sui Loan sintetici l'ordine dentro il blocco «Prepare/Approve» cambia dopo i primi giorni
    (Loan_Application_1_timer: tre ordini fino all'11 gennaio, poi uno solo nel 95% dei casi; la validazione è tutta
    dopo). Rimedio: `discover(..., drift=True)`, un G-test sulle scelte dei casi (passo dopo passo e ordine dentro
    i blocchi) prima e dopo ogni taglio, su una griglia di 40 tagli con almeno il 10% dei casi (e 30) per parte;
    vince il p più piccolo se sotto 10⁻⁶; i casi prima del taglio pesano 0,01 (nessun percorso sparisce). Cambi
    trovati su Loan (tutti), BPIC 2017 W (4 luglio 2016) e AcademicCredentials; nessuno su Insurance, Pharmacy,
    Procure_to_Pay, BPIC 2012 W, bpic2013;
  - *code geometriche*: con una catena del primo ordine i cicli si ripetono troppo (BPIC 2017 W in validazione,
    casi con 18+ eventi: reali 2%, base 3%, scheda 2 8%). Rimedio: `memory=2`, il prossimo passo dipende dagli
    ultimi due (un task per attività e stato).
  - Hold-out, NGD (base → scheda 2 → memoria 2 con cambio di regime): Loan_Application 0,144 → 0,098 → 0,077;
    _1_timer 0,110 → 0,259 → 0,241; _3_timers 0,176 → 0,202 → 0,098; _5_timers 0,214 → 0,127 → 0,148;
    _5_timers_after 0,194 → 0,158 → 0,132; BPIC 2017 W 0,351 → 0,234 → 0,102 (W1 27,4 → 54,1 → 31,1; RED 18,7 →
    52,2 → 22,7); BPIC 2012 W 0,513 → 0,171 → 0,187 (W1 50,9 → 79,6 → 86,0); Insurance e Procure_to_Pay come la
    scheda 2 o meglio; Pharmacy 0,045-0,062 → 0,027-0,065 → 0,039-0,065; AcademicCredentials (NGD NOT VALIDATED) W1
    106,5 → 110,7 → 179,1.
  - *Effetto di selezione* su BPIC 2012 W: l'ultima parte dell'input (e la validazione) contiene solo casi già
    finiti: durata mediana 179 h nel primo quinto, 17 h nell'ultimo, 3 h in validazione. Vale per tutte le
    configurazioni (è il §5); non si cambia qui.
- **Scheda B3.3-3 — memoria 2 e cambio di regime** (scritta prima della misura):

  | Campo | Contenuto |
  | --- | --- |
  | Ipotesi | le sconfitte della scheda 2 vengono da un cambio di regime nel train (Loan) e dalle code geometriche di una catena del primo ordine (BPIC 2017 W): stimare le frequenze dopo l'ultimo cambio di regime e far dipendere il prossimo passo dagli ultimi due riproduce i percorsi meglio di Split Miner su ogni log, senza allungare i cicli |
  | Candidato | `b33_m2` di `b3_3/run.py`: come `b33_seq` (rami per partizione, blocchi come scelta fra gli ordini osservati, scenario della base trapiantato) con `discover(..., memory=2, drift=True, old=0.01)`. Parametri fissati qui: soglia di sovrapposizione 0,3, quota di ciascun ordine 0,1, supporto 1%, partizione fino a 10 attività, cambio di regime con p < 10⁻⁶ e almeno il 10% dei casi (e 30) per parte, peso dei casi prima 0,01 |
  | Base | `simod_extr`, gli stessi risultati delle schede 1 e 2 |
  | Metrica primaria | NGD |
  | Guardie | W1, RED, AED, CAR; CED solo sui log dove la CAR di `simod_extr` in validazione è al massimo 48 h (regola nuova qui sopra); tempo e memoria |
  | Log | i 25 di sviluppo; bpic2012 solo se il verdetto sugli altri 24 è GO |
  | Fasi | `validation_complete`, poi `test` una volta se GO |
  | Regola GO | quella delle schede 1 e 2 con la guardia CED ristretta come sopra |

  Rischi visti nell'hold-out, scritti prima: NGD su Loan_Application_1_timer (0,241 contro 0,110; in validazione il
  regime nuovo ha 140 casi nel train invece dei ~20 dell'hold-out), W1 su BPIC 2012 W e AcademicCredentials.
  Valutazioni in validazione: 3 su 20 per log.
- **Esito scheda B3.3-3: NO-GO in validazione** (24 log; bpic2012 non lanciato: con due guardie che perdono su
  più di un log il verdetto non può diventare GO). VAL-01 ovunque. NGD 16 vince / 6 pari / **0 perde** (prima
  scheda senza sconfitte su NGD; Loan_Application_1_timer passa da 0,217 della scheda 2 a 0,094 ± 0,022 contro
  0,116 ± 0,025 della base, pari; BPIC_2017_W 0,055 contro 0,346). Guardie:
  - AED perde su 3 log: AcademicCredentials 73,6 ± 19 contro 47,6 ± 6,8 (anche W1 110 contro 66, non contata per
    il §4), BPIC_2017_W 33,2 ± 3,6 contro 26,2 ± 3,2, Insurance_Claims_5_timers 31,4 ± 1,6 contro 28,6 ± 0,7;
  - CED perde su 2 dei log dove conta: BPIC_2012_W 5,07 ± 0,07 contro 4,95 ± 0,04, Insurance_Claims_5_timers
    0,092 contro 0,072 (la CAR della base lì è 0, quindi sotto i 48 h: la regola scritta prima lo conta);
  - RED perde su 1 (Insurance_Claims_5_timers), ammesso; W1 non perde dove è identificabile.
  Con la regola §7 standard (CED ovunque) CED perde su 6. Costo e budget nei limiti. Valutazioni: 3 su 20.
  Ipotesi per la prossima scheda (non misurate): AcademicCredentials ha pochi casi dopo il cambio di regime (taglio a
  140 su 214 nell'input intero) e la memoria 2 li divide fra molti stati; su Insurance_Claims_5_timers la memoria 2
  e il cambio di regime non cambiano nulla rispetto alla scheda 2 (risultati identici), quindi le perdite lì
  vengono dai percorsi più corti già visti nella scheda 2.
- **Diagnosi dopo la scheda 3 e hold-out per la scheda 4** (2026-12-17, nessuna valutazione di validazione usata):
  - Insurance_Claims_5_timers: le lunghezze dei casi del candidato sono quelle reali (1/3/4/7 passi: 10/19/16/55
    casi contro 9/18/10/63; la base fa 100 casi da 7). Perde AED e CED solo perché i timer della base spostano il
    15-17% degli eventi oltre le 2 h (reale 0%): con meno eventi presto, la quota tardi cresce. Non è control flow;
    con una sconfitta ammessa per guardia questo log da solo non blocca.
  - AcademicCredentials: la causa è il cambio di regime con pochi casi dopo (hold-out: W1 112,7 senza, 179 con,
    base 106,5). Con `min_recent=100` (cambio di regime solo se dopo restano almeno 100 casi) torna a 60,2 di AED
    contro 57,1, gli altri log non cambiano (in validazione Loan_Application_1_timer ha 140 casi dopo il taglio).
  - Ritorno alla memoria 1 per gli stati rari (`backoff` 5 o 10): peggiora BPIC_2017_W (AED 32-33 contro 25,6),
    scartato.
  - Pesi di recency dove non c'è cambio di regime (metà o un quarto recente, peso vecchio 0,1 o 0,01): BPIC_2012_W
    CED 4,887-4,964 contro 4,746 della base, AcademicCredentials peggiora. Nessuna variante batte la base su CED di
    BPIC_2012_W né su AED di BPIC_2017_W (25,6 contro 22,5) nell'hold-out.
  - Previsione per una scheda 4 con `min_recent=100`: AED perde su 2 (BPIC_2017_W, Insurance_Claims_5_timers),
    CED su 2 (BPIC_2012_W, Insurance_Claims_5_timers): NO-GO. Non lanciata; decisione chiesta a Sohayb.
- **Decisione di Sohayb (2026-12-17): «Pause B3.3 until B3.1».** B3.3 si sospende NO-GO; la meta di `PLAN.md`
  non cambia. Quando B3.1 chiude GO si scrive la scheda 4 con `b33_m2n` (memoria 2, cambio di regime solo con
  almeno 100 casi dopo) sugli arrivi di B3.1. Valutazioni di validazione usate: 3 su 20.
- **Review prima del merge** (`code-review`, `simplify`, `backend/CODE_QUALITY.md`, regole `.ast-grep-rules/`
  senza risultati su `b3_3`):
  - G-test: l'ordine dentro un blocco e il passo dopo il blocco erano la stessa scelta (righe sommate, gradi di
    libertà sbagliati). Corretto con un test; i tagli trovati sui log sono identici a quelli della scheda 3,
    quindi il suo esito resta.
  - Cache: i nomi fissi riusavano discovery vecchie dopo un cambio di codice; ora portano l'impronta di
    `discovery.py` e delle opzioni (e del trapianto). `b33_m2n` è fuori dalle configurazioni di default.
  - `simplify`: tolti il codice delle ondate e il ritorno alla memoria 1 (nessuna scheda li usa), costo
    combinato in un helper, `copy.deepcopy`. Lasciati: il driver comune con `b3_2` e `g3b` (fuori da questo
    diff), l'accelerazione di `change_point` (secondi), la tabella delle schede in `report.py`.
  - Controllo: i BPMN rigenerati di `b33_m2` sono identici byte per byte a quelli misurati; quelli di `b33_flow`
    e `b33_seq` hanno gli stessi nodi e archi e le stesse probabilità, con id diversi (dal lavoro sulla memoria 2
    prima della scheda 3).
- Skill: `code-review`, `simplify` (le skill di frontend di CLAUDE.md non servono: nessuna UI, nessun gate UX).
- Prossimo passo: B3.1 (arrivi); poi la scheda 4 di B3.3.

## 2026-12-17 — B3.2 discovery delle attese — chiuso NO-GO sui reali

- Branch: `ccr-9d2a9271-ssadgn`, dal `main` con le PR #239 e #240.
- Decisione di Sohayb (2026-12-17): «chiudi B3.2 come NO-GO e passa a B3.3». La meta resta quella scritta in
  `PLAN.md` (non abbassata) e non è raggiunta sui reali; la strada (b) delle voci precedenti non è presa.
- Esito finale: sintetici GO (causa giusta nel 95,0% delle attese in validazione, 95,65% in test); reali NO-GO
  (schede 1-5, l'ultima validazione su casi completi porta l'attribuzione alla pari con SIMOD su W1, non oltre).
  Budget di validazione usato: 6 su 20.
- Cosa resta utilizzabile: `b3_2/waiting.py` (attribuzione per causa) e la divisione `train_validation_complete`
  del §5 per i prossimi punti.
- Prossimo passo: B3.3 control flow.

## 2026-12-17 — ANA-01 verità analitica del motore — fatto

- Branch: `ccr-f1117eef-2iqafa` (sessione cloud). All'inizio avanti su `main` solo `ccr-9d2a9271-ssadgn` (B3.3)
  e `claude/festive-bell-8ni1xo` (P2), lavoro aperto di altre sessioni: non uniti.
- Meta: M/M/1, M/M/c e rete di Jackson entro 3 SE dalla formula su Prosimos e QueueSim → raggiunta, 34 misure
  su 34 (Prosimos |z| <= 2,00, QueueSim |z| <= 2,83). Comando: nel venv del runner
  `python tests/simulation/benchmark/analytic/run.py`, poi `report.py`. ENG-02 non esiste ancora.
- Iterazioni: 1) Prosimos 10 × 20.000 casi, tutto entro; 2) QueueSim 10 × 20.000 senza warm-up, attesa in
  Istruttoria a -3,2 SE; a 10 × 200.000 entro: rumore piu' partenza a vuoto; 3) protocollo fissato prima della
  misura finale (semi 1..30, Prosimos 50.000 casi con 10% + 10% scartati, QueueSim 200.000), misura: 34/34;
  4) code review: guardia della CI a 5 repliche fragile → 10 repliche e 5 SE, verificata con un servizio
  sbagliato del 5%; 5) simplify: numeri identici bit per bit dopo le pulizie.
- Cosa e' cambiato: `tests/simulation/benchmark/analytic/` (formule, scenari, adattatori Prosimos e QueueSim,
  driver, rapporto, test, risultati), passo nel job `prosimos-runner` di `.github/workflows/ci.yml`.
- Skill: `code-review`, `simplify` (nessuna UI: le skill di frontend di CLAUDE.md non servono).
- Decisioni: nessuna da prendere. Prossimo passo: GT-01 o RAD-02 fra i liberi; ENG-02 dopo LIC-01.

---

## 2026-12-17 — PERF-01 benchmark computazionale — fatto

- Branch: `ccr-f1117eef-2iqafa` (sessione cloud). All'inizio solo `claude/festive-bell-8ni1xo` (P2, altra
  sessione) era avanti su `main`: non unito, e' lavoro aperto di un altro punto.
- Meta: script di misura → raggiunta: 9 configurazioni × 4 dimensioni di BPIC 2019 misurate, con costo e
  fedelta' accanto (comando: `uv run python tests/simulation/benchmark/perf01/run.py`, poi `report.py`).
- Iterazioni: 1) lettore del prodotto su 728 MB → albero intero in memoria; lettura in streaming con
  defusedxml in 21 s; 2) 1.000 casi: 7 configurazioni misurate; 3) 10.000, 100.000, intero: tutte le
  configurazioni esterne oltre 12 GB, "B = A" con k = 1,18; 4) code review: metriche non identificabili
  segnate, tempi al kill fuori dal costo, costo delle repliche oltre budget → corretti con test.
- Cosa e' cambiato: `tests/simulation/benchmark/perf01/` (driver, lettore XES in streaming, report, test,
  risultati e `results.md`).
- Skill: `code-review`, `simplify` (le skill di frontend di CLAUDE.md non servono: nessuna UI).
- Decisioni: pulizia di BPIC 2019 (via i 271 casi fuori 2018-01 / 2019-01), confermata da Sohayb il 2026-12-17.
- Prossimo passo: la scalabilita' della discovery e' il collo di bottiglia.
- Dopo la chiusura (stesso giorno, PR #245, fuori piano): `_mmc_wait` in `backend/simulation/advisor.py`
  andava in `OverflowError` da circa 170 risorse (`a**c / c!`); ora usa la ricorsione di Erlang B, uguale
  alla forma chiusa esatta entro 1e-9 e finita fino al limite degli schemi (1000). Code review e `simplify`
  fatti: tolto un tetto proprio a 100.000, il limite resta quello degli schemi.

---

## 2026-12-16 — LIC-01 audit delle licenze — in revisione (Sohayb)

- Branch: `ccr-f1117eef-2iqafa` (sessione cloud). Nessun branch aperto avanti rispetto a `main` all'inizio.
- Meta: report generato da uno script ripetibile, rivisto da Sohayb → script e report pronti, due esecuzioni
  identiche (in rete e `--offline`); manca la rilettura (comando: `uv run --frozen python scripts/license_audit.py`).
- Iterazioni: 1) metadata PyPI soli → cvxopt letto come AGPL (il testo GPLv3 cita Affero), text-unidecode solo
  GPL; 2) classificazione sul titolo del testo e prima parte, pattern Artistic → corretti; 3) prosit, en-core-web-sm,
  salabim, simoc, kronos senza licenza → wheel da URL, ricerca annidata, pyproject e sezione License del README;
  4) code review: precedenza delle espressioni SPDX, preambolo GPL-2.0, `devOptional`, errori di rete, checkout
  a meta' e commit della cache diverso da quello del manifest → corretti con test.
- Cosa e' cambiato: `scripts/license_audit.py`, `tests/licenses/`, `docs/vpt/lic-01/`, licenze verificate in
  `datasets/manifest.json` e `RESEARCH_RADAR.md`.
- Decisioni (da prendere, Sohayb): Prosimos senza licenza (solo MVP, poi ENG-02); togliere pylint/astroid dal
  runner; Neo4j on-prem con offerta del sorgente; lock del runner. Dettaglio in `HANDOFF.md`.
- Skill: `code-review`, `simplify` (regole `backend/CODE_QUALITY.md` e `.ast-grep-rules/` applicate).
- Prossimo passo: rilettura di Sohayb; poi PERF-01 e la formula ricorsiva di Erlang C in `advisor.py`.

## 2026-12-16 — B3.2 scheda 5, β oltre 1 — bloccato

- Branch: `ccr-9d2a9271-ssadgn`, dal `main` con la PR #239. Sohayb: «procedi» sulle due strade della voce
  precedente; presa la scheda nuova, perché la (b) cambierebbe la meta di B3.2 e la decide solo lui.
- **Prima della scheda, dai risultati della scheda 4** (ritardi medi in secondi, validazione su casi completi):
  sulle attività che pesano, v6 e i ritardi di SIMOD a scenario fissato sono quasi uguali (BPIC 2017 W
  «W_Validate application» 242.293 contro 242.478, «W_Call after offers» 195.903 contro 187.985); v6 è più lungo su
  «W_Complete application» (76.415 contro 36.537) e «W_Shortened completion» (29.003 contro 10.008). **Attesa
  dichiarata:** allungare tutti i ritardi con β > 1 difficilmente batte SIMOD su BPIC 2017 W; la scheda si misura
  lo stesso perché la griglia di v6 si è fermata al bordo.
- **Scheda 5 — v7, β oltre 1** (scritta prima della misura):

  | Campo | Contenuto |
  | --- | --- |
  | Ipotesi | con β oltre 1 (il fuori orario della risorsa dentro il ritardo esterno contato più di una volta: il simulatore non riproduce tutta l'attesa fuori orario) l'attribuzione avvicina W1 e RED più dei ritardi di SIMOD |
  | Candidato | v7 `simod_attr_calibrated_wide`: v6 con β in {0; 0,5; 1; 1,5; 2; 3}, scelto sui casi completi dell'input come v6 |
  | Base | `simod_extr` della scheda 4 (stessa discovery in cache, `validation_complete`) |
  | Metriche, guardie, log, regola GO | quelle della scheda 4 |
  | Fasi | `validation_complete`, poi `test_complete` una volta se GO |

  Valutazioni in validazione: 6 su 20.
- **Esito scheda 5, validazione su casi completi: NO-GO** (2026-12-16). La calibrazione sceglie β = 1 su tutti e
  tre i log: oltre 1 il punteggio sale (somma di W1, RED e AED rispetto a β = 0; BPIC 2017 W: 1,46 con 0,5, **0,50
  con 1**, 1,69 con 1,5, 3,49 con 2, 6,56 con 3; BPIC 2012 W: 1,86, **1,81**, 2,91, 3,80, 7,03). v7 coincide quindi
  con v6 e con v1: W1 pari sui due BPIC, RED pari su BPIC 2012 W e perde su BPIC 2017 W (27,2 ± 3,9 contro
  20,0 ± 2,5), CED perde su 2 log. Test non lanciato. L'attesa scritta prima si conferma: il bordo della griglia
  non era il limite, β = 1 è il minimo vero.
- **Cosa resta.** Con la validazione corretta i ritardi dell'attribuzione sono, nella media, quelli di SIMOD; la
  differenza su BPIC 2017 W sta in poche attività («W_Complete application», «W_Shortened completion»: i nostri
  ritardi sono 2-3 volte quelli di SIMOD) e nella forma delle distribuzioni. Nessuna leva semplice rimasta che
  non sia un'altra ricerca di iperparametri sulla stessa validazione.
- **Decisione: B3.2 bloccato, per Sohayb.** (b) i ritardi di SIMOD a scenario fissato come base delle attese di B3
  sui reali: vuol dire cambiare la meta di B3.2 sui reali (da "batte SIMOD" a "attribuzione per causa sui
  sintetici, ritardi di SIMOD sui reali"), quindi solo lui. In alternativa, chiudere B3.2 come NO-GO sui reali e
  passare a B3.3. Valutazioni in validazione: 6 su 20.
- Gate UX: non applicabile. Review: `code-review` (nessun rilievo); `simplify` a mano sul diff di ~20 righe (carta della scheda 5 accanto a quella della 4: lasciata, due schede chiuse). Skill: code-review, simplify. Test: 182 superati, 2 saltati.

## 2026-12-15 — B3.2 discovery delle attese, validazione su casi completi — bloccato

- Branch: `ccr-9d2a9271-ssadgn` (sessione cloud). Decisione di Sohayb (2026-12-15): strada (a) della voce
  B3.2 del 2026-11-27, validazione di W1 e RED fatta di casi completi, cambio del §5 di `PROTOCOL.md`.
- Branch aperti rispetto a `main`: `claude/sleepy-dijkstra-3m7c5n` (B3.1, PR #207) e
  `claude/discovery-attese-b3-2-goeah3` (B3.2, PR #199) sono uniti e cancellati. **Il branch del prodotto
  `claude/b3-2-perche-si-aspetta-prodotto` non c'è più su GitHub e non ha una PR:** il porting di
  «Perché si aspetta» va rifatto da `b3_2/waiting.py` quando servirà.
- **Misura del taglio prima di scrivere la regola** (durata dei casi in ore: mediana, p90):

  | Log | fit attuale | validazione attuale | test | validazione su casi completi |
  | --- | --- | --- | --- | --- |
  | AcademicCredentials | 87 / 530 | 53 / 324 | 51 / 559 | 91 / 617 |
  | BPIC 2012 W | 51 / 475 | **0,4** / 235 | 90 / 473 | 2,6 / 454 |
  | BPIC 2017 W | 239 / 622 | 170 / 373 | 205 / 521 | 213 / 621 |

  Con la regola sotto si tolgono dal fit e dalla validazione 131 casi su 398 (AcademicCredentials), 969 su 3030
  (BPIC 2012 W), 2003 su 7402 (BPIC 2017 W). BPIC 2012 W ha durate basse anche in settimane intere del test
  (mediana 1,2-2,8 giorni contro 7-8): non tutto è taglio. Su AcademicCredentials la nuova validazione cade sulle
  settimane in cui molti casi finiscono con «Evaluacion curso» e non con le attività finali del fit (cambio del
  processo, non casi aperti: finiscono settimane prima della fine del train): il §4 la segna tagliata a destra
  (48%), quindi lì W1 e RED saranno NOT VALIDATED in validazione. Dichiarato prima della misura.
- **Regola (§5, casi completi).** L = 95° percentile della durata dei casi maturi del train (la prima metà
  per inizio, come nel §4). Entrano nella divisione solo i casi iniziati entro la fine del train meno L; la
  validazione è l'ultimo 20% di questi per inizio, seguita fino alla fine dei casi; il fit è il resto. I casi
  iniziati dopo restano fuori da entrambi. Vale per ogni scheda nuova; le schede già chiuse restano sulla
  divisione di prima. In codice: `protocol.train_validation_complete`.
- **Scheda 4 — attese dell'attribuzione, scelte su casi completi** (scritta prima della misura):

  | Campo | Contenuto |
  | --- | --- |
  | Ipotesi | sulla validazione di casi completi si sceglie la variante delle attese che sul test avvicina durata dei casi e posizione degli eventi più dei ritardi estranei di SIMOD |
  | Candidati | v1 `simod_attr_extr`, v2 `simod_attr_idle`, v3 `simod_attr_shift`, v4 `simod_attr_closest` (invariati) e v6 `simod_attr_calibrated_complete` (v5 con β calibrato sui casi completi dell'input, stessa regola del §5, invece dell'ultimo 20%) |
  | Base | `simod_extr`, rifatto sulla nuova divisione |
  | Riferimento (non candidato) | `simod_fixed_extr`, i ritardi di SIMOD a scenario fissato |
  | Metriche primarie | W1 e RED, entrambe |
  | Guardie | NGD, AED, CED, CAR; tempo e memoria |
  | Log | AcademicCredentials, BPIC 2012 W, BPIC 2017 W; conta solo dove la metrica è identificabile in quella fase |
  | Fasi | validazione su casi completi (scoperta sul fit), poi test (scoperta sull'intero train) una volta, sul solo candidato scelto |

  - **Scelta in validazione:** vince il candidato con la somma più bassa, sui log identificabili, di W1 e RED
    divisi per quelli di `simod_extr`. A parità vince la versione più semplice (v1 < v2 < v3 < v4 < v6).
    Una valutazione per candidato e log: 5 su 20 del budget.
  - **GO** se il candidato scelto, prima in validazione e poi in test: W1 e RED vincono (IC 95% separati)
    sulla maggioranza dei log dove sono identificabili e non perdono su nessuno; nessuna guardia perde su più
    di un log; costo entro il budget del §6 e al massimo il doppio di `simod_extr`; lo scenario supera VAL-01.
    **NO-GO** altrimenti. **NOT VALIDATED** se W1 o RED sono identificabili in meno di 2 log in una fase.
  - Il test di v5 del 2026-11-27 (NO-GO) resta scritto; il test di questa scheda si rifà su una discovery
    nuova (SIMOD non ha seed e la cache non c'è più).
- **Esito scheda 4, validazione su casi completi: NO-GO** (2026-12-16; 7 configurazioni × 3 log, 5 valutazioni
  su 20). Scelta: v6 `simod_attr_calibrated_complete` (somma 4,37; v1 4,62; v3 e v4 12,0; v2 13,2). Contro
  `simod_extr`: W1 pari su BPIC 2012 W (45,9 ± 4,9 contro 53,2 ± 5,7) e BPIC 2017 W (37,5 ± 5,0 contro 31,7 ± 3,8);
  RED pari su BPIC 2012 W (61,5 contro 63,8), perde su BPIC 2017 W (27,2 ± 3,9 contro 20,0 ± 2,5); la guardia CED
  perde su 2 log. AcademicCredentials: W1, NGD, RED NOT VALIDATED (come dichiarato). VAL-01 superato ovunque. Il
  test non si lancia: la scheda chiede il GO prima in validazione.
- **Cosa dice la nuova validazione.** Non premia più i ritardi corti: v2-v4 (ritardi corti, che vincevano nella
  validazione tagliata) qui perdono di molto (BPIC 2017 W W1 147-158 contro 31,7), e la calibrazione di v6 sceglie
  β = 1 su AcademicCredentials e BPIC 2017 W e 0,75 su BPIC 2012 W (prima 0-0,5): β al massimo della griglia, cioè
  i ritardi lunghi della v1. È la direzione che il test aveva mostrato il 2026-11-27: la validazione ora concorda
  con il test. Ma i ritardi dell'attribuzione arrivano solo alla pari con quelli di SIMOD, non li battono; anche
  il riferimento `simod_fixed_extr` (ritardi di SIMOD a scenario fissato) è pari a `simod_extr` su W1 e RED.
- **Decisione: B3.2 resta bloccato**, ora per la meta e non per la validazione. Per Sohayb: (b) i ritardi di SIMOD
  a scenario fissato come base delle attese di B3 sui reali (da questa misura nessuna variante nostra li batte);
  oppure una scheda nuova con β oltre 1 o con i ritardi stimati sul solo tempo con la risorsa libera e in orario
  sommato al fuori orario (β al bordo della griglia dice che la griglia era stretta).
- Gate UX: non applicabile (nessuna schermata cambiata).
- Review: `code-review` (test della scheda 4 che avrebbe letto i risultati di test del 2026-11-27: fase
  `test_complete` con risultati suoi; scelta estesa ai log fuori dalla scheda e base nulla: solo i 3 reali, base
  sopra zero; corretti con test). `simplify` (casi maturi presi da `split_by_start` come nel §4, scelta più corta,
  `test_complete` con la cache delle discovery di `test`, import in ordine; rimandati: divisione portata su
  `Prepared` invece della tabella `CALIBRATED`, conteggi di `protocol.properties` sulla divisione usata, schede
  del report con le loro fasi). Regole `.ast-grep-rules/` e ruff senza rilievi. `security-review` non serve.
- Skill: code-review, simplify (nessuna skill di frontend: lavoro di ricerca senza UI).
- Test: `test_protocol.py`, `b3_2`, `g3b`: 182 superati, 2 saltati.

## 2026-12-13 — UX-SIM — risposte del cliente — fatto

- Chiusi i due rilievi rimandati dalla review di #234. Un segnale ripetuto sulla stessa versione e simulazione sostituisce il precedente: il link non può più riempire l’elenco e il consulente vede l’ultima posizione del cliente. Oltre le 100 risposte si tengono le più recenti, senza errori per il cliente, e il piano lo dice.
- Ogni risposta ha un `id`; quelle salvate prima ne ricevono uno stabile dalla posizione. L’elenco del piano usa l’id come chiave.
- pytest test_owner_dashboard 11/11 su Postgres locale; Ruff, mypy, regole `.ast-grep-rules/` puliti; Playwright chromium process-handover 16/16. [Schermate](ux/UX-SIM/desktop-latest-replies.png) desktop e mobile lette.
- Skill: code-review (review manuale sul diff), ui-visual-validator.

## 2026-12-13 — UX-SIM — review e merge — fatto

- Review della PR #234: isolamento per cliente e processo, link del cliente in sola segnalazione, revisione del piano e migrazioni 0042/0043 a posto. Nessun rilievo bloccante.
- Corretti prima del merge: la simulazione scelta per la consegna si toglie con «Usa l’ultima simulazione» (DELETE sulla stessa risorsa, test pytest ed e2e); il rifiuto dei turni di rinforzo nomina l’agente AI invece del sistema.
- Rimandati: tetto di 100 risposte del cliente senza avviso al consulente; chiave delle risposte basata sull’ora di arrivo.
- pytest test_owner_dashboard e test_simulation_system_resources 16/16 su Postgres locale; Playwright chromium 3/3. [Schermate](ux/UX-SIM/desktop-use-latest.png) desktop e mobile lette.
- Skill: code-review (review manuale sul diff), ui-visual-validator.

## 2026-12-13 — UX-SIM — in corso

- Branch codex/simulation-consultant-flow su 21db80fb. Percorso progetto, specialisti, risorse AI, scelta della simulazione in consegna e piano privato per processo. Su richiesta del consulente il piano comprende discovery, confronto economico, riscontro cliente facoltativo e attività di implementazione.
- Playwright desktop e telefono con API simulate, 6/6 casi superati dopo aver corretto la sovrapposizione sul salvataggio. [Schermate verificate](ux/UX-SIM/). Controllato separatamente l'invio della richiesta allo specialista del processo senza chiamare il modello. Capacità e costi delle risorse AI seguono il motore esistente. VPT-09 resta aperto.
- pytest test_owner_dashboard e test_simulation_system_resources 13/13 su stack di test. Vitest risorse, isolamento, parametri e consegna 26/26. Typecheck, Ruff, mypy e ast-grep mirati. Rivisti isolamento per processo, link revocabili e protezione da aggiornamenti concorrenti del piano. Ridotte le eccezioni XML intercettate.
- Skill delir-enterprise-delivery, pwa-enterprise-delivery, ui-ux-designer, ui-visual-validator, accessibility-compliance-accessibility-audit, web-design-guidelines, react-ui-patterns, frontend-dev-guidelines, tailwind-patterns, code-reviewer, cc-skill-security-review. Revisione manuale e alternative locali. Mancano le skill esatte code-review, simplify e security-review del workflow.
- PR #234. La prima CI ha rilevato che il frontend inoltrava tipi sconosciuti come robot. Ripristinata la normalizzazione nelle bozze e nella richiesta. Superati 33 test Vitest e 11 pytest sulle bozze. Restano CI e revisione formale. Migrazioni workspace 0042 e 0043 provate solo in ambiente di test.

## 2026-12-11 — E1.1 decisioni 1 e 2, scope e prompt — in corso (meta da misurare)

- Branch: `claude/agent-harness-hardening`. Punto E1.1 di
  `docs/agents/ANALISI_HARNESS_AGENTI.md`. Meta: successo sul banco ≥ 80% (non cambiata).
- Decisioni di Sohayb applicate: 1) il registro intero nel prompt basta per dire "manca" o
  "concordano" (tool se tagliato, non disponibile, o per la provenienza); 2) id dello scope
  omettibili, messi dal runtime, mai riscritti se scritti.
- Codice: `scoped_tools` rifiuta argomenti non-oggetto in uno scope vincolato (prima
  passavano senza controllo) e controlla gli id annidati; `bind_scope_tools` nei sottografi
  di progetto, processo, canvas e delega; il taglio del registro nel prompt si dichiara;
  prompt del canvas con il tool vero per `clear_canvas`/`edit_model`.
- Test: `test_prompt_tool_names.py` (ogni tool nominato in un prompt esiste: avrebbe preso
  `audit_process_evidence`), scope e delega dalla chat progetto, giri ripetuti del banco.
  Suite intera sullo stack VPT: 4058 passati; 2 rossi anche su `main` (tokenizer non
  scaricabile dalla rete della sessione, `test_context_budget.py`).
- Misura: non fatta (banco a pagamento). `DELIR_BENCH_REPEATS=3`, meta sul limite basso
  dell'IC 95%.
- Gate UX: non applicabile.
- Review: code review del diff contro `main` (1 rilievo corretto: aggiornamento vuoto
  aggiunto ai risultati `Command` quando gli id venivano completati senza rifiuti), revisione
  di sicurezza dello scope (l'iniezione riempie solo id vincolati per uguaglianza, mai id
  scelti dal modello; argomenti malformati fail-closed; delega dalla chat progetto ora vincolata
  al progetto della chat), ast-grep pulito sui file toccati.
- Aperto per Sohayb: decisione 3 (`le_fonti_concordano`).

## 2026-11-26 — B3.1 arrivi non stazionari — in corso

- Branch: `claude/sleepy-dijkstra-3m7c5n` (il branch assegnato alla sessione cloud, al posto di
  `feat/sim-discovery-arrivals`). Dipendenze chiuse: G3b (#195). In parallelo B3.2 di un altro
  agente sullo stesso banco: qui solo un driver nuovo in `tests/simulation/benchmark/b3_1/`,
  che riusa `g3b/run.py` senza cambiarne il comportamento.
- Meta (PLAN.md, non si abbassa): il componente degli arrivi batte gli arrivi di SIMOD su CAR e
  AED, prima sulla validazione e poi sul test dei 25 log di sviluppo, con IC 95% separati.

### Scheda B3.1-C1 (scritta il 2026-11-26, prima di ogni misura di B3.1)

| Campo | Contenuto |
| --- | --- |
| Ipotesi | gli arrivi del log (i casi di A rigiocati come fa "B = A") seguono andamento, giorno e ora meglio della distribuzione dei tempi fra arrivi di SIMOD: arrivi simulati più vicini al vero (CAR) e, a parità del resto del twin, eventi più vicini nel tempo assoluto (AED) |
| Candidato | `simod_extr_replay`: lo scenario SIMOD con ritardi estranei, arrivi sostituiti da quelli del gemello "B = A" (`g3b/run.py`, `_replay_arrivals`: casi del fit/train estratti con reinserimento, spostati di settimane intere sul periodo da prevedere, gli istanti prima del suo primo inizio portati al primo inizio) |
| Basi | `simod_extr` (stesso scenario con gli arrivi di SIMOD: la base della meta); `naive` ("B = A") |
| Metriche primarie | **CAR e AED, co-primarie**: ognuna sui log dove è identificabile (§4) |
| Guardie | W1, NGD, RED, CED (ognuna sui log dove è identificabile); tempo e memoria |
| Log | i 25 log di sviluppo, holdout chiusi; validazione (scoperta sul fit), poi test (scoperta sull'intero train) |

- **GO** se vale, prima sulla validazione e poi sul test, contro ogni base: CAR **e** AED vincono
  (IC 95% separati) sulla maggioranza dei log dove sono identificabili e non perdono su
  nessuno; nessuna guardia perde su più di un log; discovery e simulazione entro il budget del
  §6 e, contro `simod_extr`, al massimo il doppio del suo costo. **NO-GO** se manca una
  condizione. **NOT VALIDATED** se CAR o AED sono identificabili in meno di 2 log.
- **Letture dichiarate prima della misura** (da confermare con Sohayb, come
  `COST_EXEMPT_BASES` di G3b):
  - *VAL-01.* Il componente produce arrivi, non un modello di processo: il BPMN e lo scenario
    sono quelli di `simod_extr`. La condizione è "VAL-01 sullo scenario simulato uguale a
    quello della base"; gli scenari SIMOD che non superano VAL-01 (BPIC 2013 in G3b) si
    riportano e restano un problema di B3.3, non del componente.
  - *"B = A".* Contro `naive` si applica la regola intera e si scrive il verdetto. Le guardie
    W1, NGD e RED misurano il resto del twin SIMOD (control flow, durate, attese: in G3b
    `simod_extr` perde contro "B = A" su 16-17 log): un NO-GO contro "B = A" dovuto **solo**
    alle guardie è un NO-GO del twin, scritto così, e non dice nulla sul componente. La meta
    di B3.1 (PLAN.md) nomina gli arrivi di SIMOD: si chiude solo con il GO contro `simod_extr`.
    Contro "B = A" il costo non conta (nessuna discovery, come in G3b).
- **Limite di selezione, dichiarato.** Il candidato è stato scelto **dopo** aver visto il test di
  G3b (diagnosi `simod_extr_replay`: test CAR 12-7-5, AED 13-11-1 contro SIMOD con ritardi) e la
  sua validazione (CAR 9-2-12, AED 10-8-7: lì non reggeva). Il test dei 25 log di sviluppo è
  già stato guardato (§5); una vittoria qui non è una generalizzazione finché gli holdout restano
  chiusi, e aprirli è una decisione di Sohayb.
- **Budget (§6).** Discovery ≤ 2 h e ≤ 12 GB per configurazione e log; simulazione ≤ 10 minuti
  per replica; **≤ 20 valutazioni sulla validazione** per B3.1, contate qui: C1 è la n. 1. Le
  varianti si scelgono solo sulla validazione, ognuna con scheda propria prima della misura; il
  test si misura solo per la variante scelta, una volta.
- **Misura.** Banco di G3b senza modifiche: 10 repliche, seed `20261124 + replica`, tanti casi
  quanti il periodo da prevedere dal suo primo inizio, le sei distanze di B2 con IC 95% (t),
  regola "pari" di B2 (`within_intervals`). Discovery SIMOD rifatta in questo container (non ha
  seed: gli scenari non sono quelli di G3b, che restano il riferimento storico); risultati in
  `tests/simulation/benchmark/b3_1/results/`. Al massimo due processi pesanti alla volta.

### Diagnosi di C1 in validazione (dai risultati di G3b, solo validazione)

- **Finestra sbagliata.** In validazione il fit è 4 volte il periodo da prevedere: "B = A" estrae
  casi da tutto il fit e li sposta di settimane intere, così gli arrivi coprono 2-4 volte la
  finestra vera; il 29-54% finisce prima del primo inizio (e C1 lo schiaccia lì) e il 15-38%
  dopo l'ultimo arrivo vero (BPIC 2012 W, BPIC 2017 W, Loan_Application, Procure_to_Pay). In
  test train e test hanno la stessa lunghezza e il problema non si vede: per questo C1 regge lì.
- **Log di poche ore.** Insurance_Claims e Pharmacy hanno l'input in 0,1-1,1 giorni: lo
  spostamento a settimane intere arrotonda a zero e il 100% dei casi arriva nello stesso istante.
- **Rumore dell'estrazione.** Procure_to_Pay ha 16 casi esatti per giorno feriale: estrarre casi
  con reinserimento dà conteggi giornalieri casuali; SIMOD (CAR 2,4 in validazione) no.
- **Ritmo di fine train.** Nella validazione di BPIC 2012 W e 2017 W il ritmo cala nelle ultime
  settimane (casi iniziati tardi e non ancora finiti, tagliati dal train): 31,7 contro 60 casi
  al giorno su BPIC 2012 W. Nessuna variante lo conosce senza guardare il periodo da prevedere.

### Scheda B3.1-C2 (scritta il 2026-11-26, prima della misura di C2)

Uguale a C1 (basi, primarie, guardie, log, regole, letture dichiarate, misura) tranne il candidato.

| Campo | Contenuto |
| --- | --- |
| Ipotesi | gli arrivi del log ricampionati a giorni interi dal primo inizio del periodo tengono il ritmo, il giorno della settimana e l'ora dell'input, senza spargere i casi fuori dalla finestra e senza il rumore dell'estrazione dei casi |
| Candidato | `simod_extr_days` (`b3_1/arrivals.py`, `day_blocks`): ogni giorno del periodo, dal primo inizio, prende gli arrivi in ora locale di un giorno intero dell'input estratto a caso con lo stesso giorno della settimana (primo e ultimo giorno dell'input esclusi perché parziali), finché i casi sono tutti arrivati; con meno di 7 giorni interi si estrae fra tutti i giorni; con meno di 2 (log di poche ore) si estraggono con reinserimento i tempi fra arrivi dell'input. Seed della replica `20261124 + replica`. Nessun parametro scelto sulla validazione |
| Basi | `simod_extr`; `naive` |

- **Valutazioni sulla validazione: n. 2 (diagnosi) e n. 3 (misura) di 20.** Prima di questa scheda ho calcolato CAR dei soli
  arrivi di C2 (senza simulare) su 7 log di validazione, per controllare che la finestra fosse
  giusta: AcademicCredentials 222, BPIC 2012 W 68,8, BPIC 2017 W 48,8, Insurance_Claims 0,03,
  Loan_Application 5,5, Pharmacy 7,3, Procure_to_Pay 0,0. La conto come una valutazione.
  Nessuna scelta di C2 è venuta da quei numeri (le regole erano già scritte nel codice).

### Diagnosi di C2 in validazione (risultati parziali, 2026-11-27)

- Visti i risultati di C2 su 11 log di validazione (gli altri in corso). Contro `simod_extr`
  CAR vince o pareggia quasi ovunque, AED perde su BPIC 2017 W e bpic2013_incidents.
- **bpic2013_incidents: CAR 2462 h** (SIMOD 63,6, C1 54,4). L'input della validazione va dal
  2010-03 al 2012-05, ma 2700 dei suoi 3021 casi arrivano nelle ultime cinque settimane (aprile
  2012: 2039; nel 2011 da 1 a 12 al mese). C2 estrae i giorni donatori uniformemente fra tutti i
  giorni interi: quasi sempre giorni vuoti di due anni prima, così i 755 casi si spargono su
  mesi. È l'andamento (trend) che la diagnosi di C1 non copriva.
- Contro "B = A" AED perde sui log Insurance_Claims anche dove CAR di C2 è ~0: gli arrivi sono
  giusti, la distanza viene dalle durate e dalle attese di SIMOD (`simod_extr` 145-166 h, C2
  22-33, "B = A" 1,3). È il resto del twin; contro "B = A" il verdetto resta NO-GO e si scrive
  così, come da lettura dichiarata in C1.

### Scheda B3.1-C3 (scritta il 2026-11-27, prima della misura di C3)

Uguale a C2 (basi, primarie, guardie, log, regole, letture dichiarate, misura) tranne il candidato.

| Campo | Contenuto |
| --- | --- |
| Ipotesi | il ritmo che serve è quello recente: estraendo i giorni donatori solo dalle ultime settimane dell'input, gli arrivi seguono l'andamento (log in crescita come bpic2013_incidents) e non pescano giorni vuoti di un passato lontano |
| Candidato | `simod_extr_recent` (`b3_1/arrivals.py`, `recent_day_blocks`): C2 con i giorni donatori ristretti agli ultimi 28 giorni interi dell'input (quattro per giorno della settimana); con meno di 28 giorni interi è identico a C2 |
| Basi | `simod_extr`; `naive` |

- **Valutazione sulla validazione n. 4 di 20.** Il parametro (28 giorni) è scelto prima della
  misura, come il minimo che lascia quattro donatori per giorno della settimana, senza provare
  altri valori. Limite di selezione: la restrizione nasce dal fallimento di C2 su
  bpic2013_incidents in validazione (lecito per il §6, che sceglie sulla validazione).

### Cambio di meta (decisione di Sohayb, 2026-11-27)

- **Prima:** il componente batte gli arrivi di SIMOD su CAR **e** AED. **Ora:** contro
  `simod_extr` CAR vince sulla maggioranza dei log dove è identificabile e non perde su
  nessuno; **AED non perde su nessun log**; W1, NGD, RED, CED non perdono su più di un log;
  costo al massimo il doppio; VAL-01 uguale a quello della base. Prima validazione, poi test,
  IC 95% separati. Il requisito "vince su AED" passa a B3 (twin intero), riga di `PLAN.md`.
- **Perché.** AED misura il tempo di tutti gli eventi: dipende da arrivi, attese (B3.2), percorso
  (B3.3) e durate (B3.4). Dove gli arrivi sono giusti (CAR di C2 ~0 su Insurance_Claims) AED
  resta 22-33 h per le durate e le attese di SIMOD; su 12 dei 18 log misurati C2 e SIMOD sono
  pari su AED. Un componente degli arrivi non può vincere AED sulla maggioranza da solo.
- **"B = A"** non è più una base della meta: si riporta per informazione (il NO-GO contro "B = A"
  viene dal resto del twin SIMOD, come già scritto nella lettura dichiarata di C1).
- **Log dove la base non è misurata** (bpic2012: discovery SIMOD oltre 12 GB, noto da G3b prima
  delle schede) si escludono e si scrivono: senza scenario non c'è confronto, e il componente nel
  prodotto userà la discovery di DeliR, non quella di SIMOD.
- **Limite, dichiarato.** La decisione viene **dopo** aver visto C1 e C2 su 19 log di validazione
  (non C3, non ancora misurato). Con la nuova regola C2 risulterebbe NO-GO in validazione (CAR
  perde su Insurance_Claims_5_timers, AED su BPIC 2017 W e bpic2013_incidents), quindi il cambio
  non fa passare nulla di già misurato. `report.py` scrive entrambi i verdetti per ogni scheda
  ("regola delle schede" e "meta del 2026-11-27"); il test si misura solo per una variante GO in
  validazione con la meta nuova.

## 2026-11-27 — B3.2 discovery delle attese — bloccato

- Branch: `claude/discovery-attese-b3-2-goeah3` (il branch assegnato alla sessione cloud, al posto
  di `feat/sim-discovery-waiting`). Dipendenze chiuse: G3b (#195).
- Branch aperti rispetto a `main` (2026-11-26): `claude/vpt-g3b-ablation-3eh6xa`,
  `spike/sim-g3b-ablation`, `claude/nice-newton-3kmoj9` solo indietro (già fusi);
  `feat/canvas-agent-architecture` (26), `feat/mcp-server` (3), `claude/charming-hawking-0bmoev`
  (3), `fix/sim-zero-fixed-durations` (1) fuori dal VPT, come nella review di RAD-00: non fusi.
- **Scheda 1 — ablazione dei ritardi estranei** (PROTOCOL.md §7), scritta prima della misura:

  | Campo | Contenuto |
  | --- | --- |
  | Ipotesi | i ritardi estranei di SIMOD, aggiunti a uno scenario con BPMN, risorse, calendari, durate e arrivi fissati, avvicinano la posizione degli eventi nel caso |
  | Candidato | `simod_fixed_extr`: lo scenario di `simod` (SIMOD senza ritardi) più solo i timer della fase dei ritardi di SIMOD 5.2.1 (`ExtraneousDelaysOptimizer`, eclipse-aware, `relative_emd`, 20 iterazioni, 3 simulazioni, gli stessi parametri di `simod_extr`) scoperti sopra di esso |
  | Base | `simod`, lo stesso scenario della stessa discovery senza timer: l'unica differenza sono i ritardi |
  | Metrica primaria | RED |
  | Guardie | W1, NGD, AED, CED, CAR; tempo e memoria (al massimo il doppio della base, budget del §6) |
  | Log | i 23 log di sviluppo dove RED è identificabile (esclusi BPIC 2012 e BPIC 2013 incidents, NOT VALIDATED su RED dal §4); le guardie sugli stessi log |

  - **GO** se, prima in validazione e poi in test: RED vince (IC 95% separati) sulla maggioranza
    dei 23 log e non perde su nessuno; nessuna guardia perde su più di un log; costo entro il
    budget e al massimo il doppio della base; lo scenario supera VAL-01. Fallito o fuori budget =
    sconfitta. **NO-GO** altrimenti. Una valutazione per log e fase (nessuna griglia).
  - **Metodo:** SIMOD 5.2.1 non ha un comando per la sola fase dei ritardi, ma la sua classe sì:
    `b3_2/tools/simod_delays.py` legge il log come la CLI (`EventLog.from_path`, stesso
    preprocessing) e chiama `ExtraneousDelaysOptimizer` con lo scenario dato come modello, poi
    aggiunge i timer al BPMN e allo scenario come fa la pipeline (`add_timers_to_bpmn_model`,
    `event_distribution`). A differenza di SIMOD la ricerca ha un seed (`random`, `numpy`,
    `HYPEROPT_FMIN_SEED`). La discovery senza ritardi non ha seed: base e candidato usano la
    stessa, rifatta in questo container (la cache di G3b non c'è). Costo del candidato = discovery
    senza ritardi + ritardi.
  - Prova del banco prima della misura (non conta): Pharmacy_1_timer validazione in una cartella
    temporanea, timer scoperto su «Pick-up» (media 74 s) come nel modello vero (timer prima di
    «Pick-up», 330 s); risultato cancellato.
- **Scheda 2 — attribuzione delle attese per causa sui sintetici** (scritta prima della misura,
  dopo un solo giro di prova su Pharmacy_1_timer validazione, 95,3%, contato come valutazione 1 di 20):

  | Campo | Contenuto |
  | --- | --- |
  | Ipotesi | dal solo log (caso, attività, inizio, fine, risorsa) si separa l'attesa di ogni esecuzione in congestione, indisponibilità, ritardo esterno e batching guardando la risorsa all'indietro dall'inizio (occupata o fuori orario senza buchi = aspettava la risorsa; prima = ritardo esterno) |
  | Candidato | `b3_2/attribution.py` v1: abilitazione dall'ultima attività non concorrente (sovrapposizione ≥ 50% dei casi), orari scoperti per gruppo di risorse con le stesse attività (fasce di un'ora aperte in ≥ 10% delle settimane, giornata senza buchi), tolleranza 1 s; solo libreria standard |
  | Verità | i 20 modelli veri del dataset di Chapela-Campa e Dumas rigenerati con Prosimos 2.1 (1000 casi, seed 20261124, eventi nel log): timer = ritardo esterno; dall'abilitazione vera all'inizio fuori orario vero = indisponibilità, risorsa occupata = congestione. Batching e sospensioni non ci sono nei modelli |
  | Metrica primaria | quota di attese con la causa giusta (causa con più secondi uguale), sui 16 log con timer insieme; attese = esecuzioni non prime del caso con attesa vera o stimata > 1 s |
  | Guardie | la stessa quota sui 4 log senza timer; quota dei secondi attribuiti alla causa giusta |
  | Fasi | validazione = prima metà dei casi (si sceglie qui), test = seconda metà, una volta |

  - **GO** se la primaria è ≥ 90% in validazione e poi in test e la guardia sui 4 log senza timer
    è ≥ 90%. Al massimo 20 valutazioni in validazione; il test non sceglie.
  - Limiti dichiarati: l'attesa della prima attività del caso (dall'arrivo) non è osservabile;
    sospensioni non identificabili senza ciclo di vita; i modelli non hanno batching, quindi il
    batching si verifica solo come "mai attribuito a torto".
  - **Esito scheda 2 (sintetici).** Valutazione 2 (v1 su metà dei casi): 87,3%. Diagnosi: dimezzare
    i casi toglie alle risorse il lavoro dei casi dell'altra metà, e il log mostra buchi che non ci
    sono (Requester_1 di Procure_to_Pay lavora senza pause, nel log dimezzato ha pause di minuti).
    Correzione del banco, non della meta: validazione e test sono due log interi indipendenti dello
    stesso modello (seed 20261124 e 20261125). Valutazione 3, v1 invariato: **validazione 95,0%**
    (88.336 su 92.994 attese), 4 log senza timer 99,6%, secondi giusti 95,1%. **Test, una volta:
    95,65%** (90.638 su 94.765), senza timer 99,7%, secondi giusti 95,3%. Peggiore Pharmacy_5_timers_after
    (82-84%: timer dopo l'attività, poi la risorsa occupata: la congestione prende più secondi del
    timer). **GO sui sintetici.** Valutazioni in validazione: 3 su 20.
- **Scheda 3 — attese dell'attribuzione nel simulatore, sui reali** (scritta prima della misura):

  | Campo | Contenuto |
  | --- | --- |
  | Ipotesi | la quota "ritardo esterno" delle attese, stimata dall'attribuzione e messa come timer davanti alle attività, avvicina durata dei casi e posizione degli eventi più dei ritardi estranei di SIMOD |
  | Candidato | `simod_attr_extr`: lo scenario di `simod` più un timer per attività con ritardo in più del 5% delle esecuzioni; distribuzione dai momenti (fissa, esponenziale con CV fra 0,8 e 1,25, altrimenti lognormale), nessuna ricerca né scala; attribuzione v1 sull'input della discovery |
  | Base | `simod_extr` ("SIMOD con ritardi estranei" di G3b, rifatto qui sulla stessa discovery senza ritardi) |
  | Metriche primarie | W1 e RED, entrambe |
  | Guardie | NGD, AED, CED, CAR; tempo e memoria |
  | Log | i 3 reali con W1 e RED identificabili: AcademicCredentials, BPIC 2012 W, BPIC 2017 W (BPIC 2012 e 2013 NOT VALIDATED su W1 e RED) |

  - **GO** se, in validazione e poi in test, W1 e RED vincono (IC 95% separati) su almeno 2 dei 3
    log e non perdono su nessuno; nessuna guardia perde su più di un log; costo entro budget e al
    massimo il doppio della base; VAL-01 superato. **NO-GO** altrimenti. Una valutazione per log e
    fase. Per informazione (non decide) si misurano anche i 20 sintetici.
- **Esito scheda 1, validazione: NO-GO.** RED contro `simod` (stessa discovery) su 22 log
  (AcademicCredentials NV in validazione): vince 4, pari 18, perde 0; guardia CED perde su 2 log
  (`b3_2/results.md`). Dove la fase dei ritardi mette timer, RED migliora: BPIC 2017 W 130,4 → 66,2,
  Loan_Application 3 timer 26,3 → 19,0 e 5 timer 28,5 → 17,3, BPIC 2012 W 73,0 → 61,3 (IC 7,3);
  W1 migliora su BPIC 2017 W (199 → 97) e peggiora su BPIC 2012 W (55 → 116) e AcademicCredentials
  (104 → 227). **Ma su 15 sintetici su 20 la ricerca di SIMOD sceglie "nessun timer"** (prova con
  α = 0 di hyperopt, mai battuta), anche dove i timer veri sono 3 o 5 (Pharmacy, Procure_to_Pay,
  Insurance_Claims): il candidato è identico alla base. In G3b "SIMOD con ritardi" vinceva o perdeva
  su quei log per le risorse e i calendari riottimizzati, non per i ritardi. Test lanciato per
  completezza (non sceglie).
- **Esito scheda 3, validazione: NO-GO (v1).** Contro `simod_extr` rifatto qui: BPIC 2012 W pari
  (W1 126 ± 6,3 contro 113 ± 9,3; RED 61,9 ± 7,3 contro 57,5 ± 6,5); BPIC 2017 W perde (W1 111 ± 4,4
  contro 98,5 ± 3,6; RED 79,7 ± 5,5 contro 65,0 ± 2,4). Diagnosi: il ritardo di v1 va dall'abilitazione
  all'ultimo istante libero della risorsa e comprende tratti in cui era occupata o fuori orario, che il
  simulatore rifà da sé con le sue code e i calendari di SIMOD: attese contate due volte, casi lunghi.
- **Scheda 3b — v2** (prima della misura; stessa base, stesse primarie W1 e RED, stesse guardie, stessi
  log e regola di GO della scheda 3): `simod_attr_idle`, il timer tiene solo i secondi del ritardo
  esterno con la risorsa libera e in orario (`extraneous_delays(..., measure="idle")`). L'attribuzione
  delle cause (scheda 2) non cambia. Valutazioni in validazione per i 3 log: 2 su 20.
- **Esito scheda 3b, validazione: NO-GO (v2).** W1 e RED vincono su BPIC 2012 W (W1 28,1 ± 1,1 contro
  113 ± 9,3; RED 24,2 ± 1,3 contro 57,5 ± 6,5) e su BPIC 2017 W (74,1 ± 1,4 contro 98,5 ± 3,6;
  48,1 ± 0,74 contro 65,0 ± 2,4), ma la guardia AED perde su tutti e 3 i log (BPIC 2017 W 88,6 contro
  48,9): con timer così corti gli eventi cadono troppo presto nel tempo assoluto.
- **Scheda 3c — v3** (prima della misura; base, primarie, guardie, log e regola della scheda 3):
  `simod_attr_shift`, il timer è il ritardo esterno di v1 meno il tempo fuori orario della risorsa
  (`measure="on_shift"`): restano i tratti con la risorsa occupata altrove, che il simulatore non
  rifà; esce la notte, che i calendari rifanno. Valutazioni in validazione per i 3 log: 3 su 20.
- **Esito scheda 3c, validazione: NO-GO (v3).** W1 e RED vincono su BPIC 2012 W (36,7 ± 4,0; 22,1 ± 1,5)
  e BPIC 2017 W (62,9 ± 2,8; 42,6 ± 1,8); AED perde su 2 log (BPIC 2017 W 82,4 contro 48,9;
  AcademicCredentials 221 contro 173), pari su BPIC 2012 W. Diagnosi: con i ritardi di SIMOD sullo
  stesso scenario AED resta 50,7: conta la forma. I nostri momenti danno lognormali con varianza
  enorme (molti zeri e pochi ritardi lunghissimi); SIMOD sceglie la famiglia per distanza dal campione.
- **Scheda 3d — v4** (prima della misura; base, primarie, guardie, log e regola della scheda 3):
  `simod_attr_closest`, ritardi di v3 con la famiglia (fissa, esponenziale, normale, lognormale,
  uniforme, troncate come in Prosimos) scelta per distanza di Wasserstein minima dai quantili del
  campione (`fit_closest`, solo libreria standard). Valutazioni in validazione per i 3 log: 4 su 20.
- **Esito scheda 3d, validazione: NO-GO (v4).** Identico a v3 sui due BPIC (la lognormale era già la
  più vicina): la forma non è la causa. Diagnosi su BPIC 2017 W validazione (replica 0): durata
  mediana dei casi reale 170 h, v3 116 h, SIMOD con ritardi 237 h; il 90% degli eventi reali finisce
  entro il giorno 24, v3 entro il 18. W1 premia v3, AED la coda lunga di SIMOD: il ritardo giusto
  sta fra v3 e v1, e il solo log non dice dove.
- **Scheda 3e — v5** (prima della misura; base, primarie, guardie, log e regola della scheda 3):
  `simod_attr_calibrated`, timer = ritardo in orario di v3 + β × il fuori orario dentro il ritardo
  esterno, β in {0; 0,25; 0,5; 0,75; 1} scelto **sull'input della discovery**: si simula l'ultimo 20%
  dei casi dell'input (3 repliche per β) e vince la somma minima di W1, RED e AED divise per il valore
  a β = 0. La validazione e il test non entrano nella scelta; come nella fase dei ritardi di SIMOD,
  lo scenario è scoperto sull'input intero. Il costo della calibrazione conta. Valutazioni in
  validazione per i 3 log: 5 su 20.
- **Esito scheda 3e, validazione: GO (v5).** β scelto sull'input: 0,5 (BPIC 2012 W), 0,75 (BPIC 2017 W,
  AcademicCredentials). Contro `simod_extr`: BPIC 2012 W W1 82,2 ± 5,2 contro 113 ± 9,3, RED 38,1 ± 2,7
  contro 57,5 ± 6,5; BPIC 2017 W W1 73,2 ± 2,8 contro 98,5 ± 3,6, RED 52,8 ± 2,2 contro 65,0 ± 2,4;
  nessuna guardia perde (AED 61 pari, 41,7 contro 48,9 vince; AcademicCredentials AED 177 pari).
  Test lanciato una volta sui 3 reali.
- **Esito scheda 1, test: NO-GO** (RED 6/15/2 su 23 log; perde su AcademicCredentials, dove la fase
  dei ritardi di SIMOD fallisce per overflow di date come in G3b, e su Procure_to_Pay_5_timers_after;
  guardie AED e CED perdono su 3-4 log). **Ma sui reali l'effetto isolato dei ritardi è forte:** a
  scenario fissato RED passa da 178 a 63,7 (BPIC 2012 W) e da 183 a 7,82 (BPIC 2017 W), W1 da 175 a
  42,1 e da 253 a 17,9; su BPIC 2017 W i soli ritardi di SIMOD battono anche "B = A" (RED 7,82 ± 0,3
  contro 11,4; W1 17,9 ± 1,6 contro 30,6). La NO-GO viene dai sintetici, dove la ricerca di SIMOD
  sceglie "nessun timer" su 15 log su 20. In G3b "SIMOD con ritardi" era quasi pari a SIMOD senza
  ritardi perché riottimizzava risorse e calendari: isolati, i ritardi contano sui reali.
- **Esito scheda 3e, test: NO-GO (v5).** Contro `simod_extr`: BPIC 2012 W perde (W1 99,3 ± 1,5 contro
  43,2 ± 2,0; RED 113 ± 1,3 contro 66,0 ± 1,5), BPIC 2017 W perde (W1 50,0 ± 1,4 contro 19,2 ± 2,3;
  RED 45,4 ± 1,5 contro 8,57 ± 0,81); AcademicCredentials vince solo perché `simod_extr` fallisce
  (overflow), e lo scenario v5 non supera VAL-01 lì (eredita il ciclo senza uscita della discovery
  senza ritardi, come in G3b). β scelto: 0 (BPIC 2012 W), 0,5 (BPIC 2017 W), 0,25 (AcademicCredentials).
- **Diagnosi (perché la validazione ha scelto male).** La validazione del §5 è l'ultimo 20% dei casi del
  train, e la calibrazione di v5 simula l'ultimo 20% dell'input: in entrambe le finestre i casi lunghi
  sono tagliati alla fine del train (BPIC 2017 W validazione: durata mediana reale 170 h, contro
  casi del test molto più lunghi). Le finestre tagliate premiano ritardi corti: v2-v5 vincono in
  validazione e perdono in test, mentre i ritardi lunghi di SIMOD perdono in validazione (W1 116 su
  BPIC 2012 W) e vincono in test. Il controllo del §4 (tagliati a destra < 5%) guarda l'ultima
  attività del caso, non i casi ancora aperti con attese lunghe: non lo vede.
- **Decisione: B3.2 bloccato** (meta sui reali non raggiunta, meta sui sintetici raggiunta). Scegliere
  altre varianti su questa validazione vorrebbe dire scegliere su una finestra distorta; il test non
  sceglie. Sblocca Sohayb, con una di queste: (a) validazione per W1 e RED su log con casi lunghi
  fatta di casi completi (finestra del fit che finisce prima, casi seguiti fino alla loro fine nel
  train), cambio del §5; (b) per le attese, i ritardi di SIMOD a scenario fissato come base di B3 sui
  reali (già misurati in test, scelta da fare prima di guardare altro); (c) un criterio del §4 sui
  casi aperti a fine periodo. Valutazioni in validazione usate: 5 su 20 (scheda 3), 3 su 20 (scheda 2).
- **Prodotto: niente in `main`.** Il porting dell'attribuzione (scheda 2, GO) è pronto sul branch
  `claude/b3-2-perche-si-aspetta-prodotto`: `backend/eventlog/waiting.py` (solo libreria standard),
  `waitingCauses` nei KPI del log reale quando inizio e persona ci sono sul 95% degli eventi, e
  nell'ispettore dell'attività «Perché si aspetta» con le cause in linguaggio di business («Le persone
  sono occupate in altro lavoro», «Fuori dall'orario di lavoro», «Si aspetta qualcosa da fuori:
  clienti, fornitori, altri uffici», «Il lavoro si raccoglie e si fa a lotti»). Gate UX fatto lì
  (Playwright desktop 1440 × 900 e Pixel 7, `docs/vpt/ux/B3.2/` sul branch): letti tutti gli
  screenshot, niente gergo, risposta prima del dettaglio, niente testo tagliato né scroll
  orizzontale, axe WCAG 2 A/AA senza violazioni; corretto un dato del fixture incoerente (30
  esecuzioni accanto a «3 → 3»). Entra in `main` solo se Sohayb decide che la meta dei sintetici basta
  per la parte visibile, o dopo il GO sui reali.
- **Code review** (`code-review`, livello alto, sul diff contro `origin/main`): 10 rilievi. Corretti:
  orari letti nell'ora locale del log (prima in UTC); abilitazione registrata usata così com'è; eventi
  senza persona che abilitano le altre attività; niente batching con inizi registrati al minuto; quote
  per il simulatore (`idle`, `on_shift`) solo a richiesta, costo ora lineare (160.000 eventi in 2,0 s,
  prima 16,6 s); niente cause nei KPI di periodo; l'ispettore non dice «parte appena può» quando il log
  non lo sa, nasconde le cause sotto lo 0,5% e non mostra «0 attese»; voce delle skill in LOG.
  Motivato e lasciato come limite noto con test `xfail(strict)`: chi compare poco nel log ha un orario
  stretto (cambiarlo ora cambierebbe l'algoritmo validato e misurato; seguito proposto: orario comune
  per i gruppi con pochi eventi, con scheda). Motivato: la finestra delle cause usa la regola di
  concorrenza, quella dell'attesa media dei KPI no (per costruzione diverse sui rami paralleli).
- **`simplify`:** i 4 revisori in parallelo si sono fermati sul limite di uso dell'API; fatto a mano sul
  codice di ricerca: tolto il riepilogo per attività dal banco (vive sul branch del prodotto),
  nessuna funzione morta, nessun duplicato con G3b (il driver riusa `g3b/run.py`: `evaluate`, budget,
  cache, misura). Il `compare` del report è sostituito solo dentro un `with` per non toccare G3b.
- Nessun codice del prodotto in `main`: niente ast-grep del backend da applicare qui (lanciato sul
  branch del prodotto: 0 rilievi), niente `security-review` (nessuna autenticazione né tenant).
- Skill: `code-review`, `simplify` (a mano), `react-ui-patterns` per l'ispettore; gate UX con
  Playwright e axe come da WORKFLOW (`ui-visual-validator` non caricata: lettura degli screenshot
  fatta direttamente).
- **Difetto del banco di G3b, da correggere con Sohayb:** `within_intervals` usa `<`, quindi due
  risultati identici con IC nullo (sintetici di un giorno) risultano diversi e `compare` dà
  "perde". In G3b: 246 confronti identici; sulle primarie, 4 RED "persi" della scheda Attese in
  validazione (Insurance_Claims, 3 e 5 timer dopo) sono pari. Nessun verdetto cambia (nessuna scheda
  arrivava alla maggioranza). `g3b/report.py` non si tocca qui; `b3_2/report.py::compare` conta pari
  i risultati identici. Correzione proposta: `<=` o uguaglianza esplicita in `within_intervals`.

---

## 2026-11-26 — G3b benchmark dei motori scientifici — fatto

- Branch / PR: `spike/sim-g3b-ablation`, #195, CI verde. Dipendenze chiuse: PROTO-01 (#190).
- Schede di go/no-go (PROTOCOL.md §7), scritte **prima di ogni misura** di G3b. Valgono per
  ogni componente, prima sulla validazione (scoperta sul fit, confronto con l'ultimo 20% del
  train) e poi sul test dei log di sviluppo (scoperta sull'intero train); holdout chiusi.

  | Componente | Ipotesi | Candidato | Base da battere | Metrica primaria | Guardia | Log |
  | --- | --- | --- | --- | --- | --- | --- |
  | Arrivi | AT-KDE coglie andamento globale, giorno della settimana e ora: gli arrivi simulati somigliano di più a quelli veri della distribuzione dei tempi fra arrivi di SIMOD | SIMOD con ritardi estranei + arrivi AT-KDE | "B = A"; SIMOD con ritardi estranei | CAR | W1, NGD, RED, AED, CED; tempo e memoria | dove CAR è identificabile (§4, ricalcolato anche per la validazione) |
  | Attese (ritardi estranei) | modellare i ritardi estranei avvicina la posizione degli eventi nel caso | SIMOD con ritardi estranei | "B = A"; SIMOD senza ritardi (calendari fissi) | RED | W1, NGD, AED, CED, CAR; tempo e memoria | dove RED è identificabile |
  | Calendari delle risorse | i calendari scoperti spiegano quando si lavora: senza, gli eventi cadono a tutte le ore | SIMOD con ritardi estranei (calendari scoperti) | "B = A"; lo stesso scenario con calendari 24/7 | CED | W1, NGD, RED, AED, CAR; tempo e memoria | dove CED è identificabile |
  | Control flow e risorse condizionali | regole che dipendono dal caso (alberi di decisione di ProSiT) prevedono meglio i percorsi delle probabilità fisse | ProSiT con regole (profondità 3) | "B = A"; SIMOD con ritardi estranei; ProSiT senza regole (profondità 0) | NGD | W1, RED, AED, CED, CAR; tempo e memoria | dove NGD è identificabile |
  | Approccio intero: ProSiT | un twin a regole batte il twin di processo con arrivi parametrici | ProSiT con regole | "B = A"; SIMOD con ritardi estranei | W1 | NGD, RED, AED, CED, CAR; tempo e memoria | dove W1 è identificabile |
  | Approccio intero: AgentSimulator | un twin ad agenti (passaggi di mano fra risorse) batte il twin di processo | AgentSimulator, architettura e ritardi scelti da lui sul 20% finale del suo input (default del paper) | "B = A"; SIMOD con ritardi estranei | W1 | NGD, RED, AED, CED, CAR; tempo e memoria | dove W1 è identificabile |

  - **GO** solo se vale contro **ogni** base della riga: primaria vince (IC 95% separati) sulla
    maggioranza dei log dove è identificabile e non perde su nessuno; nessuna guardia perde su
    più di un log; discovery e simulazione entro il budget del §6 e al massimo il doppio della
    base; il modello prodotto supera VAL-01 (`require_sound`). AgentSimulator non produce un
    modello di processo da verificare: per lui la condizione VAL-01 è "non verificabile" e
    conta come non soddisfatta. ProSiT usa una rete di Petri dell'Inductive Miner (sound per
    costruzione): si dichiara così, senza `require_sound`.
  - **NO-GO** se manca una condizione; **NOT VALIDATED** se la primaria è identificabile in
    meno di 2 log. Metriche NOT VALIDATED nel log: calcolate, marcate, non contano.
  - **Diagnosi, non schede:** SIMOD con ritardi estranei + arrivi di A rigiocati (quelli del
    gemello ingenuo) separa l'effetto del modello degli arrivi dal resto del twin; Prosimos
    diretto contro percorso del prodotto su uno scenario di G3 dice se il simulatore della
    ricerca è lo stesso del prodotto.
  - **Budget (§6), uguale per tutti:** discovery ≤ 2 h e ≤ 12 GB per configurazione e log;
    ≤ 20 valutazioni sulla validazione (qui 1 per configurazione: nessuna griglia, gli
    strumenti girano con i default pubblicati; la ricerca interna di SIMOD e di
    AgentSimulator usa solo il loro input, mai la nostra validazione); simulazione ≤ 10 minuti
    per replica; G3b ≤ 120 h. Fuori budget = sconfitta su tutte le metriche, con tempo e
    memoria misurati. Il tempo di "SIMOD con ritardi estranei" è scoperta senza ritardi +
    ritardi (riusa il BPMN, come in G3).
  - **Misura:** 10 repliche, seed `20261124 + replica`, tanti casi quanti il periodo da
    prevedere a partire dal suo primo inizio; le sei distanze di B2 con IC 95% (t); tempo di
    discovery, tempo di simulazione e picco di memoria (somma della memoria residente
    dell'albero dei processi, campionata). Codice esterno (SIMOD 5.2.1, ProSiT 1.0.5,
    AgentSimulator, AT-KDE) solo in venv di ricerca, mai importato dal prodotto.
- **Esito (2026-11-26).** Misurati i 25 log di sviluppo × 2 fasi × 9 configurazioni (450
  risultati, holdout chiusi): **12 schede su 12 NO-GO**, in validazione e in test. Nessun
  componente esterno entra in B3 così com'è. "B = A" resta l'asticella più dura, anche sui
  sintetici. Tabelle e verdetti in `tests/simulation/benchmark/g3b/results.md`, comando in
  `tests/simulation/benchmark/g3b/README.md`. Esiti: 389 misurati, 17 fuori budget, 35 non
  applicabili, 9 falliti. Calcolo speso ~34 h (budget 120 h).

  | Componente | Primaria | Contro "B = A" (val / test) | Contro la base senza il componente (val / test) | Decisione |
  | --- | --- | --- | --- | --- |
  | Arrivi AT-KDE | CAR | 7-0-16 / 6-4-14 | SIMOD con ritardi: 0-6-17 / 3-9-12 | **NO-GO** |
  | Attese (ritardi estranei) | RED | 5-2-16 / 6-0-17 | SIMOD senza ritardi: 4-13-6 / 4-16-3 | **NO-GO** |
  | Calendari delle risorse | CED | 6-8-11 / 2-7-16 | calendari 24/7: 13-5-7 / 12-2-11 | **NO-GO** |
  | Control flow condizionale (ProSiT) | NGD | 0-16-7 / 0-16-7 | ProSiT senza regole: 6-17-0 / 12-11-0 | **NO-GO** |
  | Approccio intero ProSiT | W1 | 4-7-12 / 0-7-16 | SIMOD con ritardi: 8-7-8 / 7-3-13 | **NO-GO** |
  | Approccio intero AgentSimulator | W1 | 5-6-12 / 1-2-20 | SIMOD con ritardi: 12-2-9 / 11-1-11 | **NO-GO** (anche VAL-01 non verificabile) |

  Vince-pari-perde sui log dove la primaria è identificabile (fino a 25). Fallito, fuori
  budget o non applicabile = sconfitta (§6), per il candidato e per la base. Il confronto
  appaiato di PROTO-02 (`protocol.paired_comparison`, riportato accanto in `results.md`, non
  decide) dà sconfitte della primaria in ogni scheda come gli IC: nessun verdetto cambierebbe.

- **Decisione per componente** (da scheda, nessuna meta cambiata):
  - **Arrivi — NO-GO per AT-KDE.** Non si applica a 15 log su 25 (meno di 14 giorni con arrivi
    nell'input: i 5 Insurance_Claims e i 5 Pharmacy in entrambe le fasi, i 5 Loan_Application
    in validazione).
    Dove gira, prolunga il ritmo di fine train: su BPIC 2017 W test genera 7.376 casi in 57
    giorni invece di 83 (CAR 281 contro 117 di SIMOD). **Diagnosi:** gli arrivi di A rigiocati
    dentro lo stesso scenario SIMOD battono gli arrivi di SIMOD in test su CAR 12-7-5 e AED
    13-11-1 (BPIC 2017 W: CAR 30,2 contro 117, AED 39 contro 68): il modello degli arrivi conta
    e quello empirico è il migliore provato. Candidato per B3.1, con scheda propria.
  - **Attese — NO-GO per i ritardi estranei di SIMOD.** Contro SIMOD senza ritardi RED è quasi
    sempre pari (13 e 16 log), vince su 4, perde su 3-6; contro "B = A" perde su 16-17. Vince
    dove G3 l'aveva visto: BPIC 2017 W test RED 8,1 contro 11,4. Limite: SIMOD con ritardi
    riottimizza anche risorse e calendari (40 iterazioni senza seed), quindi il confronto non
    isola solo i ritardi. Per B3.2 serve un'ablazione con il resto fissato.
  - **Calendari — NO-GO.** Contro i calendari 24/7 CED vince su 12-13 log ma perde su 7-11
    (Pharmacy e Insurance_Claims, sintetici di 1-2 giorni, dove 24/7 è più vicino al vero);
    contro "B = A" perde su 11-16. Su BPIC 2017 W test i calendari 24/7 danno W1 10,3 contro
    18,8: il calendario scoperto allunga i casi.
  - **Control flow condizionale — NO-GO.** NGD non vince mai contro "B = A" (0 log, 7 perse).
    Le regole aiutano ProSiT (contro ProSiT senza regole 12-11-0 in test, 0 sconfitte), ma
    restano sotto "B = A" e perdono su 5-6 log contro SIMOD.
  - **ProSiT intero — NO-GO.** W1 perde contro "B = A" su 12-16 log. Fallisce su
    AcademicCredentials validazione (overflow di data in una replica); su BPIC 2013 la
    discovery (allineamenti) supera le 2 ore. Non ripetibile al bit: i parametri del control
    flow seguono l'ordine in cui Python itera le transizioni della rete di Petri; due passate
    su Loan_Application cambiano le medie dentro gli IC.
  - **AgentSimulator — NO-GO.** VAL-01 non verificabile (nessun modello di processo) e W1 perde
    contro "B = A" su 12-20 log. È però l'unica configurazione che batte "B = A" su W1, AED e
    CAR di un log del paper in test: BPIC 2017 W, W1 12,3 contro 30,6, AED 22,1 contro 42,8,
    CAR 25,6 contro 35,9 (perde su NGD, RED, CED). Fuori budget su BPIC 2012 W test (una
    replica oltre 10 minuti) e BPIC 2012 (discovery oltre 2 ore); overflow di date su
    AcademicCredentials e Loan_Application_5_timers; non applicabile agli Insurance_Claims (un
    giorno solo).
- **VAL-01 sugli scenari scoperti:** 11 scenari SIMOD su 100 non supererebbero l'import del
  prodotto: tutti quelli di BPIC 2013 (casi bloccati a un'unione dopo «Completed», in
  entrambe le fasi) e quello senza ritardi di AcademicCredentials test (ciclo senza uscita,
  come in G3). Conta già nelle schede come condizione mancata; per B3.3 è la prova che la
  discovery deve produrre modelli sound.
- **Holdout: non aperti.** Nessun GO: la conferma sugli holdout del §7 non serve a nessuna
  decisione. Aprirli resta una decisione di Sohayb (una volta, `final_evaluation(1cfaa147…)`).
- **Iterazioni del banco** (nessuna sulle mete): 1) strumenti esterni come sottoprocessi nei
  venv di ricerca, solo percorsi di log di sviluppo; 2) Prosimos della ricerca contro percorso
  del prodotto su BPIC 2012 W extr di G3: repliche identiche al bit (`engine_check.json`);
  3) AT-KDE e AgentSimulator dichiarano quando non si applicano (codice d'uscita 3);
  4) budget del §6 fatti rispettare negli strumenti (codice 4): prima un AgentSimulator su
  BPIC 2012 W ha tenuto una replica 88 minuti; l'allarme `SIGALRM` non scattava mentre ProSiT
  aspettava i worker di joblib, ora è un timer su thread e il driver ferma i figli rimasti;
  5) una discovery fuori budget resta in cache per le varianti che la usano; 6) con tre
  processi in parallelo il container è andato fuori memoria su ProSiT (BPIC 2013 validazione):
  rifatto da solo, fuori budget per memoria (oltre 12 GB); 7) metriche ripetibili al bit su due passate (Loan_Application) per "B = A",
  SIMOD simulato, AT-KDE e AgentSimulator.
- **Code review:** `code-review` 10 rilievi, tutti corretti o motivati: VAL-01 "non
  verificato" distinto da "supera"; errori imprevisti non fermano il giro; regola del doppio
  del costo solo fra misurati; costo salvato anche negli esiti fuori budget degli strumenti;
  pulizia dei file intermedi di SIMOD a ogni errore; seed e repliche controllati prima di
  riusare un risultato; motivo leggibile. Motivati: l'ablazione dei ritardi non isola le risorse
  (scritto sopra); `int(n·0,2)` di AgentSimulator copiato dall'originale (tutti i log hanno
  più di 5 casi). `simplify` (4 revisori): applicati la regola "pari" di B2 (`within_intervals`)
  invece di una seconda, esiti per codice d'uscita invece che per testo, budget passati dal
  driver, controllo preventivo di AgentSimulator, repliche validate (`replicas_error`),
  argomenti comuni in `tool_args`, log letto una volta per le due fasi, VAL-01 una volta per
  scenario, repliche lette una alla volta, report con ricerche uniche. Saltati: riuso dei
  lettori di `protocol_properties` e precalcolo delle distanze (moduli del protocollo e di B2
  fuori dal diff), formato unico dei CSV degli strumenti (contratto cambiato a misure in corso),
  un modulo comune per gli strumenti (restano script autonomi). ruff pulito; nessun codice del
  prodotto toccato (niente ast-grep di backend, niente `security-review`).
- **Da confermare con Sohayb:** la regola "al massimo il doppio del costo della base" non si
  applica contro "B = A" (non ha discovery; ogni modello costerebbe infinite volte di più);
  `COST_EXEMPT_BASES` in `report.py`. Nessun verdetto dipende da questa lettura.
- Skill: `code-review`, `simplify`. Nessuna UI: gate UX non applicabile.
- Prossimo passo: B3.1 con gli arrivi empirici (rigiocati) come candidato e scheda propria;
  B3.2 con l'ablazione dei ritardi a risorse fissate; PERF-01 ha già tempi e memoria di G3b.

---

## 2026-11-25 — RAD-01 inventario del radar e PROTO-02 secondo set — fatto

- Branch / PR: `claude/vpt-radar-inventory-j14bbw` (il branch assegnato alla sessione cloud, al
  posto di `chore/radar-inventory`).
- Meta RAD-01 (*proposta*): per ogni log del radar casi, eventi, attività, periodo, risorse, inizio
  e fine, osservabilità; ogni file confrontato per hash e nome con sviluppo e holdout; nessun
  holdout aperto → misura: 33/33 voci, 2.205 log, 42 file holdout marcati e mai aperti (8 con i
  nomi del primo set in Kronos, 34 del secondo set), sovrapposizioni dichiarate in PROTOCOL.md §10
  (comando: `uv run --with ijson python tests/simulation/benchmark/radar_inventory.py`, 22 min;
  report in `tests/simulation/benchmark/radar/inventory.md`).
- Meta PROTO-02 (*proposta*): ruolo di ogni voce del radar, secondo set congelato per hash prima
  dell'uso, confronti appaiati e metriche di CF-01 senza toccare il benchmark → PROTOCOL.md §10
  e §11, `holdout2.lock.json` `24974f9b…` (CallCenter, Road Traffic Fines con la copia di DAS-RP),
  primo lucchetto invariato; `test_protocol.py` 124 → 139 test, `test_radar_inventory.py` 22.
- Iterazioni: 1) giro di prova: falsi «contiene i casi» fra id numerici lunghi di processi diversi
  (BPIC19 OCEL contro AcademicCredentials) → gli id da soli valgono solo con attività in comune o
  ricodificate; JSON da 129 MB → relazioni più forti, al massimo 6; simulati del BPS Quality
  Framework letti come «completa» → marcatori di percorso; 2) OCEL fino a 11 GB → streaming con
  ijson; zip in 7 parti di `cdlg-drift-val` → riuniti con `zip -s 0`; 3) giro finale dopo la review.
- Trovato: ProCause non contiene file BPIC (solo `.gitkeep`); la copia di Helpdesk contiene BPIC
  2012 W e BPIC 2013 incidents (stessi casi, attività come numeri) e `env_permit` (CoSeLoG, escluso:
  forse lo stesso comune dell'holdout BPIC 2015); il BPS Quality Framework contiene
  AcademicCredentials identico per hash, BPIC 2012/2017 W e simulati, più CallCenter; AgentSimulator
  e AT-KDE solo Loan_Application; DAS-RP estratti di BPIC 2019, Sepsis, Road Traffic Fines e un
  sintetico Loan_Application; Kronos file con i nomi di Production e PurchasingExample. Sepsis e
  Hospital Billing: ospedale regionale (Mannhardt, ERP), BPIC 2011 ospedale accademico (van
  Dongen), dai metadati 4TU.
- Decisione di Sohayb (2026-11-25, dopo una revisione con la letteratura): secondo set confermato
  (CallCenter, Road Traffic Fines con l'estratto di DAS-RP come una sola famiglia; BPIC 2018 resta
  sviluppo), con precisazioni al protocollo: capacità distinte (descrittiva, predittiva,
  generalizzazione, controfattuale; Sargent 2013), due livelli di separazione (fra processi e nel
  tempo dentro ogni log), holdout usato una volta con codice e configurazioni congelati (Dwork 2015),
  CallCenter senza indipendenza organizzativa dichiarata finché la provenienza non è verificata
  (probabile CALL degli articoli di SIMOD; nessuna fonte pubblica la dice), GT-01 con scenari
  riservati. CF-01: 1% come margine standardizzato provvisorio, non soglia universale (SESOI,
  Lakens 2017); sensibilità a 0,5%, 2%, 5%; margine assoluto per baseline nulle; classi INCREASE,
  DECREASE, NEGLIGIBLE, INCONCLUSIVE con gli inconclusivi riportati; bias e metriche continue senza
  soglia. Rimandati come estensioni: decision regret, tasso di interventi sbagliati, CRN per entità,
  ProCause. Non adottato: l'holdout 1 come validazione ripetuta (lo schema proposto lo disegnava
  così), perché contraddice PROTO-01 confermato, in cui il primo set si apre una volta alla fine di G3b.
- Prima: «procedi» di Sohayb preso come via libera alla proposta del secondo set;
  il sintetico di DAS-RP proposto in un primo momento è caduto (è Loan_Application di sviluppo):
  la categoria sintetica del secondo set la copre GT-01. Da confermare esplicitamente prima del
  merge: il secondo set e la soglia dell'1% per la direzione dell'effetto (CF-01).
- Code review: `code-review` 10 rilievi, tutti corretti (Wilcoxon oltre 20 repliche con
  l'approssimazione normale; istanti compatti ed epoch; copie decompresse o ricompresse degli
  holdout riconosciute per impronta del contenuto; OCEL grandi senza ijson riportati; messaggio
  della guardia con il set; lucchetto nuovo registrato nel processo; `--set 2` senza il primo
  lucchetto; contenuto delle parti train/test; marcatore `test`; file gzip chiusi). `simplify`
  (4 revisori): applicati un solo `sha256_stream`, helper riusati (`_local`, `summarize`,
  `DATASETS`), `compare` a calcolo unico, codice duplicato tolto; non applicati con motivo (PR):
  streaming in un passaggio, sketch degli id, alias spostati nella guardia, tabella dei set,
  statistica in un modulo a parte. Nessuna modifica ad autenticazione: niente `security-review`.
- Skill: code-review, simplify (backend e ricerca: nessuna skill di frontend). Nessuna UI: gate UX
  non applicabile.
- Seconda code review sulle modifiche di CF-01: 1 rilievo (intervallo della verità con un solo
  estremo), corretto. Test: `test_protocol.py` 124 → 144, `test_radar_inventory.py` 22.
- Prossimo passo: G3b (percorso critico), poi RAD-02 sui log di sviluppo del §10; GT-01 è libero.

## 2026-11-25 — Code review di RAD-00: login Supabase e host di Mannheim — fatto

- Branch / PR: `claude/delir-dataset-research-1a7xd5`.
- `DELIR_AUTH_PROVIDER`: normalizzato una volta in `Settings` (validatore); tolte le
  normalizzazioni sparse in `app.py` e `identity.py`, così avvio, `/v1/auth/config`, verifica
  delle richieste (`security.py:111`) ed egress (`egress.py:250`) leggono lo stesso valore.
  Test: `test_the_provider_is_read_in_one_form_everywhere` (`Supabase`, ` supabase `,
  `SUPABASE`); `test_supabase_auth.py` + `test_startup_guard.py` 60 passati su Postgres locale
  (`scripts/vpt_stack.sh`). `security-review`: nessuna vulnerabilità, il cambio chiude un ramo
  in cui un deploy Supabase avrebbe accettato il token condiviso.
- `gitlab.uni-mannheim.de` aggiunto all'ambiente BK-GPT: raggiungibile, ma risponde 404 a ogni
  richiesta, anche alla home. CDLG e SSD restano da scaricare dal computer di Sohayb.
- Branch aperti rispetto a `main`: `feat/sim-engine-interface` (ENG-01) fuso in `main` (#191)
  durante questa review, `main` riunito nel branch; `feat/canvas-agent-architecture` (26), `feat/mcp-server` (3), `claude/charming-hawking-0bmoev`
  (3, media), `fix/sim-zero-fixed-durations` (1, del 23/11) fuori dal VPT: segnalati a Sohayb,
  non fusi senza la sua decisione.
- Skill: code-review, simplify, security-review.
- Prossimo passo: i due prompt in `HANDOFF.md` (G3b; RAD-01 → PROTO-02).
## 2026-11-25 — ENG-01 Simulation Engine Interface — fatto

- Branch / PR: `feat/sim-engine-interface`.
- Meta: una sola interfaccia fra IR e motore (valida, compila, esegue, annulla,
  risultati); Prosimos adattatore, nessun modulo fuori dall'adattatore lo importa
  (regola ast-grep bloccante); canvas, agenti, API pubbliche e modelli invariati,
  suite `tests/simulation` ed e2e verdi senza modificarli → raggiunta. Misura: regola
  `python-engine-outside-adapter` 0 rilievi in `backend/` (15 prima del refactor);
  nessun file in `tests/` esistente modificato, `tests/simulation` + `tests/eventlog`
  848 passati, suite intera 3018; harness B2 `baseline.json` prima e dopo identico
  (SHA-256 `4e4fce5d…`, 9/9 dentro); nessun file del frontend toccato (e2e in CI).
- Iterazioni: 1) interfaccia e regola, 15 rilievi → 0; 2) un test nuovo ha trovato
  due istanze del motore (`get_engine()` e `get_engine("prosimos")` in cache separate)
  → un'istanza per nome; 3) il test del contratto nel venv del runner falliva
  (l'adattatore caricava httpx e le impostazioni) → all'import solo `ir.compile`;
  4) harness interrotto da un run chiuso dal fixture dei test lanciati in parallelo:
  rilanciato da solo.
- Code review: `code-review` 7 rilievi. Corretti: il worker che annullava un run perso
  lo segnava fallito anche se rimesso in coda, e il runner restava carico oltre il
  limite → il worker non annulla (il verbo resta, collegarlo richiede uno stop nel
  runner); regola estesa agli import relativi; gruppo delle risorse letto una volta per
  log; namespace BPMN da una sola fonte; `prosimosCrossCheck` tolto nell'adattatore;
  funzione storica dopo le costanti. Motivati: `ir/from_prosimos` fuori dalla regola
  (è il lettore del formato di file, non il motore, ed è di VAL-01); nomi storici
  richiesti dai test invariati. `simplify` (4 revisori): tolti il verbo `activity_ids`
  (senza chiamanti), lo stato duplicato dell'annullamento (`Task.cancelling()`), il
  doppio controllo del log mancante, l'adattatore caricato in `storage` per un nome,
  un import doppio; rami della regola uniti; modulo dei log risolto una volta. Non
  applicati: togliere `cancel`/`validate` (verbi richiesti dalla meta), `ir`
  risolto dal registro invece di un'eccezione nella regola, helper per il BPMN della
  richiesta (schema già presente 6 volte prima del diff). `backend/CODE_QUALITY.md`:
  Protocol al confine, dataclass per gli eventi, nessun `Any` nuovo; ast-grep 5 regole
  a 0 sui file toccati; ruff e mypy puliti (mypy ora copre `backend/simulation/engine`).
  Nessuna modifica ad autenticazione o isolamento: niente `security-review`.
- Decisioni: meta (*proposta*) confermata da Sohayb il 2026-11-25 ("procedi") con la
  misura sopra, compreso `cancel` presente nell'interfaccia ma non usato dal worker.
- Skill: `code-review`, `simplify` (backend: nessuna skill di frontend).
- Trovato per strada: `tests/simulation/benchmark/b2/baseline.json` nel repo è
  precedente a IMP-01 (`import_notes` 4 invece di 5 sulle Procure_to_Pay), metriche
  identiche. Non aggiornato qui. Branch vecchi non miei, molto indietro su `main`:
  `claude/charming-hawking-0bmoev`, `feat/mcp-server`, `feat/canvas-agent-architecture`,
  `fix/sim-zero-fixed-durations`.
- Prossimo passo: ENG-02 dopo LIC-01; per un annullamento vero serve uno stop nel runner.

---

## 2026-11-25 — RAD-00 Research Radar nel manifest e nel piano — fatto

- Branch / PR: `claude/delir-dataset-research-1a7xd5`.
- Origine: analisi «Dataset & Research Radar» portata da Sohayb; decisione di Sohayb: servono
  più dati, si usano tutti i dataset per la ricerca (il prodotto non è in vendita).
- Meta: 21 dataset e 12 repository nel manifest con URL e MD5 o commit, scaricati e verificati;
  `fetch --all` invariato → misura ottenuta: 33/33 scaricati e verificati, 0 errori, ~24 GB estratti nella cache (bpic-ocel2 18 GB) (comando:
  `uv run python scripts/fetch_datasets.py fetch --collection radar`).
- Cosa è cambiato:
  - `datasets/manifest.json`: 33 voci con `"collection": "radar"` e `kind`
    (Zenodo, 4TU, GitHub, GitLab), ognuna con i punti del piano che la usano;
  - `scripts/fetch_datasets.py`: `fetch --collection <nome>`; `--all` resta il nucleo,
    `--all --collection radar` prende entrambi; test in `test_dataset_manifest.py`;
  - `docs/vpt/RESEARCH_RADAR.md`: catalogo, lacune coperte, regole, Ground Truth Benchmark,
    tre correzioni al protocollo, scorecard della North Star;
  - `PLAN.md`: sezione R (RAD-00, RAD-01, PROTO-02, RAD-02, ANA-01, GT-01, DRIFT-01, OC-01),
    CF-01 e PERF-01 estesi, ordine aggiornato; Master Plan V2 aggiornato (tabella dei dataset,
    ordine di esecuzione, paragrafo sul radar).
- Decisioni: il radar è una collezione separata; i 6 holdout di PROTO-01 non si toccano.
  Esclusi dal manifest i BPIC 2015 del pacchetto OCEL (Municipality 1 è holdout, gli altri
  comuni sono lo stesso processo). Nessun evento di un log del radar letto: solo nomi, dimensioni,
  licenze. Nel repo pubblico non entra nessun file del radar, solo il manifest.
- Non acquisiti: CDLG e Steady-State Detection (`gitlab.uni-mannheim.de` rifiutato dal proxy),
  Helpdesk originale (Mendeley), ProcessLog (sorgente non identificata). Sostituti nel radar:
  `cdlg-drift-val`, copia CSV di Helpdesk.
- Review: `code-review` (1 rilievo: `--all --collection` saltava il nucleo, corretto con test;
  una prima esecuzione sul `main` locale vecchio ha trovato un difetto preesistente, fuori da
  questo diff e confermato su `main`: `backend/security.py:111` e `backend/llm/egress.py:250`
  confrontano `delir_auth_provider` senza `strip().lower()`, mentre l'avvio e `/v1/auth/config`
  lo normalizzano; con `DELIR_AUTH_PROVIDER=Supabase` ogni token Supabase riceve 401. Da
  correggere in un punto a parte), `simplify` (selezione degli id unificata).
- Skill: code-review, simplify. Nessuna UI toccata: gate UX non applicabile.
- Prossimo passo: RAD-01 (inventario e deduplica), in parallelo al P0; poi PROTO-02.

## 2026-11-25 — PROTO-01 protocollo sperimentale — fatto

- Branch / PR: `docs/vpt-protocol`, #190, CI verde.
- Meta: `docs/vpt/PROTOCOL.md` con categorie, NOT VALIDATED per log e metrica, nessun log
  escluso, holdout congelati per hash prima di G3b, divisione train / validazione / test,
  budget, go/no-go; più un test che fallisce se il codice di selezione legge un holdout →
  consegnata. Misura: `test_protocol.py` 124/124 (`--noconftest`), `tests/simulation` sullo
  stack reale 885 passati e 5 saltati con la guardia attiva, `protocol_properties.py` su
  25/25 log di sviluppo, 0 non disponibili.
- Holdout, scelti e congelati alle 08:12 UTC del 2026-11-25 (commit `476e705`) prima di ogni
  misura: Production, ConsultaDataMining 2016-18, PurchasingExample, confidential_2000
  (pacchetto Camargo 2022, CC BY 4.0), BPIC 2015 Municipality 1 e BPIC 2011 Hospital (4TU,
  aggiunti al manifest). Lucchetto `1cfaa147a37187c1a319968f200c99d1cc5918ac0795c8a95e8ee70286c35cdb`.
  Letti per sceglierli solo nomi, dimensioni, licenze e la presenza di `qbp:` nel BPMN
  confidential; `cvs_pharmacy` non è un holdout: stesse attività di Pharmacy.
- Iterazioni: 1) regola dei casi tagliati "fuori dal 95% delle attività finali" → 6% su
  AcademicCredentials e 5% su BPIC 2012 W, per costruzione; ora conta l'eccesso sui casi
  maturi di A (2,5% e 0,7%); 2) BPIC 2013 incidents ha arrivi di B ×204 rispetto ad A:
  aggiunta la regola degli arrivi (fuori da ×0,5-×2, CAR NOT VALIDATED), uguale per tutti.
- Identificabilità: 3 log del paper e 20 sintetici validano le metriche osservabili; BPIC 2012
  NOT VALIDATED su W1, NGD, RED e durate; BPIC 2013 su W1, NGD, RED, CAR e durate (AED, CED,
  risorse valide). Cause delle attese, parametri veri e controfattuale solo sui sintetici.
- Code review: `code-review` 9 rilievi, tutti corretti: file derivati dagli holdout nel
  pacchetto Camargo (log simulati da modelli addestrati sugli holdout, BPMN vero modificato)
  ora chiusi per cartella e per prefisso; fase per thread invece che globale; lucchetto LF in
  `.gitattributes` (impronta stabile su Windows); `O_ACCMODE` assente su Windows; collegamenti
  fisici chiusi per inode; `.json` e `.xml` tolti dalle estensioni bloccate (falsi allarmi su
  `production.json`); colonna in più nella tabella; nessun sintetico saltato in silenzio;
  HANDOFF aggiornato. `backend/CODE_QUALITY.md`: proprietà in una dataclass e verdetti e
  categorie `Literal` invece di `dict` e stringhe libere. ast-grep 4 regole: 0. ruff e mypy
  puliti. `simplify`: i 4 revisori si sono fermati per il limite d'uso; revisione fatta in
  sessione: una sola funzione SHA-256, log e percorsi del harness riusati, controllo
  dell'hook solo su stringhe. Non applicati: `cases()` calcolato più volte in `properties`
  (script da 20 s), import dei moduli che vogliono il database nel test (serve lo stack).
  Nessuna autenticazione o isolamento fra clienti: niente `security-review`.
- Skill: `code-review`, `simplify`, `docs` (lettura del Master Plan V2). Nessuna di
  frontend: punto di ricerca senza UI, niente gate UX.
- Branch aperti all'inizio: tutti indietro rispetto a `main` e già mergiati, tranne
  `docs/vpt-no-contact` (#188, decisione di Sohayb), mergiato su `main` durante la sessione
  e ripreso qui.
- Decisioni (Sohayb, 2026-11-25): confermate così le soglie del §4, il budget del §6 e il
  go/no-go del §7. Nessuna meta abbassata.
- Prossimo passo: G3b, dentro `selection_phase()`, con le schede del §7 scritte prima.

---

## 2026-11-25 — VAL-01 validazione formale all'import — fatto

- Branch / PR: `feat/sim-formal-validation`, #189.
- Meta (confermata da Sohayb il 2026-11-25, prima era *proposta*): all'import nessun
  deadlock né livelock, fine raggiungibile da ogni stato, uscita da ogni ciclo > 0 e
  ripetizioni attese finite; AcademicCredentials di G3 rifiutato; 19 scenari del dataset e
  scenari SIMOD validi di G3 passano; messaggio in linguaggio di business; gate UX →
  raggiunta. Misura: `tests/simulation/test_soundness.py` 51/51 (19/19, 8/8, `_diff` e
  `_fuzz` rifiutati; ciclo con uscita 0,25 → 4 esecuzioni attese); API 400
  `process_cannot_finish` su import e run; e2e `simulation-import-validation` 6/6
  (chromium, mobile-chrome, axe pulito) e gli altri e2e d'import 14/14; `tests/simulation`
  sullo stack 812 passati; vitest simulazione 454/454.
- Iterazioni: 1) gioco dei gettoni con un ordine fisso → meta sui dati raggiunta subito;
  2) messaggio ripetitivo → «cosa non torna» e «cosa fare» separati, nome della decisione;
  3) due test di import toglievano l'uscita di un ciclo: ora tengono l'uscita (il rifiuto
  è corretto); 4) code review: il verdetto dipendeva dai nomi degli elementi → passo
  massimo; bozze e what-if → verifica anche al run; 5) simplify.
- Gate UX (`docs/vpt/ux/val-01/`, desktop 1440 × 900 e Pixel 7, aperti e letti): prima il
  titolo «alcuni casi non arriverebbero mai alla fine», poi il motivo con i nomi delle
  attività, «Cosa fare» a capo, «lo scenario non è cambiato», id nel motivo tecnico chiuso.
  Corretto: «Cosa fare» annegato nel paragrafo; «il motore» → «la simulazione»;
  «scoperta dal log» → «ricalcola il modello dai dati storici»; «nei dati … dai dati».
- Code review: `code-review` 8 rilievi, 7 corretti (nomi, inclusive > 10 rami, blocchi
  persi al limite di stati, bozze e what-if, gergo, attese calcolate sempre, HANDOFF),
  1 motivato (testo solo in italiano, come IMP-01). `backend/CODE_QUALITY.md`: errore di
  dominio tipizzato, nessun `Any`. ast-grep 4 regole: 0; ruff pulito; mypy pulito sui file
  nuovi. `simplify` 4 revisori: 14 applicati, 4 saltati con motivo (parser BPMN comune,
  cache fra import e run, endpoint di sola verifica, codice delle attese tenuto come prova
  della meta). Nessuna autenticazione o isolamento toccati: niente `security-review`.
- Skill: `react-ui-patterns`, `ui-visual-validator`, `code-review`, `simplify`.
- Decisioni: meta confermata da Sohayb; la verifica vale anche al run (oltre l'import),
  perché bozze e what-if non passano dall'import.
- Prossimo passo: G3b dopo PROTO-01; B3.3 usa `require_sound` come criterio.

---

## 2026-11-25 — Prosimos per l'MVP, nessun contatto con i titolari — fatto

- Branch / PR: `docs/vpt-no-contact`, #188. Solo piano e documenti; Master Plan V2
  corretto nel Claude Docs.
- Decisione (Sohayb, dopo aver parlato con chi di dovere): Prosimos resta il motore per
  l'MVP e per i test del prodotto con le aziende; dopo l'MVP si sostituisce con un motore
  nativo sull'IR o con licenza permissiva (ENG-02, dietro ENG-01). Nessun contatto con i
  titolari del codice: la richiesta esce da LIC-01.
- Mete: nessuna abbassata.

---

## 2026-11-24 — Master Plan V2 diventa un programma di ricerca — fatto

- Branch / PR: `docs/vpt-research-program`. Solo piano e documenti; Master Plan V2
  aggiornato nel Claude Docs (otto suggerimenti accettati da Sohayb, più North Star,
  protocollo, Simulation Engine Interface e ordine di esecuzione).
- Fatti verificati:
  - DeliR ha una propria IR (`backend/simulation/ir/`) compilata per Prosimos, ma nessun
    motore di esecuzione proprio.
  - All'import oggi c'è solo l'allineamento fra IR e BPMN (`ir/bpmn_check.py`), nessuna
    validazione formale.
  - Prosimos 2.1.0 è su PyPI dal 2026-09-21, senza licenza nei metadati, ed è la versione
    del runner.
  - AT-KDE ha una versione estesa su Process Science 3:9 (2026),
    doi:10.1007/s44311-026-00041-z.
- Decisioni (Sohayb):
  1. SIMOD resta un benchmark.
  2. Obiettivo: un motore proprietario di discovery e simulazione, validato,
     utilizzabile commercialmente e indipendente. Valore originale su quattro livelli:
     Automatic Model Selection, Causal Simulation, Adaptive Calibration, Uncertainty
     Quantification.
  3. North Star su cinque dimensioni: predictive accuracy, formal correctness,
     counterfactual reliability, computational efficiency, technological independence.
  4. Prima LIC-01, PROTO-01, VAL-01, ENG-01 e G3b; nessun candidato implementato prima.
  5. Nessun log escluso: BPIC 2013 resta, con le metriche non identificabili dichiarate
     NOT VALIDATED. Holdout indipendenti, validazione controfattuale, benchmark
     computazionale.
  6. Ogni componente ha criteri quantitativi, test e go/no-go scritti prima.
- Mete: quelle dei punti nuovi sono *proposta*, da confermare. Nessuna meta esistente
  abbassata; B3 ora dipende da G3b e da B3.1-B3.3.
- Prossimo passo: LIC-01, PROTO-01, VAL-01, ENG-01 in sessioni parallele.

---

## 2026-11-24 — IMP-01 avviso sugli arrivi troncati — fatto

- Branch / PR: `feat/sim-import-expon-warning`, #185.
- Meta: importando uno scenario con arrivi `expon` e media vicina al massimo, DeliR
  avvisa in linguaggio di business con cosa cambia e cosa fare; lo scenario resta
  com'era; avvisano le 4 Procure_to_Pay, nessuno dei 15 altri; gate UX → raggiunta.
  Misura: `tests/simulation/test_prosimos_import.py` 118/118 (19 scenari: 4 avvisano,
  15 no; arrivi ricompilati identici al file), API 2 test sullo stack reale, e2e
  `simulation-import-arrivals` 4/4 (chromium e mobile-chrome, axe pulito, controllo
  anti-gergo), vitest simulazione 452/452, `tests/simulation` sullo stack 746 passati.
- Iterazioni: 1) regola sul codice di pix_framework 0.15 (rifiuto e ricampionamento,
  non taglio al massimo): media prodotta 1240,5 s contro 1241,8 campionati, +45%;
  2) nota `warning` e pannello d'import; 3) prova col file vero: il consulente veniva
  fermato da 3 ID di porte di unione da associare → il template li elenca; 4) gate UX:
  su mobile il bottone schiacciava il testo in colonna e la media appariva
  "30.083333333333332" → bottone sotto il testo, media a 3 cifre; 5) code review e
  simplify.
- Gate UX (`docs/vpt/ux/imp-01/`, desktop 1440 × 900 e Pixel 7, aperti e letti):
  risposta e azione prima dei dettagli, nessun "esponenziale", "Prosimos", "node-…"
  nel percorso ordinario, nessun testo tagliato dopo la correzione. "Prima" non
  catturato: il flusso col file vero si fermava alla richiesta di associare gli ID.
- Code review: `code-review` 8 rilievi, tutti corretti (avviso falso con ritmi per mese,
  arrotondamento che azzerava i passi brevi, `withArrival` che perdeva i mesi, toast
  senza avviso con limiti non validi, arrotondamento diverso Python/JS, unità scelte
  prima di arrotondare, rimando in inglese a dettagli in italiano, HANDOFF). `simplify`
  (4 revisori): porte di unione dal template del server invece di un parser BPMN nel
  client, campi di mappatura calcolati una volta, secondi nell'avviso, golden
  condiviso Python/TS, stesso controllo della lingua delle altre viste. Non applicati:
  `arrivalsRunFaster` privato (lo usano i test e il golden), `_arrival_notes` che
  restituisce una lista (stile delle altre note), calcolo pigro delle porte (sparito
  col template). `backend/CODE_QUALITY.md`: tolto un `Any`; regola duplicata
  frontend/backend motivata (l'editor valida le bozze senza chiamare il server) e
  tenuta uguale dal golden. ast-grep 4 regole: 0 rilievi; ruff e mypy puliti. Nessuna
  modifica ad autenticazione o isolamento: niente `security-review`.
- Skill: `ui-visual-validator`, `code-review`, `simplify`.
- Decisioni: soglia 10% fra media scritta e prodotta; correzione proposta "massimo ≥ 5
  volte la media" (scarto 3%).
- Prossimo passo: B3 (SIM-36b è chiuso).

---

## 2026-11-24 — SIM-36b baseline "B = A" sui log train/test — fatto

- Branch / PR: `feat/sim-benchmark-train-test`.
- Meta: "B = A" (impara dal train, prevede il test) misurata sui 3 log reali del paper con
  metriche, repliche e formato di B2, salvata con il comando per rifarla; BPIC 2013
  incidents marcato come non adatto al confronto A→B → raggiunta. Comando:
  `run_baseline.py AcademicCredentials BPIC_2012_W BPIC_2017_W` (seed 20261124, 10 repliche, ore):

  | Log | W1 | NGD | RED | AED | CED | CAR |
  | --- | --- | --- | --- | --- | --- | --- |
  | AcademicCredentials | 28,827 ± 3,601 | 0,179 ± 0,006 | 25,856 ± 2,223 | 62,309 ± 6,194 | 1,391 ± 0,116 | 95,460 ± 17,106 |
  | BPIC_2012_W | 28,061 ± 2,000 | 0,083 ± 0,005 | 10,140 ± 2,565 | 29,710 ± 4,414 | 0,800 ± 0,155 | 38,215 ± 4,309 |
  | BPIC_2017_W | 30,602 ± 1,481 | 0,079 ± 0,001 | 11,359 ± 1,570 | 42,785 ± 4,042 | 0,660 ± 0,011 | 35,916 ± 3,821 |

  Contro lo scenario SIMOD del paper di B2: "B = A" migliore in 17 confronti su 18, pari
  su CAR di AcademicCredentials. Stessi file bit per bit su due passate; i JSON SIM-36 di
  BPIC 2012 e 2013 rilanciati con metriche identiche (aggiunti solo `split` e la marcatura).
- Iterazioni: 1) estensione di `run_baseline.py` (A = train, B = test, fuso UTC perché i
  CSV non ne hanno) → numeri uguali a quelli della decisione del 2026-11-24; 2) la
  marcatura di BPIC 2013 non compariva con il JSON vecchio: rilancio dei BPIC.
- Code review: `code-review` 7 rilievi, tutti corretti (log mancante in B2 → nota invece
  di KeyError; file di B2 scelto dal chiamante, `--b2`; un log con seed diverso non
  cancella il confronto degli altri; nota di BPIC 2013 solo se il log è nella cartella;
  `compare_with_paper` usa la regola comune; docstring; etichette pubbliche
  `METRIC_LABELS`). `backend/CODE_QUALITY.md`: nessun rilievo (script di benchmark, nessun
  errore inghiottito: log indisponibile o confronto non fatto sono scritti). ast-grep
  (4 regole): 0. ruff e mypy puliti. `simplify` con 4 revisori: una fonte per log
  (`SOURCES`) invece dei rami `if key in REAL_LIFE`, `ROOT` e `manifest_entry(id)`
  riusati, un solo `cell()` per media ± intervallo, etichetta del benchmark nella fonte.
  Non applicati, con motivo: `within_intervals` resta identica a G3 (stesso hunk, merge
  pulito); costanti dei percorsi train/test comuni con G3 (da fare quando G3 è su main);
  rilettura dei CSV nei test (≈20 KB, trascurabile).
- Skill: `code-review`, `simplify`. Nessuna di frontend: punto di ricerca senza UI,
  niente gate UX.
- Decisioni: nessuna meta cambiata.
- Prossimo passo: G3 e B3 misurano il twin contro questa baseline; G3 può usare
  `run_baseline.measure` invece della sua copia del gemello.

---

## 2026-11-24 — G3 spike SIMOD — fatto

- Branch / PR: `spike/sim-simod-discovery`.
- Meta: SIMOD scopre i 3 log reali dal train, lo scenario si importa in DeliR (FUZZY
  compresi), si valuta sul test con l'harness di B2 contro lo scenario del paper, decisione
  scritta → raggiunta. Comandi: `tests/simulation/benchmark/g3/discover.sh all`, poi
  `uv run python tests/simulation/benchmark/g3/evaluate.py` sullo stack reale (seed
  20261124, 10 repliche). Tabelle complete in `tests/simulation/benchmark/g3/results.md`.
- Misura (ore, media ± IC 95%, più basso è meglio; "ingenuo" è il "B = A" di SIM-36 con
  A = train e B = test):

  | Log | Scenario | RED | AED | W1 cycle time | CAR |
  | --- | --- | --- | --- | --- | --- |
  | AcademicCredentials | SIMOD 5.2.1 fissi | 6649 ± 2136 | 6904 ± 2196 | 295,4 ± 29,7 | 254,2 ± 36,4 |
  | AcademicCredentials | SIMOD 5.2.1 FUZZY | 10074 ± 3042 | 10372 ± 3061 | 324,0 ± 67,2 | 270,1 ± 41,5 |
  | AcademicCredentials | paper in DeliR | 77,5 ± 0,2 | 121,4 ± 23,3 | 174,8 ± 0,4 | 131,0 ± 25,9 |
  | AcademicCredentials | ingenuo | 25,9 ± 2,2 | 62,3 ± 6,2 | 28,8 ± 3,6 | 95,5 ± 17,1 |
  | BPIC 2012 W | SIMOD 5.2.1 fissi | 178,0 ± 0,1 | 172,6 ± 9,2 | 175,3 ± 0,0 | 41,5 ± 6,5 |
  | BPIC 2012 W | SIMOD 5.2.1 FUZZY | 87,5 ± 9,8 | 123,0 ± 9,6 | 307,4 ± 50,1 | 66,0 ± 9,1 |
  | BPIC 2012 W | SIMOD 5.2.1 fissi + ritardi estranei | 65,3 ± 2,4 | 92,7 ± 10,9 | 42,5 ± 2,1 | 65,8 ± 10,4 |
  | BPIC 2012 W | paper in DeliR | 178,5 ± 0,0 | 221,5 ± 8,2 | 175,7 ± 0,0 | 85,8 ± 8,1 |
  | BPIC 2012 W | ingenuo | 10,1 ± 2,6 | 29,7 ± 4,4 | 28,1 ± 2,0 | 38,2 ± 4,3 |
  | BPIC 2017 W | SIMOD 5.2.1 fissi | 183,0 ± 0,0 | 244,4 ± 14,2 | 252,9 ± 0,0 | 112,7 ± 11,6 |
  | BPIC 2017 W | SIMOD 5.2.1 FUZZY | 167,1 ± 0,7 | 241,8 ± 12,0 | 230,2 ± 0,9 | 123,6 ± 11,3 |
  | BPIC 2017 W | SIMOD 5.2.1 fissi + ritardi estranei | 8,1 ± 0,5 | 106,3 ± 9,3 | 17,9 ± 1,7 | 154,6 ± 9,0 |
  | BPIC 2017 W | paper in DeliR | 183,5 ± 0,0 | 303,4 ± 9,7 | 253,3 ± 0,0 | 169,6 ± 9,4 |
  | BPIC 2017 W | ingenuo | 11,4 ± 1,6 | 42,8 ± 4,0 | 30,6 ± 1,5 | 35,9 ± 3,8 |

  - Contro lo scenario del paper: SIMOD 5.2.1 a calendari fissi è migliore su 4/4 metriche
    sia su BPIC 2012 W sia su BPIC 2017 W. Su AcademicCredentials è molto peggiore.
  - Contro l'ingenuo: vince solo BPIC 2017 W con i ritardi estranei, su RED (8,1 contro 11,4)
    e W1 (17,9 contro 30,6). AED e CAR restano dell'ingenuo ovunque; BPIC 2012 W CRISP è pari
    su CAR. In tutto 2 coppie log × metrica vinte su 12.
- Tempo di discovery (SIMOD, preprocessing + pipeline, 4 vCPU; wall-clock nel report):
  AcademicCredentials 106 s, BPIC 2012 W 687 s, BPIC 2017 W 1545 s a calendari fissi; FUZZY
  e ritardi estranei riusano quel BPMN e aggiungono 389-1133 s. I `diff` sono stati misurati
  con 3 discovery in parallelo.
- Cosa l'import ha dovuto adattare: niente. Solo note informative: attività istantanee
  (1-16 per scenario) e "calendari probabilistici" sui FUZZY (306 calendari su
  AcademicCredentials, importati grazie a CAL-01). I timer dei ritardi estranei entrano
  senza note. DeliR riproduce la valutazione di SIMOD stesso (BPIC 2012 W fissi: RED
  178,0/178,0, W1 175,3/175,3; tabella in `results.md`): l'import è fedele, gli scarti
  sono del modello scoperto.
- Cosa SIMOD non sa fare (visto qui):
  - **Cicli senza uscita.** Su AcademicCredentials il gateway dopo "Avanzar recepcion
    documentos" ha uscita 0 e ritorno 1 (attività in 2 casi su 398 del train): chi entra
    ripete ~1000 volte, RED 6649 h. SIMOD lo vede nella sua valutazione (RED ~6240 h) e lo
    sceglie lo stesso: la sua metrica di ottimizzazione (2-gram) non lo punisce. Riaperto il
    ciclo alla frequenza del train (`fix_dead_loops.py`, diagnosi, non uno scenario SIMOD):
    RED 77,9 ± 0,5, pari al paper; AED 233 e CAR 254 restano peggiori.
  - **Ritardi estranei su AcademicCredentials:** SIMOD crolla (timestamp nel 2262,
    `OutOfBoundsDatetime` in pandas) per lo stesso ciclo. Traccia in `g3/failures/`.
  - **Riproducibilità:** nessun seed (hyperopt): rilanciata, la discovery dà scenari
    diversi. Gli scenari usati sono nel repo.
  - **Arrivi:** CAR peggiore dell'ingenuo in 7 scenari SIMOD su 8, pari nell'ottavo (BPIC 2012 W fissi).
  - I calendari FUZZY non sono meglio dei fissi: W1 peggiore su BPIC 2012 W (307 contro 175).
- Nota di B2 su Procure_to_Pay: non tocca questi confronti. Gli arrivi scoperti sono tutti
  lognorm (lo scenario del paper usa gamma), con media lontana dal massimo; nessun `expon`
  troncato.
- **Decisione G3: SIMOD sì, come motore di discovery di DeliR, a queste condizioni.**
  1. Gira come lavoro in background in un servizio a parte, come il runner: Python 3.12,
     Java, da 2 a 45 minuti per log su 4 vCPU. Lo scenario prodotto si salva con versione e
     configurazione, perché la discovery non è riproducibile.
  2. Variante di partenza: calendari fissi + ritardi estranei. È l'unica che si avvicina
     all'ingenuo (BPIC 2017 W lo batte su RED e W1); senza ritardi W1 è 6-8 volte quello
     dell'ingenuo.
  3. Prima di proporlo al consulente, DeliR controlla lo scenario: un gateway che torna
     indietro con probabilità 1 e uscita 0 blocca l'import con un messaggio chiaro (oggi
     passa in silenzio). Su log piccoli come AcademicCredentials (398 casi) lo scenario non
     è affidabile.
  4. Uno scenario SIMOD non è "validato" finché non batte "B = A" sul test con gli
     intervalli: oggi succede su 2 coppie log × metrica su 12. La meta H1 di B3 (batte "B =
     A" su ≥ 3 log) SIMOD da solo non la raggiunge: B3 parte da SIMOD con i ritardi
     estranei come base e lavora su arrivi (CAR) e attese (AED).
- Cosa è cambiato:
  - `tests/simulation/benchmark/g3/`: configurazioni, `discover.sh`, `evaluate.py`,
    `fix_dead_loops.py`, scenari scoperti, risultati, README con i comandi.
  - `eval_harness.py`: `Scenario.source` per scenari esterni; `import_into_new_process` e
    `within_intervals` condivisi. Verificato che `b2/baseline.json` dei 3 reali resta
    identico.
  - Nessun file di prodotto toccato; `run_baseline.py` e B6 non toccati, solo riusato
    `NaiveTwin`.
- Iterazioni:
  1) Gemello ingenuo mio, spostato sul primo inizio, sostituito da quello di SIM-36 (mediana,
     repliche con intervallo): AED di AcademicCredentials da 165 a 62 h.
  2) Aggiunta la variante con i ritardi estranei (configurazioni `_extr` di SIMOD) quando è
     stato chiaro che il divario con l'ingenuo è nelle attese, tema del paper.
  3) Le prime discovery hanno perso `runtimes.json` per una modifica allo script in corsa:
     copiato a mano, script ora tutto dentro `main`.
- Code review:
  - `code-review`: 10 rilievi, tutti corretti. I principali: `all` si fermava al crash noto;
    una discovery fallita lasciava lo scenario vecchio; il controllo del seed di B2 arrivava
    dopo 15 minuti di simulazioni; doppio import per scenario; tempi ereditati sulle diagnosi.
  - `backend/CODE_QUALITY.md` e le 4 regole ast-grep: 0 rilievi; aggiunti i test delle
    trasformazioni deterministiche (`g3/test_g3_spike.py`).
  - `simplify` con 4 revisori: 5 corretti (regola degli intervalli condivisa con B2,
    grafo BPMN del backend nella diagnosi, etichette uniche, cartella nel risultato, niente
    `deepcopy`) e 3 saltati con motivo (letture ripetute dei log < 1% del tempo; percorsi dei
    log scritti a mano, pochi e a basso rischio in uno spike).
  - Nessuna autenticazione o isolamento fra clienti toccati: niente `security-review`.
- Skill: `code-review`, `simplify`. Nessuna di frontend: punto di ricerca senza UI, quindi
  niente gate UX.
- Con la meta di B3 decisa da Sohayb lo stesso giorno (batte "B = A" train/test su W1, RED e
  AED senza sovrapposizione), nessuno scenario SIMOD passa: il migliore (BPIC 2017 W con
  ritardi estranei) vince su RED e W1, perde su AED.
- Prossimo passo: SIM-36b (il "B = A" train/test è già misurato qui, da portare nel
  benchmark) e IMP-01, poi B3 con SIMOD (fissi + ritardi estranei) come candidato di
  partenza; proposto un punto Prod per il controllo dei cicli senza uscita nell'import.

---

## 2026-11-24 — B6 throughput del simulatore (G2) — fatto

- Branch / PR: `spike/sim-throughput`.
- Meta: run al minuto misurati sul percorso del prodotto (API, coda, worker, runner
  Prosimos 2.1); what-if 10 ripetizioni × 1.000 casi in meno di 60 s dalla richiesta al
  risultato salvato e leggibile → raggiunta. Misura finale (comando:
  `uv run python tests/simulation/benchmark/throughput.py --check`, 4 CPU, 3 giri):

  | Worker del runner | What-if (s) | Run/min |
  | --- | --- | --- |
  | 1 | 22,9-26,1 | 23-26 |
  | 2 | 14,3-14,5 | 41-42 |
  | 4 | 11,3-11,5 | 52-53 |

- Iterazioni: 1) script di carico e riga delle fasi nel worker; prima misura sul codice
  di `main`: 21,5-23,6 / 14,9-18,8 / 11,5-16,3 s, meta gia' raggiunta; impronte salvate;
  2) profilo: motore = Prosimos, analisi 0,2 s, salvataggio 0,1 s, export del log 0,3 s
  a run; con piu' worker i posti oltre il primo aspettavano il giro periodico (10 s);
  3) la richiesta di un gruppo avviava piu' drenaggi → 10,1-11,1 s con 4 worker;
  4) `simplify` ha portato la correzione alla radice: la richiesta sveglia il giro
  della coda; 5) l'harness B2 ha mostrato una corsa reale (run "completed" prima del
  suo log, 404): completamento atomico con KPI e log; 6) misura finale e harness B2.
- Risultati invariati: impronte di KPI e log identiche in ogni giro e al riferimento
  (`b6/fingerprints.json`); harness B2 rilanciato: `baseline.json` identico bit per bit
  (`24809a7f…`), 9/9 dentro. Suite `tests/simulation` sullo stack: 703 passati.
- Code review: `code-review` 8 rilievi, tutti corretti (drenaggi falliti non attesi,
  attesa in coda di un run rimesso in coda, regex delle fasi, riga anche per i run
  falliti, run rieseguito, orologi diversi, commenti, file di log non chiusi);
  `backend/CODE_QUALITY.md`: un parser di orari duplicato, rimosso (si usa quello della
  coda); 4 regole ast-grep: 0 rilievi; ruff e mypy puliti. `simplify` con 4 revisori:
  corretti il pool di drenaggi nella richiesta (sostituito dal risveglio del giro), il
  riuso di `ProductPath` e del seed di B2, i nomi delle fasi in un posto solo, polling
  a 0,5 s, campo `sum` inutile. Non applicati, con motivo: timer passato come argomento
  invece di una contextvar (stato nascosto peggiore), colonna `queued_at` per i run
  rimessi in coda (migrazione per un caso raro), ritocchi di forma dello script
  (intestazioni, URL, ExitStack). Nessuna modifica ad autenticazione o isolamento:
  niente `security-review`.
- Skill: `code-review`, `simplify` (nessuna di frontend: lavoro di backend). Nessun
  gate UX: il punto non cambia cio' che il cliente vede.
- Decisioni: scenario fisso Loan_Application tradotto nei campi del pannello, perche'
  le ripetizioni esistono solo su `simulation-runs`.
- Prossimo passo: B7 (ottimizzazione) puo' partire quando V3 e' chiuso; G3 e B3 come
  da piano.

---

## 2026-11-24 — decisioni di Sohayb su benchmark, B3, import e infrastruttura — fatto

- Branch / PR: `docs/vpt-decisions-2026-11-24`. Solo piano e documenti.
- Misure che hanno portato alle decisioni (strumenti di SIM-36, seed 20261124):
  - **Taglio A/B su BPIC 2012.** Metà dei casi, metà del tempo e metà del tempo senza
    l'1% di code danno W1 16,3, 16,5 e 17,6 h. Il criterio conta poco.
  - **Taglio A/B su BPIC 2013 incidents.** Con ogni taglio il 100% dei casi di B è
    troncato dalla fine del log; con la metà del tempo A ha 7 casi. Il log è una foto
    degli incidenti aperti a maggio 2012, non un flusso.
  - **"B = A" sui 3 log train/test del paper** contro il modello SIMOD simulato da B2:
    "B = A" vince 14 confronti su 15 con intervalli separati (pari su CAR di
    AcademicCredentials). W1 vale 28,8 contro 174,8 h, 28,1 contro 175,7 h e 30,6
    contro 253,3 h.
- Decisioni (Sohayb, 2026-11-24):
  1. Il benchmark A→B principale sono i 3 log train/test; nuovo punto SIM-36b. BPIC
     2012 resta. BPIC 2013 incidents si marca come non adatto al confronto A→B.
  2. La meta di B3 sui sintetici è confermata (gateway ±0,05, durate ±10%). Sui reali
     "batte B = A" diventa: sui 3 log train/test, su W1, RED e AED, con intervalli al
     95% separati. NGD resta fuori dal criterio perché "B = A" ripete tracce reali e
     parte avvantaggiato sui percorsi.
  3. L'import avvisa sugli arrivi `expon` con media vicina al massimo; nuovo punto IMP-01.
  4. `DELIR_ADMIN_TOKEN` in staging e prod e la VM per l'isolamento fra clienti li
     sblocca Sohayb.
- Mete abbassate: nessuna. La meta di B3 sui reali è più precisa e più dura (tutti e 3
  i log, tre metriche).
- Prossimo passo: SIM-36b in una sessione nuova, poi G3 e B3; IMP-01 in parallelo.

---

## 2026-11-24 — SIM-36 baseline pubblica "B = A" — fatto

- Branch / PR: `feat/sim-benchmark-baseline`, #178.
- Meta: baseline "B = A" misurata su BPIC 2012 e BPIC 2013 incidents e salvata nel repo con
  il comando per rifarla → raggiunta. Comandi: `run_baseline.py bpic2012`,
  `run_baseline.py bpic2013_incidents`; log scaricati con `fetch_datasets.py`, MD5 del
  manifest verificato. Seed 20261124, 10 repliche, ore:
  - BPIC 2012: W1 16,931 ± 1,518, NGD 0,055 ± 0,002, RED 16,554 ± 1,567, AED 60,281 ± 3,275,
    CED 0,222 ± 0,013, CAR 48,697 ± 2,653.
  - BPIC 2013 incidents: W1 383,995 ± 7,811, NGD 0,329 ± 0,004, RED 176,788 ± 3,981,
    AED 334,396 ± 16,091, CED 1,751 ± 0,079, CAR 290,944 ± 6,383.
  Stesso seed, stessi file bit per bit.
- Iterazioni:
  1) BPIC 2013 letto con 0 eventi: il ciclo di vita è un sottostato. Ora è parte
     dell'attività, con eventi istantanei.
  2) Spostamento di A non a settimane intere: CED 6,7 h su BPIC 2012, misurava la rotazione
     del calendario. Con le settimane intere: 0,35.
  3) Code review: l'ancoraggio sul minimo portava un caso del 2010 a spostare tutto, con
     AED 17.945 h. Con l'ancoraggio sulla mediana: 334 h.
  4) Ora legale: spostare in UTC perdeva un'ora (CED 0,21 dopo). Spostare ogni evento
     sull'orologio locale cambiava le durate a cavallo del cambio d'ora: ora si sposta
     l'inizio del caso.
  5) Il primo JSON perdeva la descrizione delle distanze, sovrascritta dalle metriche.
- Cosa è cambiato:
  - `run_baseline.py` usa le distanze di B2, scrive un file per log e non sovrascrive una
    misura con un motivo di indisponibilità.
  - `benchmark_datasets.py` scarica dal manifest, con una mappatura e un fuso per log.
  - `benchmark_metrics.py` è stato tolto.
  - `docs/simulation-benchmark.md` riscritto.
- Decisioni:
  - Ancoraggio sulla mediana e settimane intere: scelta di metodo, documentata.
  - Lo scarto fino a 3,5 giorni resta in AED e CAR.
  - Nessuna meta cambiata.
- Code review:
  - `code-review`: 9 rilievi, 7 corretti e 2 motivati.
  - `backend/CODE_QUALITY.md` e ast-grep: 0 rilievi.
  - `simplify` con 4 revisori: 5 corretti, 6 saltati con motivo (dettaglio nella PR).
- Skill: `code-review`, `simplify`. Nessuna skill di frontend: punto di ricerca senza UI,
  quindi niente gate UX.
- Prossimo passo: G3 e B3 misurano il twin contro questa baseline con lo stesso comando.

---

## 2026-11-24 — B2 harness di valutazione — fatto

- Branch / PR: `feat/sim-eval-harness`.
- Meta: (1) stesso seed, stesso `baseline.json` bit per bit sui 19 scenari →
  raggiunta: due passate complete con il seed 20261124, SHA-256 identico
  (`24809a7f…`), e `test_same_seed_same_baseline_bit_for_bit` sullo stack reale.
  (2) 3 log reali contro la riga `original` del paper, 10 repliche come il paper →
  9/9 dentro (comando: `uv run python tests/simulation/benchmark/eval_harness.py`):

  | Log | Metrica | DeliR | Paper | Scarto | Somma IC |
  | --- | --- | --- | --- | --- | --- |
  | AcademicCredentials | RED | 77,464 ± 0,210 | 77,211 ± 0,350 | 0,254 | 0,561 |
  | AcademicCredentials | AED | 121,397 ± 23,249 | 132,824 ± 26,746 | 11,427 | 49,995 |
  | AcademicCredentials | W1 cycle time | 174,837 ± 0,421 | 174,662 ± 0,962 | 0,175 | 1,383 |
  | BPIC 2012 W | RED | 178,538 ± 0,020 | 178,545 ± 0,013 | 0,007 | 0,034 |
  | BPIC 2012 W | AED | 221,446 ± 8,148 | 223,843 ± 8,438 | 2,397 | 16,586 |
  | BPIC 2012 W | W1 cycle time | 175,710 ± 0,036 | 175,721 ± 0,033 | 0,011 | 0,069 |
  | BPIC 2017 W | RED | 183,545 ± 0,019 | 183,555 ± 0,018 | 0,010 | 0,037 |
  | BPIC 2017 W | AED | 303,353 ± 9,738 | 296,035 ± 9,531 | 7,318 | 19,269 |
  | BPIC 2017 W | W1 cycle time | 253,314 ± 0,033 | 253,330 ± 0,021 | 0,017 | 0,053 |

  (3) baseline dei 16 sintetici con W1, NGD, RED, AED, CED, CAR e intervalli →
  `tests/simulation/benchmark/b2/baseline.md`.
- Iterazioni: 1) punti aperti: 10 repliche (script del paper, upstream `26c88a0^`),
  libreria Apache 2.0; la libreria 2.2 riproduce `metrics.csv` del paper a tutte le
  cifre dai suoi log; 2) formule portate in `log_distance.py`, test rosso poi verde
  contro i numeri della libreria (rel. 1e-9) e contro la riga del paper; 3) harness
  sul percorso del prodotto: 9/9 dentro al primo giro, nessuna metrica da correggere;
  4) code review e simplify (sotto); 5) misura finale due volte.
- Prova sui sintetici: Procure_to_Pay scarta ~250 h sugli arrivi perché il suo log di
  riferimento ha intervalli quasi costanti (mediana 1802 s, metà centrale 1789-1822 s)
  mentre Prosimos 2.1 legge `expon [1805, 5, 3600]` come esponenziale tagliato:
  semantica del motore che ha generato il log, non della pipeline (lo stesso JSON arriva
  al runner). Dettagli in `HANDOFF.md`, sezione B2.
- Code review: `code-review` 4 rilievi, tutti corretti (baseline parziale sovrascritta,
  `--replicas` non validato, KPI non confrontato con il log riletto, versione del motore
  mancante); `backend/CODE_QUALITY.md` e le 4 regole ast-grep: nessun rilievo;
  `simplify` 9 corretti, 6 saltati con motivo nella PR. Nessun codice di backend
  toccato, quindi niente `security-review`.
- Skill: `code-review`, `simplify` (nessuna di frontend: lavoro di ricerca e backend).
- Decisioni: metriche portate nel nostro codice invece del venv 3.12; W1 del cycle time
  del paper ricavato dai suoi log con la stessa libreria, bin di un'ora come SIMOD.
- Prossimo passo: SIM-36 e G3 in parallelo (ordine del piano), poi B3.

---

## 2026-11-24 — CAL-01 calendari probabilistici (FUZZY) di SIMOD — fatto

- Branch / PR: `feat/sim-fuzzy-calendars`. Il lavoro c'era già su quel branch (15
  commit di una sessione precedente, mai in PR, partiti prima di #170): ripreso,
  mergiato `origin/main`, verificato e completato.
- Meta: uno scenario SIMOD con calendari FUZZY si importa senza perdere la
  disponibilità probabilistica, si ricompila identico e gira sul runner Prosimos 2.1
  dello stack; nessun rifiuto per FUZZY → raggiunta. Misura sullo stack reale:
  scenario scoperto da SIMOD 5.2.1 (`differentiated_fuzzy`, fasce di 60 minuti) sul log
  `Insurance_Claims_train.csv` in `datasets/simod/discovered/Insurance_Claims_fuzzy/`;
  import e round trip 81/81 (`uv run pytest --noconftest tests/simulation/test_prosimos_import.py`),
  motore 32/32 (venv del runner), API 6/6 con
  `DELIR_TEST_PROSIMOS_URL=$PROSIMOS_BASE_URL`: import → coda → runner HTTP 2.1 →
  database, 100 casi, `completed`. Suite `tests/simulation` con Postgres: 681 passati.
  Disponibilità al 20% contro 95%: tempo di ciclo medio ~193.000 s contro ~1.800 s.
- Iterazioni (sessione precedente): granularità in minuti interi; disponibilità *o*
  carico in `is_available`; SIMOD installato e lanciato sul dataset; nota per il
  consulente; code review con 7 rilievi chiusi.
- Iterazioni (questa sessione): 1) mancava il run sul runner HTTP dello stack (il test
  API usava un motore finto): test nuovo sul percorso del prodotto; 2) leggendo
  Prosimos e pix_framework: SIMOD scrive la fascia fino a mezzanotte con `endTime`
  "00:00:00" e l'IR la rifiutava, cioè un rifiuto per FUZZY su scenari veri (quello del
  dataset finisce alle 15 e non lo mostrava); il motore leggeva "23:59:59" perdendo
  l'ultima fascia e spostava in silenzio gli orari fuori granulo. Test rossi, poi
  corretti; due casi sintetici del round trip usavano un granulo che non cadeva sui
  loro orari; 3) probabilità accettate e ignorate su fasce degli arrivi e delle durate:
  ora il tipo le esclude.
- Code review: `code-review` (3 rilievi, tutti corretti), `backend/CODE_QUALITY.md`,
  ast-grep (0 rilievi su `backend/simulation/ir`), ruff e mypy puliti; `simplify` con 4
  revisori: corretti posizione di `probability`, riuso di `_clock`, `MIDNIGHT`, un
  ciclo solo, loader condiviso dello scenario SIMOD. Non applicati, con motivo:
  `availability` resta un `Literal` esplicito accanto a `granule_minutes`
  (CODE_QUALITY: Literal per i modi); i controlli dell'import restano perché danno il
  percorso nel file; gli helper che rendono FUZZY gli scenari sintetici producono
  probabilità diverse di proposito. Efficienza: nessun rilievo (1,5 ms per
  validazione su 896 fasce).
- Skill: `code-review`, `simplify`, `ui-visual-validator`. Gate UX: screenshot desktop
  e mobile (pannello, pagina, focus da tastiera) in `docs/vpt/ux/cal-01/`, letti: la
  nota parla di persone e fasce, il dettaglio tecnico è dietro "Dettagli", nessun
  testo tagliato, focus visibile; e2e `simulation-prosimos-import` 10/10 su chromium e
  mobile-chrome.
- Prossimo passo: B2 (in corso in un'altra sessione); UX-01 è chiuso.

---

## 2026-11-24 — UX-01 reale contro simulato leggibile — fatto

- Branch / PR: `fix/ux-real-vs-simulated`, #173.
- Meta: nel percorso ordinario nessun termine tecnico, plurali corretti, pannello leggibile su
  mobile senza scorrere oltre il canvas, gate UX → raggiunta. Misura: e2e
  `e2e/simulation-eventlog.spec.ts` 14/14 su chromium e mobile-chrome con axe pulito e un
  controllo che fallisce se il testo visibile contiene IC 95%, P50, P90, 2-grammi, warm-up,
  errore assoluto medio, replica/repliche o KPI; vitest `src/features/process/simulation` 438/438.
- Skill: ui-ux-designer, web-design-guidelines, accessibility-compliance-accessibility-audit,
  ui-visual-validator; code-review, simplify.
- Prova del consulente (cosa ho cambiato e perché, rileggendo da non statistico):
  - "Validazione aggregata" → "Confronto con il log reale": dice cosa si confronta, non il metodo.
  - "1 repliche confrontate con 3 casi reali" → "1 simulazione a confronto con 3 casi reali.":
    "replica" e "run" sono gergo; il plurale era sbagliato. Ora i conteggi hanno _one/_other in it ed en.
  - Colonne "Media repliche · IC 95%", "Scarto medio", "Errore assoluto medio" → "Simulato (media)"
    e "Differenza"; IC, scarto ed errore assoluto vanno nei "Dettagli per specialisti" con
    distanze (2-grammi), percentili su tutti i casi, seed e warm-up.
  - P50/P90 → "Metà dei casi si chiude entro", "9 casi su 10 si chiudono entro": è la domanda
    che il consulente si fa. "Tempo di attraversamento" → "Durata di un caso".
    "Lavorazione" → "Tempo di lavoro". "KPI" → "Indicatore".
  - Verdetto spostato in alto ("prima la risposta") e riscritto in percentuali con soglie in parole.
  - Con una sola simulazione la tabella aggregata ripeteva quella della simulazione scelta: tolta.
    Con un gruppo resta, con gli stessi nomi di riga e la frase che spiega sopra/sotto.
  - L'avviso sui casi diversi ora dice i numeri ("Il log ha 3 casi, la simulazione 300 casi") e non
    nomina il warm-up; la nota sulla taratura è riscritta senza "capacità predittiva".
  - "abilitazione"/"eseguibile" → "quando il caso è pronto a partire"; i motivi in colonna sono più corti.
  - Avvisi a fondo pagina con plurali veri: "1 attività del log non è nel modello: resta fuori dal confronto".
- Mobile: sotto i 1199px il pannello dell'event log viene prima del disegno, e
  `overflow-anchor: none` evita che la pagina salti sul disegno quando un passo cambia altezza
  (prima il contenitore finiva scrollato a 721 px, sul canvas).
- Gate UX: 16 screenshot in `docs/vpt/ux/ux-01/` (desktop 1440×900 e Pixel 7; schermata e pannello
  intero; una simulazione, gruppo, dettagli aperti, log con soli completamenti), tutti aperti e
  letti. Correzioni nate dalla lettura: nomi diversi per lo stesso indicatore nelle due tabelle,
  marcatore del `<details>` sparito, motivo "non confrontabile" su 5 righe.
- Review: `code-review` 4 rilievi, tutti corretti; `simplify` 4 revisori, corretti 9 rilievi,
  saltati 2 fuori scopo (vedi PR e HANDOFF).
- Prossimo passo: B2 e CAL-01 proseguono nelle loro sessioni.

---

## 2026-11-24 — chiusura B1, stack reale, meta di B2 — fatto

- Branch / PR: #170 (B1a + B1b, chiude anche #169) mergiata; #171
  `env/vpt-local-stack`.
- Meta: #170 su `main` con CI verde → raggiunta. Stack reale avviabile in una sessione
  cloud senza Docker → raggiunta: `scripts/vpt_stack.sh start` in 9 s dopo il primo
  avvio; con lo stack `tests/server/test_app.py` 12/12 sul database vero e
  `test_simulation_ir_engine.py` 29/29 su Prosimos 2.1.
- Iterazioni: 1) #170 in conflitto con `main` (CONF-02 e SEC-ADMIN fatti in
  parallelo): conflitti solo in `PLAN.md` e `HANDOFF.md`, risolti tenendo tutto;
  2) mobile-safari 4/4 rosso anche su `main` dal merge di #168: riprodotto con il
  viewport iPhone 14, la barra degli strumenti copriva l'evento cliccato; il test ora
  tocca l'arco visibile; 3) lo script restava appeso perché Postgres ereditava lo
  stderr del chiamante: corretto.
- Cosa è cambiato: `scripts/vpt_stack.sh`; in `WORKFLOW.md` "una sessione, un
  punto", "Più agenti in parallelo" e "Stack reale"; meta di B2 in `PLAN.md`.
- Decisioni (Sohayb): meta di B2 senza il 10% fisso (riproducibilità, nessuna
  differenza statistica dal paper sui 3 log reali, baseline sui sintetici); misure
  del simulatore sullo stack reale locale, non sui database di staging o prod; B2,
  CAL-01 e UX-01 in parallelo, un agente per punto.
- Code review: il diff di #170 era già passato da `code-review` (9 + 9 rilievi
  corretti); il merge ha portato solo documenti e un test e2e. #171 non tocca il
  codice dell'app.
- Prossimo passo: B2, CAL-01 e UX-01 in tre sessioni nuove.

---

## 2026-11-24 — B1b import dal frontend tramite il server — fatto

- Branch / PR: `feat/sim-prosimos-import-ui`, verso `main` (contiene B1a, #169).
- Meta: uno scenario che l'editor non rappresenta (SIMOD) si importa dal server e si
  simula così com'è, con il report in linguaggio di business → raggiunta. Misura: test
  API 4/4 (il run arriva al motore con le stesse attese), e2e 8/8 su chromium e
  mobile-chrome, unit 4/4.
- Iterazioni: 1) endpoint e test API; 2) pannello e2e verde al primo giro; 3) gate UX:
  accenti mancanti e "1 percorso … valgono" nei messaggi del server, corretti;
  4) code review (skill `code-review`): 9 rilievi, tra cui risposte obsolete che
  ricomparivano e guasti del server che cancellavano il motivo dell'editor; tutti
  corretti, con e2e per risposta lenta, guasto del server e scenario adattato.
- Skill: `react-ui-patterns`, `code-review`. Gate UX: screenshot desktop e mobile letti.
- Decisione: i calendari FUZZY non si rifiutano per sempre: nuovo punto CAL-01.
- Prossimo passo: CAL-01.

## 2026-11-23 — B1a import Prosimos lato server — fatto

- Branch / PR: `feat/sim-prosimos-import`.
- Meta: 19/19 scenari importati nell'IR e ricompilati con gli stessi parametri,
  differenze dichiarate → raggiunta. Misura: `uv run pytest --noconftest
  tests/simulation/test_prosimos_import.py` → 61 passati. Controprova: alterando
  dell'1% la conversione dell'esponenziale il test fallisce su 19 casi.
- Iterazioni: 1) profilo dei 19 scenari: 640 durate `fix 0`, 47 orari con
  microsecondi, 48 porte d'unione, 4 calendari non usati; 2) IR esteso (durata zero,
  microsecondi) invece di riscrivere i dati; 3) prima implementazione: 44/44;
  4) code review (skill `code-review`): 9 rilievi, tutti corretti con un test ciascuno.
- Decisioni: l'IR accetta attività istantanee e orari al microsecondo, vieta arrivi a
  intervallo zero; i calendari FUZZY di SIMOD si rifiutano (DeliR non li esegue).
- Skill: `code-review`. Gate UX: non applicabile (solo backend), si applica in B1b.
- Prossimo passo: B1b.

## 2026-11-23 — CI di main verde — fatto

- Branch / PR: `claude/funny-babbage-cw4b84`, [Eng-suso/BK-GPT#168](https://github.com/Eng-suso/BK-GPT/pull/168).
- Meta: 5/5 e2e rossi su `main` (stesso shard, stessi test) → 8/8 passati in
  `simulation-escalation` e `simulation-eventlog` (chromium, locale).
- Iterazioni: 1) mock `/validation` mancante → crash `reading 'cycle'`; 2) log con
  soli completamenti: il confronto per attività spariva (difetto vero, corretto nel
  componente); 3) test fermi al copy e al wizard precedenti; 4) gate UX: messaggio
  "Calcolo il confronto…" bloccato per sempre (`isPending` su query disabilitata),
  corretto con `isLoading`.
- Gate UX: screenshot prima/dopo desktop e mobile in `docs/vpt/ux/complete-only-log/`,
  letti. Emerso il gergo nel percorso ordinario e il layout mobile: nuovo punto UX-01.
- Skill: `code-review`, verifica visiva con screenshot.
- Prossimo passo: merge della PR, poi B1 o UX-01.

## 2026-11-23 — Workflow di ingegneria — fatto

- Branch / PR: `claude/funny-babbage-cw4b84`, [Eng-suso/BK-GPT#168](https://github.com/Eng-suso/BK-GPT/pull/168).
- Cosa è cambiato: `WORKFLOW.md` (ciclo di un punto, checkpoint, regola "mangiare la
  complessità", gate UX con screenshot, skill e code review obbligatorie),
  `HANDOFF.md` (dove siamo adesso), rimando in `CLAUDE.md` e `AGENTS.md`.
- Code review: revisione manuale del diff completo. Rilievi corretti: id
  duplicati nel manifest non rilevati; `noqa` sulla riga sbagliata. CodeRabbit
  rimosso su richiesta di Sohayb: config, skill `code-review` e `autofix`; le sue
  regole ast-grep restano in `.ast-grep-rules/`, due bloccanti in CI. Verificato il
  download git di SIMOD e Prosimos (commit fissato, MD5 di `input_output_files.zip`).
- Gate UX: non applicabile, nessuna schermata cambiata.
- Prossimo passo: B1.

## 2026-11-23 — D0 dataset nel repo — fatto

- Branch / PR: `claude/funny-babbage-cw4b84`, PR verso `main`.
- Meta: tutti i dataset elencati da Sohayb nel manifest, ognuno scaricabile e
  verificato → raggiunta. Misura: `scripts/fetch_datasets.py verify` (3/3 nel
  repo) e `fetch` di BPIC 2012, BPIC 2013 e BPIC 2020 con MD5 coincidente.
- Cosa è cambiato:
  - nel repo (CC BY 4.0 e Apache-2.0): input e metriche del dataset Extraneous
    Activity Delays (Zenodo 10435849), configurazioni e log di esempio di SIMOD;
  - nella cache, con MD5 o commit fissato: output completi del paper (99,6 MB),
    reproducibility package di Camargo et al. (282,8 MB), BPIC 2012, BPIC 2013,
    repository Prosimos e SIMOD;
  - BPIC 2020 (CC BY-NC) come dataset `academic`, con `--allow-noncommercial`;
  - `tests/simulation/test_dataset_manifest.py` in CI;
  - corretto `tests/simulation/benchmark/benchmark_datasets.py`: gli uuid 4TU
    erano quelli del DOI storico e l'API rispondeva "does not exist". Ora BPIC
    2012 e 2013 si scaricano e si caricano.
- Decisioni: il repo è pubblico, quindi i dati 4TU (termini 4TU), BPIC 2020
  (non commerciale) e Prosimos (nessuna licenza upstream) restano scaricabili e
  non copiati, in attesa di conferma di Sohayb. Ambiente cloud **BK-GPT** con
  `zenodo.org` e `data.4tu.nl`.
- Prossimo passo: B1 (import Prosimos tollerante sui 19 scenari), poi B2.

## 2026-11-23 — CONF-01 conformance log ↔ BPMN — fatto (backend)

- Branch: `ccr-9b6e10c9-jmjsbm`. Prima: revisione e merge su `main` di
  `fix/p0-egress-inventory` e `claude/funny-babbage-cw4b84` (pytest 2849 passati
  con Postgres e Neo4j, vitest 822 passati, ruff, mypy, ast-grep, tsc, lint).
- Origine: audit architetturale esterno; mancava il confronto fra i casi
  eseguiti e il comportamento consentito dal modello (diverso dall'audit
  fonti ↔ modello di `agents/conformance_audit.py`).
- Cosa è cambiato:
  - `backend/eventlog/conformance.py`: BPMN → rete di Petri, token-based replay
    per variante con ricerca BFS delle transizioni silenti, fitness di Rozinat e
    van der Aalst pesata per casi, deviazioni per elemento;
  - `GET /v1/workspace/event-logs/{id}/conformance`: usa il mapping e
    l'abbinamento confermati, avvisa se il BPMN è cambiato dopo l'abbinamento.
- Misura: LoanApp (SIMOD) 500/500 casi conformi in 0,01 s; togliendo «Appraise
  property» a 3 casi, 497 conformi e le 3 deviazioni attribuite all'elemento
  giusto.
- Limiti dichiarati nel modulo: solo flusso di controllo (le condizioni sui dati
  non si valutano), join inclusivo approssimato, sottoprocesso atomico, casi
  aperti con token rimanenti.
- Gate UX: non applicabile, nessuna schermata cambiata.
- Prossimo passo: CONF-02 (vista per il consulente) oppure B1, come da piano.

## 2026-11-24 — CONF-02 vista di conformance e SEC-ADMIN — fatto

- Branch: `ccr-9b6e10c9-jmjsbm`.
- CONF-02: nuovo passo «Aderenza al processo» nel wizard degli event log, fra
  «Risorse» e «Reale contro simulato». Verdetto in parole («2 casi su 3 seguono il
  disegno»), passi saltati o fatti senza i precedenti, percorsi reali fuori dal
  disegno, attività del log senza passo, overlay sul BPMN con legenda propria
  (fino al 10% / 10–40% / oltre il 40% dei casi). Fitness e metodo solo nei
  dettagli per specialisti.
- Contratto: `cases_affected` per elemento (casi distinti), avvisi come codici con
  parametri, 409 con codice stabile (`not_mapped`, `no_model`,
  `model_not_replayable`) dal gestore comune degli errori.
- SEC-ADMIN (dall'audit): con auth accesa e senza `DELIR_ADMIN_TOKEN`, ogni client
  era amministratore. Ora fuori dallo sviluppo le operazioni amministrative
  rispondono 403; all'avvio un warning lo dice. **Attenzione al deploy**: in
  staging e prod va impostato `DELIR_ADMIN_TOKEN` per poter cancellare.
- Misura: vitest 828+ verdi, e2e `simulation-eventlog` 12/12 (chromium e
  mobile-chrome, axe WCAG 2 A/AA pulito), pytest eventlog e server verdi.
- Gate UX: screenshot desktop e mobile aperti e letti; corretta la legenda del
  disegno, che parlava ancora di scarto dei tempi.
- Review: `code-review` (10 rilievi, tutti corretti), `simplify` (4 revisori;
  saltato solo l'helper della lingua, schema già diffuso in ~10 file),
  `security-review` (nessuna vulnerabilità; il cambio di `security.py` restringe
  soltanto i permessi).
- Skill: code-review, simplify, security-review; per l'UI ui-visual-validator
  (screenshot letti) e accessibility (axe).
- Prossimo passo: B1 (import Prosimos tollerante), poi UX-01.

## 2026-12-06 — S2 Experiment Runner e `ComparisonVerdict` — fatto

- Branch: `claude/enterprise-agents-analysis-9e2508`. Punto S2 di
  `docs/agents/SIMULAZIONE_MULTI_AGENTE.md` (il sistema multi-agente usa il simulatore, non
  cambia le mete del VPT).
- Codice: `simulation/experiment.py` (verdetto a coppie sugli stessi seed, t di Student,
  Bonferroni, niente verdetto senza intervallo), `simulation/experiment_runner.py`
  (alternativa del workspace contro l'AS-IS con il seed comune), `simulation/student_t.py`
  (la stessa t del pannello), tool `run_experiment` e `compare_scenario` per gli agenti.
  Le ripetizioni non fanno piu' parte della bozza controllata dal servizio: sono il budget
  dell'esperimento.
- Misura (motore vero, Prosimos 2.1 nel venv del runner, test
  `test_a_paired_experiment_finds_the_known_effect_and_not_a_null_one_on_the_engine`):
  approvazione collo di bottiglia (1 approvatore, 1100 s, un arrivo ogni 1200 s), 5
  ripetizioni per parte, seed 1000-1004. Un approvatore in piu': **migliora**, tempo medio di
  un caso 5107 s → 4458 s, differenza −650 s, IC 95% [−1122, −177] s. Costo dell'approvatore
  cambiato: **non distinguibile** (differenza 0). Meta raggiunta.
- Gate UX: non applicabile, nessuna schermata cambiata.
- Review: `code-review` (9 rilievi: 8 corretti, 1 risposto: la finestra delle ultime 400
  simulazioni resta, filtrare in SQL chiede una colonna per lo scenario), `simplify`,
  `security-review`.
- Skill: code-review, simplify, security-review.
- Prossimo passo: S3 (TO-BE Design Agent) o S4 (Critic).

## 2026-12-07 — E1 banco di prova degli agenti — fatto

- Branch: `claude/enterprise-agents-analysis-9e2508`. Punto E1 di
  `docs/agents/ANALISI_HARNESS_AGENTI.md` (agenti, non cambia le mete del VPT).
- Codice: `tests/evals/l3_trajectory/bench.py` (azienda di prova dal percorso vero delle
  fonti, turno da `stream_agent_events`, chiamate dal checkpoint, token dal registro dei
  consumi, istantanea dello stato per i compiti di sola lettura), 18 compiti in
  `trajectories.json`, test live `test_agent_bench.py`, punteggio provato offline in
  `test_agent_bench_scoring.py`.
- Misura (`gpt-5.6-luna`, tenant `t-bench-5ebecd6a`): 6/18 automatici, 11/18 riletti;
  cache 41%; 14,8 s per compito. Difetti: il Processo non legge il registro delle evidenze,
  Consulente e Progetto non delegano il contenuto, una delega con l'id sbagliato, cache 0%
  sul turno di chat. Il banco ha trovato il 400 di `reasoning_effort` con i tool: PR #219.
- Gate UX: non applicabile, nessuna schermata cambiata.
- Review: `code-review` (10 rilievi: tutti corretti; il formato ruff non è richiesto dalla
  CI e i file già su main non lo seguono), `simplify` (4 revisori: token piatti dal registro,
  esito dei tool letto come JSON, controllo dell'azienda senza riletture, versione del disegno
  invece dell'hash; rimandati perché toccano il prodotto: `status="error"` dei tool come
  `ToolException`, id dell'operazione del turno nello stream, giudice calibrato al posto delle
  regex sulle risposte, `operation` dei tool come `Literal`), `security-review` non serve
  (solo codice di test e documenti).
- Skill: code-review, simplify.
- Prossimo passo: H0.4b (cache sul turno di chat), misurato prima e dopo con il banco.

## 2026-12-07 — H0.4b cache sul turno di chat — fatto

- Branch: `claude/enterprise-agents-analysis-9e2508`. Punto H0.4b di
  `docs/agents/ANALISI_HARNESS_AGENTI.md` (agenti, non cambia le mete del VPT).
- Causa misurata rifacendo sull'API le richieste vere del banco: con `gpt-5.6-luna` la
  serie di messaggi di sistema in testa vale un blocco solo per la cache; una parola
  diversa (la postura, il perche' del classificatore) azzera la cache dell'intero scope.
- Codice: in testa solo regole, contratto e scope; skill, classificazione (senza perche' e
  confidenza), riassunto, postura e azione in attesa subito dopo la richiesta del turno
  (`build_context_messages`, `build_turn_context_prompt`); la scrittura in attesa
  dell'instradamento del Consulente dopo la richiesta; la regola nel client OpenAI.
- Misura (7 compiti, `t-bench-5ebecd6a`): cache 22% → 70% (fredda) → 90% (calda);
  risposte giuste 0,86 in ogni giro. Rapporto in `docs/agents/bench/2026-12-07-h04b-cache.md`.
- Gate UX: non applicabile.
- Review: `code-review` (6 rilievi: riassunto che dice cosa precede, anteprima con tetto,
  docstring; i messaggi di sistema in coda li gestisce gia' il client Claude; il resto
  risolto con il contesto subito dopo la richiesta), `simplify` (4 revisori; applicati
  contesto dopo la richiesta, sezioni, regola nel client, instradamento del Consulente;
  rimandati il prompt in tre parti tipizzate, gli allegati e il ciclo del canvas fuori dalla
  testa, e i campi del classificatore non piu' letti, che toccano la sua qualita'),
  `security-review` non serve (nessun confine di accesso toccato).
- Skill: code-review, simplify.
- Prossimo passo: E1.1, con il giro completo dei 18 compiti.

## 2026-12-07 — E1.1 difetti del banco — in corso (meta non raggiunta)

- Branch: `claude/enterprise-agents-analysis-9e2508`. Punto E1.1 di
  `docs/agents/ANALISI_HARNESS_AGENTI.md`. Meta: successo sul banco ≥ 80%.
- Codice: divergenze persistite (`kg_contradiction`) nello snapshot e nel prompt del Processo,
  piegate con il gate (`open_contradictions`); temi contesi da `provenance.contested_by_topic`;
  Consulente che delega il contenuto di un processo; `delegate` con l'id della chat; il prompt
  del Processo nomina `manage_process_evidence` invece di una funzione interna.
- Misura: 18 compiti 7/18 automatici, risposte giuste 14/18, cache 73%; poi 12 compiti del
  Processo: risposte giuste 11/12, automatici 3/12. Rapporto in
  `docs/agents/bench/2026-12-07-e11-difetti.md`.
- Gate UX: non applicabile.
- Review: `code-review` (6 importanti corretti: divergenze chiuse nel turno, tema via
  assertion, chiavi senza claim, rifiuto nel tool, tetto, registro illeggibile; rimandato il
  prerequisito `existing_process` del router del Consulente, preesistente), `simplify` (2
  revisori: una sola piega per gate e prompt, `scope_refusal` riusato, una piega per prompt,
  router compatto, tetto proprio; rimandati: id dello scope iniettati in tutti i tool, il gate
  che legge anche le divergenze persistite, `contested_topics` derivabile), `security-review`
  (nessun rilievo: query con lo stesso scope, delega che restringe, gate equivalente).
- Skill: code-review, simplify, security-review.
- Aperto per Sohayb: lettura del registro obbligatoria o no; id dello scope omettibili;
  controllo della risposta di `le_fonti_concordano`.

## 2026-12-10 — UI responsive e densità (simulazione, chat, tabelle) — fatto

- Branch: `claude/keen-allen-9g6z9s`. Richiesta di Sohayb: schermate poco capibili quando
  la finestra si allarga o si restringe, nella simulazione e nel resto del prodotto; tutto
  troppo compatto; chat comprese.
- Misura: giro di screenshot Playwright di 17 schermate a 1920/1366/1024/820/390 px, con
  rilevatore di testo tagliato e fuori schermo (spec di audit locale, non committata).
- Fatto: la tela analitica si riadatta al ridimensionamento finché il consulente non sposta
  la vista; su telefono il processo parte leggibile (55%); i pannelli Insight/Risultati/
  Heatmap/Confronto restano a lato fino a 900px (prima a 1024 se ne vedeva una striscia, a
  820 sparivano) e sotto vengono prima della tela; intestazione su una riga tra 800 e 1200;
  comandi su una riga che scorre su telefono; la cronologia chat non diventa più una modale
  sopra la conversazione restringendo la finestra; tabelle con ombra sul bordo quando ci sono
  colonne da scorrere e stato vuoto che resta nello schermo; scala tipografica alzata di un
  pixel nel gradino basso (minimo 11px, testo secondario 12-13px).
- Provato e tolto: mantenere il centro della vista nell'editor BPMN al ridimensionamento —
  rompe la regola esistente che la vista resti ferma quando si apre un pannello (13 e2e).
- Test: vitest 909/909, lint pulito, e2e chromium 277 passati; 7 rossi identici su `main`
  (app, process-conformance, satin-materials, un test del clock di simulazione intermittente).
- Gate UX: `docs/vpt/ux/ui-responsive/` (desktop 1440/1024, tablet 820, telefono 390), letti.
- Review: `code-review` (4 rilievi, tutti corretti: scorrimento delle finestre basse tra 900
  e 1199, layout sistemato che conta come vista del consulente, variabile della tabella
  scritta solo se cambia, documentazione VPT), `simplify` (regole a icona duplicate unificate).
- Skill: web-design-guidelines, ui-visual-validator, code-review, simplify.

## 2026-12-11 — H1.4 instradamento unico e ragionamento con i tool — fatto

- Branch: `claude/great-sagan-tf9mz7`, PR #229. Punto H1.4 di
  `docs/agents/ANALISI_HARNESS_AGENTI.md`. Meta: instradamenti per turno ≤ 1, errori di rotta
  ≤ 5%.
- Codice: API Responses quando il ragionamento e' acceso (`store=False`, ragionamento
  cifrato fra i passi); default `medium` (decisione di Sohayb); classificatore di contesto
  tolto, le skill le sceglie il router dello scope; router con un client loro, senza
  ragionamento e in streaming; registro delle skill in cache; banco con prima parola e
  chiamate per nodo del grafo.
- Misura (18 compiti, PR a `a16fc03`): `medium` 72% superati, 83% risposte giuste, prima
  parola 13,8 s, 1,00 instradamenti, cache 92%; Rapido 50%, 78%, 12,0 s, 1,00. Main: 67%/50%
  superati, 2,06/2,00 instradamenti. Errori di rotta 0/18.
- Trovato e corretto durante la misura: il client dei router senza streaming faceva partire
  ogni volta il ripiego JSON (due chiamate per instradamento).
- Gate UX: non applicabile (nessuna schermata cambiata; il selettore ha solo un default
  diverso).
- Review: `code-review` (router che ragionavano al livello del turno, 400 con un endpoint
  compatibile, blocchi di ragionamento nel riassunto: corretti), `simplify` (router
  obbligatorio, nodi di instradamento dal registro dei compiti, cache delle skill; rimandati
  nella PR: protocollo unico, skill nel checkpoint, playbook in parallelo, ragionamento dei
  turni passati), regole `.ast-grep-rules/` senza rilievi. `security-review` non serve.
- Skill: code-review, simplify.
- Unito su main (#229, `02bb40d`). Aperto per Sohayb: i controlli di risposta di tre compiti del banco.
- Prossimo: E3 (banco sul lavoro vero) o P2 (latenza della delega).

## 2026-12-13 — P2 latenza della delega, prima parte — unita, punto aperto

- Branch: `claude/p2-delega-diretta`. Punto P2 di `docs/agents/ANALISI_HARNESS_AGENTI.md`.
  Meta: sul banco i compiti con delega dimezzano secondi e token in ingresso senza perdere
  compiti superati. Router incluso in P2 (decisione di Sohayb).
- Diagnosi: lo specialista costava poco (5-15k token); costava chi delegava, che rileggeva il
  suo contesto (fino a 48k) per riscrivere il rapporto, piu' il router che scriveva ~500 token
  di prosa che nessuno leggeva, piu' il Consulente che leggeva il workspace solo per trovare
  gli id.
- Codice: `delegate(answer_directly=true)` fa rispondere lo specialista direttamente al
  consulente, in streaming, e il giro di chi delega finisce li'; mappa di progetti e processi
  con i loro id nel contesto del Consulente (tetto 60 righe, nomi fra virgolette); schema del
  router con i soli campi letti (motivo in una frase e capability); specialista che legge in
  un giro.
- Misura (banco medium, un giro per lato): compiti con delega confrontabili 124,7→84,0 s
  (-33%), 461k→275k token (-40%); superati 13/18→16/18, nessuno perso. Router: Processo
  5,0→2,6 s, Consulente 3,2→1,9 s. Meta non ancora raggiunta.
- Fermato da: limite di spesa del progetto OpenAI raggiunto durante la misura ripetuta.
- Gate UX: non applicabile (nessuna schermata cambiata).
- Review: `code-review` (mappa del workspace senza tetto unico e nomi non quotati: corretti;
  fallback degli obiettivi: restano, li usano le decisioni costruite dal runtime), `simplify`
  (grafi dello specialista da un costruttore solo, un'invocazione e un Command per i due
  percorsi, spesa delegata in `agent_budget`, contratto di modalita' non duplicato; rimandati:
  grafo di risposta costruito pigro, mappa fuori dal blocco in cache, fine del giro con un
  segnale esplicito invece della forma del messaggio, verifiche di chi delega sul percorso
  diretto), regole `.ast-grep-rules/` della CI senza rilievi. `security-review` non serve.
- Skill: code-review, simplify.
- Prossimo: misura ripetuta (3 giri, 6 compiti, main e branch) quando la spesa e' rialzata;
  se la meta resta lontana, domande in sola lettura dal router dritte allo specialista.

## 2026-12-15 — P2 latenza della delega, seconda parte — unita, punto aperto

- Branch: `claude/festive-bell-8ni1xo` (= `claude/p2-delega-ripresa`). Unita solo la parte
  misurata: `search_process_sources` per lo specialista del processo (testo integrale delle
  fonti, paragrafi con la loro domanda, ordinati per radici in comune) e risposta diretta in
  150 parole per una domanda puntuale.
- Misura (banco ripetuto, 3 giri, 6 compiti, medium, giudice spento, stesso giorno): base
  e391240 203,4 s/598k, 17/18; main 7407227 133,5 s/395k, 14/18; branch 116,4 s/450k, 16/18.
  Branch contro base -43% secondi, -25% token. Meta non presa; senza `confronto_tra_processi`
  -60%/-47%. Rapporto: `docs/agents/bench/2026-12-15-p2-ripetuto.md`.
- Non unito: deleghe del confronto in parallelo e rapporto corto (non misurato, limite di spesa
  OpenAI esaurito); resta come lavoro aperto da riapplicare sul branch ripartito da main.
- Gate UX: non applicabile (nessuna schermata cambiata).
- Review: `code-review` (trascrizioni senza righe vuote diventavano un passaggio solo
  troncato; titoli consecutivi sovrascritti e risposta in grassetto presa per titolo:
  corretti con finestre di righe e titoli accumulati), `simplify` (radici da
  `content_stems` della provenienza invece di una copia; confine delle fonti pubblico come
  `authoritative_process_sources`; punteggio del nome una volta per fonte; rimandati: ricerca
  lessicale nel gateway senza grafo, `get_process_semantic_context` a sezioni, cache del testo
  delle fonti per turno, togliere il numero 150 quando la lettura funziona), `security-review`
  (nessun rilievo: `process_id` legato allo scope da `scope_refusal`, `get_process` e
  `list_project_sources` filtrati per tenant), regole `.ast-grep-rules/` senza rilievi.
  Suite: 4094 passati, 44 saltati, 1 xfailed; ruff e mypy puliti.
- Skill: code-review, simplify, security-review.
- Prossimo: misurare il fix del confronto (un profilo, poi solo il branch 3 giri contro i
  numeri di e391240 del 15), stimando la spesa e chiedendo a Sohayb prima di lanciare.

## 2026-12-17 — P2 latenza della delega, fix del confronto — unito, punto aperto

- Branch: `claude/festive-bell-8ni1xo`. Deleghe di un confronto nello stesso passo (una per
  processo, id dalla mappa senza `get_workspace_overview`), rapporto corto quando chi delega
  compone la risposta (al massimo 120 parole, sei fatti), lettura in un giro.
- Misura (banco sul solo branch, 3 giri, 6 compiti, medium, giudice spento; azienda di prova
  nuova `t-bench-d4bc634c`): 93,6 s e 394k token per giro, 18/18. Contro la base e391240 del
  15: -54% secondi (meta presa), -34% token (meta non presa), nessun compito perso. Rapporto:
  `docs/agents/bench/2026-12-17-p2-confronto.md`.
- Gate UX: non applicabile (nessuna schermata cambiata).
- Review: `code-review` (deleghe dello stesso passo partivano dallo stesso residuo di budget e
  ognuna poteva spenderlo tutto: 16 passi su 8 nel test; corretto con `shared_start`, una
  parte del resto a testa), `simplify` (test del parallelo con una barriera invece dei secondi,
  id del modello finto da un contatore; rimandato: una "quota" di budget nel nodo dei tool per
  ogni tool parallelo che lancia un sottografo, quando ce ne sara' un secondo),
  regole `.ast-grep-rules/` senza rilievi. `security-review` non serve (nessun cambio di
  accesso ai dati).
- Skill: code-review, simplify.
- Prossimo: token del confronto (159k contro 137k della base): due `plan_update` di fila
  dopo le deleghe, ogni chiamata rilegge il contesto del Consulente.

## 2026-12-17 — P2 latenza della delega, confronto senza piano — unito, punto aperto

- Branch: `claude/festive-bell-8ni1xo`. Le deleghe chieste insieme contano come un'azione: un
  confronto che delega in un passo e risponde non scrive piu' un piano (`how_to_act.md`,
  `delegation_policy.md` punto 5). Con scritture, altre letture o una nuova delega dopo un
  rapporto `blocked` il piano resta.
- Misura (banco sul branch, 3 giri, 6 compiti, medium, giudice spento, `t-bench-d4bc634c`):
  87,6 s e 353k per giro, 18/18. Contro la base e391240: -57% secondi, -41% token (meta dei
  token non presa: serve 299k). Confronto 31 s/112k, sotto la base. Rapporto:
  `docs/agents/bench/2026-12-17-p2-confronto.md`. Profilo dopo la review (regola ristretta):
  confronto senza piano, 10 chiamate, 127k.
- Gate UX: non applicabile.
- Review: `code-review` (esenzione troppo larga: valeva anche con una scrittura o una nuova
  delega dopo `blocked`; ristretta), `simplify` fatto a mano perche' gli agenti si sono
  fermati sul limite d'uso (nessuna modifica; rimandato: piano chiuso dal runtime invece che
  dal prompt). `security-review` non serve.
- Skill: code-review, simplify.
- Prossimo: token di `alternativa` e `fiducia` (75-76k ciascuno, deleghe a experiment e twin).

## 2026-12-24 — OC-M0 log a oggetti: audit e misure di partenza — fatto

- Branch: `claude/blissful-ptolemy-pnwde4`. Nessuna modifica ai motori né alle schermate.
- Fatto: ADR-003, `CORE-OC-ROADMAP`, `-ARCHITECTURE`, `-MIGRATION`, `-BENCHMARK`, `-TEST-MATRIX`; `scripts/case_baseline.py` (risposte dei dieci
  motori congelate e riconfrontate, in CI sul log del repository); `scripts/ocel_reference.py` (conteggi dei log a oggetti e perdita con un caso
  solo, che chiude `VPT-07`); BPI 2027 Camunda Modeler nel catalogo, Kubernetes dichiarato holdout.
- Misure: `CORE-OC-BENCHMARK.md`. Suite prima di iniziare (eventlog, conformità, BPMN, Knowledge Graph, evidenze, simulazione, server): 3.795
  passati, 35 saltati.
- Branch degli altri controllati: #305, #306 e #307 sono lavori aperti con prove rosse, bozze o conflitti. Non uniti. La #302 è entrata durante il lavoro:
  la baseline è ricongelata dopo, e cambiano solo disegno e gruppi.
- Gate UX: non applicabile, nessuna schermata cambiata.
- Review: `code-review` (nei conteggi SQLite i legami da eventi non dichiarati sparivano; ruoli e cardinalità fermi ai primi 40: corretti),
  `simplify` a mano, senza modifiche. `security-review` non serve: nessun cambio di accesso ai dati.
- Skill: code-review, simplify.
- Prossimo: OC-M1, dal primo passo di `CORE-OC-MIGRATION.md`.

## 2026-12-24 — OC-M1 modello canonico a oggetti — fatto

- Branch: `claude/blissful-ptolemy-pnwde4`. CSV e XES passano da un log a oggetti (`eventlog/objects.py`); i motori leggono la vista per caso.
  Il consulente indica quali altre colonne sono oggetti e ne legge quantità, eventi collegati e casi che riuniscono percorsi distinti.
- Criteri: 1) baseline identica sui tre log; 2) proiezioni contate a mano e 25 log casuali uguali a `ocel_reference.py`; 3) legami verso oggetti che non
  ci sono contati in `Integrity`; 4) migrazione `0061` avanti e indietro, con RLS; 5) BPI 2019 +6%, memoria uguale (`CORE-OC-BENCHMARK.md` § 5).
- Prove di chiusura:
  1. unità: `test_objects.py`, 43 casi;
  2. integrazione con Postgres: 1.237 prove su event log, isolamento e server;
  3. sicurezza: rotte senza accesso, id di un'altra azienda, colonne ostili; la tabella nuova rifiuta letture e scritture di un'altra azienda anche
     senza filtro nella query; il ruolo dell'app non la può eliminare;
  4. end-to-end: `e2e-fullstack/event-log.spec.ts`, dal browser a Postgres;
  5. frontend e backend: la stessa prova usa le rotte vere; campi ed errori 409 e 422 controllati dai due lati;
  6. persistenza: oggetti uguali dopo aver ricaricato la pagina e letti da un processo nuovo;
  7. più consulenti: sei salvataggi insieme sullo stesso log, ne passa uno e gli altri lo sanno; più aziende insieme (`test_eventlog_load.py`).
- Trovato e corretto: due consulenti che salvavano le colonne dello stesso log si cancellavano il lavoro in silenzio; un'intestazione molto lunga o un
  carattere nullo nel nome di un oggetto fermava il salvataggio; la lettura era più lenta del limite.
- CI rossa anche su `main`: nella riproduzione della simulazione l'orologio perdeva l'ultimo spostamento del cursore se arrivava entro 100 ms dal
  precedente. Corretto in `useReplay.ts`, con una prova che prima falliva.
- Rimandato a OC-M3: la tabella dei legami confermati (ADR-003, «Che cosa ha precisato OC-M1»).
- Gate UX: `ux/OC-M1/`, desktop e mobile, aperte e lette.
- Branch degli altri: #305, #306 e #307 sono entrate in `main` durante il lavoro, unite qui; la migrazione viene dopo la loro `0060`.
- Review: `code-review` (nome di oggetto oltre 64 caratteri: corretto), `simplify` a mano senza modifiche. `security-review` a mano: il comando non parte
  senza `origin/HEAD`; controllati permessi, RLS, contenuto ostile e limiti, nessun rilievo.
- Skill: react-ui-patterns, ui-visual-validator, accessibility-compliance-accessibility-audit, code-review.
- Prossimo: OC-M2, importazione OCEL 2.0.

## 2026-12-26 — BENCH-PDC nel prodotto: un modello di riferimento e il disegno come vista — fatto

- Branch: `claude/amazing-cerf-r1fvwc`. Prima (#320, #324): attività fino a 100 per i processi regolari (H11), ricerca senza i casi che sembrano errori
  (H12), 1.470 log del PDC misurati interi.
- Fatto: `eventlog/views.py`, `eventlog/reference.py`; tolti `discover_balanced`, `touch_ups` e i loro parametri. L'aderenza giudica con il modello e parla con i
  riquadri del disegno. A schermo gli scostamenti sono distinti dalle violazioni delle regole.
- Trovato dalla validazione e corretto: un tipo di oggetto con una sola attività ripetuta faceva sembrare irregolare il 20% dei pagamenti; la vista univa sempre i
  riquadri uguali anche quando distinguerli dice di più; quattro casi lunghissimi su 981 costavano 7 minuti; riaprire l'aderenza rifaceva il confronto (6 s);
  `lifecycle_reference.py` dava per invisibile il secondo riquadro con lo stesso nome.
- Misure: in cima a `HANDOFF.md`; `bench-oc/*.result.json` (cambiano solo disegno e gruppi, gli altri otto motori sono identici).
- Peggiora: fitness e precision a oggetti della rete intera (ocpa), Procure-to-Pay 0,954 → 0,929; su Order Management ocpa rinuncia per troppi stati.
  Nei cicli di vita di Camunda «external_issue» 0,984 → 0,961 e «issue_type» (4 oggetti) 0,903 → 0,683; «pull_request» non si misura più nel tempo dato.
- Gate UX: `ux/modello-unico/`, desktop e telefono, aperte e lette. Corretta l'etichetta «Attività nel modello», che contava quelle del disegno.
- Review: `code-review` e `simplify` a mano sul diff, `.ast-grep-rules` senza rilievi. `security-review`: l'unica lettura nuova del database filtra per azienda.
- Skill: ui-ux-designer, ui-visual-validator, react-ui-patterns, frontend-dev-guidelines, code-review, simplify.
- Prossimo: la prova di Sohayb dall'inizio alla fine; poi decide lui come proseguire.
