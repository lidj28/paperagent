import json
from unittest.mock import patch

import pytest

from src.models.contracts import ConfidenceSource
from src.models.document import ParsedDocument
from src.models.paper import Paper, PaperSource


class FakeLLM:
    def __init__(self, response: str):
        self.response = response
        self.generate_called = 0
        self.analyze_called = 0

    async def generate(self, **kwargs):
        self.generate_called += 1
        return self.response

    async def analyze_pdf(self, **kwargs):
        self.analyze_called += 1
        return self.response


def _make_paper() -> Paper:
    return Paper(
        id="arxiv:0000.00000",
        title="Test Paper",
        authors=["A. Author"],
        abstract="Test abstract.",
        source=PaperSource.ARXIV,
        source_id="0000.00000",
    )


def _make_reader(fake_llm: FakeLLM):
    with patch("src.agents.reader.get_llm_service", return_value=fake_llm):
        from src.agents.reader import ReaderAgent

        reader = ReaderAgent()
        reader._memory_system = None
        reader._memory_system_v2 = None
        return reader


def test_parse_experiments_non_dict_returns_none():
    fake_llm = FakeLLM("{}")
    reader = _make_reader(fake_llm)

    assert reader._parse_experiments("not-a-dict") is None
    assert reader._parse_experiments(["list"]) is None


def test_parse_claims_normalizes_confidence():
    fake_llm = FakeLLM("{}")
    reader = _make_reader(fake_llm)

    claims = [
        {"claim": "c1", "confidence": "[EXPLICIT]"},
        {"claim": "c2", "confidence": "INFERRED"},
        "text claim [UNCERTAIN]",
    ]

    parsed = reader._parse_claims(claims)
    assert parsed[0].confidence == ConfidenceSource.EXPLICIT
    assert parsed[1].confidence == ConfidenceSource.INFERRED
    assert parsed[2].confidence == ConfidenceSource.UNCERTAIN


@pytest.mark.asyncio
async def test_read_to_note_inserts_placeholder_contribution():
    response = json.dumps({
        "problem_statement": "Problem.",
        "contributions": [],
        "methodology": {
            "name": "Method",
            "description": "Description",
            "components": [],
            "novelty_claims": [],
        },
        "experiments": {},
        "improvements": [],
        "limitations": [],
        "future_work": [],
        "key_references": [],
        "compared_methods": [],
        "code_available": False,
        "data_available": False,
        "confidence": 0.5,
        "notes": [],
    })
    fake_llm = FakeLLM(response)
    reader = _make_reader(fake_llm)

    note = await reader.read_to_note(_make_paper())

    assert len(note.main_contributions) == 1
    assert note.main_contributions[0].confidence == ConfidenceSource.UNCERTAIN


@pytest.mark.asyncio
async def test_read_structured_pdf_to_note_uses_generate(tmp_path):
    response = json.dumps({
        "problem_statement": "Problem.",
        "contributions": ["Contribution 1"],
        "methodology": {
            "name": "Method",
            "description": "Description",
            "components": [],
            "novelty_claims": [],
        },
        "experiments": {},
        "improvements": [],
        "limitations": [],
        "future_work": [],
        "key_references": [],
        "compared_methods": [],
        "code_available": False,
        "data_available": False,
        "confidence": 0.9,
        "notes": [],
    })
    fake_llm = FakeLLM(response)
    reader = _make_reader(fake_llm)

    pdf_path = tmp_path / "paper.pdf"
    pdf_path.write_bytes(b"")

    parsed_doc = ParsedDocument(
        paragraphs=["Parsed content."],
        parse_success=True,
    )

    class FakePDFSpecialist:
        async def parse_pdf_structured(self, **kwargs):
            return parsed_doc

    with patch("src.agents.pdf_specialist.PDFSpecialist", FakePDFSpecialist):
        note = await reader.read_structured_pdf_to_note(_make_paper(), str(pdf_path))

    assert fake_llm.generate_called == 1
    assert note.main_contributions
