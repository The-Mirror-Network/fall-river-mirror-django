import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { ReadTime } from "@/components/blocks/read-time";
import { SectionBadge } from "@/components/blocks/section-badge";
import { searchSnippetHtml, truncateSummaryHtml } from "@/lib/format";
import { categoryArchiveHref } from "@/lib/archive";

export type ArticleCardProps = {
  section: string;
  title: string;
  summary: string;
  slug: string;
  meetingDate: string;
  imageUrl?: string;
  readMinutes: number;
  highlightSummary?: boolean;
  kind?: string;
  priority?: boolean;
};

export function ArticleCard({
  section,
  title,
  summary,
  slug,
  meetingDate,
  imageUrl,
  readMinutes,
  highlightSummary = false,
  kind = "news",
  priority = false,
}: ArticleCardProps) {
  const isComic = kind === "comic";
  const teaser = isComic
    ? ""
    : highlightSummary
      ? searchSnippetHtml(summary)
      : truncateSummaryHtml(summary, 2);
  const badgeHref = isComic ? "/entertainment/" : categoryArchiveHref(section);
  const badgeLabel = isComic ? "Entertainment" : section;

  return (
    <Card
      size="sm"
      className="group flex h-full flex-col rounded-none border-b border-border bg-transparent py-0 pb-5 ring-0"
    >
      {imageUrl ? (
        <a href={`/articles/${slug}/`} className="mb-3 block overflow-hidden bg-muted">
          <div
            className={
              isComic
                ? "flex aspect-[5/3] w-full items-center justify-center"
                : undefined
            }
          >
            <img
              src={imageUrl}
              alt=""
              className={
                isComic
                  ? "max-h-full max-w-full object-contain"
                  : "aspect-[16/9] w-full object-cover transition-transform duration-300 group-hover:scale-[1.02]"
              }
              loading={priority ? "eager" : "lazy"}
              fetchPriority={priority ? "high" : undefined}
            />
          </div>
        </a>
      ) : isComic ? (
        <a
          href={`/articles/${slug}/`}
          className="mb-3 flex aspect-[5/3] w-full items-end bg-muted p-4"
        >
          <p
            className="nyt-dek line-clamp-4 text-sm text-muted-foreground"
            dangerouslySetInnerHTML={{ __html: teaser }}
          />
        </a>
      ) : null}

      <CardHeader className="gap-1.5 px-0">
        <SectionBadge href={badgeHref}>{badgeLabel}</SectionBadge>
        <CardTitle className="nyt-headline-sm font-heading">
          <a
            href={`/articles/${slug}/`}
            className="transition-colors hover:text-muted-foreground"
          >
            {title}
          </a>
        </CardTitle>
        {meetingDate ? (
          <p className="font-sans text-base uppercase tracking-wide text-muted-foreground">
            {meetingDate}
          </p>
        ) : null}
      </CardHeader>

      {teaser ? (
        <CardContent className="px-0 pt-2">
          <CardDescription
            className="nyt-dek article-summary article-summary-compact text-sm"
            dangerouslySetInnerHTML={{ __html: teaser }}
          />
        </CardContent>
      ) : null}

      {isComic ? null : (
        <div className="mt-auto px-0">
          <ReadTime minutes={readMinutes} />
        </div>
      )}
    </Card>
  );
}
