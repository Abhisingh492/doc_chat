"use client";

import { useEffect, useRef, useState } from "react";

import { MAX_QUESTION_CHARS } from "@/lib/limits";
import type { ChatMessage, Citation, DocumentSession } from "@/lib/types";
import { AssistantBubble } from "./AssistantBubble";
import { ArrowRightIcon, FileIcon, LayersIcon, SendIcon, SparklesIcon, StopIcon } from "./icons";

interface Props {
  doc: DocumentSession;
  messages: ChatMessage[];
  busy: boolean;
  onSend: (text: string) => void;
  onStop: () => void;
  onRetry: (assistantId: string) => void;
  onCite: (c: Citation) => void;
  onFeedback: (assistantId: string, value: "up" | "down") => void;
  onShowGraph: (assistantId: string) => void;
}

const SUGGESTIONS: Record<string, { title: string; prompt: string }[]> = {
  pdf: [
    { title: "Get the overview", prompt: "Summarise this document in five bullet points" },
    { title: "Find the numbers", prompt: "What are the key numbers mentioned?" },
    { title: "Understand the outcome", prompt: "What does the document conclude?" },
  ],
  docx: [
    { title: "Outline the document", prompt: "Summarise the main sections" },
    { title: "Find requirements", prompt: "What rules or requirements are listed?" },
    { title: "Check key dates", prompt: "Are there any deadlines or dates?" },
  ],
  xlsx: [
    { title: "Explore the workbook", prompt: "What sheets and columns does this file have?" },
    { title: "Calculate a total", prompt: "What is the total of the main numeric column?" },
    { title: "Compare categories", prompt: "Compare the categories by total" },
  ],
  png: [
    { title: "Understand the image", prompt: "Describe this image" },
    { title: "Extract the text", prompt: "Transcribe all the text in the image" },
    { title: "Find key figures", prompt: "What are the key figures shown?" },
  ],
  jpg: [
    { title: "Understand the image", prompt: "Describe this image" },
    { title: "Extract the text", prompt: "Transcribe all the text in the image" },
    { title: "Find key figures", prompt: "What are the key figures shown?" },
  ],
};

