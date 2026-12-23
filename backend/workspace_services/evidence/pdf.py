"""I controlli su un PDF prima di darlo a docling-serve. Girano nel lettore isolato (`confined.py`)."""

from __future__ import annotations

import pypdfium2

from backend.workspace_services.evidence.canonical import SourceUnreadable

MAX_PDF_PAGES = 1_000


def needs_ocr(payload: bytes) -> bool:
    """Se un PDF va letto con l'OCR: almeno una pagina senza testo estraibile.

    Un PDF digitale ha gia' il suo testo, e l'OCR gli costa minuti per niente.
    Una pagina scansionata in mezzo a pagine digitali basta per accenderlo:
    meglio lento che con una pagina vuota. Una pagina con poco testo (una
    copertina, un titolo) ha comunque il suo strato di testo, e non lo accende.
    """
    try:
        document = pypdfium2.PdfDocument(payload)
    except pypdfium2.PdfiumError:
        return True
    try:
        for index in range(len(document)):
            page = document[index]
            text = page.get_textpage().get_text_range()
            if not text.strip():
                return True
        return False
    finally:
        document.close()


def check_pdf(payload: bytes) -> None:
    """Rifiuta subito, senza scomodare il servizio, un PDF rotto, cifrato o troppo lungo."""
    if not payload.startswith(b"%PDF"):
        raise SourceUnreadable("Il contenuto non corrisponde a un PDF valido.")
    try:
        document = pypdfium2.PdfDocument(payload)
    except pypdfium2.PdfiumError as exc:
        if "password" in str(exc).lower():
            raise SourceUnreadable("Il PDF è protetto da password.") from exc
        raise SourceUnreadable("Il PDF non può essere letto.") from exc
    try:
        if len(document) > MAX_PDF_PAGES:
            raise SourceUnreadable("Il PDF supera il limite di 1.000 pagine.")
    finally:
        document.close()
