"""Group scanned pages and evaluate an approved class marking guide."""

import re
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .barcodes import STUDENT_ID
from .grading import normalize
from .models import Page, Upload

QUESTION_ID = r"\d{1,3}(?:\([a-z0-9]{1,3}\)|[a-z])?(?:\([ivx]{1,5}\))?"
QUESTION = re.compile(
    rf"^(?:(?:q(?:uestion)?\s*)({QUESTION_ID})(?=[\s.:)\-]|$)\s*[.:)\-]?|"
    rf"({QUESTION_ID})\s*[.:)])(?:\s*)(.*)$", re.IGNORECASE | re.ASCII,
)
ID_HEADER = re.compile(
    r"(?:(?:student|barcode|booklet|main\s+(?:sheet|paper)|sheet)\s*(?:id|no\.?|number)?|id|number)"
    r"\s*[:#.-]?\s*([0-9]{1,24})", re.IGNORECASE,
)
PAGE_NUMBER = re.compile(r"(?:page|sheet|additional(?:\s+sheet)?)\s*[#:.-]?\s*([1-9][0-9]?)", re.IGNORECASE)
Mark = Annotated[Decimal, Field(ge=0, le=1000, max_digits=6, decimal_places=2)]
StudentID = Annotated[str, Field(pattern=r"^[0-9]{1,24}$")]


class Criterion(BaseModel):
    label: str = Field(min_length=1, max_length=240)
    marks: Mark


