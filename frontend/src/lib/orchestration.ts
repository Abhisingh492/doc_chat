// Live orchestration graph: the static layout of the agent (mirrors backend/app/agent/graph.py)
// and the fold from `node` SSE events to per-node runs and taken edges.

import type { AssistantMessage, NodeEvent, NodeStatus } from "./types";

export type NodeId =
  | "guard"
  | "understand"
  | "sheet_query"
  | "assistant"
  | "dense"
  | "bm25"
  | "fuse"
  | "rerank"
  | "grade"
  | "rewrite"
  | "answer"
  | "refuse";

/** What the UI shows for a node; "idle" = not reached, "stopped" = still running when the stream ended. */
export type ViewStatus = NodeStatus | "idle" | "stopped";

export interface NodeSpec {
  id: NodeId;
  label: string;
  /** One-line explanation for tooltips and the inspector. */
  role: string;
  x: number; // centre
  y: number; // centre
  w: number;
  llm?: boolean;
  terminal?: boolean;
}

export const VIEW_W = 440;
export const VIEW_H = 514;
export const NODE_H = 40;

export const START = { x: 220, y: 18, w: 128, h: 26 };
/** The parallel retrieval block that contains dense, BM25, fusion and rerank. */
export const GROUP = { x: 118, y: 174, w: 204, h: 204 };

export const NODES: NodeSpec[] = [
  { id: "guard", label: "Guardrail", role: "Blocks instruction-like messages before any model call", x: 220, y: 72, w: 140 },
  { id: "understand", label: "Understand & route", role: "Rewrites follow-ups and picks the route (document, spreadsheet or assistant)", x: 220, y: 130, w: 152, llm: true },
  { id: "sheet_query", label: "Sheet query", role: "Plans a safe calculation over the spreadsheet rows", x: 54, y: 206, w: 92, llm: true },
  { id: "assistant", label: "Persona reply", role: "Short in-character reply for messages addressed to the assistant", x: 386, y: 206, w: 92, llm: true, terminal: true },
  { id: "dense", label: "Dense search", role: "Semantic search with integrated embeddings (runs in parallel with BM25)", x: 166, y: 230, w: 84 },
  { id: "bm25", label: "BM25 search", role: "Keyword full-text search (runs in parallel with dense)", x: 274, y: 230, w: 84 },
  { id: "fuse", label: "RRF fusion", role: "Reciprocal rank fusion of both result lists", x: 220, y: 294, w: 128 },
  { id: "rerank", label: "Rerank", role: "Cross-encoder rerank of the fused candidates, with fallback", x: 220, y: 346, w: 128 },
  { id: "grade", label: "Evidence check", role: "Judges whether the passages answer the question", x: 220, y: 418, w: 140, llm: true },
  { id: "rewrite", label: "Rewrite query", role: "Rewrites the search for one retry", x: 386, y: 418, w: 92 },
  { id: "answer", label: "Write answer", role: "Streams the cited answer from the passages", x: 220, y: 486, w: 140, llm: true, terminal: true },
  { id: "refuse", label: "Not found", role: "Says the document does not answer this", x: 386, y: 486, w: 92, terminal: true },
];

export const NODE_BY_ID = new Map(NODES.map((n) => [n.id, n]));

export interface EdgeSpec {
  id: string;
  d: string;
  from: NodeId | "start" | "retrieve";
  to: NodeId | "retrieve";
  label?: { text: string; x: number; y: number; anchor?: "start" | "middle" | "end" };
}

