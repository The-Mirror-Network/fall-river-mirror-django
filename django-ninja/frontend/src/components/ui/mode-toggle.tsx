import { useEffect, useState } from "react";
import { MonitorIcon, MoonIcon, SunIcon } from "lucide-react";

import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  applyTheme,
  getStoredTheme,
  setTheme,
  type Theme,
} from "@/lib/theme";
import { cn } from "@/lib/utils";

type ModeToggleProps = {
  className?: string;
};

export function ModeToggle({ className }: ModeToggleProps) {
  const [theme, setThemeState] = useState<Theme>("system");
  const [mounted, setMounted] = useState(false);

  useEffect(() => {
    setMounted(true);
    const stored = getStoredTheme();
    setThemeState(stored);
    applyTheme(stored);

    const onStorage = (event: StorageEvent) => {
      if (event.key !== "frm-theme") return;
      const next = getStoredTheme();
      setThemeState(next);
      applyTheme(next);
    };
    const onCustom = (event: Event) => {
      const next = (event as CustomEvent<Theme>).detail;
      setThemeState(next);
    };
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const onMedia = () => {
      if (getStoredTheme() === "system") applyTheme("system");
    };

    window.addEventListener("storage", onStorage);
    window.addEventListener("frm-theme-change", onCustom);
    media.addEventListener("change", onMedia);
    return () => {
      window.removeEventListener("storage", onStorage);
      window.removeEventListener("frm-theme-change", onCustom);
      media.removeEventListener("change", onMedia);
    };
  }, []);

  const icon =
    theme === "dark" ? (
      <MoonIcon className="size-4" />
    ) : theme === "light" ? (
      <SunIcon className="size-4" />
    ) : (
      <MonitorIcon className="size-4" />
    );

  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        render={
          <Button
            variant="outline"
            size="icon-sm"
            className={cn(
              "hard-shadow size-9 rounded-none",
              className
            )}
            aria-label="Toggle color theme"
          />
        }
      >
        {mounted ? icon : <SunIcon className="size-4" />}
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="min-w-36 rounded-none">
        <DropdownMenuRadioGroup
          value={theme}
          onValueChange={(value) => {
            const next = value as Theme;
            setThemeState(next);
            setTheme(next);
          }}
        >
          <DropdownMenuRadioItem value="light" className="gap-2">
            <SunIcon className="size-4" />
            Light
          </DropdownMenuRadioItem>
          <DropdownMenuRadioItem value="dark" className="gap-2">
            <MoonIcon className="size-4" />
            Dark
          </DropdownMenuRadioItem>
          <DropdownMenuRadioItem value="system" className="gap-2">
            <MonitorIcon className="size-4" />
            System
          </DropdownMenuRadioItem>
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
