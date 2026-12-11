"use client";

import { Check, Plus, X } from "lucide-react";
import { useEffect, useState } from "react";
import { API, request } from "../reader";
import { errorText, EXAMS, post, ruleLabel, type Exam, type RubricData, type Rule } from "./records";

type RuleInput = Omit<Rule, "accepted" | "criteria"> & { lines: string };
function editable(rule: Rule): RuleInput {
  return { id: rule.id, prompt: rule.prompt, kind: rule.kind, marks: rule.marks,
    lines: rule.kind === "rubric" ? rule.criteria.map(item => `${item.marks}: ${item.label}${item.keywords ? " => " + (item.keywords.join(" | ") || "manual") : ""}`).join("\n") : rule.accepted.join("\n") };
}

function MarkingEditor({ exam, data, reload }: { exam: Exam; data: RubricData; reload: () => void }) {
  const defaults = data.approved.length ? data.approved : data.suggestions;
  const [rules, setRules] = useState(defaults.map(editable));
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [saved, setSaved] = useState(false);
  const [revision, setRevision] = useState(data.revision);
  const [acknowledged, setAcknowledged] = useState(false);

  function edit(index: number, changes: Partial<RuleInput>) {
    setRules(current => current.map((item, position) => position === index ? { ...item, ...changes } : item));
    setAcknowledged(false);
    setSaved(false);
  }

  async function approve() {
    setFeedback("");
    setSaving(true);
    try {
      const questions = rules.map(rule => {
        const lines = rule.lines.split("\n").map(line => line.trim()).filter(Boolean);
        const sourceRule = [...data.approved, ...data.suggestions].find(item => item.id === rule.id);
        const criteria = rule.kind === "rubric" ? lines.map(line => {
          const match = /^(\d+(?:\.\d{1,2})?)\s*:\s*(\S.*)$/.exec(line);
          if (!match) throw new Error(`${rule.id || "A question"} needs “marks: description” on each criterion line.`);
          const [description, ...phrases] = match[2].split("=>");
          const label = description.trim();
          const custom = phrases.join("=>").trim();
          const source = sourceRule?.criteria.find(item => item.label === label && Number(item.marks) === Number(match[1]));
          return { marks: match[1], label, model_answer: source?.model_answer,
            keywords: phrases.length ? (custom === "manual" ? [] : custom.split("|").map(word => word.trim()).filter(Boolean)) : undefined };
        }) : [];
        const number = rule.id.trim().replace(/^q\s*/i, "").toLowerCase();
        return { id: `Q${number}`, prompt: rule.prompt, marks: rule.marks, kind: rule.kind,
          accepted: rule.kind === "rubric" ? [] : lines, criteria };
      });
      const result = await request<{ revision: number }>(`${EXAMS}/${exam.id}/rubric`, post({ revision, questions }));
      setRevision(result.revision);
      setSaved(true);
      reload();
    } catch (error) {
      setFeedback(errorText(error));
    } finally {
      setSaving(false);
    }
  }

  const missing = data.outline.filter(item => !rules.some(rule => rule.id.toLowerCase() === item.id.toLowerCase()));
  return <>
    <div className="class-section-heading">
      <div><h2>Marking rules</h2><p>Check the extracted rules against the teacher’s files. Add any questions the draft missed.</p></div>
      <span className={`status ${exam.rubric.length ? "ready" : "queued"}`}>{exam.rubric.length ? "Approved guide saved" : "Awaiting approval"}</span>
    </div>
    <div className="class-section-body">
      <div className="class-materials">
        {(["question-paper", "marking-guide"] as const).map(role => {
          const file = exam.files.find(item => item.role === role);
          return file && <a className="button secondary compact" key={role} href={`${API}/api/v1/uploads/${file.id}/original`}>
            {role === "question-paper" ? "Download question paper" : "Download teacher answer sheet"}
          </a>;
        })}
      </div>
      <details className="class-reference">
        <summary>Read extracted teacher documents</summary>
        <div><section><h3>Question paper</h3><pre>{data.question_text || "No text was extracted."}</pre></section>
          <section><h3>Teacher answer sheet and marks</h3><pre>{data.guide_text || "No text was extracted."}</pre></section></div>
      </details>
      {!data.ready && <p className="page-alert">Both teacher files must finish processing before you can approve the rules.</p>}
      {missing.length > 0 && <p className="page-alert">Questions detected without a rule: {missing.map(item => item.id).join(", ")}</p>}
      <form className="class-rule-form" onSubmit={event => { event.preventDefault(); void approve(); }}>
        <fieldset disabled={saving}>
          <legend className="visually-hidden">Marking rules</legend>
          {rules.map((rule, index) => <details className="rule-fold" key={index} open={!rule.id || undefined}><summary>{rule.id || "New question"} · {rule.marks || "0"} marks</summary><fieldset className="class-rule">
            <legend>{rule.id || "New question"}</legend>
            <div className="class-rule-fields">
              <label>Question number<input value={rule.id} required placeholder="Q1" onChange={event => edit(index, { id: event.target.value })} /></label>
              <label>Scoring method<select value={rule.kind} onChange={event => edit(index, { kind: event.target.value as Rule["kind"], lines: "" })}>
                {Object.entries(ruleLabel).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select></label>
              <label>Maximum marks<input type="number" min="0.01" max="1000" step="0.01" required value={rule.marks}
                onChange={event => edit(index, { marks: event.target.value })} /></label>
              <button type="button" className="icon-button" aria-label={`Remove rule ${index + 1}`}
                onClick={() => { setRules(current => current.filter((_, position) => position !== index)); setAcknowledged(false); setSaved(false); }}><X size={17} /></button>
            </div>
            <label>Question text <small>Optional</small><input value={rule.prompt} onChange={event => edit(index, { prompt: event.target.value })} /></label>
            <label>{rule.kind === "rubric" ? "Criteria and marks" : "Accepted answers"}
              <textarea required rows={2} value={rule.lines} onChange={event => edit(index, { lines: event.target.value })}
                placeholder={rule.kind === "rubric" ? "1: Names the correct process" : rule.kind === "mcq" ? "B" : "chlorophyll"} />
            </label>
            <p className="class-hint">{rule.kind === "rubric" ? "Enter marks and a description on each line. The marks must add up to the question maximum."
              : rule.kind === "mcq" ? "Enter one option letter per line." : "Enter one accepted wording per line."}</p>
            {rule.kind === "rubric" && <details className="class-reference">
              <summary>Set keywords for a criterion</summary>
              <p>MarkWise can use the teacher’s wording from the guide. Add phrases to look for using the example below.</p>
              <pre>1: Chloroplast difference =&gt; plant cells contain chloroplasts | chloroplasts are absent in animal cells</pre>
              <p>Separate accepted phrases with |. Use =&gt; manual for a criterion the teacher will score from the scan.</p>
            </details>}
          </fieldset></details>)}
          {!rules.length && <p className="class-hint">Add your first rule or upload a structured teacher guide to prefill the question list.</p>}
          <div className="class-materials">
            <button type="button" className="button secondary" onClick={() => {
              const next = missing[0];
              setRules(current => [...current, { id: next?.id ?? "", prompt: next?.prompt ?? "", kind: "mcq", marks: "1", lines: "" }]);
              setAcknowledged(false);
              setSaved(false);
            }}><Plus size={16} />Add question</button>
            {data.suggestions.length > 0 && <button type="button" className="button secondary" onClick={() => {
              setRules(data.suggestions.map(editable)); setAcknowledged(false); setSaved(false);
            }}>Use extracted rules</button>}
          </div>
          <label className="class-check">
            <input type="checkbox" checked={acknowledged} onChange={event => setAcknowledged(event.target.checked)} />
            <span>I checked the question numbers, accepted answers, and marks. These rules cover the questions to grade.</span>
          </label>
          {feedback && <p className="page-alert" role="alert">{feedback}</p>}
          {saved && <p className="class-success" role="status"><Check size={16} />Marking rules approved. Draft marks are available in Results.</p>}
          {exam.rubric.length > 0 && !saved && <p className="class-hint">Changing the approved rules starts a new draft for the class.</p>}
          <button type="submit" className="button primary" disabled={!data.ready || !acknowledged || !rules.length || saved}>
            {saving ? "Saving rules…" : "Approve marking rules"}
          </button>
        </fieldset>
      </form>
    </div>
  </>;
}

export default function MarkingGuide({ exam, reload }: { exam: Exam; reload: () => void }) {
  const [loaded, setLoaded] = useState<{ sources: string; data: RubricData } | null>(null);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const sources = exam.files.filter(file => file.role !== "students").map(file => `${file.id}:${file.status}`).join();
  useEffect(() => {
    const controller = new AbortController();
    request<RubricData>(`${EXAMS}/${exam.id}/rubric`, { signal: controller.signal }).then(data => {
      if (!controller.signal.aborted) setLoaded({ sources, data });
    }).catch(error => {
      if (!controller.signal.aborted) setError(errorText(error));
    });
    return () => controller.abort();
  }, [exam.id, sources, retry]);

  if (error) return <div className="class-section-body"><p className="page-alert" role="alert">{error}</p>
    <button className="button secondary" onClick={() => { setError(""); setRetry(value => value + 1); }}>Retry loading the guide</button>
  </div>;
  return loaded?.sources === sources ? <MarkingEditor key={sources} exam={exam} data={loaded.data} reload={reload} /> :
    <p className="class-section-body" role="status">Reading teacher documents…</p>;
}
