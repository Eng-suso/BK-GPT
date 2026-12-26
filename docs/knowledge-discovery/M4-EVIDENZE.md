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
una scelta di prodotto. Costa nel confronto con PMo, che le disegna separate: i numeri sono in fondo, «Riletto con KD-M3».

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
- `presence`, `frequency` e `relations` li riempie solo chi modifica il piano: l'estrattore inizierà a usarli in KD-M5. Le singole azioni invece le chiede già (terza passata).
- Il compilatore, quando un piano ha un passo che nessun flusso raggiunge, può perderne altri (`pmo:34`, 3 passi). È nella ROADMAP.

## Riletto con KD-M3 (2026-12-26)

Tutti i piani di PMo, 42 processi, contro i modelli di riferimento. Tabelle in [M3-BASELINE.md](./M3-BASELINE.md), conti in
[`diagnosi.json`](./results/diagnosi.json).

**Le prove sull'ordine sono prudenti, non complete.** Fra le attività riconosciute, seguendo le relazioni anche attraverso eventi e decisioni. Il termine di
paragone è il solo ordine del racconto: ogni passo prima di quelli elencati dopo.

| Coppie di attività | Prove, A | Racconto, A | Prove, B | Racconto, B |
| --- | --- | --- | --- | --- |
| Ordine vero, detto giusto | 432 | **471** | 266 | **276** |
| Ordine vero, detto al contrario | **18** | 27 | **2** | 4 |
| Ordine vero, dato come giro | 15 | 0 | 4 | 0 |
| Ordine vero, taciuto | 33 | 0 | 8 | 0 |
| Nessun ordine nel riferimento, ma dato lo stesso | **17** | 57 | **15** | 53 |
| Nessun ordine nel riferimento, lasciato aperto | 40 | 0 | 38 | 0 |

- Le prove danno **meno della metà degli ordini sbagliati**: 35 contro 84 su A, 17 contro 57 su B. Riconoscono rami e parallelismi che il racconto mette in fila.
- Il racconto da solo **ritrova più ordini veri**: 95% contro 87% su A, 99% contro 95% su B. Dove le prove tacciono, KD-M5 può usarlo come indizio debole.
- L'ordine sbagliato delle tabelle viene soprattutto dalle attività che mancano fra una e l'altra: fra quelle riconosciute, l'ordine c'è quasi sempre.

### Seconda passata: i giri

Una freccia che torna su un passo già fatto diceva «viene dopo», e tutto il giro perdeva l'ordine. Ora la relazione dice che si torna indietro
(`Relation.returns`), e dentro il giro vale il cammino senza il ritorno. Per leggerlo è cambiata anche la diagnosi: ecco i due effetti separati.
La tabella sopra è la misura prima della modifica; `diagnosi.json` contiene l'ultima riga.

| Motore, lettura della diagnosi | Giusti, A | Contrari, A | In più, A | Dati come giro, A | Giusti, B | Contrari, B | In più, B | Dati come giro, B |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| prima, prima | 432 | 18 | 17 | 15 | 266 | 2 | 15 | 4 |
| prima, nuova | 432 | 18 | 17 | 15 | 266 | 2 | 15 | 4 |
| **nuovo, nuova** | **443** | 22 | 17 | 0 | **270** | 2 | 15 | 0 |

Delle 19 coppie che erano «giri», 15 hanno ora l'ordine vero e 4 quello contrario. La precisione resta la stessa: 92% su A, 94% su B.

**Provato e scartato**

| Idea | Risultato | Decisione |
| --- | --- | --- |
| Dedurre l'ordine dai percorsi raccontati dove mancano le frecce | 5 ordini veri in più, 17 inventati in più | scartata |
| Dare i racconti al miner dei log (quello di `main`) e leggere il suo ordine | A alla pari (441 contro 443); B 174 contro 270 | scartata: con un racconto per caso crede indipendenti passi in fila |
| Tenere solo gli ordini che anche il testo racconta in quel verso | A 440 giusti e 35 sbagliati invece di 443 e 39; B 266 e 15 invece di 270 e 17 | non cambia abbastanza |

