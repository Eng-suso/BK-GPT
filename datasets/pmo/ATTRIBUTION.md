# PMo Dataset

Fonte: Alexis Brissard, Frédéric Cuppens, Amal Zouaq, *PMo Dataset*, Zenodo,
versione 1.0.0 (10 luglio 2025), [record 15857589](https://zenodo.org/records/15857589).

Il dataset riunisce e standardizza quattro raccolte pubblicate: il benchmark di
Kourani et al. (2024, coppie 01-20), "BPMN for research" di Camunda (2015,
coppie 21-24), Mangler et al. (2023, coppie 25-48), PET-7 di Klievtsova et al.
(2024, coppie 49-54) e CCC19 di Munoz-Gama et al. (2019, coppia 55).

Licenza: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). I file sono
ridistribuiti qui con attribuzione.

| Cartella | Origine | Modifiche |
| --- | --- | --- |
| `bpmn/` | `pmo-dataset.zip` (MD5 `414d9fbc5aa04bc70db8bf1673f4c69a`), cartella `bpmn/` | nessuna |
| `descriptions/` | stesso archivio, cartella `descriptions/` | nessuna |

Le altre otto rappresentazioni dell'archivio (Mermaid, Graphviz, POWL, ...)
restano su Zenodo.

In DeliR serve da riferimento esterno per il compilatore BPMN: ogni modello,
letto come piano e ricompilato, deve tornare lo stesso modello
(`scripts/bpmn_round_trip.py`, `tests/bpmn/test_bpmn_round_trip.py`).
