"""Lay out the original answer and its marking notes side by side."""
from html import escape
from io import BytesIO

import pymupdf
from PIL import Image

from .models import upload_directory

STYLES = """
body { font-family: sans-serif; color: #192637; font-size: 12pt; line-height: 1.35; }
h1 { color: #15366d; font-size: 28pt; margin: 0 0 14pt; }
h2 { font-size: 14pt; margin: 16pt 0 6pt; }
p { margin: 0 0 10pt; overflow-wrap: anywhere; }
li { margin-bottom: 10pt; }
"""


def source_image(scan):
    return upload_directory(scan.upload.id) / str(scan.page.attempt) / f"{scan.page.number}-original.png"


def put_html(page, rect, content):
    spare, _ = page.insert_htmlbox(rect, content, css=STYLES, scale_low=1)
    return spare >= 0


def summary_pdf(pdf, exam, student, result):
    totals = result["totals"]
    summary = result["analysis"]
    page = pdf.new_page(width=842, height=595)
    rows = [
        ("Full marks", "full_credit"), ("Partial marks", "partial_credit"),
        ("Zero marks", "no_credit"), ("Still to review", "needs_review"),
    ]
    content = (
        f'<h1>Answer sheet analysis</h1><p>{escape(exam)} · Student {escape(student)}</p>'
        f'<h2>{totals["graded"]} / {totals["maximum"]} marks counted</h2>'
        f'<p>{totals["automatic"]} graded automatically · {summary["reviewed"]} checked by the teacher · {len(summary["needs_review"])} to check</p>'
        + "".join(f'<p><b>{label}</b> · {len(summary[key])} questions</p>' for label, key in rows)
        + "<p>Questions that still need checking can show suggested marks. "
          "Each question shows the scanned answer and the reason for its marks.</p>"
    )
    put_html(page, pymupdf.Rect(38, 45, 790, 540), content)


def answer_image(page, question, scan, index):
    candidates = [c for c in question["candidates"] if c["page_key"] == scan.key]
    reviewed = question["status"] in {"reviewed", "blank"}
    if reviewed and scan.key == question["page_key"] and (not candidates or question["region"] != candidates[0]["region"]):
        candidates = [{"region": question["region"]}] if question["region"] is not None else []
    regions = [scan.page.regions[c["region"]]["bbox"] for c in candidates]
    page.insert_text((36, 46), f"Original answer  |  Booklet page {index}", fontsize=13, color=(.1, .22, .44))
    with Image.open(source_image(scan)) as image:
        if regions:
            width, height = image.size
            left = max(0, min(r[0] for r in regions) - .018)
            top = max(0, min(r[1] for r in regions) - .018)
            right = min(1, max(r[0] + r[2] for r in regions) + .018)
            bottom = min(1, max(r[1] + r[3] for r in regions) + .018)
            image = image.crop((int(left * width), int(top * height), int(right * width), int(bottom * height)))
        output = BytesIO()
        image.save(output, "PNG")
        scale = min(380 / image.width, (page.rect.height - 100) / image.height)
    page.insert_image(pymupdf.Rect(36, 62, 36 + image.width * scale, 62 + image.height * scale), stream=output.getvalue())


def question_pages(pdf, question, papers):
    items = []
    for item in question["criterion_reasons"]:
        credit = f'{item["mark"]} / {item["maximum"]}' if item["mark"] is not None else "Review"
        if question["status"] == "suggested" and item["mark"] is not None:
            credit += " counted" if item["automatic"] else " suggested"
        source = f'{item["model"]} · ' if item.get("model") else ""
        items.append(f'<p><b>{escape(item["label"])} · {credit}</b><br>{escape(source + item["detail"])}</p>')
    if question["note"]:
        items.append(f'<p><b>Teacher comment</b><br>{escape(question["note"])}</p>')
    status = {
        "automatic": "Graded by MarkWise", "pending": "Needs checking", "suggested": "Suggested marks · needs checking",
        "reviewed": "Checked by teacher", "blank": "Confirmed blank",
    }
    marks = f'{question["mark"]} / {question["marks"]}' if question["mark"] is not None else status[question["status"]]
    if question["status"] == "suggested":
        marks = f'{question["automatic_mark"] or "0"} / {question["marks"]} counted'
    intro = f'<h1>{question["id"]} · {marks}</h1><p>{escape(question["prompt"])}</p><h2>{status[question["status"]]}</h2><p>{escape(question["reason"])}</p>'
    evidence_keys = {question["page_key"]}
    candidates = question["candidates"]
    if candidates and (question["page_key"], question["region"]) == (candidates[0]["page_key"], candidates[0]["region"]):
        evidence_keys.update(line["page_key"] for line in candidates)
    pages = [(index, scan) for index, scan in enumerate(papers, 1) if scan.key in evidence_keys]
    source_index = 0
    # Keep type legible even when a guide contains many criteria or long definitions.
    while items or intro or source_index < len(pages):
        rect = pymupdf.Rect(449, 28, 810, 559)
        first_page = bool(intro)
        content, intro = intro or f'<h2>{question["id"]} · continued</h2>', ""
        selected = []
        with pymupdf.open() as probe:
            while items:
                trial = probe.new_page(width=842, height=595)
                fits = put_html(trial, rect, content + "".join(selected) + items[0])
                probe.delete_page(trial.number)
                if not fits:
                    break
                selected.append(items.pop(0))
        if not first_page and not selected and items:
            selected.append(items.pop(0))
        page = pdf.new_page(width=842, height=595)
        if not put_html(page, rect, content + "".join(selected)):
            page.insert_htmlbox(rect, content + "".join(selected), css=STYLES)
        page.draw_line((428, 32), (428, 565), color=(.82, .86, .92))
        if pages:
            index, scan = pages[min(source_index, len(pages) - 1)]
            source_index += 1
            answer_image(page, question, scan, index)
        else:
            put_html(page, pymupdf.Rect(36, 45, 416, 520),
                     "<h2>Check the original booklet</h2><p>No answer area was linked to this question. The full scans follow the results.</p>")


def report_pdf(exam, student, result, papers, original):
    with pymupdf.open() as pdf:
        summary_pdf(pdf, exam, student, result)
        for question in result["questions"]:
            question_pages(pdf, question, papers)
        pdf.insert_pdf(original, links=False, annots=False)
        pdf.set_metadata({"title": f"MarkWise · {exam} · {student}"})
        return pdf.tobytes(garbage=4, deflate=True)
