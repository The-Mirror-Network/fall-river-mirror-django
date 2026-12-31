export type PersonCategory = "famous" | "influencer";

export type PersonConnection =
  | "born"
  | "raised"
  | "born_and_raised"
  | "lived"
  | "other";

export type CulturePersonCard = {
  slug: string;
  name: string;
  category: PersonCategory;
  known_for: string;
  connection: PersonConnection;
  connection_note?: string;
  years?: string;
  photo_url: string | null;
};

export type CultureSocialAccount = {
  platform: string;
  handle: string;
  url: string;
  follower_count: number | null;
  follower_count_as_of: string | null;
};

export type CulturePersonDetail = CulturePersonCard & {
  short_bio: string;
  photo_credit?: string;
  social_accounts: CultureSocialAccount[];
};

/** Listing lives on `/culture/`; `/culture/people/` redirects there. */
export function culturePeopleHref(): string {
  return "/culture/";
}

export function culturePersonHref(slug: string): string {
  return `/culture/people/${slug}/`;
}

export function categoryLabel(category: PersonCategory): string {
  return category === "influencer" ? "Influencer" : "Famous";
}

export function connectionLabel(connection: PersonConnection): string {
  switch (connection) {
    case "born":
      return "Born in Fall River";
    case "raised":
      return "Raised in Fall River";
    case "born_and_raised":
      return "Born and raised in Fall River";
    case "lived":
      return "Lived / schooled in Fall River";
    default:
      return "Fall River connection";
  }
}

export function absoluteApiUrl(
  apiBase: string,
  path: string | null | undefined,
): string | null {
  if (!path) return null;
  if (path.startsWith("http://") || path.startsWith("https://")) return path;
  const base = apiBase.replace(/\/$/, "");
  return `${base}${path.startsWith("/") ? path : `/${path}`}`;
}
