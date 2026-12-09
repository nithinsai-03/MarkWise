# MarkWise engineering specification

CBSE Classes 6–8 · English handwriting · Pan-India pilot · v1.0 design

## Release boundaries

**Reader v0.1** accepts multipage scanner PDFs and JPEG or PNG photographs. It preserves original bytes, preserves source page order, renders page images, performs light enhancement and English handwriting OCR, and displays text and location evidence with exception flags. The prototype is a single-workspace, loopback application.

**Grading v0.2** targets one English-language Class 8 Science examination. It imports its paper, answer key and marking scheme, versions an approved rubric, maps answers to questions and scores MCQs, fill-ins and supported rubric-based written responses. It produces a draft student report with evidence and holds totals when required evidence is missing or uncertain. Basic maths and a defined set of diagram types run in shadow mode until they pass separate acceptance gates.

**Controlled pilot v1.0** adds school administration, groups of Classes 6–8 students, batch assignment, scoped results, exports, appeals, monitoring and controlled release. Later categories include maps, essays, regional-language handwriting and practical work. Compulsory questions without a validated evaluator hold the report when required by the exam rules. Each pilot exam must use question types enabled for its subject and grade.

## Architecture decisions

1. **Modular monolith.** Use Next.js and TypeScript for the coordinator and student interfaces. Use FastAPI, Pydantic, SQLAlchemy and Alembic for one versioned API and database migration chain. Domains are identity, enrollment, exams, rubric, ingest, recognition, segmentation, evaluation, results and audit.
2. **Separate workers.** Document and evaluation operations run asynchronously. PostgreSQL stores durable job and stage status. Reader v0.1 uses a database-backed worker lease. For the pilot, use Celery with Redis and a transactional outbox. Commit the domain mutation and outbox entry in one PostgreSQL transaction, then publish with retry. Workers claim fenced attempts and deduplicate deliveries by job and input version.
3. **Private document storage.** Use S3-compatible, encrypted storage in the pilot. Keep local immutable file copies in v0.1. Persist object keys, hashes and metadata in PostgreSQL. Use short-lived upload and download URLs with tenant-scoped paths and server-side verification on upload confirmation.
4. **Replaceable providers.** Keep PyMuPDF and OpenCV behind the document pipeline and OCR behind an adapter. The prototype uses RapidOCR PP-OCRv6 with ONNX Runtime locally. Compare it with at least two handwriting-specific alternatives on identical authorized samples before choosing a pilot provider. Use a separate grading provider interface and structured schemas. Review the applicable PyMuPDF license with the project owner before commercial distribution. [PyMuPDF licensing](https://pymupdf.io/licensing)
5. **Reconstructable results.** Store immutable source files, OCR region coordinates, recognition version, normalized answer segments, rubric version, grader/verifier versions, criterion marks and evidence. Capture changes and release decisions in a scoped audit log.

## Upload-to-result flow

1. A coordinator creates an exam and submits paper, key and official marking scheme. Extraction produces a draft with ordered external question labels, eligible options, maxima, alternate paths and rubric provenance. The coordinator resolves detected issues and authorizes a specific version before scoring.
2. The uploader requests a scoped object key and links each sheet to the exam and student. Confirm expected bytes, media type, checksum and school scope. Record duplicates and quarantine suspicious inputs. If a roster identifier is ambiguous, open an exception.
3. The worker validates PDF page count and encryption, image dimensions and readability. Preserve original bytes. Render PDF pages and correct EXIF orientation. Add perspective and deskew detection during the ingestion sprint. Keep transforms so OCR boxes can be projected to their source coordinates.
4. Normalize text and return ordered regions, versioned provider identity and raw confidence. Segmentation handles question numbers, sublabels and continuations across pages. Retain one or more ordered evidence regions per answer. Distinguish a verified unanswered question from a missing, unreadable or unassigned page.
5. Select an evaluator from the authorized question type. MCQs use deterministic option rules including ambiguous multiple picks and configured negative marking. Objective responses use explicit accepted variants. Descriptive responses yield criterion-level points and evidence. Maths gives separate method and final-answer credit when the rubric allows it. A diagram evaluator checks only named components and labels specified by the approved rubric.
6. Treat the upload and recognized text as data supplied to evaluators. Give the model the question, authorized rubric, and evidence for that answer. Validate the response against the output schema and source evidence. Reject invented criterion IDs, marks outside allowed bounds, invalid increments, and unsupported evidence. Independently verify complex answers and withhold disputed scores when disagreement exceeds the exam tolerance.
7. Use exact decimal arithmetic to sum eligible question marks. Apply configured missing-answer, floor, optional-question and negative-mark policies. Append a new result revision for approved corrections. Publish only explicitly released results. Students access their own results and evidence.

## Persistence model

Use UUID keys and UTC timestamps. Every tenant-scoped table carries `school_id`. Use composite tenant-aware foreign keys where a child links to multiple domain entities. Index roster IDs, exam status, job eligibility and result lookup paths.

- **Identity and roster.** `schools`, `users`, `school_memberships`, `classes`, `students`, `subjects`. Unique student roster key within a school. Unique grade/section combination within a school and academic year.
- **Exams and rubrics.** `exams`, `exam_versions`, `exam_documents`, `questions`, `rubric_versions` and `rubric_criteria`. Question IDs stable within a version. Rubric authorization records source checksum, authorizer, timestamp and marking policy. Changing an approved rubric creates a new version.
- **Evidence.** `answer_sheets`, `answer_pages`, `answer_regions` and `student_answers`. Ordered page index and ordered region references, source and processed object keys, checksum, OCR provider/model identity, transform metadata, normalized top-left bounding boxes and quality flags.
- **Evaluation.** `evaluations`, `evaluation_criteria`, `results` and `result_items`. Include question, answer, rubric revision, model, prompt and validator identities. Use `NUMERIC(8,2)` marks with configured increments. Use check constraints for numeric bounds and validate totals and OR paths in the result service and release transaction.
- **Operations.** `processing_jobs`, `outbox_events`, `evaluation_exceptions`, `disputes` and `audit_events`. Record attempts and lease, stage, timings, costs, actionable reason, evidence references, resolver and resolution. Avoid raw student text in log events.

The delivered reader migrates `uploads` and `pages`. The database owns upload and OCR metadata. The filesystem owns raw and rendered documents. A job attempt uses its own page directory and checks its lease generation before publishing page rows. Expired work can be reclaimed with a higher attempt number. A completed record always refers to its committed page evidence.

## API contract

Use `/api/v1`. Return machine-readable errors, request IDs in hosted environments, stable pagination, and idempotency keys on hosted commands. Long-running commands return `202` with an identifier for polling.

**Implemented reader**

- `POST /uploads` accepts multipart `file`. Returns the ID, source hash, input page count and status.
- `POST /sample` queues the bundled source. `GET /uploads` returns paginated uploads and aggregate counters. `GET /uploads/{id}` adds page records, OCR text, regions, flags, timing and charges.
- `GET /uploads/{id}/original` downloads preserved bytes. `GET /uploads/{id}/pages/{n}/image` serves the page preview, with `enhanced=true` for its OCR variant.
- `POST /uploads/{id}/retry` requeues failed or flagged uploads. `GET /health` checks the API and database migration state.

**Hosted interfaces to implement**

- `POST /auth/register`, `POST /auth/login`, `POST /auth/logout`, `GET /auth/me` and `GET /schools/me`. Add roster list/create/import endpoints for classes, subjects and students.
- `POST /exams`, `GET /exams`, `GET /exams/{id}`, paper/key/scheme uploads, draft rubric generation and authorization. Authorize against the explicit rubric version using an optimistic concurrency token.
- `POST /exams/{id}/answer-sheets/uploads` creates presigned upload intent. Confirm against the intent ID, hash and metadata to create a sheet and ingest job. `GET /jobs/{id}` returns stage, counts and actionable errors.
- `GET /exams/{id}/results`, `GET /results/{id}`, `GET /results/{id}/report`, exam analytics, dispute creation and release. Enforce tenant and student scoping for every identifier and report URL.

## Marking contract

An evaluation receives approved rubric ID and version, stable question ID, answer regions and normalized text. Each output contains status, candidate award, criterion IDs and awards, reasons, source-region IDs, flags, model and prompt versions, and provenance for verification. `awarded_marks` is null whenever a required segment is unresolved. Deterministic validators check:

- Exactly one record per required criterion, valid evidence IDs and correct awarded sum.
- Maxima and configured increments, approved negative marking, OR selection and missing-answer policy.
- A grade-level result includes only questions selected under the same exam version. Result release is idempotent and records a named school actor.
- A second evaluator or symbolic check produces an explicit verification outcome. Escalate material criterion/score disagreement or unusable evidence to an exception. Evidence status, OCR signal and grader confidence are separate fields.

An unanswered question receives the exam's configured missing-answer treatment after confirming the pages and mapping. Unreadable or missing evidence remains unresolved. Allowed statuses include queued, processing, evaluated, uncertain, unreadable, missing and failed. An exception records evidence and provides rescan, remap or school-approved resolution.

## Access, privacy and observability

The pilot authorizes four roles. School administrators manage classes and access. Coordinators create exams, approve rubrics, inspect exceptions and release reports. Students see their own released reports. Platform administrators manage health and subscriptions with separately audited support access.

Use application tenant checks plus PostgreSQL row-level security for school-scoped records. Cloud storage uses private buckets and tenant-scoped object keys. Define school authorization, consent, data-processing arrangements, retention, deletion and access before admitting pilot data. Audit original-file access, rubric approvals and result overrides. Encrypt in transit and at rest. Test restore, inspect dependencies and verify document resource limits before external access. See acceptance gates in the [prototype plan](prototype-plan.md).

Log request IDs, attempt IDs, durations and aggregate reason codes. Monitor queue age, processing success, adjudicated OCR agreement, score agreement, exception rates, cost per paper, and release or export failures. Avoid recording student names or answer text in shared telemetry.