export function ChatView({ doc, messages, busy, onSend, onStop, onRetry, onCite, onFeedback, onShowGraph }: Props) {
  const [text, setText] = useState("");
  const endRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  const lastContent = messages.at(-1)?.content.length ?? 0;
  useEffect(() => {
    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    endRef.current?.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "end" });
  }, [messages.length, lastContent]);

  function submit(value = text) {
    const trimmed = value.trim();
    if (!trimmed || busy) return;
    onSend(trimmed);
    setText("");
    inputRef.current?.focus();
  }

  const suggestions = SUGGESTIONS[doc.fileType] ?? SUGGESTIONS.pdf;
  const showCount = text.length > MAX_QUESTION_CHARS * 0.8;

  return (
    <div className="relative flex min-h-0 flex-1 flex-col">
      <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain">
        <div className="mx-auto w-full max-w-4xl px-4 py-6 sm:px-6 sm:py-8">
          {messages.length === 0 && (
            <section className="mx-auto max-w-3xl py-4 sm:py-10" aria-labelledby="chat-ready-title">
              <div className="reveal-up text-center">
                <div className="brand-gradient soft-float relative mx-auto flex h-16 w-16 items-center justify-center rounded-2xl text-white shadow-xl shadow-violet-300/40">
                  <FileIcon width={28} height={28} />
                  <span className="absolute -bottom-1 -right-1 flex h-6 w-6 items-center justify-center rounded-full border-2 border-background bg-ok text-white">
                    <SparklesIcon width={12} height={12} />
                  </span>
                </div>
                <div className="mt-5 inline-flex items-center gap-1.5 rounded-full bg-ok-soft px-2.5 py-1 text-[11px] font-semibold uppercase tracking-wider text-ok">
                  <span className="h-1.5 w-1.5 rounded-full bg-ok" /> Ready to explore
                </div>
                <h1 id="chat-ready-title" className="text-balance mt-3 text-2xl font-semibold tracking-[-0.03em] sm:text-3xl">
                  Ready. Ask anything about “{doc.filename}”.
                </h1>
                <p className="mx-auto mt-2 max-w-xl text-sm leading-6 text-muted">
                  I’ll answer from this document only and link each claim back to the exact source.
                </p>
              </div>

              <div className="reveal-up reveal-delay-1 mx-auto mt-6 flex max-w-2xl flex-wrap items-center justify-center gap-x-5 gap-y-2 rounded-2xl border border-white/80 bg-gradient-to-r from-pastel-lavender/45 via-white/80 to-pastel-sky/50 px-4 py-3 text-xs text-muted shadow-sm backdrop-blur-sm">
                {doc.summary?.pages ? <span className="flex items-center gap-1.5"><FileIcon width={14} height={14} className="text-accent" /> {doc.summary.pages} pages</span> : null}
                {doc.summary?.sheets?.length ? <span className="flex min-w-0 items-center gap-1.5"><LayersIcon width={14} height={14} className="shrink-0 text-accent" /> <span className="truncate">{doc.summary.sheets.length} {doc.summary.sheets.length === 1 ? "sheet" : "sheets"}</span></span> : null}
                <span className="flex items-center gap-1.5"><SparklesIcon width={14} height={14} className="text-accent" /> {doc.chunkCount ?? 0} cited passages</span>
                {doc.summary?.ocr_pages ? <span>{doc.summary.ocr_pages} read with OCR</span> : null}
              </div>

              <div className="reveal-up reveal-delay-2 mt-9">
                <p className="mb-3 text-center text-xs font-semibold uppercase tracking-[0.14em] text-muted">Try a question</p>
                <div className="grid gap-2.5 sm:grid-cols-3">
                  {suggestions.map((suggestion, index) => (
                    <button
                      key={suggestion.prompt}
                      type="button"
                      onClick={() => submit(suggestion.prompt)}
                      style={{ animationDelay: `${220 + index * 70}ms` }}
                      className={`reveal-up group rounded-2xl border border-white/90 p-4 text-left shadow-sm hover:-translate-y-1 hover:border-accent/25 hover:shadow-md ${
                        index === 0 ? "bg-gradient-to-br from-white to-pastel-lavender/55" : index === 1 ? "bg-gradient-to-br from-white to-pastel-mint/60" : "bg-gradient-to-br from-white to-pastel-peach/60"
                      }`}
                    >
                      <span className="flex items-center justify-between gap-2 text-sm font-semibold">
                        {suggestion.title}
                        <ArrowRightIcon width={15} height={15} className="shrink-0 text-muted transition-transform group-hover:translate-x-0.5 group-hover:text-accent" />
                      </span>
                      <span className="mt-1.5 block text-xs leading-5 text-muted">{suggestion.prompt}</span>
                    </button>
                  ))}
                </div>
              </div>
            </section>
          )}

          {messages.length > 0 && (
            <div className="space-y-7" aria-live="polite">
              {messages.map((message) =>
                message.role === "user" ? (
                  <div key={message.id} className="message-in flex justify-end pl-8 sm:pl-20">
                    <div className="max-w-[90%] sm:max-w-[78%]">
                      <p className="mb-1.5 text-right text-[11px] font-semibold uppercase tracking-wider text-muted">You</p>
                      <p className="brand-gradient rounded-2xl rounded-br-md px-4 py-3 text-[15px] leading-6 whitespace-pre-wrap text-white shadow-sm shadow-violet-200/50">{message.content}</p>
                    </div>
                  </div>
                ) : (
                  <AssistantBubble
                    key={message.id}
                    message={message}
                    onCite={onCite}
                    onFeedback={(value) => onFeedback(message.id, value)}
                    onShowGraph={message.nodes?.length ? () => onShowGraph(message.id) : undefined}
                    onRetry={message.status === "error" ? () => onRetry(message.id) : undefined}
                  />
                ),
              )}
            </div>
          )}
          <div ref={endRef} className="h-1" />
        </div>
      </div>

      <form
        className="relative shrink-0 border-t border-border/80 bg-gradient-to-b from-white/75 to-pastel-lavender/30 px-4 pb-[max(0.75rem,env(safe-area-inset-bottom))] pt-3 backdrop-blur-xl sm:px-6"
        onSubmit={(event) => {
          event.preventDefault();
          submit();
        }}
      >
        <div className="mx-auto w-full max-w-4xl">
          <div className="surface-shadow flex items-end gap-2 rounded-2xl border border-border bg-surface p-2 focus-within:border-accent/60 focus-within:ring-4 focus-within:ring-accent/10">
            <label htmlFor="question" className="sr-only">Ask a question about the document</label>
            <textarea
              id="question"
              ref={inputRef}
              value={text}
              onChange={(event) => setText(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                  event.preventDefault();
                  submit();
                }
              }}
              rows={1}
              maxLength={MAX_QUESTION_CHARS}
              aria-describedby="composer-help"
              placeholder="Ask a question about the document…"
              className="max-h-40 min-h-11 flex-1 resize-none bg-transparent px-2.5 py-2.5 text-[15px] leading-6 outline-none placeholder:text-muted/80 [field-sizing:content]"
            />
            {busy ? (
              <button type="button" onClick={onStop} className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border border-border bg-surface-2 text-foreground hover:border-danger/30 hover:bg-danger-soft hover:text-danger" aria-label="Stop answering">
                <StopIcon />
              </button>
            ) : (
              <button
                type="submit"
                disabled={!text.trim()}
                className="brand-gradient flex h-11 w-11 shrink-0 items-center justify-center rounded-xl text-white shadow-sm shadow-violet-300/40 hover:-translate-y-0.5 hover:scale-[1.03] hover:brightness-105 disabled:translate-y-0 disabled:scale-100 disabled:cursor-not-allowed disabled:opacity-35"
                aria-label="Send question"
              >
                <SendIcon width={19} height={19} />
              </button>
            )}
          </div>
          <div id="composer-help" className="mt-1.5 flex min-h-4 items-center justify-between px-1 text-[11px] text-muted">
            <span>Answers use this document only · Enter to send, Shift + Enter for a new line</span>
            {showCount && <span className="ml-3 shrink-0 tabular-nums">{text.length}/{MAX_QUESTION_CHARS}</span>}
          </div>
        </div>
      </form>
    </div>
  );
}
