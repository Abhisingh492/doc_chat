"use client";

import { useEffect, useRef } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import type { Citation, FileType } from "@/lib/types";
import { CloseIcon, FileIcon, SparklesIcon } from "./icons";

interface Props {
  citation: Citation | null;
  fileType: FileType;
  imageUrl: string | null;
  onClose: () => void;
}

function location(citation: Citation): { title: string; subtitle: string | null } {
  if (citation.kind === "sheet_query") return { title: `Calculated from sheet “${citation.sheet}”`, subtitle: null };
  if (citation.page != null) return { title: `Page ${citation.page}`, subtitle: citation.section };
  if (citation.sheet) return { title: `Sheet “${citation.sheet}”`, subtitle: citation.section };
  if (citation.file_type === "png" || citation.file_type === "jpg") return { title: "Uploaded image", subtitle: citation.section };
  if (citation.section) {
    const parts = citation.section.split(" > ");
    return { title: parts[parts.length - 1], subtitle: parts.length > 1 ? citation.section : null };
  }
  return { title: "Document", subtitle: null };
}

const TABULAR = new Set(["table", "sheet_rows", "sheet_query"]);

function stripContextHeader(text: string): string {
  return text.replace(/^(?:(?:Sheet|Section): .*\n)+\n?/, "");
}

export function CitationDrawer({ citation, fileType, imageUrl, onClose }: Props) {
  const closeRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLElement>(null);

  useEffect(() => {
    if (!citation) return;
    const previouslyFocused = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    closeRef.current?.focus();

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose();
        return;
      }
      if (event.key !== "Tab" || !panelRef.current) return;
      const focusable = Array.from(panelRef.current.querySelectorAll<HTMLElement>('button:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])'));
      if (focusable.length === 0) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      document.body.style.overflow = previousOverflow;
      previouslyFocused?.focus();
    };
  }, [citation, onClose]);

  if (!citation) return null;
  const loc = location(citation);
  const isImageDoc = fileType === "png" || fileType === "jpg";
  const isTabular = TABULAR.has(citation.kind) || /^\|.*\|\s*$/m.test(citation.text);

  return (
    <div className="fixed inset-0 z-40 flex items-end justify-center sm:items-stretch sm:justify-end" role="dialog" aria-modal="true" aria-labelledby="citation-title" aria-describedby="citation-description">
      <button type="button" tabIndex={-1} aria-label="Close source" className="backdrop-in absolute inset-0 cursor-default bg-slate-900/25 backdrop-blur-[3px]" onClick={onClose} />
      <aside ref={panelRef} className="drawer-in elevated-shadow relative z-10 flex max-h-[88vh] w-full flex-col overflow-hidden rounded-t-3xl border border-border bg-surface sm:max-h-none sm:w-[30rem] sm:rounded-none sm:rounded-l-3xl">
        <header className="border-b border-border bg-gradient-to-br from-pastel-lavender/60 via-pastel-pink/20 to-pastel-sky/35 px-5 pb-5 pt-4 sm:px-6 sm:pt-5">
          <div className="flex items-start justify-between gap-4">
            <div className="flex min-w-0 items-start gap-3">
              <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-accent-soft text-accent ring-1 ring-accent/15">
                {citation.kind === "sheet_query" ? <SparklesIcon width={19} height={19} /> : <FileIcon width={19} height={19} />}
              </span>
              <div className="min-w-0">
                <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-accent">Source {citation.id}</p>
                <h2 id="citation-title" className="mt-0.5 truncate text-lg font-semibold tracking-tight">{loc.title}</h2>
                {loc.subtitle && <p className="mt-0.5 line-clamp-2 text-sm text-muted">{loc.subtitle}</p>}
              </div>
            </div>
            <button ref={closeRef} type="button" onClick={onClose} className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-border bg-surface text-muted shadow-sm hover:bg-surface-2 hover:text-foreground" aria-label="Close">
              <CloseIcon width={17} height={17} />
            </button>
          </div>
        </header>

        <div className="min-h-0 overflow-y-auto px-5 py-5 sm:px-6">
          {isImageDoc && imageUrl && (
            // eslint-disable-next-line @next/next/no-img-element -- blob: URL of the user's own upload
            <img src={imageUrl} alt="The uploaded image this answer is based on" className="mb-5 w-full rounded-2xl border border-border bg-surface-2 object-contain shadow-sm" />
          )}
          <p id="citation-description" className="mb-3 text-xs font-semibold uppercase tracking-[0.12em] text-muted">
            {citation.kind === "sheet_query" ? "Verified calculation" : "Source passage"}
          </p>
          {citation.kind === "sheet_query" && (
            <p className="mb-3 rounded-xl border border-ok/15 bg-ok-soft px-3.5 py-3 text-sm leading-6 text-ok">
              This result was calculated directly from the spreadsheet rows using a safe query. No generated code was run.
            </p>
          )}
          {isTabular ? (
            <div className="prose-answer overflow-hidden rounded-xl border border-border bg-surface-2/70 p-3.5 text-[13px]">
              <ReactMarkdown remarkPlugins={[remarkGfm]}>{stripContextHeader(citation.text)}</ReactMarkdown>
            </div>
          ) : (
            <pre className="passage-text rounded-xl border border-border bg-surface-2/70 p-4 font-mono text-[13px] leading-6 text-foreground">{stripContextHeader(citation.text)}</pre>
          )}
          {citation.score != null && citation.kind !== "sheet_query" && (
            <div className="mt-4 flex items-center justify-between border-t border-border pt-3 text-xs text-muted">
              <span>Match confidence</span>
              <span className="rounded-full bg-surface-2 px-2 py-1 font-mono tabular-nums">{citation.score.toFixed(3)}</span>
            </div>
          )}
        </div>
      </aside>
    </div>
  );
}
