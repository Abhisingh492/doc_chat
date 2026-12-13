"use client";

import {
  GROUP,
  NODE_H,
  NODES,
  START,
  STATUS_LABEL,
  VIEW_H,
  VIEW_W,
  formatMs,
  runDuration,
  type GraphView,
  type NodeId,
  type NodeView,
} from "@/lib/orchestration";

interface Props {
  view: GraphView;
  focus: NodeId | null;
  onFocus: (id: NodeId | null) => void;
}

const ROUTE_OF: Record<string, string> = { retrieve: "document", sheet_query: "spreadsheet", assistant: "assistant" };

/** The short second line inside a node; the full detail lives in the inspector. */
export function nodeSummary(node: NodeView, now: number): string {
  const run = node.runs.at(-1);
  if (!run) return "";
  const total = node.runs.reduce((sum, r) => sum + runDuration(r, now), 0);
  const dur = formatMs(total);
  const runs = node.runs.length > 1 ? `${node.runs.length} runs · ` : "";
  switch (node.status) {
    case "running":
      return `running · ${formatMs(runDuration(run, now))}`;
    case "blocked":
      return "blocked";
    case "failed":
      return "failed";
    case "stopped":
      return "stopped";
    case "skipped":
      if (node.spec.id === "understand") return `skipped · → ${ROUTE_OF[run.next ?? ""] ?? "document"}`;
      if (node.spec.id === "rerank") return run.detail === "reranking off" ? "off" : run.detail === "nothing to rerank" ? "no input" : "fallback";
      return "skipped";
  }
  const detail = run.detail ?? "";
  let primary = "";
  switch (node.spec.id) {
    case "guard":
      return `passed · ${dur}`;
    case "understand":
      primary = `→ ${ROUTE_OF[run.next ?? ""] ?? "document"}`;
      break;
    case "dense":
    case "bm25":
    case "rerank":
      primary = detail;
      break;
    case "fuse":
      return detail.split(" (")[0] || "fused";
    case "grade":
      primary = run.next === "answer" ? "enough" : "weak";
      break;
    case "answer":
      primary = detail.split(" · ")[0].replace(" sources cited", " cited").replace(" source cited", " cited");
      if (primary.startsWith("Model found no")) primary = "not found";
      if (primary.startsWith("Output guardrail")) primary = "replaced";
      break;
    case "sheet_query":
      primary = run.next === "answer" ? "calculated" : "→ search";
      break;
    case "rewrite":
      return "new query";
    case "refuse":
      return "reply sent";
    default:
      primary = "";
  }
  const full = [runs + primary, dur].filter(Boolean).join(" · ");
  // ~4.9 px per character at 9.5 px: drop the duration rather than overflow the node.
  return full.length * 4.9 > node.spec.w - 10 ? runs + primary || dur : full;
}

function StatusBadge({ x, y, status }: { x: number; y: number; status: NodeView["status"] }) {
  if (status === "idle") return null;
  return (
    <g className="orch-badge" data-status={status} transform={`translate(${x} ${y})`} aria-hidden="true">
      <circle r={7} className="orch-badge-dot" />
      {status === "done" && <path d="M-3 0.2 L-0.8 2.4 L3.2 -2" className="orch-badge-ink" />}
      {status === "running" && <circle r={3.4} strokeDasharray="16 6" className="orch-badge-ink orch-spin" />}
      {status === "skipped" && <path d="M-3 0 H3" className="orch-badge-ink" />}
      {(status === "failed" || status === "blocked") && <path d="M0 -3.2 V0.6 M0 2.9 V3" className="orch-badge-ink" />}
      {status === "stopped" && <rect x={-2.4} y={-2.4} width={4.8} height={4.8} rx={0.8} className="orch-badge-fill" />}
    </g>
  );
}

