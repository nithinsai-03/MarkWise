import os
from uuid import UUID

from fastapi import FastAPI, HTTPException, Query, UploadFile
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import func, select, update

from .auth import ActiveTeacher, require_upload, router as auth_router
from .config import MAX_BYTES, MAX_CLASS_BYTES, SAMPLE
from .class_routes import router as class_router
from .intake import staged_upload
from .grade_routes import router as grading_router, uses_sample_key
from .models import ExamFile, Page, Session, Upload, upload_directory

API = "/api/v1"
ALLOWED_ORIGINS = [
    origin.strip() for origin in os.getenv(
        "GRADYN_FRONTEND_ORIGINS", "http://127.0.0.1:3000,http://localhost:3000",
    ).split(",") if origin.strip() and origin.strip() != "*"
]


app = FastAPI(title="MarkWise", version="0.2.0")
app.include_router(auth_router)
app.include_router(grading_router)
app.include_router(class_router)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@app.exception_handler(RequestValidationError)
async def validation_error(request, error):
    if request.url.path == f"{API}/auth/login":
        return JSONResponse({"detail": "Enter a valid email address and password."}, 422)
    return await request_validation_exception_handler(request, error)


# Limit the request before FastAPI spools multipart bodies to disk.
@app.middleware("http")
async def limit_upload(request, call_next):
    origin = request.headers.get("origin")
    if request.method == "POST" and origin and origin not in ALLOWED_ORIGINS:
        return JSONResponse({"detail": "This origin cannot modify the local workspace."}, 403)
    path = request.url.path
    is_class_upload = path.startswith(f"{API}/exams/") and "/files/" in path
    if request.method == "POST" and (path == f"{API}/uploads" or is_class_upload):
        max_bytes = MAX_CLASS_BYTES if is_class_upload and path.endswith("/students") else MAX_BYTES
        length = request.headers.get("content-length")
        if length is None:
            return JSONResponse({"detail": "Upload must include its content length."}, 411)
        if not length.isdecimal() or int(length) > max_bytes + 64 * 1024:
            return JSONResponse({"detail": f"Each file must be {max_bytes // 1024**2} MB or smaller."}, 413)
    response = await call_next(request)
    if path.startswith(f"{API}/"):
        response.headers["Cache-Control"] = "no-store"
    return response


def summary(upload: Upload, pages_processed: int) -> dict:
    return {
        "id": upload.id, "name": upload.name, "media_type": upload.media_type, "bytes": upload.bytes,
        "sha256": upload.sha256, "sample": upload.sample, "status": upload.status,
        "can_grade": uses_sample_key(upload),
        "page_count": upload.page_count, "pages_processed": pages_processed, "error": upload.error,
        "processing_seconds": upload.processing_seconds,
        "created_at": upload.created_at.isoformat() if upload.created_at.tzinfo else f"{upload.created_at.isoformat()}Z",
    }


def public_page(page: Page) -> dict:
    return {
        "number": page.number, "width": page.width, "height": page.height, "text": page.text,
        "confidence": page.confidence, "regions": page.regions, "flags": page.flags, "provider": page.provider,
        "recognition_seconds": page.recognition_seconds, "provider_cost_inr": page.provider_cost_inr,
        "image_url": f"{API}/uploads/{page.upload_id}/pages/{page.number}/image?version={page.attempt}",
    }


def queue_file(data: bytes, name: str, owner_id: UUID, sample: bool = False) -> dict:
    with staged_upload(data, name, sample=sample) as upload:
        with Session.begin() as db:
            upload.owner_id = owner_id
            db.add(upload)
    return summary(upload, 0)


@app.get("/health")
def health():
    with Session() as db:
        db.execute(select(Upload.id).limit(1))
    return {"status": "healthy", "service": "markwise-reader"}


@app.post(f"{API}/uploads", status_code=202)
def upload_file(file: UploadFile, teacher: ActiveTeacher):
    return queue_file(file.file.read(MAX_BYTES + 1), file.filename or "Answer sheet", teacher.id)


@app.post(f"{API}/sample", status_code=202)
def upload_sample(teacher: ActiveTeacher):
    return queue_file(SAMPLE.read_bytes(), "Class 8 Science.pdf", teacher.id, sample=True)


@app.get(f"{API}/uploads")
def list_uploads(
    teacher: ActiveTeacher, limit: int = Query(default=40, ge=1, le=100),
    offset: int = Query(default=0, ge=0), attention: bool = False,
):
    counts = select(Page.upload_id, func.count().label("total")).group_by(Page.upload_id).subquery()
    with Session() as db:
        reader_upload = ~select(ExamFile.upload_id).where(ExamFile.upload_id == Upload.id).exists()
        flagged = Upload.status.in_(["needs_review", "failed"])
        query = (
            select(Upload, func.coalesce(counts.c.total, 0))
            .outerjoin(counts, counts.c.upload_id == Upload.id)
            .where(reader_upload, Upload.owner_id == teacher.id)
            .order_by(Upload.created_at.desc(), Upload.id.desc()).limit(limit).offset(offset)
        )
        rows = db.execute(query.where(flagged) if attention else query).all()
        total, pages, flagged_count = db.execute(
            select(
                func.count(Upload.id), func.coalesce(func.sum(counts.c.total), 0),
                func.count(Upload.id).filter(flagged),
            ).select_from(Upload).outerjoin(counts, counts.c.upload_id == Upload.id)
            .where(reader_upload, Upload.owner_id == teacher.id)
        ).one()
        return {
            "uploads": [summary(upload, pages_done) for upload, pages_done in rows],
            "stats": {"files": total, "pages": pages, "attention": flagged_count},
        }


@app.get(f"{API}/uploads/{{upload_id}}")
def get_upload(upload_id: UUID, teacher: ActiveTeacher):
    with Session() as db:
        upload = require_upload(db, upload_id, teacher)
        pages = db.scalars(select(Page).where(Page.upload_id == upload_id).order_by(Page.number)).all()
        return {**summary(upload, len(pages)), "pages": [public_page(page) for page in pages]}


@app.post(f"{API}/uploads/{{upload_id}}/retry", status_code=202)
def retry_upload(upload_id: UUID, teacher: ActiveTeacher):
    with Session.begin() as db:
        changed = db.execute(
            update(Upload).where(Upload.id == upload_id, Upload.owner_id == teacher.id,
                                 Upload.status.in_(["failed", "needs_review"]))
            .values(status="queued", error=None, processing_seconds=None, lease_until=None)
        )
        if changed.rowcount == 1:
            return {"status": "queued"}
        require_upload(db, upload_id, teacher)
        raise HTTPException(409, "Only failed uploads or uploads needing review can be retried.")


@app.get(f"{API}/uploads/{{upload_id}}/original")
def original_file(upload_id: UUID, teacher: ActiveTeacher):
    with Session() as db:
        upload = require_upload(db, upload_id, teacher)
        return FileResponse(
            upload_directory(upload_id) / "original", filename=upload.name, media_type=upload.media_type,
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )


@app.get(f"{API}/uploads/{{upload_id}}/pages/{{number}}/image")
def page_image(upload_id: UUID, number: int, teacher: ActiveTeacher, enhanced: bool = False, version: int | None = None):
    with Session() as db:
        require_upload(db, upload_id, teacher)
        page = db.get(Page, (upload_id, number))
        if page is None or (version is not None and version != page.attempt):
            raise HTTPException(404, "Page not found.")
        variant = "enhanced" if enhanced else "original"
        path = upload_directory(upload_id) / str(page.attempt) / f"{number}-{variant}.png"
        return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-store"})
