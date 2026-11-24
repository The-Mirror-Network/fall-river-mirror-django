import { useCallback, useEffect, useRef, useState } from "react";
import { Loader2Icon } from "lucide-react";

import { Separator } from "@/components/ui/separator";
import { SectionBadge } from "@/components/blocks/section-badge";
import { categoryArchiveHref, fetchArticlePage, type ArchiveArticle } from "@/lib/archive";
import { deskLabel, formatMeetingDate } from "@/lib/format";

export type LatestTitleDateItem = {
  slug: string;
  title: string;
  meetingDate: string;
  section: string;
};

type LatestInfiniteProps = {
  initialArticles: LatestTitleDateItem[];
  initialPage: number;
  totalPages: number;
  pageSize: number;
  excludeDesks: string;
  title?: string;
  titleHref?: string;
};

const SPINNER_MIN_MS = 650;

function mergeArticles(
  primary: LatestTitleDateItem[],
  secondary: LatestTitleDateItem[]
): LatestTitleDateItem[] {
  const seen = new Set<string>();
  const merged: LatestTitleDateItem[] = [];
  for (const item of [...primary, ...secondary]) {
    if (seen.has(item.slug)) continue;
    seen.add(item.slug);
    merged.push(item);
  }
  return merged;
}

function LatestSpinner({ label }: { label: string }) {
  return (
    <div
      className="my-2 flex items-center justify-center gap-3 rounded-none border border-dashed border-chrome bg-muted/40 px-4 py-4"
      role="status"
      aria-live="polite"
      aria-label={label}
    >
      <Loader2Icon className="size-5 animate-spin text-brand" aria-hidden />
      <span className="font-sans text-sm font-medium text-foreground">{label}</span>
    </div>
  );
}

async function holdSpinnerUntil(startedAt: number, minMs = SPINNER_MIN_MS): Promise<void> {
  const elapsed = Date.now() - startedAt;
  if (elapsed < minMs) {
    await new Promise((resolve) => window.setTimeout(resolve, minMs - elapsed));
  }
}

function toLatestItem(article: ArchiveArticle): LatestTitleDateItem {
  return {
    slug: article.slug,
    title: article.title,
    meetingDate: formatMeetingDate(article.meeting_date),
    section: deskLabel(article.category || article.committee || article.section),
  };
}

export function LatestInfinite({
  initialArticles,
  initialPage,
  totalPages: initialTotalPages,
  pageSize,
  excludeDesks,
  title = "Latest",
  titleHref,
}: LatestInfiniteProps) {
  const [articles, setArticles] = useState(initialArticles);
  const [page, setPage] = useState(initialPage);
  const [totalPages, setTotalPages] = useState(initialTotalPages);
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");
  const sentinelRef = useRef<HTMLDivElement>(null);
  const loadingRef = useRef(false);
  const refreshingRef = useRef(false);
  const hasMore = page < totalPages;

  const refreshLatest = useCallback(async () => {
    if (refreshingRef.current) return;
    refreshingRef.current = true;
    const startedAt = Date.now();
    setRefreshing(true);
    setError("");
    try {
      const data = await fetchArticlePage({
        page: 1,
        pageSize,
        excludeDesks,
      });
      const fresh = data.items.map(toLatestItem);
      setArticles((prev) => mergeArticles(fresh, prev));
      setTotalPages(data.total_pages);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Refresh failed");
    } finally {
      await holdSpinnerUntil(startedAt);
      refreshingRef.current = false;
      setRefreshing(false);
    }
  }, [excludeDesks, pageSize]);

  const loadMore = useCallback(async () => {
    if (loadingRef.current || !hasMore) return;
    loadingRef.current = true;
    const startedAt = Date.now();
    setLoading(true);
    setError("");
    try {
      const nextPage = page + 1;
      const data = await fetchArticlePage({
        page: nextPage,
        pageSize,
        excludeDesks,
      });
      const added = data.items.map(toLatestItem);
      setArticles((prev) => mergeArticles(prev, added));
      setPage(data.page);
      setTotalPages(data.total_pages);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Load failed");
    } finally {
      await holdSpinnerUntil(startedAt);
      loadingRef.current = false;
      setLoading(false);
    }
  }, [excludeDesks, hasMore, page, pageSize]);

  useEffect(() => {
    const node = sentinelRef.current;
    if (!node || !hasMore) return;
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries[0]?.isIntersecting) {
          void loadMore();
        }
      },
      { rootMargin: "320px" }
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, [hasMore, loadMore]);

  useEffect(() => {
    const intervalId = window.setInterval(() => {
      void refreshLatest();
    }, 5 * 60 * 1000);
    const onVisible = () => {
      if (document.visibilityState === "visible") {
        void refreshLatest();
      }
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      window.clearInterval(intervalId);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [refreshLatest]);

  if (articles.length === 0) return null;

  return (
    <section className="mt-4">
      <div className="mb-6 flex items-end justify-between gap-4">
        <h2 className="font-heading text-2xl font-bold tracking-tight text-foreground sm:text-3xl">
          {titleHref ? (
            <a href={titleHref} className="transition-colors hover:text-muted-foreground">
              {title}
            </a>
          ) : (
            title
          )}
        </h2>
        <Separator className="flex-1 bg-border" />
      </div>

      {refreshing ? <LatestSpinner label="Checking for new stories…" /> : null}

      <ul className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3 xl:gap-6">
        {articles.map((article) => (
          <li key={article.slug} className="flex flex-col gap-1.5">
            {article.section ? (
              <SectionBadge href={categoryArchiveHref(article.section)}>
                {article.section}
              </SectionBadge>
            ) : null}
            <a
              href={`/articles/${article.slug}/`}
              className="nyt-headline-sm block font-heading transition-colors hover:text-muted-foreground"
            >
              {article.title}
            </a>
            {article.meetingDate ? (
              <p className="font-sans text-base uppercase tracking-wide text-muted-foreground">
                {article.meetingDate}
              </p>
            ) : null}
          </li>
        ))}
      </ul>

      {loading ? <LatestSpinner label="Loading more stories…" /> : null}

      <div ref={sentinelRef} className="h-px" aria-hidden />

      <div className="mt-6 flex flex-wrap items-center justify-center gap-3">
        {hasMore ? (
          <button
            type="button"
            className="font-sans text-sm font-semibold uppercase tracking-[0.14em] text-brand underline-offset-4 hover:underline disabled:opacity-50"
            onClick={() => void loadMore()}
            disabled={loading}
          >
            {loading ? "Loading…" : "Load more"}
          </button>
        ) : (
          <p className="font-sans text-sm text-muted-foreground">You&apos;re caught up.</p>
        )}
        <button
          type="button"
          className="inline-flex items-center gap-2 font-sans text-sm font-semibold uppercase tracking-[0.14em] text-muted-foreground underline-offset-4 hover:text-foreground hover:underline disabled:opacity-50"
          onClick={() => void refreshLatest()}
          disabled={refreshing}
          aria-label="Refresh latest stories"
        >
          {refreshing ? (
            <>
              <Loader2Icon className="size-3.5 animate-spin" aria-hidden />
              Refreshing…
            </>
          ) : (
            "Refresh"
          )}
        </button>
      </div>

      {error ? (
        <p className="mt-3 text-center font-sans text-sm text-destructive">{error}</p>
      ) : null}
    </section>
  );
}