// Orthogonal paths in viewBox coordinates. "retrieve" is the parallel block: edges into it end at
// its border, and the fan-out inside starts both searches at once.
export const EDGES: EdgeSpec[] = [
  { id: "start-guard", from: "start", to: "guard", d: "M220 31 V52" },
  { id: "guard-understand", from: "guard", to: "understand", d: "M220 92 V110" },
  { id: "understand-sheet_query", from: "understand", to: "sheet_query", d: "M220 150 V162 H54 V186", label: { text: "spreadsheet", x: 62, y: 158, anchor: "start" } },
  { id: "understand-assistant", from: "understand", to: "assistant", d: "M220 150 V162 H386 V186", label: { text: "assistant", x: 378, y: 158, anchor: "end" } },
  { id: "understand-retrieve", from: "understand", to: "retrieve", d: "M220 150 V174" },
  { id: "retrieve-dense", from: "retrieve", to: "dense", d: "M220 174 V200 H166 V210" },
  { id: "retrieve-bm25", from: "retrieve", to: "bm25", d: "M220 174 V200 H274 V210" },
  { id: "sheet_query-retrieve", from: "sheet_query", to: "retrieve", d: "M100 206 H118" },
  { id: "dense-fuse", from: "dense", to: "fuse", d: "M166 250 V262 H220 V274" },
  { id: "bm25-fuse", from: "bm25", to: "fuse", d: "M274 250 V262 H220 V274" },
  { id: "fuse-rerank", from: "fuse", to: "rerank", d: "M220 314 V326" },
  { id: "rerank-grade", from: "rerank", to: "grade", d: "M220 366 V398" },
  { id: "sheet_query-answer", from: "sheet_query", to: "answer", d: "M54 226 V486 H150" },
  { id: "grade-answer", from: "grade", to: "answer", d: "M220 438 V466", label: { text: "enough", x: 226, y: 455, anchor: "start" } },
  { id: "grade-rewrite", from: "grade", to: "rewrite", d: "M290 412 H340", label: { text: "weak", x: 315, y: 406, anchor: "middle" } },
  { id: "rewrite-retrieve", from: "rewrite", to: "retrieve", d: "M386 398 V256 H322", label: { text: "retry", x: 392, y: 330, anchor: "start" } },
  { id: "grade-refuse", from: "grade", to: "refuse", d: "M290 426 H312 V486 H340", label: { text: "still weak", x: 318, y: 452, anchor: "start" } },
];

export interface NodeRun {
  attempt: number;
  status: NodeStatus;
  start: number;
  end: number | null;
  detail: string | null;
  next: string | null;
}

export interface NodeView {
  spec: NodeSpec;
  runs: NodeRun[];
  status: ViewStatus;
  /** Detail of the latest run that has one. */
  detail: string | null;
}

export interface EdgeView {
  spec: EdgeSpec;
  taken: boolean;
  active: boolean;
}

export interface GraphView {
  nodes: Map<NodeId, NodeView>;
  edges: EdgeView[];
  /** Server ms of the latest event, or the live clock while streaming. */
  elapsed: number;
  live: boolean;
  /** Attempts in which dense and BM25 overlapped in time (the parallel fan-out). */
  parallelAttempts: number[];
  /** Both searches running right now. */
  parallelNow: boolean;
  lastEvent: NodeEvent | null;
  hasData: boolean;
}

const RETRIEVAL: NodeId[] = ["dense", "bm25"];

export function foldRuns(events: NodeEvent[]): Map<string, NodeRun[]> {
  const runs = new Map<string, NodeRun[]>();
  for (const ev of events) {
    const list = runs.get(ev.id) ?? [];
    let run = list.find((r) => r.attempt === ev.attempt);
    if (!run) {
      run = { attempt: ev.attempt, status: ev.status, start: ev.t_ms, end: null, detail: null, next: null };
      list.push(run);
      runs.set(ev.id, list);
    }
    run.status = ev.status;
    run.end = ev.status === "running" ? null : ev.t_ms;
    if (ev.detail) run.detail = ev.detail;
    if (ev.next) run.next = ev.next;
  }
  return runs;
}

function overlaps(a: NodeRun | undefined, b: NodeRun | undefined, now: number): boolean {
  if (!a || !b || a.status === "skipped" || b.status === "skipped") return false;
  const aEnd = a.end ?? now;
  const bEnd = b.end ?? now;
  return a.start <= bEnd && b.start <= aEnd;
}

