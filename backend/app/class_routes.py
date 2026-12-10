import csv
import hashlib
import json
from io import StringIO
from typing import Annotated, Literal
from uuid import UUID

import pymupdf
from fastapi import APIRouter, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, StringConstraints
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DatabaseSession

from .class_grading import (
    AssignmentUpdate, MarkUpdate, RubricUpdate, Rule, Scan, StudentID,
    evaluate, group_scans, question_line, reviewed_mark, rubric_suggestions, totals,
)
from .config import MAX_BYTES, MAX_CLASS_BYTES, MAX_CLASS_PAGES, MAX_PAGES
from .documents import PDF
from .intake import staged_upload
from .models import Exam, ExamFile, GradeDraft, Page, Session, Upload, upload_directory

router = APIRouter(prefix="/api/v1/exams", tags=["class grading"])
FileRole = Literal["students", "question-paper", "marking-guide"]
TEACHER_ROLES = ("question-paper", "marking-guide")
PROCESSED = {"ready", "needs_review"}


class CreateExam(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=140)]


def require_exam(db: DatabaseSession, exam_id: UUID) -> Exam:
    exam = db.get(Exam, exam_id)
    if exam is None:
        raise HTTPException(404, "Class exam not found.")
    return exam


def update_exam(db: DatabaseSession, exam: Exam, revision: int, **values):
    result = db.execute(update(Exam).where(
        Exam.id == exam.id, Exam.revision == revision,
    ).values(revision=revision + 1, **values))
    if result.rowcount != 1:
        raise HTTPException(409, "The class workspace changed. Refresh and try again.")


def files_for_exam(db: DatabaseSession, exam_id: UUID) -> list[tuple[str, Upload]]:
    return db.execute(select(ExamFile.role, Upload).join(Upload, Upload.id == ExamFile.upload_id)
        .where(ExamFile.exam_id == exam_id).order_by(Upload.created_at, Upload.id)).all()


def teacher_files(files: list[tuple[str, Upload]]) -> dict[str, Upload]:
    return {role: upload for role, upload in files if role in TEACHER_ROLES}


def student_scans(db: DatabaseSession, files: list[tuple[str, Upload]]) -> list[Scan]:
    students = {upload.id: upload for role, upload in files if role == "students" and upload.status in PROCESSED}
    pages = db.scalars(select(Page).where(Page.upload_id.in_(students)).order_by(Page.number)).all()
    by_upload: dict[UUID, list[Page]] = {id_: [] for id_ in students}
    for page in pages:
        if page.attempt == students[page.upload_id].attempt:
            by_upload[page.upload_id].append(page)
    return [Scan(upload, page) for id_, upload in students.items() for page in by_upload[id_]]


def file_summary(role: str, upload: Upload) -> dict:
    return {
        "id": upload.id, "role": role, "name": upload.name, "status": upload.status,
        "page_count": upload.page_count, "error": upload.error,
    }


def scan_summary(scan: Scan) -> dict:
    page = scan.page
    return {
        "key": scan.key, "name": scan.upload.name, "number": page.number,
        "width": page.width, "height": page.height, "barcodes": page.barcodes,
        "headers": scan.header, "flags": page.flags,
        "url": f"/api/v1/uploads/{page.upload_id}/pages/{page.number}/image?version={page.attempt}",
    }


def extract_teacher_text(db: DatabaseSession, upload: Upload | None) -> str:
    if upload is None or upload.status not in PROCESSED:
        return ""
    pages = db.scalars(select(Page).where(
        Page.upload_id == upload.id, Page.attempt == upload.attempt,
    ).order_by(Page.number)).all()
    if upload.media_type != PDF:
        return "\n".join(page.text for page in pages)
    with pymupdf.open(upload_directory(upload.id) / "original", filetype="pdf") as pdf:
        return "\n".join(pdf[page.number - 1].get_text(sort=True).strip() or page.text for page in pages)


def source_key(exam: Exam, student: str, papers: list[Scan]) -> str:
    data = json.dumps([str(exam.id), student, exam.rubric, [page.key for page in papers]], sort_keys=True)
    return f"class:{hashlib.sha256(data.encode()).hexdigest()}"


def all_results(db: DatabaseSession, exam: Exam, groups: dict[str, list[Scan]]) -> dict[str, list[dict]]:
    rules = [Rule.model_validate(rule) for rule in exam.rubric]
    if not rules:
        return {}
    keys = {student: source_key(exam, student, papers) for student, papers in groups.items()}
    drafts = {draft.source: draft.decisions for draft in db.scalars(select(GradeDraft).where(GradeDraft.source.in_(keys.values())))}
    return {student: evaluate(rules, papers, drafts.get(keys[student], {})) for student, papers in groups.items()}


