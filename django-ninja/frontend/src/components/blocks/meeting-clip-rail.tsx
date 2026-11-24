import { XIcon } from "lucide-react";

import { formatPlayerTime } from "@/lib/youtube";

export type MeetingClip = {
  id: string;
  blob: Blob;
  duration: number;
};

type MeetingClipRailProps = {
  clips: MeetingClip[];
  busy: boolean;
  busyLabel: string;
  onDelete: (id: string) => void;
  onCombine: () => void;
};

export function MeetingClipRail({
  clips,
  busy,
  busyLabel,
  onDelete,
  onCombine,
}: MeetingClipRailProps) {
  if (clips.length === 0) return null;
  return (
    <aside
      className="flex max-h-64 w-full flex-col border-t border-chrome sm:max-h-none sm:w-36 sm:border-t-0 sm:border-l"
      aria-label="Recorded clips"
    >
      <p className="border-b border-chrome px-2 py-1.5 font-sans text-base font-semibold uppercase tracking-[0.14em] text-brand">
        Clips
      </p>
      <ol className="min-h-0 flex-1 overflow-y-auto px-2 py-1">
        {clips.map((clip, index) => (
          <li
            key={clip.id}
            className="flex items-center justify-between gap-1 py-1 font-sans text-base"
          >
            <span className="min-w-0 truncate">
              {index + 1}. {formatPlayerTime(clip.duration)}
            </span>
            <button
              type="button"
              aria-label={`Remove clip ${index + 1}`}
              disabled={busy}
              onClick={() => onDelete(clip.id)}
              className="flex size-6 shrink-0 items-center justify-center disabled:opacity-50"
            >
              <XIcon className="size-3.5" strokeWidth={2.5} aria-hidden />
            </button>
          </li>
        ))}
      </ol>
      {clips.length > 1 ? (
        <button
          type="button"
          disabled={busy}
          onClick={onCombine}
          className="hard-shadow m-2 px-2 py-1 font-sans text-base font-semibold uppercase tracking-[0.12em] disabled:opacity-50"
        >
          {busy ? `Working ${busyLabel}` : "Combine"}
        </button>
      ) : null}
    </aside>
  );
}
