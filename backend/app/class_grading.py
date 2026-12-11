"""Group scanned pages and evaluate an approved class marking guide."""

import re
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .grouping import ADMISSION, ID_HEADER, PAGE_NUMBER, Scan, group_scans
from .grading import normalize
from .keyword_matching import VISUAL, matching_phrase
from .semantic import SemanticGrader, Support

QUESTION_ID = r"\d{1,3}(?:\([a-z0-9]{1,3}\)|[a-z])?(?:\([ivx]{1,5}\))?"
QUESTION = re.compile(
    rf"^(?:(?:q(?:uestion)?\s*)({QUESTION_ID})(?=[\s.:)\-]|$)\s*[.:)\-]?|"
    rf"({QUESTION_ID})\s*[.:)])(?:\s*)(.*)$", re.IGNORECASE | re.ASCII,
)
Mark = Annotated[Decimal, Field(ge=0, le=1000, max_digits=6, decimal_places=2)]
StudentID = Annotated[str, Field(pattern=rf"^{ADMISSION}$")]


class Criterion(BaseModel):
    label: str = Field(min_length=1, max_length=240)
    marks: Mark
    keywords: list[Annotated[str, Field(min_length=1, max_length=240)]] | None = Field(default=None, max_length=12)
    model_answer: str | None = Field(default=None, max_length=1000)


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
    page_number: int | None = Field(default=None, ge=1, le=999)
    student_name: str | None = Field(default=None, max_length=160)

    @model_validator(mode="after")
    def validate_position(self):
        if self.page_number is not None and (self.page_number == 1) != (self.role == "main"):
            raise ValueError("The first sheet must be page 1.")
        return self


class AssignmentUpdate(BaseModel):
    revision: int = Field(ge=0)
    assignment: Assignment | None
    exclude: bool = False


class MarkUpdate(BaseModel):
    source: str = Field(pattern=r"^class:[a-f0-9]{64}$")
    revision: int = Field(ge=0)
    question_id: str
    status: Literal["reviewed", "blank", "pending"]
    answer: str = Field(default="", max_length=4000)
    page_key: str | None = Field(default=None, max_length=70)
    region: int | None = Field(default=None, ge=0)
    note: str = Field(default="", max_length=600)
    criterion_marks: list[Mark] = Field(default_factory=list, max_length=30)


def question_line(text: str) -> tuple[str, str] | None:
    match = QUESTION.fullmatch(text.strip())
    if match:
        return f"Q{(match[1] or match[2]).lower()}", match[3]
    return None


PAPER_BOUNDARY = re.compile(
    r"^(?:section\s+\w+\b.*|all the best[!.]?|(?:page\s*)?\d+\s*(?:/|of)\s*\d+)$", re.I,
)


def question_prompts(text: str, question_ids: set[str] | None = None) -> dict[str, str]:
    prompts: dict[str, list[str]] = {}
    active = None
    for line in map(str.strip, text.splitlines()):
        if not line or PAPER_BOUNDARY.fullmatch(line):
            active = None
        elif marker := answer_marker(line, active or "", question_ids or set()):
            active, prompt = marker
            prompts[active] = [prompt]
        elif active:
            prompts[active].append(line)
    return {question: " ".join(lines).strip()[:1000] for question, lines in prompts.items()}


GUIDE_RULE = re.compile(r"^Q?\d[^|]*\|\s*(?:mcq|exact|rubric)\s*\|", re.I)
GUIDE_AWARD = re.compile(r"^Award\s+(\d+(?:\.\d+)?)\s+marks?\s+for:\s*(.*)$", re.I)
GUIDE_HEADING = re.compile(r"^(Q\d+)\s*/", re.I)


def guide_wording(text: str) -> tuple[list[str], dict]:
    detailed: dict = defaultdict(list)
    question = None
    active = None
    for line in map(str.strip, text.splitlines()):
        if heading := GUIDE_HEADING.match(line):
            question = heading[1].upper()
            active = None
        elif question and (award := GUIDE_AWARD.fullmatch(line)):
            active = [Decimal(award[1]), award[2]]
            detailed[question].append(active)
        elif GUIDE_RULE.match(line):
            active = None
        elif not line or line.startswith(("Section ", "MarkWise import", "Accept ", "Upload ")):
            active = None
        elif active is not None:
            active[1] += " " + line
    # The structured section can wrap even in digital PDFs. Ignore prose before
    # the first rule and stop at a separate paragraph after the last rule.
    rows = []
    continuing = False
    for line in map(str.strip, text.splitlines()):
        if GUIDE_RULE.match(line):
            rows.append(line)
            continuing = True
        elif line and continuing:
            rows[-1] += " " + line
        else:
            continuing = False
    return rows, detailed


