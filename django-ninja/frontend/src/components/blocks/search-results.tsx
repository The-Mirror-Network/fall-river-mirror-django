import { useEffect, useState } from "react";

import { ArticleCard } from "@/components/blocks/article-card";
import { EmptyState } from "@/components/blocks/empty-state";
import { SearchBox } from "@/components/blocks/search-box";
import { ArchivePagination } from "@/components/pagination-basic-3";
import { deskLabel, formatMeetingDate } from "@/lib/format";
import {
  SEARCH_PAGE_SIZE,
  searchArticles,
  searchHref,
  type SearchHit,
} from "@/lib/search";

function toCard(hit: SearchHit) {
  return {
    section: deskLabel(hit.category),
    title: hit.title,
    summary: hit.summary,
    slug: hit.slug,
    meetingDate: formatMeetingDate(hit.meeting_date || ""),
    readMinutes: 0,
    highlightSummary: true,
  };
}

export function SearchResults() {
  const [q, setQ] = useState("");
  const [categorySlugs, setCategorySlugs] = useState<string[]>([]);
  const [page, setPage] = useState(1);
  const [ready, setReady] = useState(false);
  const [items, setItems] = useState<SearchHit[]>([]);
  const [found, setFound] = useState(0);
  const [totalPages, setTotalPages] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const query = params.get("q") || "";
    const pageNum = Math.max(1, Number(params.get("page") || "1") || 1);
    const categorySlugs = (params.get("categories") || "")
      .split(",")
      .map((slug) => slug.trim())
      .filter(Boolean);
    setQ(query);
    setCategorySlugs(categorySlugs);
    setPage(pageNum);
    setReady(true);
    if (!query.trim()) {
      setItems([]);
      setFound(0);
      setTotalPages(0);
      return;
    }
    let cancelled = false;
    setLoading(true);
    searchArticles(query, SEARCH_PAGE_SIZE, pageNum, categorySlugs).then((result) => {
      if (cancelled) return;
      setItems(result.items);
      setFound(result.found);
      setTotalPages(result.total_pages);
      setPage(result.page || pageNum);
      setError(result.error || null);
      setLoading(false);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <section>
      <div className="mb-6 max-w-xl">
        {ready ? (
          <SearchBox id="search-page-q" initialQuery={q} typeahead={false} />
        ) : null}
      </div>
      {q.trim() ? (
        <p className="mb-6 font-sans text-base text-muted-foreground">
          {loading
            ? `Searching for “${q}”…`
            : `${found} result${found === 1 ? "" : "s"} for “${q}”`}
        </p>
      ) : (
        <p className="mb-6 font-sans text-base text-muted-foreground">
          Type a query to search articles.
        </p>
      )}
      {error ? <EmptyState error={error} /> : null}
      {!loading && q.trim() && items.length === 0 && !error ? (
        <p className="font-sans text-base text-muted-foreground">
          No articles matched that search.
        </p>
      ) : null}
      {items.length > 0 ? (
        <>
          <div className="grid gap-6 md:grid-cols-2 xl:grid-cols-3 xl:gap-8">
            {items.map((hit) => (
              <ArticleCard key={hit.slug} {...toCard(hit)} />
            ))}
          </div>
          <ArchivePagination
            page={page}
            totalPages={totalPages}
            hrefForPage={(n) => searchHref(q, n, categorySlugs)}
          />
        </>
      ) : null}
    </section>
  );
}
