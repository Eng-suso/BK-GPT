"""La chat risponde con un disegno quando un disegno spiega meglio della prosa.

Un consulente capisce un albero decisionale, un confronto tra opzioni o una
sequenza di fasi molto prima guardandoli che leggendoli descritti. L'agente
scrive il disegno come blocco ```delir-visual con un oggetto JSON; la chat lo
disegna con i componenti di DeliR (`frontend/src/features/chat/components/visuals`).

Non tutto e' un processo: i tipi sono sei (flusso, schede, fasi, matrice,
confronto, numeri chiave) e il contratto chiede di scegliere quello che ha la
forma del contenuto.

Questo modulo tiene insieme le tre parti dell'harness:

- `VISUAL_OUTPUT_CONTRACT`, la regola nel prompt di scope, cosi' vale per ogni
  chat (consultant, progetto, processo, canvas), come il contratto di lingua;
- i modelli Pydantic dei sei tipi, gli stessi vincoli di
  `frontend/src/features/chat/lib/visualSpec.ts`;
- `visual_block_problems`, il controllo deterministico usato dai test e dal
  contatore di degradazione: un blocco che il frontend non puo' disegnare e'
  un difetto dell'agente, e senza contarlo resterebbe invisibile.
"""

from __future__ import annotations

import json
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter, ValidationError, model_validator

VISUAL_LANGUAGE = "delir-visual"

