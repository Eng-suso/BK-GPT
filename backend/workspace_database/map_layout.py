"""Dove il consulente ha messo i riquadri della mappa, conservato accanto al cliente.

Le chiavi sono quelle della lavagna (`boardLayout.ts`): `g:<gruppo>` e `i:<gruppo>|<processo>`.
"""

import json
import unicodedata

from backend.workspace_storage import WorkspaceClient


def decode_object(value: str | None) -> dict:
    parsed = json.loads(value or "{}")
    return parsed if isinstance(parsed, dict) else {}


def group_key(label: str) -> str:
    """Come la mappa riconosce due volte lo stesso gruppo (`processPlacement.ts`)."""
    return " ".join(unicodedata.normalize("NFC", label).split()).lower()


def rename_group(client: WorkspaceClient, views: tuple[str, ...], current: str, label: str) -> None:
    """Un gruppo che cambia nome resta dov'era, in tutte le viste che lo mostrano."""
    layout = decode_object(client.map_layout_json)
    for view in views:
        if view in layout:
            layout[view] = _renamed(layout[view], group_key(current), group_key(label))
    client.map_layout_json = json.dumps(layout, ensure_ascii=False)


def _renamed(boxes: dict, old: str, new: str) -> dict:
    renamed: dict = {}
    for key, box in boxes.items():
        if key == f"g:{old}":
            key = f"g:{new}"
        elif key.startswith(f"i:{old}|"):
            key = f"i:{new}|{key[len(old) + 3:]}"
        # Rinominare un'area con il nome di un'altra le unisce: resta il posto di chi c'era.
        if key not in boxes or box is boxes[key]:
            renamed[key] = box
    return renamed
