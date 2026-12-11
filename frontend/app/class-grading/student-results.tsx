"use client";

import { ArrowDownToLine, Check, FileScan } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { API, request, type Region } from "../reader";
import {
  errorText, EXAMS, mark, post, type Exam, type QuestionResult, type Scan,
  type Student, type StudentResult, type WrittenGradingResult,
} from "./records";

export function ScanPreview({ page, region }: { page: Scan; region?: Region }) {
  const frame = useRef<HTMLDivElement>(null);
  const highlight = useRef<HTMLDivElement>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (frame.current && highlight.current) {
      frame.current.scrollTop = Math.max(0, highlight.current.offsetTop - frame.current.clientHeight * 0.28);
    }
  }, [region]);

  return <div className="scan-area class-scan" ref={frame} tabIndex={0} aria-label={`Original scan of page ${page.number}`}>
    {failed ? <p className="page-alert">The page preview could not load. Open the original scan to inspect it.</p> :
      <div className="sheet" style={{ aspectRatio: `${page.width} / ${page.height}` }}>
        <img src={`${API}${page.url}`} alt={`Scanned page ${page.number} of ${page.name}`} width={page.width} height={page.height}
          onError={() => setFailed(true)} />
        {region && <div className="region-box" ref={highlight} aria-hidden="true" style={{
          left: `${region.bbox[0] * 100}%`, top: `${region.bbox[1] * 100}%`,
          width: `${region.bbox[2] * 100}%`, height: `${region.bbox[3] * 100}%`,
        }} />}
      </div>}
  </div>;
}

function needsCheck(question: QuestionResult) {
  return question.status === "pending" || question.status === "suggested";
}

function checksLeft(student: Student) {
  return (student.totals?.pending ?? 0) + (student.totals?.suggested ?? 0);
}

