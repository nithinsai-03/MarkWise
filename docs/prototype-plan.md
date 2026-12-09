# First working prototype plan

## Milestone A · Handwritten answer-sheet reader v0.1

**Objective.** Prove that a developer can upload a multipage PDF or an English-language answer-sheet photo, inspect each recognized page and trace the text to the image. The delivered reader exercises this path with a synthetic Class 8 Science sample.

1. Apply the database migration. Start the API, worker and frontend as described in the [README](../README.md).
2. Run the bundled two-page PDF using **Try sample**. Upload JPEG and PNG inputs with the normal uploader. Download an original and verify its checksum against the upload response.
3. Inspect page order, rendered evidence, the enhancement toggle, transcript and evidence highlight. Compare the OCR output to a reviewed transcription that preserves the intended reading order.
4. Exercise invalid uploads and review flags. Record errors for corrupt or encrypted documents, blank/low-resolution inputs and failed OCR. Restart the worker with a queued upload and verify that processing resumes.
5. Obtain 10 authorized, de-identified handwritten answer sheets from the intended school workflow, with scanner and phone capture represented. Store their reference strings outside source control and run the benchmark. Record capture source, grade, handwriting quality, page-level error counts, latency and provider charges.

**Acceptance.** Both input paths succeed, source files remain byte-identical, rendered pages preserve input order, each OCR page has text and regions or an explicit exception, and the reader displays and exports the result. The 10-sheet real-data benchmark is a separate acceptance checkpoint. Synthetic success tests plumbing and gives no estimate of general handwriting accuracy.

**Prototype verification.** The synthetic two-page PDF measured 1.14% character error, 9.52% word error and 2.9 seconds of processing after the worker claimed it. The local engine incurred zero external API charges. The smoke run also exercised JPEG and PNG inputs, original byte integrity, page variants, blank-page flags, retry, and rejection of corrupt and password-protected PDFs. PostgreSQL migrations and the OCR lifecycle were exercised through PGlite's PostgreSQL protocol. The Docker Compose database remains to be verified against a native PostgreSQL 16 server.

### OCR scorecard

- Character error rate (CER) is total edit distance divided by total reference characters. Word error rate uses word-level edit distance. The included script normalizes Unicode and whitespace and treats missing recognized text as deletions. Review region order and separating lines as well as spelling.
- Record flags and missed pages independently of CER. For an empty reference, record detected text and an undefined rate.
- Report time to process each sheet and recognition time per page. Record provider fees separately from compute, storage and exception-handling costs.
- Compare the same source scans across at least three adapters before selecting a provider for the pilot. Keep a corpus manifest, provider versions and a held-out set. Do not split different pages from one student's paper across tuning and evaluation sets.

## Milestone B · Document-to-results prototype v0.2

**Objective.** Produce evidence-backed draft grades for one authorized English-language Class 8 Science exam and five answer sheets. Build this after the reader exposes actual OCR failure modes.

### Build sequence

1. Add an exam intake form and APIs for the question paper, answer key, marking scheme, roster IDs and declared total. Store original sources. Generate a draft question/rubric configuration, validate the arithmetic, and record approval of the exact version.
2. Attach five uploaded sheets to the exam. Reuse v0.1 extraction and evidence. Parse question labels and sub-labels, then test out-of-order, skipped, continued and crossed-out answers. Route ambiguity to remap or rescan.
3. Add deterministic choice and fill-in graders. Store an explicit variant policy and avoid guessing on ambiguous picks. For short and descriptive answers, implement an evaluator that returns per-criterion marks and evidence. Record independent verifier findings for complex items.
4. Validate server-side. Reject invalid maxima, missing or duplicate criterion IDs, fabricated evidence, incorrect sums, and invalid negative marks. Assemble totals with decimal arithmetic. Hold or provisionally label results according to the approved exception policy.
5. Display evidence, recognized text, criterion marks, status and feedback. Generate a downloadable draft PDF report for complete supported results. Compare all five results with independently graded reference marks and adjudicate differences.

### Fixture exam

Use the original paper and approved key and scheme supplied by the participating school. The blueprint's suggested demonstration fixture totals **16 marks**.

- **Q1 · 1 mark · MCQ.** Check exactly one accepted option and the configured multiple-selection rule.
- **Q2 · 1 mark · Fill-in.** Check allowed spelling or wording variants.
- **Q3 · 2 marks · Short answer.** Verify credit across two approved criteria.
- **Q4 · 5 marks · Descriptive.** Verify partial marks per criterion and evidence in explanations.
- **Q5 · 3 marks · Calculation.** Verify separately scored method and final answer in the maths shadow run.
- **Q6 · 4 marks · Labelled diagram.** Check rubric-defined components in the diagrams shadow run.

For the six-question fixture, report the validated subtotal out of the **9 evaluated marks** while Q5/Q6 remain in shadow. Withhold the 16-mark total pending a validated evaluation or school-authorized resolution. A second run using an approved test exam with supported categories only demonstrates a complete calculated total and downloadable report.

**Acceptance.** Five authorized submissions complete the pipeline or produce explicit exceptions. The report shows the evidence, rubric version, reasons and per-question marks. Deliberately invalid evaluator output is rejected. At least one fully supported exam produces an independently verified total and downloadable report. Save grader disagreements and exception reasons with the benchmark.

## Pilot launch gate

Recruit 8–12 schools across North, South, West, and East or Northeast India. Seek variation in grade, scan and handwriting quality. Progress from discovery and an offline historical-paper run to a controlled provisional live pilot, then a paid pilot with agreed service limits.

Use the blueprint's initial targets on held-out, adjudicated data. Report denominators, exception rates and uncertainty by supported type, grade, capture source and quality.

- Successful document processing **≥95%**, correct question mapping **≥98%**, and supported-answer OCR character accuracy **≥95%** (1 − CER).
- Exact question-level mark agreement **≥90%** and within-one-mark agreement **≥98%**. Report mean absolute mark error and the share of eligible questions that actually receive automated marks.
- Total arithmetic **100%** and report generation **≥99%** on eligible finalized results.
- At least **8** schools complete the pilot and at least **2** convert to a paid pilot.

Agree on category-specific coverage and cost limits before controlled release. Pause an underperforming question category, investigate its evidence and remeasure before enabling it. Initial results remain provisional until release controls and pilot acceptance are verified.
