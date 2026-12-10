"use client";

import { ArrowDownToLine, Check, FileScan } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { API, request, type Region } from "../reader";
import {
  errorText, EXAMS, mark, post, ruleLabel, type Exam, type QuestionResult, type Scan,
  type Student, type StudentResult,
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

function QuestionMark({ question, record, path, onSave }: {
  question: QuestionResult; record: StudentResult; path: string; onSave: (record: StudentResult) => void;
}) {
  const [answer, setAnswer] = useState(question.answer);
  const [pageKey, setPageKey] = useState(question.page_key ?? "");
  const [region, setRegion] = useState<number | null>(question.region);
  const [criteria, setCriteria] = useState(question.criteria.map((_, index) => question.criterion_marks[index] ?? ""));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const page = record.pages.find(scan => scan.key === pageKey) ?? record.pages[0];
  const canReview = Boolean(pageKey) && (question.kind === "rubric" ? criteria.every(value => value !== "") : answer.trim().length > 0);

  async function save(status: "reviewed" | "blank" | "pending") {
    setError("");
    setBusy(true);
    try {
      const updated = await request<StudentResult>(`${path}/review`, post({
        source: record.source, revision: record.revision, question_id: question.id, status, answer,
        page_key: pageKey || null, region, criterion_marks: status === "reviewed" && question.kind === "rubric" ? criteria : [],
      }));
      onSave(updated);
    } catch (error) {
      setError(errorText(error));
    } finally {
      setBusy(false);
    }
  }

  return <form className="class-question" onSubmit={event => { event.preventDefault(); void save("reviewed"); }}>
    <fieldset disabled={busy}>
      <legend className="visually-hidden">Grade {question.id}</legend>
      <div className="class-dual">
        <section className="class-evidence">
          <div className="pane-header"><div className="pane-title"><FileScan size={17} /><h3>Answer evidence</h3></div>
            <a className="text-button" href={`${API}${page.url}`} target="_blank" rel="noreferrer">Open scan</a>
          </div>
          <ScanPreview key={page.key} page={page} region={region === null ? undefined : page.regions[region]} />
          <div className="class-fields">
            <label>Source page<select value={pageKey} onChange={event => { setPageKey(event.target.value); setRegion(null); }}>
              <option value="">Select a page</option>
              {record.pages.map((item, index) => <option key={item.key} value={item.key}>
                {index === 0 ? "Main sheet" : `Additional sheet ${index}`} · {item.name} (scan page {item.number})
              </option>)}
            </select></label>
            {pageKey && <label>Evidence line<select value={region ?? ""} onChange={event => {
              const index = event.target.value === "" ? null : Number(event.target.value);
              setRegion(index);
              if (index !== null) setAnswer(question.candidates.find(item => item.page_key === pageKey && item.region === index)?.answer ?? page.regions[index].text);
            }}>
              <option value="">Use full page</option>
              {page.regions.map((item, index) => <option key={index} value={index}>{index + 1}. {item.text}</option>)}
            </select></label>}
          </div>
        </section>
        <section className="class-question-body">
          <p className="class-hint">{ruleLabel[question.kind]} · {mark(question.marks)} {Number(question.marks) === 1 ? "mark" : "marks"} possible</p>
          <h3>{question.id}{question.prompt && `. ${question.prompt}`}</h3>
          <label>Answer to evaluate<textarea rows={3} value={answer} maxLength={4000}
            onChange={event => setAnswer(event.target.value)} placeholder="Read the answer on the scan" /></label>
          {question.kind === "rubric" ? <div className="class-criteria">
            <h4>Award marks for each criterion</h4>
            {question.criteria.map((criterion, index) => <label key={index}>
              <span>{criterion.label} <small>Up to {mark(criterion.marks)} {Number(criterion.marks) === 1 ? "mark" : "marks"}</small></span>
              <input aria-label={`Marks for ${criterion.label}`} type="number" min="0" max={criterion.marks} step="0.01"
                value={criteria[index]} onChange={event => {
                  setCriteria(current => current.map((value, position) => position === index ? event.target.value : value));
                }} />
            </label>)}
          </div> : <p className="class-key"><strong>Accepted answers</strong> {question.accepted.join(" · ")}</p>}
          <p className="class-mark-status">
            {question.mark === null ? "Pending review" :
              `${question.status === "suggested" ? "Suggested" : question.status === "blank" ? "Confirmed blank" : "Reviewed"} · ${mark(question.mark)} / ${mark(question.marks)}`}
          </p>
          {error && <p className="page-alert" role="alert">{error}</p>}
          <div className="class-materials">
            <button type="submit" className="button primary" disabled={!canReview}><Check size={16} />{busy ? "Saving…" : "Save reviewed mark"}</button>
            <button type="button" className="button secondary" disabled={!pageKey} onClick={() => void save("blank")}>Confirm blank</button>
            <button type="button" className="text-button" onClick={() => void save("pending")}>Leave pending</button>
          </div>
        </section>
      </div>
    </fieldset>
  </form>;
}

function StudentReview({ exam, student, refresh }: { exam: Exam; student: Student; refresh: () => void }) {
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
  }, [path, reload]);

  const question = record?.questions.find(item => item.id === selected) ?? record?.questions[0];
  if (!record || !question) return <div className="class-section-body">
    <p role={error ? "alert" : "status"}>{error || "Loading student answers…"}</p>
    {error && <button className="button secondary" onClick={() => { setError(""); setReload(value => value + 1); }}>Retry</button>}
  </div>;
  return <div className="class-student-detail">
    <div className="class-section-heading">
      <div><h3>Student {student.id}</h3><p>{record.pages.length} {record.pages.length === 1 ? "page" : "pages"} · {record.totals.pending} pending {record.totals.pending === 1 ? "question" : "questions"}</p></div>
      <span className="class-total"><strong>{mark(record.totals.allocated)} / {mark(record.totals.maximum)}</strong><small>Draft marks allocated</small></span>
      <a className="button secondary compact" href={`${API}/api/v1${path}/paper.pdf`}><ArrowDownToLine size={16} />Download split PDF</a>
    </div>
    <div className="grade-questions class-question-nav" aria-label="Student questions">
      {record.questions.map(item => <button key={item.id} aria-pressed={item.id === question.id}
        onClick={() => { setSelected(item.id); setFeedback(""); }}>
        <strong>{item.id}</strong><small>{item.mark === null ? "Pending" : `${mark(item.mark)} / ${mark(item.marks)}`}</small>
      </button>)}
    </div>
    <p className="visually-hidden" role="status">{feedback}</p>
    <QuestionMark key={`${question.id}:${record.revision}`} path={path} question={question} record={record}
      onSave={updated => { setRecord(updated); setFeedback(`${question.id} review saved.`); refresh(); }} />
  </div>;
}