def rubric_suggestions(paper_text: str, guide_text: str) -> list[dict]:
    rows, detailed = guide_wording(guide_text)
    ids = {row.split("|", 1)[0].strip().lower().removeprefix("q") for row in rows}
    prompts = question_prompts(paper_text, {"Q" + value for value in ids})
    rules = {}
    for line in rows:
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
            criteria = []
            if kind == "rubric":
                for token in tokens:
                    credit, label = token.split(":", 1)
                    description, arrow, phrases = label.partition("=>")
                    criteria.append(Criterion(
                        marks=credit.strip(), label=description.strip(),
                        keywords=[phrase.strip() for phrase in phrases.split("|") if phrase.strip()]
                        if arrow and phrases.strip().lower() != "manual" else ([] if arrow else None),
                    ))
                explanations = detailed[id_]
                if [criterion.marks for criterion in criteria] == [row[0] for row in explanations]:
                    for criterion, (_, wording) in zip(criteria, explanations):
                        criterion.model_answer = wording[:1000]
            rules[id_] = Rule(
                id=id_, prompt=prompts.get(id_, ""), kind=kind, marks=marks,
                accepted=[] if kind == "rubric" else tokens, criteria=criteria,
            ).model_dump(mode="json", exclude_none=True)
        except ValueError:
            continue
    return list(rules.values())


SUBPART = re.compile(r"^\(([a-z0-9]{1,3})\)(?:[.:])?\s*(.*)$", re.I)
CONTINUED = re.compile(r"^(?:\(?continued\b\)?|cont[’']?d\b)\s*[.:-]?\s*", re.I)
SCAN_HEADER = re.compile(r"^(?:student(?:'s)? name|name|admission (?:no|number)|student id|barcode|additional (?:answer )?sheet)\b", re.I)


def answer_marker(text: str, parent: str, known: set[str]):
    corrected = re.sub(r"^Q([SIB])(?=[.:)])", lambda m: "Q" + {"S": "5", "I": "1", "B": "8"}[m[1].upper()],
                       text, flags=re.I)
    if re.match(r"^\d+\.\d", corrected):
        return None  # A decimal value at the start of a line.
    marker = question_line(corrected)
    if marker:
        parent, text = marker
    part = SUBPART.fullmatch(text)
    if part and parent:
        root = re.match(r"Q\d+", parent)[0]
        base = parent.rsplit("(", 1)[0] if parent.count("(") > 1 else parent
        for prefix in (base, root):
            candidate = f"{prefix}({part[1].lower()})"
            if candidate in known:
                return candidate, part[2]
    return marker


def matches(papers: list[Scan], rules: dict[str, Rule]) -> dict[str, list[list[dict]]]:
    grouped: dict[str, list[list[dict]]] = defaultdict(list)
    known = set(rules)
    active = ""
    label_confidence = 1.0
    block = None
    for booklet_page, scan in enumerate(papers, 1):
        previous = block
        block = None
        leading = True
        for region_index, region in enumerate(scan.page.regions):
            text = region["text"].strip()
            x, y, _, _ = region["bbox"]
            if not text or PAGE_NUMBER.fullmatch(text) or ID_HEADER.fullmatch(text):
                continue
            if y < .25 and (SCAN_HEADER.match(text) or text in scan.identity.ids | scan.identity.names):
                continue
            if y >= .95 and re.match(r"^Practice sample[, ]", text, re.I):
                continue

            marker = answer_marker(text, active, known)
            if marker:
                question, text = marker
                if leading and previous and question == active and CONTINUED.match(text):
                    block = previous
                    text = CONTINUED.sub("", text, count=1)
                else:
                    block = []
                    grouped[question].append(block)
                active = question
                label_confidence = region.get("confidence", 1)
            elif leading and previous:
                last = previous[-1]
                explicit = CONTINUED.match(text)
                left, top, _, height = last["bbox"]
                near_page_break = (top + height >= .80 and y <= .35 and abs(left - x) <= .15
                                   and not last["flagged"] and not scan.page.flags and last["confidence"] >= .85
                                   and region.get("confidence", 1) >= .85
                                   and (text[:1].islower() or not last["answer"].endswith((".", "!", "?"))))
                if active in rules and rules[active].kind == "rubric" and (explicit or near_page_break):
                    block = previous
                    if explicit:
                        text = text[explicit.end():]
                else:
                    last["possible_continuation"] = True
            leading = False
            if block is not None and text:
                block.append({
                    "page_key": scan.key, "region": region_index, "answer": text,
                    "flagged": bool(scan.page.flags), "bbox": region["bbox"], "booklet_page": booklet_page,
                    "confidence": min(label_confidence, region.get("confidence", 1)),
                })
        if block is None:
            active = ""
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


