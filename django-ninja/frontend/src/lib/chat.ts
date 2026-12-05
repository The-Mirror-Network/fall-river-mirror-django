export type ChatHit = {
  source: string;
  text: string;
  citation: string;
  score: number;
  meeting_date: string;
  committee: string;
  row_id: number;
  youtube_id?: string;
  timestamp?: string;
  timestamp_seconds?: number | null;
  article_slug?: string;
  article_title?: string;
};

export type ChatMessage = {
  role: "user" | "assistant";
  text: string;
  items?: ChatHit[];
};

export type ChatResponse = {
  answer: string;
  items: ChatHit[];
  error?: string;
  prompt_tokens?: number;
  output_tokens?: number;
  total_tokens?: number;
  context_window?: number;
};

export type ChatUsage = {
  prompt: number;
  output: number;
  total: number;
  window: number;
};

export type StoredChat = {
  id: string;
  title: string;
  updatedAt: number;
  messages: ChatMessage[];
  usage?: ChatUsage;
};

export type ChatStore = {
  v: number;
  activeId: string;
  chats: StoredChat[];
};

const CHAT_STORAGE_KEY = "frm-frj1-messages";
const CHAT_STORAGE_VERSION = 2;
const CHAT_HISTORY_LIMIT = 40;
export const CHAT_CONTEXT_WINDOW = 1_000_000;

export const CHAT_SOURCES = [
  { id: "anchors", label: "Video notes" },
  { id: "articles", label: "Articles" },
  { id: "transcripts", label: "Transcripts" },
  { id: "minutes", label: "Minutes" },
  { id: "agendas", label: "Agendas" },
] as const;

export type ChatSource = (typeof CHAT_SOURCES)[number]["id"];
/** Archive rows retrieved per question (backend cap is 80). */
const CHAT_RETRIEVE_K = 80;
const CHAT_HISTORY_CHARS = 1200;

function slimHit(hit: ChatHit): ChatHit {
  return {
    source: hit.source || "",
    text: "",
    citation: "",
    score: Number(hit.score) || 0,
    meeting_date: hit.meeting_date || "",
    committee: hit.committee || "",
    row_id: Number(hit.row_id) || 0,
    youtube_id: hit.youtube_id || "",
    timestamp: hit.timestamp || "",
    timestamp_seconds:
      hit.timestamp_seconds == null ? null : Number(hit.timestamp_seconds),
    article_slug: hit.article_slug || "",
    article_title: hit.article_title || "",
  };
}

function normalizeMessage(value: unknown): ChatMessage | null {
  if (!value || typeof value !== "object") return null;
  const row = value as ChatMessage;
  if (row.role !== "user" && row.role !== "assistant") return null;
  if (typeof row.text !== "string") return null;
  const items = Array.isArray(row.items) ? row.items.map(slimHit) : undefined;
  return { role: row.role, text: row.text, items };
}

function newChatId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return crypto.randomUUID();
  }
  return `chat-${Date.now()}`;
}

export function titleFromMessages(messages: ChatMessage[]): string {
  const first = messages.find((message) => message.role === "user");
  const text = (first?.text || "").trim();
  if (!text) return "New chat";
  return text.length > 48 ? `${text.slice(0, 47)}…` : text;
}

export function emptyChat(): StoredChat {
  return {
    id: newChatId(),
    title: "New chat",
    updatedAt: Date.now(),
    messages: [],
  };
}

function emptyStore(): ChatStore {
  const chat = emptyChat();
  return { v: CHAT_STORAGE_VERSION, activeId: chat.id, chats: [chat] };
}

function normalizeChat(value: unknown): StoredChat | null {
  if (!value || typeof value !== "object") return null;
  const row = value as StoredChat;
  if (typeof row.id !== "string" || !row.id) return null;
  const messages = Array.isArray(row.messages)
    ? row.messages
        .map(normalizeMessage)
        .filter((message): message is ChatMessage => message !== null)
        .slice(-CHAT_HISTORY_LIMIT)
    : [];
  const usage = row.usage;
  return {
    id: row.id,
    title: typeof row.title === "string" && row.title.trim() ? row.title : titleFromMessages(messages),
    updatedAt: Number(row.updatedAt) || Date.now(),
    messages,
    usage:
      usage && typeof usage === "object"
        ? {
            prompt: Number(usage.prompt) || 0,
            output: Number(usage.output) || 0,
            total: Number(usage.total) || 0,
            window: CHAT_CONTEXT_WINDOW,
          }
        : undefined,
  };
}

