"""La chat disegna quando un disegno spiega meglio della prosa.

Un consulente capisce un albero decisionale, un flusso tra reparti o una
sequenza di passaggi molto prima guardandolo che leggendolo descritto. La chat
di DeliR mostra gli schemi dentro la risposta: l'agente scrive il disegno come
blocco ```mermaid e l'interfaccia lo disegna con i colori del prodotto (vedi
`frontend/src/features/chat/components/ChatDiagram.tsx`).

`VISUAL_OUTPUT_CONTRACT` e' la regola di prompt: sta nel prompt di scope, cosi'
vale per ogni chat (consultant, progetto, processo, canvas) e non solo dove
qualcuno si e' ricordato di scriverla, come il contratto di lingua.

La parte sulla sintassi e' stretta di proposito: un blocco che Mermaid non
legge arriva al consulente come testo, non come disegno. Le regole elencano i
punti in cui i modelli sbagliano di solito (etichette con parentesi o virgole
non tra virgolette, id con spazi, HTML nelle etichette).
"""

from __future__ import annotations

import re

VISUAL_OUTPUT_CONTRACT = """
Schemi nella risposta.

Quando un disegno spiega meglio della prosa, mettilo nella risposta: la chat
lo mostra come schema. Disegna quando la risposta e':
- una decisione con rami (se... allora...), un albero decisionale;
- una sequenza di passaggi, un flusso tra persone o reparti;
- una gerarchia, una scomposizione, le relazioni tra concetti;
- una sequenza nel tempo (fasi, tappe, cronologia);
- un confronto su due assi (matrice, quadrante).
Non disegnare per una risposta breve, una domanda di chiarimento, un elenco
semplice o un confronto che sta meglio in una tabella markdown.

Come si scrive uno schema:
- un blocco di codice con linguaggio `mermaid`, aperto da ```mermaid e chiuso
  da ```; uno schema per blocco, al massimo due schemi per risposta;
- tipi da usare: `flowchart TD` o `flowchart LR` (decisioni, flussi,
  gerarchie), `sequenceDiagram` (scambi tra attori), `timeline` (fasi nel
  tempo), `quadrantChart` (matrici), `mindmap` (scomposizioni);
- id dei nodi brevi, senza spazi ne' accenti (A, B, gap, build); il testo
  visibile va tra virgolette: A["Risorse interne sufficienti?"];
- i rombi per le domande: B{"Basta un contratto?"}; le etichette dei rami
  sui collegamenti: B -->|"Si'"| C;
- niente HTML, niente stili, niente `click`, niente emoji nelle etichette;
- al massimo una quindicina di nodi; etichette corte, in linguaggio di
  consulenza e nella lingua del consulente;
- prima dello schema una frase che dice cosa mostra, dopo lo schema la
  lettura: cosa se ne ricava. Lo schema accompagna la spiegazione, non la
  sostituisce.

Non nominare Mermaid ne' il codice dello schema: per il consulente e' "lo
schema". Il processo del cliente si modella nel canvas BPMN: in chat uno
schema di processo e' un abbozzo per spiegare, non il modello del processo.
""".strip()


_MERMAID_BLOCK = re.compile(r"(```|~~~)\s*mermaid\b[^\n]*\n(?P<body>.*?)(?:\1|\Z)", re.DOTALL | re.IGNORECASE)
_MERMAID_KEYWORD_LINE = re.compile(r"^(\s*)(?:subgraph|end)\b", re.MULTILINE)


def without_diagram_syntax(text: str) -> str:
    """Toglie dagli schemi le parole chiave di Mermaid, lasciando le etichette.

    `subgraph` e' sintassi di Mermaid, non il gergo interno che il contatore di
    lingua cerca: senza questo, ogni schema con un gruppo conterebbe come una
    fuga. Le etichette restano, perche' sono prosa che il consulente legge.

    Args:
        text: Risposta dell'agente.

    Returns:
        str: Lo stesso testo, con le righe-chiave degli schemi neutralizzate.
    """
    return _MERMAID_BLOCK.sub(
        lambda match: match.group(0).replace(
            match.group("body"), _MERMAID_KEYWORD_LINE.sub(r"\1", match.group("body"))
        ),
        text,
    )
