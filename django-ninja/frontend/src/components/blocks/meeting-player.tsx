import { useEffect, useId, useRef, useState, type CSSProperties, type PointerEvent } from "react";
import {
  ArrowUpIcon,
  CircleIcon,
  ClapperboardIcon,
  SquareIcon,
  XIcon,
} from "lucide-react";

import { MeetingClipRail, type MeetingClip } from "@/components/blocks/meeting-clip-rail";
import { readClipDuration } from "@/lib/clip-duration";
import { exportFacebookMp4 } from "@/lib/clip-export";
import {
  canShareClipFile,
  clipFilename,
  downloadBlob,
  shareClip,
  startTabClip,
  type ClipSession,
} from "@/lib/clip-record";
import {
  formatPlayerTime,
  loadYoutubeApi,
  parseYoutubeStartSeconds,
  parseYoutubeVideoId,
  type YtPlayer,
} from "@/lib/youtube";
import { cn } from "@/lib/utils";

type MeetingPlayerProps = {
  youtubeId?: string;
  title?: string;
};

type Cue = {
  videoId: string;
  seconds: number;
};

const JUMP_SELECTOR =
  'a.video-jump-link, a[href*="youtube.com"][href*="t="], a[href*="youtu.be"][href*="t="]';
const JUMP_SCOPE = ".article-body, .civic-chat";
const DEFAULT_WIDTH_PX = 480;
const MIN_WIDTH_PX = 360;
const MAX_WIDTH_PX = 800;

function applyCue(player: YtPlayer, loadedVideoIdRef: { current: string }, cue: Cue) {
  const sameVideo = cue.videoId === loadedVideoIdRef.current;
  loadedVideoIdRef.current = cue.videoId;
  if (!sameVideo) {
    player.loadVideoById({ videoId: cue.videoId, startSeconds: cue.seconds });
    return;
  }
  player.seekTo(cue.seconds, true);
  player.playVideo();
}

