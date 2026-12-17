"""ANA-01: i tre sistemi con formula esatta, tutti con utilizzo fra 0,70 e 0,85.

Carico alto apposta: e' dove una coda sbagliata (servente occupato non visto, FIFO rotto, tempi di
servizio letti male) si vede di piu' nell'attesa. Tempi in secondi, un arrivo ogni 10 minuti.
"""

from __future__ import annotations

from tests.simulation.benchmark.analytic.queueing import Network, Station

MM1 = Network(
    name="mm1",
    title="M/M/1",
    mean_interarrival=600.0,
    stations=(Station("Sportello", servers=1, mean_service=450.0),),  # rho 0,75
    entry=(1.0,),
    routing=((0.0,),),
)

MMC = Network(
    name="mmc",
    title="M/M/3",
    mean_interarrival=600.0,
    stations=(Station("Istruttoria", servers=3, mean_service=1500.0),),  # rho 0,83
    entry=(1.0,),
    routing=((0.0,),),
)

# Rete di Jackson aperta con biforcazione e rilavorazione: dopo l'istruttoria il 70% va in verifica
# e il 30% in archivio; il 20% delle verifiche torna in istruttoria. Con il ritorno il flusso
# dentro la rete non e' piu' di Poisson, ma il teorema di Jackson tiene lo stesso le stazioni
# M/M/c indipendenti: e' il caso che mette alla prova il motore.
JACKSON = Network(
    name="jackson",
    title="Rete di Jackson (3 stazioni, ritorno)",
    mean_interarrival=600.0,
    stations=(
        Station("Istruttoria", servers=2, mean_service=800.0),  # rho 0,78
        Station("Verifica", servers=1, mean_service=550.0),  # rho 0,75
        Station("Archivio", servers=1, mean_service=1200.0),  # rho 0,70
    ),
    entry=(1.0, 0.0, 0.0),
    routing=(
        (0.0, 0.7, 0.3),
        (0.2, 0.0, 0.0),
        (0.0, 0.0, 0.0),
    ),
)

NETWORKS = {n.name: n for n in (MM1, MMC, JACKSON)}