function QuestionMark({ question, record, path, onSave }: {
  question: QuestionResult; record: StudentResult; path: string; onSave: (record: StudentResult) => void;
}) {
  const [answer, setAnswer] = useState(question.answer);
  const [note, setNote] = useState(question.note);
  const startingPage = question.page_key ?? (record.pages.length === 1 ? record.pages[0].key : "");
  const [pageKey, setPageKey] = useState(startingPage);
  const [region, setRegion] = useState<number | null>(question.region);
  const [criteria, setCriteria] = useState(question.criteria.map((_, index) => question.criterion_marks[index] ?? ""));
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [viewPage, setViewPage] = useState("");
  const evidencePages = record.pages.filter(scan => question.candidates.some(line => line.page_key === scan.key));
  const showEvidencePages = !editing && evidencePages.length > 1 && evidencePages.some(scan => scan.key === pageKey);
  const visibleKey = showEvidencePages && evidencePages.some(scan => scan.key === viewPage) ? viewPage : pageKey;
  const page = record.pages.find(scan => scan.key === visibleKey) ?? record.pages[0];
  const visibleRegion = visibleKey === pageKey ? region : question.candidates.find(line => line.page_key === visibleKey)?.region;
  const pageNumber = record.pages.indexOf(page) + 1;
  const automatic = question.status === "automatic";
  const saved = question.status === "reviewed" || question.status === "blank";
  const suggestion = question.status === "suggested" ? question.mark : question.keyword_mark;
  const hasAnswer = question.candidates.length > 0 || Boolean(question.answer);
  const canReview = Boolean(pageKey) && (question.kind === "rubric" ? criteria.every(value => value !== "") : answer.trim().length > 0);

  function cancel() {
    setAnswer(question.answer);
    setNote(question.note);
    setPageKey(startingPage);
    setRegion(question.region);
    setCriteria(question.criteria.map((_, index) => question.criterion_marks[index] ?? ""));
    setError("");
    setEditing(false);
  }

  async function save(status: "reviewed" | "blank" | "pending") {
    setError("");
    setBusy(true);
    try {
      const updated = await request<StudentResult>(path + "/review", post({
        source: record.source, revision: record.revision, question_id: question.id, status, answer, note,
        page_key: pageKey || null, region, criterion_marks: status === "reviewed" && question.kind === "rubric" ? criteria : [],
      }));
      onSave(updated);
    } catch (error) {
      setError(errorText(error));
    } finally {
      setBusy(false);
    }
  }

  return <form className="class-question" onSubmit={event => { event.preventDefault(); if (editing && canReview) void save("reviewed"); }}>
    <fieldset disabled={busy}>
      <legend className="visually-hidden">Grade {question.id}</legend>
      <div className="class-dual">
        <section className="class-evidence">
          <div className="pane-header"><div className="pane-title"><FileScan size={17} /><h3>Student’s answer</h3></div>
            <a className="text-button" href={API + page.url} target="_blank" rel="noreferrer">Open full page</a>
          </div>
          <ScanPreview key={page.key} page={page} region={visibleRegion == null ? undefined : page.regions[visibleRegion]} />
          <div className="answer-page-label">{showEvidencePages ?
            <label>Answer on page <select value={page.key} onChange={event => setViewPage(event.target.value)}>
              {evidencePages.map(scan => <option key={scan.key} value={scan.key}>{record.pages.indexOf(scan) + 1}</option>)}
            </select></label> : <>Page {pageNumber} of {record.pages.length}</>}</div>
          {editing && <details className="class-fields answer-location" open={!pageKey || undefined}>
            <summary>Change the highlighted answer</summary>
            <label>Page with the answer<select value={pageKey} onChange={event => { setPageKey(event.target.value); setRegion(null); }}>
              <option value="">Select a page</option>
              {record.pages.map((item, index) => <option key={item.key} value={item.key}>Page {index + 1}</option>)}
            </select></label>
            {pageKey && <label>Line to highlight<select value={region ?? ""} onChange={event => {
              const index = event.target.value === "" ? null : Number(event.target.value);
              setRegion(index);
              if (index !== null) setAnswer(question.candidates.find(item => item.page_key === pageKey && item.region === index)?.answer ?? page.regions[index].text);
            }}>
              <option value="">Use the whole page</option>
              {page.regions.map((item, index) => <option key={index} value={index}>{index + 1}. {item.text}</option>)}
            </select></label>}
          </details>}
        </section>
        <section className="class-question-body">
          <h3>{question.id}{question.prompt && ". " + question.prompt}</h3>
          <div className="mark-explanation">
            <strong>{automatic && question.mark !== null
              ? mark(question.mark) + " of " + mark(question.marks) + " marks by MarkWise"
              : saved && question.mark !== null
              ? mark(question.mark) + " of " + mark(question.marks) + " marks saved"
              : question.automatic_mark !== null
              ? mark(question.automatic_mark) + " of " + mark(question.marks) + " marks counted"
              : suggestion !== null ? mark(suggestion) + " of " + mark(question.marks) + " marks suggested"
              : "This answer needs checking"}</strong>
            {automatic ? <p>{question.reason}</p> : saved && question.status === "blank" ? <p>The teacher marked this answer as blank.</p>
              : saved && suggestion !== null && Number(suggestion) !== Number(question.mark) ?
                <p>MarkWise found {mark(suggestion)} marks from {question.kind === "rubric" ? "meaning that matches the guide" : "the accepted answer"}.</p>
              : question.automatic_mark !== null ? <p>{question.reason}</p>
              : !saved && <p>{suggestion !== null ? "Check the suggested marks before saving."
                : hasAnswer ? "Read the answer and enter marks from the guide." : "Find the answer on the page to give it a mark."}</p>}
          </div>
          {(question.status !== "blank" || editing) && question.kind === "rubric" &&
            <div className="class-criteria">
              <h4>{editing ? "Enter marks" : "Marks for each part"}</h4>
              {question.criteria.map((criterion, index) => {
                const amount = question.criterion_marks[index];
                const reason = question.criterion_reasons[index];
                return <div className="criterion-row" key={index}>
                  <div><strong>{criterion.label}</strong>
                    {reason?.detail && <small>{reason.model && <strong>{reason.model} · </strong>}{reason.detail}</small>}
                    {editing && !!reason?.expected.length && <small>Look for {reason.expected.join(" or ")}</small>}
                  </div>
                  {editing ? <label className="criterion-input">
                    <input aria-label={"Marks for " + criterion.label} type="number" min="0" max={criterion.marks} step="0.01"
                      value={criteria[index]} onChange={event => {
                        const value = event.target.value;
                        setCriteria(current => current.map((prior, position) => index === position ? value : prior));
                      }} />
                    <small>out of {mark(criterion.marks)}</small>
                  </label> : <span className="criterion-score">
                    {amount == null ? "Check" : mark(amount) + " / " + mark(criterion.marks)}
                    {!saved && !automatic && amount != null && <small>{reason?.automatic ? "Counted" : "Suggested"}</small>}
                  </span>}
                </div>;
              })}
            </div>}
          {question.kind !== "rubric" && <p className="class-key"><strong>Accepted answers</strong> {question.accepted.join(" · ")}</p>}
          {editing && <>
            {question.kind === "rubric" ? <details className="class-reference scanned-transcript">
              <summary>Change the answer text</summary>
              <label>Answer text<textarea rows={3} value={answer} maxLength={4000} onChange={event => setAnswer(event.target.value)} /></label>
            </details> : <label>Student’s answer<textarea rows={2} value={answer} maxLength={4000}
              onChange={event => setAnswer(event.target.value)} placeholder="Read the answer on the page" /></label>}
            <label>Comment for the student (optional)<textarea rows={2} maxLength={600} value={note} onChange={event => setNote(event.target.value)} /></label>
            {!canReview && <p className="class-hint">{pageKey ? question.kind === "rubric" ? "Enter a mark for each part, using 0 where needed." : "Enter the answer shown on the page." : "Choose the page with the answer before saving."}</p>}
            {error && <p className="page-alert" role="alert">{error}</p>}
            <div className="class-materials">
              <button type="submit" className="button primary" disabled={!canReview}><Check size={16} />{busy ? "Saving…" : "Save marks"}</button>
              <button type="button" className="button secondary" onClick={cancel}>Cancel</button>
            </div>
            <details className="other-mark-actions">
              <summary>Other actions</summary>
              <button type="button" className="text-button" disabled={!pageKey} onClick={() => void save("blank")}>Mark as unanswered</button>
              <button type="button" className="text-button" onClick={() => void save("pending")}>Review later</button>
            </details>
          </>}
          {!editing && <>
            {question.note && <p className="saved-comment"><strong>Teacher comment</strong><br />{question.note}</p>}
            <div><button type="button" className={automatic || saved ? "button secondary" : "button primary"} onClick={() => setEditing(true)}>
              {automatic || saved ? "Change marks" : "Check this answer"}</button></div>
          </>}
        </section>
      </div>
    </fieldset>
  </form>;
}

