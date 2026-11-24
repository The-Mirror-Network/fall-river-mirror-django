export type WeatherNow = {
  location: string;
  temp_f: number | null;
  high_f: number | null;
  low_f: number | null;
  condition: string;
  error?: string;
};

export async function fetchWeather(): Promise<WeatherNow> {
  const res = await fetch("/api/weather");
  if (!res.ok) {
    throw new Error(`Weather failed (${res.status})`);
  }
  return (await res.json()) as WeatherNow;
}
