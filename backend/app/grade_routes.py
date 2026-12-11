import hashlib
import json
from dataclasses import asdict
from functools import lru_cache
from uuid import UUID

from fastapi import APIRouter, HTTPException
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DatabaseSession

from .auth import ActiveTeacher, require_upload
from .config import SAMPLE
from .grading import KEY_VERSION, QUESTIONS, Review, SaveReview, award, suggest, suggested_matches
from .models import Account, GradeDraft, Page, Session, Upload

router = APIRouter(prefix="/api/v1/grading", tags=["sample grading"])


@lru_cache(maxsize=1)
def sample_source() -> tuple[str, str, dict[int, list[dict]]]:
    paper_hash = hashlib.sha256(SAMPLE.read_bytes()).hexdigest()
    preview = SAMPLE.with_name("preview.json").read_bytes()
    preview_version = hashlib.sha256(preview).hexdigest()
    return paper_hash, preview_version, {page["number"]: page["regions"] for page in json.loads(preview)}


def uses_sample_key(upload: Upload) -> bool:
    return upload.sample or upload.sha256 == sample_source()[0]


def read_source(db: DatabaseSession, sheet_id: str, teacher: Account) -> tuple[str, dict[int, list[dict]]]:
    _, preview_version, preview_pages = sample_source()
    if sheet_id == "sample-preview":
        return f"{sheet_id}:{teacher.id}:{preview_version}:{KEY_VERSION}", preview_pages
    try:
        upload_id = UUID(sheet_id)
    except ValueError:
        raise HTTPException(404, "Answer sheet not found.") from None
    upload = require_upload(db, upload_id, teacher)
    if not uses_sample_key(upload):
        raise HTTPException(422, "This answer sheet does not use the Class 8 Science sample key.")
    if upload.status not in {"ready", "needs_review"}:
        raise HTTPException(409, "Wait for text extraction to finish before grading.")
    pages = {
        page.number: page.regions
        for page in db.scalars(select(Page).where(Page.upload_id == upload.id, Page.attempt == upload.attempt).order_by(Page.number))
    }
    if len(pages) != upload.page_count:
        raise HTTPException(409, "The source pages are changing. Reopen grading after processing finishes.")
    return f"{upload.id}:{upload.attempt}:{KEY_VERSION}", pages


def grade_response(source: str, pages: dict[int, list[dict]], revision: int, decisions: dict) -> dict:
    matches = suggested_matches(pages)
    items = []
    for question in QUESTIONS:
        suggestion, evidence, hint = suggest(matches.get(question.id, []))
        saved = decisions.get(question.id)
        review = Review.model_validate(saved) if saved is not None else Review(answer=suggestion, evidence=evidence, status="pending")
        items.append({
            **asdict(question),
            "suggestion": suggestion,
            "match_hint": hint,
            "review": review.model_dump(),
            "saved": saved is not None,
            "mark": award(question, review),
        })
    scored = [item for item in items if item["mark"] is not None]
    return {
        "title": "Class 8 Science",
        "key_version": KEY_VERSION,
        "source_version": source,
        "revision": revision,
        "questions": items,
        "earned": sum(item["mark"] for item in scored),
        "reviewed_points": sum(item["points"] for item in scored),
        "max_points": sum(item["points"] for item in items),
        "pending": len(items) - len(scored),
    }


@router.get("/{sheet_id}")
def get_draft(sheet_id: str, teacher: ActiveTeacher):
    with Session() as db:
        source, pages = read_source(db, sheet_id, teacher)
        draft = db.get(GradeDraft, source)
        return grade_response(source, pages, draft.revision if draft else 0, draft.decisions if draft else {})


@router.post("/{sheet_id}")
def save_review(sheet_id: str, change: SaveReview, teacher: ActiveTeacher):
    question = next((question for question in QUESTIONS if question.id == change.question_id), None)
    if question is None:
        raise HTTPException(404, "Question not found in the sample key.")
    conflict = HTTPException(409, "The draft or source changed. Reload the draft before saving.")
    with Session.begin() as db:
        source, pages = read_source(db, sheet_id, teacher)
        if source != change.source_version:
            raise conflict
        evidence = change.evidence
        if evidence is not None:
            regions = pages.get(evidence.page)
            if regions is None or (evidence.region is not None and evidence.region >= len(regions)):
                raise HTTPException(422, "Choose a valid location on the source scan.")
        if change.status in {"confirmed", "blank"} and evidence is None:
            raise HTTPException(422, "Choose source evidence before saving a mark.")
        review = Review(
            status=change.status, answer="" if change.status == "blank" else change.answer.strip(), evidence=evidence,
        )
        try:
            award(question, review)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

        draft = db.get(GradeDraft, source)
        revision = draft.revision if draft else 0
        if revision != change.revision:
            raise conflict
        decisions = {**(draft.decisions if draft else {}), question.id: review.model_dump()}
        if draft is None:
            db.add(GradeDraft(source=source, revision=1, decisions=decisions))
            try:
                db.flush()
            except IntegrityError as error:
                raise conflict from error
        else:
            result = db.execute(update(GradeDraft).where(
                GradeDraft.source == source, GradeDraft.revision == revision,
            ).values(revision=revision + 1, decisions=decisions))
            if result.rowcount != 1:
                raise conflict
        return grade_response(source, pages, revision + 1, decisions)
