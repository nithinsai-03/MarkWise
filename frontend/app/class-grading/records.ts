import type { Region, Status } from "../reader";

export type Role = "students" | "question-paper" | "marking-guide";
export type ExamName = { id: string; name: string };
export type ExamFile = { id: string; role: Role; name: string; status: Status; page_count: number; error: string | null };
export type Scan = {
  key: string; name: string; number: number; url: string; width: number; height: number;
  names: string[]; admission_numbers: string[]; positions: number[]; barcodes: string[]; headers: string[]; flags: string[];
};
export type StudentScan = Scan & { regions: Region[] };
export type Assignment = { student_id: string; student_name?: string | null; page_number?: number | null; role: "main" | "additional" };
export type Totals = { allocated: string; graded: string; maximum: string; automatic: number; partial_automatic: number; pending: number; suggested: number };
export type Student = { id: string; name: string | null; pages: Scan[]; totals: Totals | null };
export type Rule = {
  id: string; prompt: string; kind: "mcq" | "exact" | "rubric"; marks: string; accepted: string[];
  criteria: { label: string; marks: string; keywords?: string[]; model_answer?: string }[];
};
export type Exam = ExamName & {
  revision: number; files: ExamFile[]; rubric: Rule[]; students: Student[];
  hosted_grading: boolean;
  excluded: Scan[]; unassigned: (Scan & { reason: string })[]; assignments: Record<string, Assignment>;
};
export type RubricData = {
  revision: number; approved: Rule[]; suggestions: Rule[]; outline: { id: string; prompt: string }[];
  question_text: string; guide_text: string; ready: boolean;
};
export type QuestionResult = Rule & {
  status: "automatic" | "suggested" | "pending" | "reviewed" | "blank";
  answer: string; mark: string | null; page_key: string | null; region: number | null;
  criterion_marks: (string | null)[];
  automatic_mark: string | null;
  keyword_mark: string | null;
  keyword_matches: (string | null)[];
  reason: string;
  note: string;
  criterion_reasons: {
    label: string; maximum: string; mark: string | null; detail: string; automatic: boolean;
    expected: string[]; model: "Qwen" | "DeBERTa" | null;
  }[];
  candidates: { page_key: string; region: number; answer: string }[];
};
export type StudentResult = {
  student_id: string; source: string; revision: number; pages: StudentScan[];
  questions: QuestionResult[]; totals: Totals;
  analysis: { reviewed: number; full_credit: string[]; partial_credit: string[]; no_credit: string[]; needs_review: string[] };
};

export type WrittenGradingResult = {
  graded: number; unusable: number; fallback_reason: string | null;
  local_model: "DeBERTa" | "phrase matching"; deberta_graded: number;
};

export const EXAMS = "/exams";

export function errorText(error: unknown) {
  return error instanceof Error ? error.message : "That action could not be completed. Try again.";
}
export function post(body: object): RequestInit {
  return { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}

export function mark(value: string) {
  return Number(value).toLocaleString("en-IN", { maximumFractionDigits: 2 });
}

export const ruleLabel = { mcq: "Multiple choice", exact: "Exact or fill-in", rubric: "Written answer" };
