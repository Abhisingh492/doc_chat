"use client";

import { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import { friendlyRetry } from "@/lib/api";
import type { AgentStep, AssistantMessage, Citation } from "@/lib/types";
import { AlertIcon, CheckIcon, GraphIcon, SkipIcon, SparklesIcon, Spinner, ThumbDownIcon, ThumbUpIcon } from "./icons";

interface Props {
  message: AssistantMessage;
  onCite: (c: Citation) => void;
  onFeedback: (value: "up" | "down") => void;
  onRetry?: () => void;
  onShowGraph?: () => void;
}

const CITE_RE = /\[(S\d{1,2})\]/g;

function linkCitations(text: string): string {
  return text.replace(CITE_RE, (_, id) => `[${id}](#cite-${id})`);
}

function StepRow({ step }: { step: AgentStep }) {
  return (
    <li className="flex items-start gap-2.5">
      <span className="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center">
        {step.status === "running" ? (
          <Spinner className="h-3.5 w-3.5 text-accent" />
        ) : step.status === "done" ? (
          <CheckIcon width={14} height={14} className="text-ok" />
        ) : (
          <SkipIcon width={14} height={14} className="text-muted" />
        )}
      </span>
      <span>
        <span className={step.status === "skipped" ? "text-muted" : "font-medium"}>{step.label}</span>
        {step.detail && <span className="text-muted"> · {step.detail}</span>}
      </span>
    </li>
  );
}

export function AssistantBubble({ message, onCite, onFeedback, onRetry, onShowGraph }: Props) {
  const [showSteps, setShowSteps] = useState(false);
  const streaming = message.status === "streaming";
  const byId = new Map(message.citations.map((citation) => [citation.id, citation]));
  const sources = message.cited.map((id) => byId.get(id)).filter((citation): citation is Citation => Boolean(citation));
  const steps = message.steps.filter((step) => step.id !== "answer" || step.status !== "done");
  const retry = message.error ? friendlyRetry(message.error) : null;

  return (
    <article className="message-in flex max-w-full items-start gap-3 sm:gap-4">
      <span className="mt-5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-pastel-lavender to-pastel-sky text-accent ring-1 ring-accent/10 shadow-sm sm:h-9 sm:w-9">
        <SparklesIcon width={17} height={17} />
      </span>
      <div className="min-w-0 flex-1">
        <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-muted">DocChat</p>

        {(streaming || showSteps) && steps.length > 0 && (
          <ul className="mb-2.5 space-y-1.5 rounded-xl border border-border bg-surface-2/70 px-3.5 py-3 text-xs" aria-label="Agent steps" aria-live="polite">
            {steps.map((step) => <StepRow key={step.id} step={step} />)}
          </ul>
        )}

        <div className={`rounded-2xl rounded-tl-md border border-border bg-gradient-to-br from-white via-white to-pastel-lavender/20 px-4 py-3.5 shadow-sm sm:px-5 sm:py-4 ${message.refused ? "text-muted" : ""}`}>
          {message.content ? (
            <div className={`prose-answer ${streaming ? "streaming-caret" : ""}`}>
              <ReactMarkdown
                remarkPlugins={[remarkGfm]}
                components={{
                  a: ({ href, children }) => {
                    if (href?.startsWith("#cite-")) {
                      const id = href.slice(6);
                      const citation = byId.get(id);
                      return (
                        <button
                          type="button"
                          onClick={() => citation && onCite(citation)}
                          disabled={!citation}
                          className="mx-0.5 inline-flex -translate-y-px items-center rounded-md border border-accent/15 bg-accent-soft px-1.5 py-px align-baseline text-[11px] font-semibold text-accent shadow-sm hover:border-accent/40 hover:ring-2 hover:ring-accent/10 disabled:opacity-50"
                          aria-label={citation ? `Open source ${id}: ${citation.label}` : `Source ${id}`}
                        >
                          {id}
                        </button>
                      );
                    }
                    return <a href={href} target="_blank" rel="noreferrer noopener">{children}</a>;
                  },
                }}
              >
                {linkCitations(message.content)}
              </ReactMarkdown>
            </div>
          ) : streaming ? (
            <div className="flex items-center gap-2.5 py-0.5 text-sm text-muted">
              <Spinner className="h-4 w-4 text-accent" />
              <span>Reading and reasoning</span>
              <span className="typing-dots" aria-hidden="true"><i /><i /><i /></span>
            </div>
          ) : null}

          {message.error && (
            <div role="alert" className="rounded-xl border border-danger/15 bg-danger-soft px-3.5 py-3 text-sm text-danger">
              <p className="flex items-start gap-2.5 font-medium">
                <AlertIcon className="mt-0.5 shrink-0" /> {message.error.message}
              </p>
              {retry && <p className="mt-1 pl-7 font-normal">{retry}</p>}
              {onRetry && message.error.code !== "quota_exhausted" && (
                <button type="button" onClick={onRetry} className="mt-2 ml-7 rounded-lg bg-danger px-3 py-1.5 text-xs font-semibold text-white hover:brightness-110">Retry</button>
              )}
            </div>
          )}
        </div>

        {sources.length > 0 && !streaming && (
          <div className="mt-2.5 flex flex-wrap gap-1.5" aria-label="Sources">
            {sources.map((citation) => (
              <button
                key={citation.id}
                type="button"
                onClick={() => onCite(citation)}
                className="max-w-full truncate rounded-full border border-border bg-surface px-2.5 py-1.5 text-xs text-muted shadow-sm hover:border-accent/40 hover:bg-accent-faint hover:text-accent"
              >
                <span className="mr-1 font-semibold text-accent">{citation.id}</span> {citation.label}
              </button>
            ))}
          </div>
        )}

        {message.status === "done" && (
          <div className="mt-2 flex flex-wrap items-center gap-1 text-muted">
            <span className="mr-1 text-[11px]">Helpful?</span>
            <button
              type="button"
              onClick={() => onFeedback("up")}
              disabled={Boolean(message.feedback)}
              aria-pressed={message.feedback === "up"}
              aria-label="Good answer"
              className={`rounded-lg p-1.5 hover:bg-surface-2 disabled:cursor-default ${message.feedback === "up" ? "feedback-pop bg-ok-soft text-ok" : ""}`}
            >
              <ThumbUpIcon width={15} height={15} />
            </button>
            <button
              type="button"
              onClick={() => onFeedback("down")}
              disabled={Boolean(message.feedback)}
              aria-pressed={message.feedback === "down"}
              aria-label="Bad answer"
              className={`rounded-lg p-1.5 hover:bg-surface-2 disabled:cursor-default ${message.feedback === "down" ? "feedback-pop bg-danger-soft text-danger" : ""}`}
            >
              <ThumbDownIcon width={15} height={15} />
            </button>
            {message.feedback && <span className="text-xs">Thanks for the feedback</span>}
            <span className="ml-auto flex items-center gap-2">
              {onShowGraph && (
                <button type="button" onClick={onShowGraph} className="flex items-center gap-1 rounded-lg px-2 py-1 text-xs hover:bg-surface-2 hover:text-foreground" aria-label="Show the orchestration graph for this answer">
                  <GraphIcon width={13} height={13} /> Graph
                </button>
              )}
              {steps.length > 0 && (
                <button type="button" onClick={() => setShowSteps((visible) => !visible)} className="rounded-lg px-2 py-1 text-xs hover:bg-surface-2 hover:text-foreground">
                  {showSteps ? "Hide steps" : "Show steps"}
                </button>
              )}
              {message.meta && (
                <span className="text-[11px] tabular-nums" title="Latency and estimated model cost">
                  {(message.meta.latency_ms / 1000).toFixed(1)}s · ${message.meta.cost_usd.toFixed(4)}
                </span>
              )}
            </span>
          </div>
        )}
      </div>
    </article>
  );
}
