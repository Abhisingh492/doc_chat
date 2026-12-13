import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import "./docs.css";

export const metadata: Metadata = {
  title: {
    default: "Documentation · DocChat",
    template: "%s · DocChat Docs",
  },
  description: "End-to-end technical and learning documentation for the DocChat document AI project.",
};

export default function DocsLayout({ children }: { children: ReactNode }) {
  return (
    <div className="docs-site">
      <a className="docs-skip-link" href="#docs-main">
        Skip to documentation
      </a>
      <header className="docs-header">
        <div className="docs-header-inner">
          <Link className="docs-brand" href="/docs" aria-label="DocChat documentation home">
            <span className="docs-brand-mark" aria-hidden="true">D</span>
            <span>
              <strong>DocChat</strong>
              <small>Engineering handbook</small>
            </span>
          </Link>
          <nav className="docs-header-nav" aria-label="Site navigation">
            <Link href="/">Open app</Link>
            <Link className="docs-header-active" href="/docs">Docs</Link>
          </nav>
        </div>
      </header>
      {children}
    </div>
  );
}
