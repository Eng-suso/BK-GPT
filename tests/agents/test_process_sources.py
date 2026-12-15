"""La ricerca nel testo delle fonti di un processo (P2): i passaggi giusti, con la loro fonte."""

from backend.toolsets.process_sources import passages, ranked_passages
from backend.toolsets.registry import delegated_tools_by_scope

INTERVISTA = """# Intervista a Francesca Neri, ufficio acquisti

**D. Di cosa ti occupi?**

Gestisco gli ordini dei materiali indiretti.

**D. Come scegli il fornitore?**

Per le cose ricorrenti ho una lista di nomi con cui lavoriamo da tempo.
Per le cose nuove chiedo delle quotazioni in giro e confronto.

**D. Chi autorizza?**

Sopra una certa cifra chiedo al mio responsabile.
"""


def test_a_question_heading_stays_with_its_answer():
    blocks = passages(INTERVISTA)

    assert "**D. Come scegli il fornitore?**\nPer le cose ricorrenti ho una lista di nomi" in "\n".join(blocks)
    assert not any(block.strip() == "**D. Come scegli il fornitore?**" for block in blocks)


def test_the_passage_that_answers_comes_first_with_its_source():
    sources = [
        {"name": "a3_francesca_neri_acquisti.md", "participants": [], "content": INTERVISTA},
        {"name": "a1_laura_conti.md", "participants": ["Laura Conti"], "content": "Il fornitore lo sceglie Francesca."},
    ]

    found = ranked_passages(sources, "Francesca Neri come sceglie i fornitori", 3)

    assert found[0]["fonte"] == "a3_francesca_neri_acquisti.md"
    assert "lista di nomi" in found[0]["testo"]


def test_a_passage_without_any_word_of_the_question_is_left_out():
    sources = [{"name": "a3_francesca_neri_acquisti.md", "participants": [], "content": INTERVISTA}]

    found = ranked_passages(sources, "Francesca tempi di consegna", 5)

    # "Francesca" e' nel nome della fonte, ma nessun paragrafo parla di consegne:
    # la fonte giusta non basta a far entrare un paragrafo che non risponde.
    assert all("consegn" in item["testo"].lower() or "francesca" in item["testo"].lower() for item in found)
    assert not any("responsabile" in item["testo"] for item in found)


def test_an_empty_question_finds_nothing():
    assert ranked_passages([{"name": "x.md", "content": INTERVISTA}], "di la il", 5) == []


def test_the_process_specialist_can_search_the_sources():
    assert "search_process_sources" in {tool.name for tool in delegated_tools_by_scope["process"]}


def test_a_transcript_without_blank_lines_reaches_the_answer_far_into_the_source():
    # Una trascrizione va a capo senza righe vuote: la risposta a 30k caratteri
    # deve arrivare intera allo specialista, non restare oltre il taglio.
    chatter = "\n".join(f"Laura: riga di contesto numero {n} senza argomento." for n in range(700))
    transcript = f"{chatter}\nFrancesca: per i fornitori ricorrenti ho una lista di nomi.\n{chatter}"

    found = ranked_passages([{"name": "call.txt", "participants": [], "content": transcript}], "Francesca fornitori", 1)

    assert "lista di nomi" in found[0]["testo"]
    assert all(len(block) <= 1200 for block in passages(transcript))


def test_consecutive_headings_are_kept_together():
    blocks = passages(INTERVISTA)

    assert blocks[0].startswith("# Intervista a Francesca Neri, ufficio acquisti\n**D. Di cosa ti occupi?**")


def test_a_bold_one_line_answer_closes_its_question():
    blocks = passages("**D. Chi approva?**\n\n**Nessuno.**\n\n**D. Tempi?**\n\nDue giorni.")

    assert blocks == ["**D. Chi approva?**\n**Nessuno.**", "**D. Tempi?**\nDue giorni."]
