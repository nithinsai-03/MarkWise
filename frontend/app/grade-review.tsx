"use client";

import { AlertCircle, Check, ChevronDown, FileScan, ListChecks, LoaderCircle } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { imageSource, LOCAL_SAMPLE, request, type Detail, type Page } from "./reader";

type Evidence = { page: number; region: number | null };
type Decision = "pending" | "confirmed" | "blank";
type Question = {
  id: string;
  kind: "mcq" | "fill_blank";
  prompt: string;
  options: string[];
  accepted: string[];
  points: number;
  match_hint: string;
  review: { status: Decision; answer: string; evidence: Evidence | null };
  mark: number | null;
  saved: boolean;
};
type Draft = {
  title: string;
  source_version: string;
  revision: number;
  questions: Question[];
  earned: number;
  reviewed_points: number;
  max_points: number;
  pending: number;
};

function gradeStatus(question: Question) {
  if (question.mark === null) return "Pending review";
  if (question.review.status === "blank") return "Confirmed blank";
  return question.mark === question.points ? "Correct" : "Incorrect";
}

function EvidenceScan({ sheet, page, evidence }: { sheet: Detail; page: Page; evidence: Evidence | null }) {
  const region = evidence?.region == null ? null : page.regions[evidence.region];
  const box = useRef<HTMLDivElement>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const source = imageSource(page, false, sheet.id === LOCAL_SAMPLE);
  const [failedSource, setFailedSource] = useState<string | null>(null);

  useEffect(() => {
    if (!box.current || !scroller.current) return;
    const regionRect = box.current.getBoundingClientRect();
    const panel = scroller.current.getBoundingClientRect();
    scroller.current.scrollTop += regionRect.top - panel.top - panel.height / 3;
  }, [evidence]);

  return <div className="grade-scan scan-area" ref={scroller} tabIndex={0} aria-label={`Original scan, page ${page.number}`}>
    {failedSource === source ? <p className="page-alert" role="alert">The source scan could not load. Reopen the draft and try again.</p> :
      <div className="sheet" style={{ width: "92%", aspectRatio: `${page.width} / ${page.height}` }}>
        {/* Keep the image and the evidence in the same coordinate space. */}
        <img src={source} width={page.width} height={page.height}
          alt={`Original answer sheet, page ${page.number}`} onError={() => setFailedSource(source)} />
        {region && <div className="region-box" ref={box} aria-hidden="true" style={{
          left: `${region.bbox[0] * 100}%`, top: `${region.bbox[1] * 100}%`,
          width: `${region.bbox[2] * 100}%`, height: `${region.bbox[3] * 100}%`,
        }} />}
      </div>}
  </div>;
}

