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
        "mt-3 font-sans text-[0.65rem] font-semibold uppercase tracking-[0.14em] text-muted-foreground",
        className
      )}
    >
      {minutes} min read
    </p>
  );
}
