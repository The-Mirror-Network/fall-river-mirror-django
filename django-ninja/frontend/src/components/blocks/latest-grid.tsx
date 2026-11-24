import { ArticleCard, type ArticleCardProps } from "@/components/blocks/article-card";
import { Separator } from "@/components/ui/separator";

type LatestGridProps = {
  articles: ArticleCardProps[];
  title?: string;
  titleHref?: string;
  variant?: "card" | "title-date";
};

export function LatestGrid({
  articles,
  title = "Latest",
  titleHref,
  variant = "card",
}: LatestGridProps) {
  if (articles.length === 0) return null;

  return (
    <section className="mt-4">
      <div className="mb-6 flex items-end justify-between gap-4">
        <h2 className="font-heading text-2xl font-bold tracking-tight text-foreground sm:text-3xl">
          {titleHref ? (
            <a
              href={titleHref}
              className="transition-colors hover:text-muted-foreground"
            >
              {title}
            </a>
          ) : (
            title
          )}
        </h2>
        <Separator className="flex-1 bg-border" />
      </div>
      {variant === "title-date" ? (
        <ul className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3 xl:gap-6">
          {articles.map((article) => (
            <li key={article.slug}>
              <a
                href={`/articles/${article.slug}/`}
                className="nyt-headline-sm block font-heading transition-colors hover:text-muted-foreground"
              >
                {article.title}
              </a>
              {article.meetingDate ? (
                <p className="mt-1 font-sans text-base uppercase tracking-wide text-muted-foreground">
                  {article.meetingDate}
                </p>
              ) : null}
            </li>
          ))}
        </ul>
      ) : (
        <div className="grid gap-6 md:grid-cols-2 xl:grid-cols-3 xl:gap-8">
          {articles.map((article) => (
            <ArticleCard key={article.slug} {...article} />
          ))}
        </div>
      )}
    </section>
  );
}
