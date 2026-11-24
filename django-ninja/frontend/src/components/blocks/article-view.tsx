import { useEffect, useState } from "react";

import { ComicSlider } from "@/components/blocks/comic-slider";
import { EmptyState } from "@/components/blocks/empty-state";
import { MeetingPlayer } from "@/components/blocks/meeting-player";
import { RelatedCommittee } from "@/components/blocks/related-committee";
import { SectionBadge } from "@/components/blocks/section-badge";
import { buttonVariants } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import {
  articleSlugFromPath,
  fetchArticle,
  fetchRelatedArticles,
  type ArticleDetail,
  type ArticleListItem,
} from "@/lib/articles";
import { categoryArchiveHref } from "@/lib/archive";
import { deskLabel, formatMeetingDate, formatMeetingDateLong } from "@/lib/format";
import { cn } from "@/lib/utils";

type ArticleViewProps = {
  slug?: string;
  article?: ArticleDetail | null;
  error?: string | null;
};

export function ArticleView({
  slug: slugProp,
  article: initialArticle = null,
  error: initialError = null,
}: ArticleViewProps) {
  const [article, setArticle] = useState<ArticleDetail | null>(initialArticle);
  const [error, setError] = useState<string | null>(initialError);
  const [related, setRelated] = useState<ArticleListItem[]>([]);

  const slug = slugProp || (typeof window === "undefined" ? "" : articleSlugFromPath(window.location.pathname) || "");

  useEffect(() => {
    if (initialArticle || !slug) return;
    let cancelled = false;
    fetchArticle(slug)
      .then((detail) => {
        if (!cancelled) {
          setArticle(detail);
          setError(null);
          if (detail.title) document.title = `${detail.title} — Fall River Mirror`;
        }
      })
      .catch(() => {
        if (!cancelled) setError("Could not load that article.");
      });
    return () => {
      cancelled = true;
    };
  }, [initialArticle, slug]);

  useEffect(() => {
    const category = (article?.category || article?.committee || "").trim();
    if (!article || !category) {
      setRelated([]);
      return;
    }
    let cancelled = false;
    fetchRelatedArticles(category, article.slug).then((rows) => {
      if (!cancelled) setRelated(rows);
    });
    return () => {
      cancelled = true;
    };
  }, [article]);

  if (error && !article) return <EmptyState error={error} />;
  if (!article) {
    return <p className="nyt-dek text-lg text-muted-foreground">Loading…</p>;
  }

  const isComic = article.kind === "comic";
  const articleBody = article.content?.trim() ?? "";
  const summaryHtml = article.summary?.trim() ?? "";
  const relatedItems = related.map((item) => ({
    slug: item.slug,
    title: item.title,
    meetingDate: formatMeetingDate(item.meeting_date),
  }));

  return (
    <article>
      <header className="max-w-4xl">
        <SectionBadge
          href={
            isComic
              ? "/entertainment/"
              : categoryArchiveHref(article.category || article.committee || article.section)
          }
        >
          {isComic
            ? "Entertainment"
            : deskLabel(article.category || article.committee || article.section)}
        </SectionBadge>
        <h1 className="nyt-headline-page mt-3">{article.title}</h1>
        <p className="mt-4 font-sans text-sm uppercase tracking-[0.12em] text-muted-foreground">
          {article.meeting_date ? formatMeetingDateLong(article.meeting_date) : ""}
          {article.read_minutes && !isComic
            ? `${article.meeting_date ? " · " : ""}${article.read_minutes} min read`
            : ""}
          {article.journalist ? ` · By ${article.journalist}` : ""}
        </p>
      </header>

      {isComic ? (
        <div className="mt-8">
          <ComicSlider startSlug={article.slug} />
        </div>
      ) : article.image_url ? (
        <figure className="my-8 max-w-4xl">
          <img src={article.image_url} alt="" className="aspect-[16/10] w-full object-cover" />
        </figure>
      ) : null}

      <div className="lg:grid lg:grid-cols-12 lg:gap-10 xl:gap-12">
        <div className="min-w-0 lg:col-span-8 xl:col-span-9">
          {!isComic && summaryHtml ? (
            <section
              className="mt-8 max-w-3xl border-b border-border pb-8 lg:mt-0"
              aria-labelledby="article-summary-heading"
            >
              <h2 id="article-summary-heading" className="article-h2">
                Summary
              </h2>
              <div
                className="nyt-dek article-summary article-summary-full mt-4 text-xl"
                dangerouslySetInnerHTML={{ __html: summaryHtml }}
              />
            </section>
          ) : null}

          {!isComic ? (
            <section className="mt-8 max-w-3xl" aria-labelledby="article-body-heading">
              <h2 id="article-body-heading" className="article-h2">
                Article
              </h2>
              <div className="article-body prose prose-neutral mt-4 text-lg leading-8 text-foreground">
                {articleBody ? (
                  <div dangerouslySetInnerHTML={{ __html: articleBody }} />
                ) : (
                  <p className="text-muted-foreground">Full article text is not available.</p>
                )}
              </div>
            </section>
          ) : null}
        </div>

        {relatedItems.length > 0 ? (
          <aside
            className="mt-12 border-t border-border pt-8 lg:col-span-4 lg:mt-0 lg:border-t-0 lg:border-l lg:pt-0 lg:pl-8 xl:col-span-3 xl:pl-10"
            aria-label={`More from ${deskLabel(article.category || article.committee)}`}
          >
            <div className="lg:sticky lg:top-24">
              <RelatedCommittee
                category={article.category || article.committee}
                articles={relatedItems}
              />
            </div>
          </aside>
        ) : null}
      </div>

      <Separator className="mt-10 bg-border" />
      <p className="mt-6">
        <a
          href={isComic ? "/entertainment/" : "/"}
          className={cn(
            buttonVariants({ variant: "ghost", size: "sm" }),
            "font-sans text-xs font-semibold uppercase tracking-[0.12em]"
          )}
        >
          {isComic ? "← Back to entertainment" : "← Back to home"}
        </a>
      </p>

      {article.youtube_id ? (
        <MeetingPlayer
          youtubeId={article.youtube_id}
          title={deskLabel(article.category || article.committee || article.section)}
        />
      ) : null}
    </article>
  );
}

export function ArticleByPath() {
  const [slug, setSlug] = useState<string | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    setSlug(articleSlugFromPath(window.location.pathname));
    setReady(true);
  }, []);

  if (!ready) {
    return <p className="nyt-dek text-lg text-muted-foreground">Loading…</p>;
  }
  if (!slug) {
    return <EmptyState error="That page is not on the site." />;
  }
  return <ArticleView slug={slug} />;
}