function QuestionReview({ sheet, draft, question, onSave, onReload }: {
  sheet: Detail; draft: Draft; question: Question; onSave: (value: Draft) => void; onReload: () => void;
}) {
  const [answer, setAnswer] = useState(question.review.answer);
  const [evidence, setEvidence] = useState(question.review.evidence);
  const [scanPage, setScanPage] = useState(question.review.evidence?.page ?? sheet.pages[0].number);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const page = sheet.pages.find(item => item.number === scanPage) ?? sheet.pages[0];
  const evidenceValue = evidence === null ? "" : evidence.region === null ? "page" : String(evidence.region);

  function selectEvidence(value: string) {
    setError("");
    if (value === "" || value === "page") {
      setEvidence(value === "page" ? { page: page.number, region: null } : null);
      return;
    }
    const index = Number(value);
    setEvidence({ page: page.number, region: index });
    setAnswer(page.regions[index].text);
  }

  async function save(status: Decision) {
    setBusy(true);
    setError("");
    try {
      const updated = await request<Draft>(`/grading/${sheet.id}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question_id: question.id, source_version: draft.source_version, revision: draft.revision,
          status, answer, evidence,
        }),
      });
      onSave(updated);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not save this review.");
    } finally {
      setBusy(false);
    }
  }

  return <form className="grade-review" onSubmit={event => { event.preventDefault(); void save("confirmed"); }}>
    <fieldset disabled={busy}>
      <legend className="visually-hidden">Review {question.id}</legend>
      <div className="grade-grid">
        <section className="grade-source" aria-labelledby="grading-source-title">
          <div className="pane-header">
            <div className="pane-title"><FileScan size={17} /><h3 id="grading-source-title">Source evidence</h3></div>
            <label className="grade-page-choice">
              <span className="visually-hidden">Evidence page</span>
              <select value={page.number} onChange={event => {
                setScanPage(Number(event.target.value));
                setEvidence(null);
              }}>
                {sheet.pages.map(item => <option key={item.number} value={item.number}>Page {item.number}</option>)}
              </select>
              <ChevronDown size={14} aria-hidden="true" />
            </label>
          </div>
          <EvidenceScan key={page.number} sheet={sheet} page={page} evidence={evidence} />
          <label className="grade-field grade-evidence-field">
            <span>Evidence on page {page.number}</span>
            <select value={evidenceValue} onChange={event => selectEvidence(event.target.value)}>
              <option value="">Choose evidence</option>
              <option value="page">Use the full page</option>
              {page.regions.map((region, index) => <option key={index} value={index}>{index + 1}. {region.text}</option>)}
            </select>
          </label>
        </section>
        <section className="grade-answer" aria-labelledby="grading-question-title">
          <div className="grade-question-meta">
            <span>{question.id} · {question.kind === "mcq" ? "Multiple choice" : "Fill in the blank"}</span>
            <span>{question.points} {question.points === 1 ? "mark" : "marks"}</span>
          </div>
          <h3 id="grading-question-title">{question.prompt}</h3>
          {question.options.length > 0 && <ol className="grade-options" type="A">
            {question.options.map(option => <li key={option}>{option}</li>)}
          </ol>}
          <label className="grade-field">
            <span>Answer to score</span>
            <input value={answer} maxLength={500} onChange={event => setAnswer(event.target.value)}
              placeholder={question.kind === "mcq" ? "Enter a single choice" : "Enter the answer from the scan"} />
          </label>
          <p className="grade-hint">{question.saved ? "Review the evidence before changing the saved decision." : question.match_hint}</p>
          <dl className="grade-key">
            <dt>Sample key</dt>
            <dd>{question.accepted.map(value => question.kind === "mcq"
              ? `${value}. ${question.options[value.charCodeAt(0) - 65]}` : value).join(" or ")}</dd>
          </dl>
          {question.saved && <p className={`grade-result ${question.mark === question.points ? "grade-correct" : ""}`}>
            {gradeStatus(question)}{question.mark !== null && ` · ${question.mark} / ${question.points}`}
          </p>}
          {error && <div className="page-alert" role="alert"><AlertCircle size={16} />
            <span>{error}</span><button type="button" className="text-button" onClick={onReload}>Reload draft</button>
          </div>}
          <div className="grade-actions">
            <button className="button primary" type="submit" disabled={!answer.trim() || !evidence}>
              {busy ? <LoaderCircle size={16} className="spin" /> : <Check size={16} />} Confirm and score
            </button>
            <button className="button secondary" type="button" disabled={!evidence} onClick={() => void save("blank")}>Confirm blank</button>
            <button className="text-button" type="button" onClick={() => void save("pending")}>Save for review</button>
          </div>
          {!evidence && <p className="grade-hint">Select a line or the full page before confirming a mark.</p>}
        </section>
      </div>
    </fieldset>
  </form>;
}

export default function GradeReview({ sheet }: { sheet: Detail }) {
  const [draft, setDraft] = useState<Draft | null>(null);
  const [questionId, setQuestionId] = useState("Q1");
  const [loading, setLoading] = useState(0);
  const [error, setError] = useState("");
  const [announcement, setAnnouncement] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    request<Draft>(`/grading/${sheet.id}`, { signal: controller.signal })
      .then(value => { if (!controller.signal.aborted) setDraft(value); })
      .catch(failure => {
        if (!controller.signal.aborted) setError(failure instanceof Error ? failure.message : "Could not load the draft.");
      });
    return () => controller.abort();
  }, [sheet.id, loading]);

  function reload() {
    setDraft(null);
    setError("");
    setAnnouncement("");
    setLoading(value => value + 1);
  }

  if (!draft) return <div className="viewer-empty" aria-live="polite">
    {error ? <AlertCircle size={24} /> : <LoaderCircle size={24} className="spin" />}
    <h3>{error ? "Grading draft unavailable" : "Loading grading draft"}</h3>
    {error && <><p>{error}</p><button className="button secondary" onClick={reload}>Retry loading</button></>}
  </div>;

  const question = draft.questions.find(item => item.id === questionId) ?? draft.questions[0];

  return <div className="grading">
    <div className="grade-heading">
      <div>
        <h3><ListChecks size={19} /> {draft.title} grading</h3>
        <p>Review the two objective questions against the synthetic sample key.</p>
      </div>
      <div className="grade-score">
        <span>{draft.pending > 0 ? "Reviewed subtotal" : "Draft score"}</span>
        <strong>{draft.reviewed_points > 0 ? `${draft.earned} / ${draft.reviewed_points}` : "—"}</strong>
        <span>{draft.pending > 0 ? `${draft.pending} pending · ${draft.max_points} marks possible` : "Both questions reviewed"}</span>
      </div>
    </div>
    <div className="grade-questions" aria-label="Questions">
      {draft.questions.map(item => <button type="button" key={item.id} aria-pressed={item.id === question.id}
        onClick={() => setQuestionId(item.id)}>
        <span><strong>{item.id}</strong> {item.kind === "mcq" ? "Multiple choice" : "Fill in the blank"}</span>
        <small>{item.mark === null ? "Pending" : `${item.mark} / ${item.points}`}</small>
      </button>)}
    </div>
    <span className="visually-hidden" role="status">{announcement}</span>
    <QuestionReview key={`${question.id}:${draft.revision}`} sheet={sheet} draft={draft} question={question}
      onReload={reload} onSave={updated => {
        setDraft(updated);
        setAnnouncement(`${question.id} review saved. ${updated.pending} pending.`);
        const saved = updated.questions.find(item => item.id === question.id);
        const next = updated.questions.find(item => item.id !== question.id && item.mark === null);
        if (saved?.mark != null && next) {
          setQuestionId(current => current === question.id ? next.id : current);
        }
      }} />
  </div>;
}
