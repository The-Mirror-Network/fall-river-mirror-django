import { Separator } from "@/components/ui/separator";
import {
  Carousel,
  CarouselContent,
  CarouselItem,
  CarouselNext,
  CarouselPrevious,
} from "@/components/ui/carousel";
import { formatMeetingDate } from "@/lib/format";
import {
  STORYLINES_PER_SLIDE,
  chunkStorylines,
  storylineHref,
  type StorylineCard,
} from "@/lib/storylines";

type StorylineRailProps = {
  storylines: StorylineCard[];
};

const arrowClass =
  "static top-auto right-auto bottom-auto left-auto my-0 translate-x-0 translate-y-0";

function StorylineLine({
  storyline,
  number,
}: {
  storyline: StorylineCard;
  number: number;
}) {
  const date = storyline.last_anchor_date
    ? formatMeetingDate(storyline.last_anchor_date)
    : "";
  return (
    <li className="border-b border-border py-3 last:border-b-0">
      <div className="flex gap-4">
        <span className="w-6 shrink-0 pt-1 font-sans text-sm tabular-nums text-muted-foreground">
          {number}
        </span>
        <div className="min-w-0">
          <a
            href={storylineHref(storyline.slug)}
            className="nyt-headline-sm block font-heading transition-colors hover:text-muted-foreground"
          >
            {storyline.title}
          </a>
          {date || storyline.status === "resolved" ? (
            <p className="mt-1 font-sans text-sm uppercase tracking-wide text-muted-foreground">
              {date}
              {storyline.status === "resolved" ? " · Resolved" : ""}
            </p>
          ) : null}
          {storyline.repeat && storyline.question ? (
            <p className="mt-1.5 line-clamp-2 text-base text-muted-foreground">
              {storyline.question}
            </p>
          ) : null}
          <a
            href={storylineHref(storyline.slug)}
            className="mt-2 inline-block font-sans text-sm font-semibold uppercase tracking-[0.14em] text-brand transition-colors hover:text-foreground"
          >
            Read more
          </a>
        </div>
      </div>
    </li>
  );
}

export function StorylineRail({ storylines }: StorylineRailProps) {
  const slides = chunkStorylines(storylines);
  if (slides.length === 0) return null;

  return (
    <section aria-labelledby="storylines-heading" className="mt-12">
      <Carousel opts={{ align: "start" }}>
        <div className="mb-6 flex items-end justify-between gap-4">
          <h2
            id="storylines-heading"
            className="font-heading text-2xl font-bold tracking-tight text-foreground sm:text-3xl"
          >
            <a
              href="/storylines/"
              className="transition-colors hover:text-muted-foreground"
            >
              Storylines
            </a>
          </h2>
          <Separator className="flex-1 bg-border" />
          {slides.length > 1 ? (
            <div className="flex gap-2">
              <CarouselPrevious className={arrowClass} />
              <CarouselNext className={arrowClass} />
            </div>
          ) : null}
        </div>
        <CarouselContent>
          {slides.map((slide, slideIndex) => (
            <CarouselItem key={slide[0]?.id ?? slideIndex}>
              <ol>
                {slide.map((storyline, itemIndex) => (
                  <StorylineLine
                    key={storyline.id}
                    storyline={storyline}
                    number={slideIndex * STORYLINES_PER_SLIDE + itemIndex + 1}
                  />
                ))}
              </ol>
            </CarouselItem>
          ))}
        </CarouselContent>
      </Carousel>
    </section>
  );
}
