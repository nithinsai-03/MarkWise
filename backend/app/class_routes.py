import csv
import hashlib
import json
from io import StringIO
from tempfile import TemporaryFile
from typing import Annotated, Literal
from uuid import UUID
from zipfile import ZipFile

import pymupdf
from fastapi import APIRouter, HTTPException, UploadFile
from fastapi.responses import Response, StreamingResponse
from starlette.background import BackgroundTask
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DatabaseSession

from .class_grading import (
    AssignmentUpdate, MarkUpdate, RubricUpdate, Rule, Scan, StudentID,
    analysis, evaluate, group_scans, question_line, question_prompts, reviewed_mark, rubric_suggestions, totals,
)
from .annotated_report import report_pdf
from .auth import ActiveTeacher
from .config import MAX_BYTES, MAX_CLASS_BYTES, MAX_CLASS_PAGES, MAX_PAGES
from .documents import PDF
from .intake import staged_upload
from .openrouter import RUN_LOCK, HostedGrading, api_key
from .semantic import semantic_model
from .models import Account, Exam, ExamFile, GradeDraft, Page, Session, Upload, upload_directory

router = APIRouter(prefix="/api/v1/exams", tags=["class grading"])
FileRole = Literal["students", "question-paper", "marking-guide"]
TEACHER_ROLES = ("question-paper", "marking-guide")
PROCESSED = {"ready", "needs_review"}


class CreateExam(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=140)]


class GradeWrittenAnswers(BaseModel):
    exam_revision: int = Field(ge=0)
    local_only: bool = False


def require_exam(db: DatabaseSession, exam_id: UUID, teacher: Account) -> Exam:
    exam = db.scalar(select(Exam).where(Exam.id == exam_id, Exam.owner_id == teacher.id))
    if exam is None:
        raise HTTPException(404, "Class exam not found.")
    return exam


def update_exam(db: DatabaseSession, exam: Exam, revision: int, **values):
    result = db.execute(update(Exam).where(
        Exam.id == exam.id, Exam.revision == revision,
    ).values(revision=revision + 1, **values))
    if result.rowcount != 1:
        raise HTTPException(409, "The class workspace changed. Refresh and try again.")


def files_for_exam(db: DatabaseSession, exam: Exam) -> list[tuple[str, Upload]]:
    return db.execute(select(ExamFile.role, Upload).join(Upload, Upload.id == ExamFile.upload_id)
        .where(ExamFile.exam_id == exam.id, Upload.owner_id == exam.owner_id).order_by(Upload.created_at, Upload.id)).all()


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
        "headers": scan.header, "admission_numbers": sorted(scan.identity.ids),
        "names": sorted(scan.identity.names), "positions": sorted(scan.identity.positions), "flags": page.flags,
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


def rules_with_guide(exam: Exam, guide_text: str, question_text: str) -> list[Rule]:
    imported = {rule["id"]: Rule.model_validate(rule) for rule in rubric_suggestions("", guide_text)}
    full_prompts = question_prompts(question_text, {item["id"] for item in exam.rubric})
    first_lines = dict(marker for line in question_text.splitlines() if (marker := question_line(line)))
    rules = [Rule.model_validate(rule) for rule in exam.rubric]
    for rule in rules:
        if rule.id in full_prompts and (not rule.prompt or rule.prompt == first_lines.get(rule.id)):
            rule.prompt = full_prompts[rule.id]
        guide = imported.get(rule.id)
        if not guide:
            continue
        wording = {(item.label, item.marks): item for item in guide.criteria}
        for criterion in rule.criteria:
            item = wording.get((criterion.label, criterion.marks))
            if item:
                if criterion.model_answer is None:
                    criterion.model_answer = item.model_answer
                if criterion.keywords is None:
                    criterion.keywords = item.keywords
    return rules


def exam_rules(db: DatabaseSession, exam: Exam) -> list[Rule]:
    if not exam.rubric:
        return []
    files = teacher_files(files_for_exam(db, exam))
    return rules_with_guide(exam, extract_teacher_text(db, files.get("marking-guide")),
                            extract_teacher_text(db, files.get("question-paper")))


def hosted_grading(exam: Exam, student: str, papers: list[Scan], source: str) -> HostedGrading:
    identities = {student}
    for scan in papers:
        identities.update(scan.identity.ids | scan.identity.names)
        if name := exam.assignments.get(scan.key, {}).get("student_name"):
            identities.add(name)
    return HostedGrading(source, identities)


