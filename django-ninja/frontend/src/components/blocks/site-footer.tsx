import { Separator } from "@/components/ui/separator";
import { buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";

type SiteFooterProps = {
  year?: number;
};

export function SiteFooter({
  year = new Date().getFullYear(),
}: SiteFooterProps) {
  return (
    <footer className="mt-auto py-8">
      <Separator className="mb-6 bg-border" />
      <div className="flex flex-col items-center gap-4 text-center">
        <a href="/" className="font-masthead text-2xl text-foreground">
          Fall River Mirror
        </a>
        <p className="max-w-md font-serif text-sm text-muted-foreground">
          Local news from Fall River, Massachusetts — written from the public
          record.
        </p>
        <div className="flex flex-wrap items-center justify-center gap-1">
          <a
            href="/"
            className={cn(
              buttonVariants({ variant: "ghost", size: "sm" }),
              "font-sans text-xs uppercase tracking-[0.14em]"
            )}
          >
            Home
          </a>
          <a
            href="/about"
            className={cn(
              buttonVariants({ variant: "ghost", size: "sm" }),
              "font-sans text-xs uppercase tracking-[0.14em]"
            )}
          >
            About
          </a>
        </div>
        <p className="font-sans text-xs text-muted-foreground">
          &copy; {year} Fall River Mirror
        </p>
      </div>
    </footer>
  );
}
