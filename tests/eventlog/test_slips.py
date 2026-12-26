"""I casi che sembrano la copia sbagliata di uno frequente: si riconoscono, e senza di loro la forma torna."""

import random
from collections import Counter

from backend.eventlog.adaptive import discover_adaptive
from backend.eventlog.paths import Paths
from backend.eventlog.slips import without_slips
from backend.eventlog.unfinished import finished

USUAL = ("Ordine", "Merce", "Fattura", "Paga")


def test_a_step_removed_moved_or_repeated_is_a_slip():
    slips = [
        ("Ordine", "Fattura", "Paga"), ("Merce", "Ordine", "Fattura", "Paga"), ("Merce", "Fattura", "Paga", "Ordine"),
        ("Ordine", "Merce", "Merce", "Fattura", "Paga"), ("Ordine", "Merce", "Fattura", "Paga", "Ordine"),
    ]
    assert without_slips(Counter({USUAL: 100, **dict.fromkeys(slips, 10)})) == Counter({USUAL: 100})


def test_other_rare_cases_stay():
    others = [
        ("Ordine", "Merce", "Reso", "Fattura", "Paga"),  # Un passo che il caso frequente non ha.
        ("Ordine", "Reso", "Fattura", "Paga"),  # Un passo al posto di un altro.
        ("Paga", "Fattura", "Merce", "Ordine"), (),
    ]
    log = Counter({USUAL: 100, **dict.fromkeys(others, 1)})
    assert without_slips(log) == log
    # Troppo frequente per essere un errore.
    log = Counter({USUAL: 100, USUAL[1:]: 11})
    assert without_slips(log) == log


def test_a_very_long_case_is_never_a_slip():
    log = Counter({USUAL: 100, tuple(f"Passo {at % 7}" for at in range(100_000)): 1})
    assert without_slips(log) == log


def test_with_many_scattered_errors_the_drawing_still_follows_every_usual_case():
    dice = random.Random(6)
    usual, log = set(), Counter()
    for _ in range(1000):
        case = ["Controllo"]
        if dice.random() < 0.7:
            goods = ["Merce", "Conta", *(["Reso"] if dice.random() < 0.5 else [])]
            bill = [step for step, share in (("Fattura", 0.6), ("Registra", 0.2)) if dice.random() < share]
            while goods or bill:
                case.append((goods if goods and (not bill or dice.random() < 0.5) else bill).pop(0))
        case += dice.choice([["Controllo"], ["Annulla"], ["Paga"], ["Paga", "Archivia"], ["Sospendi"]])
        usual.add(tuple(case))
        if dice.random() < 0.35:
            step = case.pop(dice.randrange(len(case)))
            case.insert(dice.randrange(len(case) + 1), step)
        log[tuple(case)] += 1
    block = discover_adaptive(log)
    drawn = Paths(block)
    # Le percentuali sulle strade contano tutti i casi conclusi, anche quelli lasciati da parte.
    assert block.times == finished(log).total()
    # Senza provare anche i casi puliti ne seguiva 87 su 126.
    assert len(usual) == 126 and all(map(drawn.admits, usual))
