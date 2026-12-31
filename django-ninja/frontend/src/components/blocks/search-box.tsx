import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { SearchIcon } from "lucide-react";

import { Button } from "@/components/ui/button";
import { type CategoryLink } from "@/lib/archive";
import { searchArticles, searchHref, type SearchHit } from "@/lib/search";
import { formatMeetingDate, searchSnippetHtml } from "@/lib/format";
import { cn } from "@/lib/utils";

type SearchBoxProps = {
  className?: string;
  id?: string;
  initialQuery?: string;
  typeahead?: boolean;
  iconOnly?: boolean;
  categories?: CategoryLink[];
  documents?: boolean;
};

export function SearchBox({
  className,
  id,
  initialQuery = "",
  typeahead = true,
  iconOnly = false,
  categories = [],
  documents = false,
}: SearchBoxProps) {
  const listId = useId();
  const generatedId = useId();
  const panelId = useId();
  const inputId = id ?? generatedId;
  const rootRef = useRef<HTMLDivElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const userOpened = useRef(false);
  const [q, setQ] = useState(initialQuery);
  const [expanded, setExpanded] = useState(!iconOnly);
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<SearchHit[]>([]);
  const [active, setActive] = useState(-1);
  const [selected, setSelected] = useState<string[]>([]);
  const committeeOptions = categories.filter((row) => row.article_count > 0);
  const allSelected = selected.length === 0;

  useEffect(() => {
    if (!typeahead || !expanded) {
      return;
    }
    const query = q.trim();
    if (!query) {
      setItems([]);
      setOpen(false);
      return;
    }
    if (!userOpened.current) {
      return;
    }
    const handle = window.setTimeout(async () => {
      const result = await searchArticles(query, 8, 1, selected);
      setItems(result.items);
      setOpen(true);
      setActive(-1);
    }, 200);
    return () => window.clearTimeout(handle);
  }, [q, selected, typeahead, expanded]);

  useEffect(() => {
    const onPointer = (event: MouseEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) {
        setOpen(false);
        if (iconOnly) setExpanded(false);
      }
    };
    document.addEventListener("mousedown", onPointer);
    return () => document.removeEventListener("mousedown", onPointer);
  }, [iconOnly]);

  useEffect(() => {
    if (iconOnly && expanded) {
      inputRef.current?.focus();
    }
  }, [iconOnly, expanded]);

  useLayoutEffect(() => {
    if (!iconOnly || !expanded) return;
    const panel = panelRef.current;
    const root = rootRef.current;
    if (!panel || !root) return;
    const place = () => {
      const header = root.closest("header");
      const rootBox = root.getBoundingClientRect();
      const lineBottom = header?.getBoundingClientRect().bottom ?? rootBox.bottom;
      panel.style.top = `${lineBottom - rootBox.top}px`;
      const pad = 12;
      const desired = Math.min(36 * 16, window.innerWidth - pad * 2);
      const rightEdge = Math.min(rootBox.right, window.innerWidth - pad);
      const leftEdge = Math.max(pad, rightEdge - desired);
      panel.style.width = `${Math.max(0, rightEdge - leftEdge)}px`;
      panel.style.right = `${rootBox.right - rightEdge}px`;
    };
    place();
    window.addEventListener("resize", place);
    return () => window.removeEventListener("resize", place);
  }, [iconOnly, expanded]);

  const goTo = (href: string) => {
    window.location.href = href;
  };

  const closePanel = () => {
    setOpen(false);
    if (iconOnly) {
      setExpanded(false);
      buttonRef.current?.focus();
    }
  };

  const field = (
    <search>
    <form action="/search/" method="get">
      {documents ? <input type="hidden" name="docs" value="1" /> : null}
      <label htmlFor={inputId} className="sr-only">
        Search articles
      </label>
      <div className="relative">
        {iconOnly ? null : (
          <SearchIcon className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
        )}
        <input
          ref={inputRef}
          id={inputId}
          name="q"
          type="search"
          defaultValue={initialQuery}
          dir="ltr"
          autoComplete="off"
          enterKeyHint="search"
          inputMode="search"
          role={typeahead ? "combobox" : undefined}
          aria-expanded={typeahead ? open : undefined}
          aria-controls={typeahead ? listId : undefined}
          aria-autocomplete={typeahead ? "list" : undefined}
          placeholder="Search articles"
          className={cn(
            "h-9 w-full rounded-none border border-chrome bg-background font-sans text-base text-foreground outline-none placeholder:text-muted-foreground focus-visible:ring-2 focus-visible:ring-ring",
            iconOnly ? "px-3" : "pr-3 pl-9"
          )}
          onChange={(event) => {
            userOpened.current = true;
            setQ(event.target.value);
          }}
          onFocus={() => {
            if (items.length > 0) setOpen(true);
          }}
          onKeyDown={(event) => {
            if (event.key === "Escape") {
              event.preventDefault();
              if (open) {
                setOpen(false);
                return;
              }
              closePanel();
              return;
            }
            if (event.key === "ArrowDown" && items.length > 0) {
              event.preventDefault();
              setOpen(true);
              setActive((i) => (i + 1) % items.length);
              return;
            }
            if (event.key === "ArrowUp" && items.length > 0) {
              event.preventDefault();
              setOpen(true);
              setActive((i) => (i <= 0 ? items.length - 1 : i - 1));
              return;
            }
            if (event.key === "Enter" && active >= 0 && items[active]) {
              event.preventDefault();
              goTo(`/articles/${items[active].slug}/`);
            }
          }}
        />
      </div>
    </form>
    </search>
  );

  const filters =
    iconOnly && committeeOptions.length > 0 ? (
      <fieldset className="border-t border-chrome px-3 py-2">
        <legend className="px-1 font-sans text-xs font-semibold uppercase tracking-[0.14em] text-muted-foreground">
          Committees
        </legend>
        <div className="mt-1 max-h-36 overflow-auto">
          <label className="flex items-start gap-2 py-1 font-sans text-sm">
            <input
              type="checkbox"
              name="committee"
              value="all"
              checked={allSelected}
              className="mt-0.5 size-4 accent-foreground"
              onChange={() => setSelected([])}
            />
            All
          </label>
          <div className="grid grid-cols-1 sm:grid-cols-2">
            {committeeOptions.map((row) => {
              const checked = selected.includes(row.slug);
              return (
                <label
                  key={row.slug}
                  className="flex items-start gap-2 py-1 font-sans text-sm"
                >
                  <input
                    type="checkbox"
                    name="committee"
                    value={row.slug}
                    checked={checked}
                    className="mt-0.5 size-4 shrink-0 accent-foreground"
                    onChange={() => {
                      setSelected((current) =>
                        current.includes(row.slug)
                          ? current.filter((slug) => slug !== row.slug)
                          : [...current, row.slug]
                      );
                    }}
                  />
                  <span>{row.name}</span>
                </label>
              );
            })}
          </div>
        </div>
      </fieldset>
    ) : null;

  const results =
    open && q.trim() ? (
      <ul
        id={listId}
        role="listbox"
        className={cn(
          "max-h-[min(28rem,70vh)] overflow-auto",
          iconOnly
            ? "border-t border-chrome"
            : "absolute inset-x-0 z-40 mt-1 w-full max-w-full border border-chrome bg-background"
        )}
      >
        {items.length === 0 ? (
          <li className="px-3 py-2 font-sans text-base text-muted-foreground">
            No matches
          </li>
        ) : (
          items.map((hit, index) => (
            <li
              key={hit.slug}
              role="option"
              aria-selected={index === active}
              className="border-b border-border last:border-b-0"
            >
              <a
                href={`/articles/${hit.slug}/`}
                className={cn(
                  "flex gap-3 px-3 py-3 hover:bg-muted",
                  index === active && "bg-muted"
                )}
              >
                <span className="hit-header block w-20 shrink-0">
                  {hit.image_url ? (
                    <img
                      src={hit.image_url}
                      alt=""
                      width={80}
                      height={80}
                      className="ais-Hit-itemImage size-20 object-cover"
                      loading="lazy"
                      fetchPriority="low"
                    />
                  ) : (
                    <span className="block size-20 bg-muted" />
                  )}
                </span>
                <span className="hit-content min-w-0 flex-1">
                  <span className="title block font-heading text-base font-semibold leading-snug">
                    {hit.title}
                  </span>
                  {hit.meeting_date ? (
                    <span className="hit-meeting-date mt-1 block font-sans text-sm text-muted-foreground">
                      {formatMeetingDate(hit.meeting_date)}
                    </span>
                  ) : null}
                  {hit.summary ? (
                    <span
                      className="hit-description search-snippet mt-1 line-clamp-2 font-sans text-sm text-muted-foreground"
                      dangerouslySetInnerHTML={{
                        __html: searchSnippetHtml(hit.summary),
                      }}
                    />
                  ) : null}
                  <span className="hit-link mt-1.5 block font-sans text-sm text-brand">
                    Read More...
                  </span>
                </span>
              </a>
            </li>
          ))
        )}
        <li className="border-t border-border">
          <a
            href={searchHref(q, 1, selected)}
            className="block px-3 py-2 font-sans text-base text-brand hover:bg-muted"
          >
            See all results
          </a>
        </li>
      </ul>
    ) : null;

  if (!iconOnly) {
    return (
      <div ref={rootRef} className={cn("relative min-w-0", className)}>
        {field}
        {results}
      </div>
    );
  }

  return (
    <div ref={rootRef} className={cn("relative shrink-0", className)}>
      <Button
        ref={buttonRef}
        type="button"
        variant="outline"
        size="icon-sm"
        className="hard-shadow size-9 rounded-none"
        aria-label="Search articles"
        aria-expanded={expanded}
        aria-controls={panelId}
        onClick={() => {
          setExpanded((current) => {
            const next = !current;
            if (!next) setOpen(false);
            return next;
          });
        }}
      >
        <SearchIcon />
      </Button>
      {expanded ? (
        <div
          ref={panelRef}
          id={panelId}
          className="absolute right-0 z-40 w-[min(36rem,calc(100vw-1.5rem))] max-w-[calc(100vw-1.5rem)] border border-chrome bg-background"
        >
          {field}
          {filters}
          {results}
        </div>
      ) : null}
    </div>
  );
}
