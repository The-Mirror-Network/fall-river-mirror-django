import { deskLabel } from "@/lib/format";

export type RelatedArticle = {
  slug: string;
  title: string;
  meetingDate: string;
};

type RelatedCommitteeProps = {
  committee: string;
  articles: RelatedArticle[];
};

export function RelatedCommittee({
  committee,
  articles,
}: RelatedCommitteeProps) {
  if (articles.length === 0) return null;

  const label = deskLabel(committee);

  return (
    <div>
      <p className="font-sans text-[0.65rem] font-semibold uppercase tracking-[0.14em] text-brand">
        More from
      </p>
      <h2 className="font-heading mt-1 text-lg font-bold tracking-tight text-foreground">
        {label}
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
              <p className="mt-1.5 font-sans text-[0.7rem] uppercase tracking-wide text-muted-foreground">
                {article.meetingDate}
              </p>
            ) : null}
          </li>
        ))}
      </ul>
    </div>
  );
}
