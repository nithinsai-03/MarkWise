import hashlib
import os
import shutil
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import func, select, update

from .config import MAX_BYTES, SAMPLE
from .documents import InvalidDocument, inspect_content
from .models import Page, Session, Upload, upload_directory

API = "/api/v1"
ALLOWED_ORIGINS = os.getenv(
    "GRADYN_FRONTEND_ORIGINS", "http://127.0.0.1:3000,http://localhost:3000",
).split(",")


app = FastAPI(title="MarkWise Answer Sheet Reader", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

# Limit the request before FastAPI spools multipart bodies to disk.
@app.middleware("http")
async def limit_upload(request, call_next):
    origin = request.headers.get("origin")
    if request.method == "POST" and origin and origin not in ALLOWED_ORIGINS:
        return JSONResponse({"detail": "This origin cannot queue local documents."}, 403)
    if request.method == "POST" and request.url.path == f"{API}/uploads":
        length = request.headers.get("content-length")
        if length is None:
            return JSONResponse({"detail": "Upload must include its content length."}, 411)
        if not length.isdecimal() or int(length) > MAX_BYTES + 64 * 1024:
            return JSONResponse({"detail": "Each file must be 20 MB or smaller."}, 413)
    return await call_next(request)


def summary(upload: Upload, pages_processed: int) -> dict:
    return {
        "id": upload.id, "name": upload.name, "media_type": upload.media_type, "bytes": upload.bytes,
        "sha256": upload.sha256, "sample": upload.sample, "status": upload.status,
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


def queue_file(data: bytes, name: str, sample: bool = False) -> dict:
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "Each file must be 20 MB or smaller.")
    try:
        media_type, count = inspect_content(data)
    except InvalidDocument as error:
        raise HTTPException(422, str(error)) from error
    upload = Upload(
        id=uuid4(), name=Path(name).name[:180] or "Answer sheet", media_type=media_type,
        bytes=len(data), page_count=count, sha256=hashlib.sha256(data).hexdigest(), sample=sample,
    )
    directory = upload_directory(upload.id)
    directory.mkdir(mode=0o700, parents=True)
    try:
        (directory / "original").write_bytes(data)
        with Session.begin() as db:
            db.add(upload)
    except Exception:
        shutil.rmtree(directory, ignore_errors=True)
        raise
    return summary(upload, 0)


@app.get("/health")
def health():
    with Session() as db:
        db.execute(select(Upload.id).limit(1))
    return {"status": "healthy", "service": "markwise-reader"}


@app.post(f"{API}/uploads", status_code=202)
def upload_file(file: UploadFile):
    return queue_file(file.file.read(MAX_BYTES + 1), file.filename or "Answer sheet")


@app.post(f"{API}/sample", status_code=202)
def upload_sample():
    return queue_file(SAMPLE.read_bytes(), "Class 8 Science.pdf", sample=True)


@app.get(f"{API}/uploads")
def list_uploads(
    limit: int = Query(default=40, ge=1, le=100), offset: int = Query(default=0, ge=0), attention: bool = False,
):
    counts = select(Page.upload_id, func.count().label("total")).group_by(Page.upload_id).subquery()
    with Session() as db:
        flagged = Upload.status.in_(["needs_review", "failed"])
        query = (
            select(Upload, func.coalesce(counts.c.total, 0))
            .outerjoin(counts, counts.c.upload_id == Upload.id)
            .order_by(Upload.created_at.desc(), Upload.id.desc()).limit(limit).offset(offset)
        )
        rows = db.execute(query.where(flagged) if attention else query).all()
        total, pages, flagged_count = db.execute(
            select(
                func.count(Upload.id), func.coalesce(func.sum(counts.c.total), 0),
                func.count(Upload.id).filter(flagged),
            ).select_from(Upload).outerjoin(counts, counts.c.upload_id == Upload.id)
        ).one()
        return {
            "uploads": [summary(upload, pages_done) for upload, pages_done in rows],
            "stats": {"files": total, "pages": pages, "attention": flagged_count},
        }


@app.get(f"{API}/uploads/{{upload_id}}")
def get_upload(upload_id: UUID):
    with Session() as db:
        upload = db.get(Upload, upload_id)
        if upload is None:
            raise HTTPException(404, "Upload not found.")
        pages = db.scalars(select(Page).where(Page.upload_id == upload_id).order_by(Page.number)).all()
        return {**summary(upload, len(pages)), "pages": [public_page(page) for page in pages]}


@app.post(f"{API}/uploads/{{upload_id}}/retry", status_code=202)
def retry_upload(upload_id: UUID):
    with Session.begin() as db:
        changed = db.execute(
            update(Upload).where(Upload.id == upload_id, Upload.status.in_(["failed", "needs_review"]))
            .values(status="queued", error=None, processing_seconds=None, lease_until=None)
        )
        if changed.rowcount == 1:
            return {"status": "queued"}
        if db.get(Upload, upload_id) is None:
            raise HTTPException(404, "Upload not found.")
        raise HTTPException(409, "Only failed uploads or uploads needing review can be retried.")


@app.get(f"{API}/uploads/{{upload_id}}/original")
def original_file(upload_id: UUID):
    with Session() as db:
        upload = db.get(Upload, upload_id)
        if upload is None:
            raise HTTPException(404, "Upload not found.")
        return FileResponse(
            upload_directory(upload_id) / "original", filename=upload.name, media_type=upload.media_type,
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )


@app.get(f"{API}/uploads/{{upload_id}}/pages/{{number}}/image")
def page_image(upload_id: UUID, number: int, enhanced: bool = False, version: int | None = None):
    with Session() as db:
        page = db.get(Page, (upload_id, number))
        if page is None or (version is not None and version != page.attempt):
            raise HTTPException(404, "Page not found.")
        variant = "enhanced" if enhanced else "original"
        path = upload_directory(upload_id) / str(page.attempt) / f"{number}-{variant}.png"
        return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-store"})
