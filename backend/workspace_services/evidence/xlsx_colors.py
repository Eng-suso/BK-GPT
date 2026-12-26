"""I colori di una cella Excel, detti con un nome (ONB-4).

Chi usa un foglio come un diario scrive anche coi colori: la riga rossa e' quella urgente. Qui il
colore si legge e si nomina; che cosa significhi lo sa solo chi l'ha scritto, e non si indovina.
Bianco, nero e grigi non si riportano: sono lo sfondo e il testo di sempre.
"""

from __future__ import annotations

import colorsys
import re
from typing import Any
from xml.etree import ElementTree

from openpyxl.styles.colors import COLOR_INDEX

_RGB = re.compile(r"(?:[0-9A-Fa-f]{2})?([0-9A-Fa-f]{6})")
_DRAWING = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
# L'ordine con cui le celle contano i colori del tema: i primi due sono scambiati rispetto al file.
_THEME_ORDER = ("lt1", "dk1", "lt2", "dk2", *(f"accent{n}" for n in range(1, 7)), "hlink", "folHlink")
_OFFICE_THEME = (
    "FFFFFF", "000000", "E7E6E6", "44546A", "4472C4", "ED7D31", "A5A5A5", "FFC000", "5B9BD5", "70AD47", "0563C1", "954F72",
)


class CellColors:
    """Il nome del colore di sfondo e del testo, per ogni stile del workbook una volta sola."""

    def __init__(self, workbook: Any) -> None:
        self._theme = _theme_colors(getattr(workbook, "loaded_theme", None))
        self._fills: dict[int, str | None] = {}
        self._fonts: dict[int, str | None] = {}

    def of(self, cell: Any) -> dict[str, str]:
        if not cell.has_style:
            return {}
        fill_id, font_id = cell._style.fillId, cell._style.fontId
        if fill_id not in self._fills:
            fill = cell.fill
            solid = getattr(fill, "patternType", None) == "solid"
            self._fills[fill_id] = self._name(fill.fgColor) if solid else None
        if font_id not in self._fonts:
            self._fonts[font_id] = self._name(cell.font.color) if cell.font else None
        found = {"fill_color": self._fills[fill_id]}
        # Un collegamento e' blu perche' e' un collegamento.
        if cell.hyperlink is None:
            found["font_color"] = self._fonts[font_id]
        return {key: name for key, name in found.items() if name}

    def _name(self, color: Any) -> str | None:
        rgb = self._rgb(color)
        return color_name(rgb, tint=float(getattr(color, "tint", 0) or 0)) if rgb else None

    def _rgb(self, color: Any) -> str | None:
        kind = getattr(color, "type", None)
        if kind == "rgb" and isinstance(color.rgb, str):
            found = _RGB.fullmatch(color.rgb)
            return found[1] if found else None
        if kind == "theme" and isinstance(color.theme, int) and 0 <= color.theme < len(self._theme):
            return self._theme[color.theme]
        # 64 e 65 sono «automatico».
        if kind == "indexed" and isinstance(color.indexed, int) and 0 <= color.indexed < len(COLOR_INDEX):
            return COLOR_INDEX[color.indexed][-6:]
        return None


def color_name(rgb: str, *, tint: float = 0.0) -> str | None:
    """Il nome italiano di un colore, o ``None`` per bianco, nero e grigi."""
    red, green, blue = (int(rgb[at:at + 2], 16) / 255 for at in (0, 2, 4))
    hue, light, saturation = colorsys.rgb_to_hls(red, green, blue)
    light = light * (1 + tint) if tint < 0 else light + (1 - light) * tint
    light = min(max(light, 0.0), 1.0)
    # Quanto il colore si stacca dal grigio, a occhio: vicino al bianco o al nero la saturazione non basta.
    if saturation * (1 - abs(2 * light - 1)) < 0.06:
        return None
    degrees = hue * 360
    if degrees < 15 or degrees >= 345:
        return "rosso"
    if degrees < 40 or (degrees < 48 and light <= 0.75):
        return "marrone" if light < 0.35 else "arancione"
    for limit, name in ((70, "giallo"), (170, "verde"), (205, "azzurro"), (255, "blu"), (300, "viola")):
        if degrees < limit:
            return "azzurro" if name == "blu" and light > 0.75 else name
    return "rosa"


def color_words(attributes: dict[str, Any]) -> str:
    """I colori di una porzione in parole: ``sfondo rosso, testo blu``."""
    named = (("sfondo", attributes.get("fill_color")), ("testo", attributes.get("font_color")))
    return ", ".join(f"{where} {color}" for where, color in named if color)


def _theme_colors(raw: bytes | str | None) -> tuple[str, ...]:
    """I colori del tema del file; quelli di Office se non ne ha uno leggibile."""
    if not raw:
        return _OFFICE_THEME
    try:
        # `check_ooxml_archive` ha gia' rifiutato dichiarazioni ed entita' in ogni parte del file.
        scheme = ElementTree.fromstring(raw).find(f".//{_DRAWING}clrScheme")  # noqa: S314
    except ElementTree.ParseError:
        return _OFFICE_THEME
    if scheme is None:
        return _OFFICE_THEME
    found = []
    for name, default in zip(_THEME_ORDER, _OFFICE_THEME, strict=True):
        entry = scheme.find(f"{_DRAWING}{name}")
        value = next((one.get("val") or "" for one in entry if one.tag.endswith("srgbClr")), "") if entry is not None else ""
        found.append(value if _RGB.fullmatch(value) and len(value) == 6 else default)
    return tuple(found)
