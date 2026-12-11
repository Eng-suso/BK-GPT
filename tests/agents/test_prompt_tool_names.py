"""Ogni tool che un prompt dice di chiamare esiste davvero.

Il banco E1.1 ha trovato il prompt del Processo che nominava
`audit_process_evidence`, una funzione interna e non un tool: il modello cercava
uno strumento che non ha, e il turno lo pagava in chiamate sbagliate. Un nome
sbagliato in un prompt non lo vede nessun test che gira il modello finto, e il
modello vero lo scopre solo a pagamento.

Qui si controlla senza modello: in ogni testo che arriva all'agente come
istruzione (skill e contratti in markdown, le costanti `*_POLICY`, `*_CONTRACT`,
`*_PROMPT*`, `*_INSTRUCTIONS` e le descrizioni dei tool), un nome in forma di
chiamata - `nome(`, oppure dopo "call", "use", "with", "via", "through" - deve
essere un tool che qualche agente ha. Sono ammessi anche i nomi dei parametri
dei tool ("with `process_id`"), i valori che i tool dichiarano per i loro
argomenti ("use full_report" nella descrizione di `manage_canvas_validation`) e
i nomi delle skill ("use `consultant_memory_governance`"): non sono chiamate.
"""

from __future__ import annotations

import ast
import importlib
import pkgutil
import re
from pathlib import Path

from langchain_core.tools import BaseTool

ROOT = Path(__file__).resolve().parents[2]
PROMPT_ROOTS = ("backend/graphs", "backend/toolsets", "backend/memory/procedural")
PROMPT_CONSTANT = re.compile(r"(POLICY|CONTRACT|PROMPT|TEMPLATE|INSTRUCTIONS)$")
NAME = r"([a-z][a-z0-9]*(?:_[a-z0-9]+)+)"
CALL_SHAPES = (
    re.compile(rf"`{NAME}\("),
    re.compile(rf"\b(?:[Cc]alls?|[Uu]ses?|[Uu]sing|[Vv]ia|[Tt]hrough|[Ww]ith)\s+`?{NAME}`?(?![\w=])"),
)


def _agent_tools() -> dict[str, BaseTool]:
    """I tool di tutti gli agenti: ogni `BaseTool` definito o elencato nei moduli dei grafi e dei toolset."""
    import backend.graphs
    import backend.toolsets

    found: dict[str, BaseTool] = {}
    for package in (backend.graphs, backend.toolsets):
        for module in pkgutil.walk_packages(package.__path__, f"{package.__name__}."):
            for value in vars(importlib.import_module(module.name)).values():
                for item in value if isinstance(value, list) else [value]:
                    if isinstance(item, BaseTool):
                        found[item.name] = item
    return found


def _declared_values(tool: BaseTool) -> set[str]:
    """I valori che un tool dichiara per i suoi argomenti.

    Come enum (`Literal`) o nella descrizione dell'argomento, come fa gia' il
    controllo delle traiettorie (`test_trajectory_specs.py`).
    """
    values: set[str] = set()
    for field in tool.args.values():
        values.update(re.findall(NAME, field.get("description") or ""))
        for option in [field, *field.get("anyOf", []), field.get("items") or {}]:
            values.update(str(item) for item in option.get("enum", []))
            if "const" in option:
                values.add(str(option["const"]))
    return values


def _string_of(node: ast.expr) -> str | None:
    """Il testo di una costante di prompt: stringa, f-string, o stringa con `.strip()`/`.format()`."""
    while isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        node = node.func.value
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(part.value for part in node.values if isinstance(part, ast.Constant) and isinstance(part.value, str))
    return None


def _prompt_texts(tools: dict[str, BaseTool]) -> list[tuple[str, str]]:
    texts: list[tuple[str, str]] = []
    for root in PROMPT_ROOTS:
        for path in sorted((ROOT / root).rglob("*.md")):
            texts.append((str(path.relative_to(ROOT)), path.read_text(encoding="utf-8")))
        for path in sorted((ROOT / root).rglob("*.py")):
            for node in ast.parse(path.read_text(encoding="utf-8")).body:
                if not isinstance(node, ast.Assign):
                    continue
                names = [target.id for target in node.targets if isinstance(target, ast.Name)]
                text = _string_of(node.value)
                if names and text and PROMPT_CONSTANT.search(names[0]):
                    texts.append((f"{path.relative_to(ROOT)}:{names[0]}", text))
    texts.extend((f"tool {name}", tool.description or "") for name, tool in tools.items())
    return texts


def test_every_tool_a_prompt_names_exists():
    tools = _agent_tools()
    parameters = {name for tool in tools.values() for name in tool.args}
    values = {value for tool in tools.values() for value in _declared_values(tool)}
    skills = {path.stem for root in PROMPT_ROOTS for path in (ROOT / root).rglob("*.md")}
    allowed = {*tools, *parameters, *values, *skills}

    texts = _prompt_texts(tools)
    unknown = sorted(
        {
            f"{where}: {name}"
            for where, text in texts
            for shape in CALL_SHAPES
            for name in shape.findall(text)
            if name not in allowed
        }
    )

    assert len(texts) > 50, "il controllo deve leggere i prompt veri"
    assert not unknown, "prompt che nominano tool inesistenti:\n" + "\n".join(unknown)


def test_the_check_catches_an_internal_function_named_as_a_tool():
    text = 'Read the ledger with `audit_process_evidence(operation="ledger")`.'

    assert {name for shape in CALL_SHAPES for name in shape.findall(text)} == {"audit_process_evidence"}
