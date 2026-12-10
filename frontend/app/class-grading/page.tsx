"use client";

import { ArrowLeft, Barcode, ClipboardList, FileStack, FileText, Plus, UploadCloud } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { formatFileSize, request, statusLabel } from "../reader";
import MarkingGuide from "./marking-guide";
import PageGroups from "./page-groups";
import StudentResults from "./student-results";
import { errorText, EXAMS, post, type Exam, type ExamFile, type ExamName, type Role } from "./records";
import "./workspace.css";

const stages = ["Uploads", "Page groups", "Marking rules", "Results"] as const;
type Stage = typeof stages[number];

function UploadFiles({ exam, role, label, refresh }: { exam: Exam; role: Role; label: string; refresh: () => Promise<void> }) {
  const [chosen, setChosen] = useState<File[]>([]);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const listed = exam.files.filter(item => item.role === role);
  const studentFiles = role === "students";

  async function upload() {
    setBusy(true);
    setMessage("");
    const failures = [];
    const errors = [];
    for (const file of chosen) {
      const body = new FormData();
      body.append("file", file);
      try {
        await request<ExamFile>(`${EXAMS}/${exam.id}/files/${role}`, { method: "POST", body });
      } catch (error) {
        failures.push(file);
        errors.push(`${file.name} — ${errorText(error)}`);
      }
    }
    setChosen(failures);
    if (input.current) input.current.value = "";
    if (errors.length) setMessage(errors.join("\n"));
    try {
      await refresh();
    } finally {
      setBusy(false);
    }
  }

  async function retry(file: ExamFile) {
    setBusy(true);
    setMessage("");
    try {
      await request(`/uploads/${file.id}/retry`, { method: "POST" });
      await refresh();
    } catch (error) {
      setMessage(errorText(error));
    } finally {
      setBusy(false);
    }
  }

  return <div className="class-uploader">
    <form onSubmit={event => { event.preventDefault(); void upload(); }}>
      <label>{label}
        <input type="file" ref={input} accept=".pdf,.jpg,.jpeg,.png" multiple={studentFiles} disabled={busy}
          onChange={event => { setChosen(Array.from(event.target.files ?? [])); setMessage(""); }} />
      </label>
      {chosen.length > 0 && <p className="class-hint">
        {chosen.length === 1 ? `${chosen[0].name} · ${formatFileSize(chosen[0].size)}` : `${chosen.length} files selected`}
      </p>}
      {role !== "students" && listed.length > 0 && <p className="class-hint">Replacing this file requires a new approval of the marking rules.</p>}
      <button type="submit" className="button secondary compact" disabled={busy || !chosen.length}>
        <UploadCloud size={16} />{busy ? "Working…" : studentFiles ? "Upload student scans" : listed.length ? "Replace document" : "Upload document"}
      </button>
    </form>
    {message && <p className="page-alert class-error" role="alert">{message}</p>}
    {listed.length > 0 && <ul className="class-file-list" aria-label={`${label} uploads`}>
      {listed.map(file => <li key={file.id}>
        <FileText size={16} />
        <div><strong>{file.name}</strong><small>{file.error || `${file.page_count} ${file.page_count === 1 ? "page" : "pages"}`}</small></div>
        <span className={`status ${file.status}`}><i />{statusLabel[file.status]}</span>
        {(file.status === "failed" || file.status === "needs_review") && <button className="text-button" disabled={busy}
          onClick={() => void retry(file)}>Retry</button>}
      </li>)}
    </ul>}
  </div>;
}

function ClassUploads({ exam, refresh }: { exam: Exam; refresh: () => Promise<void> }) {
  return <>
    <div className="class-section-heading">
      <div><h2>Uploads</h2><p>Add the two sets of documents for this class exam.</p></div>
    </div>
    <div className="class-upload-grid">
      <section>
        <h3><FileStack size={19} />Students’ answer sheets</h3>
        <p>Upload a batch PDF, individual PDFs, or photos. You can include main and additional sheets in the same batch.</p>
        <p className="class-format"><Barcode size={17} />The main sheet needs a numeric barcode. On additional sheets, write the same number near the top, for example <strong>Student ID: 00421</strong>.</p>
        <UploadFiles exam={exam} role="students" label="Batch of student scans" refresh={refresh} />
        <p className="class-hint">Up to 180 pages and 100 MB per PDF. More files can be added to the same exam.</p>
      </section>
      <section>
        <h3><ClipboardList size={19} />Teacher’s documents</h3>
        <p>Upload the question paper and the teacher’s answer sheet with the marking instructions for each question.</p>
        <UploadFiles exam={exam} role="question-paper" label="Question paper" refresh={refresh} />
        <UploadFiles exam={exam} role="marking-guide" label="Teacher answer sheet and marking guide" refresh={refresh} />
        <details className="class-reference">
          <summary>Example guide format for automatic extraction</summary>
          <pre>{`Q1 | mcq | 1 | B\nQ2 | exact | 1 | chlorophyll\nQ3 | rubric | 2 | 1: Names the process; 1: Explains the role of light`}</pre>
          <p className="class-hint">For other formats, read the extracted text and enter the rules in Marking rules.</p>
        </details>
      </section>
    </div>
  </>;
}

