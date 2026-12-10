# MarkWise

MarkWise turns English-language handwritten answer-sheet scans into text and keeps the document beside the transcription. The product scope is CBSE Classes 6–8.

- Upload up to ten PDF, JPEG, or PNG files per batch. Each file can be up to 20 MB and each PDF up to 30 pages.
- The FastAPI service preserves the upload, queues it in the database, and returns its ID. A separate worker renders and enhances pages, runs local OCR, and records progress and quality flags.
- The Next.js viewer compares original and enhanced pages, highlights the image region for a selected line, and downloads the original file or a page transcript.
- **Try sample** reruns OCR on a two-page synthetic Class 8 Science answer sheet. A saved sample opens immediately while the local services connect.

## Run locally

Use Python 3.11–3.13, Node.js 20.9+ and npm. Run these commands from the project directory.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
npm --prefix frontend ci
(cd backend && ../.venv/bin/python -m alembic upgrade head)
npm --prefix frontend run build
```

Run each process in its own terminal from the project directory.

```sh
(cd backend && ../.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000)
```

```sh
(cd backend && ../.venv/bin/python -m app.worker)
```

```sh
npm --prefix frontend start
```

Open [the reader](http://127.0.0.1:3000). [API documentation](http://127.0.0.1:8000/docs) is available separately. The default runtime uses a local SQLite file and local document storage under `.data/`. Uploads persist across API and worker restarts. Keep both services bound to loopback and use synthetic or authorized de-identified material during development. The prototype assumes a trusted local operator.

For PostgreSQL, start the development container with `docker compose up -d postgres`. Export the same connection string in the API, worker, and migration shells before running the migration.

```sh
export GRADYN_DATABASE_URL=postgresql+psycopg2://gradyn:gradyn_local@127.0.0.1:55442/gradyn
```

`GRADYN_DATA` overrides the data directory. For different ports, set `NEXT_PUBLIC_GRADYN_API` before starting Next.js and set `GRADYN_FRONTEND_ORIGINS` to a comma-separated list before starting the API. Use the same data directory and database URL for the worker and API.

## Grade the Class 8 Science sample

Choose **Grade sample** to open the bundled sheet and its versioned synthetic key. Alternatively, run **Try sample** to exercise live recognition and use **Grade sheet** after processing.

1. Review the suggested match for Q1 or Q2 against the highlighted line on the original scan. To correct the match, choose a page and select a different recognized line. Use the full page when the handwriting is visible but OCR missed it.
2. Edit the answer if needed, then choose **Confirm and score**. Q1 accepts one option or its exact text. Q2 ignores case, spacing, and a trailing period.
3. Use **Confirm blank** for a verified blank answer or **Save for review** when the evidence is unclear. Pending questions stay out of the reviewed subtotal.

The two-question draft and review decisions persist per sample sheet and OCR attempt. The prototype uses the synthetic key for this sample only. Run the migrations before opening the grading view.

## Grade a class exam

Open **Class grading** from the reader and create an exam. Use the two upload sections to attach the student scans and the teacher documents.

1. **Students’ answer sheets.** Upload a combined PDF or add individual PDFs and photos. Use a numeric barcode on each main sheet. On additional sheets, write the same number near the top, for example `Student ID: 00421`. Keep leading zeros. Numbering the additional pages `Page 2`, `Page 3`, and so on lets MarkWise order them even when they were scanned out of sequence.
2. **Teacher’s documents.** Upload the question paper and the teacher’s answer sheet with the marks available for each question. Use **Marking rules** to check or enter the accepted answers and criteria, then approve the guide. The following format prefills rules when the text can be extracted.

   ```text
   Q1 | mcq | 1 | B
   Q2 | exact | 1 | chlorophyll
   Q3 | rubric | 2 | 1: Names the process; 1: Explains the role of light
   ```

3. In **Page groups**, check the matches and assign pages with unreadable or conflicting numbers. Download a separate PDF for each student.
4. In **Results**, check the suggested marks for clear MCQ and exact-text matches. Review unclear or unmatched answers against the original scan and award written-answer marks by criterion. Download the draft class marks as CSV.

Student PDFs can contain up to 180 pages and be up to 100 MB per file. Teacher uploads use the reader limits of 30 pages per PDF and 20 MB per file.

## Evaluate OCR

The local worker uses RapidOCR and ONNX Runtime on CPU. The OCR signal shown per page is the mean raw recognition score. Measure accuracy against reviewed transcripts before relying on it.

Put approved ground truth in a JSON array of page text strings. Create a manifest with one entry per upload.

```json
[
  {"id": "00000000-0000-0000-0000-000000000000", "reference": "sheet-01.json"}
]
```

Replace the example ID with the upload ID returned by the API. Reference paths are relative to the manifest. Then run:

```sh
.venv/bin/python scripts/benchmark.py manifest.json > benchmark-results.json
```

The report includes character and word error rates, page flags, latency and recorded provider charges. Local OCR records zero external API charges. Measure infrastructure and operator costs separately. The reference for the bundled example is in `frontend/public/sample/reference.json`.

## Engineering handoff

- [Engineering specification](docs/engineering-specification.md)
- [16-week sprint backlog](docs/sprint-backlog.md)
- [Prototype and benchmark plan](docs/prototype-plan.md)
