/** Parse start seconds from a YouTube watch/embed URL (`t` / `start`). */
export function parseYoutubeStartSeconds(href: string): number | null {
  try {
    const url = new URL(href, "https://www.youtube.com");
    const raw =
      url.searchParams.get("t") ||
      url.searchParams.get("start") ||
      url.hash.match(/t=([^&]+)/)?.[1];
    if (!raw) return null;
    return parseTimestampToken(raw);
  } catch {
    return null;
  }
}

/** Video id from a watch, embed, or youtu.be URL. */
export function parseYoutubeVideoId(href: string): string | null {
  try {
    const url = new URL(href, "https://www.youtube.com");
    const host = url.hostname.replace(/^www\./, "");
    if (host === "youtu.be") {
      const id = url.pathname.split("/").filter(Boolean)[0] || "";
      return id || null;
    }
    if (host === "youtube.com" || host.endsWith(".youtube.com")) {
      const fromQuery = url.searchParams.get("v");
      if (fromQuery) return fromQuery;
      const parts = url.pathname.split("/").filter(Boolean);
      if (parts[0] === "embed" || parts[0] === "shorts" || parts[0] === "live") {
        return parts[1] || null;
      }
    }
    return null;
  } catch {
    return null;
  }
}

export function youtubeWatchUrl(videoId: string, seconds: number): string {
  return `https://www.youtube.com/watch?v=${videoId}&t=${Math.max(0, Math.floor(seconds))}s`;
}

function parseTimestampToken(raw: string): number | null {
  const value = raw.trim();
  if (!value) return null;

  if (/^\d+$/.test(value)) return Number(value);
  if (/^\d+s$/i.test(value)) return Number(value.slice(0, -1));

  const parts = value.match(/^(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?$/i);
  if (parts && (parts[1] || parts[2] || parts[3])) {
    const hours = Number(parts[1] || 0);
    const minutes = Number(parts[2] || 0);
    const seconds = Number(parts[3] || 0);
    return hours * 3600 + minutes * 60 + seconds;
  }

  return null;
}

export function formatPlayerTime(totalSeconds: number): string {
  const s = Math.max(0, Math.floor(totalSeconds));
  const hours = Math.floor(s / 3600);
  const minutes = Math.floor((s % 3600) / 60);
  const seconds = s % 60;
  if (hours > 0) {
    return `${hours}:${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
  }
  return `${minutes}:${String(seconds).padStart(2, "0")}`;
}

type YtPlayer = {
  seekTo: (seconds: number, allowSeekAhead: boolean) => void;
  playVideo: () => void;
  pauseVideo: () => void;
  loadVideoById: (opts: { videoId: string; startSeconds?: number }) => void;
  destroy: () => void;
};

type YtNamespace = {
  Player: new (
    element: HTMLElement | string,
    options: {
      videoId: string;
      width?: string | number;
      height?: string | number;
      playerVars?: Record<string, string | number>;
      events?: {
        onReady?: (event: { target: YtPlayer }) => void;
      };
    }
  ) => YtPlayer;
};

declare global {
  interface Window {
    YT?: YtNamespace;
    onYouTubeIframeAPIReady?: () => void;
  }
}

const readyWaiters: Array<() => void> = [];
let apiLoading = false;

function flushReady() {
  const waiters = readyWaiters.splice(0, readyWaiters.length);
  for (const resolve of waiters) resolve();
}

/** Load the YouTube IFrame API once, then resolve. */
export function loadYoutubeApi(): Promise<void> {
  if (typeof window === "undefined") return Promise.resolve();
  if (window.YT?.Player) return Promise.resolve();

  return new Promise((resolve) => {
    readyWaiters.push(resolve);

    const previous = window.onYouTubeIframeAPIReady;
    window.onYouTubeIframeAPIReady = () => {
      previous?.();
      flushReady();
    };

    if (apiLoading) return;
    apiLoading = true;

    const existing = document.querySelector<HTMLScriptElement>(
      'script[src="https://www.youtube.com/iframe_api"]'
    );
    if (existing) return;

    const tag = document.createElement("script");
    tag.src = "https://www.youtube.com/iframe_api";
    tag.async = true;
    document.head.appendChild(tag);
  });
}

export type { YtPlayer };
