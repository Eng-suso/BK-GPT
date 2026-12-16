# LIC-01 — audit delle licenze

Generato da `scripts/license_audit.py` il 2026-12-16 su `81f4a92`. Il dettaglio completo (ogni pacchetto con la fonte della licenza) e' in `inventory.json`.
Non e' un parere legale: e' l'inventario su cui decidere. Rilettura: Sohayb.

## Sintesi per ambiente

| Ambiente | Prodotto | Pacchetti | permissiva | copyleft debole | da verificare | copyleft forte | copyleft di rete | nessuna licenza |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `backend` | si | 178 | 172 | 6 | 0 | 0 | 0 | 0 |
| `frontend` | si | 259 | 259 | 0 | 0 | 0 | 0 | 0 |
| `runner` | si | 49 | 45 | 2 | 0 | 1 | 0 | 1 |
| `backend-dev` | no | 12 | 11 | 1 | 0 | 0 | 0 | 0 |
| `e2e-dev` | no | 145 | 143 | 2 | 0 | 0 | 0 | 0 |
| `frontend-dev` | no | 460 | 436 | 24 | 0 | 0 | 0 | 0 |
| `ricerca:agentsim` | no | 115 | 109 | 4 | 0 | 2 | 0 | 0 |
| `ricerca:atkde` | no | 24 | 23 | 1 | 0 | 0 | 0 | 0 |
| `ricerca:prosit` | no | 28 | 25 | 1 | 0 | 1 | 1 | 0 |
| `ricerca:simod` | no | 69 | 63 | 3 | 0 | 1 | 0 | 2 |

## Nel prodotto: tutto cio' che non e' permissivo

| Pacchetto | Versione | Ambiente | Licenza | Fonte | Compatibile | Strada |
| --- | --- | --- | --- | --- | --- | --- |
| `prosimos` | 2.1.0 | `runner` | nessuna (nessuna licenza) | nessuna licenza nella metadata di PyPI ne' file di licenza nella distribuzione | no | sostituzione: ENG-02, motore sull'IR dietro ENG-01 (candidati con licenza MIT nel manifest: SimPy, salabim) o implementazione indipendente; finche' non c'e', Prosimos resta solo per l'MVP e i test con le aziende, senza consegnare l'immagine del runner a terzi |
| `pylint` | 4.2.0 | `runner` | GPL-2.0-or-later (copyleft forte) | PyPI License-Expression | no nel prodotto distribuito | rimozione: la tira dentro Prosimos (dipendenza dichiarata, non usata dal runner a runtime); sparisce con la sostituzione di Prosimos, oppure si installa Prosimos senza dipendenze e con le sole necessarie |
| `certifi` | 2026.11.20 | `backend` | MPL-2.0 (copyleft debole) | PyPI classifier | si', a condizioni | tenere senza modifiche |
| `orjson` | 3.11.9 | `backend` | MPL-2.0 AND (Apache-2.0 OR MIT) (copyleft debole) | PyPI License-Expression | si', a condizioni | tenere senza modifiche |
| `psycopg` | 3.3.5 | `backend` | LGPL-3.0-only (copyleft debole) | PyPI License-Expression | si', a condizioni | tenere senza modifiche: driver Postgres usato come libreria (LGPL-3.0) |
| `psycopg-binary` | 3.3.5 | `backend` | LGPL-3.0-only (copyleft debole) | PyPI License-Expression | si', a condizioni | tenere senza modifiche: binari del driver Postgres (LGPL-3.0) |
| `psycopg-pool` | 3.3.1 | `backend` | LGPL-3.0-only (copyleft debole) | PyPI License-Expression | si', a condizioni | tenere senza modifiche: pool del driver Postgres (LGPL-3.0) |
| `tqdm` | 4.70.0 | `backend` | MPL-2.0 AND MIT (copyleft debole) | PyPI License: MPL-2.0 AND MIT | si', a condizioni | tenere senza modifiche |
| `astroid` | 4.4.1 | `runner` | LGPL-2.1-or-later (copyleft debole) | PyPI License-Expression | si', a condizioni | come pylint: dipendenza di pylint, esce con lei |
| `tqdm` | 4.70.2 | `runner` | MPL-2.0 AND MIT (copyleft debole) | PyPI License: MPL-2.0 AND MIT | si', a condizioni | tenere senza modifiche |

