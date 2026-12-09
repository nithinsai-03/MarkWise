"""Generate a synthetic, image-only sample and its open reference transcription."""
import json
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

DESTINATION = Path(__file__).resolve().parents[1] / "frontend/public/sample"
FONTS = Path("/System/Library/Fonts/Supplemental")
ANSWERS = [
    [
        ("Q1.", ["(B) Photosynthesis"]),
        ("Q2.", ["Chlorophyll"]),
        ("Q3.", [
            "Plants make their own food using sunlight,",
            "water and carbon dioxide. This process",
            "is called photosynthesis.",
        ]),
        ("Q4.", [
            "Roots absorb water and minerals from",
            "the soil. The stem carries them to",
            "the leaves.",
        ]),
    ],
    [
        ("Q5.", [
            "Distance = speed x time",
            "Distance = 5 x 6 = 30 metres",
        ]),
        ("Q6.", [
            "The leaf makes food for the plant.",
            "The stem supports the leaves and",
            "carries water from the roots.",
        ]),
    ],
]


def draw_page(number, answers):
    page = Image.new("RGB", (1190, 1684), "#fffefa")
    draw = ImageDraw.Draw(page)
    heading = ImageFont.truetype(str(FONTS / "Arial Bold.ttf"), 42)
    label = ImageFont.truetype(str(FONTS / "Arial.ttf"), 22)
    script = ImageFont.truetype(str(FONTS / "Bradley Hand Bold.ttf"), 42)
    ink = "#22416b"
    draw.text((101, 75), "SCIENCE ANSWER SHEET", font=heading, fill="#273649")
    draw.text((103, 139), "CLASS VIII   /   PRACTICE EXAMINATION", font=label, fill="#5c6c83")
    draw.text((1004, 85), f"PAGE {number}", font=label, fill="#5c6c83")
    draw.line((98, 185, 1091, 185), fill="#c9d3e1", width=2)
    draw.text((103, 217), "STUDENT ID", font=label, fill="#5c6c83")
    draw.text((289, 203), "Sample 008", font=script, fill=ink)
    for y in range(310, 1550, 65):
        draw.line((100, y, 1090, y), fill="#dce7f3", width=2)
    draw.line((225, 269, 225, 1550), fill="#ead5d5", width=2)
    y = 260
    reference = ["SCIENCE ANSWER SHEET", f"PAGE {number}", "CLASS VIII / PRACTICE EXAMINATION",
                 "STUDENT ID", "Sample 008"]
    for question, lines in answers:
        draw.text((113, y), question, font=script, fill=ink)
        reference.append(question)
        for line in lines:
            draw.text((258, y), line, font=script, fill=ink)
            y += 65
            reference.append(line)
        y += 65
    draw.text((103, 1585), "SYNTHETIC PRACTICE SHEET", font=label, fill="#6b7789")
    reference.append("SYNTHETIC PRACTICE SHEET")
    return page, "\n".join(reference)


def main():
    DESTINATION.mkdir(parents=True, exist_ok=True)
    pdf = canvas.Canvas(str(DESTINATION / "class-8-science.pdf"), pagesize=A4)
    pdf.setTitle("Class 8 Science | Synthetic MarkWise sample")
    references = []
    for number, answers in enumerate(ANSWERS, 1):
        page, reference = draw_page(number, answers)
        encoded = BytesIO()
        page.save(encoded, format="JPEG", quality=92)
        encoded.seek(0)
        pdf.drawImage(ImageReader(encoded), 0, 0, *A4)
        pdf.showPage()
        references.append(reference)
    pdf.save()
    (DESTINATION / "reference.json").write_text(json.dumps(references, indent=2) + "\n")


if __name__ == "__main__":
    main()
