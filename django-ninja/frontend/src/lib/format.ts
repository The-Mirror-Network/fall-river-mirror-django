/** Allow Typesense ``<mark>`` only; drop every other tag. */
export function searchSnippetHtml(html: string): string {
  if (!html?.trim()) return "";
  return html
    .replace(/<mark\b[^>]*>/gi, "\0M\0")
    .replace(/<\/mark>/gi, "\0/M\0")
    .replace(/<[^>]+>/g, " ")
    .replace(/\0M\0/g, "<mark>")
    .replace(/\0\/M\0/g, "</mark>")
    .replace(/\s+/g, " ")
    .trim();
}

function stripHtml(html: string): string {
  return html
    .replace(/<[^>]+>/g, " ")
    .replace(/&nbsp;/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/&quot;/g, '"')
    .replace(/&amp;/g, "&")
    .replace(/\s+/g, " ")
    .trim();
}

/** Keep the first N bullets from a summary HTML blob for compact cards. */
export function truncateSummaryHtml(
  html: string,
  maxItems = 2,
  maxPlainChars = 140
): string {
  if (!html?.trim()) return "";

  const items = html.match(/<li\b[^>]*>[\s\S]*?<\/li>/gi);
  if (items && items.length > 0) {
    const kept = items.slice(0, maxItems).join("");
    return `<ul>${kept}</ul>`;
  }

  const text = stripHtml(html);
  if (text.length <= maxPlainChars) return text;
  return `${text.slice(0, maxPlainChars - 1).trimEnd()}…`;
}

/** One plain-text dek line from summary HTML (first bullet or truncated prose). */
export function summaryDek(html: string, maxChars = 160): string {
  if (!html?.trim()) return "";
  const firstLi = html.match(/<li\b[^>]*>([\s\S]*?)<\/li>/i);
  const text = stripHtml(firstLi ? firstLi[1] : html);
  if (text.length <= maxChars) return text;
  return `${text.slice(0, maxChars - 1).trimEnd()}…`;
}

export function deskLabel(category: string): string {
  const value = category.trim();
  if (!value) return "Fall River";
  if (/school/i.test(value)) return "School Committee";
  if (/public safety/i.test(value)) return "Public Safety";
  if (/city council|council/i.test(value)) return "City Council";
  if (/historic/i.test(value)) return "Historical Commission";
  if (/sport/i.test(value)) return "Sports";
  return value;
}

/**
 * Format a date as MM-DD-YYYY in America/New_York timezone.
 * Editorial timezone convention: the newspaper's "today" is always Eastern Time,
 * regardless of server/container TZ.
 */
export function formatNumericDate(value: Date | string): string {
  const date = value instanceof Date ? value : parseMeetingDate(String(value));
  if (!date || Number.isNaN(date.getTime())) return "";
  
  const formatter = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  });
  
  const parts = formatter.formatToParts(date);
  const month = parts.find((p) => p.type === "month")?.value ?? "01";
  const day = parts.find((p) => p.type === "day")?.value ?? "01";
  const year = parts.find((p) => p.type === "year")?.value ?? "2000";
  
  return `${month}-${day}-${year}`;
}

export function formatPublishedDate(iso: string): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleDateString("en-US", {
    timeZone: "America/New_York",
    weekday: "long",
    month: "long",
    day: "numeric",
    year: "numeric",
  });
}

export function formatShortDate(iso: string): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleDateString("en-US", {
    timeZone: "America/New_York",
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

/**
 * Parse transcript meeting_date values (usually MM-DD-YYYY).
 * 
 * Date convention: meeting_date and similar fields store calendar dates without
 * time-of-day info. We parse them as Date objects at noon ET to avoid off-by-one
 * errors when formatting in different timezones. Instant fields like published_at
 * use full ISO-8601 timestamps and are formatted in ET via timeZone option.
 */
function parseMeetingDate(raw: string): Date | null {
  const value = raw?.trim();
  if (!value) return null;

  const mdy = value.match(/^(\d{1,2})-(\d{1,2})-(\d{4})$/);
  if (mdy) {
    const month = Number(mdy[1]);
    const day = Number(mdy[2]);
    const year = Number(mdy[3]);
    return new Date(Date.UTC(year, month - 1, day, 12));
  }

  const iso = value.match(/^(\d{4})-(\d{1,2})-(\d{1,2})/);
  if (iso) {
    const year = Number(iso[1]);
    const month = Number(iso[2]);
    const day = Number(iso[3]);
    return new Date(Date.UTC(year, month - 1, day, 12));
  }

  const fallback = new Date(value);
  return Number.isNaN(fallback.getTime()) ? null : fallback;
}

export function formatMeetingDate(raw: string): string {
  const date = parseMeetingDate(raw);
  if (!date) return raw?.trim() ?? "";
  return date.toLocaleDateString("en-US", {
    timeZone: "America/New_York",
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

export function formatMeetingDateLong(raw: string): string {
  const date = parseMeetingDate(raw);
  if (!date) return raw?.trim() ?? "";
  return date.toLocaleDateString("en-US", {
    timeZone: "America/New_York",
    weekday: "long",
    month: "long",
    day: "numeric",
    year: "numeric",
  });
}
