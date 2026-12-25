# Primo onboarding del pilota: che cosa manca e come lo chiudiamo

Dalla prova del 2026-12-25: struttura del cliente (fase 1), interviste e documenti (fase 2).

| Punto | Prima | Meta | Stato |
|---|---|---|---|
| ONB-1 Contenuto del passaggio fra due processi | il collegamento dice solo «da» e «a» | che cosa passa, mezzo, attesa, quota incompleta, modificabili sul collegamento | da fare |
| ONB-2 Struttura dalla chat | l'agente crea i processi, non aree, macroprocessi e collegamenti | l'agente propone tutta la struttura e il consulente conferma | da fare |
| ONB-3 «Nuovo processo» | cambia posto dopo il primo processo | stesso posto in Panoramica e in Processi | da fare |
| ONB-4 Colori delle celle | persi | conservati e mostrati accanto al testo | da fare |
| ONB-5 File lunghi | l'AI legge le prime porzioni, 60 affermazioni al massimo | legge tutto il file a tratti; se resta fuori qualcosa lo dice | da fare |
| ONB-6 Divergenze fra processi diversi | confrontate solo nello stesso processo | confrontate in tutto il progetto | da fare |
| ONB-7 Decisione su una divergenza | si vede, non si chiude | si decide dalla scheda della fonte, e si può cambiare | da fare |
| ONB-8 Riordina Excel | testo grezzo | tabella ordinata, ogni riga rimanda alle celle, dubbi segnalati, correzioni, download | da fare |

## Definizione di fatto

Per ogni punto: test unitari, di integrazione (database vero), di sicurezza (isolamento fra aziende, autenticazione, input ostile),
di contratto fra frontend e backend, end-to-end; input validato da tutte e due le parti; schermate desktop e mobile lette; CI verde.