class Rule(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    id: str = Field(pattern=rf"^Q{QUESTION_ID}$")
    prompt: str = Field(default="", max_length=1000)
    kind: Literal["mcq", "exact", "rubric"]
    marks: Mark
    accepted: list[Annotated[str, Field(min_length=1, max_length=240)]] = Field(default_factory=list, max_length=25)
    criteria: list[Criterion] = Field(default_factory=list, max_length=30)

    @model_validator(mode="after")
    def check_rule(self):
        if self.marks <= 0:
            raise ValueError("Question marks must be greater than zero.")
        if self.kind == "rubric":
            if not self.criteria or any(not line.label.strip() or line.marks <= 0 for line in self.criteria):
                raise ValueError("Add a description and positive marks for every criterion.")
            if sum(line.marks for line in self.criteria) != self.marks or self.accepted:
                raise ValueError("Criterion marks must add up to the question maximum.")
        elif not self.accepted or self.criteria or any(not normalize(value) for value in self.accepted):
            raise ValueError("Add at least one accepted answer for this question.")
        elif self.kind == "mcq" and any(not re.fullmatch("[a-h]", normalize(value)) for value in self.accepted):
            raise ValueError("Enter MCQ options as single letters A–H.")
        return self


class RubricUpdate(BaseModel):
    revision: int = Field(ge=0)
    questions: list[Rule] = Field(min_length=1, max_length=150)

    @model_validator(mode="after")
    def check_ids(self):
        if len({question.id for question in self.questions}) != len(self.questions):
            raise ValueError("Each question must have a unique number.")
        return self


class Assignment(BaseModel):
    student_id: StudentID
    role: Literal["main", "additional"]


class AssignmentUpdate(BaseModel):
    revision: int = Field(ge=0)
    assignment: Assignment | None


class MarkUpdate(BaseModel):
    source: str = Field(pattern=r"^class:[a-f0-9]{64}$")
    revision: int = Field(ge=0)
    question_id: str
    status: Literal["reviewed", "blank", "pending"]
    answer: str = Field(default="", max_length=4000)
    page_key: str | None = Field(default=None, max_length=70)
    region: int | None = Field(default=None, ge=0)
    criterion_marks: list[Mark] = Field(default_factory=list, max_length=30)


@dataclass(frozen=True)
class Scan:
    upload: Upload
    page: Page

    @property
    def key(self) -> str:
        return f"{self.upload.id}:{self.page.number}:{self.page.attempt}"

    @property
    def header(self) -> list[str]:
        return [region["text"].strip() for region in self.page.regions if region["bbox"][1] <= 0.25]


def group_scans(scans: list[Scan], overrides: dict) -> tuple[dict[str, list[Scan]], dict[str, str]]:
    mains: dict[str, list[Scan]] = defaultdict(list)
    additional: list[Scan] = []
    issues: dict[str, str] = {}
    for scan in scans:
        override = overrides.get(scan.key)
        if override is not None:
            if override["role"] == "main":
                mains[override["student_id"]].append(scan)
            else:
                additional.append(scan)
        elif len(scan.page.barcodes) == 1:
            mains[scan.page.barcodes[0]].append(scan)
        elif scan.page.barcodes:
            issues[scan.key] = "More than one barcode was read."
        else:
            additional.append(scan)

    groups = {}
    for student, papers in mains.items():
        if len(papers) == 1:
            groups[student] = papers.copy()
        else:
            for scan in papers:
                issues[scan.key] = f"Multiple main sheets use number {student}."

    for scan in additional:
        override = overrides.get(scan.key)
        if override is not None:
            candidates = {override["student_id"]}
        else:
            header = scan.header
            candidates = {match[1] for text in header if (match := ID_HEADER.fullmatch(text))}
            # OCR may split a printed label and its handwritten number into two regions.
            for label, number in zip(header, header[1:]):
                if STUDENT_ID.fullmatch(number) and ID_HEADER.fullmatch(f"{label} {number}"):
                    candidates.add(number)
            # Standalone numbers only count when they match a decoded main barcode.
            candidates.update(text for text in header if len(text) >= 4 and text in mains)
        if len(candidates) == 1:
            student = next(iter(candidates))
            if student in groups:
                groups[student].append(scan)
                continue
            issues[scan.key] = f"No unique main sheet for number {student}."
        elif candidates:
            issues[scan.key] = "The header contains conflicting sheet numbers."
        else:
            issues[scan.key] = "Read the number on the page and assign it to a student."

    # Main always comes first. Apply printed page numbers only when every extra page
    # has a unique sequence number. Otherwise preserve the original scan order.
    for papers in groups.values():
        extras = papers[1:]
        sequences = [
            next((int(match[1]) for text in scan.header if (match := PAGE_NUMBER.fullmatch(text))), None)
            for scan in extras
        ]
        if all(value is not None for value in sequences) and len(set(sequences)) == len(extras):
            papers[1:] = [scan for _, scan in sorted(zip(sequences, extras), key=lambda entry: entry[0])]
    return groups, issues


def question_line(text: str) -> tuple[str, str] | None:
    match = QUESTION.fullmatch(text.strip())
    if match:
        return f"Q{(match[1] or match[2]).lower()}", match[3]
    return None


def rubric_suggestions(paper_text: str, guide_text: str) -> list[dict]:
    prompts = dict(item for line in paper_text.splitlines() if (item := question_line(line)))
    rules = {}
    for line in guide_text.splitlines():
        parts = [part.strip() for part in line.split("|", 3)]
        if len(parts) != 4:
            continue
        number, kind, marks, values = parts
        question = question_line(number if number.lower().startswith("q") else f"Q{number}")
        if not question:
            continue
        id_, _ = question
        kind = kind.lower()
        tokens = [value.strip() for value in values.split(";") if value.strip()]
        try:
            criteria = [
                Criterion(marks=value.split(":", 1)[0].strip(), label=value.split(":", 1)[1].strip())
                for value in tokens
            ] if kind == "rubric" else []
            rules[id_] = Rule(
                id=id_, prompt=prompts.get(id_, ""), kind=kind, marks=marks,
                accepted=[] if kind == "rubric" else tokens, criteria=criteria,
            ).model_dump(mode="json")
        except (ValueError, IndexError):
            continue
    return list(rules.values())


def matches(papers: list[Scan]) -> dict[str, list[list[dict]]]:
    grouped: dict[str, list[list[dict]]] = defaultdict(list)
    for scan in papers:
        # A continuation without a question label has no reliable boundary.
        block = None
        for region_index, region in enumerate(scan.page.regions):
            text = region["text"].strip()
            marker = question_line(text)
            if marker:
                id_, text = marker
                block = []
                grouped[id_].append(block)
            elif ID_HEADER.fullmatch(text) or PAGE_NUMBER.fullmatch(text):
                continue
            if block is not None and text:
                block.append({
                    "page_key": scan.key, "region": region_index, "answer": text,
                    "flagged": bool(scan.page.flags),
                })
    return grouped


def score_objective(rule: Rule, answer: str) -> Decimal | None:
    text = normalize(answer)
    if rule.kind == "mcq":
        found = re.fullmatch(r"([a-h])[:)]?|\(([a-h])\)", text)
        if not found:
            return None
        text = found[1] or found[2]
    if not text:
        return None
    return rule.marks if text in {normalize(value) for value in rule.accepted} else Decimal(0)


def evaluate(rules: list[Rule], papers: list[Scan], decisions: dict) -> list[dict]:
    candidates = matches(papers)
    results = []
    for rule in rules:
        blocks = candidates.get(rule.id, [])
        lines = [line for block in blocks for line in block]
        single = len(blocks) == 1 and len(lines) == 1
        suggested = lines[0] if lines else {}
        answer = " ".join(line["answer"] for line in lines)[:4000]
        decision = decisions.get(rule.id)
        if decision is not None:
            results.append({**rule.model_dump(mode="json"), **decision, "candidates": lines})
            continue
        mark = score_objective(rule, answer) if single and not suggested["flagged"] and rule.kind != "rubric" else None
        # A mismatch may reflect unreadable handwriting or a mistaken OCR transcription.
        if mark == 0:
            mark = None
        results.append({
            **rule.model_dump(mode="json"),
            "status": "suggested" if mark is not None else "pending",
            "answer": answer, "page_key": suggested.get("page_key"), "region": suggested.get("region"),
            "mark": str(mark) if mark is not None else None, "criterion_marks": [], "candidates": lines,
        })
    return results


def reviewed_mark(rule: Rule, review: MarkUpdate) -> Decimal | None:
    if review.status == "pending":
        return None
    if review.status == "blank":
        return Decimal(0)
    if rule.kind != "rubric":
        mark = score_objective(rule, review.answer)
        if mark is None:
            raise ValueError("Enter one choice letter or a complete answer before saving.")
        return mark
    if len(review.criterion_marks) != len(rule.criteria) or any(
        value > criterion.marks for value, criterion in zip(review.criterion_marks, rule.criteria)
    ):
        raise ValueError("Enter marks within the limit for every criterion.")
    return sum(review.criterion_marks, Decimal(0))


def totals(results: list[dict]) -> dict:
    return {
        "allocated": str(sum((Decimal(item["mark"]) for item in results if item["mark"] is not None), Decimal(0))),
        "maximum": str(sum((Decimal(item["marks"]) for item in results), Decimal(0))),
        "pending": sum(item["status"] == "pending" for item in results),
        "suggested": sum(item["status"] == "suggested" for item in results),
    }
