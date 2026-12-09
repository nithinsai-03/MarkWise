# MarkWise sprint backlog

Eight two-week sprints · CBSE Classes 6–8 · English · Scanner PDFs and mobile photographs

Priorities use P0 for release-critical work, P1 for bounded expansion and P2 for follow-on categories. The order below follows dependencies. The initial prototype proves OCR early in parallel with infrastructure work.

## Sprint 1 · Weeks 1–2 · Foundation and reader spike

- **FND-01 · P0 · Platform.** Create the repository, Next.js and FastAPI modules, environment templates, CI, Alembic migrations and development PostgreSQL workflow.
- **FND-02 · P0 · Documents.** Run the reader with one scanner PDF and one photograph. Preserve original bytes, render ordered pages and inspect region evidence.
- **FND-03 · P0 · Pilot data.** Establish access and collection approval, choose one Class 8 Science paper and prepare an authorized de-identified transcription set. Pair independent subject graders for later grade reference work.

**Exit.** A new contributor starts frontend and API from the README, runs migrations and processes a fixture. The first 10 authorized sheets have documented intake and reference transcriptions before a representative OCR claim.

## Sprint 2 · Weeks 3–4 · Schools and exam ownership

- **ORG-01 · P0 · Identity.** Implement sign-in, secure session lifecycle, school roles, explicit tenant scope and authorization tests.
- **ORG-02 · P0 · Roster.** Create classes and sections for Classes 6–8, student records, subject setup and safe CSV import with validation and duplicate handling.
- **EXM-01 · P0 · Exams.** Add exam creation with class, subject, maximum, date and eligible roster. Store paper, key and scheme with explicit source and version.

**Exit.** Two test schools create separate exams. Cross-school UUIDs, object keys and student views are denied. Imports preserve accepted rows and return rejected rows with reasons.

## Sprint 3 · Weeks 5–6 · Document intake

- **DOC-01 · P0 · Storage.** Add presigned upload intents, confirmation, immutable originals, idempotency and scoped downloads.
- **DOC-02 · P0 · Workers.** Add Celery/Redis and a transactional outbox. Model retries, paging progress, recoverable errors and reconciliations.
- **DOC-03 · P0 · Images.** Validate media limits and content, correct EXIF orientation, add conditional deskew and perspective correction, and retain image transforms and quality flags.

**Exit.** Process an agreed sample batch of mixed PDFs and photos. Exercise corruption, password protection, capture-quality flags, original-byte integrity, duplicate confirmation and worker interruption.

## Sprint 4 · Weeks 7–8 · OCR and answer mapping

- **OCR-01 · P0 · Recognition.** Benchmark the local baseline and at least two alternatives on authorized scans. Persist provider version, regions, OCR text, costs and time.
- **SEG-01 · P0 · Mapping.** Parse question and subquestion labels; retain multi-page continuation and out-of-order responses. Detect ambiguous boundaries, skipped items and unmatched fragments.
- **OCR-02 · P0 · Review.** Add evidence viewer and page-level exception resolution for remap/rescan. Record source and corrected mapping with audit history.

**Exit.** OCR and mapping metrics are broken out by handwriting quality and input format. Model trouble cases retain page-derived evidence and enter the exception workflow.

## Sprint 5 · Weeks 9–10 · Controlled grading

- **GRD-01 · P0 · Rubrics.** Extract school-provided question and rubric drafts, validate marks and optional paths, and require authorization of a specific version.
- **GRD-02 · P0 · Evaluators.** Build deterministic MCQ and objective evaluators plus rubric-based short/descriptive evaluation with partial credit and evidence references.
- **GRD-03 · P0 · Validators.** Enforce criterion uniqueness, decimal marks, bounds, missing-answer and negative-mark rules. Append evaluation versions under retry and regrade.

**Exit.** A fixed Science examination produces question-wise graded records on supported answers. Uncertain mappings and invalid grades withhold marks. Analyze agreement against independent expert reference marks.

## Sprint 6 · Weeks 11–12 · Verification and bounded expansion

- **VAL-01 · P0 · Reliability.** Add independent verification, calibration and risk-versus-coverage experiments. Evaluate model-correlated failures by category.
- **MTH-01 · P1 · Maths.** Extract simple arithmetic steps and independently check formulas, units and results. Score authorized method marks in shadow mode.
- **VIS-01 · P1 · Diagrams.** Define an initial labelled-diagram family, evidence and rejection criteria. Evaluate diagram-component marks in shadow mode.

**Exit.** Supported categories pass their own evidence and error thresholds. Shadow categories can be investigated and compared with references before any scope expansion.

## Sprint 7 · Weeks 13–14 · Results and disputes

- **RES-01 · P0 · Results.** Compute question totals, grades and percentages using authorized rules; expose provisional, withheld and released states.
- **RES-02 · P0 · Reporting.** Add student evidence view, PDF report and class analytics/export. Verify that analytics excludes unresolved marks and labels the denominator.
- **RES-03 · P0 · Appeals.** Record disputes, revised evaluation versions and release permissions. Authorize every report download.

**Exit.** An exam moves from upload through validated results to an authorized report. Regrades create a new revision and preserve earlier release history.

## Sprint 8 · Weeks 15–16 · Pilot readiness

- **PIL-01 · P0 · Operations.** Exercise queue load, job retries, observability, alerts, backups and restore. Measure provider and infrastructure costs per completed paper.
- **PIL-02 · P0 · Access and data.** Test tenant isolation under real operating roles, storage controls and retention/deletion. Confirm pilot data authorization and school onboarding readiness.
- **PIL-03 · P0 · Release.** Run the go/no-go benchmark by type, grade, capture source and quality. Start with authorized historical/practice papers and provisional controlled-live outputs.

**Exit.** Pilot operations, dataset results and school procedures are documented. Activation of each question category depends on its own measured gate.
