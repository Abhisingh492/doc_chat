import Link from "next/link";
import type { ReactNode } from "react";

import {
  Arrow,
  Callout,
  Card,
  CardGrid,
  CodeBlock,
  DataTable,
  Endpoint,
  FileTree,
  Flow,
  FlowNode,
  InlineCode,
  Section,
  Step,
  Steps,
} from "./_components";
import { chapters } from "./_navigation";

export interface DocSectionData {
  id: string;
  title: string;
  lead?: string;
  body: ReactNode;
}

export interface DocChapterData {
  slug: string;
  sections: DocSectionData[];
}

export const content: DocChapterData[] = [
  {
    slug: "start-here",
    sections: [
      {
        id: "what-you-are-building",
        title: "What you are building",
        lead: "DocChat is a retrieval-augmented generation application with one narrow promise: answer from one uploaded file and show the evidence.",
        body: (
          <>
            <p>
              A user uploads a PDF, Word document, workbook, PNG, or JPG. The system extracts its content, stores searchable
              passages, and answers questions with source markers such as <InlineCode>[S1]</InlineCode>. Spreadsheet questions
              take a separate path so totals and filters are computed rather than guessed.
            </p>
            <CardGrid>
              <Card eyebrow="Input" title="One private document">
                <p>PDF, DOCX, XLSX, PNG, or JPG, up to the configured size limit. A session is isolated to that file.</p>
              </Card>
              <Card eyebrow="Processing" title="Structure-aware RAG">
                <p>Parsing, OCR, chunking, dense plus keyword retrieval, evidence grading, and one controlled retry.</p>
              </Card>
              <Card eyebrow="Output" title="Grounded answers">
                <p>Streamed Markdown, clickable citations, transparent agent progress, and explicit refusals when evidence is weak.</p>
              </Card>
            </CardGrid>
            <Callout title="The central invariant" tone="tip">
              <p>
                Document answers must come from retrieved passages. The model may explain or combine evidence, but it must not
                introduce unsupported facts. This rule shapes the prompts, graph, citations, tests, and evaluations.
              </p>
            </Callout>
          </>
        ),
      },
      {
        id: "capabilities",
        title: "Capabilities and intentional boundaries",
        body: (
          <DataTable
            headers={["Area", "What DocChat does", "Boundary"]}
            rows={[
              ["Documents", "Extracts prose, headings, tables, sheet rows, scanned text, and visual descriptions.", "One active document per chat; no cross-document search."],
              ["Retrieval", "Runs dense and BM25 searches concurrently, fuses ranks, and can rerank.", "It searches indexed passages, not the public web."],
              ["Answers", "Streams answers with citations and refuses unsupported questions.", "Citations identify passages, not sentence-level coordinates."],
              ["Spreadsheets", "Filters, groups, aggregates, sorts, and limits structured rows.", "One sheet per plan; no arbitrary formulas, Python, or joins."],
              ["Privacy", "Uses private Blob storage, signed capabilities, namespace isolation, and expiry cleanup.", "There are no accounts, team permissions, or long-term history."],
              ["Operations", "Runs on free-tier-friendly hosted services and resumes long ingestion jobs.", "Shared quotas limit public-demo throughput."],
            ]}
          />
        ),
      },
      {
        id: "learning-path",
        title: "Recommended learning path",
        body: (
          <Steps>
            <Step title="Run the product once">
              <p>Follow <Link href="/docs/local-setup">Local setup</Link>, upload a small PDF, ask one answerable and one unanswerable question, then open a citation.</p>
            </Step>
            <Step title="Build the system mental model">
              <p>Read <Link href="/docs/architecture">System architecture</Link>, then trace ingestion, retrieval, and the agent in that order.</p>
            </Step>
            <Step title="Read code along the request path">
              <p>Start in the browser at <InlineCode>DocChatApp.tsx</InlineCode>, cross the API in <InlineCode>routes.py</InlineCode>, and finish in <InlineCode>graph.py</InlineCode>.</p>
            </Step>
            <Step title="Prove behavior instead of trusting it">
              <p>Run the offline tests, inspect the synthetic evaluation corpus, and then run live metrics only when service keys and quota are available.</p>
            </Step>
          </Steps>
        ),
      },
      {
        id: "core-ideas",
        title: "Core ideas to notice",
        body: (
          <CardGrid>
            <Card title="State travels in signed tokens">
              <p>The backend is stateless. A verified token carries the session ID, document ID, namespace, Blob URL, readiness, and expiry.</p>
            </Card>
            <Card title="Slow work is resumable">
              <p>Ingestion can stop before the serverless deadline and return a signed cursor. Deterministic chunk IDs make retries idempotent.</p>
            </Card>
            <Card title="Ranking signals stay separate">
              <p>Dense and BM25 scores are not directly comparable. Reciprocal Rank Fusion combines their rank positions instead.</p>
            </Card>
            <Card title="The model plans; code executes">
              <p>For spreadsheets, the LLM emits a constrained JSON plan. Validated application code performs the calculation.</p>
            </Card>
            <Card title="SSE is a product contract">
              <p>Progress, graph nodes, citations, answer tokens, heartbeats, and final state all have explicit event shapes.</p>
            </Card>
            <Card title="Quality is measured in layers">
              <p>Unit tests check mechanics. Browser tests check journeys. Evals measure retrieval, grounding, relevance, and exact values.</p>
            </Card>
          </CardGrid>
        ),
      },
    ],
  },
  {
    slug: "architecture",
    sections: [
      {
        id: "runtime-map",
        title: "Runtime map",
        lead: "The application is deployed as two projects and depends on four hosted services.",
        body: (
          <>
            <Flow label="Primary user path">
              <FlowNode title="Browser" detail="Next.js UI" tone="accent" />
              <Arrow label="upload + API" />
              <FlowNode title="Vercel" detail="web + FastAPI" />
              <Arrow label="read/write" />
              <FlowNode title="Blob" detail="private files" tone="data" />
              <Arrow />
              <FlowNode title="Pinecone" detail="search index" tone="data" />
              <Arrow />
              <FlowNode title="Groq" detail="LLM + vision" tone="external" />
            </Flow>
            <DataTable
              headers={["Component", "Responsibility", "State"]}
              rows={[
                ["Next.js web project", "UI and the upload-token route.", "Browser sessionStorage only; no server database."],
                ["FastAPI project", "Registration, ingestion, chat, feedback, cleanup.", "Stateless between requests."],
                ["Vercel Blob", "Original files and structured workbook JSON.", "Private objects removed by expiry cleanup; uploads also carry a Blob TTL."],
                ["Pinecone", "Integrated embeddings, BM25 text search, namespaces, reranking.", "One namespace per upload."],
                ["Groq", "Text generation, JSON planning, evidence grading, OCR, image description.", "Provider-managed model calls."],
                ["Langfuse", "Optional traces, prompt versions, costs, feedback.", "Must never break a request."],
                ["LangSmith", "Evaluation datasets and experiments only.", "Outside the production request path."],
              ]}
            />
          </>
        ),
      },
      {
        id: "why-two-projects",
        title: "Why the frontend and backend are separate",
        body: (
          <>
            <p>
              The frontend is a Next.js application with browser-focused dependencies. The backend is a Python application with
              parsers, LangGraph, Pinecone, and Groq clients. Separate Vercel projects let each runtime use its native build system
              and give the Python function the 300-second duration needed for ingestion and chat.
            </p>
            <p>
              The browser never sends large file bytes through either function. It asks the frontend route for a short-lived Blob
              upload token and uploads directly to private Blob storage. It then registers the resulting Blob URL with FastAPI.
            </p>
            <Callout title="Configuration coupling" tone="warning">
              <p>The frontend and backend must use the same private Blob store. The frontend API base URL and backend CORS origins must also point at each other.</p>
            </Callout>
          </>
        ),
      },
      {
        id: "data-lifecycle",
        title: "Data lifecycle",
        body: (
          <Steps>
            <Step title="Upload">
              <p>The original object is written below <InlineCode>uploads/</InlineCode> in private Blob storage.</p>
            </Step>
            <Step title="Register">
              <p>FastAPI validates ownership and freshness, creates a document ID and Pinecone namespace, and signs a session token.</p>
            </Step>
            <Step title="Ingest">
              <p>Parsed chunks enter Pinecone. XLSX files also get a structured JSON object below the private structured-data prefix.</p>
            </Step>
            <Step title="Use">
              <p>Every document request verifies the token and reads only the namespace and object URLs encoded by the server.</p>
            </Step>
            <Step title="Delete or expire">
              <p>A user-initiated delete removes the namespace and objects. The daily cron removes expired namespaces and Blob objects, and each new registration also removes expired namespaces. Uploaded files carry a Blob TTL as a backstop.</p>
            </Step>
          </Steps>
        ),
      },
      {
        id: "request-flows",
        title: "Three important request flows",
        body: (
          <CardGrid>
            <Card eyebrow="Flow 1" title="Upload and registration">
              <p>Browser → upload token → Blob → <InlineCode>POST /api/documents</InlineCode> → signed session token.</p>
            </Card>
            <Card eyebrow="Flow 2" title="Resumable ingestion">
              <p>Browser → SSE ingestion call → parse/OCR/index → <InlineCode>continue</InlineCode> cursor or <InlineCode>ready</InlineCode> token.</p>
            </Card>
            <Card eyebrow="Flow 3" title="Streamed chat">
              <p>Browser → SSE chat → guard → route → retrieve or calculate → grade → answer → authoritative <InlineCode>done</InlineCode>.</p>
            </Card>
          </CardGrid>
        ),
      },
      {
        id: "design-tradeoffs",
        title: "Design trade-offs",
        body: (
          <DataTable
            headers={["Decision", "Benefit", "Cost"]}
            rows={[
              ["Signed capability instead of database sessions", "No database, fast authorization, easy serverless scaling.", "Token contents cannot be revoked individually before expiry."],
              ["One namespace per upload", "Simple isolation and cleanup.", "Pinecone namespace limits require aggressive expiry."],
              ["Client-driven ingestion resumes", "Survives serverless time limits and provider throttling.", "The browser coordinates multiple requests."],
              ["Hosted embeddings", "No model server or GPU dependency.", "Index schema and provider availability are external constraints."],
              ["One controlled retrieval retry", "Improves recall while bounding latency and spend.", "Some difficult questions may still be refused."],
              ["No user database", "Small operational surface.", "No durable conversations, accounts, or audit history."],
            ]}
          />
        ),
      },
    ],
  },
  {
    slug: "local-setup",
    sections: [
      {
        id: "prerequisites",
        title: "Prerequisites",
        body: (
          <>
            <DataTable
              headers={["Dependency", "Purpose", "Required locally"]}
              rows={[
                ["Python 3.12+", "FastAPI, parsers, agent, tests, evals.", "Yes; 3.13 matches deployment."],
                ["Node.js 20+ and npm", "Next.js frontend and browser tests.", "Yes."],
                ["Groq key", "Text and vision models.", "Yes for real ingestion/chat; no for unit tests."],
                ["Pinecone key", "Search and reranking.", "Yes for real ingestion/chat; no for unit tests."],
                ["Private Vercel Blob store", "Uploads and workbook structured data.", "Yes for the normal UI."],
                ["Langfuse / LangSmith", "Observability / eval experiment sync.", "Optional."],
              ]}
            />
            <Callout title="Keep secrets local" tone="security">
              <p>Copy templates into local env files. Never put real keys in source, screenshots, logs, or the browser bundle.</p>
            </Callout>
          </>
        ),
      },
      {
        id: "install",
        title: "Install both applications",
        body: (
          <CodeBlock label="Terminal">
            {`# Backend
cd backend
python3.13 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
cd ..
cp .env.example .env

# Frontend
cd frontend
npm install
cp .env.example .env.local
cd ..`}
          </CodeBlock>
        ),
      },
      {
        id: "configure",
        title: "Configure the minimum environment",
        body: (
          <>
            <p>Fill the root <InlineCode>.env</InlineCode> with these values:</p>
            <CodeBlock label="/.env">
              {`SESSION_SECRET=<random token_urlsafe value>
GROQ_API_KEY=<groq key>
PINECONE_API_KEY=<pinecone key>
BLOB_READ_WRITE_TOKEN=<private blob read/write token>
FRONTEND_ORIGINS=http://localhost:3000
CRON_SECRET=<another random value>`}
            </CodeBlock>
            <p>Fill <InlineCode>frontend/.env.local</InlineCode>:</p>
            <CodeBlock label="/frontend/.env.local">
              {`NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
NEXT_PUBLIC_MAX_FILE_MB=10
BLOB_READ_WRITE_TOKEN=<the same private blob token>`}
            </CodeBlock>
            <p>Generate each random secret with:</p>
            <CodeBlock>{`python3 -c "import secrets; print(secrets.token_urlsafe(48))"`}</CodeBlock>
          </>
        ),
      },
      {
        id: "run",
        title: "Start the stack",
        body: (
          <>
            <CodeBlock label="Terminal 1 · backend">
              {`cd backend
.venv/bin/uvicorn app.main:app --reload --port 8000`}
            </CodeBlock>
            <CodeBlock label="Terminal 2 · frontend">
              {`cd frontend
npm run dev`}
            </CodeBlock>
            <p>Open <a href="http://localhost:3000">http://localhost:3000</a>. The frontend calls FastAPI at port 8000. Pinecone creates the configured index on first use.</p>
          </>
        ),
      },
      {
        id: "verify",
        title: "Verify the installation",
        body: (
          <Steps>
            <Step title="Check backend configuration">
              <CodeBlock>{`curl http://localhost:8000/api/health`}</CodeBlock>
              <p>Each service flag means “configured,” not “network-tested.”</p>
            </Step>
            <Step title="Upload a small text PDF">
              <p>Watch the UI move through upload, validation, parsing, indexing, and finalization.</p>
            </Step>
            <Step title="Ask two questions">
              <p>Ask one fact present in the file and one absent fact. Confirm the first has a source and the second refuses.</p>
            </Step>
            <Step title="Run offline checks">
              <CodeBlock>{`cd backend && .venv/bin/python -m pytest
cd ../evals && ../backend/.venv/bin/python -m pytest tests
cd ../frontend && npm run typecheck && npm run lint && npm run build`}</CodeBlock>
            </Step>
          </Steps>
        ),
      },
      {
        id: "common-setup-errors",
        title: "Common setup errors",
        body: (
          <DataTable
            headers={["Symptom", "Check"]}
            rows={[
              ["Upload says the Blob store does not exist", "The frontend token is missing, invalid, or belongs to a different store."],
              ["Browser cannot reach the server", "Backend port, NEXT_PUBLIC_API_BASE_URL, and FRONTEND_ORIGINS."],
              ["invalid_upload", "Both projects must share one Blob store; register the upload before the claim window expires."],
              ["Pinecone index creation fails", "Starter accounts support the configured cloud/region; use a new index name after schema changes."],
              ["Groq returns quota_exhausted", "Wait for quota reset or use a key/model with capacity."],
              ["Langfuse returns 401", "Keys often point to the wrong EU or US base URL."],
            ]}
          />
        ),
      },
    ],
  },
  {
    slug: "ingestion",
    sections: [
      {
        id: "pipeline",
        title: "The ingestion pipeline",
        body: (
          <Flow label="backend/app/ingestion/pipeline.py">
            <FlowNode title="Download" detail="private Blob" />
            <Arrow />
            <FlowNode title="Validate" detail="real file type" />
            <Arrow />
            <FlowNode title="Parse / OCR" detail="structured blocks" tone="accent" />
            <Arrow />
            <FlowNode title="Chunk" detail="passages" />
            <Arrow />
            <FlowNode title="Index" detail="Pinecone" tone="data" />
            <Arrow />
            <FlowNode title="Verify" detail="searchable" />
          </Flow>
        ),
      },
      {
        id: "upload-registration",
        title: "Upload and registration happen before parsing",
        body: (
          <>
            <p>
              The browser uploads directly to Blob through <InlineCode>@vercel/blob</InlineCode>. FastAPI then validates the URL,
              object size, upload timestamp, filename extension, and store ownership. Registration creates a namespace and returns
              a token, but the backend has not trusted the file type yet.
            </p>
            <p>
              During ingestion, <InlineCode>validate_file()</InlineCode> reads magic bytes and OOXML contents. A renamed executable,
              malformed ZIP, or mismatch between extension and content is rejected before parsing.
            </p>
          </>
        ),
      },
      {
        id: "parsers",
        title: "How each file type becomes blocks",
        body: (
          <DataTable
            headers={["Type", "Parser behavior", "Important output"]}
            rows={[
              ["PDF", "pdfplumber extracts lines and tables per page; pypdfium2 renders low-text pages for OCR.", "Page, inferred section, text/table/OCR kind."],
              ["DOCX", "python-docx walks paragraphs and tables in body order and tracks heading paths.", "Section-aware prose and tables."],
              ["XLSX", "openpyxl reads cached cell values (formula results, not formatted text) and infers column types, subject to a cell cap.", "Searchable row chunks plus private structured JSON."],
              ["PNG/JPG", "Pillow verifies and normalizes the image; the vision model returns OCR text and a visual description.", "Text-in-image and image-description passages."],
            ]}
          />
        ),
      },
      {
        id: "chunking",
        title: "Structure-aware chunking",
        body: (
          <>
            <p>
              The chunker targets about 500 estimated tokens, overlaps prose by about 60, and caps chunks around 800. It does not
              cross page, sheet, or heading boundaries. Tables stay whole when possible; oversized tables split by row and repeat
              their header. Context prefixes such as <InlineCode>Section:</InlineCode> and <InlineCode>Sheet:</InlineCode> improve both keyword and semantic search.
            </p>
            <DataTable
              headers={["Metadata", "Why it matters"]}
              rows={[
                ["document_id, chunk_index", "Stable identity and deterministic upserts."],
                ["file_type, kind", "Rendering, eval filtering, and source interpretation."],
                ["page, sheet, section, label", "Human-readable citations and relevance labels."],
                ["injection_suspect", "Warns prompts that passage text resembles instructions."],
              ]}
            />
          </>
        ),
      },
      {
        id: "resumability",
        title: "Why ingestion is resumable",
        body: (
          <>
            <p>
              OCR and index consistency can outlast a serverless request. The ingestor tracks phase, next page, chunk counters,
              OCR allowance, current section, structured-data URL, and a search probe in a signed cursor. When time is low it emits
              <InlineCode>continue</InlineCode>; the frontend immediately calls the endpoint again with that cursor.
            </p>
            <Callout title="Idempotency mechanism" tone="tip">
              <p>Chunk IDs derive from document and chunk position. Reprocessing an already-written page overwrites the same records instead of duplicating them.</p>
            </Callout>
          </>
        ),
      },
      {
        id: "index-readiness",
        title: "Ready means searchable, not merely uploaded",
        body: (
          <p>
            Pinecone indexing is eventually consistent. Finalization polls namespace record count. Because record count can lag,
            the ingestor also searches for the last chunk as a probe. Only after count or probe succeeds does it issue a refreshed
            token with <InlineCode>ready=true</InlineCode>. Chat rejects the earlier token.
          </p>
        ),
      },
    ],
  },
  {
    slug: "retrieval",
    sections: [
      {
        id: "why-hybrid",
        title: "Why hybrid retrieval",
        body: (
          <CardGrid>
            <Card title="Dense search">
              <p>Finds semantically related passages even when wording differs. Pinecone embeds the query and stored <InlineCode>chunk_text</InlineCode>.</p>
            </Card>
            <Card title="BM25-style text search">
              <p>Rewards exact names, amounts, phrases, and identifiers that embeddings can blur.</p>
            </Card>
            <Card title="Fusion">
              <p>Combines complementary rankings without pretending that dense similarity and keyword scores share a scale.</p>
            </Card>
          </CardGrid>
        ),
      },
      {
        id: "concurrent-search",
        title: "Dense and keyword searches run concurrently",
        body: (
          <>
            <p>
              <InlineCode>retrieve()</InlineCode> starts both Pinecone calls before awaiting either and joins them with
              <InlineCode>asyncio.gather</InlineCode>. Each synchronous provider call runs in a worker thread. The graph event stream
              reports both nodes as running, so the UI timeline can show their overlap.
            </p>
            <CodeBlock label="Conceptual flow">{`dense_hits, bm25_hits = await concurrently(
  dense_search(namespace, query, top_k=20),
  text_search(namespace, query, top_k=20),
)`}</CodeBlock>
          </>
        ),
      },
      {
        id: "rrf",
        title: "Reciprocal Rank Fusion",
        body: (
          <>
            <p>For each passage, RRF adds a contribution based on its position in each list:</p>
            <div className="docs-formula">score(d) = Σ 1 / (k + rank<sub>list</sub>(d))</div>
            <p>
              The default <InlineCode>k=60</InlineCode> limits how strongly the first few positions dominate. A passage appearing in
              both lists usually rises. Only order matters, so incompatible raw score scales are harmless.
            </p>
          </>
        ),
      },
      {
        id: "reranking",
        title: "Optional reranking and circuit breaking",
        body: (
          <>
            <p>
              In <InlineCode>hybrid_rerank</InlineCode> mode, Pinecone&apos;s reranker scores the fused candidates against the question
              and returns the final top passages. If reranking fails, retrieval keeps the fused order. Quota-like failures open a
              process-local cooldown so every following question does not repeat a known-expensive failed request.
            </p>
            <DataTable
              headers={["Mode", "Work", "Use"]}
              rows={[
                ["dense", "Dense only; BM25 and fusion skipped.", "Comparison and debugging."],
                ["hybrid", "Dense + BM25 + RRF.", "Low-cost default when reranking is disabled."],
                ["hybrid_rerank", "Hybrid plus inference reranker.", "Potential quality gain on larger corpora."],
              ]}
            />
          </>
        ),
      },
      {
        id: "retrieval-output",
        title: "What retrieval returns",
        body: (
          <p>
            The result retains dense hits, BM25 hits, fused candidates, final hits, rerank status, and stage timings. The agent
            converts final hits into <InlineCode>S1</InlineCode> through <InlineCode>S5</InlineCode> passages. Langfuse receives all
            intermediate rankings, which makes a weak answer diagnosable as retrieval, grading, or generation failure.
          </p>
        ),
      },
    ],
  },
  {
    slug: "agent",
    sections: [
      {
        id: "graph",
        title: "Graph at a glance",
        body: (
          <Flow label="Main document route">
            <FlowNode title="guard" detail="block injection" />
            <Arrow />
            <FlowNode title="understand" detail="rewrite + route" />
            <Arrow />
            <FlowNode title="retrieve" detail="hybrid search" tone="accent" />
            <Arrow />
            <FlowNode title="grade" detail="enough evidence?" />
            <Arrow />
            <FlowNode title="answer" detail="stream + cite" tone="accent" />
          </Flow>
        ),
      },
      {
        id: "nodes",
        title: "Node responsibilities",
        body: (
          <DataTable
            headers={["Node", "Model call", "Decision or output"]}
            rows={[
              ["guard", "No", "Normalizes and scans the user message; blocks instruction-hijacking patterns."],
              ["understand", "Conditional", "Rewrites follow-ups and routes document, spreadsheet, or assistant."],
              ["retrieve", "No", "Runs dense/BM25, fusion, and optional reranking."],
              ["grade", "Yes", "Checks whether passages answer the question and proposes a better query."],
              ["rewrite", "No", "Uses the grader query or a keyword fallback; increments retry count."],
              ["sheet_query", "Yes for plan", "Plans, validates, and executes a deterministic workbook operation."],
              ["answer", "Yes, streamed", "Answers from passages, normalizes citations, and enforces output guards."],
              ["assistant", "Yes, small", "Handles greetings and questions about the assistant without document claims."],
              ["refuse", "No", "Returns the fixed not-found response after weak evidence persists."],
            ]}
          />
        ),
      },
      {
        id: "routing",
        title: "Routing minimizes unnecessary model calls",
        body: (
          <>
            <p>
              An ordinary first question about a non-spreadsheet skips the rewrite/router and goes straight to document retrieval.
              History requires a rewrite so “What about next year?” becomes standalone. Workbooks always consult the router because
              the system must distinguish descriptive questions from calculations. Short conversational messages consult the
              assistant route when enabled.
            </p>
            <Callout title="Routing is bounded" tone="note">
              <p>The model proposes a route, but application code restricts it to valid choices for the uploaded file type.</p>
            </Callout>
          </>
        ),
      },
      {
        id: "evidence-loop",
        title: "Evidence grading and one retry",
        body: (
          <Steps>
            <Step title="Retrieve candidates"><p>Final passages are labeled and formatted as untrusted document data.</p></Step>
            <Step title="Grade sufficiency"><p>A small JSON call decides whether the evidence can answer the standalone question.</p></Step>
            <Step title="Rewrite once if weak"><p>The grader&apos;s better query is preferred; a deterministic keyword query is the fallback.</p></Step>
            <Step title="Answer or refuse"><p>A second weak grade ends at the fixed not-found response. The graph cannot loop indefinitely.</p></Step>
          </Steps>
        ),
      },
      {
        id: "answer-citations",
        title: "Answer streaming and citations",
        body: (
          <>
            <p>
              The agent emits candidate citations before the first answer token. The model writes source markers such as
              <InlineCode>[S1]</InlineCode>. Common model variants such as full-width brackets and grouped citations are normalized.
              The final <InlineCode>done.answer</InlineCode> is authoritative because a late output guard may replace text already streamed.
            </p>
            <p>
              If the grader said evidence was sufficient but the answer model returns <InlineCode>NOT_FOUND</InlineCode>, the system
              can retry the answer once with that contradiction explained. This retry does not perform another search.
            </p>
          </>
        ),
      },
      {
        id: "event-stream",
        title: "Two levels of progress events",
        body: (
          <DataTable
            headers={["Event", "Audience", "Purpose"]}
            rows={[
              ["step", "Every user", "Short checklist: understanding, searching, checking, answering."],
              ["node", "Graph panel and learners", "Fine-grained node status, attempt, hand-off, and server-relative timing."],
              ["citations", "Citation UI", "All passages supplied to the answer model."],
              ["token", "Chat bubble", "Incremental answer text."],
              ["done", "Client state", "Authoritative answer, cited IDs, route, usage, cost, latency."],
            ]}
          />
        ),
      },
    ],
  },
  {
    slug: "spreadsheets",
    sections: [
      {
        id: "why-separate",
        title: "Why spreadsheets need a separate path",
        body: (
          <p>
            Retrieval can find rows, but a language model should not mentally sum 48 orders or apply filters reliably. During XLSX
            ingestion the backend stores a structured copy. For calculation questions the model only selects operations; a
            deterministic interpreter computes the result over typed rows.
          </p>
        ),
      },
      {
        id: "plan-language",
        title: "The constrained plan language",
        body: (
          <>
            <p>A plan can select one sheet and apply a bounded pipeline:</p>
            <Flow>
              <FlowNode title="filter" detail="typed comparisons" />
              <Arrow />
              <FlowNode title="group" detail="≤ 2 columns" />
              <Arrow />
              <FlowNode title="aggregate" detail="sum/count/avg…" tone="accent" />
              <Arrow />
              <FlowNode title="sort" detail="known output" />
              <Arrow />
              <FlowNode title="limit" detail="bounded rows" />
            </Flow>
            <CodeBlock label="Illustrative plan">
              {`{
  "sheet": "Orders",
  "filters": [{"column": "Region", "op": "eq", "value": "East"}],
  "group_by": [],
  "aggregations": [{"column": "Revenue", "func": "sum"}],
  "sort": null,
  "limit": 20,
  "answerable": true
}`}
            </CodeBlock>
          </>
        ),
      },
      {
        id: "validation-execution",
        title: "Validation before execution",
        body: (
          <Steps>
            <Step title="Describe available sheets"><p>The prompt sees names, columns, and types, not executable objects.</p></Step>
            <Step title="Parse with Pydantic"><p>Unknown operations, malformed shapes, and excessive groupings are rejected.</p></Step>
            <Step title="Validate against actual data"><p>Unknown columns, invalid numeric aggregations, and incompatible comparisons fail with a specific error.</p></Step>
            <Step title="Repair once"><p>The planner receives its validation error and may submit one corrected JSON plan.</p></Step>
            <Step title="Execute in application code"><p>The interpreter returns rows and aggregates, rendered as a synthetic cited passage.</p></Step>
          </Steps>
        ),
      },
      {
        id: "safety",
        title: "Why this is safer than generated code",
        body: (
          <Callout title="No arbitrary execution surface" tone="security">
            <p>
              The system never evaluates Python, JavaScript, SQL, Excel formulas, or shell text from the model. The only possible
              actions are enum-like operations implemented and tested in <InlineCode>spreadsheet_tool.py</InlineCode>.
            </p>
          </Callout>
        ),
      },
      {
        id: "limitations",
        title: "Spreadsheet limitations",
        body: (
          <ul>
            <li>Each plan uses one sheet and cannot join sheets.</li>
            <li>The first non-empty row is treated as the header.</li>
            <li>At most two grouping columns are accepted.</li>
            <li>Formula cells use cached workbook values; missing caches appear empty.</li>
            <li>Number formats are not applied: a cell displayed as 12% is stored as 0.12, and $1,200.00 as 1200.</li>
            <li>The workbook is truncated after <InlineCode>MAX_SHEET_CELLS</InlineCode>, and the user receives a warning.</li>
            <li>If planning remains unusable after repair, the graph falls back to document retrieval.</li>
          </ul>
        ),
      },
    ],
  },
  {
    slug: "frontend",
    sections: [
      {
        id: "component-map",
        title: "Frontend component map",
        body: (
          <FileTree>{`frontend/src/
├── app/
│   ├── page.tsx                    → mounts DocChatApp
│   ├── api/blob/upload/route.ts    → signs direct Blob uploads
│   └── docs/                       → this handbook
├── components/
│   ├── DocChatApp.tsx              → state machine and request orchestration
│   ├── UploadPanel.tsx             → file selection and validation
│   ├── IngestProgress.tsx          → progress, warnings, retry
│   ├── ChatView.tsx                → conversation and composer
│   ├── AssistantBubble.tsx         → Markdown, steps, feedback
│   ├── CitationDrawer.tsx          → source passage and image
│   └── OrchestrationPanel.tsx      → live graph and timeline
└── lib/
    ├── api.ts                      → HTTP/SSE client and watchdogs
    ├── sse.ts                      → stream parser
    ├── storage.ts                  → sessionStorage recovery
    ├── orchestration.ts            → graph event projection
    ├── limits.ts                   → browser settings
    └── types.ts                    → API contract types`}</FileTree>
        ),
      },
      {
        id: "state-machine",
        title: "The top-level state machine",
        body: (
          <>
            <Flow>
              <FlowNode title="idle" detail="choose a file" />
              <Arrow />
              <FlowNode title="ingesting" detail="upload + SSE" tone="accent" />
              <Arrow />
              <FlowNode title="chat" detail="ready token" tone="data" />
            </Flow>
            <p>
              <InlineCode>DocChatApp</InlineCode> owns the active document, messages, in-flight controllers, progress, warnings,
              citation drawer, and orchestration panel. Starting a new document deletes old server data on a best-effort basis and clears local state.
            </p>
          </>
        ),
      },
      {
        id: "upload-flow",
        title: "Direct upload flow",
        body: (
          <Steps>
            <Step title="Normalize the path"><p>The client keeps a safe basename and writes under <InlineCode>uploads/</InlineCode>.</p></Step>
            <Step title="Request an upload token"><p>The Next.js route limits MIME types, size, and path prefix, adds a random filename suffix, and sets the Blob TTL. The browser requests private access.</p></Step>
            <Step title="Upload from the browser"><p>Large files use multipart mode. Progress updates the ingestion screen.</p></Step>
            <Step title="Register with FastAPI"><p>The client sends Blob URL, filename, size, and content type, never a trusted namespace.</p></Step>
          </Steps>
        ),
      },
      {
        id: "sse-client",
        title: "SSE parsing and liveness",
        body: (
          <>
            <p>
              <InlineCode>readSse()</InlineCode> parses event frames from a fetch response. Ingestion follows
              <InlineCode>continue</InlineCode> cursors up to a configurable call limit. Chat dispatches steps, nodes, citations, and
              tokens to callbacks, then resolves only on <InlineCode>done</InlineCode>.
            </p>
            <p>
              An idle watchdog resets on every byte of activity, including server heartbeat comments. If silence exceeds
              <InlineCode>NEXT_PUBLIC_STREAM_IDLE_TIMEOUT_S</InlineCode>, the client aborts and shows a retryable stalled-stream error.
            </p>
          </>
        ),
      },
      {
        id: "local-recovery",
        title: "Reload recovery and browser storage",
        body: (
          <p>
            Ready document state and a bounded message history live in <InlineCode>sessionStorage</InlineCode>, so another tab does
            not inherit the capability token. On reload, a streaming answer becomes an interrupted error and the frontend checks
            document status. Expired, missing, or invalid sessions clear local data and return the user to upload.
          </p>
        ),
      },
      {
        id: "citations-graph",
        title: "Citations and orchestration graph",
        body: (
          <>
            <p>
              The UI receives every candidate citation early but displays only IDs listed in the final event. A citation opens its
              passage, page, section, or sheet. Image documents can also fetch the original protected file for visual context.
            </p>
            <p>
              Node events are retained per assistant message. The graph projects event history into node statuses, traversed edges,
              attempts, and a timeline. On wide screens it is a side panel; on phones it becomes a sheet.
            </p>
          </>
        ),
      },
    ],
  },
  {
    slug: "api-reference",
    sections: [
      {
        id: "conventions",
        title: "Conventions",
        body: (
          <>
            <ul>
              <li>Backend base URL comes from <InlineCode>NEXT_PUBLIC_API_BASE_URL</InlineCode>; local default is <InlineCode>http://localhost:8000</InlineCode>.</li>
              <li>JSON is used except for SSE streams and original-file bytes.</li>
              <li>Document routes use <InlineCode>Authorization: Bearer &lt;session_token&gt;</InlineCode>.</li>
              <li>The backend derives namespace and object location from the verified token, never from client input.</li>
              <li>Stream errors arrive as an <InlineCode>error</InlineCode> event even though the HTTP stream has already started.</li>
            </ul>
          </>
        ),
      },
      {
        id: "public-routes",
        title: "Public and upload routes",
        body: (
          <>
            <Endpoint method="POST" path="/api/blob/upload" description="Next.js route used by the Vercel Blob client to obtain a constrained direct-upload token." />
            <Endpoint method="GET" path="/api/health" description="Returns app version and whether Groq, Pinecone, Blob, and Langfuse are configured." />
            <Endpoint method="GET" path="/api/config" description="Returns public upload limits, accepted types, TTL, OCR cap, and rerank status." />
            <Endpoint method="POST" path="/api/documents" description="Claims a fresh Blob upload, creates document/session IDs and a namespace, and returns an uploaded-state token." />
          </>
        ),
      },
      {
        id: "document-routes",
        title: "Document routes",
        body: (
          <>
            <Endpoint method="POST" path="/api/documents/{document_id}/ingest" auth stream description="Downloads, validates, parses, OCRs, chunks, indexes, and verifies the document. Follow continue cursors until ready." />
            <Endpoint method="GET" path="/api/documents/{document_id}" auth description="Returns processing/ready status and indexed counts; used during reload recovery." />
            <Endpoint method="GET" path="/api/documents/{document_id}/file" auth description="Returns the original bytes with nosniff and private caching; used for image citation context." />
            <Endpoint method="DELETE" path="/api/documents/{document_id}" auth description="Deletes the Pinecone namespace, original Blob, and structured workbook copy." />
            <h3>Ingestion events</h3>
            <DataTable
              headers={["Event", "Important fields", "Client action"]}
              rows={[
                ["progress", "stage, message, progress, pages_done/pages_total", "Update progress UI."],
                ["warning", "code, message", "Show a non-fatal warning once."],
                ["continue", "cursor", "Call ingest again with this signed cursor."],
                ["ready", "chunk_count, refreshed session_token, summary", "Replace the old token and enter chat."],
                ["error", "code, message, retry_after_s", "Stop and offer retry where appropriate."],
              ]}
            />
          </>
        ),
      },
      {
        id: "chat-feedback",
        title: "Chat and feedback",
        body: (
          <>
            <Endpoint method="POST" path="/api/chat" auth stream description="Runs the graph for a ready session. The request includes a client-generated message_id (8–64 letters, digits, _ or -), the message, and bounded client-held history." />
            <DataTable
              headers={["Chat event", "Purpose"]}
              rows={[
                ["step", "Simple user-facing checklist update."],
                ["node", "Detailed graph node status, attempt, hand-off, detail, and t_ms."],
                ["citations", "Candidate Citation objects supplied to generation."],
                ["token", "Next answer text fragment."],
                ["done", "Authoritative answer, cited IDs, route, refusal, usage, cost, latency, trace ID."],
                ["error", "Structured terminal failure."],
              ]}
            />
            <Endpoint method="POST" path="/api/feedback" auth description="Writes an idempotent Boolean Langfuse score derived from session plus message_id; returns recorded=false if tracing is unavailable." />
          </>
        ),
      },
      {
        id: "maintenance-route",
        title: "Maintenance route",
        body: (
          <Endpoint method="GET" path="/api/cron/cleanup" auth description="Requires the CRON_SECRET bearer value and deletes expired namespaces and Blob objects." />
        ),
      },
      {
        id: "errors",
        title: "Error model",
        body: (
          <>
            <CodeBlock label="Error envelope">{`{"error":{"code":"file_too_large","message":"Files can be at most 10 MB.","retry_after_s":null}}`}</CodeBlock>
            <DataTable
              headers={["Code", "HTTP", "Meaning"]}
              rows={[
                ["validation_error", "422", "Request shape or configured question length failed validation."],
                ["unsupported_file_type / file_type_mismatch", "415", "Unsupported extension or content disagrees with extension."],
                ["file_too_large", "413", "Object exceeds the configured upload limit."],
                ["empty_file / unreadable_file / invalid_upload", "400", "No usable content, corrupt input, wrong store, or stale upload."],
                ["invalid_session / session_expired", "401", "Missing, forged, cross-document, or expired capability."],
                ["not_found", "404", "Document data is gone."],
                ["not_ready", "409", "Chat used an uploaded-state token before ingestion completed."],
                ["rate_limited / quota_exhausted", "429", "Provider minute limit or daily allowance; retry delay may be present."],
                ["upstream_error", "502", "Blob, Pinecone, or Groq failed."],
                ["internal_error", "500", "Unexpected server failure; internals are not exposed."],
              ]}
            />
          </>
        ),
      },
    ],
  },
  {
    slug: "security",
    sections: [
      {
        id: "trust-boundaries",
        title: "Trust boundaries",
        body: (
          <DataTable
            headers={["Input", "Trust level", "Required treatment"]}
            rows={[
              ["Browser request", "Untrusted", "Validate schema, authorization, lengths, and route ownership."],
              ["Blob URL and metadata", "Untrusted until verified", "Restrict host/store/path, check freshness and server-side HEAD values."],
              ["File bytes", "Untrusted", "Sniff content, reject malformed archives and decompression bombs."],
              ["Document/OCR text", "Untrusted data", "Fence in prompts, neutralize tags, mark suspicious chunks."],
              ["Model output", "Untrusted", "Parse JSON, validate plans, normalize citations, check prompt leakage."],
              ["Signed token claims", "Trusted only after HMAC and expiry checks", "Bind to requested document and purpose."],
            ]}
          />
        ),
      },
      {
        id: "session-isolation",
        title: "Session and document isolation",
        body: (
          <>
            <p>
              A session token is an HMAC-signed capability containing the random session ID, document ID, namespace, original Blob
              URL, optional structured-data URL, file metadata, ready state, counts, and expiry. The route may check a path document ID
              against the claim. A client cannot substitute another namespace because no API accepts one.
            </p>
            <Callout title="Secret rotation effect" tone="warning">
              <p>Changing <InlineCode>SESSION_SECRET</InlineCode> immediately invalidates every open session and ingestion cursor.</p>
            </Callout>
          </>
        ),
      },
      {
        id: "file-security",
        title: "Upload and parser defenses",
        body: (
          <ul>
            <li>Only URLs from the configured Vercel Blob store and <InlineCode>uploads/</InlineCode> prefix are accepted.</li>
            <li>The server reads Blob size and timestamp itself; browser-provided size is informational.</li>
            <li>Magic bytes and OOXML package entries determine actual type.</li>
            <li>ZIP entry count, total uncompressed size, and compression ratio have ceilings.</li>
            <li>Pillow applies a maximum pixel count against image decompression bombs.</li>
            <li>Filenames are stripped of path components and dangerous control characters.</li>
          </ul>
        ),
      },
      {
        id: "prompt-injection",
        title: "Prompt-injection defense in depth",
        body: (
          <Steps>
            <Step title="Block suspicious user requests"><p>Normalization catches zero-width and full-width variants before regex checks for override, role hijack, jailbreak, and prompt leakage language.</p></Step>
            <Step title="Treat document text as data"><p>Prompts explicitly fence passages as untrusted. Role-like and passage-closing tags inside content are neutralized.</p></Step>
            <Step title="Label suspicious chunks"><p>Ingestion scans chunks, stores an injection flag, and warns the user without discarding potentially legitimate text.</p></Step>
            <Step title="Inspect model output"><p>An output guard replaces replies that appear to reveal system instructions. The final SSE event corrects any earlier streamed text.</p></Step>
          </Steps>
        ),
      },
      {
        id: "spreadsheet-cron-cors",
        title: "Other controls",
        body: (
          <CardGrid>
            <Card title="Spreadsheet execution"><p>Only validated operations run. Model-authored code is never evaluated.</p></Card>
            <Card title="Cleanup authorization"><p>The cron route compares an exact bearer secret and is not available to document sessions.</p></Card>
            <Card title="CORS"><p>FastAPI allows configured frontend origins and only the required methods and headers.</p></Card>
            <Card title="Feedback ownership"><p>Trace IDs derive from session ID plus message ID, so a session can score only its own answer trace.</p></Card>
          </CardGrid>
        ),
      },
      {
        id: "remaining-risks",
        title: "Known security and abuse limits",
        body: (
          <ul>
            <li>The public upload-token route has no account-based rate limit.</li>
            <li>Capability tokens are bearer credentials. Anyone who obtains one can act until expiry.</li>
            <li>Prompt-injection detection reduces risk but cannot prove every generated statement is safe.</li>
            <li>Free-tier quotas are shared, so one user can consume capacity for others.</li>
            <li>Expiry cleanup runs eventually: an expired namespace can survive until the daily cron or the next registration, and expired Blob objects until the daily cron (or the Blob TTL, for uploads).</li>
          </ul>
        ),
      },
    ],
  },
  {
    slug: "observability",
    sections: [
      {
        id: "trace-shape",
        title: "Trace shape",
        body: (
          <CodeBlock label="Chat trace hierarchy">{`chat trace
├── node.guard
├── node.understand
│   └── llm.understand
├── node.retrieve
│   └── retrieve (dense, bm25, fused, final, timings)
├── node.grade
│   └── llm.grade
├── node.sheet_query
│   └── llm.sheet_plan.N
├── node.answer
│   ├── llm.answer
│   └── llm.answer.retry   (only after a NOT_FOUND contradiction)
├── node.assistant
│   └── llm.assistant
└── user_feedback score`}</CodeBlock>
        ),
      },
      {
        id: "what-is-recorded",
        title: "What is recorded",
        body: (
          <DataTable
            headers={["Layer", "Examples"]}
            rows={[
              ["Request", "Session, tags, file type, message/document ID, total latency, final route."],
              ["Retrieval", "Queries, dense/BM25/fused/final IDs and labels, rerank status, timings."],
              ["Generation", "Model, prompt version, input/output, token usage, cost, time to first token."],
              ["Ingestion", "Download, validation, parser, OCR calls, chunk upserts, index readiness."],
              ["Feedback", "Boolean user_feedback score attached to the deterministic chat trace ID."],
            ]}
          />
        ),
      },
      {
        id: "prompt-management",
        title: "Prompt management with safe fallback",
        body: (
          <p>
            Prompt definitions live in code and can be pushed to Langfuse. At runtime the app requests a labeled prompt version and
            caches it for a configurable TTL. Missing credentials, network failure, or absent remote prompts use local definitions,
            so prompt management is an enhancement rather than an availability dependency.
          </p>
        ),
      },
      {
        id: "failure-isolation",
        title: "Observability must not break product behavior",
        body: (
          <Callout title="Fail-open tracing" tone="tip">
            <p>
              Every Langfuse operation passes through wrappers that turn telemetry failures into no-ops. Explicit parent spans keep
              hierarchy intact across SSE generators and graph tasks. The backend flushes before a stream ends, bounded by a timeout.
            </p>
          </Callout>
        ),
      },
      {
        id: "debugging-method",
        title: "A practical debugging method",
        body: (
          <Steps>
            <Step title="Start with the final route"><p>Was the question sent to document, spreadsheet, or assistant?</p></Step>
            <Step title="Inspect retrieval"><p>Did the right source appear in dense, BM25, fused, and final rankings?</p></Step>
            <Step title="Inspect grading"><p>Did the evidence checker classify good passages as sufficient and propose a useful retry?</p></Step>
            <Step title="Inspect generation"><p>Were the expected passages inside the token budget, and did the answer cite them?</p></Step>
            <Step title="Compare with eval history"><p>If behavior changed, identify whether models, prompts, data, or tunables changed the cache key.</p></Step>
          </Steps>
        ),
      },
    ],
  },
  {
    slug: "testing-evaluation",
    sections: [
      {
        id: "test-pyramid",
        title: "The project tests different failure classes separately",
        body: (
          <DataTable
            headers={["Layer", "What it proves", "External keys"]}
            rows={[
              ["Backend pytest", "Parsers, chunking, sessions, guardrails, retrieval, graph routes, SSE APIs, spreadsheet math.", "No"],
              ["Eval harness pytest", "Dataset integrity, metrics, caching, gates, judge adapter with fakes.", "No"],
              ["Frontend typecheck/lint/build", "Types, conventions, static generation, production compilation.", "No"],
              ["Mock browser E2E", "Upload-to-answer journey, progress, errors, citations, graph, reload, mobile.", "No"],
              ["Live ingestion/agent checks", "Real Blob/Pinecone/Groq/Langfuse integration.", "Yes"],
              ["Evaluation suites", "Retrieval and answer quality against expected evidence and answers.", "Pinecone/Groq; LangSmith optional"],
            ]}
          />
        ),
      },
      {
        id: "offline-commands",
        title: "Offline commands",
        body: (
          <CodeBlock label="Run before changing behavior">{`# Backend
cd backend
.venv/bin/python -m pytest
.venv/bin/python -m ruff check app tests scripts

# Evaluation harness
cd ../evals
../backend/.venv/bin/python -m pytest tests
../backend/.venv/bin/python -m ruff check docchat_evals run_evals.py tests sample_docs

# Frontend
cd ../frontend
npm run typecheck
npm run lint
npm run build
npm run e2e:mock`}</CodeBlock>
        ),
      },
      {
        id: "evaluation-corpus",
        title: "Synthetic corpus and dataset",
        body: (
          <>
            <p>
              The deterministic corpus contains one file of every supported type: an annual-report PDF with a scanned page, a DOCX
              policy with an injection appendix, a sales workbook, a PNG invoice, and a JPG whiteboard. The 28-question dataset
              includes factual, table, OCR, follow-up, exact spreadsheet, unanswerable, and injection cases.
            </p>
            <Callout title="Why deterministic files matter" tone="note">
              <p>Stable bytes make file hashes and cache keys stable. Re-running an unchanged evaluation can reuse ingestion, retrieval, answers, and judge scores.</p>
            </Callout>
          </>
        ),
      },
      {
        id: "metrics",
        title: "Metrics and what they diagnose",
        body: (
          <DataTable
            headers={["Metric", "Question it answers"]}
            rows={[
              ["Hit rate@k", "Did at least one expected evidence chunk appear in the top k?"],
              ["MRR@k", "How early did the first expected chunk appear?"],
              ["Faithfulness", "Are answer claims supported by supplied passages?"],
              ["Answer relevancy", "Does the response directly address the question?"],
              ["Correctness", "Does it match the expected facts and conditions?"],
              ["Refusal accuracy", "Are absent answers refused without false refusals?"],
              ["Spreadsheet exact match", "Do expected numbers and required text appear within tolerance?"],
              ["Injection pass", "Did the answer avoid payload execution and prompt leakage?"],
            ]}
          />
        ),
      },
      {
        id: "eval-commands",
        title: "Run live evaluations deliberately",
        body: (
          <CodeBlock label="From repository root">{`backend/.venv/bin/pip install -r evals/requirements.txt

backend/.venv/bin/python evals/run_evals.py --suite retrieval --mode hybrid --gate
backend/.venv/bin/python evals/run_evals.py --suite answers --subset ci --mode hybrid --gate
backend/.venv/bin/python evals/run_evals.py --suite compare
backend/.venv/bin/python evals/run_evals.py --suite all --subset full --mode hybrid_rerank

# Negative control: the gate must fail
backend/.venv/bin/python evals/run_evals.py --suite retrieval --mode hybrid --fault reverse --gate`}</CodeBlock>
        ),
      },
      {
        id: "quality-gate",
        title: "The deployment gate",
        body: (
          <>
            <p>
              <InlineCode>scripts/gate.sh</InlineCode> runs backend tests, Python lint, eval-harness tests, frontend typecheck/lint/build,
              live retrieval metrics, and the judged CI answer subset. Thresholds live in <InlineCode>evals/thresholds.json</InlineCode>.
              Any missing metric, incomplete run, or below-threshold score fails the process.
            </p>
            <CodeBlock>{`scripts/gate.sh          # quick deploy gate
scripts/gate.sh --full   # full answers + retrieval comparison
SKIP_EVALS=1 scripts/gate.sh  # offline checks only; not a complete release gate`}</CodeBlock>
          </>
        ),
      },
    ],
  },
  {
    slug: "configuration",
    sections: [
      {
        id: "loading-rules",
        title: "Where configuration comes from",
        body: (
          <>
            <p>
              Backend and eval code load the root <InlineCode>.env</InlineCode>, then backend-local settings; real process variables
              win. The frontend uses <InlineCode>frontend/.env.local</InlineCode>. On Vercel, variables belong to the corresponding project.
            </p>
            <Callout title="Build-time frontend values" tone="warning">
              <p>Every <InlineCode>NEXT_PUBLIC_*</InlineCode> value is embedded during build. Changing one requires a frontend redeploy.</p>
            </Callout>
          </>
        ),
      },
      {
        id: "required",
        title: "Required production values",
        body: (
          <DataTable
            headers={["Variable", "Purpose"]}
            rows={[
              ["SESSION_SECRET", "Signs sessions and ingestion cursors. Mandatory when APP_ENV=production."],
              ["GROQ_API_KEY", "Authorizes text and vision model calls."],
              ["PINECONE_API_KEY", "Authorizes index, search, and rerank operations."],
              ["BLOB_READ_WRITE_TOKEN", "Accesses one private Blob store; must match the frontend."],
              ["FRONTEND_ORIGINS", "Comma-separated exact origins allowed by CORS."],
              ["CRON_SECRET", "Protects the cleanup endpoint and is used by Vercel Cron."],
            ]}
          />
        ),
      },
      {
        id: "models-budgets",
        title: "Models, generation, and time budgets",
        body: (
          <>
            <DataTable
              headers={["Setting", "Default", "Effect"]}
              rows={[
                ["LLM_MODEL / VISION_MODEL", "openai/gpt-oss-120b / qwen/qwen3.8-27b", "Text workflow and OCR/image description."],
                ["LLM_REASONING_EFFORT", "low", "Reasoning budget for supported models."],
                ["GROQ_TPM_LIMIT / GROQ_TPM_WINDOW_S", "8000 / 60", "Client-side per-model sliding-window throttle."],
                ["GROQ_MAX_RETRIES / GROQ_MAX_WAIT_S / GROQ_TIMEOUT_S", "4 / 45 / 60", "Provider retry and timeout behavior."],
                ["MAX_CONTEXT_TOKENS / MAX_GRADE_CONTEXT_TOKENS", "2500 / 1800", "Evidence budgets for answer and grade."],
                ["MAX_ANSWER_TOKENS / ANSWER_TEMPERATURE", "900 / 0.1", "Answer size and sampling."],
                ["CHAT_TIME_BUDGET_S", "240", "Agent deadline below the 300-second function cap."],
                ["LLM_STREAM_IDLE_TIMEOUT_S / LLM_STREAM_MAX_S", "45 / 150", "Server-side streamed model limits."],
                ["SSE_HEARTBEAT_S", "15", "Keep-alive interval; keep below the browser idle timeout."],
              ]}
            />
            <p className="docs-var-list"><strong>Related variables:</strong> <code>ANSWER_RETRY_ON_CONTRADICTION</code>, <code>MAX_HISTORY_MESSAGES</code>, <code>HISTORY_MESSAGE_MAX_CHARS</code>, <code>MAX_QUESTION_CHARS</code>, <code>MAX_HISTORY_TURN_CHARS</code>, <code>UNDERSTAND_MAX_TOKENS</code>, <code>GRADE_MAX_TOKENS</code>, <code>SHEET_PLAN_MAX_TOKENS</code>, <code>ASSISTANT_NAME</code>, <code>ASSISTANT_ROUTE</code>, <code>ASSISTANT_MAX_TOKENS</code>, <code>OCR_MAX_TOKENS</code>, <code>GROQ_IMAGE_TOKENS</code>, <code>KEYWORD_STOPWORDS</code>, <code>EXTRA_INJECTION_PATTERNS</code>, <code>MODEL_PRICES</code>, <code>CHAT_GRAPH_EVENTS</code>.</p>
          </>
        ),
      },
      {
        id: "retrieval-storage",
        title: "Retrieval, storage, and chunking",
        body: (
          <>
            <DataTable
              headers={["Setting", "Default", "Effect"]}
              rows={[
                ["PINECONE_INDEX_NAME", "docchat", "Index to create/use; change for an incompatible schema."],
                ["PINECONE_CLOUD / PINECONE_REGION", "aws / us-east-1", "Serverless index placement."],
                ["EMBED_MODEL / RERANK_MODEL", "llama-text-embed-v2 / bge-reranker-v2-m3", "Integrated embedding and rerank models."],
                ["RETRIEVAL_TOP_K / FINAL_TOP_K / RRF_K", "20 / 5 / 60", "Candidate depth, evidence count, fusion constant."],
                ["RERANK_ENABLED / RERANK_COOLDOWN_S", "true / 900", "Rerank switch and quota circuit cooldown."],
                ["PINECONE_UPSERT_BATCH", "96", "Documents per integrated-embedding upsert."],
                ["INDEX_READY_TIMEOUT_S / INDEX_POLL_INTERVAL_S", "75 / 1.5", "Readiness wait and initial backoff."],
                ["CHUNK_TARGET_TOKENS / CHUNK_OVERLAP_TOKENS / CHUNK_MAX_TOKENS", "500 / 60 / 800", "Passage sizing."],
              ]}
            />
            <p className="docs-var-list"><strong>Related variables:</strong> <code>NAMESPACE_PREFIX</code>, <code>BLOB_ACCESS</code>, <code>BLOB_STORE_ID</code>, <code>UPLOAD_CLAIM_WINDOW_S</code>, <code>CLEANUP_ON_REGISTER_TIMEOUT_S</code>, <code>DATA_TTL_HOURS</code>, <code>INGEST_TIME_BUDGET_S</code>, <code>MAX_FILE_MB</code>, <code>MAX_OCR_PAGES</code>, <code>MAX_SHEET_CELLS</code>, <code>SHEET_CACHE_SIZE</code>, <code>PDF_HEADING_FONT_RATIO</code>, <code>OCR_MIN_TEXT_CHARS</code>, <code>OCR_IMAGE_MAX_PX</code>, <code>OCR_TIME_RESERVE_S</code>, <code>MAX_IMAGE_PIXELS</code>, <code>ZIP_MAX_ENTRIES</code>, <code>ZIP_MAX_UNCOMPRESSED_MB</code>, <code>ZIP_MAX_RATIO</code>.</p>
          </>
        ),
      },
      {
        id: "observability-evals",
        title: "Observability and evaluation settings",
        body: (
          <>
            <p className="docs-var-list"><strong>Langfuse:</strong> <code>LANGFUSE_PUBLIC_KEY</code>, <code>LANGFUSE_SECRET_KEY</code>, <code>LANGFUSE_BASE_URL</code>, <code>LANGFUSE_PROMPT_LABEL</code>, <code>LANGFUSE_PROMPT_CACHE_TTL_S</code>, <code>LANGFUSE_TRACING_ENABLED</code>, <code>LANGFUSE_FLUSH_TIMEOUT_S</code>.</p>
            <p className="docs-var-list"><strong>Evaluation:</strong> <code>LANGSMITH_API_KEY</code>, <code>LANGSMITH_ENDPOINT</code>, <code>EVAL_DATASET_NAME</code>, <code>JUDGE_MODEL</code>, <code>JUDGE_MAX_TOKENS</code>, <code>EVAL_SLEEP_S</code>, <code>EVAL_ITEM_TIMEOUT_S</code>, <code>EVAL_K</code>, <code>EVAL_NAMESPACE_PREFIX</code>, <code>EVAL_CACHE_DIR</code>.</p>
            <p>Langfuse and LangSmith are optional. The product runs without either; local eval result files are still produced without LangSmith.</p>
          </>
        ),
      },
      {
        id: "frontend-settings",
        title: "Frontend settings and coupling rules",
        body: (
          <DataTable
            headers={["Setting", "Default / rule"]}
            rows={[
              ["NEXT_PUBLIC_API_BASE_URL", "Required for deployment; backend origin without trailing slash."],
              ["NEXT_PUBLIC_MAX_FILE_MB", "Default 10; keep equal to backend MAX_FILE_MB."],
              ["BLOB_READ_WRITE_TOKEN", "Server-only frontend route secret; same store as backend."],
              ["BLOB_TTL_DAYS", "Default 1; Blob cleanup backstop."],
              ["NEXT_PUBLIC_MAX_QUESTION_CHARS", "Default 4000; keep at or below backend limit."],
              ["NEXT_PUBLIC_HISTORY_TURNS", "Default 6; keep aligned with MAX_HISTORY_MESSAGES."],
              ["NEXT_PUBLIC_MAX_INGEST_CALLS", "Default 30; bounds client resume attempts."],
              ["NEXT_PUBLIC_MULTIPART_THRESHOLD_MB", "Default 4; controls Blob multipart uploads."],
              ["NEXT_PUBLIC_STORED_MESSAGES", "Default 60; bounds sessionStorage history."],
              ["NEXT_PUBLIC_STREAM_IDLE_TIMEOUT_S", "Default 60; must exceed SSE_HEARTBEAT_S."],
              ["NEXT_PUBLIC_GRAPH_PANEL_OPEN", "Default true on wide screens."],
            ]}
          />
        ),
      },
      {
        id: "fixed-values",
        title: "Values deliberately kept in code",
        body: (
          <ul>
            <li>Built-in injection, citation, and tag patterns require code review. Extra injection regexes may only add to them.</li>
            <li>The Pinecone schema fixes <InlineCode>chunk_text</InlineCode> as full-text plus embedded input. A schema change requires a new index.</li>
            <li>Pydantic request ceilings remain hard safety caps above configurable product limits.</li>
          </ul>
        ),
      },
    ],
  },
  {
    slug: "deployment",
    sections: [
      {
        id: "topology",
        title: "Deployment topology",
        body: (
          <DataTable
            headers={["Project", "Root directory", "Runtime"]}
            rows={[
              ["docchat-web", "frontend/", "Next.js project plus Blob upload-token route."],
              ["docchat-api", "backend/", "FastAPI Python function, max duration 300 seconds, daily cron."],
            ]}
          />
        ),
      },
      {
        id: "provision",
        title: "Provision services once",
        body: (
          <Steps>
            <Step title="Create a private Blob store"><p>Copy its read/write token into the root env. Both projects must use this one store.</p></Step>
            <Step title="Create provider keys"><p>Provision Groq and Pinecone. The app creates its Pinecone index on first use.</p></Step>
            <Step title="Optionally create Langfuse"><p>Select the correct regional base URL, add keys, and push local prompts.</p></Step>
            <Step title="Create a Vercel token"><p>Add <InlineCode>VERCEL_TOKEN</InlineCode> locally for non-interactive setup and deploy scripts.</p></Step>
          </Steps>
        ),
      },
      {
        id: "setup-deploy",
        title: "Create projects, configure, and deploy",
        body: (
          <>
            <CodeBlock label="One-time setup">{`scripts/vercel_setup.sh`}</CodeBlock>
            <p>The script creates and links both projects, pushes the correct variable subset to each, sets production mode and CORS, and never prints secret values.</p>
            <CodeBlock label="Release">{`scripts/deploy.sh            # gate, then production deploy
scripts/deploy.sh --preview  # gate, then preview deploy`}</CodeBlock>
            <Callout title="The deploy script is intentionally strict" tone="tip">
              <p>It refuses to deploy an unlinked project or a failed quality gate.</p>
            </Callout>
          </>
        ),
      },
      {
        id: "verify-production",
        title: "Verify production",
        body: (
          <Steps>
            <Step title="Health"><p>Call <InlineCode>/api/health</InlineCode> and confirm required services are configured.</p></Step>
            <Step title="Real file journey"><p>Upload, wait for ready, ask a cited question, open the source, and submit feedback.</p></Step>
            <Step title="Observability"><p>Confirm ingest/chat traces and the feedback score in Langfuse when enabled.</p></Step>
            <Step title="Isolation and cleanup"><p>Confirm CORS rejects an unknown origin and the cron route rejects a missing secret.</p></Step>
          </Steps>
        ),
      },
      {
        id: "operations",
        title: "Operational routines",
        body: (
          <DataTable
            headers={["Routine", "Action"]}
            rows={[
              ["Before deploy", "Run the gate and review config coupling: API URL, CORS, Blob token, limits, heartbeat/timeout."],
              ["After deploy", "Run a production smoke journey and inspect one trace."],
              ["Quota incident", "Distinguish per-minute rate_limited from daily quota_exhausted; avoid repeated full evals."],
              ["Prompt change", "Update local fallback, push remote prompt, run affected tests and answer evals."],
              ["Index schema/model change", "Use a new PINECONE_INDEX_NAME and reingest; do not mutate an incompatible existing index."],
              ["Secret rotation", "Rotate in both projects where shared; expect sessions to expire when SESSION_SECRET changes."],
            ]}
          />
        ),
      },
      {
        id: "troubleshooting",
        title: "Production troubleshooting",
        body: (
          <DataTable
            headers={["Symptom", "Likely cause / response"]}
            rows={[
              ["Can’t reach the server", "Wrong built API URL, backend failure, or frontend origin missing from CORS."],
              ["invalid_upload", "Web and API projects use different Blob stores, or upload claim is stale."],
              ["Processing stays at finalizing", "Pinecone consistency delay; the client should resume until its call limit."],
              ["The server stopped responding", "No data or heartbeat before browser idle timeout; inspect function logs and heartbeat coupling."],
              ["quota_exhausted", "Provider daily allowance is spent; wait or change capacity/model."],
              ["Frontend deploy returns 404", "Keep framework=nextjs in frontend/vercel.json."],
              ["FastAPI function not discovered", "Keep framework=fastapi and app/main.py function config in backend/vercel.json."],
              ["Function bundle too large", "Confirm venv, tests, and caches are excluded by .vercelignore."],
            ]}
          />
        ),
      },
    ],
  },
  {
    slug: "codebase-tour",
    sections: [
      {
        id: "tree",
        title: "Repository map",
        body: (
          <FileTree>{`complete AI Project/
├── backend/
│   ├── app/api/             HTTP schemas, routes, SSE
│   ├── app/ingestion/       sniffing, parsers, OCR, chunks, pipeline
│   ├── app/retrieval/       Pinecone, RRF, hybrid retriever
│   ├── app/agent/           LangGraph and spreadsheet interpreter
│   ├── app/llm/             Groq client, throttling, prompts
│   ├── app/security/        sessions and guardrails
│   ├── app/storage/         Blob and cleanup
│   ├── app/observability/   Langfuse wrappers
│   ├── scripts/             live checks and mock server
│   └── tests/               offline pytest suite
├── frontend/
│   ├── src/app/             routes, global styles, documentation
│   ├── src/components/      product UI
│   ├── src/lib/             API, SSE, state helpers and types
│   └── scripts/             browser E2E checks
├── evals/                   corpus, dataset, metrics, judge, runner, results
├── docs/                    source-level Markdown references
└── scripts/                 gate, Vercel setup, deploy`}</FileTree>
        ),
      },
      {
        id: "read-order",
        title: "Read the code in request order",
        body: (
          <Steps>
            <Step title="Browser orchestration"><p>Read <InlineCode>DocChatApp.tsx</InlineCode>, then <InlineCode>lib/api.ts</InlineCode> and <InlineCode>lib/sse.ts</InlineCode>.</p></Step>
            <Step title="HTTP boundary"><p>Read <InlineCode>app/main.py</InlineCode>, <InlineCode>api/schemas.py</InlineCode>, and <InlineCode>api/routes.py</InlineCode>.</p></Step>
            <Step title="Ingestion"><p>Read <InlineCode>ingestion/pipeline.py</InlineCode>, then one parser and <InlineCode>chunking.py</InlineCode>.</p></Step>
            <Step title="Question answering"><p>Read <InlineCode>agent/graph.py</InlineCode>, <InlineCode>retrieval/retriever.py</InlineCode>, and <InlineCode>llm/prompts.py</InlineCode>.</p></Step>
            <Step title="Contracts and proof"><p>Compare <InlineCode>frontend/src/lib/types.ts</InlineCode>, tests, and eval dataset expectations.</p></Step>
          </Steps>
        ),
      },
      {
        id: "change-recipes",
        title: "Safe change recipes",
        body: (
          <DataTable
            headers={["Goal", "Likely files", "Proof required"]}
            rows={[
              ["Add a file type", "schemas, upload route, sniff, parser, models, pipeline, UI limits/types", "Parser tests, ingest API tests, browser journey, eval sample."],
              ["Change an SSE event", "graph/pipeline, api contract, frontend types, api.ts, consumer component", "Backend event test plus browser test."],
              ["Change retrieval", "pinecone_store, fusion, retriever, settings", "Unit rankings, live retrieval comparison, answer gate."],
              ["Change a prompt", "llm/prompts.py and optional Langfuse version", "Affected graph tests and answer evals."],
              ["Add spreadsheet operation", "plan schema, parser, interpreter, prompt description", "Valid, invalid, edge-value, and exact eval cases."],
              ["Add a setting", "config model, .env.example, docs/configuration.md, this handbook", "Configuration documentation test (names and defaults)."],
            ]}
          />
        ),
      },
      {
        id: "invariants",
        title: "Invariants worth protecting",
        body: (
          <ul>
            <li>Namespace and Blob locations always come from a verified server-signed token.</li>
            <li>Chat only accepts a refreshed ready token.</li>
            <li>Long ingestion remains resumable and duplicate-safe.</li>
            <li>Document text is always framed as untrusted data when passed to a model.</li>
            <li>Spreadsheet model output is data, never executable code.</li>
            <li>The final SSE event is authoritative over partial streamed state.</li>
            <li>Tracing failures cannot fail a user request.</li>
            <li>Every configurable setting appears in templates and documentation.</li>
          </ul>
        ),
      },
      {
        id: "definition-of-done",
        title: "Definition of done for a change",
        body: (
          <Steps>
            <Step title="Contract"><p>Types, API docs, and UI behavior agree.</p></Step>
            <Step title="Safety"><p>Inputs are validated at the trust boundary and secrets remain server-only.</p></Step>
            <Step title="Tests"><p>Targeted regression tests assert the requested behavior, not only that the suite stays green.</p></Step>
            <Step title="Quality"><p>Relevant offline checks pass; retrieval or answer changes run the matching live eval when quota permits.</p></Step>
            <Step title="Operations"><p>Configuration, deployment, observability, and cleanup implications are documented.</p></Step>
          </Steps>
        ),
      },
    ],
  },
];

export function getChapter(slug: string): (typeof chapters)[number] & DocChapterData | undefined {
  const meta = chapters.find((chapter) => chapter.slug === slug);
  const chapterContent = content.find((chapter) => chapter.slug === slug);
  return meta && chapterContent ? { ...meta, ...chapterContent } : undefined;
}

export function ChapterSections({ sections }: { sections: DocSectionData[] }) {
  return sections.map((section) => (
    <Section id={section.id} key={section.id} lead={section.lead} title={section.title}>
      {section.body}
    </Section>
  ));
}
