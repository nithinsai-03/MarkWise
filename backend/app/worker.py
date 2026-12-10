import logging
import os
import time
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from PIL import UnidentifiedImageError
from sqlalchemy import and_, delete, or_, select, update

from .barcodes import read_ids
from .documents import enhance, page_images
from .models import ExamFile, Page, Session, Upload, now, upload_directory
from .ocr import LocalOCR, OCRProvider

log = logging.getLogger("markwise.worker")
LEASE = timedelta(minutes=3)


@dataclass(frozen=True)
class Job:
    id: UUID
    media_type: str
    page_count: int
    attempt: int
    read_barcodes: bool = False


def claim_next() -> Job | None:
    timestamp = now()
    expired = and_(Upload.status == "processing", Upload.lease_until < timestamp)
    eligible = or_(Upload.status == "queued", and_(expired, Upload.attempt < 2))
    with Session.begin() as db:
        db.execute(
            update(Upload).where(expired, Upload.attempt >= 2).values(
                status="failed", error="Processing was interrupted. Retry to start again.", lease_until=None,
            )
        )
        candidate = (
            select(Upload.id).where(eligible).order_by(Upload.created_at, Upload.id)
            .limit(1).with_for_update(skip_locked=True).scalar_subquery()
        )
        row = db.execute(
            update(Upload).where(Upload.id == candidate, eligible).values(
                status="processing", attempt=Upload.attempt + 1, lease_until=timestamp + LEASE,
                error=None, processing_seconds=None,
            ).returning(Upload.id, Upload.media_type, Upload.page_count, Upload.attempt)
        ).one_or_none()
        if row is None:
            return None
        class_file = db.get(ExamFile, row.id)
        job = Job(*row, read_barcodes=class_file is not None and class_file.role == "students")
        db.execute(delete(Page).where(Page.upload_id == job.id))
        return job


def process(job: Job, provider: OCRProvider) -> None:
    started = time.monotonic()
    root = upload_directory(job.id)
    output = root / str(job.attempt)
    output.mkdir(mode=0o700, exist_ok=True)
    review = False
    try:
        count = 0
        for number, image in enumerate(page_images(root / "original", job.media_type), 1):
            count = number
            original = output / f"{number}-original.png"
            enhanced = output / f"{number}-enhanced.png"
            # Old worker attempts never share image paths with newer attempts.
            image.save(original)
            prepared, flags = enhance(image)
            prepared.save(enhanced)
            barcodes = []
            if job.read_barcodes:
                try:
                    barcodes = read_ids(image)
                except Exception:
                    log.exception("Barcode reading failed for upload %s page %s", job.id, number)
                    flags.append("Barcode reading failed")
            result = None
            recognition_started = time.monotonic()
            if "Possible blank page" not in flags:
                try:
                    result = provider.extract(enhanced)
                except Exception:
                    log.exception("OCR failed for upload %s page %s", job.id, number)
                    flags.append("Recognition failed")
            recognition_seconds = time.monotonic() - recognition_started if result else None
            if result is not None and not result.regions:
                flags.append("No text detected")
            if result and result.confidence is not None and result.confidence < 0.75:
                flags.append("Low OCR signal")
            review |= bool(flags)
            with Session.begin() as db:
                owned = db.execute(
                    update(Upload).where(
                        Upload.id == job.id, Upload.attempt == job.attempt, Upload.status == "processing",
                    ).values(lease_until=now() + LEASE)
                )
                if owned.rowcount != 1:
                    return
                db.add(Page(
                    upload_id=job.id, number=number, attempt=job.attempt, width=image.width, height=image.height,
                    text=result.text if result else "", confidence=result.confidence if result else None,
                    regions=[region.model_dump(mode="json") for region in result.regions] if result else [],
                    barcodes=barcodes, flags=flags, provider=result.provider if result else None,
                    provider_cost_inr=result.cost_inr if result else None, recognition_seconds=recognition_seconds,
                ))
        if count != job.page_count:
            raise UnidentifiedImageError("Rendered page count changed")
        finish(job, "needs_review" if review else "ready", started)
    except Exception:
        log.exception("Processing failed for upload %s", job.id)
        finish(job, "failed", started, "Some pages could not be processed. Check the source file or retry.")


def finish(job: Job, status: str, started: float, error: str | None = None) -> None:
    with Session.begin() as db:
        db.execute(
            update(Upload).where(
                Upload.id == job.id, Upload.attempt == job.attempt, Upload.status == "processing",
            ).values(status=status, lease_until=None, error=error, processing_seconds=time.monotonic() - started)
        )


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    provider = LocalOCR()
    log.info("Answer sheet worker started (PID %s)", os.getpid())
    while True:
        try:
            job = claim_next()
            if job:
                process(job, provider)
            else:
                time.sleep(0.75)
        except Exception:
            log.exception("Could not poll or complete a job")
            time.sleep(2)


if __name__ == "__main__":
    main()
