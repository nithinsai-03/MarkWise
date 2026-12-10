"use client";

import { ArrowDownToLine, ArrowRight } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { API, request } from "../reader";
import { errorText, EXAMS, post, type Assignment, type Exam, type Scan } from "./records";
import { ScanPreview } from "./student-results";

function AssignPage({ scan, exam, initial, onSave }: {
  scan: Scan; exam: Exam; initial?: Assignment; onSave: () => void;
}) {
  const [number, setNumber] = useState(initial?.student_id ?? (scan.barcodes.length === 1 ? scan.barcodes[0] : ""));
  const [role, setRole] = useState<Assignment["role"]>(initial?.role ?? (scan.barcodes.length ? "main" : "additional"));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const numberField = useRef<HTMLInputElement>(null);

  useEffect(() => {
    numberField.current?.focus();
  }, []);

  async function assign(assignment: Assignment | null) {
    setBusy(true);
    setError("");
    try {
      await request(`${EXAMS}/${exam.id}/pages/${scan.key}/assignment`, post({ revision: exam.revision, assignment }));
      onSave();
    } catch (error) {
      setError(errorText(error));
    } finally {
      setBusy(false);
    }
  }

  return <div className="class-dual">
    <section className="class-evidence">
      <div className="pane-header"><h3>{scan.name} · Page {scan.number}</h3>
        <a className="text-button" href={`${API}${scan.url}`} target="_blank" rel="noreferrer">Open scan</a></div>
      <ScanPreview key={scan.key} page={scan} />
    </section>
    <form className="class-question-body" onSubmit={event => { event.preventDefault(); void assign({ student_id: number.trim(), role }); }}>
      <h3>Assign this page</h3>
      {scan.barcodes.length > 0 && <p className="class-hint">Barcode values read: {scan.barcodes.join(", ")}</p>}
      {scan.headers.length > 0 && <p className="class-hint">Page header: {scan.headers.join(" · ")}</p>}
      <label>Student number<input ref={numberField} required inputMode="numeric" pattern="[0-9]{1,24}" value={number} maxLength={24}
        onChange={event => setNumber(event.target.value)} /></label>
      <label>Page type<select value={role} onChange={event => setRole(event.target.value as Assignment["role"])}>
        <option value="additional">Additional sheet</option><option value="main">Main sheet</option>
      </select></label>
      {error && <p className="page-alert" role="alert">{error}</p>}
      <div className="class-materials">
        <button className="button primary" disabled={busy || !number.trim()}>{busy ? "Saving…" : "Save assignment"}</button>
        {exam.assignments[scan.key] && <button className="button secondary" type="button" disabled={busy} onClick={() => void assign(null)}>Use automatic match</button>}
      </div>
    </form>
  </div>;
}

export default function PageGroups({ exam, refresh }: { exam: Exam; refresh: () => Promise<void> }) {
  const [selection, setSelection] = useState<string | null>(null);
  const student = exam.students.find(item => item.pages.some(page => page.key === selection));
  const page = student?.pages.find(scan => scan.key === selection) ?? exam.unassigned.find(scan => scan.key === selection);
  const pageRole = student?.pages[0].key === selection ? "main" : "additional";

  return <>
    <div className="class-section-heading">
      <div><h2>Page groups</h2><p>Check each student’s main sheet and additional pages before using the draft marks.</p></div>
      {exam.unassigned.length > 0 && <span className="status needs_review">{exam.unassigned.length} to assign</span>}
    </div>
    <div className="class-section-body">
      {exam.unassigned.length > 0 && <section className="class-unassigned"><h3>Pages to assign</h3>
        <ul className="class-file-list">{exam.unassigned.map(scan => <li key={scan.key}>
          <div><strong>{scan.name} · Page {scan.number}</strong><small>{scan.reason}</small></div>
          <button className="button secondary compact" onClick={() => setSelection(scan.key)}>Assign page <ArrowRight size={15} /></button>
        </li>)}</ul>
      </section>}
      {exam.students.length ? <section className="class-groups"><h3>Matched students</h3>
        {exam.students.map(item => <details key={item.id}>
          <summary>Student {item.id} <small>{item.pages.length} {item.pages.length === 1 ? "page" : "pages"}</small></summary>
          <ul className="class-file-list">{item.pages.map((scan, index) => <li key={scan.key}>
            <div><strong>{index === 0 ? "Main sheet" : `Additional sheet ${index}`}</strong><small>{scan.name} · Scan page {scan.number}</small></div>
            <button className="text-button" onClick={() => setSelection(scan.key)}>Review page</button>
          </li>)}</ul>
          <a className="button secondary compact" href={`${API}/api/v1${EXAMS}/${exam.id}/students/${item.id}/paper.pdf`}>
            <ArrowDownToLine size={16} />Download split PDF
          </a>
        </details>)}
      </section> : <p className="class-hint">Matched students will appear after MarkWise reads a main-sheet barcode or you assign a main sheet.</p>}
    </div>
    {page && <section className="class-assignment" aria-label="Page assignment">
      <AssignPage key={page.key} scan={page} exam={exam}
        initial={exam.assignments[page.key] ?? (student ? { student_id: student.id, role: pageRole } : undefined)}
        onSave={() => { setSelection(null); void refresh(); }} />
    </section>}
  </>;
}
