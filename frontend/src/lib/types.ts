// Mirrors docs/api-contract.md.

export type FileType = "pdf" | "docx" | "xlsx" | "png" | "jpg";

export interface ApiErrorBody {
  code: string;
  message: string;
  retry_after_s?: number | null;
}

export interface RegisteredDocument {
  document_id: string;
  session_token: string;
  filename: string;
  file_type: FileType;
  status: "uploaded";
  expires_at: string;
}

export type IngestStage =
  | "uploading"
  | "downloading"
  | "validating"
  | "parsing"
  | "ocr"
  | "chunking"
  | "indexing"
  | "finalizing";

export interface IngestProgressEvent {
  stage: IngestStage;
  message: string;
  progress: number;
  pages_done?: number;
  pages_total?: number;
}

export interface IngestWarning {
  code: string;
  message: string;
}

export interface IngestReady {
  document_id: string;
  chunk_count: number;
  session_token: string;
  summary: { pages?: number; ocr_pages?: number; sheets?: string[]; sections?: number };
}

export interface Citation {
  id: string;
  chunk_id: string;
  label: string;
  file_type: FileType | null;
  kind: "text" | "table" | "ocr" | "image" | "sheet_rows" | "sheet_query" | string;
  page: number | null;
  sheet: string | null;
  section: string | null;
  text: string;
  score: number | null;
}

export interface AgentStep {
  id: string;
  label: string;
  status: "running" | "done" | "skipped";
  detail?: string | null;
}

/** One `node` SSE event: a node of the agent graph changed state (see docs/api-contract.md). */
export type NodeStatus = "running" | "done" | "skipped" | "failed" | "blocked";

export interface NodeEvent {
  id: string;
  status: NodeStatus;
  attempt: number;
  detail?: string | null;
  next?: string | null;
  t_ms: number;
}

export interface ChatDone {
  message_id: string;
  trace_id: string;
  answer: string;
  refused: boolean;
  refusal_reason: "not_found" | "prompt_injection" | null;
  route: "document" | "spreadsheet" | "assistant";
  cited: string[];
  usage: { input_tokens: number; output_tokens: number; cost_usd: number };
  latency_ms: number;
}

export interface UserMessage {
  role: "user";
  id: string;
  content: string;
}

export interface AssistantMessage {
  role: "assistant";
  id: string;
  content: string;
  status: "streaming" | "done" | "error";
  steps: AgentStep[];
  /** Orchestration-graph events in arrival order (absent for answers saved before this feature). */
  nodes?: NodeEvent[];
  /** Client clock (epoch ms) at the server's t_ms = 0, so live timers can run between events. */
  graphT0?: number;
  citations: Citation[];
  cited: string[];
  refused?: boolean;
  error?: ApiErrorBody;
  feedback?: "up" | "down";
  meta?: { latency_ms: number; cost_usd: number; route: string };
}

export type ChatMessage = UserMessage | AssistantMessage;

export interface DocumentSession {
  documentId: string;
  token: string;
  filename: string;
  fileType: FileType;
  expiresAt: string;
  ready: boolean;
  chunkCount?: number;
  summary?: IngestReady["summary"];
}