def all_results(db: DatabaseSession, exam: Exam, groups: dict[str, list[Scan]]) -> dict[str, list[dict]]:
    rules = exam_rules(db, exam)
    if not rules:
        return {}
    keys = {student: source_key(exam, student, papers) for student, papers in groups.items()}
    drafts = {draft.source: draft.decisions for draft in db.scalars(select(GradeDraft).where(GradeDraft.source.in_(keys.values())))}
    grader = semantic_model()
    return {
        student: evaluate(rules, papers, drafts.get(keys[student], {}), grader,
                          hosted_grading(exam, student, papers, keys[student]).read)
        for student, papers in groups.items()
    }


def student_snapshot(db: DatabaseSession, exam: Exam, student: str):
    groups, _ = group_scans(student_scans(db, files_for_exam(db, exam)), exam.assignments)
    if student not in groups:
        raise HTTPException(404, "No unique set of pages was found for this number.")
    papers = groups[student]
    source = source_key(exam, student, papers)
    return papers, source, db.get(GradeDraft, source)


@router.get("")
def list_exams(teacher: ActiveTeacher):
    with Session() as db:
        exams = db.scalars(select(Exam).where(Exam.owner_id == teacher.id).order_by(Exam.created_at.desc(), Exam.id.desc())).all()
        return [{"id": exam.id, "name": exam.name} for exam in exams]


@router.post("", status_code=201)
def create_exam(payload: CreateExam, teacher: ActiveTeacher):
    with Session.begin() as db:
        exam = Exam(name=payload.name, owner_id=teacher.id)
        db.add(exam)
    return {"id": exam.id, "name": exam.name}


@router.post("/{exam_id}/files/{role}", status_code=202)
def add_file(exam_id: UUID, role: FileRole, file: UploadFile, teacher: ActiveTeacher):
    max_bytes = MAX_CLASS_BYTES if role == "students" else MAX_BYTES
    max_pages = MAX_CLASS_PAGES if role == "students" else MAX_PAGES
    with staged_upload(
        file.file.read(max_bytes + 1), file.filename or role, max_bytes=max_bytes, max_pages=max_pages,
    ) as upload:
        with Session.begin() as db:
            exam = require_exam(db, exam_id, teacher)
            files = files_for_exam(db, exam)
            previous = teacher_files(files).get(role)
            duplicates = [item for kind, item in files if kind == "students"] if role == "students" else [previous]
            if any(item and item.sha256 == upload.sha256 for item in duplicates):
                raise HTTPException(409, "This document is already attached. Use Retry if processing failed.")
            update_exam(db, exam, exam.revision, **({"rubric": []} if role in TEACHER_ROLES else {}))
            upload.owner_id = teacher.id
            db.add(upload)
            db.flush()
            db.add(ExamFile(exam_id=exam.id, upload_id=upload.id, role=role))
    return file_summary(role, upload)


@router.get("/{exam_id}")
def get_exam(exam_id: UUID, teacher: ActiveTeacher):
    with Session() as db:
        exam = require_exam(db, exam_id, teacher)
        files = files_for_exam(db, exam)
        teachers = teacher_files(files)
        active_files = [(role, upload) for role, upload in files if role == "students" or teachers[role].id == upload.id]
        scans = student_scans(db, active_files)
        groups, issues = group_scans(scans, exam.assignments)
        results = all_results(db, exam, groups)
        return {
            "id": exam.id, "name": exam.name, "revision": exam.revision,
            "files": [file_summary(role, upload) for role, upload in active_files],
            "rubric": exam.rubric,
            "hosted_grading": bool(api_key()),
            "students": [
                {"id": student, "name": next((name for scan in papers for name in
                    ([exam.assignments[scan.key]["student_name"]] if exam.assignments.get(scan.key, {}).get("student_name")
                     else sorted(scan.identity.names))), None), "pages": [scan_summary(scan) for scan in papers],
                 "totals": totals(results[student]) if student in results else None}
                for student, papers in sorted(groups.items())
            ],
            "unassigned": [{**scan_summary(scan), "reason": issues[scan.key]} for scan in scans if scan.key in issues],
            "excluded": [scan_summary(scan) for scan in scans if exam.assignments.get(scan.key, {}).get("excluded")],
            "assignments": exam.assignments,
        }


@router.get("/{exam_id}/rubric")
def get_rubric(exam_id: UUID, teacher: ActiveTeacher):
    with Session() as db:
        exam = require_exam(db, exam_id, teacher)
        files = teacher_files(files_for_exam(db, exam))
        question_paper = extract_teacher_text(db, files.get("question-paper"))
        guide = extract_teacher_text(db, files.get("marking-guide"))
        outline = question_prompts(question_paper)
        return {
            "revision": exam.revision,
            "approved": [rule.model_dump(mode="json", exclude_none=True)
                         for rule in rules_with_guide(exam, guide, question_paper)],
            "suggestions": rubric_suggestions(question_paper, guide),
            "outline": [{"id": id_, "prompt": prompt} for id_, prompt in outline.items()],
            "question_text": question_paper, "guide_text": guide,
            "ready": all(role in files and files[role].status in PROCESSED for role in TEACHER_ROLES),
        }


