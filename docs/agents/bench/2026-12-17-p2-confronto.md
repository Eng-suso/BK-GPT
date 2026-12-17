# P2, banco col fix del confronto (2026-12-17)

Solo il branch `claude/festive-bell-8ni1xo` (main b513bb4 piu' il fix del confronto), 3 giri,
6 compiti di delega, ragionamento `medium`, giudice spento. Confronto con i numeri del 15
(`2026-12-15-p2-ripetuto.md`), non rimisurati per risparmiare spesa.

Il fix: le deleghe di un confronto partono nello stesso passo (una per processo, id dalla
mappa del workspace senza `get_workspace_overview`); quando chi delega deve ancora comporre
la risposta, lo specialista legge in un giro e consegna un rapporto corto (risposta al
massimo 120 parole, al massimo 6 fatti).

Avvertenza: lo stack e' stato ricreato (container nuovo) e l'azienda di prova e' nuova
(`t-bench-d4bc634c`): stesse fonti e stessi compiti, ma estrazione rifatta dal modello.

## Media per giro (6 compiti)

| | base e391240 (15) | branch del 15 | fix del confronto (17) | fix contro base |
|---|---:|---:|---:|---:|
| Secondi | 203,4 | 116,4 | 93,6 | -54% |
| Token in ingresso | 598k | 450k | 394k | -34% |
| Superati (su 18) | 17 | 16 | 18 | +1 |

Per giro: 95,3 s/406k, 95,5 s/391k, 89,9 s/384k.

## Per compito (media dei tre giri)

| Compito | base | branch del 15 | fix |
|---|---|---|---|
| alternativa_meglio_senza_scenari | 19,7 s, 124k, 3/3 | 9,8 s, 72k, 3/3 | 9,9 s, 75k, 3/3 |
| confronto_tra_processi | 61,3 s, 137k, 3/3 | 59,8 s, 203k, 2/3 | 36,5 s, 159k, 3/3 |
| domanda_su_un_processo_dalla_home | 22,8 s, 73k, 2/3 | 10,0 s, 28k, 3/3 | 8,9 s, 28k, 3/3 |
| fiducia_nella_simulazione | 31,7 s, 128k, 3/3 | 12,1 s, 72k, 2/3 | 14,9 s, 75k, 3/3 |
| niente_web_per_il_contesto_interno | 38,0 s, 72k, 3/3 | 15,0 s, 46k, 3/3 | 12,9 s, 29k, 3/3 |
| progetto_delega_al_processo | 29,9 s, 64k, 3/3 | 9,7 s, 28k, 3/3 | 10,5 s, 28k, 3/3 |

## Lettura

- Secondi: meta presa (-54%). Token: meta non presa (-34%, serve -50%). Nessun compito perso.
- Il confronto scende da 60 a 36,5 s e vince tutti e tre i giri, ma resta sopra la base nei
  token (159k contro 137k): e' l'unico compito che spende piu' della base. Senza il
  confronto i token sono 235k contro 461k (-49%).
- Profilo del confronto (38,7 s, 165k, 12 chiamate): `plan_update`, due `delegate` nello
  stesso passo (rapporti da ~770 token), poi due `plan_update` di fila e la risposta (856
  token). I token stanno nel contesto del Consulente riletto a ogni chiamata, non nei
  rapporti: la prossima leva e' togliere i giri di `plan_update` dopo le deleghe.

## Dopo: un confronto per delega senza piano (stesso giorno, stessa azienda di prova)

Le deleghe chieste insieme contano come un'azione: il confronto non scrive piu' un piano
(`how_to_act.md`, `delegation_policy.md` punto 5). Profilo del confronto: 9 chiamate invece di
12, 116k token invece di 165k, nessun `plan_update`.

| | base e391240 (15) | fix del confronto | senza piano | senza piano contro base |
|---|---:|---:|---:|---:|
| Secondi | 203,4 | 93,6 | 87,6 | -57% |
| Token in ingresso | 598k | 394k | 353k | -41% |
| Superati (su 18) | 17 | 18 | 18 | +1 |

Per giro: 93,9 s/358k, 81,4 s/339k, 87,6 s/361k.

| Compito | senza piano |
|---|---|
| alternativa_meglio_senza_scenari | 11,3 s, 76k, 3/3 |
| confronto_tra_processi | 31,0 s, 112k, 3/3 |
| domanda_su_un_processo_dalla_home | 10,1 s, 29k, 3/3 |
| fiducia_nella_simulazione | 13,7 s, 75k, 3/3 |
| niente_web_per_il_contesto_interno | 10,8 s, 32k, 3/3 |
| progetto_delega_al_processo | 10,7 s, 30k, 3/3 |

- Il confronto ora sta sotto la base anche nei token (112k contro 137k).
- Meta dei token ancora mancata: serve 299k per giro, siamo a 353k. I due compiti piu'
  cari dopo il confronto sono `alternativa` e `fiducia` (75-76k ciascuno, deleghe a
  experiment e twin): sono la prossima leva.
