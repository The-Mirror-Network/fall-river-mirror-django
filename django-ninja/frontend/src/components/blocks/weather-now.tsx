import { useEffect, useState } from "react";
import {
  CloudFogIcon,
  CloudIcon,
  CloudLightningIcon,
  CloudRainIcon,
  CloudSnowIcon,
  SunIcon,
} from "lucide-react";

import { fetchWeather, type WeatherNow } from "@/lib/weather";
import { cn } from "@/lib/utils";

const REFRESH_MS = 10 * 60_000;

type WeatherNowChipProps = {
  className?: string;
};

export function WeatherNowChip({ className }: WeatherNowChipProps) {
  const [weather, setWeather] = useState<WeatherNow | null>(null);

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const page = await fetchWeather();
        if (!cancelled) {
          setWeather(page);
        }
      } catch {
        if (!cancelled) {
          setWeather(null);
        }
      }
    };
    load();
    const id = window.setInterval(load, REFRESH_MS);
    return () => {
      cancelled = true;
      window.clearInterval(id);
    };
  }, []);

  if (weather?.temp_f == null || weather.error) {
    return null;
  }

  const Icon = weatherIcon(weather.condition);
  const spoken = [
    weather.location,
    `${weather.temp_f} degrees`,
    weather.condition,
    weather.high_f != null ? `high ${weather.high_f}` : "",
    weather.low_f != null ? `low ${weather.low_f}` : "",
  ]
    .filter(Boolean)
    .join(", ");

  return (
    <p
      className={cn(
        "weather-now-chip flex shrink-0 items-center gap-1.5 font-sans text-xs font-semibold uppercase tracking-[0.14em] text-[oklch(0.42_0.11_145)] dark:text-[oklch(0.74_0.12_145)] [&_svg]:text-inherit",
        className
      )}
      aria-label={spoken}
    >
      <Icon className="size-3.5 shrink-0" aria-hidden />
      <span>{weather.location}</span>
      <span className="tabular-nums">{weather.temp_f}°</span>
      <span>{weather.condition}</span>
    </p>
  );
}

function weatherIcon(condition: string) {
  switch (condition) {
    case "Clear":
    case "Fair":
      return SunIcon;
    case "Rain":
    case "Drizzle":
      return CloudRainIcon;
    case "Snow":
      return CloudSnowIcon;
    case "Storm":
      return CloudLightningIcon;
    case "Fog":
      return CloudFogIcon;
    default:
      return CloudIcon;
  }
}
