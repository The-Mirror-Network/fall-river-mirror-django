import { useEffect, useId, useRef, useState } from "react";
import { XIcon } from "lucide-react";

import { fetchArticle, type ArticleDetail } from "@/lib/articles";
import { deskLabel, formatMeetingDateLong } from "@/lib/format";
import { cn } from "@/lib/utils";

type ArticleReaderProps = {
  slug: string | null;
  onClose: () => void;
};

export function ArticleReader({ slug, onClose }: ArticleReaderProps) {
  const titleId = useId();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [article, setArticle] = useState<ArticleDetail | null>(null);
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (slug) {
      if (!dialog.open) dialog.showModal();
    } else if (dialog.open) {
      dialog.close();
    }
  }, [slug]);

  useEffect(() => {
    if (!slug) {
      setArticle(null);
      setError("");
      setPending(false);
      return;
    }
    let cancelled = false;
    setPending(true);
    setError("");
    setArticle(null);
    fetchArticle(slug)
      .then((detail) => {
        if (!cancelled) setArticle(detail);
      })
      .catch(() => {
        if (!cancelled) setError("Could not load that article.");
      })
      .finally(() => {
        if (!cancelled) setPending(false);
      });
    return () => {
      cancelled = true;
    };
  }, [slug]);

  const heading = article?.title || "Article";

  return (
    <dialog
      ref={dialogRef}
      closedBy="closerequest"
      aria-labelledby={titleId}
      onClose={onClose}
      className={cn(
        "article-reader m-auto max-h-[min(90dvh,52rem)] w-[min(44rem,calc(100vw-1.5rem))] max-w-none border-2 border-chrome bg-background p-0 text-foreground",
        "backdrop:bg-black/40"
      )}
    >
      <header className="flex shrink-0 items-start justify-between gap-3 border-b border-chrome px-4 py-3">
        <div className="min-w-0">
          <p className="font-sans text-xs font-semibold uppercase tracking-[0.14em] text-muted-foreground">
            {article
              ? article.kind === "comic"
                ? "Entertainment"
                : deskLabel(article.category || article.committee || article.section)
              : "Article"}
          </p>
          <h2 id={titleId} className="nyt-headline-sm mt-1 text-lg leading-snug">
            {pending ? "Loading…" : heading}
          </h2>
        </div>
        <form method="dialog">
          <button
            type="submit"
            aria-label="Close article"
            className="hard-shadow flex size-8 shrink-0 items-center justify-center rounded-none"
          >
            <XIcon className="size-4" strokeWidth={2.5} aria-hidden />
          </button>
        </form>
      </header>

      <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 py-4">
        {pending ? (
          <p className="nyt-dek text-base text-muted-foreground">Loading article…</p>
        ) : null}
        {error ? <p className="nyt-dek text-base text-destructive">{error}</p> : null}
        {article ? (
          <>
            <p className="font-sans text-sm uppercase tracking-[0.12em] text-muted-foreground">
              {article.meeting_date ? formatMeetingDateLong(article.meeting_date) : ""}
              {article.read_minutes
                ? `${article.meeting_date ? " · " : ""}${article.read_minutes} min read`
                : ""}
              {article.journalist ? ` · By ${article.journalist}` : ""}
            </p>
            {article.summary ? (
              <div
                className="nyt-dek mt-4 text-lg"
                dangerouslySetInnerHTML={{ __html: article.summary }}
              />
            ) : null}
            {article.content ? (
              <div
                className="article-body prose prose-neutral mt-6 text-lg leading-8 text-foreground"
                dangerouslySetInnerHTML={{ __html: article.content }}
              />
            ) : (
              <p className="nyt-dek mt-6 text-muted-foreground">
                Full article text is not available.
              </p>
            )}
          </>
        ) : null}
      </div>
    </dialog>
  );
}
