import { deskLabel } from "@/lib/format";
import { categoryArchiveHref } from "@/lib/archive";

export type RelatedArticle = {
  slug: string;
  title: string;
  meetingDate: string;
};

type RelatedCommitteeProps = {
  category: string;
  articles: RelatedArticle[];
};

export function RelatedCommittee({
  category,
  articles,
}: RelatedCommitteeProps) {
  if (articles.length === 0) return null;

  const label = deskLabel(category);

  return (
    <div>
      <p className="font-sans text-base font-semibold uppercase tracking-[0.14em] text-brand">
        More from
      </p>
      <h2 className="font-heading mt-1 text-lg font-bold tracking-tight text-foreground">
        <a
          href={categoryArchiveHref(category)}
          className="transition-colors hover:text-muted-foreground"
        >
          {label}
        </a>
      </h2>
      <ul className="mt-5 divide-y divide-border border-t border-border">
        {articles.map((article) => (
          <li key={article.slug} className="py-4 first:pt-4">
            <h3 className="nyt-headline-sm font-heading">
              <a
                href={`/articles/${article.slug}/`}
                className="transition-colors hover:text-muted-foreground"
              >
                {article.title}
              </a>
            </h3>
            {article.meetingDate ? (
              <p className="mt-1.5 font-sans text-base uppercase tracking-wide text-muted-foreground">
                {article.meetingDate}
              </p>
            ) : null}
          </li>
        ))}
      </ul>
    </div>
  );
}
