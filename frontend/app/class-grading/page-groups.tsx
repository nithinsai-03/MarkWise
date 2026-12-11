"use client";

import { useState } from "react";
import { API, request } from "../reader";
import { errorText, EXAMS, post, type Assignment, type Exam, type Scan } from "./records";
import { ScanPreview } from "./student-results";

function ReviewPage({ exam, page, initial, refresh, close }: {
  exam: Exam; page: Scan; initial?: Assignment; refresh: () => Promise<void>; close: () => void;
}) {
  const [number, setNumber] = useState(initial?.student_id ?? (page.admission_numbers.length === 1 ? page.admission_numbers[0] : ""));
  const [name, setName] = useState(initial?.student_name ?? page.names[0] ?? "");
  const [position, setPosition] = useState(String(initial?.page_number ?? page.positions[0] ?? (initial?.role === "main" ? 1 : "")));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function save(exclude: boolean, reset = false) {
    setBusy(true);
    setError("");
    try {
      const assignment = exclude || reset ? null : { student_id: number.trim().toUpperCase(), student_name: name.trim() || null, page_number: Number(position),
        role: Number(position) === 1 ? "main" : "additional" };
      await request(`${EXAMS}/${exam.id}/pages/${page.key}/assignment`, post({ revision: exam.revision, assignment, exclude }));
      await refresh();
      close();
    } catch (err) { setError(errorText(err)); }
    finally { setBusy(false); }
  }
  return <div className="class-dual">
    <div className="class-evidence"><a className="text-button" href={`${API}${page.url}`} target="_blank" rel="noreferrer">Open full scan</a>
      <ScanPreview page={page} /></div>
    <form className="class-question-body" onSubmit={event => { event.preventDefault(); void save(false); }}>
      <p>{page.name} · Scan page {page.number}</p>
      {page.names.length > 0 && <p>Name on page <strong>{page.names.join(" / ")}</strong></p>}
      <label>Admission number<input required maxLength={24} pattern="[A-Za-z0-9][A-Za-z0-9_\-]{0,23}" value={number}
        onChange={event => setNumber(event.target.value)} /></label>
      <label>Student name (if shown)<input maxLength={160} value={name} onChange={event => setName(event.target.value)} /></label>
      <label>Page number<input type="number" min={1} max={999} required value={position} onChange={event => setPosition(event.target.value)} /></label>
      <button className="button primary" disabled={busy}>Save page</button>
      <button className="text-button" type="button" disabled={busy} onClick={() => void save(true)}>Set this page aside</button>
      {exam.assignments[page.key] && <button type="button" disabled={busy} className="text-button" onClick={() => void save(false, true)}>Use the scanned header again</button>}
      {error && <p role="alert">{error}</p>}
    </form></div>;
}

export default function PageGroups({ exam, refresh }: { exam: Exam; refresh: () => Promise<void> }) {
  const [selection, setSelection] = useState("");
  const groups = exam.students;
  const pages = [...exam.unassigned, ...exam.excluded, ...groups.flatMap(s => s.pages)];
  const page = pages.find(p => p.key === selection) ?? exam.unassigned[0];
  const issue = exam.unassigned.find(p => p.key === page?.key);
  const owner = groups.find(s => s.pages.some(p => p.key === page?.key));
  const index = owner?.pages.findIndex(p => p.key === page?.key) ?? -1;
  const initial = page && (exam.assignments[page.key]?.student_id ? exam.assignments[page.key] : owner ?
    { student_id: owner.id, role: index === 0 ? "main" as const : "additional" as const, page_number: index + 1 } : undefined);
  return <>
    <div className="class-section-heading"><div><h2>{exam.unassigned.length ? "Check unclear pages" : groups.length ? "Pages grouped by student" : "Check pages"}</h2>
      <p>{exam.unassigned.length ? `${exam.unassigned.length} to check. Read the header and confirm where this page belongs.` :
        groups.length ? `${groups.length} students · ${groups.reduce((n,s) => n + s.pages.length, 0)} pages grouped` : "Add student papers to see their booklets here."}</p></div></div>
    {page && <div className="class-section-body">
      {exam.unassigned.length > 1 && <label>Page to check<select value={issue?.key ?? ""} onChange={e => setSelection(e.target.value)}>
        {!issue && <option value="">Choose a page</option>}
        {exam.unassigned.map(p => <option key={p.key} value={p.key}>{p.name} · Scan page {p.number}</option>)}</select></label>}
      {issue && <p className="page-alert">{issue.reason}</p>}
      <ReviewPage key={page.key} page={page} exam={exam} initial={initial} refresh={refresh} close={() => setSelection("")} />
      {selection && <button className="text-button" onClick={() => setSelection("")}>Close page</button>}
    </div>}
    {groups.length > 0 && <details className="booklet-list"><summary>View {groups.length} student booklets</summary>
      {groups.map(s => <details className="booklet-row" key={s.id}><summary>{s.id} {s.name} · {s.pages.length} {s.pages.length === 1 ? "page" : "pages"}</summary>
        <div className="class-materials">{s.pages.map((p,i) => <button key={p.key} className="button secondary" onClick={() => setSelection(p.key)}>Check page {i+1}</button>)}
        <a href={`${API}/api/v1${EXAMS}/${exam.id}/students/${s.id}/paper.pdf`}>Download booklet</a></div></details>)}</details>}
    {exam.excluded.length > 0 && <details className="booklet-list"><summary>Pages set aside ({exam.excluded.length})</summary>
      {exam.excluded.map(p => <button className="button secondary" key={p.key} onClick={() => setSelection(p.key)}>Check scan page {p.number} · {p.name}</button>)}</details>}
  </>;
}
