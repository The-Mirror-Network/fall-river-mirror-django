export type SearchHit = {
  slug: string;
  title: string;
  summary: string;
  category: string;
  published_at: string;
  meeting_date: string;
  image_url?: string;
  kind?: string;
  page_number?: number | null;
  row_id?: number | null;
};

export type SearchResponse = {
  items: SearchHit[];
  found: number;
  page: number;
  page_size: number;
  total_pages: number;
  error?: string;
};

export const SEARCH_PAGE_SIZE = 15;

export function searchHref(
  q: string,
  page: number,
  categorySlugs: string[] = [],
  documents = false
): string {
  const params = new URLSearchParams({ q: q.trim() });
  if (page > 1) params.set("page", String(page));
  if (categorySlugs.length) params.set("categories", categorySlugs.join(","));
  if (documents) params.set("docs", "1");
  return `/search/?${params.toString()}`;
}

export async function searchArticles(
  q: string,
  limit = 20,
  page = 1,
  categorySlugs: string[] = [],
  documents = false
): Promise<SearchResponse> {
  const query = q.trim();
  if (!query) {
    return { items: [], found: 0, page: 1, page_size: limit, total_pages: 0 };
  }
  const params = new URLSearchParams({
    q: query,
    page: String(Math.max(1, page)),
    page_size: String(limit),
  });
  if (categorySlugs.length) {
    params.set("categories", categorySlugs.join(","));
  }
  if (documents) {
    params.set("docs", "1");
  }
  const res = await fetch(`/api/search?${params.toString()}`);
  const body = (await res.json()) as SearchResponse;
  if (!res.ok) {
    return {
      items: body.items ?? [],
      found: body.found ?? 0,
      page: body.page ?? 1,
      page_size: body.page_size ?? limit,
      total_pages: body.total_pages ?? 0,
      error: body.error || `Search failed (${res.status})`,
    };
  }
  return body;
}
