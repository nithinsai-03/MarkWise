from collections.abc import Iterator
from io import BytesIO
from pathlib import Path

import cv2
import numpy as np
import pymupdf
from PIL import Image, ImageOps, UnidentifiedImageError

from .config import MAX_IMAGE_PIXELS, MAX_PAGES

PDF = "application/pdf"
IMAGE_TYPES = {"JPEG": "image/jpeg", "PNG": "image/png"}


class InvalidDocument(ValueError):
    pass


def inspect_content(data: bytes, *, max_pages: int = MAX_PAGES) -> tuple[str, int]:
    if data[:5] == b"%PDF-":
        try:
            with pymupdf.open(stream=data, filetype="pdf") as document:
                if document.needs_pass or document.is_encrypted:
                    raise InvalidDocument("Password-protected PDFs are unsupported.")
                if not 1 <= len(document) <= max_pages:
                    raise InvalidDocument(f"Use a PDF with 1 to {max_pages} pages.")
                return PDF, len(document)
        except (pymupdf.FileDataError, RuntimeError) as error:
            raise InvalidDocument("This PDF could not be opened.") from error

    try:
        with Image.open(BytesIO(data), formats=list(IMAGE_TYPES)) as image:
            if image.width * image.height > MAX_IMAGE_PIXELS:
                raise InvalidDocument("Resize this photograph to 24 megapixels or less.")
            if getattr(image, "n_frames", 1) != 1:
                raise InvalidDocument("Each photo must contain a single image.")
            media_type = IMAGE_TYPES[image.format]
            image.load()
            return media_type, 1
    except Image.DecompressionBombError as error:
        raise InvalidDocument("Resize this photograph to 24 megapixels or less.") from error
    except (UnidentifiedImageError, OSError) as error:
        raise InvalidDocument("Upload a readable PDF, JPEG, or PNG.") from error


def page_images(path: Path, media_type: str) -> Iterator[Image.Image]:
    if media_type == PDF:
        with pymupdf.open(path, filetype="pdf") as document:
            for page in document:
                scale = min(180 / 72, 2400 / max(page.rect.width, page.rect.height))
                pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csRGB)
                yield Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
        return

    with Image.open(path) as source:
        upright = ImageOps.exif_transpose(source)
        rgba = upright.convert("RGBA")
        background = Image.new("RGBA", rgba.size, "white")
        background.alpha_composite(rgba)
        yield background.convert("RGB")


def enhance(image: Image.Image) -> tuple[Image.Image, list[str]]:
    # Keep the evidence and OCR input in the same coordinate space.
    gray = cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2GRAY)
    flags = []
    if min(image.size) < 500:
        flags.append("Low resolution")
    if gray.std() < 2.0:
        flags.append("Possible blank page")
    filtered = cv2.GaussianBlur(gray, (3, 3), 0.55)
    contrast = cv2.createCLAHE(clipLimit=1.5, tileGridSize=(8, 8)).apply(filtered)
    gentle = cv2.addWeighted(gray, 0.42, contrast, 0.58, 0)
    return Image.fromarray(gentle), flags
