import { useEffect, useState } from "react";
import { ArrowUpIcon } from "lucide-react";

import { cn } from "@/lib/utils";

const SHOW_AFTER_PX = 400;

export function BackToTop() {
  const [visible, setVisible] = useState(false);

  useEffect(() => {
    const onScroll = () => {
      setVisible(window.scrollY > SHOW_AFTER_PX);
    };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  return (
    <button
      type="button"
      data-back-to-top
      aria-label="Back to top"
      onClick={() => window.scrollTo({ top: 0, behavior: "smooth" })}
      className={cn(
        "hard-shadow fixed right-5 z-50 flex size-11 items-center justify-center rounded-none",
        "bottom-[max(1.25rem,var(--meeting-player-offset,0px))]",
        "transition-opacity duration-200",
        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-foreground focus-visible:ring-offset-2",
        visible ? "opacity-100" : "pointer-events-none opacity-0"
      )}
    >
      <ArrowUpIcon className="size-5" strokeWidth={2.5} aria-hidden />
    </button>
  );
}