NUMERIC_MARK = re.compile(r"\b\d+(?:\.\d+)?\b")
CONTEXTUAL_MARK = re.compile(r"\b(examples?|any (?:two|three|four)|labelled|diagram)\b|e\.g\.", re.I)
DRAWING_MARK = re.compile(r"\b(draw|diagram|sketch|labels?|labelled|labeled)\b", re.I)
SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")
CALCULATION = re.compile(r"\d|[=×÷½²³]|\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|hundred|thousand|half|squared|cubed)\b", re.I)


def visual_mark(label: str) -> bool:
    return bool(DRAWING_MARK.search(label) or (
        VISUAL.search(label) and "=" not in label and len(label.split()) < 4
    ))


@dataclass(frozen=True)
class WrittenScore:
    mark: Decimal | None
    detail: str


def written_criteria(rule: Rule) -> list[tuple[int, Criterion]]:
    return [(index, part) for index, part in enumerate(rule.criteria)
            if part.keywords != [] and not visual_mark(part.label)]


def statement_alternatives(wording: str) -> list[str]:
    # If the teacher accepts either point, test each separately rather than
    # demanding that the student's answer support the conjunction.
    if "(either point)" in wording.casefold():
        alternative = re.fullmatch(r"(.+?) have (.+?) and (.+?);.+\(either point\)\.?$", wording, re.I)
        if alternative:
            subject, first, second = alternative.groups()
            return [f"{subject} have {first}.", f"{subject} {second}."]
    return [wording]


def semantic_credit(expected: list[str], predictions: dict[str, list[Support]], answer: str) -> tuple[str, str | None]:
    if not expected or not predictions:
        return "unclear", None
    for wording in expected:
        required = set(NUMERIC_MARK.findall(wording))
        if any(p.entailment >= .965 for p in predictions.get(wording, [])) and required <= set(NUMERIC_MARK.findall(answer)):
            return "supported", f'The answer expresses the guide’s point “{wording.rstrip(".")}” in different words.'
    if not CALCULATION.search(answer) and all(predictions.get(text) and CALCULATION.search(text) for text in expected):
        return "absent", f'The answer omits the calculation or value “{expected[0].rstrip(".")}”.'
    # Omit zero when a potentially correct reading survives or the guide invites
    # arbitrary examples or alternative calculations.
    if all(predictions.get(text) and all(p.entailment <= .14 for p in predictions[text]) and
           not CONTEXTUAL_MARK.search(text) and "(either point)" not in text.casefold() and
           (not NUMERIC_MARK.search(text) or not NUMERIC_MARK.search(answer))
           for text in expected):
        return "absent", f'The answer leaves out the guide’s point “{expected[0].rstrip(".")}”.'
    return "unclear", None