function ExamWorkspace({ current }: { current: ExamName }) {
  const [exam, setExam] = useState<Exam | null>(null);
  const [stage, setStage] = useState<Stage>("Uploads");
  const [error, setError] = useState("");
  const ticket = useRef(0);
  const refresh = useCallback(async () => {
    const requestId = ++ticket.current;
    try {
      const data = await request<Exam>(`${EXAMS}/${current.id}`);
      if (requestId === ticket.current) { setExam(data); setError(""); }
    } catch (error) {
      if (requestId === ticket.current) setError(errorText(error));
    }
  }, [current.id]);

  useEffect(() => {
    void refresh();
    return () => { ++ticket.current; };
  }, [refresh]);

  const processing = exam?.files.some(file => file.status === "processing" || file.status === "queued");
  useEffect(() => {
    if (!processing) return;
    const timer = setInterval(() => void refresh(), 2500);
    return () => clearInterval(timer);
  }, [processing, refresh]);

  return <>
    <div className="class-workspace-heading">
      <h2>{current.name}</h2>
      {exam && <p aria-live="polite">{exam.students.length} matched {exam.students.length === 1 ? "student" : "students"}
        {exam.unassigned.length > 0 && ` · ${exam.unassigned.length} ${exam.unassigned.length === 1 ? "page" : "pages"} to assign`}
        {processing && " · Files are processing"}</p>}
    </div>
    {error && <div className="notice" role="alert"><span>{error}</span><button className="text-button" onClick={() => void refresh()}>Refresh</button></div>}
    {!exam ? <p role="status">Loading class exam…</p> : <>
      <nav className="class-stages" aria-label="Class grading workflow">
        {stages.map(name => <button key={name} type="button" aria-current={stage === name ? "step" : undefined}
          onClick={() => setStage(name)}>{name}</button>)}
      </nav>
      <section className="review class-panel" aria-label={stage}>
        {stage === "Uploads" && <ClassUploads exam={exam} refresh={refresh} />}
        {stage === "Page groups" && <PageGroups exam={exam} refresh={refresh} />}
        {stage === "Marking rules" && <MarkingGuide exam={exam} reload={refresh} />}
        {stage === "Results" && <StudentResults exam={exam} refresh={refresh} />}
      </section>
    </>}
  </>;
}

export default function ClassGrading() {
  const [exams, setExams] = useState<ExamName[] | null>(null);
  const [active, setActive] = useState("");
  const [name, setName] = useState("");
  const [creating, setCreating] = useState(false);
  const [newExam, setNewExam] = useState(false);
  const [error, setError] = useState("");
  const [load, setLoad] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    request<ExamName[]>(EXAMS, { signal: controller.signal }).then(items => {
      if (controller.signal.aborted) return;
      setExams(items);
      setActive(current => items.some(item => item.id === current) ? current : items[0]?.id ?? "");
    }).catch(error => {
      if (!controller.signal.aborted) setError(errorText(error));
    });
    return () => controller.abort();
  }, [load]);

  async function create() {
    setCreating(true);
    setError("");
    try {
      const created = await request<ExamName>(EXAMS, post({ name }));
      setExams(current => [created, ...(current ?? [])]);
      setActive(created.id);
      setName("");
      setNewExam(false);
    } catch (error) {
      setError(errorText(error));
    } finally {
      setCreating(false);
    }
  }

  const current = exams?.find(item => item.id === active);
  return <div className="app">
    <a className="skip-link" href="#class-workspace">Skip to class grading</a>
    <header className="topbar"><a href="/" className="brand" aria-label="MarkWise home">
      <span className="brand-mark"><Barcode size={19} /></span><span>Mark<span className="brand-dot">Wise</span></span>
    </a><div className="topbar-actions"><a className="guide-button" href="/"><ArrowLeft size={17} />Answer sheet reader</a></div></header>
    <main className="content class-workspace" id="class-workspace" tabIndex={-1}>
      <div className="intro">
        <div><h1>Class grading</h1><p>Group student pages, approve the teacher’s marking rules, and review draft marks for the class.</p></div>
        {current && <button className="button primary" onClick={() => setNewExam(value => !value)} aria-expanded={newExam}><Plus size={18} />New class exam</button>}
      </div>
      {current && <label className="class-exam-switch">Class exam<select value={active} onChange={event => setActive(event.target.value)}>
        {exams?.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select></label>}
      {(newExam || exams?.length === 0) && <form className="class-create" onSubmit={event => { event.preventDefault(); void create(); }}>
        <label>Class exam name<input placeholder="8B Science midterm" maxLength={140} value={name} required
          onChange={event => setName(event.target.value)} /></label>
        <button type="submit" className="button primary" disabled={!name.trim() || creating}>{creating ? "Creating…" : "Create class exam"}</button>
      </form>}
      {error && <div className="notice" role="alert"><span>{error}</span>{exams === null &&
        <button className="text-button" onClick={() => { setError(""); setLoad(value => value + 1); }}>Retry</button>}</div>}
      {exams === null && !error && <p className="class-hint" role="status">Loading class exams…</p>}
      {current && <ExamWorkspace key={current.id} current={current} />}
    </main>
  </div>;
}
