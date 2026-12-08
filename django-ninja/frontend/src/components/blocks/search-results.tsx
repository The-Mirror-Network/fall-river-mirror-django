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

function isDocument(hit: SearchHit) {
  return hit.kind === "agenda" || hit.kind === "minutes";
}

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
  const [documents, setDocuments] = useState(false);
  const [preview, setPreview] = useState<SearchHit | null>(null);
  const [highlights, setHighlights] = useState<number | null>(null);
  const [highlightIndex, setHighlightIndex] = useState<number | null>(null);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const query = params.get("q") || "";
    const pageNum = Math.max(1, Number(params.get("page") || "1") || 1);
    const categorySlugs = (params.get("categories") || "")
      .split(",")
      .map((slug) => slug.trim())
      .filter(Boolean);
    const includeDocuments = params.get("docs") === "1";
    setQ(query);
    setCategorySlugs(categorySlugs);
    setPage(pageNum);
    setDocuments(includeDocuments);
    setReady(true);
    if (!query.trim()) {
      setItems([]);
      setFound(0);
      setTotalPages(0);
      return;
    }
    let cancelled = false;
    setLoading(true);
    searchArticles(query, SEARCH_PAGE_SIZE, pageNum, categorySlugs, includeDocuments).then((result) => {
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

  useEffect(() => {
    setHighlights(null);
    setHighlightIndex(null);
    const onMessage = (event: MessageEvent) => {
      if (event.origin !== window.location.origin) return;
      const data = event.data as { type?: string; count?: number; index?: number };
      if (data?.type !== "civic-highlights" || typeof data.count !== "number") return;
      setHighlights(data.count);
      if (typeof data.index === "number") setHighlightIndex(data.index);
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [preview]);

  return (
    <section>
      <div className="mb-6 max-w-xl">
        {ready ? (
          <SearchBox
            id="search-page-q"
            initialQuery={q}
            typeahead={false}
            documents={documents}
          />
        ) : null}
        <label className="mt-3 flex items-start gap-2 font-sans text-sm">
          <input
            type="checkbox"
            className="mt-0.5 size-4 accent-foreground"
            checked={documents}
            onChange={() => {
              window.location.href = searchHref(q, 1, categorySlugs, !documents);
            }}
          />
          Agendas and minutes
        </label>
      </div>
      {q.trim() ? (
        <p className="mb-6 font-sans text-base text-muted-foreground">
          {loading
            ? `Searching for “${q}”…`
            : `${found} article${found === 1 ? "" : "s"} for “${q}”`}
        </p>
      ) : (
        <p className="mb-6 font-sans text-base text-muted-foreground">
          Type a query to search articles. Check agendas and minutes to include those files.
        </p>
      )}
      {error ? <EmptyState error={error} /> : null}
      {!loading && q.trim() && items.length === 0 && !error ? (
        <p className="font-sans text-base text-muted-foreground">
          Nothing matched that search.
        </p>
      ) : null}
      {items.some(isDocument) ? (
        <div className="mb-8">
          <h2 className="mb-3 font-sans text-xs font-semibold uppercase tracking-[0.14em] text-muted-foreground">
            Agendas and minutes
          </h2>
          <div className="divide-y divide-chrome border-y border-chrome">
            {items.filter(isDocument).map((hit) => (
              <article key={`${hit.kind}-${hit.meeting_date}-${hit.page_number}-${hit.summary.slice(0, 24)}`} className="py-4">
                <p className="font-sans text-xs font-semibold uppercase tracking-[0.14em] text-muted-foreground">
                  {hit.kind === "minutes" ? "Minutes" : "Agenda"}
                  {hit.category ? ` · ${hit.category}` : ""}
                  {hit.page_number ? ` · p.${hit.page_number}` : ""}
                </p>
                <h3 className="mt-1 font-serif text-xl">
                  {formatMeetingDate(hit.meeting_date || "") || hit.title}
                </h3>
                <p className="mt-2 font-sans text-base text-muted-foreground">{hit.summary}</p>
                {hit.row_id ? (
                  <button
                    type="button"
                    className="mt-2 font-sans text-sm font-semibold underline"
                    onClick={() => setPreview(hit)}
                  >
                    Open this {hit.kind === "minutes" ? "minutes" : "agenda"}
                  </button>
                ) : null}
              </article>
            ))}
          </div>
        </div>
      ) : null}
      {items.some((hit) => !isDocument(hit)) ? (
        <>
          <div className="grid gap-6 md:grid-cols-2 xl:grid-cols-3 xl:gap-8">
            {items.filter((hit) => !isDocument(hit)).map((hit) => (
              <ArticleCard key={hit.slug} {...toCard(hit)} />
            ))}
          </div>
          <ArchivePagination
            page={page}
            totalPages={totalPages}
            hrefForPage={(n) => searchHref(q, n, categorySlugs, documents)}
          />
        </>
      ) : null}
      {preview?.row_id ? (
        <div className="fixed inset-0 z-[80] flex flex-col bg-neutral-950 p-3 sm:p-6" role="dialog" aria-modal="true" aria-label="Original document">
          <div className="mb-3 flex items-center justify-between gap-3 text-white">
            <p className="font-sans text-sm">
              {preview.kind === "minutes" ? "Minutes" : "Agenda"}
              {preview.meeting_date ? ` · ${formatMeetingDate(preview.meeting_date)}` : ""}
              {highlights === null
                ? q.trim()
                  ? ` · counting “${q.trim()}”`
                  : ""
                : highlightIndex
                  ? ` · ${highlightIndex} of ${highlights}`
                  : ` · ${highlights} highlight${highlights === 1 ? "" : "s"}`}
            </p>
            <button
              type="button"
              className="font-sans text-sm font-semibold underline"
              onClick={() => setPreview(null)}
            >
              Close
            </button>
          </div>
          <iframe
            title="Original agenda or minutes"
            className="min-h-0 w-full flex-1 bg-neutral-800"
            src={`/documents/preview/?kind=${preview.kind}&id=${preview.row_id}&page=${preview.page_number || 1}&q=${encodeURIComponent(q)}`}
          />
        </div>
      ) : null}
    </section>
  );
}
