import { MenuIcon } from "lucide-react";

import { SearchBox } from "@/components/blocks/search-box";
import { WeatherNowChip } from "@/components/blocks/weather-now";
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
  categories?: CategoryLink[];
};

export function SiteHeader({ categories = [] }: SiteHeaderProps) {
  return (
    <>
      <div className="mt-3 border-y border-chrome pt-[50px] pb-[65px]">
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

      <div className="mt-4 flex flex-wrap items-center gap-3 min-[1089px]:flex-nowrap">
        <Sheet>
          <SheetTrigger
            render={
              <Button
                variant="outline"
                size="icon-sm"
                className="hard-shadow size-9 rounded-none min-[1089px]:hidden"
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
            <nav className="mt-6 flex min-w-0 flex-col gap-1 overflow-x-hidden overflow-y-auto px-4 pb-8">
              <SearchBox className="mb-4 w-full" />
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
                href="/storylines/"
                className={cn(
                  buttonVariants({ variant: "ghost", size: "lg" }),
                  "justify-start font-sans text-sm font-semibold uppercase tracking-[0.14em]"
                )}
              >
                Storylines
              </a>
              <a
                href="/culture/"
                className={cn(
                  buttonVariants({ variant: "ghost", size: "lg" }),
                  "justify-start font-sans text-sm font-semibold uppercase tracking-[0.14em]"
                )}
              >
                Culture
              </a>
              <a
                href="/chat/"
                className={cn(
                  buttonVariants({ variant: "ghost", size: "lg" }),
                  "justify-start font-sans text-sm font-semibold uppercase tracking-[0.14em]"
                )}
              >
                Chat
              </a>
              <a
                href="/mailing-list/"
                className={cn(
                  buttonVariants({ variant: "ghost", size: "lg" }),
                  "justify-start font-sans text-sm font-semibold uppercase tracking-[0.14em]"
                )}
              >
                Subscribe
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

        <NavigationMenu
          align="start"
          className="hidden max-w-none flex-1 justify-start min-[1089px]:flex"
          popupClassName="w-[min(80rem,calc(100vw-2rem))] max-w-[80rem] rounded-none"
        >
          <NavigationMenuList className="justify-start">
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
              <NavigationMenuLink href="/storylines/" className={navLinkClass}>
                Storylines
              </NavigationMenuLink>
            </NavigationMenuItem>
            <NavigationMenuItem>
              <NavigationMenuLink href="/culture/" className={navLinkClass}>
                Culture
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
              <NavigationMenuLink href="/chat/" className={navLinkClass}>
                Chat
              </NavigationMenuLink>
            </NavigationMenuItem>
            <NavigationMenuItem>
              <NavigationMenuLink href="/mailing-list/" className={navLinkClass}>
                Subscribe
              </NavigationMenuLink>
            </NavigationMenuItem>
            <NavigationMenuItem>
              <NavigationMenuLink href="/about" className={navLinkClass}>
                About
              </NavigationMenuLink>
            </NavigationMenuItem>
          </NavigationMenuList>
        </NavigationMenu>

        <div className="ml-auto flex items-center gap-3">
          <WeatherNowChip />
          <SearchBox iconOnly categories={categories} />
          <ModeToggle />
        </div>
      </div>
    </>
  );
}
