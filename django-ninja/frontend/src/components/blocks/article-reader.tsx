import { useEffect, useId, useRef, useState } from "react";
import { XIcon } from "lucide-react";

import { fetchArticle, type ArticleDetail } from "@/lib/articles";
import { deskLabel, formatMeetingDateLong } from "@/lib/format";
import { cn } from "@/lib/utils";

type ArticleReaderProps = {
  slug: string | null;
  query?: string;
  onClose: () => void;
};

function searchTerms(query: string): string[] {
  const seen = new Set<string>();
  const terms: string[] = [];
  for (const word of query.toLowerCase().split(/\s+/)) {
    const term = word.replace(/[^\p{L}\p{N}]+/gu, "");
    if (term.length < 3 || seen.has(term)) continue;
    seen.add(term);
    terms.push(term);
  }
  return terms;
}

function highlightHtml(html: string, terms: string[], start: number): { html: string; count: number } {
  if (!html || terms.length === 0 || typeof DOMParser === "undefined") {
    return { html, count: 0 };
  }
  const pattern = new RegExp(`(${terms.map((term) => term.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "gi");
  const doc = new DOMParser().parseFromString(`<div>${html}</div>`, "text/html");
  const root = doc.body.firstElementChild;
  if (!root) return { html, count: 0 };
  const walker = doc.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const nodes: Text[] = [];
  let current = walker.nextNode();
  while (current) {
    nodes.push(current as Text);
    current = walker.nextNode();
  }
  let count = 0;
  for (const textNode of nodes) {
    const text = textNode.textContent || "";
    if (!pattern.test(text)) continue;
    pattern.lastIndex = 0;
    const fragment = doc.createDocumentFragment();
    let last = 0;
    for (const match of text.matchAll(pattern)) {
      const index = match.index ?? 0;
      if (index > last) fragment.append(text.slice(last, index));
      const mark = doc.createElement("mark");
      mark.dataset.hit = String(start + count);
      mark.textContent = match[0];
      mark.style.background = "rgba(255, 221, 87, 0.4)";
      mark.style.color = "inherit";
      fragment.append(mark);
      count += 1;
      last = index + match[0].length;
    }
    if (last < text.length) fragment.append(text.slice(last));
    textNode.replaceWith(fragment);
  }
  return { html: root.innerHTML, count };
}

export function ArticleReader({ slug, query = "", onClose }: ArticleReaderProps) {
  const titleId = useId();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const bodyRef = useRef<HTMLDivElement>(null);
  const [article, setArticle] = useState<ArticleDetail | null>(null);
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const [marked, setMarked] = useState({ summary: "", content: "", count: 0 });
  const [active, setActive] = useState(0);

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

  useEffect(() => {
    if (!article) {
      setMarked({ summary: "", content: "", count: 0 });
      setActive(0);
      return;
    }
    const terms = searchTerms(query);
    const summary = highlightHtml(article.summary || "", terms, 0);
    const content = highlightHtml(article.content || "", terms, summary.count);
    const count = summary.count + content.count;
    setMarked({ summary: summary.html, content: content.html, count });
    setActive(count > 0 ? 1 : 0);
  }, [article, query]);

  useEffect(() => {
    const root = bodyRef.current;
    if (!root || active < 1) return;
    root.querySelectorAll<HTMLElement>("mark[data-hit]").forEach((mark) => {
      const on = mark.dataset.hit === String(active - 1);
      mark.style.background = on ? "rgba(255, 221, 87, 0.8)" : "rgba(255, 221, 87, 0.4)";
      mark.style.boxShadow = on ? "0 0 0 3px #7c2d12" : "";
      if (!on) return;
      const container = root.getBoundingClientRect();
      const box = mark.getBoundingClientRect();
      root.scrollTo({
        top: root.scrollTop + (box.top - container.top) - root.clientHeight / 2 + box.height / 2,
        behavior: "instant",
      });
    });
  }, [active, marked]);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    const onKey = (event: KeyboardEvent) => {
      if (marked.count < 1) return;
      if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
      event.preventDefault();
      setActive((current) => {
        if (event.key === "ArrowRight") return current >= marked.count ? 1 : current + 1;
        return current <= 1 ? marked.count : current - 1;
      });
    };
    dialog.addEventListener("keydown", onKey);
    return () => dialog.removeEventListener("keydown", onKey);
  }, [marked.count]);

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
      {marked.count > 0 ? (
        <div className="flex items-center justify-between gap-3 border-b border-chrome px-4 py-2 font-sans text-sm">
          <button
            type="button"
            className="font-semibold underline"
            onClick={() => setActive((current) => (current <= 1 ? marked.count : current - 1))}
          >
            Previous
          </button>
          <p>
            {active} of {marked.count}
          </p>
          <button
            type="button"
            className="font-semibold underline"
            onClick={() => setActive((current) => (current >= marked.count ? 1 : current + 1))}
          >
            Next
          </button>
        </div>
      ) : null}

      <div ref={bodyRef} className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 py-4">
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
                dangerouslySetInnerHTML={{ __html: marked.summary || article.summary }}
              />
            ) : null}
            {article.content ? (
              <div
                className="article-body prose prose-neutral mt-6 text-lg leading-8 text-foreground"
                dangerouslySetInnerHTML={{ __html: marked.content || article.content }}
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
