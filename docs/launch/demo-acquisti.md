# Demo degli acquisti: il processo raccontato e quello vero

Circa 7 minuti, per un consulente di processo o un piccolo studio. Tutto ciò che
si vede lo calcola DeliR in quel momento: niente schermate finte. Dati reali e
pubblici (BPI Challenge 2019, CC BY 4.0), acquisti di imballaggi di una
multinazionale.

**L'idea in una frase:** il cliente ti racconta il processo, il file mostra quello
vero, la simulazione ti evita di vendere la soluzione sbagliata.

## Preparazione

Servono DeliR e il motore di simulazione accesi. Il motore, dalla radice del repo:

```bash
docker build -f ops/prosimos/runner/Dockerfile -t delir-prosimos-runner ops/prosimos
```

```bash
docker run --rm -p 5000:5000 delir-prosimos-runner
```

DeliR, in un altro terminale:

```bash
npm run dev
```

E infine la demo (se `npm run dev` stampa una porta diversa da 8000, usa quella):

```bash
uv run python scripts/demo_acquisti.py --api http://127.0.0.1:8000
```

In meno di un minuto crea il cliente "Demo acquisti (dati pubblici BPI 2019)" con due processi:
"come viene raccontato" e "come succede davvero". Prima di iniziare apri i due
processi in due schede, su **Simulazione**, a schermo intero.

## Il copione

### 1. Il problema (30 secondi)

> "Quando arrivi da un cliente, ti raccontano un processo. Lo disegni, lo
> approvano. Poi guardi il gestionale e scopri che fanno altro. Vi è mai successo?"

Fermati e lascia rispondere: è la parte più utile per te.

### 2. Il processo raccontato e il file (1 minuto)

Scheda "come viene raccontato" → **Event log** → `acquisti-imballaggi.csv` →
**Qualità e KPI**. [Schermata](demo-acquisti/1-file.jpg)

> "Ordine, consegna, fattura, pagamento: cinque passi. E questo è l'export del
> gestionale: 3.427 righe d'ordine, più di 19 mila eventi. DeliR ha tolto 10 righe
> doppie e dice quali. Attesa e lavorazione? 'Non misurabile', perché il file non
> lo dice. Non inventa."

### 3. Quanti lo seguono davvero (1 minuto)

**Aderenza al processo**. [Schermata](demo-acquisti/2-aderenza.jpg)

> "Solo il 56% dei casi segue il disegno. Quasi metà fa altro."

### 4. Il passo che nessuno aveva disegnato (1 minuto)

Scorri fino a **Quanto pesano i passi che il disegno non ha**.
[Schermata](demo-acquisti/3-passo-nascosto.jpg)

> "'Sblocca pagamento': 859 casi, uno su quattro. Con quel passo un ordine dura di
> solito 106 giorni, senza 84. Voi cosa proporreste al cliente?"

Quasi tutti diranno: togliamo i blocchi. **Lasciaglielo dire.** Poi leggi la riga
sotto la tabella: "È un legame, non la prova che il passo causi la differenza."

### 5. Il processo vero, in movimento (1 minuto)

Scheda "come succede davvero" → **Riproduci**. [Schermata](demo-acquisti/4-processo-vero.jpg)

> "Questo è il processo ridisegnato con quello che il file ha insegnato: c'è lo
> sblocco, e c'è la scadenza della fattura. I tempi li ho ricavati io, da
> consulente, dagli ordini fino a maggio."

Se vuoi far vedere quanto è semplice: **Aggiungi analisi** → "Quanto dura un caso?",
poi in **Obiettivo** scrivi 90. DeliR disegna la soglia e dice se è rispettata. A chi
è del mestiere apri **Come è calcolato**: c'è la definizione esatta di cycle time.

### 6. "E perché dovrei crederci?" (1 minuto)

**Event log** → `acquisti-da-giugno.csv` → **Reale contro simulato**. Controlla che
sia scelta la simulazione "As-Is". [Schermata](demo-acquisti/5-verifica.jpg)

> "Questi ordini vanno da giugno in poi: il modello non li ha mai visti. Durata media
> reale 91 giorni, simulata 95. Nove casi su dieci: 126 reali, 133 simulati."

DeliR affianca i valori ma non dà un giudizio: il file non dice quando i passi
iniziano. Se te lo chiedono, dillo così.

### 7. La sorpresa (1 minuto e mezzo)

**Workspace** degli scenari. Guarda solo la colonna "Durata media del caso".
[Schermata](demo-acquisti/6-alternative.jpg)

| Scenario | Durata media | Differenza |
| --- | --- | --- |
| Oggi | 94,5 giorni | |
| A. Nessun pagamento bloccato | 91,8 giorni | circa −3 giorni |
| B. Fatture registrate in 10 giorni | 87,4 giorni | circa **−7 giorni** |
| C. Tutte e due | 85,2 giorni | circa −9 giorni |

> "Togliere tutti i blocchi, la soluzione che sembrava ovvia, vale meno di 3 giorni.
> Registrare prima le fatture ne vale 7. Senza simulazione avreste venduto al
> cliente il progetto sbagliato."

Se chiedono perché: di solito si paga alla scadenza, blocco o no. Il pagamento
slitta quando la fattura viene registrata troppo tardi.

### 8. La chiusura (30 secondi)

> "Qui i dati erano pubblici. Datemi un export di un vostro cliente e il disegno che
> vi ha approvato: vi mostro dove il processo vero ne esce."

Poi due domande, e scrivi le risposte: "Quando vi è successo l'ultima volta?" e
"Quanto tempo ci avete perso?"

## Cosa non mostrare

- **"Attesa media 0 s" e "Costo per caso 0,00 €"** nei risultati e nella tabella degli
  scenari. Qui i tempi stanno negli eventi di attesa, che DeliR non somma
  nell'"Attesa media"; i costi non sono nel file.
- **La sezione "Lettura" sotto gli scenari:** dice "a costo invariato", ma il costo
  non è stato misurato.
- **La vista "Confronto":** si apre su due ripetizioni dell'As-Is.

## Risposte oneste alle domande difficili

- **"Il disegno iniziale è dell'azienda?"** No, è il processo atteso, preparato per la
  demo dalla descrizione dei dati.
- **"DeliR ha trovato da solo i tempi della simulazione?"** No. Li ha ricavati il
  consulente dal file; lo script li stampa e li si può controllare.
- **"I 7 giorni sono garantiti?"** No. Valgono se le fatture si registrano davvero in
  10 giorni in media (oggi 27) e se il resto non cambia. È una stima da verificare.
- **"Quanti soldi si risparmiano?"** Il file non ha costi. Con quelli del cliente si calcola.
- **"È tutto il dataset?"** No: una categoria, circa 3.400 righe su oltre 250 mila.

## Da dove vengono i tempi dell'As-Is

2.126 ordini creati prima del 1 giugno 2018, media in giorni: arrivo della merce 18,0;
arrivo della fattura 19,5; fattura in coda 27,5; verifica del blocco 18,5 (25% dei
casi); scadenza della fattura 62,8; giro dei pagamenti 19,6. Cinque ripetizioni da
1.000 casi per scenario, con lo stesso seed.
