export type MarketQuote = {
  label: string;
  symbol: string;
  price: number;
  change_pct: number;
};

export type MarketsPage = {
  items: MarketQuote[];
  error?: string;
};

export async function fetchMarkets(): Promise<MarketsPage> {
  const res = await fetch("/api/markets");
  if (!res.ok) {
    throw new Error(`Markets failed (${res.status})`);
  }
  return (await res.json()) as MarketsPage;
}

export function formatPrice(label: string, price: number): string {
  const digits = label === "BTC" ? 0 : 2;
  return price.toLocaleString("en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export function formatChange(changePct: number): string {
  const sign = changePct > 0 ? "+" : "";
  return `${sign}${changePct.toFixed(2)}%`;
}
