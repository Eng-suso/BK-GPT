# Intervista - Anna Moretti, Addetta tesoreria

**Consulente:** Partiamo dall’inizio: cosa succede prima che la Tesoreria intervenga?

**Anna Moretti:** A monte c’è il fabbisogno, gestito dalle funzioni richiedenti e dagli acquisti. Quando arriva la merce o viene erogato il servizio, il magazzino o il referente interno conferma la ricezione. Poi la fattura del fornitore arriva tramite SDI, viene acquisita nel gestionale e la ragioneria fa i controlli: fattura, ordine d’acquisto e documento di trasporto, quando c’è. Se è tutto coerente, la ragioneria registra la fattura e assegna la scadenza di pagamento secondo le condizioni concordate con il fornitore.

**Consulente:** Quindi la Tesoreria riceve fatture già registrate?

**Anna Moretti:** Sì, normalmente sì. Noi non decidiamo se una fattura è corretta dal punto di vista contabile o dell’acquisto. Riceviamo le partite aperte che la ragioneria ha reso pagabili. Nel gestionale abbiamo una situazione scadenziario fornitori, da cui estraiamo le fatture in scadenza.

**Consulente:** Ci descrive la preparazione della distinta di pagamento?

**Anna Moretti:** La preparo io, di solito due volte alla settimana, il martedì e il giovedì mattina. Entro nel gestionale contabile, apro lo scadenziario fornitori e filtro le scadenze dei successivi sette-dieci giorni. Guardo anche la disponibilità sui conti correnti, usando l’home banking e il prospetto di liquidità che teniamo in Excel.

Prima seleziono le fatture con scadenza certa: stipendi esclusi, perché quelli seguono un flusso separato, e poi contributi, imposte, fornitori strategici e altri fornitori. Per ogni partita controllo l’anagrafica bancaria del fornitore, soprattutto IBAN e intestatario. Se vedo una modifica recente dell’IBAN, non procedo in automatico: chiedo conferma agli acquisti o alla ragioneria e, se necessario, facciamo una verifica telefonica al fornitore usando un recapito già noto, non quello indicato nella mail di variazione.

**Consulente:** Chi decide quali fatture entrano effettivamente nella distinta?

**Anna Moretti:** Io faccio una proposta, ma la decisione finale dipende dalla liquidità e dalle priorità. Se il saldo disponibile è sufficiente, includiamo tutte le scadenze. Se invece non basta, preparo un elenco con importo, data di scadenza, eventuali solleciti e criticità. Lo condivido con il responsabile amministrazione e finanza, che decide se pagare, rinviare o fare un pagamento parziale, quando il fornitore lo accetta.

Per esempio, per i fornitori di materie prime cerchiamo di non ritardare mai, perché potrebbero bloccare le consegne. Per spese meno critiche può essere autorizzato uno slittamento di qualche giorno. L’esito della decisione lo annoto nel file di tesoreria e, se c’è un rinvio, la ragioneria viene avvisata perché possa rispondere a eventuali solleciti.

**Consulente:** Operativamente come genera la distinta?

**Anna Moretti:** Nel gestionale seleziono le partite approvate e genero una proposta di pagamento. Il sistema crea il file XML nel formato SEPA Credit Transfer, con beneficiario, IBAN, importo, causale e data di esecuzione. Prima dell’esportazione controllo il totale della distinta rispetto al budget di cassa e verifico che non ci siano fatture duplicate o note di credito non compensate.

A volte il gestionale segnala dati mancanti, per esempio un IBAN vuoto oppure una modalità di pagamento non configurata. In quel caso la fattura resta fuori dalla distinta e mando una mail alla ragioneria, che verifica l’anagrafica. Se la fattura è urgente, posso predisporre un bonifico manuale, ma serve l’autorizzazione del responsabile finanziario e poi bisogna fare attenzione a non ripagarla nella distinta successiva.

**Consulente:** Dopo la preparazione, come avviene l’invio alla banca?

**Anna Moretti:** Accedo al portale di home banking aziendale con le mie credenziali e il token. Carico il file XML nella sezione disposizioni di pagamento. Il portale fa un controllo formale: struttura del file, IBAN, campi obbligatori, importi. Se il controllo è positivo, la distinta risulta “inserita” ma non ancora eseguita.

Io non ho il potere di autorizzazione finale. Stampiamo o salviamo in PDF il riepilogo della distinta e lo invio al responsabile amministrazione e finanza. Lui entra nel portale con la sua utenza e autorizza secondo i limiti di firma. Per importi elevati o se superiamo una certa soglia giornaliera, serve anche la seconda autorizzazione dell’amministratore delegato.

**Consulente:** Cosa succede se l’autorizzazione non arriva in tempo?

**Anna Moretti:** Se la distinta non viene autorizzata entro l’orario di cut-off della banca, di solito le disposizioni slittano al giorno lavorativo successivo. Io mando un promemoria al responsabile. Per pagamenti urgenti, come un fornitore che minaccia il blocco delle consegne, possiamo annullare la distinta e fare un bonifico urgente, ma ha costi maggiori e richiede un’approvazione esplicita.

**Consulente:** Come fate la riconciliazione dei pagamenti?

**Anna Moretti:** Il giorno dopo, o comunque quando la banca rende disponibile l’estratto conto, scarico dal portale i movimenti in formato Excel o CSV. Li confronto con la distinta inviata e con lo stato delle disposizioni sul portale: eseguita, prenotata, rifiutata o stornata.

Nel gestionale importiamo poi l’estratto conto. Il sistema propone gli abbinamenti tra movimento bancario e partita fornitore usando importo, data e riferimento del pagamento. Io verifico gli abbinamenti, soprattutto quelli non automatici. Se tutto torna, la ragioneria registra o conferma la chiusura delle partite aperte. Per le differenze, come commissioni bancarie o pagamenti parziali, apro una segnalazione alla ragioneria.

**Consulente:** E i pagamenti respinti?

**Anna Moretti:** Li vediamo sia nel portale sia nell’estratto conto. Le cause più frequenti sono IBAN non valido, conto chiuso, coordinate non coerenti oppure controlli della banca sul beneficiario. Quando un pagamento è respinto, lo segno nel file di monitoraggio e avviso subito ragioneria e acquisti. La ragioneria riapre la partita, se era già stata chiusa contabilmente, mentre acquisti o il referente del fornitore richiedono coordinate corrette.

Ricevuta la conferma, aggiorniamo l’anagrafica con evidenza della verifica fatta, rigeneriamo il pagamento e lo inseriamo nella distinta successiva oppure facciamo un bonifico urgente se necessario. Non riutilizziamo semplicemente lo stesso file: preferiamo rigenerare la disposizione per evitare duplicazioni.

**Consulente:** C’è qualche punto del processo su cui avete un dubbio?

**Anna Moretti:** Sì. Non è sempre chiarissimo chi debba certificare formalmente una variazione di IBAN ricevuta da un fornitore. Oggi Tesoreria fa il controllo pratico, ma non abbiamo una procedura scritta che definisca se la responsabilità finale sia degli acquisti, della ragioneria o nostra. Sarebbe utile formalizzarlo, soprattutto per ridurre il rischio frodi.

**Consulente:** Dopo il pagamento e la riconciliazione, cosa succede?

**Anna Moretti:** La ragioneria conserva la documentazione contabile e gestisce eventuali solleciti o note di credito. Noi in Tesoreria aggiorniamo il prospetto di cassa e usiamo i pagamenti effettuati per pianificare le disponibilità dei giorni successivi.