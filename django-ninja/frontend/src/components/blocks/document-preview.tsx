import { useEffect, useMemo, useRef, useState } from "react";
import * as pdfjs from "pdfjs-dist";
import workerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";

pdfjs.GlobalWorkerOptions.workerSrc = workerUrl;

function searchTerms(query: string): string[] {
  return query
    .toLowerCase()
    .split(/\s+/)
    .map((word) => word.replace(/[^\p{L}\p{N}]+/gu, ""))
    .filter((word) => word.length >= 3);
}

type HighlightHit = { page: number; item: number };

function textIncludesTerm(text: string, terms: string[]) {
  const lower = text.toLowerCase();
  return terms.some((term) => lower.includes(term));
}

function scrollWithinDocument(element: Element, block: "start" | "center") {
  const win = element.ownerDocument.defaultView;
  if (!win) return;
  const snap = () => {
    if (!element.isConnected) return;
    const rect = element.getBoundingClientRect();
    const top =
      block === "center"
        ? rect.top + win.scrollY - win.innerHeight / 2 + rect.height / 2
        : rect.top + win.scrollY - 48;
    win.scrollTo({ top: Math.max(0, top), behavior: "instant" });
  };
  snap();
  win.requestAnimationFrame(() => win.requestAnimationFrame(snap));
}

function paintActive(host: HTMLElement, item: number | null) {
  let current: HTMLElement | null = null;
  host.querySelectorAll<HTMLElement>("[data-item]").forEach((mark) => {
    const on = item !== null && mark.dataset.item === String(item);
    mark.style.boxShadow = on ? "0 0 0 3px #7c2d12" : "";
    mark.style.background = on ? "rgba(255, 221, 87, 0.8)" : "rgba(255, 221, 87, 0.4)";
    mark.style.zIndex = on ? "2" : "1";
    if (on) current = mark;
  });
  return current;
}

function PageView({
  pdf,
  pageNumber,
  terms,
  focus,
  activeItem,
}: {
  pdf: pdfjs.PDFDocumentProxy;
  pageNumber: number;
  terms: string[];
  focus: boolean;
  activeItem: number | null;
}) {
  const hostRef = useRef<HTMLDivElement>(null);
  const activeItemRef = useRef(activeItem);
  activeItemRef.current = activeItem;
  const [seen, setSeen] = useState(focus || activeItem !== null);

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) setSeen(true);
      },
      { rootMargin: "800px 0px" }
    );
    observer.observe(host);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    if (!seen) return;
    const host = hostRef.current;
    if (!host) return;
    let cancelled = false;
    host.replaceChildren();
    pdf.getPage(pageNumber).then(async (page) => {
      if (cancelled) return;
      const unscaled = page.getViewport({ scale: 1 });
      const width = host.clientWidth || unscaled.width;
      const viewport = page.getViewport({ scale: Math.min(1.6, width / unscaled.width) });
      const canvas = document.createElement("canvas");
      canvas.width = viewport.width;
      canvas.height = viewport.height;
      canvas.className = "block bg-white";
      const context = canvas.getContext("2d");
      if (!context) return;
      await page.render({ canvasContext: context, viewport }).promise;
      if (cancelled) return;
      const overlay = document.createElement("div");
      overlay.className = "pointer-events-none absolute inset-0";
      const content = await page.getTextContent();
      if (cancelled) return;
      content.items.forEach((item, itemIndex) => {
        if (!("str" in item) || !item.str || !textIncludesTerm(item.str, terms)) return;
        const transform = pdfjs.Util.transform(viewport.transform, item.transform);
        const height = Math.hypot(transform[2], transform[3]) || 12;
        const mark = document.createElement("div");
        mark.dataset.item = String(itemIndex);
        mark.style.position = "absolute";
        mark.style.left = `${transform[4]}px`;
        mark.style.top = `${transform[5] - height}px`;
        mark.style.width = `${Math.max(item.width * viewport.scale, 8)}px`;
        mark.style.height = `${height}px`;
        mark.style.background = "rgba(255, 221, 87, 0.4)";
        overlay.appendChild(mark);
      });
      const frame = document.createElement("div");
      frame.className = "relative mx-auto w-fit";
      frame.append(canvas, overlay);
      host.replaceChildren(frame);
      const current = paintActive(host, activeItemRef.current);
      if (current) scrollWithinDocument(current, "center");
    });
    return () => {
      cancelled = true;
    };
  }, [pdf, pageNumber, seen, terms]);

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;
    if (activeItem !== null) setSeen(true);
    const current = paintActive(host, activeItem);
    if (current) scrollWithinDocument(current, "center");
  }, [activeItem]);

  return <div ref={hostRef} data-page={pageNumber} className="min-h-[70vh] scroll-mt-16" />;
}

