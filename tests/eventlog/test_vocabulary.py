"""Le parole del settore stanno in un file: si cambiano senza toccare il motore."""

import json

import pytest
from pydantic import ValidationError

from backend.eventlog.vocabulary import vocabulary


def test_the_shipped_words_recognise_documents_and_nothing_inside_other_words():
    words = vocabulary()
    deliveries, invoices, payments = words.documents
    assert deliveries.search("Registra merce in ingresso") and invoices.search("Record Invoice Receipt") and payments.search("Paga fattura")
    assert not payments.search("Propaga modifica") and words.cancels.search("Storno fattura") and words.not_a_document.search("Sblocco fattura")


def test_another_sector_changes_the_file(tmp_path):
    file = tmp_path / "words.json"
    file.write_text(json.dumps({"documents": [["ricover"], ["dimiss"]], "cancels": [], "not_a_document": ["richiesta (telefonica)"]}), encoding="utf-8")
    words = vocabulary(file)
    assert words.documents[0].search("Ricovero") and not words.cancels.search("Storno")
    assert words.not_a_document.search("richiesta (telefonica) del paziente")


def test_a_wrong_file_says_so(tmp_path):
    file = tmp_path / "words.json"
    file.write_text('{"documents": [["a"]], "parole": []}', encoding="utf-8")
    with pytest.raises(ValidationError):
        vocabulary(file)