export default function StudentResults({ exam, refresh }: { exam: Exam; refresh: () => void }) {
  const [studentId, setStudentId] = useState("");
  const student = exam.students.find(item => item.id === studentId) ?? exam.students[0];
  return <>
    <div className="class-section-heading">
      <div><h2>Results</h2><p>Review draft marks and open the original pages for each student.</p></div>
      {exam.rubric.length > 0 && student && <a className="button secondary" href={`${API}/api/v1${EXAMS}/${exam.id}/marks.csv`}>
        <ArrowDownToLine size={17} />Export draft marks
      </a>}
    </div>
    {!exam.rubric.length ? <p className="class-section-body">Approve the teacher’s marking rules to allocate marks.</p> :
      !student ? <p className="class-section-body">Upload student scans and review the page groups to start grading.</p> :
      <>
        {exam.unassigned.length > 0 && <p className="class-results-note page-alert">
          {exam.unassigned.length === 1 ? "One page still needs assignment." : `${exam.unassigned.length} pages still need assignment.`} Drafts reflect the pages currently grouped for each student.
        </p>}
        <div className="class-table-wrap">
          <table className="class-table">
            <thead><tr><th scope="col">Student number</th><th scope="col">Pages</th><th scope="col">Draft marks</th><th scope="col">Pending</th><th scope="col">Suggested</th></tr></thead>
            <tbody>{exam.students.map(item => <tr key={item.id} className={item.id === student.id ? "class-active-row" : ""}>
              <th scope="row"><button className="text-button" aria-current={item.id === student.id ? "true" : undefined}
                onClick={() => setStudentId(item.id)}>{item.id}</button></th>
              <td>{item.pages.length}</td>
              <td>{item.totals && `${mark(item.totals.allocated)} / ${mark(item.totals.maximum)}`}</td>
              <td>{item.totals?.pending}</td>
              <td>{item.totals?.suggested}</td>
            </tr>)}</tbody>
          </table>
        </div>
        <StudentReview key={`${student.id}:${student.pages.map(page => page.key).join()}:${JSON.stringify(exam.rubric)}`}
          exam={exam} student={student} refresh={refresh} />
      </>}
  </>;
}
