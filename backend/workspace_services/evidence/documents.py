"""Acquisizione strutturale di PDF, DOCX e PPTX: l'Evidence Bucket per i documenti.

La lettura la fa docling-serve (MIT, container in ops/docker-compose.yml):
layout, ordine di lettura, tabelle, OCR delle parti scansionate. Ritorna un
`DoclingDocument`, il formato di docling-core, che qui resta com'e': e' la
rappresentazione canonica del documento, con i riferimenti ufficiali di ogni
elemento (`#/texts/12`, `#/tables/0`) e la provenienza (pagina, riquadro).

Le porzioni citabili le produce il chunker gerarchico di docling-core: ogni
porzione porta il percorso dei titoli e gli elementi del documento da cui
viene. Corpo, intestazioni e pie' di pagina, note del relatore e commenti
sono tutti inclusi: un commento a margine e' un'evidenza come il testo.
"""

from __future__ import annotations

import time
from typing import Any

import httpx
from docling_core.transforms.chunker.hierarchical_chunker import (
    ChunkingDocSerializer,
    ChunkingSerializerProvider,
    HierarchicalChunker,
)
from docling_core.transforms.serializer.markdown import MarkdownParams
from docling_core.types.doc import ContentLayer, DoclingDocument
from pydantic import BaseModel, ValidationError

from backend.settings import settings
from backend.workspace_services.evidence.confined import TOO_COMPLEX, ReaderInterrupted
from backend.workspace_services.evidence.canonical import (
    AcquisitionIssue,
    Anchor,
    CanonicalSource,
    EvidenceSegment,
    SourceUnreadable,
)

MAX_RESULT_BYTES = 64 * 1024 * 1024
FORMATS = {".pdf": "pdf", ".docx": "docx", ".pptx": "pptx"}
_ALL_LAYERS = set(ContentLayer)
_POLL_SECONDS = 1.0
_UNEXPECTED = "Il servizio di lettura dei documenti ha risposto in modo inatteso."


class DocumentUnreadable(SourceUnreadable):
    """Il documento non si puo' aprire o supera i limiti."""


class DocumentServiceUnavailable(ReaderInterrupted):
    """docling-serve non risponde: il documento non e' rotto, il servizio si'."""


class _AllLayersProvider(ChunkingSerializerProvider):
    def get_serializer(self, doc: DoclingDocument) -> ChunkingDocSerializer:
        return ChunkingDocSerializer(doc=doc, params=MarkdownParams(layers=_ALL_LAYERS))


def _bounded_get(client: httpx.Client, url: str) -> bytes:
    """La risposta, fermata a `MAX_RESULT_BYTES`: un file piccolo puo' espandersi senza limite."""
    received = bytearray()
    with client.stream("GET", url) as response:
        response.raise_for_status()
        for chunk in response.iter_bytes():
            received += chunk
            if len(received) > MAX_RESULT_BYTES:
                raise DocumentUnreadable(TOO_COMPLEX)
    return bytes(received)


def convert(
    filename: str,
    payload: bytes,
    *,
    transport: httpx.BaseTransport | None = None,
    do_ocr: bool = True,
) -> bytes:
    """Fa convertire il file a docling-serve, con l'API asincrona.

    L'API sincrona tiene aperta la richiesta per tutta la conversione e scade
    sui PDF lunghi; quella asincrona restituisce un task da interrogare.

    Returns:
        La risposta del servizio, da leggere con `read_conversion` nel lettore isolato.

    Raises:
        DocumentUnreadable: Il servizio ha rifiutato il file.
        DocumentServiceUnavailable: Il servizio non e' raggiungibile o non
            ha finito entro `docling_timeout_seconds`.
    """
    base = settings.docling_serve_url.rstrip("/")
    deadline = time.monotonic() + settings.docling_timeout_seconds
    try:
        with httpx.Client(timeout=60.0, transport=transport) as client:
            submitted = client.post(
                f"{base}/v1/convert/file/async",
                files={"files": (filename, payload)},
                data={
                    "to_formats": "json",
                    # L'OCR su CPU e' la parte lenta: su un PDF digitale di 4
                    # pagine 196 s con, 10 s senza. Si chiede solo quando serve.
                    "do_ocr": "true" if do_ocr else "false",
                    "table_mode": "accurate",
                    "image_export_mode": "placeholder",
                    "abort_on_error": "false",
                },
            )
            # 4xx all'invio = il servizio ha rifiutato il file (formato, contenuto):
            # riprovare dara' lo stesso esito. Restano "servizio giu'" i 5xx, i
            # timeout (408) e il rate limit (429).
            if 400 <= submitted.status_code < 500 and submitted.status_code not in {408, 429}:
                raise DocumentUnreadable("Il documento non può essere letto.")
            submitted.raise_for_status()
            task_id = submitted.json().get("task_id")
            if not isinstance(task_id, str) or not task_id:
                raise DocumentServiceUnavailable(_UNEXPECTED)
            while True:
                status = client.get(f"{base}/v1/status/poll/{task_id}")
                status.raise_for_status()
                state = status.json().get("task_status")
                if state == "success":
                    break
                if state == "failure":
                    raise DocumentUnreadable("Il documento non può essere letto.")
                if time.monotonic() > deadline:
                    raise DocumentServiceUnavailable("La lettura del documento non è finita in tempo.")
                time.sleep(_POLL_SECONDS)
            result = _bounded_get(client, f"{base}/v1/result/{task_id}")
    except DocumentUnreadable:
        # E' un ValueError: senza questa riga diventerebbe "servizio giu'".
        raise
    except httpx.HTTPError as exc:
        raise DocumentServiceUnavailable("Il servizio di lettura dei documenti non è disponibile.") from exc
    except (ValueError, AttributeError) as exc:
        # Un corpo che non e' JSON, o JSON con un'altra forma: il servizio e'
        # cambiato o rotto, il file del consulente no.
        raise DocumentServiceUnavailable(_UNEXPECTED) from exc

    return result