@router.post("/{exam_id}/rubric")
def approve_rubric(exam_id: UUID, payload: RubricUpdate, teacher: ActiveTeacher):
    with Session.begin() as db:
        exam = require_exam(db, exam_id, teacher)
        files = teacher_files(files_for_exam(db, exam))
        if any(role not in files or files[role].status not in PROCESSED for role in TEACHER_ROLES):
            raise HTTPException(409, "Upload the question paper and the teacher’s marking guide and wait for them to finish processing.")
        rules = [question.model_dump(mode="json", exclude_none=True) for question in payload.questions]
        update_exam(db, exam, payload.revision, rubric=rules)
    return {"revision": payload.revision + 1, "approved": rules}


@router.post("/{exam_id}/pages/{page_key}/assignment")
def set_assignment(exam_id: UUID, page_key: str, payload: AssignmentUpdate, teacher: ActiveTeacher):
    with Session.begin() as db:
        exam = require_exam(db, exam_id, teacher)
        pages = student_scans(db, files_for_exam(db, exam))
        if not any(scan.key == page_key for scan in pages):
            raise HTTPException(404, "This student page is no longer available.")
        assignments = dict(exam.assignments)
        if payload.exclude:
            assignments[page_key] = {"excluded": True}
        elif payload.assignment is None:
            assignments.pop(page_key, None)
        else:
            assignments[page_key] = {**payload.assignment.model_dump(), "student_id": payload.assignment.student_id.upper()}
        update_exam(db, exam, payload.revision, assignments=assignments)
    return {"revision": payload.revision + 1}


def grade_details(exam: Exam, student: str, papers: list[Scan], source: str,
                  draft: GradeDraft | None, rules: list[Rule]) -> dict:
    results = evaluate(rules, papers, draft.decisions if draft else {}, semantic_model(),
                       hosted_grading(exam, student, papers, source).read)
    return {
        "student_id": student, "source": source, "revision": draft.revision if draft else 0,
        "pages": [{**scan_summary(scan), "regions": scan.page.regions} for scan in papers],
        "questions": results, "totals": totals(results), "analysis": analysis(results),
    }


@router.get("/{exam_id}/students/{student}")
def get_student(exam_id: UUID, student: StudentID, teacher: ActiveTeacher):
    with Session() as db:
        exam = require_exam(db, exam_id, teacher)
        papers, source, draft = student_snapshot(db, exam, student)
        return grade_details(exam, student, papers, source, draft, exam_rules(db, exam))


@router.post("/{exam_id}/students/{student}/grade-written")
def grade_written_answers(exam_id: UUID, student: StudentID, payload: GradeWrittenAnswers, teacher: ActiveTeacher):
    with Session() as db:
        exam = require_exam(db, exam_id, teacher)
        if payload.exam_revision != exam.revision:
            raise HTTPException(409, "The papers or marking guide changed. Refresh before grading again.")
        papers, source, draft = student_snapshot(db, exam, student)
        if not (rules := exam_rules(db, exam)):
            raise HTTPException(409, "Approve the marking guide before grading.")
        decisions = draft.decisions if draft else {}
        hosted = hosted_grading(exam, student, papers, source)
    if not RUN_LOCK.acquire(blocking=False):
        raise HTTPException(409, "Grading is already running. Try again when it finishes.")
    try:
        key = "" if payload.local_only else api_key()
        if not key and not payload.local_only:
            hosted.fallback_reason = "OpenRouter has no API key configured."
        local_grader = semantic_model()
        results = evaluate(rules, papers, decisions, local_grader, written_scores=lambda rule, answer: (
            hosted.read(rule, answer) if rule.id in decisions else hosted.grade(rule, answer, key)
        ))
    finally:
        RUN_LOCK.release()
    return {
        "graded": hosted.graded, "unusable": hosted.invalid, "fallback_reason": hosted.fallback_reason,
        "local_model": "DeBERTa" if local_grader else "phrase matching",
        "deberta_graded": sum(any(part["automatic"] and part["model"] == "DeBERTa"
                                 for part in result["criterion_reasons"]) for result in results),
    }


@router.post("/{exam_id}/students/{student}/review")
def save_mark(exam_id: UUID, student: StudentID, payload: MarkUpdate, teacher: ActiveTeacher):
    conflict = HTTPException(409, "The source pages, guide or review changed. Refresh this answer sheet before continuing.")
    with Session.begin() as db:
        exam = require_exam(db, exam_id, teacher)
        papers, source, draft = student_snapshot(db, exam, student)
        revision = draft.revision if draft else 0
        if source != payload.source or revision != payload.revision:
            raise conflict
        rules = exam_rules(db, exam)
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
            "note": payload.note.strip(),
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
        return grade_details(exam, student, papers, source, draft, rules)


