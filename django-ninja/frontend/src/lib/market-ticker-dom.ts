import {
  fetchMarkets,
  formatChange,
  formatPrice,
  type MarketQuote,
} from "@/lib/markets";

const ROOT_ID = "market-ticker-root";
const STORAGE_KEY = "frm-market-ticker-v2";
const REFRESH_MS = 60_000;
const SCROLL_MS = 42_000;

type TickerCache = {
  items: MarketQuote[];
  offsetPx: number;
  savedAt: number;
};

type TickerController = {
  root: HTMLElement;
  stop: () => void;
};

declare global {
  interface Window {
    __frmMarketTicker?: TickerController;
  }
}

function readCache(): TickerCache | null {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY);
    if (!raw) {
      return null;
    }
    const parsed = JSON.parse(raw) as TickerCache;
    if (!Array.isArray(parsed.items) || parsed.items.length === 0) {
      return null;
    }
    return parsed;
  } catch {
    return null;
  }
}

function writeCache(items: MarketQuote[], offsetPx: number, loopWidth: number) {
  if (items.length === 0 || loopWidth <= 0) {
    return;
  }
  try {
    const payload: TickerCache = {
      items,
      offsetPx: ((offsetPx % loopWidth) + loopWidth) % loopWidth,
      savedAt: Date.now(),
    };
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(payload));
  } catch {
    // Ignore quota / private-mode errors.
  }
}

function changeClass(changePct: number): string {
  if (changePct > 0.005) {
    return "market-ticker-up";
  }
  if (changePct < -0.005) {
    return "market-ticker-down";
  }
  return "text-muted-foreground";
}

function renderRow(items: MarketQuote[], clone: boolean): HTMLUListElement {
  const ul = document.createElement("ul");
  ul.className = clone
    ? "flex items-center market-ticker-clone"
    : "flex items-center";

  for (const quote of items) {
    const li = document.createElement("li");
    li.className =
      "flex shrink-0 items-baseline gap-1.5 px-3 font-sans text-xs uppercase tracking-[0.12em]";

    const label = document.createElement("span");
    label.className = "font-semibold text-foreground";
    label.textContent = quote.label;

    const price = document.createElement("span");
    price.className = "tabular-nums text-foreground";
    price.textContent = formatPrice(quote.label, quote.price);

    const change = document.createElement("span");
    change.className = `tabular-nums ${changeClass(quote.change_pct)}`;
    change.textContent = formatChange(quote.change_pct);

    li.append(label, price, change);
    ul.append(li);
  }

  return ul;
}

function spokenText(items: MarketQuote[]): string {
  return items
    .map(
      (quote) =>
        `${quote.label} ${formatPrice(quote.label, quote.price)} ${formatChange(quote.change_pct)}`
    )
    .join(". ");
}

function startTicker(root: HTMLElement): TickerController {
  const track = root.querySelector<HTMLElement>(".market-ticker-track");
  const sr = root.querySelector<HTMLElement>(".market-ticker-sr");
  if (!track) {
    return { root, stop: () => {} };
  }

  let items: MarketQuote[] = readCache()?.items ?? [];
  let offsetPx = 0;
  let loopWidth = 0;
  let lastTs = 0;
  let refreshTimer = 0;
  let rafId = 0;
  let paused = false;
  let reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const measure = () => {
    const firstRow = track.firstElementChild as HTMLElement | null;
    loopWidth = firstRow?.getBoundingClientRect().width ?? 0;
  };

  const applyOffset = () => {
    if (loopWidth <= 0) {
      track.style.transform = "";
      return;
    }
    track.style.transform = `translate3d(-${offsetPx}px, 0, 0)`;
  };

  const restoreOffset = () => {
    const cache = readCache();
    if (!cache || loopWidth <= 0) {
      return;
    }
    const speed = loopWidth / SCROLL_MS;
    const elapsed = Date.now() - cache.savedAt;
    offsetPx =
      (cache.offsetPx + elapsed * speed) % loopWidth;
    applyOffset();
  };

  const paint = () => {
    if (items.length === 0) {
      root.hidden = true;
      return;
    }

    root.hidden = false;
    track.replaceChildren(
      renderRow(items, false),
      renderRow(items, true)
    );
    if (sr) {
      sr.textContent = spokenText(items);
    }
    measure();
    restoreOffset();
    applyOffset();
  };

  const tick = (ts: number) => {
    if (!lastTs) {
      lastTs = ts;
    }
    const dt = ts - lastTs;
    lastTs = ts;

    if (!paused && !reducedMotion && loopWidth > 0) {
      offsetPx = (offsetPx + (loopWidth / SCROLL_MS) * dt) % loopWidth;
      applyOffset();
    }

    rafId = window.requestAnimationFrame(tick);
  };

  const persist = () => {
    writeCache(items, offsetPx, loopWidth);
  };

  const load = async () => {
    try {
      const page = await fetchMarkets();
      items = page.items ?? [];
      paint();
      persist();
    } catch {
      if (items.length === 0) {
        root.hidden = true;
      }
    }
  };

  const onPointerPause = () => {
    paused = true;
  };
  const onPointerResume = () => {
    paused = false;
    lastTs = 0;
  };

  root.addEventListener("mouseenter", onPointerPause);
  root.addEventListener("mouseleave", onPointerResume);
  root.addEventListener("focusin", onPointerPause);
  root.addEventListener("focusout", onPointerResume);
  document.addEventListener("astro:before-preparation", persist);
  window.addEventListener("pagehide", persist);

  paint();
  void load();
  refreshTimer = window.setInterval(load, REFRESH_MS);
  rafId = window.requestAnimationFrame(tick);

  return {
    root,
    stop: () => {
      window.cancelAnimationFrame(rafId);
      window.clearInterval(refreshTimer);
      root.removeEventListener("mouseenter", onPointerPause);
      root.removeEventListener("mouseleave", onPointerResume);
      root.removeEventListener("focusin", onPointerPause);
      root.removeEventListener("focusout", onPointerResume);
      document.removeEventListener("astro:before-preparation", persist);
      window.removeEventListener("pagehide", persist);
      persist();
    },
  };
}

export function bootMarketTicker() {
  const root = document.getElementById(ROOT_ID);
  if (!root) {
    return;
  }

  const active = window.__frmMarketTicker;
  if (active?.root === root) {
    return;
  }

  active?.stop();
  window.__frmMarketTicker = startTicker(root);
}
