from pathlib import Path
from statistics import fmean
from typing import Protocol

from PIL import Image
from pydantic import BaseModel, Field


class Region(BaseModel):
    text: str
    bbox: tuple[float, float, float, float]
    confidence: float = Field(ge=0, le=1)


class OCRResult(BaseModel):
    provider: str
    regions: list[Region]
    cost_inr: float | None = Field(ge=0)

    @property
    def text(self) -> str:
        return "\n".join(region.text for region in self.regions)

    @property
    def confidence(self) -> float | None:
        return fmean(region.confidence for region in self.regions) if self.regions else None


class OCRProvider(Protocol):
    def extract(self, image: Path) -> OCRResult: ...


def reading_order(regions: list[Region]) -> list[Region]:
    def vertical_center(region: Region) -> float:
        return region.bbox[1] + region.bbox[3] / 2

    rows: list[list[Region]] = []
    for region in sorted(regions, key=vertical_center):
        if rows:
            anchor = rows[-1][0]
            tolerance = 0.45 * min(anchor.bbox[3], region.bbox[3])
            if vertical_center(region) - vertical_center(anchor) <= tolerance:
                rows[-1].append(region)
                continue
        rows.append([region])
    return [region for row in rows for region in sorted(row, key=lambda item: item.bbox[0])]


class LocalOCR:
    def __init__(self):
        from rapidocr import RapidOCR

        self.engine = RapidOCR(params={
            "EngineConfig.onnxruntime.intra_op_num_threads": 2,
            "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        })

    def extract(self, image: Path) -> OCRResult:
        prediction = self.engine(str(image))
        with Image.open(image) as evidence:
            width, height = evidence.size
        regions = []
        if prediction.boxes is not None:
            for box, text, score in zip(prediction.boxes, prediction.txts, prediction.scores, strict=True):
                left = max(0.0, float(box[:, 0].min()) / width)
                top = max(0.0, float(box[:, 1].min()) / height)
                right = min(1.0, float(box[:, 0].max()) / width)
                bottom = min(1.0, float(box[:, 1].max()) / height)
                if right > left and bottom > top and text.strip():
                    regions.append(Region(
                        text=text.strip(), bbox=(left, top, right - left, bottom - top), confidence=float(score),
                    ))
        return OCRResult(provider="RapidOCR 3.10 · PP-OCRv6", regions=reading_order(regions), cost_inr=0.0)