/**
 * Derive what to draw. `now` is the live server-relative clock (ms) while streaming.
 * When the stream has ended, a node still marked running is shown as stopped (or failed on error).
 */
export function deriveGraph(message: AssistantMessage | null, now: number): GraphView {
  const events = message?.nodes ?? [];
  const live = message?.status === "streaming";
  const runs = foldRuns(events);
  const lastEvent = events.at(-1) ?? null;
  const elapsed = live ? Math.max(now, lastEvent?.t_ms ?? 0) : Math.max(lastEvent?.t_ms ?? 0, 0);

  const nodes = new Map<NodeId, NodeView>();
  for (const spec of NODES) {
    const list = runs.get(spec.id) ?? [];
    const latest = list.at(-1);
    let status: ViewStatus = latest ? latest.status : "idle";
    if (status === "running" && !live) status = message?.status === "error" ? "failed" : "stopped";
    const detail = [...list].reverse().find((r) => r.detail)?.detail ?? null;
    nodes.set(spec.id, { spec, runs: list, status, detail });
  }

  const reached = (id: NodeId) => (nodes.get(id)?.runs.length ?? 0) > 0;
  const running = (id: NodeId) => nodes.get(id)?.status === "running";
  const handedTo = (id: NodeId, target: string) => (nodes.get(id)?.runs ?? []).some((r) => r.next === target);
  const retrievalRunning = RETRIEVAL.some(running);
  const currentAttempt = Math.max(0, ...RETRIEVAL.flatMap((id) => nodes.get(id)?.runs.map((r) => r.attempt) ?? []));

  const edges: EdgeView[] = EDGES.map((spec) => {
    let taken = false;
    let active = false;
    if (spec.from === "start") {
      taken = reached("guard");
      active = running("guard");
    } else if (spec.from === "retrieve") {
      taken = reached(spec.to as NodeId);
      active = running(spec.to as NodeId);
    } else if (spec.to === "retrieve") {
      taken = handedTo(spec.from, "retrieve");
      // Attempt 0 comes from the router (or the spreadsheet fallback); attempt 1 from the rewrite loop.
      const fromRetry = spec.from === "rewrite";
      active = taken && retrievalRunning && (fromRetry ? currentAttempt > 0 : currentAttempt === 0);
    } else if (["dense-fuse", "bm25-fuse", "fuse-rerank", "rerank-grade"].includes(spec.id)) {
      taken = reached(spec.from) && reached(spec.to as NodeId);
      active = taken && running(spec.to as NodeId);
    } else {
      taken = handedTo(spec.from, spec.to);
      active = taken && running(spec.to as NodeId);
    }
    return { spec, taken, active };
  });

  const parallelAttempts: number[] = [];
  const denseRuns = nodes.get("dense")?.runs ?? [];
  for (const d of denseRuns) {
    const b = nodes.get("bm25")?.runs.find((r) => r.attempt === d.attempt);
    if (overlaps(d, b, elapsed)) parallelAttempts.push(d.attempt);
  }
  const parallelNow = live && running("dense") && running("bm25");

  return { nodes, edges, elapsed, live, parallelAttempts, parallelNow, lastEvent, hasData: events.length > 0 };
}

export function formatMs(ms: number): string {
  if (ms < 1) return "<1 ms";
  if (ms < 1000) return `${Math.round(ms)} ms`;
  if (ms < 10_000) return `${(ms / 1000).toFixed(2)} s`;
  return `${(ms / 1000).toFixed(1)} s`;
}

export function runDuration(run: NodeRun, now: number): number {
  return Math.max(0, (run.end ?? now) - run.start);
}

export const STATUS_LABEL: Record<ViewStatus, string> = {
  idle: "not used",
  running: "running",
  done: "done",
  skipped: "skipped",
  failed: "failed",
  blocked: "blocked",
  stopped: "stopped",
};