export function OrchestrationGraph({ view, focus, onFocus }: Props) {
  const { nodes, edges, elapsed } = view;
  const retrievalLive = ["dense", "bm25", "fuse", "rerank"].some((id) => nodes.get(id as NodeId)?.status === "running");
  const parallelOn = view.parallelNow || view.parallelAttempts.length > 0;
  const started = view.hasData;

  return (
    <svg
      viewBox={`0 0 ${VIEW_W} ${VIEW_H}`}
      className="orch-svg h-auto w-full"
      role="group"
      aria-label="Agent orchestration graph. Highlighted nodes and arrows show the path this answer took."
    >
      <defs>
        <marker id="orch-arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" markerUnits="userSpaceOnUse" orient="auto">
          <path d="M0 0.5 L7.5 4 L0 7.5 Z" className="orch-arrow" />
        </marker>
        <marker id="orch-arrow-on" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="8" markerHeight="8" markerUnits="userSpaceOnUse" orient="auto">
          <path d="M0 0.5 L7.5 4 L0 7.5 Z" className="orch-arrow orch-arrow--on" />
        </marker>
      </defs>

      {/* Parallel retrieval block */}
      <rect x={GROUP.x} y={GROUP.y} width={GROUP.w} height={GROUP.h} rx={14} className="orch-group" data-live={retrievalLive} />
      <text x={GROUP.x + 10} y={GROUP.y + 15} className="orch-group-label">HYBRID SEARCH</text>
      <text x={GROUP.x + GROUP.w - 10} y={GROUP.y + 15} textAnchor="end" className="orch-group-label orch-parallel" data-on={parallelOn}>
        PARALLEL
      </text>
      <g className="orch-par-bars" data-on={parallelOn} data-live={view.parallelNow} aria-hidden="true">
        <line x1={217} y1={222} x2={217} y2={238} />
        <line x1={223} y1={222} x2={223} y2={238} />
      </g>

      {/* Edges (drawn under the nodes) */}
      {edges.map(({ spec, taken, active }) => (
        <g key={spec.id}>
          <path
            d={spec.d}
            className="orch-edge"
            data-edge={spec.id}
            data-taken={taken}
            data-active={active}
            markerEnd={spec.to === "retrieve" && spec.from === "understand" ? undefined : `url(#${taken ? "orch-arrow-on" : "orch-arrow"})`}
          />
          {spec.label && (
            <text x={spec.label.x} y={spec.label.y} textAnchor={spec.label.anchor ?? "middle"} className="orch-edge-label" data-taken={taken}>
              {spec.label.text}
            </text>
          )}
        </g>
      ))}

      {/* Start */}
      <g className="orch-start" data-on={started}>
        <rect x={START.x - START.w / 2} y={START.y - START.h / 2} width={START.w} height={START.h} rx={START.h / 2} className="orch-start-body" />
        <text x={START.x} y={START.y + 4} textAnchor="middle" className="orch-start-text">Question</text>
      </g>

      {/* Nodes */}
      {NODES.map((spec) => {
        const node = nodes.get(spec.id)!;
        const left = spec.x - spec.w / 2;
        const top = spec.y - NODE_H / 2;
        const summary = nodeSummary(node, elapsed);
        const label = `${spec.label}: ${STATUS_LABEL[node.status]}${node.detail ? `. ${node.detail}` : ""}`;
        return (
          <g
            key={spec.id}
            className="orch-node"
            data-node={spec.id}
            data-status={node.status}
            data-focus={focus === spec.id}
            tabIndex={0}
            role="img"
            aria-label={label}
            onMouseEnter={() => onFocus(spec.id)}
            onFocus={() => onFocus(spec.id)}
          >
            <title>{`${label}\n${spec.role}`}</title>
            {node.status === "running" && (
              <rect x={left - 3} y={top - 3} width={spec.w + 6} height={NODE_H + 6} rx={13} className="orch-halo" />
            )}
            <rect x={left} y={top} width={spec.w} height={NODE_H} rx={10} className="orch-body" />
            <text x={spec.x} y={summary ? spec.y - 2 : spec.y + 4} textAnchor="middle" className="orch-title">{spec.label}</text>
            {summary && (
              <text x={spec.x} y={spec.y + 12} textAnchor="middle" className="orch-sub">{summary}</text>
            )}
            {node.runs.length > 1 && (
              <g transform={`translate(${left + 4} ${top})`} aria-hidden="true">
                <rect x={-4} y={-7} width={22} height={14} rx={7} className="orch-runs" />
                <text x={7} y={3.5} textAnchor="middle" className="orch-runs-text">×{node.runs.length}</text>
              </g>
            )}
            <StatusBadge x={left + spec.w - 3} y={top + 2} status={node.status} />
          </g>
        );
      })}
    </svg>
  );
}

export function GraphLegend() {
  const items: { status: NodeView["status"]; label: string }[] = [
    { status: "running", label: "Running" },
    { status: "done", label: "Done" },
    { status: "skipped", label: "Skipped" },
    { status: "idle", label: "Not used" },
  ];
  return (
    <ul className="flex flex-wrap items-center gap-x-3.5 gap-y-1 text-[11px] text-muted" aria-label="Legend">
      {items.map((item) => (
        <li key={item.status} className="flex items-center gap-1.5">
          <svg width="16" height="12" viewBox="0 0 16 12" aria-hidden="true">
            <g className="orch-node" data-status={item.status}>
              <rect x={1} y={1} width={14} height={10} rx={3.5} className="orch-body" />
            </g>
          </svg>
          {item.label}
        </li>
      ))}
      <li className="flex items-center gap-1.5">
        <svg width="18" height="10" viewBox="0 0 18 10" aria-hidden="true">
          <path d="M1 5 H17" className="orch-edge" data-taken="true" />
        </svg>
        Path taken
      </li>
    </ul>
  );
}