def student_snapshot(db: DatabaseSession, exam: Exam, student: str):
    groups, _ = group_scans(student_scans(db, files_for_exam(db, exam.id)), exam.assignments)
    if student not in groups:
        raise HTTPException(404, "No unique set of pages was found for this number.")
    papers = groups[student]
    source = source_key(exam, student, papers)
    return papers, source, db.get(GradeDraft, source)


@router.get("")
def list_exams():
    with Session() as db:
        exams = db.scalars(select(Exam).order_by(Exam.created_at.desc(), Exam.id.desc())).all()
        return [{"id": exam.id, "name": exam.name} for exam in exams]


@router.post("", status_code=201)
def create_exam(payload: CreateExam):
    with Session.begin() as db:
        exam = Exam(name=payload.name)
        db.add(exam)
    return {"id": exam.id, "name": exam.name}


@router.post("/{exam_id}/files/{role}", status_code=202)
def add_file(exam_id: UUID, role: FileRole, file: UploadFile):
    max_bytes = MAX_CLASS_BYTES if role == "students" else MAX_BYTES
    max_pages = MAX_CLASS_PAGES if role == "students" else MAX_PAGES
    with staged_upload(
        file.file.read(max_bytes + 1), file.filename or role, max_bytes=max_bytes, max_pages=max_pages,
    ) as upload:
        with Session.begin() as db:
            exam = require_exam(db, exam_id)
            files = files_for_exam(db, exam.id)
            previous = teacher_files(files).get(role)
            duplicates = [item for kind, item in files if kind == "students"] if role == "students" else [previous]
            if any(item and item.sha256 == upload.sha256 for item in duplicates):
                raise HTTPException(409, "This document is already attached. Use Retry if processing failed.")
            update_exam(db, exam, exam.revision, **({"rubric": []} if role in TEACHER_ROLES else {}))
            db.add(upload)
            db.flush()
            db.add(ExamFile(exam_id=exam.id, upload_id=upload.id, role=role))
    return file_summary(role, upload)


@router.get("/{exam_id}")
def get_exam(exam_id: UUID):
    with Session() as db:
        exam = require_exam(db, exam_id)
        files = files_for_exam(db, exam.id)
        teachers = teacher_files(files)
        active_files = [(role, upload) for role, upload in files if role == "students" or teachers[role].id == upload.id]
        scans = student_scans(db, active_files)
        groups, issues = group_scans(scans, exam.assignments)
        results = all_results(db, exam, groups)
        return {
            "id": exam.id, "name": exam.name, "revision": exam.revision,
            "files": [file_summary(role, upload) for role, upload in active_files],
            "rubric": exam.rubric,
            "students": [
                {"id": student, "pages": [scan_summary(scan) for scan in papers],
                 "totals": totals(results[student]) if student in results else None}
                for student, papers in sorted(groups.items())
            ],
            "unassigned": [{**scan_summary(scan), "reason": issues[scan.key]} for scan in scans if scan.key in issues],
            "assignments": exam.assignments,
        }


@router.get("/{exam_id}/rubric")
def get_rubric(exam_id: UUID):
    with Session() as db:
        exam = require_exam(db, exam_id)
        files = teacher_files(files_for_exam(db, exam.id))
        question_paper = extract_teacher_text(db, files.get("question-paper"))
        guide = extract_teacher_text(db, files.get("marking-guide"))
        outline = dict(marker for line in question_paper.splitlines() if (marker := question_line(line)))
        return {
            "revision": exam.revision, "approved": exam.rubric,
            "suggestions": rubric_suggestions(question_paper, guide),
            "outline": [{"id": id_, "prompt": prompt} for id_, prompt in outline.items()],
            "question_text": question_paper, "guide_text": guide,
            "ready": all(role in files and files[role].status in PROCESSED for role in TEACHER_ROLES),
        }


@router.post("/{exam_id}/rubric")
def approve_rubric(exam_id: UUID, payload: RubricUpdate):
    with Session.begin() as db:
        exam = require_exam(db, exam_id)
        files = teacher_files(files_for_exam(db, exam.id))
        if any(role not in files or files[role].status not in PROCESSED for role in TEACHER_ROLES):
            raise HTTPException(409, "Upload the question paper and the teacher’s marking guide and wait for them to finish processing.")
        rules = [question.model_dump(mode="json") for question in payload.questions]
        update_exam(db, exam, payload.revision, rubric=rules)
    return {"revision": payload.revision + 1, "approved": rules}


@router.post("/{exam_id}/pages/{page_key}/assignment")
def set_assignment(exam_id: UUID, page_key: str, payload: AssignmentUpdate):
    with Session.begin() as db:
        exam = require_exam(db, exam_id)
        pages = student_scans(db, files_for_exam(db, exam.id))
        if not any(scan.key == page_key for scan in pages):
            raise HTTPException(404, "This student page is no longer available.")
        assignments = dict(exam.assignments)
        if payload.assignment is None:
            assignments.pop(page_key, None)
        else:
            assignments[page_key] = payload.assignment.model_dump()
        update_exam(db, exam, payload.revision, assignments=assignments)
    return {"revision": payload.revision + 1}


