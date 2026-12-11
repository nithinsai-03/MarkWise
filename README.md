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

Open [class grading](http://127.0.0.1:3000) or the [answer sheet reader](http://127.0.0.1:3000/reader). [API documentation](http://127.0.0.1:8000/docs) is available separately. The default runtime uses a local SQLite file and local document storage under `.data/`. Uploads persist across API and worker restarts. Keep both services bound to loopback and use synthetic or authorized de-identified material during development. The prototype assumes a trusted local operator.

For PostgreSQL, start the development container with `docker compose up -d postgres`. Export the same connection string in the API, worker, and migration shells before running the migration.

```sh
export GRADYN_DATABASE_URL=postgresql+psycopg2://gradyn:gradyn_local@127.0.0.1:55442/gradyn
```

`GRADYN_DATA` overrides the data directory. For different ports, set `NEXT_PUBLIC_GRADYN_API` before starting Next.js and set `GRADYN_FRONTEND_ORIGINS` to a comma-separated list before starting the API. Use the same data directory and database URL for the worker and API.

### Optional model configuration

Install the local DeBERTa model with the same data directory as the API, then restart the API.

```sh
(cd backend && ../.venv/bin/python -m app.install_semantic_model)
```

For hosted Qwen grading, set `OPENROUTER_API_KEY` in the API environment or save the key as the only line in `.data/openrouter-key`. If you set `GRADYN_DATA`, use that directory for the key file. Keep the key private.

In **Review marks**, choose **Grade written answers**. MarkWise sends only the question, relevant marking criteria, and recognized answer text with known student names and IDs masked. Scans and OCR stay local. MarkWise requires an OpenRouter endpoint with zero data retention and structured output support.

MarkWise tries Qwen first and continues with local DeBERTa if OpenRouter is unavailable. It keeps verified Qwen results and uses phrase matching if DeBERTa is unavailable. The review screen and individual PDFs show the reason for each mark beside the scanned answer.