class _Converted(BaseModel):
    json_content: DoclingDocument | None = None


class _Conversion(BaseModel):
    """La risposta di `/v1/result`: arriva da fuori, e si legge solo in questa forma."""

    status: str
    document: _Converted | None = None
    errors: list[dict[str, Any] | str] = []


def read_conversion(result: bytes, *, format: str) -> tuple[str, CanonicalSource]:
    """Testo ed evidenze dalla risposta di docling-serve. Gira nel lettore isolato (`confined.py`).

    Raises:
        DocumentUnreadable: Il servizio non e' riuscito a leggere il file.
        DocumentServiceUnavailable: La risposta non ha la forma attesa.
    """
    try:
        # Dai byte al modello senza passare da un dizionario: la meta' della memoria.
        conversion = _Conversion.model_validate_json(result)
    except ValidationError as exc:
        raise DocumentServiceUnavailable(_UNEXPECTED) from exc
    document = conversion.document.json_content if conversion.document else None
    if conversion.status == "failure" or document is None:
        raise DocumentUnreadable("Il documento non può essere letto.")
    errors = [
        str(item.get("error_message") or item) if isinstance(item, dict) else item
        for item in conversion.errors
    ]
    return render_text(document), evidence_from(document, format=format, service_errors=errors)


def evidence_from(document: DoclingDocument, *, format: str, service_errors: list[str] | None = None) -> CanonicalSource:
    """Le porzioni citabili del documento, dal chunker di docling-core."""
    segments: list[EvidenceSegment] = []
    for chunk in HierarchicalChunker(serializer_provider=_AllLayersProvider()).chunk(document):
        items = list(chunk.meta.doc_items)
        if not items or not chunk.text.strip():
            continue
        provenance = [
            {"page": prov.page_no, "bbox": prov.bbox.model_dump(mode="json"), "charspan": list(prov.charspan)}
            for item in items
            for prov in item.prov
        ]
        layers = sorted({item.content_layer.value for item in items})
        attributes: dict[str, Any] = {"labels": sorted({item.label.value for item in items})}
        if layers != ["body"]:
            attributes["layers"] = layers
        segments.append(
            EvidenceSegment(
                anchor=Anchor(
                    kind="docling_chunk",
                    ref=items[0].self_ref,
                    locator={
                        "doc_items": [item.self_ref for item in items],
                        "headings": list(chunk.meta.headings or []),
                        "provenance": provenance,
                    },
                ),
                text=chunk.text.strip(),
                value_type="text",
                value=chunk.text.strip(),
                attributes=attributes,
            )
        )

    issues = [
        AcquisitionIssue(code="conversion_partial", severity="partial", message=message)
        for message in service_errors or []
    ]
    if document.pictures:
        issues.append(
            AcquisitionIssue(
                code="pictures_not_described",
                severity="partial",
                message=f"{len(document.pictures)} immagini: il contenuto visivo (grafici, schemi) non è descritto.",
            )
        )

    exported = document.export_to_dict()
    for table in exported.get("tables", []):
        # La griglia ripete le celle per posizione, e docling-core la ricalcola da `table_cells`.
        table["data"].pop("grid", None)

    return CanonicalSource(
        format=format,
        parser="docling-serve",
        segments=tuple(segments),
        structure={"pages": len(document.pages) or None, "docling": exported},
        issues=tuple(issues),
    )


def render_text(document: DoclingDocument) -> str:
    """Il testo leggibile del documento, come lo esporta docling-core."""
    return document.export_to_markdown(included_content_layers=_ALL_LAYERS)