def criterion_suggestions(rule: Rule, answer: str, reliable: bool, clear_text: list[str],
                          grader: SemanticGrader | None, complete: bool, prose: str,
                          primary_scores: dict[int, WrittenScore]) -> list[dict]:
    reasons = []
    expected_by_part = [
        item.keywords if item.keywords is not None else ([item.model_answer] if item.model_answer else [])
        for item in rule.criteria
    ]
    references = list(dict.fromkeys(
        variant for index, (item, phrases) in enumerate(zip(rule.criteria, expected_by_part))
        if index not in primary_scores and not visual_mark(item.label)
        for text in phrases for variant in statement_alternatives(text)
    ))
    predictions: dict[str, list[Support]] = defaultdict(list)
    if grader and complete and references and prose:
        passages = list(dict.fromkeys([prose, *SENTENCE_END.split(prose)]))
        # Assess both the full answer and its individual sentences. If the
        # full answer had to be truncated, absence cannot be established.
        for index, passage in enumerate(passages[:13]):
            for wording, score in grader.compare(passage, references).items():
                if index == 0 or wording in predictions:
                    predictions[wording].append(score)
        if len(passages) > 13:
            predictions = {text: [score for score in scores if score.entailment >= .965]
                           for text, scores in predictions.items()}
    for index, (item, expected) in enumerate(zip(rule.criteria, expected_by_part)):
        if (score := primary_scores.get(index)) is not None:
            reasons.append({"label": item.label, "maximum": str(item.marks),
                            "mark": str(score.mark) if score.mark is not None else None,
                            "detail": score.detail, "automatic": score.mark is not None,
                            "expected": expected, "model": "Qwen"})
            continue
        manual = not expected or visual_mark(item.label)
        explicit = item.keywords is not None
        clear_match = next((phrase for text in clear_text
                            if (phrase := matching_phrase(text, expected, explicit=explicit))), None) if not manual else None
        found = clear_match or (matching_phrase(answer, expected, explicit=explicit) if reliable and not manual else None)
        alternatives = [variant for text in expected for variant in statement_alternatives(text)]
        judgement, explanation = ("unclear", None) if manual else semantic_credit(alternatives, predictions, prose)
        if judgement == "absent" and alternatives != expected:
            judgement = "unclear"
        model = "DeBERTa" if judgement in {"supported", "absent"} and not clear_match else None
        if clear_match:
            judgement, explanation = "supported", f'Matches “{clear_match}” from the marking guide.'
        if judgement in {"supported", "absent"}:
            amount = str(item.marks if judgement == "supported" else Decimal(0))
            detail = explanation
        elif found:
            amount = str(item.marks)
            detail = f'Matched “{found}”. Check the scanned wording before saving.'
        elif manual:
            amount = None
            detail = "Check this part on the original sheet."
        else:
            amount = None
            detail = "Check this point against the original answer."
        reasons.append({"label": item.label, "maximum": str(item.marks), "mark": amount, "detail": detail,
                        "automatic": judgement in {"supported", "absent"}, "expected": expected if not manual else [],
                        "model": model})
    return reasons


def clear_answer_segments(lines: list[dict]) -> list[str]:
    """Keep consecutive OCR lines together without bridging uncertain text."""
    segments: list[list[str]] = [[]]
    for line in lines:
        if not line["flagged"] and line["confidence"] >= 0.90:
            segments[-1].append(line["answer"])
        elif segments[-1]:
            segments.append([])
    return [" ".join(segment) for segment in segments if segment]


