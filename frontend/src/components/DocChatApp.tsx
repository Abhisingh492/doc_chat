"use client";

import { upload } from "@vercel/blob/client";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

import {
  ApiError,
  deleteDocument,
  describeError,
  fetchDocumentFile,
  getDocumentStatus,
  ingestDocument,
  registerDocument,
  sendFeedback,
  streamChat,
} from "@/lib/api";
import {
  ACCEPTED_TYPES,
  GRAPH_PANEL_OPEN,
  HISTORY_TURNS,
  MAX_QUESTION_CHARS,
  MULTIPART_THRESHOLD_BYTES,
  extensionOf,
} from "@/lib/limits";
import { loadSession, newId, saveSession } from "@/lib/storage";
import type {
  ApiErrorBody,
  AssistantMessage,
  ChatMessage,
  Citation,
  DocumentSession,
  IngestProgressEvent,
  IngestWarning,
  RegisteredDocument,
} from "@/lib/types";
import { ChatView } from "./ChatView";
import { CitationDrawer } from "./CitationDrawer";
import { FileIcon, GraphIcon, LockIcon, LogoIcon, PlusIcon } from "./icons";
import { IngestProgress } from "./IngestProgress";
import { OrchestrationPanel } from "./OrchestrationPanel";
import { UploadPanel } from "./UploadPanel";

type Phase = "idle" | "ingesting" | "chat";

const SESSION_ERRORS = new Set(["invalid_session", "session_expired", "not_found"]);

function safePathname(name: string): string {
  const ext = extensionOf(name);
  const base = name.slice(0, name.length - ext.length).replace(/[^A-Za-z0-9._-]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 80);
  return `uploads/${base || "document"}${ext}`;
}

