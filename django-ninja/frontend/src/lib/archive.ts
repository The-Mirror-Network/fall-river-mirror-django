/** Shared archive listing constants (safe to import from getStaticPaths). */

import { deskLabel, formatMeetingDate } from "@/lib/format";

export const ARCHIVE_PAGE_SIZE = 15;
export const LATEST_PAGE_SIZE = 15;
export const HOME_LATEST_EXCLUDE_DESKS =
  "city_council,school,historical,public_safety,sports";

export type ArchiveArticle = {
  slug: string;
  title: string;
  summary: string;
  meeting_date: string;
  image_url: string;
  section: string;
  category: string;
  committee: string;
  read_minutes: number;
  kind?: string;
};

export type ArticlePage = {
  items: ArchiveArticle[];
  page: number;
  page_size: number;
  total: number;
  total_pages: number;
};

export type CategoryLink = {
  name: string;
  slug: string;
  article_count: number;
};

export function archiveHref(page: number): string {
  return page <= 1 ? "/articles/" : `/articles/page/${page}/`;
}

export function entertainmentHref(page: number): string {
  return page <= 1 ? "/entertainment/" : `/entertainment/page/${page}/`;
}

export function comicsHref(page: number): string {
  return entertainmentHref(page);
}

export function committeeHref(slug: string, page: number): string {
  return page <= 1
    ? `/committees/${slug}/`
    : `/committees/${slug}/page/${page}/`;
}

/** Match Django ``slugify`` so archive URLs stay in sync with the API. */
export function categorySlug(name: string): string {
  return (name || "")
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[^\w\s-]/g, "")
    .toLowerCase()
    .trim()
    .replace(/[-\s]+/g, "-")
    .replace(/^-+|-+$/g, "");
}

export function categoryArchiveHref(name: string): string {
  const slug = categorySlug(name);
  return slug ? committeeHref(slug, 1) : "";
}

export function toArchiveCards(articles: ArchiveArticle[]) {
  return articles.map((article) => ({
    section: deskLabel(article.category || article.committee || article.section),
    title: article.title,
    summary: article.summary,
    slug: article.slug,
    meetingDate: formatMeetingDate(article.meeting_date),
    imageUrl: article.image_url || undefined,
    readMinutes: article.read_minutes,
    kind: article.kind,
  }));
}

export async function fetchArticlePage(options: {
  page?: number;
  pageSize?: number;
  excludeDesks?: string;
  desks?: string;
  category?: string;
  kind?: string;
}): Promise<ArticlePage> {
  const params = new URLSearchParams({
    page: String(Math.max(1, options.page ?? 1)),
    page_size: String(options.pageSize ?? ARCHIVE_PAGE_SIZE),
  });
  if (options.excludeDesks) params.set("exclude_desks", options.excludeDesks);
  if (options.desks) params.set("desks", options.desks);
  if (options.category) params.set("category", options.category);
  if (options.kind) params.set("kind", options.kind);
  const res = await fetch(`/api/articles/pages?${params.toString()}`);
  if (!res.ok) {
    throw new Error(`Articles failed (${res.status})`);
  }
  return (await res.json()) as ArticlePage;
}