def grade_details(student: str, papers: list[Scan], source: str, draft: GradeDraft | None, rules: list[Rule]) -> dict:
    results = evaluate(rules, papers, draft.decisions if draft else {})
    return {
        "student_id": student, "source": source, "revision": draft.revision if draft else 0,
        "pages": [{**scan_summary(scan), "regions": scan.page.regions} for scan in papers],
        "questions": results, "totals": totals(results),
    }


@router.get("/{exam_id}/students/{student}")
def get_student(exam_id: UUID, student: StudentID):
    with Session() as db:
        exam = require_exam(db, exam_id)
        papers, source, draft = student_snapshot(db, exam, student)
        return grade_details(student, papers, source, draft, [Rule.model_validate(rule) for rule in exam.rubric])


@router.post("/{exam_id}/students/{student}/review")
def save_mark(exam_id: UUID, student: StudentID, payload: MarkUpdate):
    conflict = HTTPException(409, "The source pages, guide or review changed. Refresh this answer sheet before continuing.")
    with Session.begin() as db:
        exam = require_exam(db, exam_id)
        papers, source, draft = student_snapshot(db, exam, student)
        revision = draft.revision if draft else 0
        if source != payload.source or revision != payload.revision:
            raise conflict
        rules = [Rule.model_validate(rule) for rule in exam.rubric]
        rule = next((item for item in rules if item.id == payload.question_id), None)
        if rule is None:
            raise HTTPException(404, "Question not found in the approved guide.")
        evidence = next((scan for scan in papers if scan.key == payload.page_key), None)
        if payload.status != "pending" and evidence is None:
            raise HTTPException(422, "Select a page from this student's answer sheets before awarding marks.")
        if (payload.page_key is not None and evidence is None) or (
            payload.region is not None and (evidence is None or payload.region >= len(evidence.page.regions))
        ):
            raise HTTPException(422, "Select valid evidence from this student's answer sheets.")
        try:
            mark = reviewed_mark(rule, payload)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        decisions = dict(draft.decisions) if draft else {}
        decisions[rule.id] = {
            "status": payload.status,
            "answer": "" if payload.status == "blank" else payload.answer.strip(),
            "page_key": payload.page_key, "region": payload.region,
            "criterion_marks": [str(value) for value in payload.criterion_marks] if payload.status == "reviewed" else [],
            "mark": str(mark) if mark is not None else None,
        }
        if draft is None:
            draft = GradeDraft(source=source, revision=1, decisions=decisions)
            db.add(draft)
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
        return grade_details(student, papers, source, draft, rules)


@router.get("/{exam_id}/students/{student}/paper.pdf")
def split_paper(exam_id: UUID, student: StudentID):
    with Session() as db:
        exam = require_exam(db, exam_id)
        papers, _, _ = student_snapshot(db, exam, student)
    with pymupdf.open() as split:
        for scan in papers:
            root = upload_directory(scan.upload.id)
            number = scan.page.number
            if scan.upload.media_type == PDF:
                with pymupdf.open(root / "original", filetype="pdf") as original:
                    split.insert_pdf(original, from_page=number - 1, to_page=number - 1, links=False, annots=False)
            else:
                path = root / str(scan.page.attempt) / f"{number}-original.png"
                page = split.new_page(width=scan.page.width / 2, height=scan.page.height / 2)
                page.insert_image(page.rect, filename=str(path))
        data = split.tobytes(garbage=3, deflate=True)
    return Response(data, media_type=PDF, headers={
        "Content-Disposition": f'attachment; filename="student-{student}.pdf"', "Cache-Control": "no-store",
    })


@router.get("/{exam_id}/marks.csv")
def export_marks(exam_id: UUID):
    with Session() as db:
        exam = require_exam(db, exam_id)
        groups, issues = group_scans(student_scans(db, files_for_exam(db, exam.id)), exam.assignments)
        results = all_results(db, exam, groups)
        table = StringIO()
        writer = csv.writer(table)
        writer.writerow(["Student number", "Page count", "Draft marks allocated", "Maximum", "Pending questions",
                         "Suggested marks", "Unassigned class pages", *[item["id"] for item in exam.rubric]])
        for student, questions in sorted(results.items()):
            score = totals(questions)
            writer.writerow([student, len(groups[student]), score["allocated"], score["maximum"], score["pending"],
                             score["suggested"], len(issues), *[item["mark"] for item in questions]])
    return Response(table.getvalue(), media_type="text/csv", headers={
        "Content-Disposition": 'attachment; filename="class-draft-marks.csv"', "Cache-Control": "no-store",
    })
