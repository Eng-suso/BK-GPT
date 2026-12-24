# Intervista - Enrico Basile, Responsabile sistemi informativi

**Consulente:** Partiamo dall’inizio: come nasce oggi un fabbisogno di acquisto in Meccanica Aurora?

**Enrico Basile:** Normalmente nasce in produzione, manutenzione o nei servizi generali. Il richiedente compila una richiesta di acquisto in SAP, indicando materiale o servizio, quantità, data desiderata, centro di costo e, se disponibile, il fornitore suggerito. Per i materiali codificati seleziona l’anagrafica già esistente; per acquisti non ricorrenti, soprattutto servizi, inserisce una descrizione libera. Prima di SAP, in alcuni casi, c’è ancora uno scambio via e-mail o telefono con il gruppo acquisti per chiarire specifiche e disponibilità, ma formalmente il processo parte dalla richiesta registrata.

**Consulente:** Cosa accade quando la richiesta viene salvata?

**Enrico Basile:** SAP esegue subito il controllo budget. Verifica la disponibilità sul centro di costo e sull’elemento di budget associato alla richiesta. Se c’è capienza, la richiesta può proseguire nel workflow; se il budget non è disponibile, SAP la blocca con un messaggio e il richiedente deve correggere l’imputazione oppure chiedere una variazione di budget al responsabile di funzione e al controllo di gestione.

**Consulente:** Il controllo budget è completamente automatico?

**Enrico Basile:** Sì, il controllo è automatico e non richiede un intervento del gruppo acquisti. Però l’esito negativo genera spesso attività manuali: il richiedente contatta il proprio responsabile, oppure il controller verifica se esistono fondi su un altro capitolo. Una volta aggiornato il budget, la richiesta viene rieseguita o modificata. Non sempre è chiaro, però, chi debba sollecitare la chiusura di queste richieste bloccate: alcune rimangono aperte in SAP più del necessario.

**Consulente:** Superato il budget, come si arriva all’ordine?

**Enrico Basile:** La richiesta entra nel perimetro del gruppo acquisti. Il buyer verifica se esiste un contratto quadro, una source list o un fornitore già qualificato. Per le categorie standard SAP propone il fornitore e le condizioni contrattuali; per acquisti fuori catalogo il buyer richiede offerte, di solito via e-mail, e allega i preventivi alla richiesta o all’ordine. La scelta dipende da valore, urgenza e regole di qualifica del fornitore.

**Consulente:** L’approvazione dell’ordine come funziona?

**Enrico Basile:** Una volta creato l’ordine di acquisto, SAP avvia automaticamente il workflow di approvazione. Il percorso dipende da importo, società, gruppo merceologico e centro di costo. Per esempio, sotto una certa soglia approva il responsabile del centro di costo; sopra soglia intervengono anche direzione di funzione e, per investimenti o importi elevati, finanza o direzione generale. Gli approvatori ricevono una notifica SAP e, in molti casi, un’e-mail con il link al documento.

**Consulente:** Quali sono gli esiti possibili?

**Enrico Basile:** Possono approvare, respingere o rinviare con commento. Se approvano tutti i livelli previsti, l’ordine viene rilasciato. Se qualcuno respinge, SAP lo riporta al buyer, che modifica quantità, prezzo, imputazione o fornitore e lo rimette in workflow. Se l’approvatore non agisce entro i tempi previsti, parte un sollecito automatico; dopo un ulteriore intervallo dovrebbe esserci un’escalation. Dico “dovrebbe” perché stiamo verificando se l’escalation sia configurata in modo uniforme per tutte le società del gruppo.

**Consulente:** Dopo il rilascio, SAP invia l’ordine al fornitore?

**Enrico Basile:** Per i fornitori integrati, sì. SAP invia automaticamente l’ordine via EDI, con numero d’ordine, righe, quantità, prezzi, indirizzo di consegna e date richieste. Il sistema registra l’invio e, quando disponibile, riceve anche la conferma d’ordine elettronica. Se la conferma riporta date o quantità diverse, il buyer deve valutare l’eccezione e aggiornare l’ordine oppure contattare il richiedente. Per i fornitori non EDI, il buyer o un addetto del gruppo acquisti invia il PDF dell’ordine via e-mail. È un passaggio più manuale e non sempre abbiamo evidenza strutturata della ricezione da parte del fornitore.

**Consulente:** Cosa succede alla consegna?

**Enrico Basile:** Il magazzino registra in SAP l’entrata merci per i materiali. Per i servizi, il richiedente o il referente tecnico registra l’accettazione della prestazione, spesso tramite un foglio di servizio. Questo passaggio è fondamentale: senza entrata merci o accettazione, la fattura può andare in eccezione. Subito dopo, il fornitore invia la fattura elettronica, che viene acquisita e registrata da accounts payable.

**Consulente:** In che modo avviene il controllo della fattura?

**Enrico Basile:** SAP effettua l’abbinamento automatico della fattura con ordine e ricevimento: il classico three-way match. Confronta fornitore, numero d’ordine, quantità, prezzi, imposte e tolleranze configurate. Se i dati coincidono entro le tolleranze, la fattura viene contabilizzata automaticamente o proposta per contabilizzazione senza verifica manuale estesa.

**Consulente:** E se non coincidono?

**Enrico Basile:** SAP blocca la fattura per pagamento e genera un’eccezione. Accounts payable analizza il motivo: prezzo diverso, quantità fatturata superiore al ricevuto, ordine mancante, doppia fattura o errore di imputazione. Se è un problema di ricevimento, coinvolge magazzino o richiedente; se è un prezzo diverso, coinvolge il gruppo acquisti; se è un errore del fornitore, chiede nota di credito o fattura corretta. Solo quando l’eccezione viene risolta, accounts payable rilascia il blocco.

**Consulente:** Dopo la contabilizzazione, come avviene il pagamento?

**Enrico Basile:** SAP seleziona le fatture scadute secondo termini di pagamento, priorità e blocchi residui. Accounts payable prepara la proposta di pagamento; tesoreria la verifica e autorizza il file bancario. Dopo l’esecuzione, SAP registra il pagamento e chiude la partita fornitore. Eventuali scarti bancari o coordinate errate rientrano a accounts payable per correzione e nuovo invio.