**Quanto è provato.** Su A, 212 frecce su 410 hanno una frase che parla di tutti e due gli elementi; 185 ne citano una che non li tocca entrambi, 13 nessuna.
Le istruzioni di estrazione non chiedono le parole che dicono l'ordine. Se una freccia dichiarata sia più affidabile di una dedotta **non si sa ancora**:
quelle fra due attività riconosciute sono 12 in tutto.

**Il disegno migliora poco.** Il prodotto di oggi (correzione dei pool e KD-M4) disegna tutti e 42 i processi di PMo, contro 35. Attività 0,56 → 0,61, ordine
0,26 → 0,27: differenze provate, ma vengono quasi tutte dai 7 disegni che prima non c'erano. Resta sotto ProMoAI (0,75 e 0,43).

### Terza passata: le singole azioni — accettata

Un'attività che ne riuniva tre diceva solo un nome e una descrizione libera. È la perdita più grande: almeno 123 delle 260 attività mancanti, fino a 173.
Sohayb ha scelto il 2026-12-26 di tenere anche le singole azioni, **se migliorano il prodotto**.

- `steps[].actions`: nome e parole della fonte di ogni azione, nell'ordine raccontato. Vuoto quando l'azione è una sola. Il disegno non cambia.
- Le istruzioni di estrazione le chiedono; il raggruppamento resta quello di prima. A differenza degli altri campi di KD-M4, questo il modello lo vede.
- Le prove le leggono come attività con `part_of`, in fila con `precedes`.
- Il motore di misura `azioni` le disegna una per una: dice se il piano le conosce.

**Regola di accettazione, scritta prima della corsa.** Stesso modello, stessi processi di sviluppo, con e senza la modifica. Si tiene solo se con `azioni` le attività
riconosciute salgono in modo provato e il disegno di `oggi` non peggiora in modo provato su attività, ordine e disegni riusciti. Poi si conferma sulla convalida.

**Esito (2026-12-26): si tengono.** F1, con intervallo al 95% sulla differenza a coppie.

| | Sviluppo A (17) | Convalida B (10) |
| --- | --- | --- |
| Attività, senza azioni | 0,66 | 0,55 |
| Attività, con le azioni disegnate | **0,73** (+0,09; da +0,00 a +0,19) | **0,65** (+0,09; da +0,02 a +0,17) |
| Attività ritrovate | 100 → 128 su 196 | 62 → 76 su 147 |
| Ordine, con le azioni disegnate | 0,29 → 0,35, non provato | 0,23 → 0,26, non provato |
| Disegno normale, con la modifica | nessun peggioramento provato | nessun peggioramento provato |
| Disegni riusciti | 17 → 17 | 10 → 10 |

Sui 27 insieme sale in modo provato anche l'ordine (+0,06). La precisione delle attività scende di poco: 0,87 → 0,85.

Limiti da tenere accanto al numero:

- la corsa si è fermata a **27 coppie su 42**: i crediti OpenAI sono finiti. Mancano gli ultimi processi in ordine di numero, non una scelta;
- le etichette italiane non le ha tradotte il modello del protocollo ma un altro, senza sapere da quale versione venissero. I punteggi si confrontano **fra i due
  bracci** e non con le tabelle di KD-M3;
- i 27 processi hanno piani nuovi: i piani congelati di KD-M3 restano quelli di prima.

- dopo la corsa l'istruzione è cambiata in un punto, **non rimisurato**: chiede di nuovo una descrizione per ogni attività. Senza, i passi con una descrizione erano scesi
  da 193 su 200 a 98 su 202. Va ricontrollato alla prossima corsa.

Piani, glossario e punteggi: `results/azioni/`. Il prodotto conserva le azioni ma disegna ancora l'attività che le riunisce; come mostrarle è KD-M7.
