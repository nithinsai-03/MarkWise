import samplePages from "../public/sample/preview.json";

const localHost = typeof window !== "undefined" && window.location.hostname === "localhost" ? "localhost" : "127.0.0.1";
export const API = process.env.NEXT_PUBLIC_GRADYN_API ?? `http://${localHost}:8000`;
export const LOCAL_SAMPLE = "sample-preview";
export const SESSION_EXPIRED = "markwise-session-expired";

export type Status = "queued" | "processing" | "ready" | "needs_review" | "failed";
export type Region = { text: string; bbox: [number, number, number, number]; confidence: number };
export type Page = {
  number: number;
  width: number;
  height: number;
  text: string;
  confidence: number | null;
  regions: Region[];
  flags: string[];
  provider: string | null;
  recognition_seconds: number | null;
  provider_cost_inr: number | null;
  image_url: string;
};
export type Upload = {
  id: string;
  name: string;
  media_type: string;
  bytes: number;
  sample: boolean;
  can_grade?: boolean;
  status: Status;
  page_count: number;
  pages_processed: number;
  created_at: string;
  error: string | null;
  processing_seconds: number | null;
};
export type Detail = Upload & { pages: Page[] };
export type Uploads = { uploads: Upload[]; stats: { files: number; pages: number; attention: number } };

export const SAMPLE: Detail = {
  id: LOCAL_SAMPLE,
  name: "Class 8 Science.pdf",
  media_type: "application/pdf",
  bytes: 0,
  sample: true,
  can_grade: true,
  status: "ready",
  page_count: samplePages.length,
  pages_processed: samplePages.length,
  created_at: "",
  error: null,
  processing_seconds: null,
  pages: samplePages.map(page => ({
    ...page,
    regions: page.regions.map(({ bbox: [x, y, width, height], ...region }) => ({
      ...region, bbox: [x, y, width, height],
    })),
  })),
};

export const statusLabel: Record<Status, string> = {
  ready: "Ready",
  processing: "Processing",
  queued: "Queued",
  needs_review: "Needs review",
  failed: "Failed",
};

export function imageSource(page: Page, enhanced: boolean, sample: boolean) {
  if (sample) return enhanced ? page.image_url.replace(".jpg", "-enhanced.jpg") : page.image_url;
  return `${API}${page.image_url}${enhanced ? "&enhanced=true" : ""}`;
}

export class RequestError extends Error {
  constructor(message: string, public status: number) {
    super(message);
  }
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API}/api/v1${path}`, { cache: "no-store", credentials: "include", ...init });
  } catch {
    throw new Error("MarkWise couldn’t connect. Check the connection and try again.");
  }
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    const validation = Array.isArray(error.detail) ? error.detail[0]?.msg : undefined;
    const message = typeof error.detail === "string" ? error.detail : validation;
    if (response.status === 401 && !path.startsWith("/auth/") && typeof window !== "undefined") {
      window.dispatchEvent(new Event(SESSION_EXPIRED));
    }
    throw new RequestError(
      typeof message === "string" ? message.replace(/^Value error, /, "") : `Request failed (${response.status}).`,
      response.status,
    );
  }
  return response.json();
}

export function formatFileSize(size: number) {
  return size >= 1024 * 1024 ? `${(size / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(size / 1024))} KB`;
}

export function uploadDate(timestamp: string) {
  return new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })
    .format(new Date(timestamp));
}
