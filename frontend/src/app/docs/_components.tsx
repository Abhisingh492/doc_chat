import Link from "next/link";
import type { ReactNode } from "react";

import { chapters } from "./_navigation";

export function DocsFrame({
  activeSlug,
  children,
  toc,
}: {
  activeSlug?: string;
  children: ReactNode;
  toc?: { id: string; title: string }[];
}) {
  return (
    <div className="docs-frame">
      <aside className="docs-sidebar" aria-label="Documentation navigation">
        <div className="docs-sidebar-inner">
          <div className="docs-sidebar-heading">Learn DocChat</div>
          <nav>
            <Link className="docs-nav-link" data-active={!activeSlug} href="/docs">
              <span className="docs-nav-number">00</span>
              <span>Documentation home</span>
            </Link>
            {chapters.map((chapter, index) => (
              <Link
                className="docs-nav-link"
                data-active={activeSlug === chapter.slug}
                href={`/docs/${chapter.slug}`}
                key={chapter.slug}
              >
                <span className="docs-nav-number">{String(index + 1).padStart(2, "0")}</span>
                <span>{chapter.navTitle}</span>
              </Link>
            ))}
          </nav>
        </div>
      </aside>

      <main className="docs-main" id="docs-main">
        {children}
      </main>

      {toc && toc.length > 0 ? (
        <aside className="docs-toc" aria-label="On this page">
          <div className="docs-toc-inner">
            <div className="docs-toc-label">On this page</div>
            <ol>
              {toc.map((item) => (
                <li key={item.id}>
                  <a href={`#${item.id}`}>{item.title}</a>
                </li>
              ))}
            </ol>
            <a className="docs-toc-top" href="#docs-main">
              Back to top ↑
            </a>
          </div>
        </aside>
      ) : null}
    </div>
  );
}

export function PageHeader({
  eyebrow,
  title,
  description,
  meta,
}: {
  eyebrow: string;
  title: string;
  description: string;
  meta?: string;
}) {
  return (
    <header className="docs-page-header">
      <div className="docs-eyebrow">{eyebrow}</div>
      <h1>{title}</h1>
      <p>{description}</p>
      {meta ? <div className="docs-page-meta">{meta}</div> : null}
    </header>
  );
}

export function Section({
  id,
  title,
  lead,
  children,
}: {
  id: string;
  title: string;
  lead?: string;
  children: ReactNode;
}) {
  return (
    <section className="docs-section" id={id}>
      <h2>
        <a className="docs-heading-anchor" href={`#${id}`} aria-label={`Link to ${title}`}>
          #
        </a>
        {title}
      </h2>
      {lead ? <p className="docs-section-lead">{lead}</p> : null}
      {children}
    </section>
  );
}

export function Callout({
  title,
  tone = "note",
  children,
}: {
  title: string;
  tone?: "note" | "tip" | "warning" | "security";
  children: ReactNode;
}) {
  return (
    <aside className="docs-callout" data-tone={tone}>
      <strong>{title}</strong>
      <div>{children}</div>
    </aside>
  );
}

export function CodeBlock({ children, label }: { children: string; label?: string }) {
  return (
    <div className="docs-code-wrap">
      {label ? <div className="docs-code-label">{label}</div> : null}
      <pre>
        <code>{children.trim()}</code>
      </pre>
    </div>
  );
}

export function CardGrid({ children }: { children: ReactNode }) {
  return <div className="docs-card-grid">{children}</div>;
}

export function Card({
  title,
  eyebrow,
  children,
}: {
  title: string;
  eyebrow?: string;
  children: ReactNode;
}) {
  return (
    <article className="docs-card">
      {eyebrow ? <div className="docs-card-eyebrow">{eyebrow}</div> : null}
      <h3>{title}</h3>
      <div>{children}</div>
    </article>
  );
}

export function Steps({ children }: { children: ReactNode }) {
  return <ol className="docs-steps">{children}</ol>;
}

export function Step({ title, children }: { title: string; children: ReactNode }) {
  return (
    <li>
      <div className="docs-step-marker" aria-hidden="true" />
      <div>
        <h3>{title}</h3>
        {children}
      </div>
    </li>
  );
}

export function Flow({ children, label }: { children: ReactNode; label?: string }) {
  return (
    <figure className="docs-flow">
      {label ? <figcaption>{label}</figcaption> : null}
      <div className="docs-flow-row">{children}</div>
    </figure>
  );
}

export function FlowNode({
  title,
  detail,
  tone = "default",
}: {
  title: string;
  detail?: string;
  tone?: "default" | "accent" | "data" | "external";
}) {
  return (
    <div className="docs-flow-node" data-tone={tone}>
      <strong>{title}</strong>
      {detail ? <span>{detail}</span> : null}
    </div>
  );
}

export function Arrow({ label }: { label?: string }) {
  return (
    <div className="docs-flow-arrow" aria-hidden="true">
      {label ? <span>{label}</span> : null}→
    </div>
  );
}

export function DataTable({
  headers,
  rows,
}: {
  headers: string[];
  rows: (ReactNode | string)[][];
}) {
  return (
    <div className="docs-table-wrap">
      <table>
        <thead>
          <tr>
            {headers.map((header) => (
              <th key={header} scope="col">
                {header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, rowIndex) => (
            <tr key={rowIndex}>
              {row.map((cell, cellIndex) => (
                <td key={cellIndex}>{cell}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function FileTree({ children }: { children: string }) {
  return (
    <pre className="docs-file-tree" aria-label="Project file tree">
      <code>{children.trim()}</code>
    </pre>
  );
}

export function Endpoint({
  method,
  path,
  description,
  auth = false,
  stream = false,
}: {
  method: "GET" | "POST" | "DELETE";
  path: string;
  description: string;
  auth?: boolean;
  stream?: boolean;
}) {
  return (
    <article className="docs-endpoint">
      <div className="docs-endpoint-line">
        <span className="docs-method" data-method={method}>
          {method}
        </span>
        <code>{path}</code>
        {auth ? <span className="docs-chip">Bearer token</span> : null}
        {stream ? <span className="docs-chip">SSE</span> : null}
      </div>
      <p>{description}</p>
    </article>
  );
}

export function PrevNext({ slug }: { slug: string }) {
  const index = chapters.findIndex((chapter) => chapter.slug === slug);
  const previous = index > 0 ? chapters[index - 1] : null;
  const next = index >= 0 && index < chapters.length - 1 ? chapters[index + 1] : null;
  return (
    <nav className="docs-prev-next" aria-label="Chapter navigation">
      {previous ? (
        <Link href={`/docs/${previous.slug}`} rel="prev">
          <span>← Previous</span>
          <strong>{previous.navTitle}</strong>
        </Link>
      ) : (
        <Link href="/docs" rel="prev">
          <span>← Previous</span>
          <strong>Documentation home</strong>
        </Link>
      )}
      {next ? (
        <Link className="docs-next" href={`/docs/${next.slug}`} rel="next">
          <span>Next →</span>
          <strong>{next.navTitle}</strong>
        </Link>
      ) : (
        <Link className="docs-next" href="/">
          <span>Open the app →</span>
          <strong>Try DocChat</strong>
        </Link>
      )}
    </nav>
  );
}

export function InlineCode({ children }: { children: ReactNode }) {
  return <code className="docs-inline-code">{children}</code>;
}
