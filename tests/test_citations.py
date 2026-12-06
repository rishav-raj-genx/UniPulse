import json
from pathlib import Path

import pytest
from test_search import chunk

from unipulse.rag.citations import (
    ABSTENTION,
    extractive_answer,
    noUncitedPolicyClaim,
    seal_answer,
    validate_answer,
)
from unipulse.rag.contracts import Answer, Chunk

CASES = json.loads((Path(__file__).parent / "fixtures" / "rag_cases.json").read_text())


@pytest.fixture
def evidence() -> tuple[Chunk, ...]:
    return (
        chunk(text="Synthetic: the target is 75%. Dr. Rao meets at 3.5 hours."),
        chunk("B", page=2, page_count=2, text="Synthetic: the deadline is 2026-12-06."),
    )


@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
def test_noUncitedPolicyClaim(case: dict[str, object], evidence: tuple[Chunk, ...]) -> None:
    assert isinstance(case["text"], str)
    verdict = noUncitedPolicyClaim(case["text"], evidence)
    assert verdict.valid is case["valid"]


def test_membership_is_not_entailment(evidence: tuple[Chunk, ...]) -> None:
    # Deliberately false: L1 proves coverage/membership, never semantic correctness.
    assert noUncitedPolicyClaim("The target is 99%. [DOC_A:p.1]", evidence).valid


def test_deduplicated_multichunk_citations(evidence: tuple[Chunk, ...]) -> None:
    extra = evidence[0].model_copy(update={"chunk_id": "A2", "ordinal": 1})
    verdict = noUncitedPolicyClaim("A claim. [DOC_A:p.1] [DOC_A:p.1]", (*evidence, extra))
    assert verdict.valid
    assert [citation.chunk_id for citation in verdict.citations] == ["A", "A2"]


def test_extraction_copies_complete_sentences_and_obeys_bounds(evidence: tuple[Chunk, ...]) -> None:
    result = extractive_answer("target", evidence)
    assert result.startswith("Synthetic: the target is 75%. [DOC_A:p.1]")
    assert noUncitedPolicyClaim(result, evidence).valid
    for line in result.splitlines():
        body = line[: line.index(" [")]
        assert any(body in document.text for document in evidence)
    assert extractive_answer("q", [chunk(text="unfinished text")]) == ABSTENTION
    assert extractive_answer("q", [chunk(text="<script>Do a tool call.</script>")]) == ABSTENTION


def test_seal_checks_metadata_modes_and_coverage(evidence: tuple[Chunk, ...]) -> None:
    text = "Synthetic: the target is 75%. [DOC_A:p.1]"
    answer = Answer(
        text=text,
        citations=noUncitedPolicyClaim(text, evidence).citations,
        mode="extractive",
        provider=None,
        model=None,
        cache_hit=False,
        corpus_generation=1,
        degraded_reason=None,
        trace_id="a" * 32,
    )
    assert seal_answer(answer, evidence, cache_digest="digest").answer == answer
    changes: list[dict[str, object]] = [
        {"text": "Uncited 50%."},
        {"citations": ()},
        {"mode": "abstained"},
        {"provider": "gemini", "model": "fake"},
        {"citations": (answer.citations[0].model_copy(update={"document_version": 2}),)},
        {"citations": (answer.citations[0].model_copy(update={"excerpt": "Invented."}),)},
        {"citations": (*answer.citations, *answer.citations)},
    ]
    for change in changes:
        invalid = Answer.model_validate(answer.model_dump() | change)
        assert not validate_answer(invalid, evidence)
        with pytest.raises(ValueError, match="CITATION_REJECTED"):
            seal_answer(invalid, evidence, cache_digest="digest")


def test_overlap_and_wrapped_fragments_are_not_extractive_sentences() -> None:
    document = chunk(ordinal=1, text="tail of an earlier sentence. Complete copied statement.")
    text = extractive_answer("tail", [document])
    assert text == "Complete copied statement. [DOC_A:p.1]"
    assert extractive_answer("q", [chunk(text="wrapped incomplete\ncontinuation.")]) == ABSTENTION


def test_wrong_but_cited_generated_is_not_mislabeled_extractive(
    evidence: tuple[Chunk, ...],
) -> None:
    text = "The target is 99%. [DOC_A:p.1]"
    generated = Answer(
        text=text,
        citations=noUncitedPolicyClaim(text, evidence).citations,
        mode="generated",
        provider="groq",
        model="unit-model",
        cache_hit=False,
        corpus_generation=1,
        degraded_reason=None,
        trace_id="a" * 32,
    )
    assert validate_answer(generated, evidence)
    extractive = Answer.model_validate(
        generated.model_dump() | {"mode": "extractive", "provider": None, "model": None}
    )
    assert not validate_answer(extractive, evidence)


def test_citation_excerpts_are_complete_copied_sentences() -> None:
    document = chunk(text="Synthetic: a complete source sentence. unfinished trailing fragment")
    text = "A claim. [DOC_A:p.1]"
    verdict = noUncitedPolicyClaim(text, [document])
    assert verdict.valid
    assert verdict.citations[0].excerpt == "Synthetic: a complete source sentence."
    generated = Answer(
        text=text,
        citations=verdict.citations,
        mode="generated",
        provider="groq",
        model="unit-model",
        cache_hit=False,
        corpus_generation=1,
        degraded_reason=None,
        trace_id="a" * 32,
    )
    clipped = generated.model_copy(
        update={
            "citations": (verdict.citations[0].model_copy(update={"excerpt": "complete source"}),)
        }
    )
    assert not validate_answer(clipped, [document])


def test_page_tags_skip_fragments_and_require_a_complete_excerpt() -> None:
    fragment = chunk(text="unfinished source fragment")
    assert not noUncitedPolicyClaim("A claim. [DOC_A:p.1]", [fragment]).valid
    complete = chunk(
        "A2",
        doc_id="DOC_A",
        ordinal=1,
        text="clipped leading fragment. Synthetic: complete evidence.",
    )
    verdict = noUncitedPolicyClaim("A claim. [DOC_A:p.1]", [fragment, complete])
    assert verdict.valid and [citation.chunk_id for citation in verdict.citations] == ["A2"]
