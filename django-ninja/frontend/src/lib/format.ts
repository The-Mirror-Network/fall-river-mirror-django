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

export function formatNumericDate(value: Date | string): string {
  const date = value instanceof Date ? value : parseMeetingDate(String(value));
  if (!date || Number.isNaN(date.getTime())) return "";
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  const year = date.getFullYear();
  return `${month}-${day}-${year}`;
}

export function formatPublishedDate(iso: string): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleDateString("en-US", {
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
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

/** Parse transcript meeting_date values (usually MM-DD-YYYY). */
function parseMeetingDate(raw: string): Date | null {
  const value = raw?.trim();
  if (!value) return null;

  const mdy = value.match(/^(\d{1,2})-(\d{1,2})-(\d{4})$/);
  if (mdy) {
    const month = Number(mdy[1]);
    const day = Number(mdy[2]);
    const year = Number(mdy[3]);
    const date = new Date(year, month - 1, day);
    if (
      !Number.isNaN(date.getTime()) &&
      date.getFullYear() === year &&
      date.getMonth() === month - 1 &&
      date.getDate() === day
    ) {
      return date;
    }
  }

  const iso = value.match(/^(\d{4})-(\d{1,2})-(\d{1,2})/);
  if (iso) {
    const year = Number(iso[1]);
    const month = Number(iso[2]);
    const day = Number(iso[3]);
    const date = new Date(year, month - 1, day);
    if (!Number.isNaN(date.getTime())) return date;
  }

  const fallback = new Date(value);
  return Number.isNaN(fallback.getTime()) ? null : fallback;
}

export function formatMeetingDate(raw: string): string {
  const date = parseMeetingDate(raw);
  if (!date) return raw?.trim() ?? "";
  return date.toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

export function formatMeetingDateLong(raw: string): string {
  const date = parseMeetingDate(raw);
  if (!date) return raw?.trim() ?? "";
  return date.toLocaleDateString("en-US", {
    weekday: "long",
    month: "long",
    day: "numeric",
    year: "numeric",
  });
}
