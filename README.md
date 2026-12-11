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

Open [My Exams](http://127.0.0.1:3000) or the [answer sheet reader](http://127.0.0.1:3000/reader). [API documentation](http://127.0.0.1:8000/docs) is available separately. The default runtime uses a local SQLite file and local document storage under `.data/`. Uploads persist across API and worker restarts. Keep both services bound to loopback and use synthetic or authorized de-identified material during development.

For PostgreSQL, start the development container with `docker compose up -d postgres`. Export the same connection string in the API, worker, and migration shells before running the migration.

```sh
export GRADYN_DATABASE_URL=postgresql+psycopg2://gradyn:gradyn_local@127.0.0.1:55442/gradyn
```

`GRADYN_DATA` overrides the data directory. For different ports, set `NEXT_PUBLIC_GRADYN_API` before starting Next.js and set `GRADYN_FRONTEND_ORIGINS` to a comma-separated list before starting the API. Use the same data directory and database URL for the worker and API.

### Answer extraction

The worker uses RapidOCR locally by default. To use Google Cloud Vision handwriting recognition, enable the Vision API in your Google Cloud project, set `MARKWISE_OCR_PROVIDER=google` and `GOOGLE_VISION_API_KEY` in the worker environment, and restart the worker. This option sends processed page images to Google for OCR and uses your Google Cloud billing account. The provider applies to newly processed pages.

For photos with a detectable page outline, the worker corrects perspective before recognition and maps the detected regions back to the original photo. Class grading uses the approved question structure to resolve subparts and joins clearly continued written answers across ordered booklet pages. The review screen and PDF link the answer to its source pages.

### Teacher sign-in

After running the migrations, create a teacher account from a trusted terminal using the same data directory and database as the API. The command prompts for a password.

```sh
(cd backend && ../.venv/bin/python -m app.teacher_accounts create teacher@example.com)
```

The teacher can now sign in and create exams in **My Exams**. Exams and scans from earlier versions stay private until explicitly assigned. To assign an existing exam and all of its scans, run the following command with its ID. Use `--upload` for an existing standalone reader upload.

```sh
(cd backend && ../.venv/bin/python -m app.teacher_accounts claim teacher@example.com --exam EXAM_UUID)
```

For hosted access, serve the website and API over HTTPS on the same site and set `MARKWISE_SECURE_COOKIES=1` on the API. Set `GRADYN_FRONTEND_ORIGINS` to the website origin.

### Optional model configuration

Install the local DeBERTa model with the same data directory as the API, then restart the API.

```sh
(cd backend && ../.venv/bin/python -m app.install_semantic_model)
```

For hosted Qwen grading, set `OPENROUTER_API_KEY` in the API environment or save the key as the only line in `.data/openrouter-key`. If you set `GRADYN_DATA`, use that directory for the key file. Keep the key private.

In **Review marks**, choose **Grade written answers**. MarkWise sends only the question, relevant marking criteria, and recognized answer text with known student names and IDs masked. With the default RapidOCR worker, scans and OCR stay local. MarkWise requires an OpenRouter endpoint with zero data retention and structured output support.

MarkWise tries Qwen first and continues with local DeBERTa if OpenRouter is unavailable. It keeps verified Qwen results and uses phrase matching if DeBERTa is unavailable. The review screen and individual PDFs show the reason for each mark beside the scanned answer.
