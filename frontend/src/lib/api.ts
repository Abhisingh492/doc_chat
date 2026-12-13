import type {
  AgentStep,
  ApiErrorBody,
  ChatDone,
  Citation,
  IngestProgressEvent,
  IngestReady,
  IngestWarning,
  NodeEvent,
  RegisteredDocument,
} from "./types";
import { MAX_INGEST_CALLS, STREAM_IDLE_TIMEOUT_MS } from "./limits";
import { readSse } from "./sse";

export const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(
    public body: ApiErrorBody,
    public status: number,
  ) {
    super(body.message);
  }
}

const NETWORK_ERROR: ApiErrorBody = {
  code: "network_error",
  message: "Can't reach the server. Check your connection and try again.",
};

async function request(path: string, init: RequestInit = {}, token?: string): Promise<Response> {
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, { ...init, headers });
  } catch {
    throw new ApiError(NETWORK_ERROR, 0);
  }
  if (!res.ok) {
    let body: ApiErrorBody = { code: "http_error", message: `Request failed (${res.status}).` };
    try {
      const json = await res.json();
      if (json?.error?.message) body = json.error;
    } catch {
      /* keep default */
    }
    throw new ApiError(body, res.status);
  }
  return res;
}

const STALLED: ApiErrorBody = {
  code: "stream_stalled",
  message: "The server stopped responding. Please retry.",
};

/** Aborts when nothing is received for `timeoutMs`; `touch()` on every sign of life. */
function idleWatchdog(timeoutMs: number, outer?: AbortSignal) {
  const controller = new AbortController();
  let fired = false;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const touch = () => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      fired = true;
      controller.abort();
    }, timeoutMs);
  };
  const onOuter = () => controller.abort();
  outer?.addEventListener("abort", onOuter);
  touch();
  return {
    signal: controller.signal,
    touch,
    stalled: () => fired,
    dispose: () => {
      clearTimeout(timer);
      outer?.removeEventListener("abort", onOuter);
    },
  };
}

export async function registerDocument(input: {
  blob_url: string;
  filename: string;
  size_bytes: number;
  content_type: string | null;
}): Promise<RegisteredDocument> {
  const res = await request("/api/documents", { method: "POST", body: JSON.stringify(input) });
  return res.json();
}

export interface IngestHandlers {
  onProgress: (p: IngestProgressEvent) => void;
  onWarning: (w: IngestWarning) => void;
}

/** Drives ingestion to completion, following `continue` cursors. */
export async function ingestDocument(
  documentId: string,
  token: string,
  handlers: IngestHandlers,
  signal?: AbortSignal,
  maxCalls = MAX_INGEST_CALLS,
): Promise<IngestReady> {
  let cursor: string | null = null;
  for (let call = 0; call < maxCalls; call++) {
    const wd = idleWatchdog(STREAM_IDLE_TIMEOUT_MS, signal);
    let next: string | null = null;
    try {
      const res = await request(
        `/api/documents/${documentId}/ingest`,
        { method: "POST", body: JSON.stringify({ cursor }), signal: wd.signal },
        token,
      );
      for await (const ev of readSse(res, wd.signal, wd.touch)) {
        const data = ev.data as Record<string, unknown>;
        if (ev.event === "progress") handlers.onProgress(data as unknown as IngestProgressEvent);
        else if (ev.event === "warning") handlers.onWarning(data as unknown as IngestWarning);
        else if (ev.event === "continue") next = String(data.cursor);
        else if (ev.event === "ready") return data as unknown as IngestReady;
        else if (ev.event === "error") throw new ApiError(data as unknown as ApiErrorBody, 200);
      }
    } catch (err) {
      if (wd.stalled()) throw new ApiError(STALLED, 0);
      throw err;
    } finally {
      wd.dispose();
    }
    if (wd.stalled()) throw new ApiError(STALLED, 0);
    if (!next) throw new ApiError({ code: "stream_ended", message: "Processing stopped unexpectedly. Please retry." }, 200);
    cursor = next;
  }
  throw new ApiError({ code: "timeout", message: "Processing is taking too long. Please try a smaller file." }, 200);
}

export async function getDocumentStatus(documentId: string, token: string) {
  const res = await request(`/api/documents/${documentId}`, {}, token);
  return res.json() as Promise<{ status: "processing" | "ready"; chunk_count: number; indexed_count: number }>;
}

export async function deleteDocument(documentId: string, token: string): Promise<void> {
  await request(`/api/documents/${documentId}`, { method: "DELETE" }, token);
}

export async function fetchDocumentFile(documentId: string, token: string): Promise<string> {
  const res = await request(`/api/documents/${documentId}/file`, {}, token);
  return URL.createObjectURL(await res.blob());
}

export interface ChatHandlers {
  onStep: (s: AgentStep) => void;
  onNode?: (n: NodeEvent) => void;
  onCitations: (c: Citation[]) => void;
  onToken: (t: string) => void;
}

export async function streamChat(
  token: string,
  body: { message_id: string; message: string; history: { role: string; content: string }[] },
  handlers: ChatHandlers,
  signal?: AbortSignal,
): Promise<ChatDone> {
  const wd = idleWatchdog(STREAM_IDLE_TIMEOUT_MS, signal);
  try {
    const res = await request("/api/chat", { method: "POST", body: JSON.stringify(body), signal: wd.signal }, token);
    for await (const ev of readSse(res, wd.signal, wd.touch)) {
      const data = ev.data as Record<string, unknown>;
      if (ev.event === "step") handlers.onStep(data as unknown as AgentStep);
      else if (ev.event === "node") handlers.onNode?.(data as unknown as NodeEvent);
      else if (ev.event === "citations") handlers.onCitations((data.citations as Citation[]) ?? []);
      else if (ev.event === "token") handlers.onToken(String(data.text ?? ""));
      else if (ev.event === "done") return data as unknown as ChatDone;
      else if (ev.event === "error") throw new ApiError(data as unknown as ApiErrorBody, 200);
    }
  } catch (err) {
    if (wd.stalled()) throw new ApiError(STALLED, 0);
    throw err;
  } finally {
    wd.dispose();
  }
  if (wd.stalled()) throw new ApiError(STALLED, 0);
  throw new ApiError({ code: "stream_ended", message: "The answer was cut off. Please retry." }, 200);
}

export async function sendFeedback(
  token: string,
  body: { message_id: string; value: "up" | "down"; comment?: string },
): Promise<boolean> {
  try {
    const res = await request("/api/feedback", { method: "POST", body: JSON.stringify(body) }, token);
    const json = await res.json();
    return Boolean(json.recorded);
  } catch {
    return false;
  }
}

export function describeError(err: unknown): ApiErrorBody {
  if (err instanceof ApiError) return err.body;
  if (err instanceof DOMException && err.name === "AbortError") return { code: "aborted", message: "Cancelled." };
  return { code: "unknown", message: err instanceof Error ? err.message : "Something went wrong." };
}

export function friendlyRetry(err: ApiErrorBody): string | null {
  if (!err.retry_after_s) return null;
  const s = Math.ceil(err.retry_after_s);
  if (s < 90) return `Try again in about ${s} seconds.`;
  const m = Math.ceil(s / 60);
  if (m < 90) return `Try again in about ${m} minutes.`;
  return `Try again in about ${Math.ceil(m / 60)} hours.`;
}
