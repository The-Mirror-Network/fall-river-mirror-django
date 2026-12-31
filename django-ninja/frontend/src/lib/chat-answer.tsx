import type { ChatHit } from "@/lib/chat";
import {
  formatPlayerTime,
  parseYoutubeStartSeconds,
  parseYoutubeVideoId,
  youtubeWatchUrl,
} from "@/lib/youtube";

const KEYWORD_STOP = new Set([
  "about",
  "and",
  "any",
  "are",
  "ask",
  "been",
  "but",
  "can",
  "common",
  "complaints",
  "concerns",
  "coverage",
  "did",
  "disputes",
  "does",
  "fall",
  "for",
  "from",
  "give",
  "got",
  "had",
  "has",
  "have",
  "happen",
  "happened",
  "how",
  "into",
  "issues",
  "its",
  "just",
  "know",
  "look",
  "many",
  "mirror",
  "more",
  "most",
  "not",
  "our",
  "out",
  "please",
  "problem",
  "problems",
  "records",
  "regarding",
  "relationship",
  "river",
  "search",
  "show",
  "that",
  "the",
  "their",
  "them",
  "this",
  "was",
  "were",
  "what",
  "when",
  "where",
  "which",
  "who",
  "why",
  "with",
  "you",
  "your",
]);

function cleanTopicPhrase(topic: string): string {
  let text = topic.trim().replace(/[?.,!:;]+$/g, "");
  const boilerplate =
    /(?:\s+and\s+(?:its|it's|their)\s+relationship\s+to\s+fall\s+river|\s+(?:and\s+)?relationship\s+to\s+fall\s+river|\s+(?:in|for|around|at)\s+fall\s+river|\s+and\s+fall\s+river)\s*$/i;
  while (true) {
    const cleaned = text.replace(boilerplate, "").trim().replace(/[?.,!:;]+$/g, "");
    if (cleaned === text) break;
    text = cleaned;
  }
  const parts = text.split(/\s+and\s+/i);
  if (parts.length === 2 && /\b(?:relationship|connection|ties|link)\b/i.test(parts[1])) {
    text = parts[0].trim().replace(/[?.,!:;]+$/g, "");
  }
  text = text.replace(/^(?:the|a|an)\s+/i, "");
  return text;
}

function topicPhrase(question: string): string {
  const text = (question || "").trim();
  const patterns = [
    /\b(?:what do you know about|what do we know about|do you know about|know about)\s+(.+?)(?:\?|$)/i,
    /\bwhat are (?:the )?(?:common |major |main |biggest )?(?:issues|problems|concerns|complaints|disputes)(?:\s+(?:with|about|around|regarding|surrounding|over|on))?\s+(.+?)(?:\?|$)/i,
    /\b(?:issues|problems|concerns|complaints|disputes)\s+(?:with|about|around|regarding|surrounding|over|on)\s+(.+?)(?:\?|$)/i,
    /\bcoverage\s+(?:of|on|about|for|regarding)\s+(.+?)(?:\?|$)/i,
    /\b(?:tell me|what happened|what's|what is|what are|has|have|had|is|are|was|were)\s+(?:there\s+)?(?:been\s+)?(?:a\s+)?(?:problem with|issues with|trouble with|concerns about)?\s*(?:with|about|regarding)\s+(.+?)(?:\?|$)/i,
    /\b(?:has|have|had|is|are|was|were)\s+(.+?)\s+(?:been\s+)?(?:a\s+)?(?:problem|issue|concern|factor|topic)(?:\?|$)/i,
    /\bsurrounding\s+(.+?)(?:\?|$)/i,
    /\babout\s+(.+?)(?:\?|$|\b(?:in|at|on|during|from|for|with)\b)/i,
  ];
  for (const pattern of patterns) {
    const match = text.match(pattern);
    if (match?.[1]) return cleanTopicPhrase(match[1]);
  }
  return "";
}

function specificTermsInOrder(text: string): string[] {
  const out: string[] = [];
  const seen = new Set<string>();
  for (const word of (text || "").toLowerCase().match(/[a-z0-9']+/g) || []) {
    const cleaned = word.replace(/'/g, "");
    if (cleaned.length < 3 || KEYWORD_STOP.has(cleaned) || seen.has(cleaned)) continue;
    seen.add(cleaned);
    out.push(cleaned);
  }
  return out;
}

function chatSubjectTerms(question: string): string[] {
  const topic = topicPhrase(question);
  if (topic) return specificTermsInOrder(topic);
  return specificTermsInOrder(question);
}

function literalSearchTerms(text: string): string[] {
  const raw = (text.toLowerCase().match(/[a-z0-9']{3,}/g) || []).map((word) => word.replace(/'/g, ""));
  const seen = new Set<string>();
  const terms: string[] = [];
  for (const word of raw) {
    if (word.length < 3 || KEYWORD_STOP.has(word) || seen.has(word)) continue;
    seen.add(word);
    terms.push(word);
  }
  return terms.slice(0, 10);
}

function searchNeedles(text: string): string[] {
  const terms = literalSearchTerms(text);
  const needles = [...terms];
  const seen = new Set(terms);
  const words = (text.toLowerCase().match(/[a-z0-9']+/g) || [])
    .map((word) => word.replace(/'/g, ""))
    .filter(Boolean);
  for (let index = 0; index < words.length - 1; index += 1) {
    const left = words[index];
    const right = words[index + 1];
    if (KEYWORD_STOP.has(left) || KEYWORD_STOP.has(right) || left.length < 2 || right.length < 2) {
      continue;
    }
    const collapsed = `${left}${right}`;
    if (!seen.has(collapsed) && collapsed.length >= 4) {
      seen.add(collapsed);
      needles.push(collapsed);
    }
  }
  return needles.slice(0, 12);
}

function normalizeMatchText(text: string): string {
  return text.toLowerCase().replace(/[^a-z0-9]+/g, "");
}

function termMatches(raw: string, term: string): boolean {
  const body = raw || "";
  const needle = (term || "").toLowerCase();
  if (!body || !needle) return false;
  if (body.toLowerCase().includes(needle)) return true;
  const collapsed = normalizeMatchText(term);
  const norm = normalizeMatchText(body);
  if (collapsed && norm.includes(collapsed)) return true;
  const letters = needle.match(/[a-z0-9]/g);
  if (!letters || letters.length < 3) return false;
  const pattern = letters.map((letter) => letter.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("[^\\w]*");
  return new RegExp(pattern, "i").test(body);
}

function articleMatchesQuestion(
  article: { slug: string; title: string },
  question: string
): boolean {
  const terms = chatSubjectTerms(question);
  if (terms.length === 0) return true;
  const hay = `${article.title} ${article.slug.replace(/-/g, " ")}`;
  const collapsed = searchNeedles(terms.join(" ")).find(
    (needle) => needle.length >= 6 && !terms.includes(needle)
  );
  if (collapsed && termMatches(hay, collapsed)) return true;
  if (terms.length >= 2) {
    return terms.every((term) => termMatches(hay, term));
  }
  return termMatches(hay, terms[0]);
}

type TextPiece = { type: "text"; value: string };
type LinkPiece = {
  type: "link";
  label: string;
  href: string;
  kind: "video" | "article" | "document";
};
export type AnswerPiece = TextPiece | LinkPiece;

const MARKDOWN_LINK_RE = /\[([^\]]+)\]\(([^)\s]+)\)/gi;
const RAW_URL_RE =
  /https?:\/\/(?:www\.)?(?:youtube\.com\/watch\?[^\s<]+|youtu\.be\/[^\s<]+)/gi;
const CLOCK_RE = /\b(?:\d{1,2}:\d{2}:\d{2}|\d{1,2}:\d{2})\b/g;
const MONTH_INDEX: Record<string, number> = {
  january: 1,
  february: 2,
  march: 3,
  april: 4,
  may: 5,
  june: 6,
  july: 7,
  august: 8,
  september: 9,
  october: 10,
  november: 11,
  december: 12,
};
const DATE_RE =
  /\b(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2})(?:st|nd|rd|th)?(?:,\s*(\d{4}))?\b/gi;

export function parseClockToSeconds(token: string): number | null {
  const parts = token.split(":").map((part) => Number(part));
  if (parts.some((n) => Number.isNaN(n))) return null;
  if (parts.length === 3) return parts[0] * 3600 + parts[1] * 60 + parts[2];
  if (parts.length === 2) return parts[0] * 60 + parts[1];
  return null;
}

function hitForSeconds(seconds: number, hits: ChatHit[]): ChatHit | undefined {
  return hits.find(
    (hit) =>
      hit.youtube_id &&
      hit.timestamp_seconds != null &&
      Math.abs(hit.timestamp_seconds - seconds) <= 1
  );
}

function articlePath(href: string): string | null {
  const raw = href.trim();
  if (!raw) return null;
  try {
    const url = raw.startsWith("/") ? new URL(raw, "https://local.invalid") : new URL(raw);
    if (!url.pathname.startsWith("/articles/")) return null;
    const path = url.pathname.endsWith("/") ? url.pathname : `${url.pathname}/`;
    if (path === "/articles/") return null;
    return path;
  } catch {
    return null;
  }
}

export function articleSlugFromHref(href: string): string | null {
  const path = articlePath(href);
  if (!path) return null;
  const parts = path.split("/").filter(Boolean);
  return parts[0] === "articles" ? parts[1] || null : null;
}

function jumpHref(label: string, href: string): LinkPiece | null {
  const videoId = parseYoutubeVideoId(href);
  if (!videoId) return null;
  const seconds = parseYoutubeStartSeconds(href);
  const clock = parseClockToSeconds(label.replace(/[[\]]/g, ""));
  if (seconds == null && clock == null) {
    const text = label.replace(/[[\]]/g, "").trim() || "Watch meeting";
    return { type: "link", kind: "video", label: text, href: youtubeWatchUrl(videoId, 0) };
  }
  const start = seconds ?? clock ?? 0;
  const display = clock != null ? formatPlayerTime(clock) : formatPlayerTime(start);
  return { type: "link", kind: "video", label: display, href: youtubeWatchUrl(videoId, start) };
}

function documentPath(href: string): string | null {
  const raw = href.trim();
  if (!raw) return null;
  try {
    const url = raw.startsWith("/") ? new URL(raw, "https://local.invalid") : new URL(raw);
    if (!url.pathname.startsWith("/documents/preview")) return null;
    return `${url.pathname}${url.search}`;
  } catch {
    return null;
  }
}

function markdownLink(label: string, href: string, hits: ChatHit[]): AnswerPiece[] {
  const jump = jumpHref(label, href);
  if (jump) return [jump];
  const doc = documentPath(href);
  if (doc) {
    const text = label.replace(/[[\]]/g, "").trim() || "Document";
    return [{ type: "link", kind: "document", label: text, href: doc }];
  }
  const path = articlePath(href);
  if (path) {
    const text = label.replace(/[[\]]/g, "").trim() || "Article";
    return [{ type: "link", kind: "article", label: text, href: path }];
  }
  return splitDates(label, hits);
}

function parseHitMeetingDate(raw: string): { month: number; day: number; year: number } | null {
  const match = (raw || "").trim().match(/^(\d{1,2})[/-](\d{1,2})[/-](\d{4})$/);
  if (!match) return null;
  return { month: Number(match[1]), day: Number(match[2]), year: Number(match[3]) };
}

function hitForMeetingDate(
  month: number,
  day: number,
  year: number | null,
  hits: ChatHit[]
): ChatHit | undefined {
  const candidates = hits.filter((hit) => {
    if (!hit.youtube_id) return false;
    const parsed = parseHitMeetingDate(hit.meeting_date);
    if (!parsed || parsed.month !== month || parsed.day !== day) return false;
    if (year != null && parsed.year !== year) return false;
    return true;
  });
  if (candidates.length === 0) return undefined;
  const council = candidates.filter((hit) => /council/i.test(hit.committee || ""));
  const pool = council.length ? council : candidates;
  return [...pool].sort((a, b) => (b.score || 0) - (a.score || 0))[0];
}

function fallbackMeetingYear(hits: ChatHit[]): number | null {
  const years = hits
    .map((hit) => parseHitMeetingDate(hit.meeting_date)?.year)
    .filter((year): year is number => year != null);
  if (years.length === 0) return null;
  return Math.max(...years);
}

function splitDates(text: string, hits: ChatHit[]): AnswerPiece[] {
  const pieces: AnswerPiece[] = [];
  let last = 0;
  DATE_RE.lastIndex = 0;
  const impliedYear = fallbackMeetingYear(hits);
  let match: RegExpExecArray | null;
  while ((match = DATE_RE.exec(text)) !== null) {
    if (match.index > last) {
      pieces.push(...splitClocks(text.slice(last, match.index), hits));
    }
    const month = MONTH_INDEX[match[1].toLowerCase()];
    const day = Number(match[2]);
    const year = match[3] ? Number(match[3]) : impliedYear;
    const hit = month && day ? hitForMeetingDate(month, day, year, hits) : undefined;
    if (hit?.youtube_id) {
      pieces.push({
        type: "link",
        kind: "video",
        label: match[0],
        href: youtubeWatchUrl(hit.youtube_id, 0),
      });
    } else {
      pieces.push(...splitClocks(match[0], hits));
    }
    last = match.index + match[0].length;
  }
  if (last < text.length) {
    pieces.push(...splitClocks(text.slice(last), hits));
  }
  return pieces;
}

function linkClock(token: string, hits: ChatHit[]): AnswerPiece {
  const seconds = parseClockToSeconds(token);
  if (seconds == null) return { type: "text", value: token };
  const hit = hitForSeconds(seconds, hits);
  if (hit?.youtube_id && hit.timestamp_seconds != null) {
    return {
      type: "link",
      kind: "video",
      label: formatPlayerTime(hit.timestamp_seconds),
      href: youtubeWatchUrl(hit.youtube_id, hit.timestamp_seconds),
    };
  }
  if (hits.some((item) => item.youtube_id && item.timestamp_seconds != null)) {
    return { type: "text", value: token };
  }
  return { type: "text", value: token };
}

function splitClocks(text: string, hits: ChatHit[]): AnswerPiece[] {
  const pieces: AnswerPiece[] = [];
  let last = 0;
  CLOCK_RE.lastIndex = 0;
  let match: RegExpExecArray | null;
  while ((match = CLOCK_RE.exec(text)) !== null) {
    if (match.index > last) {
      pieces.push({ type: "text", value: text.slice(last, match.index) });
    }
    pieces.push(linkClock(match[0], hits));
    last = match.index + match[0].length;
  }
  if (last < text.length) {
    pieces.push({ type: "text", value: text.slice(last) });
  }
  return pieces;
}

function splitRawUrls(text: string, hits: ChatHit[]): AnswerPiece[] {
  const pieces: AnswerPiece[] = [];
  let last = 0;
  RAW_URL_RE.lastIndex = 0;
  let match: RegExpExecArray | null;
  while ((match = RAW_URL_RE.exec(text)) !== null) {
    if (match.index > last) {
      pieces.push(...splitDates(text.slice(last, match.index), hits));
    }
    const linked = jumpHref(match[0], match[0]);
    if (linked) pieces.push(linked);
    last = match.index + match[0].length;
  }
  if (last < text.length) {
    pieces.push(...splitDates(text.slice(last), hits));
  }
  return pieces;
}

export function linkifyAnswer(text: string, hits: ChatHit[] = []): AnswerPiece[] {
  const pieces: AnswerPiece[] = [];
  let last = 0;
  MARKDOWN_LINK_RE.lastIndex = 0;
  let match: RegExpExecArray | null;
  while ((match = MARKDOWN_LINK_RE.exec(text)) !== null) {
    if (match.index > last) {
      pieces.push(...splitRawUrls(text.slice(last, match.index), hits));
    }
    pieces.push(...markdownLink(match[1], match[2], hits));
    last = match.index + match[0].length;
  }
  if (last < text.length) {
    pieces.push(...splitRawUrls(text.slice(last), hits));
  }
  return pieces.filter((piece) => piece.type === "link" || piece.value !== "");
}

export function articlesFromHits(hits: ChatHit[] = []): { slug: string; title: string }[] {
  const articles: { slug: string; title: string }[] = [];
  const seen = new Set<string>();
  for (const hit of hits) {
    const slug = (hit.article_slug || "").replace(/^\/+|\/+$/g, "");
    const title = (hit.article_title || "").trim() || slug;
    if (!slug || seen.has(slug) || title.toLowerCase() === "error") continue;
    seen.add(slug);
    articles.push({ slug, title });
  }
  return articles;
}

function articleHref(slug: string): string {
  return `/articles/${slug.replace(/^\/+|\/+$/g, "")}/`;
}

function splitArticleTitles(
  text: string,
  articles: { slug: string; title: string }[]
): AnswerPiece[] {
  const catalog = [...articles]
    .filter((article) => article.title.length >= 12)
    .sort((a, b) => b.title.length - a.title.length);
  if (catalog.length === 0 || !text) return text ? [{ type: "text", value: text }] : [];

  type Mark = { start: number; end: number; article: { slug: string; title: string } };
  const marks: Mark[] = [];
  const lower = text.toLowerCase();
  for (const article of catalog) {
    const needle = article.title.toLowerCase();
    let from = 0;
    while (from < lower.length) {
      const at = lower.indexOf(needle, from);
      if (at < 0) break;
      const overlaps = marks.some((mark) => at < mark.end && at + needle.length > mark.start);
      if (!overlaps) {
        marks.push({ start: at, end: at + needle.length, article });
      }
      from = at + needle.length;
    }
  }
  marks.sort((a, b) => a.start - b.start);
  if (marks.length === 0) return [{ type: "text", value: text }];

  const pieces: AnswerPiece[] = [];
  let last = 0;
  for (const mark of marks) {
    if (mark.start > last) {
      pieces.push({ type: "text", value: text.slice(last, mark.start) });
    }
    pieces.push({
      type: "link",
      kind: "article",
      label: text.slice(mark.start, mark.end),
      href: articleHref(mark.article.slug),
    });
    last = mark.end;
  }
  if (last < text.length) {
    pieces.push({ type: "text", value: text.slice(last) });
  }
  return pieces;
}

function hitForVideoHref(href: string, hits: ChatHit[]): ChatHit | undefined {
  const videoId = parseYoutubeVideoId(href);
  if (!videoId) return undefined;
  const seconds = parseYoutubeStartSeconds(href);
  const sameVideo = hits.filter((hit) => hit.youtube_id === videoId && hit.article_slug);
  if (sameVideo.length === 0) return undefined;
  if (seconds != null && seconds > 0) {
    const timed = sameVideo.find(
      (hit) => hit.timestamp_seconds != null && Math.abs(hit.timestamp_seconds - seconds) <= 1
    );
    if (timed) return timed;
  }
  return [...sameVideo].sort((a, b) => (b.score || 0) - (a.score || 0))[0];
}

function followArticles(
  pieces: AnswerPiece[],
  hits: ChatHit[],
  articles: { slug: string; title: string }[]
): AnswerPiece[] {
  const out: AnswerPiece[] = [];
  const used = new Set<string>();
  const bySlug = new Map(articles.map((article) => [article.slug, article]));

  for (const piece of pieces) {
    if (piece.type === "text") {
      out.push(...splitArticleTitles(piece.value, articles));
      continue;
    }
    if (piece.kind === "article") {
      const slug = articleSlugFromHref(piece.href);
      if (slug) used.add(slug);
      out.push(piece);
      const article = slug ? bySlug.get(slug) : undefined;
      if (article && article.title.toLowerCase() !== piece.label.trim().toLowerCase()) {
        out.push({ type: "text", value: " " });
        out.push({
          type: "link",
          kind: "article",
          label: article.title,
          href: articleHref(article.slug),
        });
      }
      continue;
    }
    out.push(piece);
    const hit = hitForVideoHref(piece.href, hits);
    const slug = (hit?.article_slug || "").replace(/^\/+|\/+$/g, "");
    if (!slug || used.has(slug)) continue;
    used.add(slug);
    const title = (hit?.article_title || "").trim() || slug;
    out.push({ type: "text", value: " " });
    out.push({
      type: "link",
      kind: "article",
      label: title,
      href: articleHref(slug),
    });
  }
  return out;
}

export function uniqueArticles(hits: ChatHit[] = [], answer = ""): { slug: string; title: string }[] {
  const articles = articlesFromHits(hits);
  if (!answer.trim()) return articles.slice(0, 6);
  const cited = new Set<string>();
  for (const piece of followArticles(linkifyAnswer(answer, hits), hits, articles)) {
    if (piece.type !== "link" || piece.kind !== "article") continue;
    const slug = articleSlugFromHref(piece.href);
    if (slug) cited.add(slug);
  }
  const rest = articles.filter((article) => !cited.has(article.slug));
  return [...articles.filter((article) => cited.has(article.slug)), ...rest].slice(0, 6);
}

export function ChatAnswer({
  text,
  hits,
  question = "",
}: {
  text: string;
  hits?: ChatHit[];
  question?: string;
}) {
  const records = hits ?? [];
  const catalog = articlesFromHits(records);
  const pieces = followArticles(linkifyAnswer(text, records), records, catalog);
  const used = new Set<string>();
  for (const piece of pieces) {
    if (piece.type !== "link" || piece.kind !== "article") continue;
    const slug = articleSlugFromHref(piece.href);
    if (slug) used.add(slug);
  }
  const more = catalog
    .filter((article) => !used.has(article.slug))
    .filter((article) => articleMatchesQuestion(article, question))
    .slice(0, 4);
  return (
    <div className="mt-2" data-chat-question={question}>
      <p className="nyt-dek whitespace-pre-wrap text-base">
        {pieces.map((piece, index) =>
          piece.type === "text" ? (
            piece.value
          ) : (
            <a
              key={`${piece.href}-${index}`}
              className={piece.kind === "video" ? "video-jump-link" : "article-source-link"}
              href={piece.href}
              aria-label={
                piece.kind === "video" ? `Jump to video at ${piece.label}` : piece.label
              }
            >
              {piece.label}
            </a>
          )
        )}
      </p>
      {more.length > 0 ? (
        <p className="mt-3 font-sans text-sm leading-6">
          {more.map((article, index) => (
            <span key={article.slug}>
              {index > 0 ? " · " : null}
              <a className="article-source-link" href={articleHref(article.slug)}>
                {article.title}
              </a>
            </span>
          ))}
        </p>
      ) : null}
    </div>
  );
}
