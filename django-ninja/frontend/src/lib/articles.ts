import type { ComicPanel } from "@/components/blocks/comic-strip";

export type ArticleDetail = {
  slug: string;
  title: string;
  summary: string;
  published_at: string;
  meeting_date: string;
  image_url: string;
  section: string;
  content: string;
  journalist: string;
  category: string;
  committee: string;
  read_minutes: number;
  kind?: string;
  youtube_id: string;
  comic_panels?: ComicPanel[] | null;
};

export type ArticleListItem = {
  slug: string;
  title: string;
  meeting_date: string;
  category: string;
  committee: string;
};

export function articleSlugFromPath(pathname: string): string | null {
  const match = pathname.match(/^\/articles\/([^/]+)\/?$/);
  if (!match) return null;
  const slug = decodeURIComponent(match[1] || "").trim();
  if (!slug || slug === "page") return null;
  return slug;
}

export async function fetchArticle(slug: string): Promise<ArticleDetail> {
  const res = await fetch(`/api/articles/${encodeURIComponent(slug)}`);
  if (!res.ok) {
    throw new Error(`Article failed (${res.status})`);
  }
  return (await res.json()) as ArticleDetail;
}

export async function fetchRelatedArticles(
  category: string,
  excludeSlug: string
): Promise<ArticleListItem[]> {
  const params = new URLSearchParams({
    category,
    exclude_slug: excludeSlug,
    limit: "4",
  });
  const res = await fetch(`/api/articles?${params.toString()}`);
  if (!res.ok) return [];
  return (await res.json()) as ArticleListItem[];
}