function StudentReview({ exam, student, refresh, nextStudent, openStudent, gradeRun }: {
  exam: Exam; student: Student; refresh: () => void; nextStudent?: Student; openStudent: (id: string) => void; gradeRun: number;
}) {
  const [record, setRecord] = useState<StudentResult | null>(null);
  const [selected, setSelected] = useState("");
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  const [feedback, setFeedback] = useState("");
  const path = `${EXAMS}/${exam.id}/students/${student.id}`;

  useEffect(() => {
    const controller = new AbortController();
    request<StudentResult>(path, { signal: controller.signal }).then(value => {
      if (!controller.signal.aborted) setRecord(value);
    }).catch(error => { if (!controller.signal.aborted) setError(errorText(error)); });
    return () => controller.abort();
  }, [path, reload, gradeRun]);

  const question = record?.questions.find(item => item.id === selected) ??
    record?.questions.find(needsCheck) ?? record?.questions[0];
  if (!record || !question) return <div className="class-section-body">
    <p role={error ? "alert" : "status"}>{error || "Loading student answers…"}</p>
    {error && <button className="button secondary" onClick={() => { setError(""); setReload(value => value + 1); }}>Retry</button>}
  </div>;
  function nextCheck(updated: StudentResult, current: QuestionResult) {
    const position = updated.questions.findIndex(item => item.id === current.id);
    const ordered = [...updated.questions.slice(position + 1), ...updated.questions.slice(0, position)];
    return ordered.find(needsCheck);
  }
  const nextQuestion = nextCheck(record, question);
  function advance(updated: StudentResult) {
    const next = nextCheck(updated, question!);
    if (next) setSelected(next.id);
    else if (nextStudent) openStudent(nextStudent.id);
  }
  return <div className="class-student-detail">
    <div className="class-section-heading">
      <div><h3>Student {student.id}</h3><p>{record.pages.length} {record.pages.length === 1 ? "page" : "pages"} · {record.analysis.needs_review.length} to check</p></div>
      <span className="class-total"><strong>{mark(record.totals.graded)} / {mark(record.totals.maximum)}</strong><small>Marks counted</small></span>
      <a className="button secondary compact" href={`${API}/api/v1${path}/report.pdf`}><ArrowDownToLine size={16} />Download student report</a>
    </div>
    <details className="booklet-list answer-analysis"><summary>Answer sheet analysis</summary>
      <p>{record.totals.automatic} graded by MarkWise · {record.analysis.reviewed} checked by the teacher · {record.analysis.needs_review.length} to check</p>
      <dl>
        <dt>Full marks</dt><dd>{record.analysis.full_credit.join(", ") || "None yet"}</dd>
        <dt>Partial marks</dt><dd>{record.analysis.partial_credit.join(", ") || "None yet"}</dd>
        <dt>Zero marks</dt><dd>{record.analysis.no_credit.join(", ") || "None"}</dd>
        <dt>Questions to review</dt><dd>{record.analysis.needs_review.join(", ") || "All reviewed"}</dd>
      </dl>
      <a className="text-button" href={`${API}/api/v1${path}/paper.pdf`}>Download original booklet</a>
    </details>
    <div className="question-picker">
      <label>Question<select value={question.id} onChange={event => { setSelected(event.target.value); setFeedback(""); }}>
        {record.questions.map(item => {
          const state = item.status === "blank" ? "Unanswered" : item.mark === null ? "Needs checking" :
            (item.status === "automatic" ? "MarkWise " : item.status === "suggested" ? "Check suggestion " : "Teacher ") +
            mark(item.mark) + "/" + mark(item.marks);
          return <option value={item.id} key={item.id}>{item.id} · {state}</option>;
        })}
      </select></label>
      {(nextQuestion || nextStudent) && <button type="button" className="button secondary" onClick={() => {
        setFeedback("");
        advance(record);
      }}>Next to check</button>}
    </div>
    <p className="visually-hidden" role="status">{feedback}</p>
    <QuestionMark key={`${question.id}:${record.revision}:${question.status}:${question.criterion_marks.join("|")}`} path={path} question={question} record={record}
      onSave={updated => {
        setRecord(updated);
        setFeedback(question.id + " saved.");
        if (needsCheck(question)) advance(updated);
        else setSelected(question.id);
        refresh();
      }} />
  </div>;
}