def evaluate(rules: list[Rule], papers: list[Scan], decisions: dict, grader: SemanticGrader | None = None,
             written_scores: Callable[[Rule, str], dict[int, WrittenScore]] | None = None) -> list[dict]:
    candidates = matches(papers, {rule.id: rule for rule in rules})
    results = []
    for rule in rules:
        blocks = candidates.get(rule.id, [])
        lines = [line for block in blocks for line in block]
        anchor = lines[0] if lines else {}
        answer = " ".join(line["answer"] for line in lines)[:4000]
        unique = len(blocks) == 1 and bool(lines)
        reliable = unique and all(not line["flagged"] and line["confidence"] >= 0.75 for line in lines)
        clear_text = clear_answer_segments(lines) if unique and len(answer) < 4000 else []
        possible_continuation = any(line.get("possible_continuation") for line in lines)
        complete = unique and not possible_continuation and len(answer) < 4000 and all(
            not line["flagged"] and line["confidence"] >= .85
            for line in lines
        )
        prose = answer
        if any(visual_mark(part.label) for part in rule.criteria):
            # Diagram labels are valuable visual evidence but can mislead the
            # language model into treating a bare label as a written claim.
            prose = " ".join(line["answer"] for line in lines
                             if len(line["answer"].split()) > 3 or CALCULATION.search(line["answer"]))
        primary_scores = {}
        if written_scores and complete and prose and rule.kind == "rubric":
            primary_scores = written_scores(rule, prose)
        criteria = criterion_suggestions(rule, answer, reliable, clear_text, grader, complete, prose, primary_scores)
        suggested = [item["mark"] for item in criteria]
        # A partially matched rubric can suggest points while the teacher resolves
        # missing criteria. Low-confidence handwriting can't settle a question.
        clear = reliable and all(line["confidence"] >= 0.90 for line in lines)
        automatic_mark = None
        automatic = False
        if rule.kind == "rubric":
            awarded = [Decimal(value) for value in suggested if value is not None]
            mark = sum(awarded, Decimal(0)) if awarded else None
            counted = [Decimal(item["mark"]) for item in criteria if item["automatic"]]
            automatic_mark = sum(counted, Decimal(0)) if counted else None
            automatic = all(item["automatic"] for item in criteria)
            if automatic:
                reason = "MarkWise checked each part against the marking guide."
            elif automatic_mark is not None:
                reason = "MarkWise graded the clear parts. Check the remaining parts."
            elif mark is not None:
                reason = "MarkWise found matching wording. Check the handwriting before saving."
            else:
                reason = "Check the original answer against the marking guide."
        else:
            mark = score_objective(rule, answer) if reliable and not possible_continuation and len(lines) == 1 else None
            accepted = " or ".join(rule.accepted)
            if mark == 0 and (rule.kind != "mcq" or not clear or anchor["confidence"] < 0.95):
                mark = None
            automatic = clear and mark is not None
            if automatic:
                automatic_mark = mark
            if mark == 0:
                reason = f"Read “{answer}”. The marking guide accepts {accepted}."
            elif mark is not None:
                reason = f"Read “{answer}”. It matches the marking guide."
            else:
                reason = f"Check the scanned answer. The marking guide accepts {accepted}."
        status = "automatic" if automatic else "suggested" if mark is not None else "pending"
        if possible_continuation and not automatic:
            reason = "Check the next booklet page for a possible continuation."
        result = {
            **rule.model_dump(mode="json", exclude_none=True),
            "status": status,
            "answer": answer, "page_key": anchor.get("page_key"), "region": anchor.get("region"),
            "mark": str(mark) if mark is not None else None, "criterion_marks": suggested,
            "automatic_mark": str(automatic_mark) if automatic_mark is not None else None,
            "keyword_mark": str(mark) if rule.kind == "rubric" and mark is not None else None,
            "keyword_matches": [item["detail"] if item["mark"] is not None and Decimal(item["mark"]) > 0 else None
                                for item in criteria],
            "candidates": lines, "reason": reason, "criterion_reasons": criteria, "note": "",
        }
        if decision := decisions.get(rule.id):
            result.update(decision)
            result["automatic_mark"] = None
            for item in criteria:
                item["automatic"] = False
            if decision["status"] == "reviewed":
                if rule.kind == "rubric":
                    result["reason"] = "The teacher saved these marks."
                else:
                    accepted = " or ".join(rule.accepted)
                    result["reason"] = f'The teacher checked “{decision["answer"]}”. The marking guide accepts {accepted}.'
                for item, amount in zip(criteria, decision["criterion_marks"]):
                    unchanged = amount == item["mark"] and decision["page_key"] == anchor.get("page_key") and decision["answer"] == answer
                    item.update(mark=amount, detail=item["detail"] if unchanged else "Mark entered by the teacher.",
                                model=item["model"] if unchanged else None)
            elif decision["status"] == "blank":
                result["reason"] = "The teacher confirmed a blank answer."
                result["criterion_reasons"] = []
            else:
                result["reason"] = "The teacher left this question for review."
                if decision["page_key"] in {None, anchor.get("page_key")} and decision["answer"] in {"", answer}:
                    result["criterion_marks"] = suggested
                    result["answer"] = decision["answer"] or answer
                else:
                    result["criterion_reasons"] = []
                    result["keyword_mark"] = None
                    result["keyword_matches"] = []
        results.append(result)
    return results


def analysis(results: list[dict]) -> dict:
    graded = [q for q in results if q["status"] in {"automatic", "reviewed", "blank"}]
    return {
        "reviewed": sum(q["status"] in {"reviewed", "blank"} for q in results),
        "full_credit": [q["id"] for q in graded if q["mark"] is not None and Decimal(q["mark"]) == Decimal(q["marks"])],
        "partial_credit": [q["id"] for q in graded if q["mark"] is not None and Decimal(0) < Decimal(q["mark"]) < Decimal(q["marks"])],
        "needs_review": [q["id"] for q in results if q["status"] in {"pending", "suggested"}],
        "no_credit": [q["id"] for q in graded if q["mark"] is not None and Decimal(q["mark"]) == 0],
    }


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
        "graded": str(sum((Decimal(item["mark"] if item["status"] in {"reviewed", "blank"}
                                    else item["automatic_mark"] or "0") for item in results), Decimal(0))),
        "automatic": sum(item["status"] == "automatic" for item in results),
        "partial_automatic": sum(item["status"] == "suggested" and item["automatic_mark"] is not None for item in results),
        "pending": sum(item["status"] == "pending" for item in results),
        "suggested": sum(item["status"] == "suggested" for item in results),
    }
