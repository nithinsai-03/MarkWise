"""Measure recognition errors for uploads with reviewed reference transcriptions."""
import argparse
import json
import unicodedata
from pathlib import Path
from urllib.request import urlopen
from uuid import UUID


def normalize(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split())


def edit_distance(reference, observed) -> int:
    row = list(range(len(observed) + 1))
    for index, expected in enumerate(reference, 1):
        previous, row = row, [index]
        for offset, actual in enumerate(observed, 1):
            row.append(min(row[-1] + 1, previous[offset] + 1, previous[offset - 1] + (expected != actual)))
    return row[-1]


def rate(errors: int, count: int) -> float | None:
    return round(errors / count, 5) if count else None


def report(api: str, upload_id: UUID, reference_path: Path) -> dict:
    expected_pages = json.loads(reference_path.read_text())
    with urlopen(f"{api.rstrip('/')}/api/v1/uploads/{upload_id}", timeout=15) as response:
        upload = json.load(response)
    if upload["status"] in {"queued", "processing"}:
        raise ValueError(f"Upload {upload_id} is still processing.")
    if len(expected_pages) != upload["page_count"]:
        raise ValueError(f"Provide one reference string for each of the {upload['page_count']} input pages.")
    observed_pages = {page["number"]: page for page in upload["pages"]}
    comparisons = []
    for number, reference in enumerate(expected_pages, 1):
        page = observed_pages.get(number)
        expected = normalize(reference)
        observed = normalize(page["text"] if page else "")
        character_errors = edit_distance(expected, observed)
        word_errors = edit_distance(expected.split(), observed.split())
        comparisons.append({
            "page": number, "provider": page["provider"] if page else None,
            "character_errors": character_errors, "reference_characters": len(expected),
            "word_errors": word_errors, "reference_words": len(expected.split()),
            "character_error_rate": rate(character_errors, len(expected)),
            "word_error_rate": rate(word_errors, len(expected.split())),
            "flags": page["flags"] if page else ["Missing processed page"],
            "recognition_seconds": page["recognition_seconds"] if page else None,
            "provider_cost_inr": page["provider_cost_inr"] if page else None,
        })
    costs = [page["provider_cost_inr"] for page in comparisons if page["provider_cost_inr"] is not None]
    return {
        "id": str(upload_id), "sample": upload["sample"], "status": upload["status"],
        "processing_seconds": upload["processing_seconds"],
        "recorded_provider_cost_inr": sum(costs) if costs else None,
        "pages_without_recorded_cost": len(comparisons) - len(costs), "pages": comparisons,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("manifest", type=Path, help="JSON array of entries with id and reference path")
    args = parser.parse_args()
    entries = json.loads(args.manifest.read_text())
    uploads = [
        report(args.api, UUID(entry["id"]), args.manifest.parent / entry["reference"])
        for entry in entries
    ]
    pages = [page for upload in uploads for page in upload["pages"]]
    print(json.dumps({
        "uploads": len(uploads),
        "pages": len(pages),
        "character_error_rate": rate(sum(p["character_errors"] for p in pages), sum(p["reference_characters"] for p in pages)),
        "word_error_rate": rate(sum(p["word_errors"] for p in pages), sum(p["reference_words"] for p in pages)),
        "details": uploads,
    }, indent=2))


if __name__ == "__main__":
    main()
