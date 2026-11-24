import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

type SectionBadgeProps = {
  children: React.ReactNode;
  className?: string;
  href?: string;
};

export function SectionBadge({ children, className, href }: SectionBadgeProps) {
  const classes = cn(
    "h-auto min-h-0 rounded-none border-brand/40 px-1.5 py-0.5 font-sans text-xs font-medium uppercase tracking-[0.08em] text-brand",
    className
  );

  if (href) {
    return (
      <Badge variant="outline" className={classes} render={<a href={href} />}>
        {children}
      </Badge>
    );
  }

  return (
    <Badge variant="outline" className={classes}>
      {children}
    </Badge>
  );
}
