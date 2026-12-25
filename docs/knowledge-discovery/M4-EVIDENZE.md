# KD-M4: prove di comportamento senza event log

Il piano (`ProcessUnderstanding`) resta l'unica conoscenza del processo. KD-M4 gli fa dire **che cosa è stato affermato**, e non solo
come si disegna. Un adattatore in sola lettura porta racconti e log allo stesso linguaggio, che KD-M5 darà al motore.

## Che cosa si perdeva

Letto sui piani della corsa KD-M3, solo gruppo A (sviluppo).

| Misura | Valore |
| --- | --- |
| Frecce «dopo» dei primi 45 piani | 671: 35 senza citazione, e nessuna dice se l'ordine è detto o dedotto |
| Frecce la cui citazione parla di tutti e due i passi | circa la metà: le altre seguono l'ordine del racconto |
| Attività nel piano contro quelle del modello umano (31 processi PMo) | 211 contro 350, il 60% |

**Le attività in meno non sono dimenticate.** Le istruzioni dell'estrattore dicono che le azioni consecutive di uno stesso ruolo sono
una sola attività, con il dettaglio nella descrizione. Così «prova la funzionalità, la sicurezza e il mercato» diventa «Eseguire i test». È
una scelta di prodotto. Costa nel confronto con PMo, che le disegna separate: si decide con i numeri di KD-M3, non prima.

## Lo schema

Aggiunte a `backend/process_understanding.py`. Se nessuno le usa non si scrivono: piani e disegni di prima restano identici, byte per byte.

| Campo | Dice |
| --- | --- |
| `relations[]` | due elementi, il tipo di relazione, l'eventuale condizione, la frequenza, le parole della fonte |
| `steps[].presence` | `mandatory`, `optional`, o niente se nessuno l'ha detto |
| `steps[].frequency` | `observed`, `declared`, `estimated` o `unknown` |

Una frequenza sconosciuta **non può avere un valore**: lo schema la rifiuta. Una dichiarata può tenere le sole parole («di solito»).

| Relazione | Significato |
| --- | --- |
| `precedes` | quando ci sono tutti e due, il primo viene prima; in mezzo può esserci altro (anche lontano) |
| `next` | subito dopo |
| `response` | dopo il primo, prima o poi, il secondo c'è sempre |
| `together` | tutti e due o nessuno |
| `exclusive` | mai tutti e due nello stesso giro |
| `parallel` | si svolgono insieme |
| `unordered` | ci sono tutti e due, e nessuno sa in quale ordine |

I campi nuovi sono **fuori dallo schema mostrato al modello**: verificato identico a quello della corsa KD-M3. L'estrazione non cambia
finché KD-M5 non la misura.

## Dove sta ogni cosa richiesta

| Richiesta | Dove |
| --- | --- |
| Attività osservate e descritte | `Activity.origin` |
| Tracce complete e parziali | `Trace.complete` |
| Precedenza, immediatezza, lungo raggio, risposta, co-occorrenza, esclusione, parallelismo, ordine sconosciuto | `Relation.kind` |
| Obbligatorie e opzionali | `Activity.presence` |
| Cicli, condizioni, eccezioni | `Loop`, `Relation.condition`, `Exceptional` |
| Oggetti e stati | `backend/concepts/`, che c'era già: non si duplica |
| Relazioni evento-oggetto | `Touch`, da ingressi e uscite dei passi |
| Relazioni oggetto-oggetto e cardinalità 1:1, 1:N, N:1, N:M | `ObjectLink`, dal modello a oggetti e dagli oggetti visti nel log |
| Provenienza | `Passage`: fonte, posizione e parole esatte |

## Chi lo sostiene

| Stato | Quando |
| --- | --- |
| confermata | due fonti diverse, il consulente, o i dati |
| dichiarata | una fonte, con un passaggio che si ritrova e parla di tutti e due gli elementi |
| dedotta | la struttura del piano o l'ordine del racconto |
| contraddetta | una prova almeno pari dice il contrario, o il consulente l'ha respinta |
| mancante | non è una relazione: è una domanda aperta (`Gap`) |

Un legame fra oggetti ha due versi («un ordine ha più consegne», «una consegna ha un ordine»): vale quanto il più debole dei due. Una
citazione che non si ritrova nella fonte non sostiene niente.

Una deduzione non smentisce una fonte. Un ritorno («no, si rifà») e un passo annullato e poi rifatto non sono contraddizioni. Se si contraddicono due fonti restano tutte e due, contraddette: sceglie il consulente. Ciò che
nessuno ha detto non compare, né come divieto né come zero.

## Gli adattatori (`backend/behaviour/`)

- `described`: piano, fonti e rapporto di provenienza. Nessun modello linguistico.
- `observed`: varianti del log. Ogni prova porta la quota di casi; una coppia mai vista non produce niente.
- `objects`: legami dichiarati e visti nei dati, con le stesse parole.

Si ricalcolano a ogni lettura e **non si salvano**. Le relazioni seguono la fusione dei piani, l'unificazione dei doppioni, la rimozione di
un elemento e la divisione del processo: ogni parte tiene quelle fra i suoi elementi.

Sui primi 56 piani: 352 precedenze dichiarate, 458 dedotte, 2 contraddette; 139 percorsi parziali e 48 interi; 306 domande aperte. Le due
contraddette sono un caso vero (`pmo:32`): il piano dice sia «raccogli, poi aggiorna la lista» sia il contrario, la fonte dice «in ogni momento».

## Difetti corretti lungo la strada

- **Rimborso e storno fuori strada.** Un passo che ne annulla un altro si disegnava sempre a fianco, senza flussi, anche quando le fonti
  lo raccontano sul percorso. Ora resta sul percorso se un flusso ci entra e ne esce. Negli altri casi è una compensazione, come prima.
- **Riferimento rotto.** Unificare il passo compensato lasciava nel piano un id che non esisteva più. Se invece il passo compensato si toglie e
  la compensazione sta fuori dal percorso, il riferimento resta apposta: il disegno avvisa, e gli altri passi non si perdono.
- **Misuratore.** Un sottoprocesso con dentro solo il suo evento d'inizio spariva dal conto dei passi. Corretto prima di congelare KD-M3.

## Limiti

- La regola «dichiarata» è severa: «infine consegna», che non nomina il passo di prima, risulta dedotta.
- Dividendo un processo, una relazione fra passi finiti in due parti diverse non sta in nessuna delle due.
- Il confronto fra racconto e log non sta qui: è KD-M6.
- `presence`, `frequency` e `relations` li riempie solo chi modifica il piano: l'estrattore inizierà a usarli in KD-M5.
- Il compilatore, quando un piano ha un passo che nessun flusso raggiunge, può perderne altri (`pmo:34`, 3 passi). È nella ROADMAP.
