"""Il testo che una persona scrive in un campo: senza spazi ai bordi e senza caratteri di controllo.

PostgreSQL rifiuta il carattere nullo con un errore del server, e gli altri caratteri di controllo
non si vedono a schermo ma restano nei file esportati. Si fermano qui, con una frase leggibile.
"""

from __future__ import annotations

import unicodedata
from typing import Annotated

from pydantic import AfterValidator, StringConstraints

_ALLOWED = {"\n", "\t"}


def _printable(value: str) -> str:
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    # Cc: controllo. Cs: meta' di una coppia UTF-16, che UTF-8 non sa scrivere.
    if any(unicodedata.category(char) in {"Cc", "Cs"} and char not in _ALLOWED for char in value):
        raise ValueError("Il testo contiene caratteri non ammessi.")
    return value


def _one_line(value: str) -> str:
    return " ".join(value.split())


ShortText = Annotated[
    str, StringConstraints(max_length=120, strip_whitespace=True), AfterValidator(_printable), AfterValidator(_one_line)
]
LongText = Annotated[str, StringConstraints(max_length=1000, strip_whitespace=True), AfterValidator(_printable)]
