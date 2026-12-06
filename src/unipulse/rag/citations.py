import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

from unipulse.rag.contracts import (
    _CITATION_AUTHORITY,
    Answer,
    Chunk,
    Citation,
    ValidatedAnswer,
)

ABSTENTION = "Not specified in indexed circulars."
CITATION_RULE_VERSION = 2
_TAG = r"\[([A-Z0-9_-]{1,64}):p\.([1-9][0-9]{0,2})\]"
_SUFFIX = re.compile(r"(?P<body>.*?)\s*(?P<tags>" + _TAG + r"(?:\s*" + _TAG + r")*)$")
_TAGS = re.compile(_TAG)
_ABBREVIATION = re.compile(r"\b(?:Dr|Mr|Mrs|Ms|Prof|Sr|Jr|e\.g|i\.e)\.", re.IGNORECASE)
_TERMINAL = re.compile(r"[.!?。！？؟۔।॥…‼⁇⁈⁉։።]+")


@dataclass(frozen=True)
class CitationVerdict:
    valid: bool
    code: str
    citations: tuple[Citation, ...] = ()


def _masked(text: str) -> str:
    text = _ABBREVIATION.sub(lambda match: match[0].replace(".", " "), text)
    return re.sub(r"(?<=\d)\.(?=\d)", " ", text)


def _plain(sentence: str) -> bool:
    return bool(sentence) and not (
        any(character in sentence for character in "[]`<>*_\\|#")
        or re.match(r"^(?:[-+•‣–—●▪◦−]|\d+[.)])\s", sentence.lstrip())
        or any(
            unicodedata.category(c).startswith("C") or unicodedata.category(c) in ("Zl", "Zp")
            for c in sentence
        )
    )


def _one_sentence(sentence: str) -> bool:
    endings = tuple(_TERMINAL.finditer(_masked(sentence)))
    return _plain(sentence) and len(endings) == 1 and endings[0].end() == len(sentence)


def _source_sentences(chunk: Chunk) -> tuple[tuple[int, str], ...]:
    sentences: list[tuple[int, str]] = []
    start = 0
    for index, ending in enumerate(_TERMINAL.finditer(_masked(chunk.text))):
        sentence = chunk.text[start : ending.end()].strip()
        start = ending.end()
        # Overlapping chunks can begin inside a sentence. Never quote that fragment.
        if (index == 0 and chunk.ordinal > 0) or not _one_sentence(sentence):
            continue
        if ABSTENTION not in sentence:
            sentences.append((ending.end(), sentence))
    return tuple(sentences)


def noUncitedPolicyClaim(answer: str, retrieved: Sequence[Chunk]) -> CitationVerdict:
    """L1 sentence coverage and evidence membership, never semantic entailment."""
    if type(answer) is not str or not 1 <= len(answer) <= 4000:
        return CitationVerdict(False, "ANSWER_BOUNDS")
    if len(retrieved) > 8:
        return CitationVerdict(False, "CONTEXT_BOUNDS")
    if answer == ABSTENTION:
        return CitationVerdict(True, "ABSTAINED")
    if ABSTENTION in answer:
        return CitationVerdict(False, "PARTIAL_ABSTENTION")
    if any(
        (unicodedata.category(c).startswith("C") and c != "\n")
        or unicodedata.category(c) in ("Zl", "Zp")
        for c in answer
    ):
        return CitationVerdict(False, "CONTROL_CHARACTER")
    lines = [line for line in answer.split("\n") if line.strip()]
    if not 1 <= len(lines) <= 8:
        return CitationVerdict(False, "SENTENCE_BOUNDS")
    evidence: dict[tuple[str, int], list[Chunk]] = {}
    for chunk in retrieved:
        evidence.setdefault((chunk.doc_id, chunk.page), []).append(chunk)
    citations: dict[str, Citation] = {}
    for line in lines:
        match = _SUFFIX.fullmatch(line)
        if match is None or not _one_sentence(match["body"]):
            return CitationVerdict(False, "SENTENCE_GRAMMAR")
        for tag in _TAGS.finditer(match["tags"]):
            chunks = evidence.get((tag[1], int(tag[2])))
            if not chunks:
                return CitationVerdict(False, "UNRETRIEVED_CITATION")
            copied = False
            for chunk in chunks:
                sentences = _source_sentences(chunk)
                if not sentences:
                    continue
                copied = True
                excerpt = next(
                    (sentence for _, sentence in sentences if sentence == match["body"]),
                    sentences[0][1],
                )
                citations[chunk.chunk_id] = Citation(
                    doc_id=chunk.doc_id,
                    page=chunk.page,
                    chunk_id=chunk.chunk_id,
                    document_version=chunk.document_version,
                    title=chunk.title,
                    excerpt=excerpt,
                )
            if not copied:
                return CitationVerdict(False, "NO_COMPLETE_EXCERPT")
    return CitationVerdict(True, "CITED", tuple(citations.values()))


