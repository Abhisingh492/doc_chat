"use client";

import type { ApiErrorBody, IngestProgressEvent, IngestWarning } from "@/lib/types";
import { friendlyRetry } from "@/lib/api";
import { AlertIcon, CheckIcon, FileIcon, Spinner } from "./icons";

interface Props {
  filename: string;
  progress: IngestProgressEvent | null;
  warnings: IngestWarning[];
  error: ApiErrorBody | null;
  onRetry: () => void;
  onCancel: () => void;
}

const PHASES: { id: string; label: string; detail: string; stages: string[] }[] = [
  { id: "upload", label: "Upload", detail: "Secure transfer", stages: ["uploading"] },
  { id: "read", label: "Understand", detail: "Read & validate", stages: ["downloading", "validating", "parsing", "ocr"] },
  { id: "index", label: "Prepare", detail: "Build search index", stages: ["chunking", "indexing", "finalizing"] },
];

export function IngestProgress({ filename, progress, warnings, error, onRetry, onCancel }: Props) {
  const stage = progress?.stage ?? "uploading";
  const current = Math.max(0, PHASES.findIndex((phase) => phase.stages.includes(stage)));
  const pct = Math.round((progress?.progress ?? 0) * 100);
  const retry = error ? friendlyRetry(error) : null;

  return (
    <section className="relative isolate flex flex-1 items-center overflow-y-auto px-4 py-10 sm:px-6">
      <div className="subtle-grid pointer-events-none absolute inset-x-0 top-0 -z-10 h-full opacity-50" aria-hidden="true" />
      <div className="mx-auto w-full max-w-2xl" aria-live="polite">
        <div className="surface-shadow reveal-up overflow-hidden rounded-3xl border border-border bg-surface/95 backdrop-blur-sm">
          <div className="border-b border-border bg-gradient-to-r from-pastel-lavender/55 via-pastel-pink/25 to-pastel-sky/45 px-5 py-5 sm:px-7 sm:py-6">
            <div className="flex items-center gap-4">
              <span className="brand-gradient relative flex h-12 w-12 shrink-0 items-center justify-center rounded-xl text-white shadow-md shadow-violet-300/35">
                <FileIcon width={22} height={22} />
                {!error && <span className="gentle-pulse absolute -right-1 -top-1 h-3 w-3 rounded-full border-2 border-surface bg-ok" />}
              </span>
              <div className="min-w-0 flex-1">
                <p className="truncate font-semibold tracking-tight">{filename}</p>
                <p className={`mt-0.5 text-sm ${error ? "text-danger" : "text-muted"}`}>
                  {error ? "Processing stopped" : progress?.message ?? "Preparing your document…"}
                </p>
              </div>
              {!error && <span className="text-2xl font-semibold tabular-nums tracking-tight text-accent">{pct}%</span>}
            </div>
          </div>

          <div className="p-5 sm:p-7">
            <ol className="grid grid-cols-3 gap-2" aria-label="Document processing steps">
              {PHASES.map((phase, index) => {
                const state = error && index === current ? "error" : index < current ? "done" : index === current ? "active" : "todo";
                return (
                  <li key={phase.id} className="relative min-w-0 text-center">
                    {index < PHASES.length - 1 && (
                      <span className={`absolute left-[calc(50%+1rem)] right-[calc(-50%+1rem)] top-4 h-px ${index < current ? "bg-ok" : "bg-border"}`} aria-hidden="true" />
                    )}
                    <span
                      className={`relative mx-auto flex h-8 w-8 items-center justify-center rounded-full border text-xs font-semibold ${
                        state === "done"
                          ? "border-ok bg-ok text-white"
                          : state === "active"
                            ? "border-accent bg-accent-soft text-accent ring-4 ring-accent/10"
                            : state === "error"
                              ? "border-danger bg-danger-soft text-danger"
                              : "border-border bg-surface text-muted"
                      }`}
                    >
                      {state === "done" ? <CheckIcon width={15} height={15} /> : state === "active" ? <Spinner className="h-4 w-4" /> : state === "error" ? <AlertIcon width={15} height={15} /> : index + 1}
                    </span>
                    <span className={`mt-2 block truncate text-xs font-semibold sm:text-sm ${state === "todo" ? "text-muted" : ""}`}>{phase.label}</span>
                    <span className="mt-0.5 hidden truncate text-[11px] text-muted sm:block">{phase.detail}</span>
                  </li>
                );
              })}
            </ol>

            {!error && (
              <div className="mt-8">
                <div className="h-2.5 overflow-hidden rounded-full bg-surface-2 ring-1 ring-border/60" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label="Processing progress">
                  <div className="progress-shimmer h-full rounded-full bg-gradient-to-r from-violet-400 via-accent-solid to-sky-400 transition-[width] duration-500" style={{ width: `${Math.max(3, pct)}%` }} />
                </div>
                <div className="mt-2.5 flex items-center justify-between gap-4 text-xs text-muted">
                  <span>{stage === "ocr" ? "Reading scanned pages with vision" : "You can leave this tab open while we work"}</span>
                  {progress?.pages_total && <span className="shrink-0 tabular-nums">{progress.pages_done ?? 0} of {progress.pages_total} pages</span>}
                </div>
                {stage === "ocr" && (
                  <p className="mt-3 rounded-xl border border-border bg-surface-2/60 px-3.5 py-3 text-xs leading-5 text-muted">
                    Scanned pages take a little longer because each page is carefully read by a vision model.
                  </p>
                )}
              </div>
            )}

            {warnings.map((warning) => (
              <p key={warning.code + warning.message} className="mt-4 flex items-start gap-2.5 rounded-xl border border-warn/15 bg-warn-soft px-3.5 py-3 text-sm text-warn">
                <AlertIcon className="mt-0.5 shrink-0" /> {warning.message}
              </p>
            ))}

            {error && (
              <div role="alert" className="mt-7 rounded-xl border border-danger/15 bg-danger-soft px-4 py-3.5 text-sm text-danger">
                <p className="flex items-start gap-2.5 font-medium">
                  <AlertIcon className="mt-0.5 shrink-0" /> {error.message}
                </p>
                {retry && <p className="mt-1 pl-7 font-normal">{retry}</p>}
              </div>
            )}

            <div className="mt-7 flex justify-end gap-2.5 border-t border-border pt-5">
              <button type="button" onClick={onCancel} className="rounded-xl px-4 py-2.5 text-sm font-medium text-muted hover:bg-surface-2 hover:text-foreground">
                {error ? "Choose another file" : "Cancel"}
              </button>
              {error && !["unsupported_file_type", "file_type_mismatch", "file_too_large", "empty_file", "unreadable_file"].includes(error.code) && (
                <button type="button" onClick={onRetry} className="rounded-xl bg-accent-solid px-4 py-2.5 text-sm font-semibold text-white shadow-sm hover:-translate-y-0.5 hover:brightness-110">
                  Try again
                </button>
              )}
            </div>
          </div>
        </div>
        <p className="mt-4 text-center text-xs text-muted">Your session expires after 24 hours. Your file stays private until daily cleanup removes it.</p>
      </div>
    </section>
  );
}
