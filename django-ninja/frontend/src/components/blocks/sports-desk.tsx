import { ReadTime } from "@/components/blocks/read-time";
import { Separator } from "@/components/ui/separator";
import { summaryDek } from "@/lib/format";
import { categoryArchiveHref } from "@/lib/archive";
import type { ArticleCardProps } from "@/components/blocks/article-card";

type SportsDeskProps = {
  articles: ArticleCardProps[];
};

export function SportsDesk({ articles }: SportsDeskProps) {
  if (articles.length === 0) return null;

  const [lead, ...rest] = articles;
  const list = rest.slice(0, 5);
  const dek = summaryDek(lead.summary, 160);

  return (
    <section
      aria-labelledby="sports-heading"
      className="@container mt-12 [content-visibility:auto] [contain-intrinsic-size:auto_none_auto_28rem]"
    >
      <div className="mb-6 flex items-end justify-between gap-4">
        <h2
          id="sports-heading"
          className="font-heading text-2xl font-bold italic tracking-tight text-foreground sm:text-3xl"
        >
          <a
            href={categoryArchiveHref("Sports")}
            className="transition-colors hover:text-muted-foreground"
          >
            Sports
          </a>
        </h2>
        <Separator className="flex-1 bg-border" />
        <p className="font-sans text-base font-semibold uppercase tracking-[0.18em] text-muted-foreground">
          Durfee · Diman · City
        </p>
      </div>

      <div className="grid gap-8 @3xl:grid-cols-12 @3xl:gap-10">
        <article className="min-w-0 @3xl:col-span-7">
          {lead.imageUrl ? (
            <a href={`/articles/${lead.slug}/`} className="mb-4 block overflow-hidden">
              <img
                src={lead.imageUrl}
                alt=""
                className="aspect-[16/9] w-full object-cover"
                loading="lazy"
              />
            </a>
          ) : null}
          <p className="mb-2 font-sans text-base font-semibold uppercase tracking-[0.16em] text-brand">
            <a
              href={categoryArchiveHref(lead.section)}
              className="transition-colors hover:text-foreground"
            >
              {lead.section}
            </a>
          </p>
          <h3 className="font-heading text-2xl font-bold leading-tight tracking-tight sm:text-[1.65rem]">
            <a
              href={`/articles/${lead.slug}/`}
              className="transition-colors hover:text-muted-foreground"
            >
              {lead.title}
            </a>
          </h3>
          {lead.meetingDate ? (
            <p className="mt-1.5 font-sans text-base uppercase tracking-wide text-muted-foreground">
              {lead.meetingDate}
            </p>
          ) : null}
          {dek ? (
            <p className="nyt-dek mt-3 text-base">{dek}</p>
          ) : null}
          <ReadTime minutes={lead.readMinutes} />
        </article>

        {list.length > 0 ? (
          <ul className="flex min-w-0 flex-col @3xl:col-span-5">
            {list.map((article) => (
              <li
                key={article.slug}
                className="border-t border-border py-3.5 first:border-t-0 first:pt-0"
              >
                <h3 className="font-heading text-[1.05rem] font-bold leading-snug tracking-tight">
                  <a
                    href={`/articles/${article.slug}/`}
                    className="transition-colors hover:text-muted-foreground"
                  >
                    {article.title}
                  </a>
                </h3>
                {article.meetingDate ? (
                  <p className="mt-1 font-sans text-base uppercase tracking-wide text-muted-foreground">
                    {article.meetingDate}
                  </p>
                ) : null}
              </li>
            ))}
          </ul>
        ) : null}
      </div>
    </section>
  );
}
