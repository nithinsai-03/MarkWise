"""Question matching and scoring for the versioned synthetic Science key."""

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


@dataclass(frozen=True)
class Question:
    id: str
    kind: Literal["mcq", "fill_blank"]
    prompt: str
    accepted: tuple[str, ...]
    options: tuple[str, ...] = ()
    points: int = 1


KEY_VERSION = "science-sample-v1"
QUESTIONS = (
    Question(
        "Q1", "mcq", "Which process allows plants to make their own food?", ("B",),
        ("Respiration", "Photosynthesis", "Transpiration", "Germination"),
    ),
    Question("Q2", "fill_blank", "The green pigment that absorbs light in leaves is ____.", ("Chlorophyll",)),
)
QUESTION_MARKER = re.compile(r"^(?:question\s+|q\s*)(\d+)(?=\s|[.):\-]|$)\s*[.):\-]?\s*(.*)$", re.IGNORECASE)
OPTION_PREFIX = re.compile(r"^\(([a-d])\)\s*(.*)$|^([a-d])[.):]\s*(.*)$")


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    page: int = Field(ge=1)
    region: int | None = Field(default=None, ge=0)


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["pending", "confirmed", "blank"]
    answer: str = Field(default="", max_length=500)
    evidence: Evidence | None = None


class SaveReview(Review):
    question_id: str = Field(max_length=8)
    source_version: str = Field(max_length=160)
    revision: int = Field(ge=0)


def suggested_matches(pages: dict[int, list[dict]]) -> dict[str, list[list[tuple[Evidence, str]]]]:
    """Find candidates within each explicit question block on a single page."""
    matches: dict[str, list[list[tuple[Evidence, str]]]] = {}
    for number, regions in pages.items():
        current: list[tuple[Evidence, str]] | None = None
        for index, region in enumerate(regions):
            text = region["text"].strip()
            marker = QUESTION_MARKER.fullmatch(text)
            if marker:
                question = f"Q{int(marker[1])}"
                current = []
                matches.setdefault(question, []).append(current)
                text = marker[2]
            if current is not None and text:
                current.append((Evidence(page=number, region=index), text))
    return matches


def suggest(blocks: list[list[tuple[Evidence, str]]]) -> tuple[str, Evidence | None, str]:
    if len(blocks) == 1 and len(blocks[0]) == 1:
        evidence, answer = blocks[0][0]
        return answer, evidence, "Check this suggested match against the scan."
    if any(blocks):
        return "", None, "More than one line or question label was found. Select the matching line."
    return "", None, "No answer was matched. Select evidence from the scan or confirm the answer is blank."


def normalize(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split()).rstrip(".").strip()


def choice(question: Question, answer: str) -> str | None:
    """Return a single option only if its label and accompanying text agree."""
    answer = normalize(answer)
    options = {chr(97 + index): normalize(option) for index, option in enumerate(question.options)}
    if answer in options:
        return answer
    for label, text in options.items():
        if answer == text:
            return label
    prefix = OPTION_PREFIX.fullmatch(answer)
    if prefix:
        label, text = (prefix[1], prefix[2]) if prefix[1] else (prefix[3], prefix[4])
        if not text or text == options[label]:
            return label
    return None


def award(question: Question, review: Review) -> int | None:
    if review.status == "pending":
        return None
    if review.status == "blank":
        return 0
    normalized = choice(question, review.answer) if question.kind == "mcq" else normalize(review.answer)
    if not normalized:
        raise ValueError("Enter one valid choice (A, B, C, or D)." if question.kind == "mcq" else "Enter the answer from the scan.")
    return question.points if normalized in {normalize(answer) for answer in question.accepted} else 0