def add_original_papers(document: pymupdf.Document, papers: list[Scan]):
    for scan in papers:
        root = upload_directory(scan.upload.id)
        number = scan.page.number
        if scan.upload.media_type == PDF:
            with pymupdf.open(root / "original", filetype="pdf") as original:
                document.insert_pdf(original, from_page=number - 1, to_page=number - 1, links=False, annots=False)
        else:
            path = root / str(scan.page.attempt) / f"{number}-original.png"
            page = document.new_page(width=scan.page.width / 2, height=scan.page.height / 2)
            page.insert_image(page.rect, filename=str(path))


@router.get("/{exam_id}/students/{student}/paper.pdf")
def split_paper(exam_id: UUID, student: StudentID, teacher: ActiveTeacher):
    with Session() as db:
        exam = require_exam(db, exam_id, teacher)
        papers, _, _ = student_snapshot(db, exam, student)
    with pymupdf.open() as split:
        add_original_papers(split, papers)
        data = split.tobytes(garbage=3, deflate=True)
    return Response(data, media_type=PDF, headers={
        "Content-Disposition": f'attachment; filename="student-{student}.pdf"', "Cache-Control": "no-store",
    })


def build_report(exam_name: str, student: str, questions: list[dict], papers: list[Scan]) -> bytes:
    result = {"questions": questions, "totals": totals(questions), "analysis": analysis(questions)}
    with pymupdf.open() as original:
        add_original_papers(original, papers)
        return report_pdf(exam_name, student, result, papers, original)


@router.get("/{exam_id}/students/{student}/report.pdf")
def student_report(exam_id: UUID, student: StudentID, teacher: ActiveTeacher):
    with Session() as db:
        exam = require_exam(db, exam_id, teacher)
        papers, source, draft = student_snapshot(db, exam, student)
        rules = exam_rules(db, exam)
        if not rules:
            raise HTTPException(409, "Approve the marking guide to download a student report.")
        questions = evaluate(rules, papers, draft.decisions if draft else {}, semantic_model(),
                             hosted_grading(exam, student, papers, source).read)
    data = build_report(exam.name, student, questions, papers)
    return Response(data, media_type=PDF, headers={
        "Content-Disposition": f'attachment; filename="student-{student}-report.pdf"', "Cache-Control": "no-store",
    })


@router.get("/{exam_id}/reports.zip")
def class_reports(exam_id: UUID, teacher: ActiveTeacher):
    with Session() as db:
        exam = require_exam(db, exam_id, teacher)
        groups, _ = group_scans(student_scans(db, files_for_exam(db, exam)), exam.assignments)
        results = all_results(db, exam, groups)
    if not results:
        raise HTTPException(409, "Add student papers and approve the marking guide to download class reports.")
    archive = TemporaryFile()
    try:
        with ZipFile(archive, "w") as bundle:
            for student, questions in sorted(results.items()):
                bundle.writestr(f"student-{student}-report.pdf", build_report(exam.name, student, questions, groups[student]))
        length = archive.tell()
        archive.seek(0)
    except BaseException:
        archive.close()
        raise
    return StreamingResponse(iter(lambda: archive.read(128 * 1024), b""), media_type="application/zip",
                             background=BackgroundTask(archive.close), headers={
        "Content-Disposition": 'attachment; filename="class-student-reports.zip"',
        "Content-Length": str(length), "Cache-Control": "no-store",
    })


@router.get("/{exam_id}/marks.csv")
def export_marks(exam_id: UUID, teacher: ActiveTeacher):
    with Session() as db:
        exam = require_exam(db, exam_id, teacher)
        groups, issues = group_scans(student_scans(db, files_for_exam(db, exam)), exam.assignments)
        results = all_results(db, exam, groups)
        table = StringIO()
        writer = csv.writer(table)
        writer.writerow(["Student number", "Page count", "Draft marks allocated", "Maximum", "Pending questions",
                         "Suggested questions", "Unassigned class pages", "Marks counted", "Questions graded automatically",
                         "Questions to check", *[item["id"] for item in exam.rubric]])
        for student, questions in sorted(results.items()):
            score = totals(questions)
            writer.writerow([student, len(groups[student]), score["allocated"], score["maximum"], score["pending"],
                             score["suggested"], len(issues), score["graded"], score["automatic"], score["pending"] + score["suggested"],
                             *[item["automatic_mark"] if item["status"] == "suggested" else item["mark"] for item in questions]])
    return Response(table.getvalue(), media_type="text/csv", headers={
        "Content-Disposition": 'attachment; filename="class-draft-marks.csv"', "Cache-Control": "no-store",
    })
