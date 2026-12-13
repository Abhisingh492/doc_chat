"use client";

import { useEffect, useMemo, useState } from "react";

import {
  NODES,
  NODE_BY_ID,
  STATUS_LABEL,
  deriveGraph,
  formatMs,
  runDuration,
  type GraphView,
  type NodeId,
} from "@/lib/orchestration";
import type { AssistantMessage, ChatMessage } from "@/lib/types";
import { ArrowRightIcon, CloseIcon, GraphIcon } from "./icons";
import { GraphLegend, OrchestrationGraph } from "./OrchestrationGraph";

interface Props {
  open: boolean;
  messages: ChatMessage[];
  /** null follows the latest answer. */
  selectedId: string | null;
  onSelect: (id: string | null) => void;
  onClose: () => void;
}

/** Re-render on a short interval while an answer streams, so running timers move between events. */
function useLiveClock(message: AssistantMessage | null): number {
  const live = message?.status === "streaming";
  const [tick, setTick] = useState(() => Date.now());
  useEffect(() => {
    if (!live) return;
    const timer = window.setInterval(() => setTick(Date.now()), 100);
    return () => window.clearInterval(timer);
  }, [live]);
  if (!live || message?.graphT0 == null) return 0;
  return Math.max(0, tick - message.graphT0);
}

const ROUTE_LABEL: Record<string, string> = {
  document: "Document route",
  spreadsheet: "Spreadsheet route",
  assistant: "Assistant route",
  blocked: "Blocked by the guardrail before any model call",
};

function routeOf(view: GraphView, message: AssistantMessage | null): string | null {
  if (view.nodes.get("guard")?.status === "blocked") return "blocked";
  if (message?.meta?.route) return message.meta.route;
  const next = view.nodes.get("understand")?.runs.at(-1)?.next;
  return next === "sheet_query" ? "spreadsheet" : next === "assistant" ? "assistant" : next === "retrieve" ? "document" : null;
}

