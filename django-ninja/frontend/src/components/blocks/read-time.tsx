import { cn } from "@/lib/utils";

type ReadTimeProps = {
  minutes: number;
  className?: string;
};

export function ReadTime({ minutes, className }: ReadTimeProps) {
  if (!minutes || minutes < 1) return null;

  return (
    <p
      className={cn(
        "mt-3 font-sans text-xs font-medium uppercase tracking-[0.08em] text-muted-foreground",
        className
      )}
    >
      {minutes} min read
    </p>
  );
}
