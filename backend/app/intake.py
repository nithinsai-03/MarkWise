"""Validate and stage original uploads before committing database records."""

import hashlib
import shutil
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException

from .config import MAX_BYTES, MAX_PAGES
from .documents import InvalidDocument, inspect_content
from .models import Upload, upload_directory


@contextmanager
def staged_upload(data: bytes, name: str, *, max_bytes: int = MAX_BYTES, max_pages: int = MAX_PAGES, sample: bool = False):
    if len(data) > max_bytes:
        raise HTTPException(413, f"Each file must be {max_bytes // 1024**2} MB or smaller.")
    try:
        media_type, count = inspect_content(data, max_pages=max_pages)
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
        yield upload
    except BaseException:
        shutil.rmtree(directory, ignore_errors=True)
        raise
