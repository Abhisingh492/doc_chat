import Link from "next/link";

import { Arrow, Card, CardGrid, DocsFrame, Flow, FlowNode } from "./_components";
import { chapters } from "./_navigation";

export default function DocsHome() {
  const totalMinutes = chapters.reduce((sum, chapter) => sum + chapter.minutes, 0);

  return (
    <DocsFrame>
      <section className="docs-home-hero">
        <div className="docs-eyebrow">End-to-end project guide</div>
        <h1>Learn DocChat from upload to cited answer.</h1>
        <p>
          This handbook explains the product, architecture, code, APIs, security model, tests, evaluations,
          configuration, and deployment. Follow it in order as a course, or use each chapter as a reference.
        </p>
        <div className="docs-home-actions">
          <Link href="/docs/start-here">Start learning →</Link>
          <Link href="/docs/local-setup">Run it locally</Link>
          <Link href="/docs/api-reference">Open API reference</Link>
        </div>
      </section>

      <Flow label="The complete system in one line">
        <FlowNode title="Upload" detail="private Blob" />
        <Arrow />
        <FlowNode title="Ingest" detail="parse · OCR · chunk" tone="accent" />
        <Arrow />
        <FlowNode title="Retrieve" detail="dense + BM25" tone="data" />
        <Arrow />
        <FlowNode title="Reason" detail="grade · retry" tone="accent" />
        <Arrow />
        <FlowNode title="Answer" detail="stream · cite" tone="external" />
      </Flow>

      <h2 className="docs-home-title">Choose a learning track</h2>
      <CardGrid>
        <Card eyebrow="New to the project" title="Product and architecture">
          <p>Read Start here, System architecture, Local setup, Document ingestion, Hybrid retrieval, and Agent workflow in order.</p>
        </Card>
        <Card eyebrow="Building features" title="Code and contracts">
          <p>Use Frontend and streaming, API reference, Configuration, and the Codebase tour before changing behavior.</p>
        </Card>
        <Card eyebrow="AI engineering" title="Quality and safety">
          <p>Study the Agent, Spreadsheet engine, Security model, Observability, and Tests and evaluation chapters.</p>
        </Card>
        <Card eyebrow="Shipping the system" title="Operations">
          <p>Follow Configuration and Deploy and operate, then use the production verification checklist after each release.</p>
        </Card>
      </CardGrid>

      <h2 className="docs-home-title">Complete handbook</h2>
      <p className="docs-section-lead">
        {chapters.length} chapters · about {Math.round(totalMinutes / 60)} hours cover-to-cover · each page links to the next.
      </p>
      <div className="docs-chapter-list">
        {chapters.map((chapter, index) => (
          <Link className="docs-chapter-link" href={`/docs/${chapter.slug}`} key={chapter.slug}>
            <span className="docs-chapter-index">{String(index + 1).padStart(2, "0")}</span>
            <span>
              <strong>{chapter.navTitle}</strong>
              <p>{chapter.description}</p>
            </span>
            <span className="docs-chapter-time">{chapter.minutes} min</span>
          </Link>
        ))}
      </div>
    </DocsFrame>
  );
}
