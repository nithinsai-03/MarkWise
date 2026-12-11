"use client";

import { ArrowLeft, ArrowRight, Barcode, FileText, Plus, UploadCloud } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { formatFileSize, request, statusLabel } from "../reader";
import { SignOutButton, useTeacher } from "../teacher-session";
import MarkingGuide from "./marking-guide";
import PageGroups from "./page-groups";
import StudentResults from "./student-results";
import { errorText, EXAMS, post, type Exam, type ExamFile, type ExamName, type Role } from "./records";
import "./workspace.css";

const stages = ["Add papers", "Check pages", "Review marks"] as const;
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
  const choices = [
    { role: "students" as const, title: "Student answer sheets", hint: "Add the class scans. Each page should show the admission number, name and page number." },
    { role: "question-paper" as const, title: "Question paper", hint: "Add the questions the class answered." },
    { role: "marking-guide" as const, title: "Teacher’s answer sheet", hint: "Add the answers and the marks for each question." },
  ];
  const [editing, setEditing] = useState<Role | null>(null);
  const [closed, setClosed] = useState(false);
  const firstMissing = choices.find(choice => !exam.files.some(file => file.role === choice.role))?.role;
  const open = editing ?? (closed ? null : firstMissing);
  return <div className="class-section-body"><h2>Add your papers</h2>
    {choices.map(({role,title,hint}) => {
      const files = exam.files.filter(f => f.role === role);
      const active = open === role;
      return <section className="paper-choice" key={role}>
        <button className="paper-toggle" aria-expanded={active} onClick={() => { setClosed(true); setEditing(active ? null : role); }}>
          <span>{title}</span><small>{files.some(f => f.status === "failed") ? "Check file" : files.length ? "Added" : "Choose file"} {active ? "−" : "+"}</small>
        </button>
        <div hidden={!active}><p>{hint}</p><UploadFiles exam={exam} role={role} label={title} refresh={refresh} /></div>
      </section>;
    })}
  </div>;
}

function ExamWorkspace({ current }: { current: ExamName }) {
  const [exam, setExam] = useState<Exam | null>(null);
  const [stage, setStage] = useState<Stage>("Add papers");
  const [error, setError] = useState("");
  const [editingGuide, setEditingGuide] = useState(false);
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

      {exam && <p aria-live="polite">{exam.students.length} matched {exam.students.length === 1 ? "student" : "students"}
        {exam.unassigned.length > 0 && ` · ${exam.unassigned.length} ${exam.unassigned.length === 1 ? "page" : "pages"} to assign`}
        {processing && " · Files are processing"}</p>}
    </div>
    {error && <div className="notice" role="alert"><span>{error}</span><button className="text-button" onClick={() => void refresh()}>Refresh</button></div>}
    {!exam ? <p role="status">Loading class exam…</p> : <>
      <nav className="class-stages" aria-label="Class grading workflow">
        {stages.map(name => <button key={name} type="button" aria-current={stage === name ? "step" : undefined}
          onClick={() => setStage(name)}><span>{stages.indexOf(name) + 1}</span>{name}</button>)}
      </nav>
      <section className="review class-panel" aria-label={stage}>
        {stage === "Add papers" && <ClassUploads exam={exam} refresh={refresh} />}
        {stage === "Check pages" && <PageGroups exam={exam} refresh={refresh} />}
        {stage === "Review marks" && <>
          {exam.rubric.length > 0 && <button className="text-button guide-edit" onClick={() => setEditingGuide(!editingGuide)}>
            {editingGuide ? "Back to student marks" : "Edit marking guide"}</button>}
          {editingGuide || !exam.rubric.length ? <MarkingGuide exam={exam} reload={refresh} /> : <StudentResults exam={exam} refresh={refresh} />}
        </>}
        {stage !== "Review marks" && <div className="step-next"><button className="button primary"
          onClick={() => setStage(stage === "Add papers" ? "Check pages" : "Review marks")}>
          {stage === "Add papers" ? "Continue to pages" : "Continue to marks"} →</button></div>}
      </section>
    </>}
  </>;
}

export default function ClassGrading() {
  const session = useTeacher();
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
      setActive(current => items.some(item => item.id === current) ? current : "");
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
    <a className="skip-link" href="#class-workspace">Skip to My Exams</a>
    <header className="topbar"><a href="/" className="brand" aria-label="MarkWise home">
      <span className="brand-mark"><Barcode size={19} /></span><span>Mark<span className="brand-dot">Wise</span></span>
    </a><div className="topbar-actions"><a className="guide-button" href="/reader" aria-label="Answer sheet reader">
      <FileText size={17} /><span className="teacher-reader-label">Answer sheet reader</span>
    </a><SignOutButton /></div></header>
    <main className="content class-workspace" id="class-workspace" tabIndex={-1}>
      {current && <button type="button" className="text-button exam-back" onClick={() => setActive("")}>
        <ArrowLeft size={16} />My Exams
      </button>}
      <div className="intro">
        <div><h1>{current?.name ?? "My Exams"}</h1>
          {current ? <p>Add your papers, check each booklet, then review the marks.</p>
            : session && <p>{session.teacher.email}</p>}
        </div>
        {!current && exams !== null && !newExam && <button className="button primary" onClick={() => setNewExam(true)}>
          <Plus size={18} />New exam
        </button>}
      </div>
      {!current && newExam && <form className="class-create" onSubmit={event => { event.preventDefault(); void create(); }}>
        <label>Exam name<input placeholder="8B Science midterm" maxLength={140} value={name} required autoFocus
          onChange={event => setName(event.target.value)} /></label>
        <button type="submit" className="button primary" disabled={!name.trim() || creating}>{creating ? "Creating…" : "Create exam"}</button>
        <button type="button" className="button secondary" disabled={creating} onClick={() => {
          setNewExam(false);
          setError("");
        }}>Cancel</button>
      </form>}
      {error && <div className="notice" role="alert"><span>{error}</span>{exams === null &&
        <button className="text-button" onClick={() => { setError(""); setLoad(value => value + 1); }}>Retry</button>}</div>}
      {exams === null && !error && <p className="class-hint" role="status">Loading your exams…</p>}
      {!current && exams?.length === 0 && !newExam && <section className="exam-empty">
        <h2>No exams yet</h2>
        <p>Create an exam to add a question paper, marking guide, and student answer sheets.</p>
      </section>}
      {!current && !!exams?.length && <ul className="exam-list" aria-label="Your exams">
        {exams.map(item => <li key={item.id}>
          <button type="button" onClick={() => setActive(item.id)}>
            <span>{item.name}</span><ArrowRight size={18} aria-hidden="true" />
          </button>
        </li>)}
      </ul>}
      {current && <ExamWorkspace key={current.id} current={current} />}
    </main>
  </div>;
}