export function loadChatStore(): ChatStore {
  if (typeof sessionStorage === "undefined") return emptyStore();
  try {
    const raw = sessionStorage.getItem(CHAT_STORAGE_KEY);
    if (!raw) return emptyStore();
    const parsed = JSON.parse(raw) as { v?: number; messages?: unknown; chats?: unknown; activeId?: string };
    if (parsed.v === 1 && Array.isArray(parsed.messages)) {
      const messages = parsed.messages
        .map(normalizeMessage)
        .filter((message): message is ChatMessage => message !== null)
        .slice(-CHAT_HISTORY_LIMIT);
      const chat: StoredChat = {
        id: newChatId(),
        title: titleFromMessages(messages),
        updatedAt: Date.now(),
        messages,
      };
      return { v: CHAT_STORAGE_VERSION, activeId: chat.id, chats: [chat] };
    }
    if (parsed.v !== CHAT_STORAGE_VERSION || !Array.isArray(parsed.chats)) {
      return emptyStore();
    }
    const chats = parsed.chats
      .map(normalizeChat)
      .filter((chat): chat is StoredChat => chat !== null);
    if (chats.length === 0) return emptyStore();
    const activeId =
      chats.some((chat) => chat.id === parsed.activeId) && parsed.activeId
        ? parsed.activeId
        : chats[0].id;
    return { v: CHAT_STORAGE_VERSION, activeId, chats };
  } catch {
    return emptyStore();
  }
}

export function saveChatStore(store: ChatStore): void {
  if (typeof sessionStorage === "undefined") return;
  try {
    sessionStorage.setItem(
      CHAT_STORAGE_KEY,
      JSON.stringify({
        v: CHAT_STORAGE_VERSION,
        activeId: store.activeId,
        chats: store.chats.map((chat) => ({
          id: chat.id,
          title: chat.title,
          updatedAt: chat.updatedAt,
          usage: chat.usage,
          messages: chat.messages.slice(-CHAT_HISTORY_LIMIT).map((message) => ({
            role: message.role,
            text: message.text,
            items: message.items?.map(slimHit),
          })),
        })),
      })
    );
  } catch {
    /* quota or private mode */
  }
}

export function activeChat(store: ChatStore): StoredChat {
  return store.chats.find((chat) => chat.id === store.activeId) ?? store.chats[0] ?? emptyChat();
}

export function usageFromResponse(result: ChatResponse): ChatUsage {
  return {
    prompt: result.prompt_tokens || 0,
    output: result.output_tokens || 0,
    total: result.total_tokens || 0,
    window: CHAT_CONTEXT_WINDOW,
  };
}

export function addUsage(current: ChatUsage | undefined, next: ChatUsage): ChatUsage {
  return {
    prompt: (current?.prompt || 0) + (next.prompt || 0),
    output: (current?.output || 0) + (next.output || 0),
    total: (current?.total || 0) + (next.total || 0),
    window: CHAT_CONTEXT_WINDOW,
  };
}

export type ChatGate = { unlocked: boolean; email?: string; error?: string };

export const CHAT_EMAIL_REQUIRED = "Email required to use chat.";

async function parseChatGate(res: Response): Promise<ChatGate> {
  let body: unknown;
  try {
    body = await res.json();
  } catch {
    return { unlocked: false, error: "Could not check chat access." };
  }
  const result = body as ChatGate;
  return {
    unlocked: Boolean(result.unlocked),
    email: result.email || "",
    error: result.error || (res.ok ? "" : "Could not unlock chat."),
  };
}

export async function chatGateStatus(): Promise<ChatGate> {
  const res = await fetch("/api/chat/gate", {
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
  });
  return parseChatGate(res);
}

export async function unlockChat(email: string): Promise<ChatGate> {
  const res = await fetch("/api/chat/gate", {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify({ email }),
  });
  return parseChatGate(res);
}

export async function askCivicChat(
  q: string,
  history: ChatMessage[] = [],
  sources: readonly ChatSource[] = CHAT_SOURCES.map((item) => item.id)
): Promise<ChatResponse> {
  const query = q.trim();
  if (!query) {
    return { answer: "Ask a question about Fall River meetings.", items: [] };
  }
  if (sources.length === 0) {
    return { answer: "", items: [], error: "Pick at least one source." };
  }
  const everySource = CHAT_SOURCES.every((item) => sources.includes(item.id));
  const res = await fetch("/api/chat", {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify({
      q: query,
      k: CHAT_RETRIEVE_K,
      ...(everySource ? {} : { sources: [...sources] }),
      history: history.slice(-8).map((message) => ({
        role: message.role,
        text: message.text.slice(0, CHAT_HISTORY_CHARS),
      })),
    }),
  });
  let body: unknown;
  try {
    body = await res.json();
  } catch {
    return {
      answer: "",
      items: [],
      error: res.ok ? "Chat returned an unreadable response." : `Chat failed (${res.status})`,
    };
  }
  const result = body as ChatResponse;
  if (res.status === 401) {
    return {
      answer: "",
      items: [],
      error: result.error || CHAT_EMAIL_REQUIRED,
    };
  }
  if (!res.ok) {
    return {
      answer: result.answer || "",
      items: result.items ?? [],
      error: result.error || `Chat failed (${res.status})`,
    };
  }
  return result;
}