## Componenti di simulazione e discovery

| Componente | Versione | Commit | Dove | Licenza dichiarata | Licenza verificata | Usi |
| --- | --- | --- | --- | --- | --- | --- |
| `prosimos` | 2.1.0 | - | runner (prodotto) | nessuna | nessuna licenza nella metadata di PyPI ne' file di licenza nella distribuzione |  |
| `pix-framework` | 0.15.0 | - | runner (prodotto) | Apache-2.0 | file nella distribuzione: pix_framework-0.15.0.dist-info/licenses/LICENSE |  |
| `log-distance-measures` | 2.2.0 | - | runner (prodotto) | Apache-2.0 | file nella distribuzione: log_distance_measures-2.2.0.dist-info/licenses/LICENSE |  |
| `prosimos` | - | 7663688621 | ricerca (cache dei dataset) | nessun file di licenza nel repository: solo riferimento, non ridistribuire | nessuna (repository senza file di licenza, campo license o sezione License nel README) | compatibilità e correttezza dell'integrazione DeliR; scenari di esempio per B1 |
| `simod` | - | 7e5de02e1b | ricerca (cache dei dataset) | Apache-2.0 | Apache-2.0 (repository: LICENSE) | spike G3: SIMOD come discovery; baseline di H1 |
| `simbank` | - | fd8358bb8e | ricerca (cache dei dataset) | CC-BY-4.0 (release Zenodo 15574272) | nessuna (repository senza file di licenza, campo license o sezione License nel README) | CF-01 interventi con verità nota e confondenti; B7 valutazione delle politiche di intervento; GT-01 generatore indipendente di riferimento |
| `procause` | - | 120dde6292 | ricerca (cache dei dataset) | MIT | MIT (repository: LICENSE) | CF-01 metriche controfattuali: copertura, ampiezza, errore puntuale, direzione dell'effetto; B7 |
| `at-kde` | - | a6191ef910 | ricerca (cache dei dataset) | Apache-2.0 | Apache-2.0 (repository: LICENSE) | G3b; B3.1 arrivi non stazionari |
| `kronos-waiting-time` | - | bf7996d350 | ricerca (cache dei dataset) | Apache-2.0 (campo license del pyproject.toml al commit fissato; nessun file LICENSE; LIC-01) | Apache-2.0 (repository: pyproject.toml) | B3.2 attribuzione delle attese; GT-01 confronto sulla causa vera |
| `agentsimulator` | - | 665a692687 | ricerca (cache dei dataset) | MIT | MIT (repository: LICENSE) | G3b; B3.4 risorse |
| `prosit` | - | 76d5567d1d | ricerca (cache dei dataset) | MIT | MIT (repository: LICENSE) | G3b; B3.4; B8 ricalibrazione incrementale |
| `das-rp` | - | 1eb3a35466 | ricerca (cache dei dataset) | nessuna licenza rilevata da GitHub: da verificare; supplemento CC BY 4.0 su Zenodo 13341463 | nessuna (repository senza file di licenza, campo license o sezione License nel README) | B3.3 gateway che dipendono dal caso; B3.4 |
| `powl` | - | fe13863cce | ricerca (cache dei dataset) | AGPL-3.0 | AGPL-3.0 (repository: LICENSE.txt) | B3.3 control flow sound; VAL-01 |
| `cdrift-evaluation` | - | 1ca37fa79e | ricerca (cache dei dataset) | nessuna licenza rilevata da GitHub: da verificare | nessuna (repository senza file di licenza, campo license o sezione License nel README) | B8; DRIFT-01 |
| `simoc` | - | 7b0ec215b2 | ricerca (cache dei dataset) | MIT (dichiarata solo nella sezione License del README, nessun file di licenza; LIC-01) | MIT (repository: sezione License di README.md, senza file di licenza) | VPT-07; OC-01 |
| `declare-log-generator` | - | 040f1a89b3 | ricerca (cache dei dataset) | GPL-3.0 | GPL (repository: DeclareDesigner/LICENSE) | CONF-03; GT-01 processi flessibili |
| `simpy` | - | f43816490c | ricerca (cache dei dataset) | MIT | MIT (repository: LICENSE.rst) | ENG-02 base di un motore proprio; ANA-01 |
| `salabim` | - | 99bc8b2213 | ricerca (cache dei dataset) | MIT (salabim/LICENSE.txt e classifier del pyproject.toml; LIC-01) | MIT (repository: salabim/LICENSE.txt) | ENG-02 |
| `queuesim` | - | a0577e45de | ricerca (cache dei dataset) | Apache-2.0 | Apache-2.0 (repository: LICENSE) | ANA-01 verità matematica (M/M/1, M/M/c) |

