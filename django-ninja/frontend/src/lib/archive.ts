/** Shared archive listing constants (safe to import from getStaticPaths). */

import { deskLabel, formatMeetingDate } from "@/lib/format";

export const ARCHIVE_PAGE_SIZE = 15;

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
  }));
}