def validate_answer(answer: Answer, retrieved: Sequence[Chunk]) -> bool:
    verdict = noUncitedPolicyClaim(answer.text, retrieved)
    if not verdict.valid:
        return False
    if answer.mode == "abstained":
        return (
            answer.text == ABSTENTION
            and not answer.citations
            and answer.provider is None
            and answer.model is None
        )
    if answer.text == ABSTENTION or not answer.citations:
        return False
    expected = {citation.chunk_id: citation for citation in verdict.citations}
    sources = {chunk.chunk_id: chunk for chunk in retrieved}
    if len(answer.citations) != len(expected):
        return False
    if len({citation.chunk_id for citation in answer.citations}) != len(expected):
        return False
    for citation in answer.citations:
        canonical = expected.get(citation.chunk_id)
        if canonical is None or (
            citation.model_dump(exclude={"excerpt"}) != canonical.model_dump(exclude={"excerpt"})
            or citation.excerpt
            not in {sentence for _, sentence in _source_sentences(sources[citation.chunk_id])}
        ):
            return False
    if answer.mode == "generated":
        return answer.provider in ("gemini", "groq") and bool(answer.model)
    if answer.provider is not None or answer.model is not None:
        return False
    for line in answer.text.split("\n"):
        if not line.strip():
            continue
        match = _SUFFIX.fullmatch(line)
        if match is None:
            return False
        references = {(tag[1], int(tag[2])) for tag in _TAGS.finditer(match["tags"])}
        if not any(
            match["body"] == sentence
            for chunk in retrieved
            if (chunk.doc_id, chunk.page) in references
            for _, sentence in _source_sentences(chunk)
        ):
            return False
    return True


def seal_answer(
    answer: Answer, retrieved: Sequence[Chunk], *, cache_digest: str
) -> ValidatedAnswer:
    checked = Answer.model_validate(answer.model_dump())
    if not validate_answer(checked, retrieved):
        raise ValueError("CITATION_REJECTED")
    return ValidatedAnswer(checked, cache_digest, authority=_CITATION_AUTHORITY)


def extractive_answer(question: str, retrieved: Sequence[Chunk]) -> str:
    words = set(re.findall(r"\w+", question.casefold()))
    choices: list[tuple[int, int, int, str]] = []
    for position, chunk in enumerate(retrieved):
        for offset, sentence in _source_sentences(chunk):
            score = len(words.intersection(re.findall(r"\w+", sentence.casefold())))
            text = sentence + f" [{chunk.doc_id}:p.{chunk.page}]"
            choices.append((-score, position, offset, text))
    selected: list[str] = []
    for _, _, _, text in sorted(choices):
        if text in selected or len("\n".join([*selected, text])) > 4000:
            continue
        selected.append(text)
        if len(selected) == 8:
            break
    candidate = "\n".join(selected) if selected else ABSTENTION
    return candidate if noUncitedPolicyClaim(candidate, retrieved).valid else ABSTENTION
