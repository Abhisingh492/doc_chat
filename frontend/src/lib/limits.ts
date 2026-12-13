// Client-side mirror of the backend limits. The backend re-checks everything.
export const MAX_FILE_MB = Number(process.env.NEXT_PUBLIC_MAX_FILE_MB ?? "10");
export const MAX_FILE_BYTES = Math.floor(MAX_FILE_MB * 1024 * 1024);

const num = (value: string | undefined, fallback: number) => {
  const n = Number(value);
  return Number.isFinite(n) && n > 0 ? n : fallback;
};

// UI tunables (inlined at build time). Keep MAX_QUESTION_CHARS / HISTORY_TURNS in line with the backend.
export const MAX_QUESTION_CHARS = num(process.env.NEXT_PUBLIC_MAX_QUESTION_CHARS, 4000);
export const HISTORY_TURNS = num(process.env.NEXT_PUBLIC_HISTORY_TURNS, 6);
export const MAX_INGEST_CALLS = num(process.env.NEXT_PUBLIC_MAX_INGEST_CALLS, 30);
export const MULTIPART_THRESHOLD_BYTES = num(process.env.NEXT_PUBLIC_MULTIPART_THRESHOLD_MB, 4) * 1024 * 1024;
export const STORED_MESSAGES = num(process.env.NEXT_PUBLIC_STORED_MESSAGES, 60);
// Abort a stream that has sent nothing (not even a heartbeat) for this long. Keep it well above
// the backend's SSE_HEARTBEAT_S (15 s by default).
export const STREAM_IDLE_TIMEOUT_MS = num(process.env.NEXT_PUBLIC_STREAM_IDLE_TIMEOUT_S, 60) * 1000;
// Open the live orchestration graph beside the chat on wide screens (phones always start closed).
export const GRAPH_PANEL_OPEN = (process.env.NEXT_PUBLIC_GRAPH_PANEL_OPEN ?? "true").toLowerCase() !== "false";

export const ACCEPTED_TYPES: Record<string, string> = {
  ".pdf": "application/pdf",
  ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
};

export const ACCEPTED_MIME_TYPES = Array.from(new Set(Object.values(ACCEPTED_TYPES)));
export const ACCEPT_ATTRIBUTE = Object.keys(ACCEPTED_TYPES).join(",");

export function extensionOf(name: string): string {
  const dot = name.lastIndexOf(".");
  return dot >= 0 ? name.slice(dot).toLowerCase() : "";
}

/** Returns an error message, or null when the file passes the client-side checks. */
export function checkFile(file: File): string | null {
  const ext = extensionOf(file.name);
  if (!ACCEPTED_TYPES[ext]) {
    return "Unsupported file type. Upload a PDF, DOCX, XLSX, PNG or JPG file.";
  }
  if (file.size === 0) return "This file is empty.";
  if (file.size > MAX_FILE_BYTES) return `Files can be at most ${MAX_FILE_MB} MB.`;
  return null;
}
