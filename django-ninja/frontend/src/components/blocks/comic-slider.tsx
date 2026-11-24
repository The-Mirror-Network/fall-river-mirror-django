import { useEffect, useMemo, useState } from "react";

import { ComicStrip, type ComicPanel } from "@/components/blocks/comic-strip";
import {
  Carousel,
  CarouselContent,
  CarouselItem,
  CarouselNext,
  CarouselPrevious,
  type CarouselApi,
} from "@/components/ui/carousel";
import { Slider } from "@/components/ui/slider";

export type ComicSlide = {
  slug: string;
  title: string;
  published_at?: string;
  image_url?: string;
  comic_panels?: ComicPanel[] | null;
};

type ComicSliderProps = {
  comics?: ComicSlide[];
  startSlug?: string;
};

function slugFromLocation(): string {
  if (typeof window === "undefined") return "";
  const hash = window.location.hash.replace(/^#/, "").trim();
  if (hash) return decodeURIComponent(hash);
  const params = new URLSearchParams(window.location.search);
  return (params.get("strip") || "").trim();
}

export function ComicSlider({ comics: initialComics, startSlug }: ComicSliderProps) {
  const [comics, setComics] = useState<ComicSlide[]>(initialComics ?? []);
  const [api, setApi] = useState<CarouselApi>();
  const [index, setIndex] = useState(0);

  useEffect(() => {
    let cancelled = false;
    fetch("/api/articles?kind=comic")
      .then((res) => (res.ok ? res.json() : []))
      .then((rows: ComicSlide[]) => {
        if (!cancelled && Array.isArray(rows) && rows.length) setComics(rows);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  const startIndex = useMemo(() => {
    const wanted = startSlug || slugFromLocation();
    if (!wanted) return 0;
    const found = comics.findIndex((comic) => comic.slug === wanted);
    return found >= 0 ? found : 0;
  }, [comics, startSlug]);

  useEffect(() => {
    if (!api) return;
    const sync = () => setIndex(api.selectedScrollSnap());
    sync();
    api.on("select", sync);
    api.on("reInit", sync);
    return () => {
      api.off("select", sync);
      api.off("reInit", sync);
    };
  }, [api]);

  useEffect(() => {
    if (!api || comics.length === 0) return;
    if (api.selectedScrollSnap() !== startIndex) {
      api.scrollTo(startIndex, true);
    }
  }, [api, comics, startIndex]);

  useEffect(() => {
    const current = comics[index];
    if (!current || typeof window === "undefined") return;
    if (window.location.pathname.startsWith("/entertainment")) {
      const next = `${window.location.pathname}${window.location.search}#${current.slug}`;
      window.history.replaceState(null, "", next);
    }
  }, [comics, index]);

  if (!comics.length) {
    return (
      <p className="nyt-dek max-w-xl text-base text-muted-foreground">
        Walt Medeiros&apos;s weekly strip Rats and Chickens will appear here.
      </p>
    );
  }

  const current = comics[index] ?? comics[0];

  return (
    <section className="comic-slider max-w-5xl" aria-label="Rats and Chickens">
      <Carousel
        key={comics.map((comic) => comic.slug).join("|")}
        className="flex w-full items-center gap-2 sm:gap-3"
        opts={{ align: "start", loop: false, startIndex }}
        setApi={setApi}
      >
        <CarouselPrevious
          size="icon-lg"
          className="static inset-auto my-0 shrink-0 border-2 border-foreground bg-background"
        />
        <div className="min-w-0 flex-1">
          <CarouselContent>
            {comics.map((comic, slideIndex) => {
              const panels = comic.comic_panels ?? [];
              return (
                <CarouselItem key={comic.slug}>
                  <article className="comic-slide">
                    {panels.length ? (
                      <ComicStrip
                        panels={panels}
                        className="my-0 max-w-none"
                        eager={slideIndex === index}
                      />
                    ) : comic.image_url ? (
                      <figure className="comic-strip my-0 max-w-none">
                        <img
                          src={comic.image_url}
                          alt={comic.title}
                          className="w-full object-contain"
                          loading={slideIndex === index ? "eager" : "lazy"}
                        />
                      </figure>
                    ) : (
                      <div className="flex aspect-[4/3] items-center justify-center bg-muted px-6 text-center">
                        <p className="nyt-dek text-base text-muted-foreground">{comic.title}</p>
                      </div>
                    )}
                  </article>
                </CarouselItem>
              );
            })}
          </CarouselContent>
        </div>
        <CarouselNext
          size="icon-lg"
          className="static inset-auto my-0 shrink-0 border-2 border-foreground bg-background"
        />
      </Carousel>

      <div className="mt-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:gap-4">
        <p className="min-w-0 flex-1 font-heading text-sm font-bold tracking-tight text-foreground">
          {current.title}
        </p>
        <p className="shrink-0 font-sans text-xs uppercase tracking-[0.12em] text-muted-foreground">
          {index + 1} of {comics.length}
        </p>
      </div>

      {comics.length > 1 ? (
        <Slider
          className="mt-2"
          min={0}
          max={comics.length - 1}
          step={1}
          value={[index]}
          onValueChange={(value) => {
            const next = Array.isArray(value) ? value[0] : 0;
            api?.scrollTo(next);
          }}
          aria-label="Browse strips"
        />
      ) : null}
    </section>
  );
}
