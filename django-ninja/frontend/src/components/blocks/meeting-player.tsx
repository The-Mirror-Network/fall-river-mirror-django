import { useEffect, useId, useRef, useState } from "react";
import { ArrowUpIcon, XIcon } from "lucide-react";

import {
  formatPlayerTime,
  loadYoutubeApi,
  parseYoutubeStartSeconds,
  type YtPlayer,
} from "@/lib/youtube";
import { cn } from "@/lib/utils";

type MeetingPlayerProps = {
  youtubeId: string;
  title?: string;
};

const JUMP_SELECTOR =
  'a.video-jump-link, a[href*="youtube.com"][href*="t="], a[href*="youtu.be"][href*="t="]';

export function MeetingPlayer({ youtubeId, title }: MeetingPlayerProps) {
  const reactId = useId();
  const hostId = `meeting-player-${reactId.replace(/:/g, "")}`;
  const playerRef = useRef<YtPlayer | null>(null);
  const readyRef = useRef(false);
  const pendingSeekRef = useRef<number | null>(null);
  const [visible, setVisible] = useState(false);
  const [cueLabel, setCueLabel] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    async function mount() {
      await loadYoutubeApi();
      if (cancelled || !window.YT?.Player) return;
      if (!document.getElementById(hostId)) return;

      playerRef.current = new window.YT.Player(hostId, {
        videoId: youtubeId,
        width: "100%",
        height: "100%",
        playerVars: {
          rel: 0,
          modestbranding: 1,
          playsinline: 1,
          origin: window.location.origin,
        },
        events: {
          onReady: ({ target }) => {
            if (cancelled) return;
            readyRef.current = true;
            playerRef.current = target;
            if (pendingSeekRef.current != null) {
              const seconds = pendingSeekRef.current;
              pendingSeekRef.current = null;
              target.seekTo(seconds, true);
              target.playVideo();
            }
          },
        },
      });
    }

    void mount();

    return () => {
      cancelled = true;
      readyRef.current = false;
      try {
        playerRef.current?.destroy();
      } catch {
        /* player may already be torn down */
      }
      playerRef.current = null;
    };
  }, [hostId, youtubeId]);

  useEffect(() => {
    function seekTo(seconds: number) {
      setVisible(true);
      setCueLabel(formatPlayerTime(seconds));
      if (readyRef.current && playerRef.current) {
        playerRef.current.seekTo(seconds, true);
        playerRef.current.playVideo();
        return;
      }
      pendingSeekRef.current = seconds;
    }

    function onClick(event: MouseEvent) {
      if (event.defaultPrevented || event.button !== 0) return;
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) {
        return;
      }

      const target = event.target;
      if (!(target instanceof Element)) return;

      const link = target.closest(JUMP_SELECTOR);
      if (!(link instanceof HTMLAnchorElement)) return;
      if (!link.closest(".article-body")) return;

      const href = link.getAttribute("href");
      if (!href) return;

      const seconds = parseYoutubeStartSeconds(href);
      if (seconds == null) return;

      event.preventDefault();
      seekTo(seconds);
    }

    document.addEventListener("click", onClick);
    return () => document.removeEventListener("click", onClick);
  }, []);

  useEffect(() => {
    const root = document.documentElement;
    if (visible) {
      root.dataset.meetingPlayer = "open";
      root.style.setProperty("--meeting-player-offset", "13.5rem");
    } else {
      delete root.dataset.meetingPlayer;
      root.style.setProperty("--meeting-player-offset", "0px");
    }
    return () => {
      delete root.dataset.meetingPlayer;
      root.style.setProperty("--meeting-player-offset", "0px");
    };
  }, [visible]);

  if (!youtubeId) return null;

  return (
    <>
      {!visible ? (
        <button
          type="button"
          onClick={() => setVisible(true)}
          className={cn(
            "hard-shadow fixed bottom-5 left-5 z-40 px-3 py-2",
            "font-sans text-[0.65rem] font-semibold uppercase tracking-[0.14em]"
          )}
        >
          Show meeting video
        </button>
      ) : null}

      <div
        className={cn(
          "fixed bottom-0 left-0 z-40 w-full border-t-2 border-chrome bg-background sm:bottom-5 sm:left-5 sm:w-[20.5rem] sm:border-2",
          !visible && "pointer-events-none invisible"
        )}
        role="region"
        aria-label="Meeting video player"
        aria-hidden={!visible}
      >
        <div className="relative aspect-video w-full bg-muted">
          <div id={hostId} className="absolute inset-0 size-full" />
          <button
            type="button"
            aria-label="Hide meeting video"
            onClick={() => {
              playerRef.current?.pauseVideo();
              setVisible(false);
            }}
            className="hard-shadow absolute top-2 right-2 z-10 flex size-8 items-center justify-center rounded-none"
          >
            <XIcon className="size-4" strokeWidth={2.5} aria-hidden />
          </button>
        </div>
        <div className="flex items-start justify-between gap-2 border-t border-chrome px-3 py-2">
          <div className="min-w-0">
            <p className="font-sans text-[0.65rem] font-semibold uppercase tracking-[0.14em] text-brand">
              Meeting video
            </p>
            {title ? (
              <p className="truncate font-heading text-sm font-bold leading-snug text-foreground">
                {title}
              </p>
            ) : null}
            <p className="mt-0.5 font-sans text-[0.7rem] text-muted-foreground">
              {cueLabel
                ? `Playing from ${cueLabel}`
                : "Click a timestamp in the article to jump"}
            </p>
          </div>
          <button
            type="button"
            aria-label="Back to top"
            onClick={() => window.scrollTo({ top: 0, behavior: "smooth" })}
            className="hard-shadow flex size-8 shrink-0 items-center justify-center rounded-none sm:hidden"
          >
            <ArrowUpIcon className="size-4" strokeWidth={2.5} aria-hidden />
          </button>
        </div>
      </div>
    </>
  );
}
