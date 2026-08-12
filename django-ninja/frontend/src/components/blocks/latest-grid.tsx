import { ArticleCard, type ArticleCardProps } from "@/components/blocks/article-card";
import { Separator } from "@/components/ui/separator";

type LatestGridProps = {
  articles: ArticleCardProps[];
  title?: string;
};

export function LatestGrid({ articles, title = "Latest" }: LatestGridProps) {
  if (articles.length === 0) return null;

  return (
    <section className="mt-4">
      <div className="mb-6 flex items-end justify-between gap-4">
        <h2 className="font-heading text-2xl font-bold tracking-tight text-foreground sm:text-3xl">
          {title}
        </h2>
        <Separator className="flex-1 bg-border" />
      </div>
      <div className="grid gap-6 md:grid-cols-2 xl:grid-cols-3 xl:gap-8">
        {articles.map((article) => (
          <ArticleCard key={article.slug} {...article} />
        ))}
      </div>
    </section>
  );
}