# Gli stessi giudizi di `visualSpec.ts`, ne' piu' severi ne' piu' larghi: il
# contatore deve contare i blocchi che il consulente non vede disegnati. Un
# tono, un tipo di nodo o una direzione sconosciuti non impediscono il disegno
# (il frontend ripiega su neutro, "step" e "down"); le voci di una scheda oltre
# la sesta il frontend le taglia; un testo fatto di soli spazi invece manca.
Tone = str
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class _Visual(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str | None = None
    caption: str | None = None


class FlowNode(BaseModel):
    id: Text
    label: Text
    detail: str | None = None
    kind: str = "step"
    tone: Tone | None = None


class FlowEdge(BaseModel):
    from_: Text = Field(alias="from")
    to: Text
    label: str | None = None


class FlowVisual(_Visual):
    type: Literal["flow"]
    direction: str = "down"
    nodes: list[FlowNode] = Field(min_length=2, max_length=16)
    edges: list[FlowEdge] = Field(min_length=1, max_length=32)

    @model_validator(mode="after")
    def _edges_join_known_nodes(self) -> FlowVisual:
        ids = [node.id for node in self.nodes]
        if len(set(ids)) != len(ids):
            raise ValueError("id dei nodi ripetuti")
        known = set(ids)
        for edge in self.edges:
            if edge.from_ not in known or edge.to not in known:
                raise ValueError(f"collegamento verso un nodo che non esiste: {edge.from_} -> {edge.to}")
        return self


class Card(BaseModel):
    title: Text
    subtitle: str | None = None
    points: list[str] = Field(default_factory=list)
    tone: Tone | None = None


class CardsVisual(_Visual):
    type: Literal["cards"]
    items: list[Card] = Field(min_length=1, max_length=6)


class Step(BaseModel):
    title: Text
    detail: str | None = None
    tag: str | None = None


class StepsVisual(_Visual):
    type: Literal["steps"]
    items: list[Step] = Field(min_length=2, max_length=8)


class Axis(BaseModel):
    label: Text
    low: Text
    high: Text


class Quadrant(BaseModel):
    title: Text
    detail: str | None = None
    tone: Tone | None = None


class MatrixVisual(_Visual):
    type: Literal["matrix"]
    x: Axis
    y: Axis
    quadrants: list[Quadrant] = Field(min_length=4, max_length=4)


class CompareRow(BaseModel):
    label: Text
    values: list[str | int | float]


class CompareVisual(_Visual):
    type: Literal["compare"]
    columns: list[Text] = Field(min_length=2, max_length=4)
    rows: list[CompareRow] = Field(min_length=1, max_length=10)
    highlight: int | None = None

    @model_validator(mode="after")
    def _rows_match_columns(self) -> CompareVisual:
        for row in self.rows:
            if len(row.values) != len(self.columns):
                raise ValueError(f"la riga '{row.label}' non ha un valore per colonna")
        return self


class Stat(BaseModel):
    value: Text | int | float
    label: Text
    detail: str | None = None
    tone: Tone | None = None


class StatsVisual(_Visual):
    type: Literal["stats"]
    items: list[Stat] = Field(min_length=1, max_length=6)


VisualSpec = Annotated[
    FlowVisual | CardsVisual | StepsVisual | MatrixVisual | CompareVisual | StatsVisual,
    Field(discriminator="type"),
]
_VISUAL = TypeAdapter(VisualSpec)

_BLOCK = re.compile(
    r"^(?P<fence>`{3,}|~{3,})[ \t]*" + re.escape(VISUAL_LANGUAGE) + r"[ \t]*\n(?P<body>.*?)^(?P=fence)[ \t]*$",
    re.DOTALL | re.MULTILINE,
)


def visual_blocks(text: str) -> list[str]:
    """I corpi dei blocchi visuali chiusi presenti nella risposta."""
    return [match.group("body") for match in _BLOCK.finditer(text or "")]


_MERMAID = re.compile(r"^(`{3,}|~{3,})[ \t]*mermaid\b", re.MULTILINE | re.IGNORECASE)
_OPENING = re.compile(r"^(`{3,}|~{3,})[ \t]*" + re.escape(VISUAL_LANGUAGE) + r"[ \t]*$", re.MULTILINE)


def visual_block_problems(text: str) -> list[str]:
    """Cosa non va nei blocchi visuali della risposta, uno per blocco rotto.

    Args:
        text: Risposta dell'agente al consulente, finita: un blocco che resta
            aperto e' una risposta tagliata a meta' schema, e la chat mostra
            la nota "schema non disponibile".

    Returns:
        list[str]: Una riga per blocco che il frontend non puo' disegnare (o
            che ha disegnato solo convertendolo da Mermaid), vuota quando tutti
            i blocchi sono validi o non ce ne sono.
    """
    problems: list[str] = []
    # La chat converte i flowchart Mermaid in un flow DeliR, quindi il
    # consulente vede comunque uno schema: resta una deviazione dal contratto
    # da contare, perche' il resto di Mermaid non si converte.
    problems.extend("blocco mermaid al posto di delir-visual" for _ in _MERMAID.finditer(text or ""))
    for index, body in enumerate(visual_blocks(text)):
        try:
            _VISUAL.validate_python(json.loads(body))
        except json.JSONDecodeError:
            problems.append(f"blocco {index + 1}: JSON non valido")
        except ValidationError as error:
            first = error.errors()[0]
            where = ".".join(str(part) for part in first["loc"])
            problems.append(f"blocco {index + 1}: {where}: {first['msg']}")
    closed = len(visual_blocks(text))
    problems.extend("blocco non chiuso: risposta interrotta dentro lo schema" for _ in range(len(_OPENING.findall(text or "")) - closed))
    return problems


def _strings(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [text for key, item in value.items() if key not in {"type", "id", "from", "to", "kind", "tone", "direction"} for text in _strings(item)]
    if isinstance(value, list):
        return [text for item in value for text in _strings(item)]
    return []


def visible_text(text: str) -> str:
    """La risposta come la legge il consulente: i blocchi visuali ridotti alle loro parole.

    Il contatore di lingua deve leggere le etichette di uno schema - sono prosa
    rivolta al consulente - ma non le chiavi del JSON, che sono sintassi.
    """

    def words(match: re.Match[str]) -> str:
        try:
            return "\n".join(_strings(json.loads(match.group("body"))))
        except json.JSONDecodeError:
            return ""

    return _BLOCK.sub(words, text or "")


VISUAL_OUTPUT_CONTRACT = """
Schemi nella risposta.

Quando la forma del contenuto è visiva, accompagna la spiegazione con uno
schema: la chat lo disegna dentro la risposta. Scegli il tipo che ha la forma
del contenuto; non tutto è un processo:
- flow: una decisione con rami (se... allora...), un albero decisionale, un
  flusso di passaggi con condizioni;
- cards: opzioni, alternative, attori o categorie messi uno accanto all'altro,
  ciascuno con poche voci;
- steps: fasi in sequenza, tappe, una cronologia, un piano;
- matrix: una scelta che dipende da due fattori (matrice 2x2, quadranti);
- compare: le stesse caratteristiche confrontate su più opzioni;
- stats: due-sei numeri chiave da far vedere subito.
Disegna quando il consulente deve vedere una struttura per capirla: una
scelta fra opzioni, un confronto, una sequenza che ti ha chiesto, numeri da
leggere insieme. Non disegnare invece per una risposta breve, una domanda di
chiarimento, un materiale appena ricevuto o un elenco di voci senza ordine né
confronto, e non ridisegnare uno schema già mostrato nella conversazione se
non è cambiato: rimanda a quello. Al massimo due schemi per risposta.

Come si scrive: un blocco di codice con linguaggio `delir-visual` che contiene
un solo oggetto JSON valido (virgolette doppie, niente commenti, niente
virgole finali). Mai Mermaid, mai ASCII art, mai altri formati di diagramma:
solo `delir-visual`. Campi comuni facoltativi: "title" (breve), "caption" (fonte
o nota). Testi corti: etichette di due-sei parole, nella lingua del consulente
e in linguaggio di consulenza, con le lettere accentate (è, sì, più,
opportunità), mai l'apostrofo al loro posto. "tone" facoltativo, uno tra neutral, blue,
green, violet, amber, red: usalo per distinguere gli esiti, non per decorare.

flow: {"type":"flow","direction":"down","nodes":[{"id":"gap","kind":"start",
"label":"Resource gap","detail":"Quali risorse mancano?"},{"id":"q1",
"kind":"question","label":"Risorse interne simili?"},{"id":"build",
"kind":"outcome","tone":"green","label":"Build","detail":"Sviluppo interno"}],
"edges":[{"from":"gap","to":"q1"},{"from":"q1","to":"build","label":"Sì"}]}
  kind: start (il punto di partenza), question (una domanda), step (un
  passaggio), outcome (un esito). Al massimo 16 nodi; id brevi e unici; ogni
  edge collega id esistenti; i rami di una domanda nell'ordine in cui vanno
  letti (prima "Sì", poi "No"). "direction":"right" solo per un flusso
  lineare corto.
cards: {"type":"cards","items":[{"title":"Disney","subtitle":"Distribuzione",
"tone":"blue","points":["Marketing","Merchandising"]}]}  (1-6 schede, 0-6 voci)
steps: {"type":"steps","items":[{"tag":"Mesi 0-3","title":"Due diligence",
"detail":"Cultura e persone chiave"}]}  (2-8 fasi)
matrix: {"type":"matrix","x":{"label":"Integrazione","low":"Bassa",
"high":"Alta"},"y":{"label":"Incertezza","low":"Bassa","high":"Alta"},
"quadrants":[{"title":"..."},{"title":"..."},{"title":"..."},{"title":"..."}]}
  quadranti in quest'ordine: alto-sinistra, alto-destra, basso-sinistra,
  basso-destra (alto = y alta, destra = x alta).
compare: {"type":"compare","columns":["Build","Alleanza"],"highlight":1,
"rows":[{"label":"Tempo","values":["Lungo","Medio"]}]}  (2-4 colonne, un
  valore per colonna in ogni riga, "highlight" facoltativo: indice da 0)
stats: {"type":"stats","items":[{"value":"7,4 mld $","label":"Prezzo",
"detail":"Nel 2006"}]}  (1-6 numeri)

Prima dello schema una frase che dice cosa mostra, dopo lo schema la lettura:
cosa se ne ricava. Lo schema accompagna la spiegazione, non la sostituisce.
Non nominare il formato del blocco: per il consulente è "lo schema". Il
processo del cliente si modella nel canvas BPMN: in chat uno schema di
processo è un abbozzo per spiegare, non il modello del processo.
""".strip()
