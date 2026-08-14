import { ReadTime } from "@/components/blocks/read-time";
import { Separator } from "@/components/ui/separator";
import { deskLabel, summaryDek } from "@/lib/format";
import { categoryArchiveHref } from "@/lib/archive";

export type TopStory = {
  slug: string;
  title: string;
  summary: string;
  meetingDate: string;
  imageUrl?: string;
  category: string;
  readMinutes: number;
};

type TopStoriesProps = {
  articles: TopStory[];
};

function FeaturedStory({ article }: { article: TopStory }) {
  const dek = summaryDek(article.summary, 180);
  return (
    <article className="border-b border-border pb-5 last:border-b-0 last:pb-0">
      <p className="mb-2 font-sans text-base font-semibold uppercase tracking-[0.14em] text-brand">
        <a
          href={categoryArchiveHref(article.category)}
          className="transition-colors hover:text-foreground"
        >
          {deskLabel(article.category)}
        </a>
      </p>
      <h2 className="nyt-headline font-heading">
        <a
          href={`/articles/${article.slug}/`}
          className="transition-colors hover:text-muted-foreground"
        >
          {article.title}
        </a>
      </h2>
      {article.meetingDate ? (
        <p className="mt-1.5 font-sans text-base uppercase tracking-wide text-muted-foreground">
          {article.meetingDate}
        </p>
      ) : null}
      {dek ? (
        <p className="nyt-dek mt-2 text-sm">{dek}</p>
      ) : null}
      <ReadTime minutes={article.readMinutes} />
    </article>
  );
}

function SmallStory({ article }: { article: TopStory }) {
  return (
    <article className="flex min-w-0 flex-col">
      <p className="mb-1 font-sans text-base font-semibold uppercase tracking-[0.14em] text-brand">
        <a
          href={categoryArchiveHref(article.category)}
          className="transition-colors hover:text-foreground"
        >
          {deskLabel(article.category)}
        </a>
      </p>
      <h3 className="nyt-headline-sm font-heading">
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
      <p className="nyt-dek mt-2 text-sm">
        {summaryDek(article.summary, 120)}
      </p>
      <div className="mt-auto">
        <ReadTime minutes={article.readMinutes} />
      </div>
    </article>
  );
}

export function TopStories({ articles }: TopStoriesProps) {
  if (articles.length === 0) return null;

  const [lead, second, ...rest] = articles;
  const bottom = rest.slice(0, 6);
  const featureImage = lead?.imageUrl || second?.imageUrl;

  return (
    <section aria-label="Top stories" className="@container">
      <p className="mb-5 font-sans text-xs text-muted-foreground">
        All text and images on this site were created using artificial
        intelligence
      </p>

      <div className="border-b border-chrome pb-10">
        <div className="grid gap-8 md:grid-cols-12 md:gap-8 lg:gap-10">
          <div className="flex flex-col gap-5 md:col-span-5">
            {lead ? <FeaturedStory article={lead} /> : null}
            {second ? <FeaturedStory article={second} /> : null}
          </div>

          <div className="md:col-span-7">
            {featureImage ? (
              <figure>
                <a
                  href={`/articles/${lead.slug}/`}
                  className="block overflow-hidden"
                >
                  <img
                    src={featureImage}
                    alt=""
                    className="aspect-[16/10] w-full object-cover"
                    loading="eager"
                  />
                </a>
                <figcaption className="mt-2 font-sans text-xs text-muted-foreground">
                  {lead.title}
                </figcaption>
              </figure>
            ) : null}
          </div>
        </div>

        {bottom.length > 0 ? (
          <>
            <Separator className="my-8 bg-border" />
            <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3 lg:gap-x-8 lg:gap-y-8">
              {bottom.map((article) => (
                <SmallStory key={article.slug} article={article} />
              ))}
            </div>
          </>
        ) : null}
      </div>
    </section>
  );
}
