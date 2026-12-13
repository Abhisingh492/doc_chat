export interface ChapterMeta {
  slug: string;
  navTitle: string;
  title: string;
  description: string;
  minutes: number;
}

export const chapters: ChapterMeta[] = [
  {
    slug: "start-here",
    navTitle: "Start here",
    title: "Start here: understand the product",
    description: "Learn what DocChat solves, what it guarantees, and how to explore it in the right order.",
    minutes: 7,
  },
  {
    slug: "architecture",
    navTitle: "System architecture",
    title: "System architecture",
    description: "See every runtime component, trust boundary, data store, and request path in one mental model.",
    minutes: 12,
  },
  {
    slug: "local-setup",
    navTitle: "Local setup",
    title: "Run DocChat locally",
    description: "Install both applications, configure the required services, start the stack, and verify it.",
    minutes: 15,
  },
  {
    slug: "ingestion",
    navTitle: "Document ingestion",
    title: "Document ingestion, from bytes to passages",
    description: "Follow upload, validation, parsing, OCR, chunking, indexing, and resumable progress.",
    minutes: 14,
  },
  {
    slug: "retrieval",
    navTitle: "Hybrid retrieval",
    title: "Hybrid retrieval and reranking",
    description: "Understand dense search, BM25, Reciprocal Rank Fusion, reranking, and evidence selection.",
    minutes: 11,
  },
  {
    slug: "agent",
    navTitle: "Agent workflow",
    title: "The LangGraph agent",
    description: "Trace routing, evidence grading, retries, grounded answering, citations, and refusals.",
    minutes: 15,
  },
  {
    slug: "spreadsheets",
    navTitle: "Spreadsheet engine",
    title: "Exact spreadsheet questions without code execution",
    description: "Learn how validated JSON plans turn natural-language questions into deterministic calculations.",
    minutes: 10,
  },
  {
    slug: "frontend",
    navTitle: "Frontend and streaming",
    title: "Frontend state, streaming, and user experience",
    description: "Walk through the Next.js client, direct uploads, SSE handling, session restore, and citations.",
    minutes: 13,
  },
  {
    slug: "api-reference",
    navTitle: "API reference",
    title: "HTTP and SSE API reference",
    description: "Use every route, authorization rule, event shape, error code, and client responsibility.",
    minutes: 18,
  },
  {
    slug: "security",
    navTitle: "Security model",
    title: "Security and trust boundaries",
    description: "Study session isolation, upload validation, prompt-injection controls, and safe spreadsheet execution.",
    minutes: 13,
  },
  {
    slug: "observability",
    navTitle: "Observability",
    title: "Tracing, prompts, cost, and feedback",
    description: "See how Langfuse records complete requests without becoming a runtime dependency.",
    minutes: 9,
  },
  {
    slug: "testing-evaluation",
    navTitle: "Tests and evaluation",
    title: "Testing and evaluating a RAG system",
    description: "Run offline tests, browser checks, live acceptance tests, retrieval metrics, judges, and the quality gate.",
    minutes: 16,
  },
  {
    slug: "configuration",
    navTitle: "Configuration",
    title: "Configuration reference",
    description: "Find every environment-variable group, important default, coupling rule, and production requirement.",
    minutes: 18,
  },
  {
    slug: "deployment",
    navTitle: "Deploy and operate",
    title: "Deploy and operate DocChat",
    description: "Provision two Vercel projects, push secrets, deploy safely, clean up data, and troubleshoot failures.",
    minutes: 14,
  },
  {
    slug: "codebase-tour",
    navTitle: "Codebase tour",
    title: "Codebase tour and extension guide",
    description: "Know where each behavior lives and how to change the system without breaking its contracts.",
    minutes: 12,
  },
];
