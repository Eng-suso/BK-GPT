# Primo onboarding del pilota: che cosa manca e come lo chiudiamo

Dalla prova del 2026-12-25: struttura del cliente (fase 1), interviste e documenti (fase 2).

| Punto | Prima | Meta | Stato |
|---|---|---|---|
| ONB-1 Contenuto del passaggio fra due processi | il collegamento dice solo «da» e «a» | che cosa passa, mezzo, attesa, quota incompleta, modificabili sul collegamento | fatto |
| ONB-2 Struttura dalla chat | l'agente crea i processi, non aree, macroprocessi e collegamenti | l'agente propone tutta la struttura e il consulente conferma | fatto |
| ONB-3 «Nuovo processo» | cambia posto dopo il primo processo | stesso posto in Panoramica e in Processi | fatto |
| ONB-4 Colori delle celle | persi | conservati e mostrati accanto al testo | fatto |
| ONB-5 File lunghi | l'AI legge le prime porzioni, 60 affermazioni al massimo | legge tutto il file a tratti; se resta fuori qualcosa lo dice | fatto |
| ONB-6 Divergenze fra processi diversi | confrontate solo nello stesso processo | confrontate in tutto il progetto | fatto |
| ONB-7 Decisione su una divergenza | si vede, non si chiude | si decide dalla scheda della fonte, e si può cambiare | fatto |
| ONB-8 Riordina Excel | testo grezzo | tabella ordinata, ogni riga rimanda alle celle, dubbi segnalati, correzioni, download | fatto |

## Definizione di fatto

Per ogni punto: test unitari, di integrazione (database vero), di sicurezza (isolamento fra aziende, autenticazione, input ostile),
di contratto fra frontend e backend, end-to-end; input validato da tutte e due le parti; schermate desktop e mobile lette; CI verde.

## Provato con il modello vero (2026-12-26, file inventati)

| Prova | Esito |
|---|---|
| Diario piccolo, 17 celle su 3 fogli (`tests/evidence/diary.py`) | 8 righe, date e ore giuste, colore conservato, 3 titoli elencati fra le celle non riportate |
| Diario di un anno, 3.810 celle, prima di precisare le istruzioni | 1.270 righe su 1.270, nessuna cella fuori, 143 secondi |
| Stesso diario a 60 righe, istruzioni finali, 5 volte | ordine, nota e numero ognuno nella sua colonna, 5 volte su 5 |

Restano da provare con i file veri del pilota, resi anonimi: un diario Excel, e la lettura di Word e PDF, che qui non ha il suo servizio.
Un CSV caricato prima di questa versione tiene la prima riga solo come intestazione: per averla in tabella si ricarica il file.
