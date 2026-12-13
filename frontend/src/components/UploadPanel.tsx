"use client";

import { useRef, useState } from "react";

import { ACCEPT_ATTRIBUTE, MAX_FILE_MB, checkFile } from "@/lib/limits";
import { AlertIcon, FileIcon, LockIcon, SparklesIcon, UploadIcon } from "./icons";

interface Props {
  onFile: (file: File) => void;
  error?: string | null;
  disabled?: boolean;
}

const TYPES = [
  { ext: "PDF", note: "Text, tables & scans", tone: "bg-pastel-pink text-rose-700" },
  { ext: "DOCX", note: "Headings & sections", tone: "bg-pastel-sky text-blue-700" },
  { ext: "XLSX", note: "Totals & comparisons", tone: "bg-pastel-mint text-emerald-700" },
  { ext: "PNG · JPG", note: "OCR & image details", tone: "bg-pastel-peach text-amber-800" },
];

export function UploadPanel({ onFile, error, disabled }: Props) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);

  function pick(file: File | undefined) {
    if (!file || disabled) return;
    const problem = checkFile(file);
    setLocalError(problem);
    if (!problem) onFile(file);
  }

  const shown = localError ?? error ?? null;

  return (
    <section className="landing-shell relative isolate flex flex-1 items-center overflow-y-auto px-4 py-6 sm:px-6 sm:py-8">
      <div className="subtle-grid pointer-events-none absolute inset-x-0 top-0 -z-10 h-[34rem] opacity-60" aria-hidden="true" />
      <div className="mx-auto w-full max-w-5xl">
        <div className="mx-auto max-w-3xl text-center">
          <div className="landing-eyebrow reveal-up mx-auto inline-flex items-center gap-2 rounded-full border border-accent/15 bg-pastel-lavender/60 px-3 py-1.5 text-xs font-semibold text-accent shadow-sm backdrop-blur-sm">
            <SparklesIcon width={14} height={14} />
            Answers grounded in your document
          </div>
          <h1 className="landing-heading text-balance reveal-up reveal-delay-1 mt-4 text-4xl font-semibold tracking-[-0.045em] sm:text-5xl lg:text-[3.5rem] lg:leading-[1.05]">
            Turn documents into
            <span className="block bg-gradient-to-r from-[#5948bd] via-[#a4468b] to-[#2877aa] bg-clip-text text-transparent">clear, cited answers.</span>
          </h1>
          <p className="landing-description text-balance reveal-up reveal-delay-2 mx-auto mt-3 max-w-2xl text-base leading-7 text-muted sm:text-lg">
            Upload a report, spreadsheet, document, or image. Ask questions in plain language and verify every answer at its source.
          </p>
        </div>

        <div className="landing-upload-wrap reveal-up reveal-delay-3 mx-auto mt-6 max-w-3xl sm:mt-8">
          <div
            role="button"
            tabIndex={disabled ? -1 : 0}
            aria-disabled={disabled}
            aria-describedby="upload-help"
            onClick={() => !disabled && inputRef.current?.click()}
            onKeyDown={(e) => {
              if (!disabled && (e.key === "Enter" || e.key === " ")) {
                e.preventDefault();
                inputRef.current?.click();
              }
            }}
            onDragOver={(e) => {
              e.preventDefault();
              if (!disabled) setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragging(false);
              pick(e.dataTransfer.files?.[0]);
            }}
            className={`surface-shadow pastel-sheen group relative overflow-hidden rounded-3xl border bg-surface/90 p-3 outline-none sm:p-4 ${
              dragging ? "upload-active border-accent ring-4 ring-accent/10" : "border-border hover:-translate-y-0.5 hover:border-accent/45"
            } ${disabled ? "pointer-events-none opacity-60" : ""}`}
          >
            <div className={`landing-dropzone relative flex min-h-52 flex-col items-center justify-center rounded-2xl border-2 border-dashed bg-gradient-to-br from-pastel-lavender/25 via-white to-pastel-sky/30 px-6 py-7 text-center transition-colors sm:min-h-56 ${dragging ? "border-accent from-pastel-lavender/60 to-pastel-sky/55" : "border-border-strong group-hover:border-accent/50"}`}>
              <span className="landing-upload-icon brand-gradient soft-float flex h-16 w-16 items-center justify-center rounded-2xl text-white shadow-lg shadow-violet-300/45 transition-transform group-hover:-translate-y-1 group-hover:scale-105">
                <UploadIcon width={27} height={27} />
              </span>
              <p className="mt-4 text-lg font-semibold tracking-tight">Drop a file here</p>
              <p className="mt-1.5 text-sm text-muted">or <span className="font-semibold text-accent">browse your device</span></p>
              <p id="upload-help" className="mt-3 rounded-full bg-surface-2 px-3 py-1.5 text-xs font-medium text-muted">
                PDF, DOCX, XLSX, PNG or JPG · up to {MAX_FILE_MB} MB
              </p>
              <input
                ref={inputRef}
                type="file"
                accept={ACCEPT_ATTRIBUTE}
                className="sr-only"
                onChange={(e) => {
                  pick(e.target.files?.[0]);
                  e.target.value = "";
                }}
              />
            </div>
          </div>

          {shown && (
            <p role="alert" className="mt-4 flex items-start gap-2.5 rounded-xl border border-danger/15 bg-danger-soft px-4 py-3 text-sm text-danger">
              <AlertIcon className="mt-0.5 shrink-0" /> {shown}
            </p>
          )}
        </div>

        <ul className="landing-file-types reveal-up reveal-delay-3 mx-auto mt-4 grid max-w-3xl grid-cols-2 gap-2.5 sm:grid-cols-4">
          {TYPES.map((type, index) => (
            <li key={type.ext} style={{ animationDelay: `${300 + index * 55}ms` }} className="reveal-up flex min-w-0 items-center gap-2.5 rounded-xl border border-white/80 bg-white/75 px-3 py-3 shadow-sm backdrop-blur-md hover:-translate-y-1 hover:border-accent/20 hover:shadow-md">
              <span className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-lg ${type.tone}`}>
                <FileIcon width={17} height={17} />
              </span>
              <span className="min-w-0 text-left">
                <span className="block truncate text-xs font-semibold">{type.ext}</span>
                <span className="block truncate text-[11px] text-muted">{type.note}</span>
              </span>
            </li>
          ))}
        </ul>

        <div className="landing-privacy reveal-up mx-auto mt-5 flex max-w-3xl items-center justify-center gap-2 text-center text-xs leading-5 text-muted" style={{ animationDelay: "520ms" }}>
          <LockIcon width={14} height={14} className="shrink-0 text-ok" />
          <span>Private by design. Files are automatically deleted after 24 hours, and instructions inside files are ignored.</span>
        </div>
      </div>
    </section>
  );
}
