import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

type SectionBadgeProps = {
  children: React.ReactNode;
  className?: string;
};

export function SectionBadge({ children, className }: SectionBadgeProps) {
  return (
    <Badge
      variant="outline"
      className={cn(
        "h-auto rounded-none border-brand/40 px-1.5 py-0.5 font-sans text-[0.65rem] font-semibold uppercase tracking-[0.14em] text-brand",
        className
      )}
    >
      {children}
    </Badge>
  );
}
