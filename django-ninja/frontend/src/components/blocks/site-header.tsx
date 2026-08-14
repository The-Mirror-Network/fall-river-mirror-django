import { MenuIcon } from "lucide-react";

import { ModeToggle } from "@/components/ui/mode-toggle";
import { Button, buttonVariants } from "@/components/ui/button";
import {
  NavigationMenu,
  NavigationMenuContent,
  NavigationMenuItem,
  NavigationMenuLink,
  NavigationMenuList,
  NavigationMenuTrigger,
  navigationMenuTriggerStyle,
} from "@/components/ui/navigation-menu";
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from "@/components/ui/sheet";
import { committeeHref, type CategoryLink } from "@/lib/archive";
import { cn } from "@/lib/utils";

const navLinkClass = cn(
  navigationMenuTriggerStyle(),
  "rounded-none bg-transparent font-sans text-xs font-semibold uppercase tracking-[0.14em] hover:bg-muted"
);

type SiteHeaderProps = {
  today: string;
  categories?: CategoryLink[];
};

export function SiteHeader({ today, categories = [] }: SiteHeaderProps) {
  return (
    <header className="border-b-4 border-chrome pb-3 pt-6">
      <p className="text-center font-sans text-xs uppercase tracking-[0.18em] text-muted-foreground">
        {today}
      </p>

      <div className="mt-3 border-y border-chrome pt-6 pb-[38px] sm:pt-8 sm:pb-[54px]">
        <a
          href="/"
          className="nyt-masthead block leading-none transition-colors hover:text-foreground/80"
        >
          Fall River Mirror
        </a>
        <p className="mt-[6px] text-center font-sans text-xs font-semibold leading-none tracking-[0.14em] text-muted-foreground">
          We'll try to find the truth
        </p>
      </div>

      <div className="mt-4 flex items-center justify-end gap-3 sm:justify-center">
        <NavigationMenu
          align="center"
          className="hidden max-w-none flex-1 sm:flex"
          popupClassName="w-[min(80rem,calc(100vw-2rem))] max-w-[80rem] rounded-none"
        >
          <NavigationMenuList>
            <NavigationMenuItem>
              <NavigationMenuLink href="/" className={navLinkClass}>
                Home
              </NavigationMenuLink>
            </NavigationMenuItem>
            <NavigationMenuItem>
              <NavigationMenuLink href="/articles/" className={navLinkClass}>
                Archive
              </NavigationMenuLink>
            </NavigationMenuItem>
            <NavigationMenuItem>
              <NavigationMenuTrigger className={navLinkClass}>
                Committees
              </NavigationMenuTrigger>
              <NavigationMenuContent>
                <ul className="grid max-h-[min(70vh,36rem)] w-full grid-cols-2 gap-x-2 gap-y-0.5 overflow-y-auto p-3 sm:grid-cols-3 lg:grid-cols-4">
                  {categories.map((category) => (
                    <li key={category.slug}>
                      <NavigationMenuLink
                        href={committeeHref(category.slug, 1)}
                        className="rounded-none font-sans text-sm leading-snug"
                      >
                        {category.name}
                      </NavigationMenuLink>
                    </li>
                  ))}
                </ul>
              </NavigationMenuContent>
            </NavigationMenuItem>
            <NavigationMenuItem>
              <NavigationMenuLink href="/about" className={navLinkClass}>
                About
              </NavigationMenuLink>
            </NavigationMenuItem>
          </NavigationMenuList>
        </NavigationMenu>

        <ModeToggle className="ml-1" />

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
            <nav className="mt-6 flex flex-col gap-1 overflow-y-auto px-4 pb-8">
              <a
                href="/"
                className={cn(
                  buttonVariants({ variant: "ghost", size: "lg" }),
                  "justify-start font-sans text-sm font-semibold uppercase tracking-[0.14em]"
                )}
              >
                Home
              </a>
              <a
                href="/articles/"
                className={cn(
                  buttonVariants({ variant: "ghost", size: "lg" }),
                  "justify-start font-sans text-sm font-semibold uppercase tracking-[0.14em]"
                )}
              >
                Archive
              </a>
              <a
                href="/about"
                className={cn(
                  buttonVariants({ variant: "ghost", size: "lg" }),
                  "justify-start font-sans text-sm font-semibold uppercase tracking-[0.14em]"
                )}
              >
                About
              </a>
              <p className="mt-4 mb-1 font-sans text-base font-semibold uppercase tracking-[0.18em] text-muted-foreground">
                Committees
              </p>
              {categories.map((category) => (
                <a
                  key={category.slug}
                  href={committeeHref(category.slug, 1)}
                  className={cn(
                    buttonVariants({ variant: "ghost", size: "lg" }),
                    "justify-start font-sans text-sm"
                  )}
                >
                  {category.name}
                </a>
              ))}
            </nav>
          </SheetContent>
        </Sheet>
      </div>
    </header>
  );
}
