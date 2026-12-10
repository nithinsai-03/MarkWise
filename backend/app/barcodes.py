import re

from PIL import Image

STUDENT_ID = re.compile(r"[0-9]{1,24}")


def read_ids(image: Image.Image) -> list[str]:
    import zxingcpp

    # Prefer the original pixels. OCR contrast enhancement can change narrow bars.
    gray = image.convert("L")
    return sorted({
        barcode.text.strip()
        for barcode in zxingcpp.read_barcodes(gray)
        if STUDENT_ID.fullmatch(barcode.text.strip())
    })