export function MeetingPlayer({ youtubeId = "", title }: MeetingPlayerProps) {
  const reactId = useId();
  const hostId = `meeting-player-${reactId.replace(/:/g, "")}`;
  const playerRef = useRef<YtPlayer | null>(null);
  const readyRef = useRef(false);
  const loadedVideoIdRef = useRef(youtubeId);
  const pendingCueRef = useRef<Cue | null>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const frameRef = useRef<HTMLDivElement>(null);
  const clipRef = useRef<ClipSession | null>(null);
  const [visible, setVisible] = useState(false);
  const [cueLabel, setCueLabel] = useState<string | null>(null);
  const [recording, setRecording] = useState(false);
  const [clips, setClips] = useState<MeetingClip[]>([]);
  const [stitched, setStitched] = useState<Blob | null>(null);
  const [stitching, setStitching] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [busySeconds, setBusySeconds] = useState(0);
  const socialBlobRef = useRef<Blob | null>(null);
  const [clipHint, setClipHint] = useState("");
  const [widthPx, setWidthPx] = useState(DEFAULT_WIDTH_PX);
  const dragRef = useRef<{ startX: number; startWidth: number } | null>(null);

  const clampWidth = (next: number) => {
    const max = Math.min(MAX_WIDTH_PX, window.innerWidth - 40 - railPx);
    return Math.round(Math.min(max, Math.max(MIN_WIDTH_PX, next)));
  };

  const activeBlob = stitched ?? clips.at(-1)?.blob ?? null;
  const clipKey = clips.map((clip) => clip.id).join(",");
  const busy = stitching || exporting;
  useEffect(() => {
    socialBlobRef.current = null;
  }, [clipKey]);
  useEffect(() => {
    if (!busy) {
      setBusySeconds(0);
      return;
    }
    const started = Date.now();
    const tick = window.setInterval(() => {
      setBusySeconds(Math.floor((Date.now() - started) / 1000));
    }, 250);
    return () => window.clearInterval(tick);
  }, [busy]);
  const clipName = activeBlob
    ? clipFilename(
        stitched ? `${title || "meeting"}-combined` : title || "meeting-clip",
        activeBlob.type
      )
    : "meeting-clip.webm";
  const canShareFile = Boolean(
    activeBlob && canShareClipFile(activeBlob, clipName)
  );
  const railPx = clips.length > 0 ? 144 : 0;

  async function beginClip() {
    if (recording) return;
    setClipHint("");
    try {
      playerRef.current?.playVideo();
      const session = await startTabClip(frameRef.current);
      clipRef.current = session;
      setRecording(true);
    } catch (error) {
      setRecording(false);
      const name = error instanceof DOMException ? error.name : "";
      setClipHint(
        name === "NotAllowedError"
          ? "Share this tab to record a clip"
          : "This browser cannot record a meeting clip"
      );
    }
  }

  async function finishClip() {
    const session = clipRef.current;
    clipRef.current = null;
    if (!session) {
      setRecording(false);
      return;
    }
    try {
      const saved = await session.stop();
      if (!saved) {
        setClipHint("Could not save the clip");
        return;
      }
      const duration =
        saved.duration || (await readClipDuration(saved.blob));
      setStitched(null);
      setClips((current) => [
        ...current,
        { id: crypto.randomUUID(), blob: saved.blob, duration },
      ]);
    } catch {
      setClipHint("Could not save the clip");
    } finally {
      setRecording(false);
    }
  }

  async function facebookMp4() {
    if (!clips.length) return null;
    const filename = clipFilename(
      clips.length > 1 || stitched
        ? `${title || "meeting"}-combined`
        : title || "meeting-clip",
      "video/mp4"
    );
    if (socialBlobRef.current) {
      return { blob: socialBlobRef.current, filename };
    }
    if (stitched?.type.includes("mp4")) {
      return { blob: stitched, filename };
    }
    setClipHint(
      clips.length > 1 ? "Combining for Facebook…" : "Preparing for Facebook…"
    );
    const blob = await exportFacebookMp4(clips.map((clip) => clip.blob));
    socialBlobRef.current = blob;
    if (clips.length > 1) setStitched(blob);
    return { blob, filename };
  }

  async function saveClip() {
    if (!activeBlob || exporting) return;
    setExporting(true);
    try {
      const converted = await facebookMp4();
      if (!converted) return;
      downloadBlob(converted.blob, converted.filename);
      setClipHint("");
    } catch {
      downloadBlob(activeBlob, clipName);
      setClipHint("Saved the original clip; Facebook convert failed");
    } finally {
      setExporting(false);
    }
  }

  async function sendClip() {
    if (!activeBlob || exporting) return;
    setExporting(true);
    try {
      const converted = await facebookMp4().catch(() => ({
        blob: activeBlob,
        filename: clipName,
      }));
      if (!converted) return;
      await shareClip({
        blob: converted.blob,
        filename: converted.filename,
        title: title || "Meeting clip",
      });
      setClipHint("");
    } catch (error) {
      const name = error instanceof DOMException ? error.name : "";
      if (name !== "AbortError") {
        setClipHint("Use Download to save the clip");
      }
    } finally {
      setExporting(false);
    }
  }

  async function combineClips() {
    if (clips.length < 2 || stitching || exporting) return;
    setStitching(true);
    setClipHint("Combining for Facebook…");
    try {
      const blob = await exportFacebookMp4(clips.map((clip) => clip.blob));
      socialBlobRef.current = blob;
      setStitched(blob);
      setClipHint("Combined clip ready");
    } catch (error) {
      setClipHint(
        error instanceof Error ? error.message : "Could not combine clips"
      );
    } finally {
      setStitching(false);
    }
  }

  useEffect(() => {
    loadedVideoIdRef.current = youtubeId;
  }, [youtubeId]);

  useEffect(() => {
    return () => {
      void clipRef.current?.stop();
      clipRef.current = null;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;

    async function mount(initialId: string) {
      if (!initialId) return;
      await loadYoutubeApi();
      if (cancelled || !window.YT?.Player) return;
      if (!document.getElementById(hostId)) return;
      if (playerRef.current) return;

      playerRef.current = new window.YT.Player(hostId, {
        videoId: initialId,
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
            const pending = pendingCueRef.current;
            if (pending) {
              pendingCueRef.current = null;
              applyCue(target, loadedVideoIdRef, pending);
            }
          },
        },
      });
      loadedVideoIdRef.current = initialId;
    }

    void mount(youtubeId);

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
    async function seekTo(videoId: string, seconds: number) {
      const cue = { videoId, seconds };
      setVisible(true);
      setCueLabel(formatPlayerTime(seconds));
      if (readyRef.current && playerRef.current) {
        applyCue(playerRef.current, loadedVideoIdRef, cue);
        return;
      }
      pendingCueRef.current = cue;
      if (playerRef.current) return;

      await loadYoutubeApi();
      if (!window.YT?.Player || !document.getElementById(hostId)) return;
      if (playerRef.current) return;

      playerRef.current = new window.YT.Player(hostId, {
        videoId,
        width: "100%",
        height: "100%",
        playerVars: {
          rel: 0,
          modestbranding: 1,
          playsinline: 1,
          start: seconds,
          origin: window.location.origin,
        },
        events: {
          onReady: ({ target }) => {
            readyRef.current = true;
            playerRef.current = target;
            loadedVideoIdRef.current = videoId;
            const pending = pendingCueRef.current;
            pendingCueRef.current = null;
            if (pending) {
              applyCue(target, loadedVideoIdRef, pending);
            } else {
              target.seekTo(seconds, true);
              target.playVideo();
            }
          },
        },
      });
      loadedVideoIdRef.current = videoId;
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
      if (!link.closest(JUMP_SCOPE)) return;

      const href = link.getAttribute("href");
      if (!href) return;

      const seconds = parseYoutubeStartSeconds(href);
      const videoId = parseYoutubeVideoId(href) || loadedVideoIdRef.current;
      if (seconds == null || !videoId) return;

      event.preventDefault();
      void seekTo(videoId, seconds);
    }

    document.addEventListener("click", onClick);
    return () => document.removeEventListener("click", onClick);
  }, [hostId]);

  useEffect(() => {
    const panel = panelRef.current;
    if (!panel || typeof panel.showPopover !== "function") return;
    try {
      if (visible) {
        if (!panel.matches(":popover-open")) panel.showPopover();
      } else if (panel.matches(":popover-open")) {
        panel.hidePopover();
      }
    } catch {
      /* popover may already match visible state */
    }
  }, [visible]);

  useEffect(() => {
    const root = document.documentElement;
    if (visible) {
      root.dataset.meetingPlayer = "open";
      const height = panelRef.current?.offsetHeight ?? 0;
      root.style.setProperty(
        "--meeting-player-offset",
        height ? `${height + 20}px` : "13.5rem"
      );
    } else {
      delete root.dataset.meetingPlayer;
      root.style.setProperty("--meeting-player-offset", "0px");
    }
    return () => {
      delete root.dataset.meetingPlayer;
      root.style.setProperty("--meeting-player-offset", "0px");
    };
  }, [visible, widthPx, clips.length]);

  return (
    <>
      {!visible ? (
        <button
          type="button"
          aria-label="Show meeting video"
          onClick={() => setVisible(true)}
          className={cn(
            "hard-shadow fixed bottom-5 left-5 z-40 flex size-12 items-center justify-center rounded-none"
          )}
        >
          <ClapperboardIcon className="size-5" strokeWidth={2.5} aria-hidden />
        </button>
      ) : null}

      <div
        ref={panelRef}
        popover="manual"
        style={
          {
            "--meeting-player-width": `${widthPx}px`,
            "--meeting-player-rail": `${railPx}px`,
          } as CSSProperties
        }
        className={cn(
          "meeting-player-panel fixed bottom-0 left-0 z-40 w-full border-t-2 border-chrome bg-background sm:bottom-5 sm:left-5 sm:w-[calc(var(--meeting-player-width)+var(--meeting-player-rail))] sm:border-2",
          !visible && "pointer-events-none invisible"
        )}
        role="region"
        aria-label="Meeting video player"
        aria-hidden={!visible}
      >
        <div className="flex flex-col sm:flex-row">
          <div className="relative w-full sm:w-[var(--meeting-player-width)]">
            <button
              type="button"
              aria-label="Resize meeting video"
              aria-valuemin={MIN_WIDTH_PX}
              aria-valuemax={MAX_WIDTH_PX}
              aria-valuenow={widthPx}
              className="absolute inset-y-0 right-0 z-20 hidden w-3 cursor-ew-resize touch-none sm:block"
              onPointerDown={(event: PointerEvent<HTMLButtonElement>) => {
                event.preventDefault();
                event.currentTarget.setPointerCapture(event.pointerId);
                dragRef.current = { startX: event.clientX, startWidth: widthPx };
              }}
              onPointerMove={(event: PointerEvent<HTMLButtonElement>) => {
                if (!dragRef.current) return;
                setWidthPx(
                  clampWidth(
                    dragRef.current.startWidth +
                      (event.clientX - dragRef.current.startX)
                  )
                );
              }}
              onPointerUp={(event: PointerEvent<HTMLButtonElement>) => {
                dragRef.current = null;
                event.currentTarget.releasePointerCapture(event.pointerId);
              }}
              onKeyDown={(event) => {
                if (event.key === "ArrowRight") {
                  event.preventDefault();
                  setWidthPx((current) => clampWidth(current + 16));
                }
                if (event.key === "ArrowLeft") {
                  event.preventDefault();
                  setWidthPx((current) => clampWidth(current - 16));
                }
              }}
            >
              <span
                className="absolute top-1/2 right-1 h-8 w-0.5 -translate-y-1/2 bg-chrome"
                aria-hidden
              />
            </button>
            <div ref={frameRef} className="@container w-full bg-background">
              <div className="grid grid-cols-[2.5rem_minmax(0,1fr)_2.5rem] items-center border-b border-chrome px-2 py-1.5">
                <span aria-hidden />
                <p className="overflow-hidden text-center font-masthead text-[clamp(1.15rem,8.5cqi,1.7rem)] leading-none text-nowrap whitespace-nowrap text-foreground">
                  Fall River Mirror
                </p>
                <button
                  type="button"
                  aria-label="Hide meeting video"
                  onClick={() => {
                    playerRef.current?.pauseVideo();
                    void finishClip();
                    setVisible(false);
                  }}
                  className="hard-shadow z-10 flex size-8 items-center justify-center justify-self-end rounded-none"
                >
                  <XIcon className="size-4" strokeWidth={2.5} aria-hidden />
                </button>
              </div>
              <div className="relative aspect-video w-full bg-muted">
                <div id={hostId} className="absolute inset-0 size-full" />
                {busy ? (
                  <div
                    className="absolute inset-0 z-[5] flex flex-col items-center justify-center bg-background/85"
                    aria-live="polite"
                    aria-busy="true"
                  >
                    <p className="font-sans text-base font-semibold uppercase tracking-[0.14em] text-brand">
                      {clips.length > 1 ? "Combining" : "Preparing"}
                      <span className="frj1-thinking ml-0.5" aria-hidden>
                        <span>.</span>
                        <span>.</span>
                        <span>.</span>
                      </span>
                    </p>
                    <p className="mt-1 font-sans text-base tabular-nums text-muted-foreground">
                      {formatPlayerTime(busySeconds)}
                    </p>
                  </div>
                ) : null}
              </div>
            </div>
            <div className="flex items-end justify-between gap-2 border-t border-chrome px-3 py-2">
              <div className="min-w-0">
                <p className="font-sans text-base font-semibold uppercase tracking-[0.14em] text-brand">
                  Meeting video
                </p>
                {title ? (
                  <p className="truncate font-heading text-sm font-bold leading-snug text-foreground">
                    {title}
                  </p>
                ) : null}
                <p
                  className="mt-0.5 font-sans text-base text-muted-foreground"
                  aria-live="polite"
                >
                  {busy
                    ? `${clips.length > 1 ? "Still combining" : "Still preparing"} ${formatPlayerTime(busySeconds)}`
                    : clipHint
                      ? clipHint
                      : cueLabel
                        ? `Playing from ${cueLabel}`
                        : "Click a timestamp to jump"}
                </p>
              </div>
              <div className="flex shrink-0 items-end gap-1.5">
                <div
                  role="group"
                  aria-label="Record clip"
                  className="meeting-player-clip flex flex-col items-center gap-1"
                >
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      aria-label="Start recording"
                      aria-pressed={recording}
                      disabled={recording || busy}
                      onClick={() => void beginClip()}
                      className={cn(
                        "hard-shadow hard-shadow-record flex size-8 items-center justify-center rounded-none",
                        recording && "disabled:opacity-100"
                      )}
                    >
                      <CircleIcon
                        className={cn(
                          "size-4 fill-destructive text-destructive",
                          recording && "meeting-player-rec-blink"
                        )}
                        strokeWidth={2.5}
                        aria-hidden
                      />
                    </button>
                    <button
                      type="button"
                      aria-label="Stop recording"
                      disabled={!recording}
                      onClick={() => void finishClip()}
                      className="hard-shadow flex size-8 items-center justify-center rounded-none disabled:opacity-50"
                    >
                      <SquareIcon
                        className="size-3.5 fill-foreground text-foreground"
                        strokeWidth={2.5}
                        aria-hidden
                      />
                    </button>
                  </div>
                  <p className="grid whitespace-nowrap text-center font-sans text-base font-semibold uppercase tracking-[0.14em] text-brand">
                    <span className="invisible col-start-1 row-start-1" aria-hidden>
                      Download · Share
                    </span>
                    <span className="col-start-1 row-start-1">
                      {recording ? (
                        "Recording"
                      ) : activeBlob ? (
                        <>
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => void saveClip()}
                            className="underline-offset-2 hover:underline disabled:opacity-50"
                          >
                            {exporting ? "Preparing" : "Download"}
                          </button>
                          {canShareFile ? (
                            <>
                              {" · "}
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() => void sendClip()}
                                className="underline-offset-2 hover:underline disabled:opacity-50"
                              >
                                Share
                              </button>
                            </>
                          ) : null}
                        </>
                      ) : (
                        "Record clip"
                      )}
                    </span>
                  </p>
                </div>
                <button
                  type="button"
                  aria-label="Back to top"
                  onClick={() => window.scrollTo({ top: 0, behavior: "smooth" })}
                  className="hard-shadow flex size-8 items-center justify-center rounded-none sm:hidden"
                >
                  <ArrowUpIcon className="size-4" strokeWidth={2.5} aria-hidden />
                </button>
              </div>
            </div>
          </div>
          <MeetingClipRail
            clips={clips}
            busy={busy}
            busyLabel={formatPlayerTime(busySeconds)}
            onDelete={(id) => {
              setStitched(null);
              setClips((current) => current.filter((item) => item.id !== id));
            }}
            onCombine={() => void combineClips()}
          />
        </div>
      </div>
    </>
  );
}
