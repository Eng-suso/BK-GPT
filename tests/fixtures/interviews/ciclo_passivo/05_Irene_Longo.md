# Intervista - Irene Longo, Addetta contabilita' fornitori

**Consulente:** Irene, puo' descrivermi cosa avviene subito prima che una fattura arrivi in Contabilita' fornitori?

**Irene Longo:** Il processo parte dal fabbisogno. Di solito il responsabile di reparto inserisce una richiesta di acquisto nel gestionale ERP, indicando articolo, quantita', centro di costo e data richiesta. La richiesta viene approvata dal responsabile di funzione, in base alle deleghe. Poi passa all'Ufficio Acquisti, che chiede eventualmente offerte ai fornitori, sceglie il fornitore e trasforma la richiesta in ordine di acquisto.

**Consulente:** L'ordine arriva anche a voi?

**Irene Longo:** Non come attivita' operativa. Noi vediamo l'ordine nel gestionale, ma non lo controlliamo quando viene emesso. L'Ufficio Acquisti lo invia al fornitore via e-mail, oppure tramite portale per alcuni fornitori principali. L'ordine ha un numero progressivo ed e' importante perche' dovrebbe essere riportato in fattura.

**Consulente:** E la merce?

**Irene Longo:** Quando arriva, il magazzino controlla fisicamente colli, quantita' e, per quanto possibile, la conformita' rispetto al documento di trasporto. Registra l'entrata merce nel gestionale, collegandola all'ordine. Se ci sono problemi evidenti, ad esempio merce danneggiata o quantita' inferiore, il magazzino inserisce una nota e informa l'Ufficio Acquisti. Per i servizi non c'e' entrata merce di magazzino: il responsabile che ha richiesto il servizio deve fare una conferma di avvenuta prestazione, normalmente tramite e-mail o approvazione nel sistema.

**Consulente:** Arriviamo alla fattura elettronica. Come la ricevete?

**Irene Longo:** Le fatture elettroniche arrivano tramite lo SDI sul canale accreditato della societa'. Il nostro provider le deposita automaticamente nel portale di conservazione e manda un flusso al gestionale. Ogni mattina io e una collega controlliamo la coda delle fatture ricevute. Verifichiamo prima di tutto che il file sia leggibile, che la partita IVA del fornitore sia corretta e che non sia una fattura duplicata.

**Consulente:** Come individuate un duplicato?

**Irene Longo:** Il gestionale segnala combinazioni uguali di fornitore, numero fattura e data. Pero' il controllo non e' sempre definitivo: alcuni fornitori usano numerazioni con barre o zeri iniziali, e il sistema puo' non riconoscerle. In quel caso cerchiamo manualmente nello storico e controlliamo anche l'importo e il riferimento ordine.

**Consulente:** Qual e' il controllo principale prima della registrazione?

**Irene Longo:** Facciamo il controllo a tre vie: ordine, entrata merce e fattura. Apriamo la fattura nel visualizzatore e dal gestionale richiamiamo l'ordine di acquisto. Confrontiamo fornitore, articoli o descrizione, quantita', prezzi unitari, sconti, aliquota IVA, spese accessorie e condizioni di pagamento.

Poi verifichiamo che ci sia l'entrata merce registrata dal magazzino. Se la fattura e' per dieci pezzi, l'ordine e' per dieci e l'entrata merce conferma dieci, il sistema propone automaticamente l'abbinamento. Noi controlliamo che i valori coincidano e procediamo.

**Consulente:** Cosa succede se c'e' una differenza?

**Irene Longo:** La fattura viene bloccata. Il sistema ha tolleranze configurate: per piccole differenze di arrotondamento o pochi euro di scostamento prezzo puo' consentire la registrazione, ma con segnalazione. Sopra soglia, oppure se manca l'entrata merce, il documento resta nello stato “bloccato per verifica”.

Se manca la merce registrata, contattiamo il magazzino. A volte la merce e' arrivata ma l'entrata non e' stata caricata; altre volte il fornitore ha fatturato in anticipo. Se invece il prezzo e' diverso dall'ordine, scriviamo all'Ufficio Acquisti, che verifica se c'e' stata una revisione concordata, un errore dell'ordine oppure un errore del fornitore.

**Consulente:** E se la fattura non riporta il numero d'ordine?

**Irene Longo:** Proviamo a identificarla con ragione sociale, articoli, DDT, nominativo del richiedente o centro di costo. Se non riusciamo, la mettiamo in una cartella di eccezioni e chiediamo supporto all'Ufficio Acquisti. Per le fatture di utenze, consulenze ricorrenti, canoni e note spese, spesso non esiste un ordine standard: in questi casi chiediamo l'approvazione del responsabile di costo via workflow o e-mail, che alleghiamo alla pratica.

**Consulente:** Una volta superati i controlli, come avviene la registrazione?

**Irene Longo:** Registriamo la fattura nel gestionale: data documento, data ricezione SDI, numero fattura, fornitore, imponibile, IVA, conto contabile, centro di costo e scadenza. Per le fatture legate a ordine, gran parte dei dati viene proposta automaticamente. Controlliamo comunque il conto IVA e le condizioni di pagamento, perche' possono incidere sulla scadenza.

Dopo il salvataggio, il sistema genera la registrazione contabile: debito verso fornitore, costo o conto transitorio merci da ricevere, e IVA a credito. La fattura passa da “da registrare” a “registrata e contabilizzata”. Il file XML e il PDF di cortesia, se presente, restano collegati alla scrittura.

**Consulente:** Chi puo' sbloccare una fattura bloccata?

**Irene Longo:** Noi possiamo togliere il blocco tecnico solo quando abbiamo una conferma documentata. Per esempio, il magazzino registra l'entrata mancante oppure l'Ufficio Acquisti conferma per iscritto il nuovo prezzo. Non possiamo autorizzare noi una variazione commerciale. Per importi rilevanti serve anche l'approvazione del responsabile acquisti o del direttore di funzione, secondo le deleghe.

**Consulente:** Cosa avviene subito dopo la registrazione?

**Irene Longo:** Le fatture registrate confluiscono nello scadenziario fornitori. A cadenza settimanale la tesoreria estrae una proposta di pagamento, considerando scadenze, priorita' e liquidita' disponibile. La proposta viene controllata dall'amministrazione e autorizzata dai firmatari bancari. Dopo l'esecuzione del bonifico, la tesoreria importa gli esiti banca e noi facciamo l'abbinamento con le partite aperte.

**Consulente:** Ci sono dubbi o criticita' aperte nel processo?

**Irene Longo:** Sì. Non mi e' del tutto chiaro chi debba chiudere formalmente le eccezioni sulle fatture di servizi senza ordine. Oggi sollecitiamo il responsabile del costo, ma non c'e' sempre una scadenza automatica nel workflow. Quindi alcune fatture restano bloccate troppo a lungo, e il rischio e' di pagare in ritardo anche quando il servizio e' stato effettivamente svolto.