export default function StudentResults({ exam, refresh }: { exam: Exam; refresh: () => Promise<void> }) {
  const [studentId, setStudentId] = useState("");
  const [grading, setGrading] = useState(false);
  const [gradeRun, setGradeRun] = useState(0);
  const [gradeMessage, setGradeMessage] = useState("");
  const [gradeError, setGradeError] = useState("");
  const controller = useRef<AbortController | null>(null);
  const studentsToCheck = exam.students.filter(item => checksLeft(item) > 0);
  const student = exam.students.find(item => item.id === studentId) ?? studentsToCheck[0] ?? exam.students[0];
  const studentIndex = studentsToCheck.findIndex(item => item.id === student?.id);
  const nextStudent = studentsToCheck[studentIndex + 1] ?? (studentIndex > 0 ? studentsToCheck[0] : undefined);
  const totalChecks = exam.students.reduce((total, item) => total + checksLeft(item), 0);
  const automaticallyGraded = exam.students.reduce((total, item) => total + (item.totals?.automatic ?? 0), 0);
  const partlyGraded = exam.students.reduce((total, item) => total + (item.totals?.partial_automatic ?? 0), 0);
  const hasWrittenAnswers = exam.rubric.some(question => question.kind === "rubric");

  useEffect(() => () => controller.current?.abort(), []);

  async function gradeClass() {
    if (controller.current) return;
    const run = new AbortController();
    controller.current = run;
    setGrading(true);
    setGradeError("");
    let graded = 0;
    let unusable = 0;
    let localGraded = 0;
    let fallbackReason: string | null = null;
    let localModel = "DeBERTa";
    try {
      for (const [index, item] of exam.students.entries()) {
        if (run.signal.aborted) return;
        setGradeMessage(`Grading student ${index + 1} of ${exam.students.length}${fallbackReason ? " locally" : ""}…`);
        const result: WrittenGradingResult = await request(
          `${EXAMS}/${exam.id}/students/${item.id}/grade-written`,
          { ...post({ exam_revision: exam.revision, local_only: fallbackReason !== null }), signal: run.signal },
        );
        graded += result.graded;
        unusable += result.unusable;
        localGraded += result.deberta_graded;
        fallbackReason ??= result.fallback_reason;
        localModel = result.local_model;
      }
      const messages = [];
      if (graded) messages.push(`Qwen checked ${graded} written ${graded === 1 ? "answer" : "answers"}.`);
      if (fallbackReason) messages.push(fallbackReason, `MarkWise continued locally using ${localModel}.`);
      else if (unusable) messages.push(`MarkWise used ${localModel} for ${unusable} ${unusable === 1 ? "answer" : "answers"} with unusable Qwen results.`);
      if (localGraded) messages.push(`DeBERTa awarded or explained marks on ${localGraded} ${localGraded === 1 ? "answer" : "answers"}.`);
      setGradeMessage(messages.join(" ") || "Grading complete. Saved marks are up to date.");
    } catch (error) {
      if (!run.signal.aborted) {
        setGradeMessage("");
        setGradeError(errorText(error));
      }
    } finally {
      if (!run.signal.aborted) {
        await refresh();
        setGradeRun(value => value + 1);
        setGrading(false);
      }
      controller.current = null;
    }
  }

  return <>
    <div className="class-section-heading">
      <div><h2>{totalChecks > 0 ? "Answers to check" : "Class marks"}</h2>
        {exam.rubric.length > 0 && student && <p aria-live="polite">
          {automaticallyGraded} fully graded by MarkWise{partlyGraded > 0 && " · " + partlyGraded + " partly graded"} · {totalChecks} {totalChecks === 1 ? "answer" : "answers"} to check
        </p>}
      </div>
      {exam.rubric.length > 0 && student && <a className="button secondary" href={`${API}/api/v1${EXAMS}/${exam.id}/reports.zip`}>
        <ArrowDownToLine size={17} />Download all student reports
      </a>}
    </div>
    {!exam.rubric.length ? <p className="class-section-body">Approve the teacher’s marking rules to allocate marks.</p> :
      !student ? <p className="class-section-body">Upload student scans and review the page groups to start grading.</p> :
      <>
        {hasWrittenAnswers && <div className="class-results-note">
          <button type="button" className="button primary" disabled={grading} onClick={() => void gradeClass()}>
            {grading ? "Grading…" : "Grade written answers"}
          </button>
          <p className="class-hint">{exam.hosted_grading
            ? "OpenRouter receives answer text and marking rules. MarkWise switches to local grading if Qwen is unavailable."
            : "OpenRouter is unavailable. MarkWise will grade locally."}</p>
          {gradeMessage && <p role="status">{gradeMessage}</p>}
          {gradeError && <p role="alert" className="class-error">{gradeError}</p>}
        </div>}
        {exam.unassigned.length > 0 && <p className="class-results-note page-alert">
          {exam.unassigned.length === 1 ? "One page still needs assignment." : `${exam.unassigned.length} pages still need assignment.`} Drafts reflect the pages currently grouped for each student.
        </p>}
        {totalChecks > 0 && student && checksLeft(student) === 0 && <div className="review-next-student">
          <button type="button" className="button primary" onClick={() => setStudentId(studentsToCheck[0].id)}>Go to answers to check</button>
        </div>}
        <label className="student-picker">Choose a student<select value={student.id} onChange={e => setStudentId(e.target.value)}>
          {exam.students.map(s => <option key={s.id} value={s.id}>{s.id} {s.name} · {checksLeft(s) > 0 ? checksLeft(s) + " to check" : "Done"}</option>)}</select></label>
        <details className="booklet-list"><summary>View class marks</summary>
        <a className="text-button" href={API + "/api/v1" + EXAMS + "/" + exam.id + "/marks.csv"}>Download class marks CSV</a>
        <div className="class-table-wrap">
          <table className="class-table">
            <thead><tr><th scope="col">Student number</th><th scope="col">Pages</th><th scope="col">Marks counted</th><th scope="col">Graded by MarkWise</th><th scope="col">To check</th></tr></thead>
            <tbody>{exam.students.map(item => <tr key={item.id} className={item.id === student.id ? "class-active-row" : ""}>
              <th scope="row"><button className="text-button" aria-current={item.id === student.id ? "true" : undefined}
                onClick={() => setStudentId(item.id)}>{item.id}</button></th>
              <td>{item.pages.length}</td>
              <td>{item.totals && `${mark(item.totals.graded)} / ${mark(item.totals.maximum)}`}</td>
              <td>{item.totals?.automatic}</td>
              <td>{checksLeft(item)}</td>
            </tr>)}</tbody>
          </table>
        </div>
        </details>
        <StudentReview key={`${student.id}:${student.pages.map(page => page.key).join()}:${JSON.stringify(exam.rubric)}`}
          exam={exam} student={student} refresh={refresh} nextStudent={nextStudent} openStudent={setStudentId} gradeRun={gradeRun} />
      </>}
  </>;
}
