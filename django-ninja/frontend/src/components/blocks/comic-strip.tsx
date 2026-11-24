export type ComicBubble = "speech" | "thought";

export type ComicPanel = {
  speaker: string;
  dialog: string;
  scene: string;
  image_url: string;
  bubble?: ComicBubble;
};

type ComicStripProps = {
  panels: ComicPanel[];
  className?: string;
  eager?: boolean;
};

function bubbleKind(panel: ComicPanel): ComicBubble {
  return panel.bubble === "thought" ? "thought" : "speech";
}

export function ComicStrip({ panels, className, eager = false }: ComicStripProps) {
  if (!panels.length) return null;

  return (
    <div className={className ? `comic-strip ${className}` : "comic-strip my-8 max-w-4xl"}>
      {panels.map((panel, index) => {
        const kind = bubbleKind(panel);
        const label =
          kind === "thought"
            ? `${panel.speaker} thinks: ${panel.dialog}`
            : `${panel.speaker} says: ${panel.dialog}`;
        return (
          <figure
            key={`${panel.speaker}-${index}`}
            className="comic-pane"
            aria-label={label}
          >
            <div className="comic-pane-art">
              {panel.image_url ? (
                <img
                  src={panel.image_url}
                  alt=""
                  className="h-full w-full object-cover"
                  loading={eager && index === 0 ? "eager" : "lazy"}
                  fetchPriority={eager && index === 0 ? "high" : undefined}
                />
              ) : (
                <div className="h-full min-h-[10rem] w-full bg-muted" />
              )}
              {panel.dialog ? (
                <p className={`comic-bubble comic-bubble-${kind}`}>
                  {panel.dialog}
                  {kind === "thought" ? (
                    <span className="comic-bubble-puffs" aria-hidden="true">
                      <i />
                      <i />
                      <i />
                    </span>
                  ) : (
                    <span className="comic-bubble-tail" aria-hidden="true" />
                  )}
                </p>
              ) : null}
            </div>
          </figure>
        );
      })}
    </div>
  );
}
