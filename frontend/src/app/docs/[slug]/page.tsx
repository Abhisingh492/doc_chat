import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { ChapterSections, getChapter } from "../_content";
import { DocsFrame, PageHeader, PrevNext } from "../_components";
import { chapters } from "../_navigation";

export function generateStaticParams() {
  return chapters.map(({ slug }) => ({ slug }));
}

export async function generateMetadata({
  params,
}: {
  params: Promise<{ slug: string }>;
}): Promise<Metadata> {
  const { slug } = await params;
  const chapter = getChapter(slug);
  if (!chapter) return {};
  return {
    title: chapter.navTitle,
    description: chapter.description,
  };
}

export default async function ChapterPage({
  params,
}: {
  params: Promise<{ slug: string }>;
}) {
  const { slug } = await params;
  const chapter = getChapter(slug);
  if (!chapter) notFound();

  return (
    <DocsFrame
      activeSlug={chapter.slug}
      toc={chapter.sections.map(({ id, title }) => ({ id, title }))}
    >
      <article>
        <PageHeader
          description={chapter.description}
          eyebrow={`Chapter ${String(chapters.findIndex((item) => item.slug === chapter.slug) + 1).padStart(2, "0")}`}
          meta={`${chapter.minutes} minute read · ${chapter.sections.length} sections`}
          title={chapter.title}
        />
        <ChapterSections sections={chapter.sections} />
        <PrevNext slug={chapter.slug} />
      </article>
    </DocsFrame>
  );
}
