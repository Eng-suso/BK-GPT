"""Le voci del progetto si leggono in un colpo d'occhio, o l'agente le riscrive.

"Prossimo passo" e "Punti aperti" li compila l'agente dopo aver raccolto le
informazioni. Senza una misura ci finiva dentro tutto cio' che aveva capito: un
prossimo passo con sei azioni, nove punti aperti con incisi e parentesi. Il
consulente leggeva un verbale e non sapeva da dove cominciare.

Qui la misura e' una sola, la leggono le descrizioni dei tool e la applica il
codice: una voce troppo lunga torna all'agente con l'indicazione di che cosa
togliere. Vale per cio' che scrive l'agente; il consulente a mano scrive quello
che vuole.
"""

from __future__ import annotations

MAX_STEPS = 3
MAX_OPEN_ISSUES = 5
MAX_DELIVERABLES = 8
STEP_CHARS = 110
ISSUE_CHARS = 110
DELIVERABLE_CHARS = 80

NEXT_STEP_DESCRIPTION = (
    f"What the consultant does next: at most {MAX_STEPS} actions, one per line, in the order to do them. "
    f"Each line is one action of at most {STEP_CHARS} characters that starts with a verb and names the "
    "person or document it involves, for example \"Chiedi allo sponsor quando inizia e quando finisce il "
    "processo\". Everyday words, no lists inside a line, no semicolons, no jargon. Pick what unblocks the "
    "work first and leave the rest out: this is not an inventory of everything still missing."
)
OPEN_ISSUES_DESCRIPTION = (
    f"Questions that block the work, most urgent first, at most {MAX_OPEN_ISSUES}. Each entry is one "
    f"question of at most {ISSUE_CHARS} characters that one person could answer, for example \"Chi approva "
    "gli ordini sopra soglia?\". Merge related gaps into the question that settles them. Leave out "
    "methodological cautions, generic data-quality caveats and anything already answered."
)
DELIVERABLES_DESCRIPTION = (
    f"What the client receives, at most {MAX_DELIVERABLES} entries. Each entry is the name of one deliverable, "
    f"at most {DELIVERABLE_CHARS} characters, for example \"Mappa del processo attuale\". No contents, no "
    "conditions, no method."
)


def step_lines(next_step: str | None) -> list[str]:
    """Le azioni di un prossimo passo, una per riga."""
    return [line.strip() for line in (next_step or "").splitlines() if line.strip()]


def brief_problems(
    *,
    next_step: str | None = None,
    open_issues: list[str] | None = None,
    deliverables: list[str] | None = None,
) -> list[str]:
    """Che cosa non si legge in un colpo d'occhio, detto a chi deve riscriverlo.

    Returns:
        Una frase per problema; vuota quando si puo' salvare.
    """
    problems: list[str] = []
    for label, values, most, longest in (
        ("next_step", step_lines(next_step), MAX_STEPS, STEP_CHARS),
        ("open_issues", open_issues or [], MAX_OPEN_ISSUES, ISSUE_CHARS),
        ("deliverables", deliverables or [], MAX_DELIVERABLES, DELIVERABLE_CHARS),
    ):
        if len(values) > most:
            problems.append(f"{label}: {len(values)} voci, il massimo e' {most}. Tieni quelle che contano di piu'.")
        long = [value for value in values if len(" ".join(value.split())) > longest]
        if long:
            problems.append(
                f"{label}: {len(long)} voci oltre {longest} caratteri, la prima e' \"{long[0][:60]}...\". "
                "Una cosa sola per voce, in parole semplici."
            )
    return problems