export function DocumentPreview() {
  const params =
    typeof window === "undefined" ? new URLSearchParams() : new URLSearchParams(window.location.search);
  const kind = params.get("kind") || "";
  const id = params.get("id") || "";
  const page = Math.max(1, Number(params.get("page") || "1") || 1);
  const query = params.get("q") || "";
  const terms = useMemo(() => searchTerms(query), [query]);
  const [pdf, setPdf] = useState<pdfjs.PDFDocumentProxy | null>(null);
  const [error, setError] = useState("");
  const [highlights, setHighlights] = useState<number | null>(null);
  const [hits, setHits] = useState<HighlightHit[]>([]);
  const [activeIndex, setActiveIndex] = useState(-1);
  const hitsRef = useRef<HighlightHit[]>([]);
  hitsRef.current = hits;

  useEffect(() => {
    if (!kind || !id) {
      setError("This document is missing.");
      return;
    }
    let cancelled = false;
    const task = pdfjs.getDocument(`/api/documents/${kind}/${id}`);
    task.promise
      .then((doc) => {
        if (!cancelled) setPdf(doc);
      })
      .catch(() => {
        if (!cancelled) setError("The file could not be opened.");
      });
    return () => {
      cancelled = true;
      task.destroy();
    };
  }, [kind, id]);

  useEffect(() => {
    if (!pdf) return;
    let cancelled = false;
    let pinned = false;
    setHighlights(null);
    setHits([]);
    setActiveIndex(-1);
    (async () => {
      const found: HighlightHit[] = [];
      for (let number = 1; number <= pdf.numPages; number += 1) {
        if (cancelled) return;
        const textPage = await pdf.getPage(number);
        const content = await textPage.getTextContent();
        content.items.forEach((item, itemIndex) => {
          if (!("str" in item) || !item.str || !textIncludesTerm(item.str, terms)) return;
          found.push({ page: number, item: itemIndex });
        });
        if (cancelled) return;
        if (!pinned && found.some((hit) => hit.page >= page)) {
          setActiveIndex(found.findIndex((hit) => hit.page >= page));
          pinned = true;
        }
        setHits(found.slice());
        setHighlights(found.length);
      }
      if (!cancelled && !pinned) setActiveIndex(found.length ? found.length - 1 : 0);
    })();
    return () => {
      cancelled = true;
    };
  }, [pdf, terms, page]);

  useEffect(() => {
    if (highlights === null) return;
    window.parent.postMessage(
      { type: "civic-highlights", count: highlights, index: activeIndex + 1 },
      window.location.origin
    );
  }, [highlights, activeIndex]);

  useEffect(() => {
    const hit = hitsRef.current[activeIndex];
    if (!hit) return;
    let tries = 0;
    const timer = window.setInterval(() => {
      tries += 1;
      const mark = document.querySelector(`[data-page="${hit.page}"] [data-item="${hit.item}"]`);
      if (mark) {
        const rect = mark.getBoundingClientRect();
        const inView = rect.top > 40 && rect.bottom < window.innerHeight - 8;
        if (!inView) scrollWithinDocument(mark, "center");
        else window.clearInterval(timer);
      }
      if (tries > 25) window.clearInterval(timer);
    }, 200);
    return () => window.clearInterval(timer);
  }, [activeIndex]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
      event.preventDefault();
      setActiveIndex((index) => {
        const last = hitsRef.current.length - 1;
        if (last < 0) return index;
        if (event.key === "ArrowRight") return Math.min(last, index + 1);
        return Math.max(0, index - 1);
      });
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  if (error) {
    return <p className="p-6 font-sans text-sm text-white">{error}</p>;
  }
  if (!pdf) {
    return <p className="p-6 font-sans text-sm text-white">Opening the file…</p>;
  }
  const active = hits[activeIndex];
  const position =
    highlights === null ? "Counting highlights…" : highlights === 0 ? "No highlights" : `${activeIndex + 1} of ${highlights}`;
  return (
    <div className="bg-neutral-800">
      <div className="sticky top-0 z-10 flex items-center justify-between gap-3 border-b border-white/10 bg-neutral-950 px-4 py-2 font-sans text-sm text-white">
        <button
          type="button"
          className="font-semibold underline disabled:opacity-40"
          disabled={activeIndex <= 0}
          onClick={() => setActiveIndex((index) => index - 1)}
        >
          Previous
        </button>
        <p>{position}</p>
        <button
          type="button"
          className="font-semibold underline disabled:opacity-40"
          disabled={highlights === null || activeIndex >= highlights - 1}
          onClick={() => setActiveIndex((index) => index + 1)}
        >
          Next
        </button>
      </div>
      <div className="space-y-4 p-4">
      {Array.from({ length: pdf.numPages }, (_, index) => (
        <PageView
          key={index + 1}
          pdf={pdf}
          pageNumber={index + 1}
          terms={terms}
          focus={index + 1 === page}
          activeItem={active?.page === index + 1 ? active.item : null}
        />
      ))}
      </div>
    </div>
  );
}