## Servizi nei compose (immagini di terzi)

| Immagine | Tag | Licenza | Compatibile | Strada | Compose |
| --- | --- | --- | --- | --- | --- |
| `neo4j` | 5-community | GPL-3.0 (copyleft forte) | si', come servizio separato non modificato | servizio separato e non modificato, raggiunto in rete: in SaaS nessun obbligo; consegnato al cliente va accompagnato dal sorgente o dall'offerta del sorgente; alternativa: Neo4j Enterprise con licenza commerciale | ops/docker-compose.test.yml, ops/docker-compose.yml |
| `pgvector/pgvector` | pg16 | PostgreSQL (permissiva) | si' | tenere | ops/docker-compose.test.yml, ops/docker-compose.yml |
| `quay.io/docling-project/docling-serve-cpu` | v1.35.0 | MIT (permissiva) | si' | tenere | ops/docker-compose.yml |

## Fuori dal prodotto: copyleft forte, di rete o senza licenza

Ammessi negli strumenti di sviluppo e nella ricerca; non possono entrare nel prodotto cosi' come sono.

| Pacchetto | Versione | Ambienti | Licenza | Fonte |
| --- | --- | --- | --- | --- |
| `cvxopt` | 1.3.3 | `ricerca:agentsim`, `ricerca:prosit` | GPL (copyleft forte) | PyPI License: CVXOPT version 1.3 |
| `openxes-cli-py` | 0.1.15 | `ricerca:simod` | nessuna (nessuna licenza) | nessuna licenza nella metadata di PyPI ne' file di licenza nella distribuzione |
| `pm4py` | 2.7.11.13 | `ricerca:agentsim` | GPL 3.0 (copyleft forte) | PyPI License: GPL 3.0 |
| `pm4py` | 2.7.23.17 | `ricerca:prosit` | AGPL-3.0-or-later (copyleft di rete) | PyPI License-Expression |
| `prosimos` | 2.1.0 | `ricerca:simod` | nessuna (nessuna licenza) | nessuna licenza nella metadata di PyPI ne' file di licenza nella distribuzione |
| `pylint` | 4.2.0 | `ricerca:simod` | GPL-2.0-or-later (copyleft forte) | PyPI License-Expression |

## Obblighi per categoria

- **permissiva** — compatibile: si'. conservare l'avviso di copyright e il testo della licenza (NOTICE).
- **copyleft debole** — compatibile: si', a condizioni. usarla senza modificarla; le modifiche ai suoi file vanno pubblicate; per LGPL la libreria deve restare sostituibile.
- **da verificare** — compatibile: da verificare. leggere la licenza nella distribuzione prima di decidere.
- **copyleft forte** — compatibile: no nel prodotto distribuito. chi riceve il binario riceve il sorgente dell'intera opera derivata: ammessa solo come strumento di sviluppo o di ricerca.
- **copyleft di rete** — compatibile: no. anche offerta come servizio obbliga a pubblicare il sorgente dell'opera: ammessa solo fuori dal prodotto.
- **nessuna licenza** — compatibile: no. senza licenza il titolare non concede alcun permesso d'uso, copia o distribuzione.

## Come si rigenera

```bash
uv run python scripts/fetch_datasets.py fetch prosimos simod prosit   # verifica dei repository
uv run python scripts/license_audit.py
```

Runner risolto con `uv pip compile` (Python 3.12, Linux x86_64): le dipendenze transitive non hanno un lock, quindi un giro in un altro giorno puo' trovare versioni diverse.