function Inspector({ view, id }: { view: GraphView; id: NodeId | null }) {
  const node = id ? view.nodes.get(id) : null;
  if (!node) {
    return (
      <p className="text-xs leading-5 text-muted">
        Hover or focus a node to see what it did. Dense and BM25 search start together and run in parallel, then RRF fusion merges them.
      </p>
    );
  }
  return (
    <div className="text-xs leading-5" aria-live="polite">
      <p className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <span className="font-semibold text-foreground">{node.spec.label}</span>
        <span className="status-chip" data-status={node.status}>{STATUS_LABEL[node.status]}</span>
        {node.spec.llm && <span className="rounded-full border border-border bg-surface px-1.5 py-px text-[10px] font-medium text-muted">model call</span>}
      </p>
      <p className="mt-0.5 text-muted">{node.spec.role}</p>
      {node.runs.length > 0 && (
        <ul className="mt-1.5 space-y-0.5">
          {node.runs.map((run) => (
            <li key={run.attempt} className="text-foreground">
              {node.runs.length > 1 || run.attempt > 0 ? <span className="text-muted">Attempt {run.attempt + 1}: </span> : null}
              <span className="tabular-nums">{run.status === "skipped" ? "skipped" : formatMs(runDuration(run, view.elapsed))}</span>
              {run.detail ? <span className="text-muted"> · {run.detail}</span> : null}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Timeline({ view, onFocus, focus }: { view: GraphView; onFocus: (id: NodeId) => void; focus: NodeId | null }) {
  const rows = NODES.filter((spec) => (view.nodes.get(spec.id)?.runs.length ?? 0) > 0);
  if (!rows.length) return null;
  const span = Math.max(view.elapsed, 1);
  const pct = (ms: number) => `${Math.min(100, Math.max(0, (ms / span) * 100))}%`;
  const dense = view.nodes.get("dense")?.runs ?? [];
  const bm25 = view.nodes.get("bm25")?.runs ?? [];
  const denseRow = rows.findIndex((r) => r.id === "dense");
  const bands = view.parallelAttempts
    .map((attempt) => {
      const a = dense.find((r) => r.attempt === attempt);
      const b = bm25.find((r) => r.attempt === attempt);
      if (!a || !b) return null;
      return { attempt, start: Math.min(a.start, b.start), end: Math.max(a.end ?? view.elapsed, b.end ?? view.elapsed) };
    })
    .filter((band): band is { attempt: number; start: number; end: number } => band !== null);

  const ROW = 22;
  return (
    <figure className="mt-1" aria-labelledby="orch-timeline-title">
      <figcaption id="orch-timeline-title" className="mb-2 flex items-baseline justify-between gap-3">
        <span className="text-[11px] font-semibold uppercase tracking-[0.12em] text-muted">Timeline</span>
        <span className="text-[11px] tabular-nums text-muted">{view.live ? "elapsed " : "total "}{formatMs(view.elapsed)}</span>
      </figcaption>
      <div className="relative grid grid-cols-[5.75rem_minmax(0,1fr)_3.5rem] gap-x-2 text-[11px]">
        {/* gridlines + parallel bands live in the middle column */}
        <div className="pointer-events-none relative col-start-2" style={{ gridRow: `1 / span ${rows.length}` }} aria-hidden="true">
          {[0, 0.5, 1].map((t) => (
            <span key={t} className="absolute inset-y-0 w-px bg-border" style={{ left: `${t * 100}%` }} />
          ))}
          {denseRow >= 0 &&
            bands.map((band) => (
              <span
                key={band.attempt}
                className="absolute rounded-md bg-pastel-lavender/70 ring-1 ring-accent/15"
                style={{ left: pct(band.start), width: `max(6px, calc(${pct(band.end)} - ${pct(band.start)}))`, top: denseRow * ROW + 1, height: ROW * 2 - 2 }}
              />
            ))}
        </div>
        {rows.map((spec, index) => {
          const node = view.nodes.get(spec.id)!;
          const total = node.runs.reduce((sum, run) => sum + runDuration(run, view.elapsed), 0);
          const allSkipped = node.runs.every((run) => run.status === "skipped");
          return (
            <div key={spec.id} className="contents">
              <button
                type="button"
                onMouseEnter={() => onFocus(spec.id)}
                onFocus={() => onFocus(spec.id)}
                onClick={() => onFocus(spec.id)}
                className={`col-start-1 truncate rounded text-left leading-[22px] hover:text-accent ${focus === spec.id ? "font-semibold text-accent" : "text-foreground"}`}
                style={{ gridRow: index + 1 }}
                title={spec.label}
              >
                {spec.label}
              </button>
              <div className="relative col-start-2 h-[22px]" style={{ gridRow: index + 1 }} onMouseEnter={() => onFocus(spec.id)}>
                {node.runs.map((run) => {
                  const width = runDuration(run, view.elapsed);
                  const skipped = run.status === "skipped";
                  return (
                    <span
                      key={run.attempt}
                      title={`${spec.label}${node.runs.length > 1 ? ` (attempt ${run.attempt + 1})` : ""}: ${skipped ? "skipped" : formatMs(width)}${run.detail ? ` · ${run.detail}` : ""}`}
                      className="orch-bar absolute top-1/2 -translate-y-1/2"
                      data-status={run.status === "running" && !view.live ? "stopped" : run.status}
                      style={{ left: pct(run.start), width: skipped ? 6 : `max(4px, calc(${pct(run.start + width)} - ${pct(run.start)}))` }}
                    />
                  );
                })}
              </div>
              <span className="col-start-3 text-right leading-[22px] tabular-nums text-muted" style={{ gridRow: index + 1 }}>
                {allSkipped ? "skipped" : formatMs(total)}
              </span>
            </div>
          );
        })}
      </div>
      <div className="mt-1 grid grid-cols-[5.75rem_minmax(0,1fr)_3.5rem] gap-x-2 text-[10px] tabular-nums text-muted" aria-hidden="true">
        <span className="col-start-2 flex justify-between">
          <span>0</span>
          <span>{formatMs(span / 2)}</span>
          <span>{formatMs(span)}</span>
        </span>
      </div>
      {bands.length > 0 && (
        <p className="mt-2 flex items-center gap-2 text-[11px] text-muted">
          <span className="h-2.5 w-4 rounded-sm bg-pastel-lavender ring-1 ring-accent/20" aria-hidden="true" />
          Dense and BM25 overlap: the two searches ran in parallel{bands.length > 1 ? " on both attempts" : ""}.
        </p>
      )}
    </figure>
  );
}

export function OrchestrationPanel({ open, messages, selectedId, onSelect, onClose }: Props) {
  const answers = useMemo(() => messages.filter((m): m is AssistantMessage => m.role === "assistant"), [messages]);
  const selectedIndex = selectedId ? answers.findIndex((m) => m.id === selectedId) : answers.length - 1;
  const index = selectedIndex === -1 ? answers.length - 1 : selectedIndex;
  const message = answers[index] ?? null;
  const question = useMemo(() => {
    if (!message) return null;
    const at = messages.findIndex((m) => m.id === message.id);
    const prev = at > 0 ? messages[at - 1] : null;
    return prev?.role === "user" ? prev.content : null;
  }, [messages, message]);

  const now = useLiveClock(message);
  const view = useMemo(() => deriveGraph(message, now), [message, now]);
  const [hovered, setHovered] = useState<NodeId | null>(null);
  const following = selectedId === null || index === answers.length - 1;
  const lastId = view.lastEvent?.id;
  const focus = hovered ?? (lastId && NODE_BY_ID.has(lastId as NodeId) ? (lastId as NodeId) : null);
  const route = routeOf(view, message);

  // Overlay mode (below lg): Escape closes the sheet.
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && window.matchMedia("(max-width: 1023px)").matches) onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  let state: { text: string; tone: "live" | "ok" | "warn" | "danger" | "muted" };
  if (!message) state = { text: "Waiting for a question", tone: "muted" };
  else if (message.status === "streaming") state = { text: "Live", tone: "live" };
  else if (message.status === "error") state = { text: "Failed", tone: "danger" };
  else if (!view.hasData) state = { text: "No graph data", tone: "muted" };
  else if (message.content.endsWith("_(stopped)_")) state = { text: "Stopped", tone: "warn" };
  else state = { text: `Done in ${formatMs(message.meta?.latency_ms ?? view.elapsed)}`, tone: "ok" };

  return (
    <div className="fixed inset-0 z-40 flex items-end justify-center sm:items-stretch sm:justify-end lg:static lg:z-auto lg:flex lg:shrink-0">
      <button type="button" tabIndex={-1} aria-label="Close orchestration graph" className="backdrop-in absolute inset-0 cursor-default bg-slate-900/25 backdrop-blur-[3px] lg:hidden" onClick={onClose} />
      <aside
        aria-label="Agent orchestration"
        className="drawer-in elevated-shadow relative z-10 flex max-h-[90vh] w-full flex-col overflow-hidden rounded-t-3xl border border-border bg-surface sm:max-h-none sm:w-[26rem] sm:rounded-none sm:rounded-l-3xl lg:w-[25rem] lg:rounded-none lg:border-y-0 lg:border-r-0 lg:bg-surface/85 lg:shadow-none lg:backdrop-blur-xl xl:w-[27rem]"
      >
        <header className="shrink-0 border-b border-border bg-gradient-to-br from-pastel-lavender/55 via-white/40 to-pastel-sky/40 px-4 pb-3 pt-3.5">
          <div className="flex items-start justify-between gap-3">
            <div className="flex min-w-0 items-center gap-2.5">
              <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-accent-soft text-accent ring-1 ring-accent/15">
                <GraphIcon width={17} height={17} />
              </span>
              <div className="min-w-0">
                <h2 className="text-sm font-semibold tracking-tight">Orchestration</h2>
                <p className="text-[11px] text-muted">LangGraph agent, live as it runs</p>
              </div>
            </div>
            <div className="flex shrink-0 items-center gap-1.5">
              <span className="status-pill" data-tone={state.tone}>
                {state.tone === "live" && <span className="gentle-pulse h-1.5 w-1.5 rounded-full bg-accent-solid" aria-hidden="true" />}
                {state.text}
              </span>
              <button type="button" onClick={onClose} className="flex h-8 w-8 items-center justify-center rounded-lg text-muted hover:bg-surface-2 hover:text-foreground" aria-label="Close orchestration graph">
                <CloseIcon width={16} height={16} />
              </button>
            </div>
          </div>

          {answers.length > 0 && (
            <div className="mt-2.5 flex items-center gap-2">
              <div className="flex shrink-0 items-center rounded-lg border border-border bg-surface/80">
                <button
                  type="button"
                  disabled={index <= 0}
                  onClick={() => onSelect(answers[index - 1].id)}
                  className="flex h-7 w-7 items-center justify-center rounded-l-lg text-muted hover:bg-surface-2 hover:text-foreground disabled:opacity-35"
                  aria-label="Previous answer"
                >
                  <ArrowRightIcon width={14} height={14} className="rotate-180" />
                </button>
                <span className="px-1.5 text-[11px] tabular-nums text-muted" aria-live="polite">
                  {index + 1} / {answers.length}
                </span>
                <button
                  type="button"
                  disabled={index >= answers.length - 1}
                  onClick={() => onSelect(index + 1 >= answers.length - 1 ? null : answers[index + 1].id)}
                  className="flex h-7 w-7 items-center justify-center rounded-r-lg text-muted hover:bg-surface-2 hover:text-foreground disabled:opacity-35"
                  aria-label="Next answer"
                >
                  <ArrowRightIcon width={14} height={14} />
                </button>
              </div>
              <p className="min-w-0 flex-1 truncate text-xs text-foreground" title={question ?? undefined}>
                {question ? `“${question}”` : "Answer"}
              </p>
              {!following && (
                <button type="button" onClick={() => onSelect(null)} className="shrink-0 rounded-lg px-2 py-1 text-[11px] font-medium text-accent hover:bg-accent-soft">
                  Latest
                </button>
              )}
            </div>
          )}
        </header>

        <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 pb-5 pt-3">
          {route && view.hasData && (
            <p className="mb-1 text-[11px] font-medium text-muted">
              <span className="text-accent">{ROUTE_LABEL[route] ?? route}</span>
              {view.parallelNow ? " · dense and BM25 running in parallel" : ""}
            </p>
          )}
          {!message && (
            <p className="mb-2 rounded-xl border border-border bg-surface-2/70 px-3 py-2.5 text-xs leading-5 text-muted">
              Ask a question to watch the agent run. Each step lights up as it happens, and the two searches run side by side.
            </p>
          )}
          {message && !view.hasData && message.status !== "streaming" && (
            <p className="mb-2 rounded-xl border border-border bg-surface-2/70 px-3 py-2.5 text-xs leading-5 text-muted">
              No orchestration data was recorded for this answer.
            </p>
          )}
          <div onMouseLeave={() => setHovered(null)}>
            <OrchestrationGraph view={view} focus={focus} onFocus={setHovered} />
          </div>
          <div className="mt-2">
            <GraphLegend />
          </div>
          <div className="mt-3 rounded-xl border border-border bg-surface-2/60 px-3 py-2.5">
            <Inspector view={view} id={focus} />
          </div>
          {view.hasData && (
            <div className="mt-4" onMouseLeave={() => setHovered(null)}>
              <Timeline view={view} focus={focus} onFocus={setHovered} />
            </div>
          )}
        </div>
      </aside>
    </div>
  );
}
