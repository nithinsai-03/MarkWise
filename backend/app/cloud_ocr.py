"""Optional Google Cloud Vision handwriting recognition for a configured worker."""
import base64
from io import BytesIO
from pathlib import Path

import requests
from PIL import Image

from .ocr import OCRResult, Region, reading_order


def paragraph_lines(paragraph, width, height):
    line = []
    vertices = []
    scores = []
    words = [word for word in paragraph.get("words", []) if word.get("symbols")]
    for index, word in enumerate(words):
        symbols = word["symbols"]
        line.append("".join(symbol.get("text", "") for symbol in symbols))
        vertices.extend(word.get("boundingBox", {}).get("vertices", []))
        scores.append(word.get("confidence", 0))
        ending = symbols[-1].get("property", {}).get("detectedBreak", {}).get("type")
        if ending in {"EOL_SURE_SPACE", "LINE_BREAK", "HYPHEN"} or index == len(words) - 1:
            if vertices:
                xs = [max(0, min(1, point.get("x", 0) / width)) for point in vertices]
                ys = [max(0, min(1, point.get("y", 0) / height)) for point in vertices]
                if max(xs) > min(xs) and max(ys) > min(ys):
                    yield Region(text=" ".join(line), confidence=min(scores),
                                 bbox=(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)))
            line, vertices, scores = [], [], []


class GoogleVisionOCR:
    def __init__(self, api_key: str):
        if not api_key.strip():
            raise ValueError("Set GOOGLE_VISION_API_KEY for Google Vision handwriting OCR.")
        self.api_key = api_key.strip()

    def extract(self, image: Path) -> OCRResult:
        with Image.open(image) as page_image:
            page_image.thumbnail((3200, 3200))
            encoded = BytesIO()
            page_image.convert("L").save(encoded, "JPEG", quality=90)
        request = {"image": {"content": base64.b64encode(encoded.getvalue()).decode("ascii")},
                   "features": [{"type": "DOCUMENT_TEXT_DETECTION"}]}
        response = requests.post("https://vision.googleapis.com/v1/images:annotate",
                                 headers={"X-Goog-Api-Key": self.api_key}, json={"requests": [request]},
                                 timeout=(5, 60), allow_redirects=False)
        response.raise_for_status()
        result = response.json()["responses"][0]
        if "error" in result:
            raise RuntimeError("Google Vision could not recognize this page.")
        regions = []
        for page in result.get("fullTextAnnotation", {}).get("pages", []):
            for block in page.get("blocks", []):
                for paragraph in block.get("paragraphs", []):
                    regions.extend(paragraph_lines(paragraph, page["width"], page["height"]))
        return OCRResult(provider="Google Cloud Vision", regions=reading_order(regions), cost_inr=None)
