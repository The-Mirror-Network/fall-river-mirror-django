import { MenuIcon } from "lucide-react";

import { ModeToggle } from "@/components/ui/mode-toggle";
import { Button, buttonVariants } from "@/components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from "@/components/ui/sheet";
import { cn } from "@/lib/utils";

const navLinks = [
  { href: "/", label: "Home" },
  { href: "/about", label: "About" },
] as const;

type SiteHeaderProps = {
  today: string;
};

export function SiteHeader({ today }: SiteHeaderProps) {
  return (
    <header className="border-b-4 border-chrome pb-3 pt-6">
      <p className="text-center font-sans text-xs uppercase tracking-[0.18em] text-muted-foreground">
        {today}
      </p>

      <div className="mt-3 border-y border-chrome py-3 sm:py-4">
        <a
          href="/"
          className="nyt-masthead block transition-colors hover:text-foreground/80"
        >
          Fall River Mirror
        </a>
      </div>

      <div className="mt-4 flex items-center justify-end gap-3 sm:justify-center">
        <nav className="flex flex-wrap items-center justify-center gap-x-1">
          {navLinks.map((link) => (
            <a
              key={link.href}
              href={link.href}
              className={cn(
                buttonVariants({ variant: "ghost", size: "sm" }),
                "hidden font-sans text-xs font-semibold uppercase tracking-[0.14em] sm:inline-flex"
              )}
            >
              {link.label}
            </a>
          ))}
          <ModeToggle className="ml-1" />
        </nav>

        <Sheet>
          <SheetTrigger
            render={
              <Button
                variant="outline"
                size="icon-sm"
                className="hard-shadow size-9 rounded-none sm:hidden"
                aria-label="Open menu"
              />
            }
          >
            <MenuIcon />
          </SheetTrigger>
          <SheetContent side="right" className="bg-background">
            <SheetHeader>
              <SheetTitle className="font-heading text-left text-lg">
                Sections
              </SheetTitle>
            </SheetHeader>
            <nav className="mt-6 flex flex-col gap-1 px-4">
              {navLinks.map((link) => (
                <a
                  key={link.href}
                  href={link.href}
                  className={cn(
                    buttonVariants({ variant: "ghost", size: "lg" }),
                    "justify-start font-sans text-sm font-semibold uppercase tracking-[0.14em]"
                  )}
                >
                  {link.label}
                </a>
              ))}
            </nav>
          </SheetContent>
        </Sheet>
      </div>
    </header>
  );
}