export function DocChatApp() {
  const [phase, setPhase] = useState<Phase>("idle");
  const [doc, setDoc] = useState<DocumentSession | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [busy, setBusy] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);

  const [file, setFile] = useState<File | null>(null);
  const [registered, setRegistered] = useState<RegisteredDocument | null>(null);
  const [progress, setProgress] = useState<IngestProgressEvent | null>(null);
  const [warnings, setWarnings] = useState<IngestWarning[]>([]);
  const [ingestError, setIngestError] = useState<ApiErrorBody | null>(null);

  const [citation, setCitation] = useState<Citation | null>(null);
  const [imageUrl, setImageUrl] = useState<string | null>(null);

  // Live orchestration graph: open beside the chat on wide screens, a sheet on phones.
  // The chat view (and so the panel) only renders after hydration, so reading matchMedia here is safe.
  const [graphOpen, setGraphOpen] = useState(
    () => GRAPH_PANEL_OPEN && typeof window !== "undefined" && window.matchMedia("(min-width: 1024px)").matches,
  );
  const [graphMessageId, setGraphMessageId] = useState<string | null>(null);

  const chatAbort = useRef<AbortController | null>(null);
  const ingestAbort = useRef<AbortController | null>(null);
  const restored = useRef(false);

  // Restore an in-progress chat after a reload (sessionStorage only).
  useEffect(() => {
    if (restored.current) return;
    restored.current = true;
    const saved = loadSession();
    if (!saved?.doc.ready) return;
    const fixed = saved.messages.map((m) =>
      m.role === "assistant" && m.status === "streaming"
        ? { ...m, status: "error" as const, error: { code: "interrupted", message: "This answer was interrupted by a page reload." } }
        : m,
    );
    queueMicrotask(() => {
      setDoc(saved.doc);
      setMessages(fixed);
      setPhase("chat");
    });
    getDocumentStatus(saved.doc.documentId, saved.doc.token).catch((err) => {
      if (err instanceof ApiError && SESSION_ERRORS.has(err.body.code)) {
        saveSession(null, []);
        setDoc(null);
        setMessages([]);
        setPhase("idle");
        setUploadError("Your previous chat has expired. Upload the document again to continue.");
      }
    });
  }, []);

  useEffect(() => {
    if (doc?.ready) saveSession(doc, messages);
  }, [doc, messages]);

  useEffect(() => () => {
    if (imageUrl) URL.revokeObjectURL(imageUrl);
  }, [imageUrl]);

  // --- ingestion --------------------------------------------------------------
  const runIngest = useCallback(async (reg: RegisteredDocument) => {
    ingestAbort.current?.abort();
    const controller = new AbortController();
    ingestAbort.current = controller;
    setIngestError(null);
    try {
      const ready = await ingestDocument(
        reg.document_id,
        reg.session_token,
        {
          onProgress: setProgress,
          onWarning: (w) => setWarnings((ws) => (ws.some((x) => x.code === w.code) ? ws : [...ws, w])),
        },
        controller.signal,
      );
      const session: DocumentSession = {
        documentId: reg.document_id,
        token: ready.session_token,
        filename: reg.filename,
        fileType: reg.file_type,
        expiresAt: reg.expires_at,
        ready: true,
        chunkCount: ready.chunk_count,
        summary: ready.summary,
      };
      setDoc(session);
      setMessages([]);
      setPhase("chat");
    } catch (err) {
      if (controller.signal.aborted) return;
      setIngestError(describeError(err));
    }
  }, []);

  const startUpload = useCallback(
    async (f: File) => {
      setFile(f);
      setRegistered(null);
      setWarnings([]);
      setIngestError(null);
      setUploadError(null);
      setProgress({ stage: "uploading", message: "Uploading", progress: 0 });
      setPhase("ingesting");
      try {
        const contentType = ACCEPTED_TYPES[extensionOf(f.name)] ?? f.type;
        const blob = await upload(safePathname(f.name), f, {
          access: "private",
          handleUploadUrl: "/api/blob/upload",
          contentType,
          multipart: f.size > MULTIPART_THRESHOLD_BYTES,
          onUploadProgress: ({ percentage }) =>
            setProgress({ stage: "uploading", message: `Uploading · ${Math.round(percentage)}%`, progress: percentage / 100 }),
        });
        setProgress({ stage: "validating", message: "Upload complete. Checking the file", progress: 0.02 });
        const reg = await registerDocument({ blob_url: blob.url, filename: f.name, size_bytes: f.size, content_type: contentType });
        setRegistered(reg);
        await runIngest(reg);
      } catch (err) {
        const body = describeError(err);
        setIngestError(body.code === "unknown" ? { code: "upload_failed", message: `Upload failed: ${body.message}` } : body);
      }
    },
    [runIngest],
  );

  const handleFile = useCallback(
    async (f: File) => {
      // One active document per chat: a new upload ends the previous chat and deletes its data.
      if (doc) {
        const old = doc;
        deleteDocument(old.documentId, old.token).catch(() => undefined);
        saveSession(null, []);
        setDoc(null);
        setMessages([]);
        if (imageUrl) URL.revokeObjectURL(imageUrl);
        setImageUrl(null);
      }
      await startUpload(f);
    },
    [doc, imageUrl, startUpload],
  );

  const resetToUpload = useCallback(() => {
    ingestAbort.current?.abort();
    chatAbort.current?.abort();
    setPhase("idle");
    setProgress(null);
    setIngestError(null);
    setWarnings([]);
  }, []);

  const newDocument = useCallback(() => {
    if (doc && !window.confirm("Start a new chat? The current document and conversation will be deleted.")) return;
    if (doc) deleteDocument(doc.documentId, doc.token).catch(() => undefined);
    saveSession(null, []);
    setDoc(null);
    setMessages([]);
    setCitation(null);
    if (imageUrl) URL.revokeObjectURL(imageUrl);
    setImageUrl(null);
    resetToUpload();
  }, [doc, imageUrl, resetToUpload]);

  // --- chat ---------------------------------------------------------------------
  const patchAssistant = (id: string, patch: (m: AssistantMessage) => AssistantMessage) =>
    setMessages((ms) => ms.map((m) => (m.role === "assistant" && m.id === id ? patch(m) : m)));

  const ask = useCallback(
    async (question: string, history: ChatMessage[], assistantId: string) => {
      if (!doc) return;
      const controller = new AbortController();
      chatAbort.current = controller;
      setBusy(true);
      const turns = history
        .filter((m) => m.role === "user" || (m.role === "assistant" && m.status === "done"))
        .slice(-HISTORY_TURNS)
        .map((m) => ({ role: m.role, content: m.content.slice(0, MAX_QUESTION_CHARS) }));
      try {
        const done = await streamChat(
          doc.token,
          { message_id: assistantId, message: question, history: turns },
          {
            onStep: (s) =>
              patchAssistant(assistantId, (m) => {
                const i = m.steps.findIndex((x) => x.id === s.id);
                const steps = i === -1 ? [...m.steps, s] : m.steps.map((x, j) => (j === i ? s : x));
                return { ...m, steps };
              }),
            onNode: (n) =>
              patchAssistant(assistantId, (m) => ({
                ...m,
                nodes: [...(m.nodes ?? []), n],
                graphT0: m.graphT0 ?? Date.now() - n.t_ms,
              })),
            onCitations: (citations) => patchAssistant(assistantId, (m) => ({ ...m, citations })),
            onToken: (t) => patchAssistant(assistantId, (m) => ({ ...m, content: m.content + t })),
          },
          controller.signal,
        );
        patchAssistant(assistantId, (m) => ({
          ...m,
          content: done.answer,
          cited: done.cited ?? [],
          refused: done.refused,
          status: "done",
          meta: { latency_ms: done.latency_ms, cost_usd: done.usage?.cost_usd ?? 0, route: done.route },
        }));
      } catch (err) {
        if (controller.signal.aborted) {
          patchAssistant(assistantId, (m) => ({ ...m, status: "done", content: m.content ? `${m.content}\n\n_(stopped)_` : "_(stopped)_" }));
        } else {
          const body = describeError(err);
          patchAssistant(assistantId, (m) => ({ ...m, status: "error", error: body }));
          if (SESSION_ERRORS.has(body.code)) saveSession(null, []);
        }
      } finally {
        setBusy(false);
        chatAbort.current = null;
      }
    },
    [doc],
  );

  const send = useCallback(
    (text: string) => {
      const userMsg: ChatMessage = { role: "user", id: newId("u"), content: text };
      const assistant: AssistantMessage = { role: "assistant", id: newId("a"), content: "", status: "streaming", steps: [], citations: [], cited: [] };
      const history = messages;
      setMessages((ms) => [...ms, userMsg, assistant]);
      setGraphMessageId(null); // the graph follows the new answer
      void ask(text, history, assistant.id);
    },
    [ask, messages],
  );

  const retry = useCallback(
    (assistantId: string) => {
      const idx = messages.findIndex((m) => m.id === assistantId);
      const question = messages[idx - 1];
      if (idx < 1 || question?.role !== "user") return;
      const fresh: AssistantMessage = { role: "assistant", id: newId("a"), content: "", status: "streaming", steps: [], citations: [], cited: [] };
      const history = messages.slice(0, idx - 1);
      setMessages((ms) => [...ms.slice(0, idx), fresh, ...ms.slice(idx + 1)].filter((m) => m.id !== assistantId));
      setGraphMessageId((current) => (current === assistantId ? fresh.id : current));
      void ask(question.content, history, fresh.id);
    },
    [ask, messages],
  );

  const feedback = useCallback(
    (assistantId: string, value: "up" | "down") => {
      if (!doc) return;
      patchAssistant(assistantId, (m) => ({ ...m, feedback: value }));
      void sendFeedback(doc.token, { message_id: assistantId, value });
    },
    [doc],
  );

  const openCitation = useCallback(
    async (c: Citation) => {
      setCitation(c);
      if (doc && (doc.fileType === "png" || doc.fileType === "jpg") && !imageUrl) {
        try {
          setImageUrl(await fetchDocumentFile(doc.documentId, doc.token));
        } catch {
          /* passage text is still shown */
        }
      }
    },
    [doc, imageUrl],
  );

  const closeCitation = useCallback(() => setCitation(null), []);
  const closeGraph = useCallback(() => setGraphOpen(false), []);
  const showGraph = useCallback(
    (assistantId: string) => {
      const answers = messages.filter((m) => m.role === "assistant");
      setGraphMessageId(answers.at(-1)?.id === assistantId ? null : assistantId);
      setGraphOpen(true);
    },
    [messages],
  );

  return (
    <div className="relative flex h-dvh flex-col overflow-hidden">
      <a href="#main-content" className="fixed left-4 top-3 z-50 -translate-y-20 rounded-lg bg-accent-solid px-3 py-2 text-sm font-semibold text-white shadow-lg focus:translate-y-0">
        Skip to content
      </a>
      <div className="ambient-canvas" aria-hidden="true">
        <span className="ambient-orb ambient-orb-lavender" />
        <span className="ambient-orb ambient-orb-sky" />
        <span className="ambient-orb ambient-orb-blush" />
      </div>
      <header className="relative z-30 shrink-0 border-b border-border/80 bg-surface/80 backdrop-blur-xl">
        <div className="mx-auto flex h-16 w-full max-w-6xl items-center gap-2 px-4 sm:gap-3 sm:px-6">
          <div className="flex shrink-0 items-center gap-2.5">
            <span className="brand-gradient flex h-9 w-9 items-center justify-center rounded-xl text-white shadow-md shadow-violet-300/35">
              <LogoIcon width={20} height={20} />
            </span>
            {/* On phones the filename pill needs the room once a document is open; the logo mark stays. */}
            <div className={doc || phase === "ingesting" ? "hidden sm:block" : undefined}>
              <span className="block text-[15px] font-semibold leading-none tracking-[-0.02em]">DocChat</span>
              <span className="mt-1 hidden text-[10px] font-medium uppercase leading-none tracking-[0.12em] text-muted sm:block">Cited document AI</span>
            </div>
          </div>

          {(doc || phase === "ingesting") && (
            <div className="mx-auto flex min-w-0 items-center gap-2 rounded-full border border-border bg-background/70 px-3 py-1.5 text-xs shadow-sm">
              <FileIcon width={14} height={14} className="shrink-0 text-accent" />
              <span className="max-w-28 truncate font-medium sm:max-w-64">{doc?.filename ?? file?.name ?? "Document"}</span>
              <span className={`hidden h-1.5 w-1.5 shrink-0 rounded-full sm:block ${doc?.ready ? "bg-ok" : "gentle-pulse bg-amber-500"}`} />
              <span className="hidden text-muted sm:inline">{doc?.ready ? "Ready" : "Processing"}</span>
            </div>
          )}

          {phase === "chat" && doc && (
            <button
              type="button"
              onClick={() => setGraphOpen((open) => !open)}
              aria-pressed={graphOpen}
              className={`ml-auto flex shrink-0 items-center gap-1.5 rounded-xl border px-2.5 py-2 text-sm font-medium sm:px-3 ${
                graphOpen ? "border-accent/20 bg-accent-soft text-accent" : "border-transparent text-muted hover:border-border hover:bg-surface-2 hover:text-foreground"
              }`}
              title="Show how the agent orchestrates each answer"
            >
              <GraphIcon width={16} height={16} /> <span className="hidden sm:inline">Graph</span>
            </button>
          )}

          {phase === "idle" ? (
            <span className="ml-auto hidden items-center gap-1.5 text-xs text-muted sm:flex">
              <LockIcon width={13} height={13} className="text-ok" /> Private · session expires in 24 hours
            </span>
          ) : (
            <button type="button" onClick={newDocument} className={`${phase === "chat" && doc ? "" : "ml-auto "}flex shrink-0 items-center gap-1.5 rounded-xl border border-transparent px-2.5 py-2 text-sm font-medium text-muted hover:border-border hover:bg-surface-2 hover:text-foreground sm:px-3`}>
              <PlusIcon width={16} height={16} /> <span className="hidden sm:inline">New document</span>
            </button>
          )}

          <Link
            href="/docs"
            className="flex shrink-0 items-center rounded-xl border border-transparent px-2.5 py-2 text-sm font-medium text-muted hover:border-border hover:bg-surface-2 hover:text-foreground"
          >
            Docs
          </Link>
        </div>
      </header>

      <main id="main-content" className="flex min-h-0 flex-1 flex-col">
        {phase === "idle" && <UploadPanel onFile={handleFile} error={uploadError} />}
        {phase === "ingesting" && (
          <IngestProgress
            filename={file?.name ?? "Document"}
            progress={progress}
            warnings={warnings}
            error={ingestError}
            onCancel={resetToUpload}
            onRetry={() => {
              if (registered) void runIngest(registered);
              else if (file) void startUpload(file);
            }}
          />
        )}
        {phase === "chat" && doc && (
          <div className="flex min-h-0 flex-1">
            <div className="flex min-w-0 flex-1 flex-col">
              <ChatView
                doc={doc}
                messages={messages}
                busy={busy}
                onSend={send}
                onStop={() => chatAbort.current?.abort()}
                onRetry={retry}
                onCite={openCitation}
                onFeedback={feedback}
                onShowGraph={showGraph}
              />
            </div>
            <OrchestrationPanel
              open={graphOpen}
              messages={messages}
              selectedId={graphMessageId}
              onSelect={setGraphMessageId}
              onClose={closeGraph}
            />
          </div>
        )}
      </main>

      {doc && <CitationDrawer citation={citation} fileType={doc.fileType} imageUrl={imageUrl} onClose={closeCitation} />}
    </div>
  );
}
