import type { Region, Status } from "../reader";

export type Role = "students" | "question-paper" | "marking-guide";
export type ExamName = { id: string; name: string };
export type ExamFile = { id: string; role: Role; name: string; status: Status; page_count: number; error: string | null };
export type Scan = {
  key: string; name: string; number: number; url: string; width: number; height: number;
  barcodes: string[]; headers: string[]; flags: string[];
};
export type StudentScan = Scan & { regions: Region[] };
export type Assignment = { student_id: string; role: "main" | "additional" };
export type Totals = { allocated: string; maximum: string; pending: number; suggested: number };
export type Student = { id: string; pages: Scan[]; totals: Totals | null };
export type Rule = {
  id: string; prompt: string; kind: "mcq" | "exact" | "rubric"; marks: string; accepted: string[];
  criteria: { label: string; marks: string }[];
};
export type Exam = ExamName & {
  revision: number; files: ExamFile[]; rubric: Rule[]; students: Student[];
  unassigned: (Scan & { reason: string })[]; assignments: Record<string, Assignment>;
};
export type RubricData = {
  revision: number; approved: Rule[]; suggestions: Rule[]; outline: { id: string; prompt: string }[];
  question_text: string; guide_text: string; ready: boolean;
};
export type QuestionResult = Rule & {
  status: "suggested" | "pending" | "reviewed" | "blank";
  answer: string; mark: string | null; page_key: string | null; region: number | null;
  criterion_marks: string[];
  candidates: { page_key: string; region: number; answer: string }[];
};
export type StudentResult = {
  student_id: string; source: string; revision: number; pages: StudentScan[];
  questions: QuestionResult[]; totals: Totals;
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

export const ruleLabel = { mcq: "Multiple choice", exact: "Exact or fill-in", rubric: "Teacher-marked criteria" };
