import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { ReadTime } from "@/components/blocks/read-time";
import { Separator } from "@/components/ui/separator";
import { SectionBadge } from "@/components/blocks/section-badge";
import { truncateSummaryHtml } from "@/lib/format";
import { categoryArchiveHref } from "@/lib/archive";

export type LeadStoryProps = {
  section: string;
  title: string;
  summary: string;
  slug: string;
  meetingDate: string;
  imageUrl?: string;
  readMinutes: number;
};

export function LeadStory({
  section,
  title,
  summary,
  slug,
  meetingDate,
  imageUrl,
  readMinutes,
}: LeadStoryProps) {
  const teaser = truncateSummaryHtml(summary, 3, 220);

  return (
    <Card
      size="sm"
      className="rounded-none bg-transparent py-0 ring-0 has-data-[slot=card-footer]:pb-0"
    >
      <div className="grid gap-6 lg:grid-cols-12 lg:gap-8">
        {imageUrl ? (
          <a
            href={`/articles/${slug}/`}
            className="block overflow-hidden lg:col-span-7"
          >
            <img
              src={imageUrl}
              alt=""
              className="aspect-[16/10] w-full object-cover"
              loading="eager"
            />
          </a>
        ) : null}

        <CardHeader
          className={
            imageUrl
              ? "gap-2 px-0 lg:col-span-5"
              : "gap-2 px-0 lg:col-span-12"
          }
        >
          <SectionBadge href={categoryArchiveHref(section)}>{section}</SectionBadge>
          <CardTitle className="nyt-headline font-heading">
            <a
              href={`/articles/${slug}/`}
              className="transition-colors hover:text-muted-foreground"
            >
              {title}
            </a>
          </CardTitle>
          {meetingDate ? (
            <p className="font-sans text-xs uppercase tracking-[0.12em] text-muted-foreground">
              {meetingDate}
            </p>
          ) : null}
          {teaser ? (
            <CardDescription
              className="nyt-dek article-summary article-summary-compact text-sm sm:text-base"
              dangerouslySetInnerHTML={{ __html: teaser }}
            />
          ) : null}
          <ReadTime minutes={readMinutes} />
        </CardHeader>
      </div>
      <CardContent className="px-0 pt-8">
        <Separator className="bg-chrome" />
      </CardContent>
    </Card>
  );
}
