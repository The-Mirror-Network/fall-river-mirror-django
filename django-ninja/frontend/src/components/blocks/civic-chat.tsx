import { useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent, type MouseEvent } from "react";
import { PlusIcon, Trash2Icon } from "lucide-react";

import {
  activeChat,
  addUsage,
  askCivicChat,
  CHAT_CONTEXT_WINDOW,
  CHAT_SOURCES,
  chatGateStatus,
  CHAT_EMAIL_REQUIRED,
  emptyChat,
  loadChatStore,
  saveChatStore,
  titleFromMessages,
  unlockChat,
  usageFromResponse,
  type ChatMessage,
  type ChatSource,
  type ChatStore,
} from "@/lib/chat";
import { articleSlugFromHref, ChatAnswer } from "@/lib/chat-answer";
import { ArticleReader } from "@/components/blocks/article-reader";
import { Button } from "@/components/ui/button";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { cn } from "@/lib/utils";

function updateActive(store: ChatStore, messages: ChatMessage[], extra: Partial<ReturnType<typeof activeChat>> = {}): ChatStore {
  return {
    ...store,
    chats: store.chats.map((chat) =>
      chat.id === store.activeId
        ? {
            ...chat,
            ...extra,
            messages,
            title: titleFromMessages(messages),
            updatedAt: Date.now(),
          }
        : chat
    ),
  };
}

type GateState = "loading" | "locked" | "open";

export function CivicChat() {
  const fieldId = useId();
  const liveId = useId();
  const selectId = useId();
  const meterId = useId();
  const deleteTitleId = useId();
  const emailFieldId = useId();
  const emailHintId = useId();
  const emailErrorId = useId();
  const scrollerRef = useRef<HTMLDivElement>(null);
  const deleteDialogRef = useRef<HTMLDialogElement>(null);
  const [question, setQuestion] = useState("");
  const [store, setStore] = useState<ChatStore>(loadChatStore);
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const [articleSlug, setArticleSlug] = useState<string | null>(null);
  const [articleQuery, setArticleQuery] = useState("");
  const [gate, setGate] = useState<GateState>("loading");
  const [gateError, setGateError] = useState("");
  const [emailInvalid, setEmailInvalid] = useState(false);
  const [sources, setSources] = useState<ChatSource[]>(["articles"]);
  const [mailAsk, setMailAsk] = useState(false);
  const [mailNote, setMailNote] = useState("");

  const current = activeChat(store);
  const messages = current.messages;
  const usage = current.usage;
  const used = usage?.prompt || 0;
  const windowSize = CHAT_CONTEXT_WINDOW;
  const percent = windowSize > 0 ? Math.min(100, Math.round((used / windowSize) * 100)) : 0;

  useEffect(() => {
    let cancelled = false;
    chatGateStatus()
      .then((status) => {
        if (!cancelled) {
          setGate(status.unlocked ? "open" : "locked");
        }
      })
      .catch(() => {
        if (!cancelled) {
          setGate("locked");
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (gate !== "open") return;
    let cancelled = false;
    fetch("/api/mailing-list/me", { credentials: "same-origin", headers: { Accept: "application/json" } })
      .then((response) => (response.ok ? response.json() : null))
      .then((body: { ask?: boolean } | null) => {
        if (!cancelled && body?.ask) setMailAsk(true);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [gate]);

  async function onMailingAnswer(yes: boolean) {
    setMailNote("");
    const response = await fetch("/api/mailing-list/answer", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({ yes }),
    });
    if (!response.ok) {
      setMailNote("That answer could not be saved.");
      return;
    }
    setMailAsk(false);
    setMailNote(yes ? "You're on the weekly list." : "");
  }

  useEffect(() => {
    saveChatStore(store);
  }, [store]);

  useEffect(() => {
    const root = scrollerRef.current;
    if (!root) return;
    root.scrollTop = root.scrollHeight;
  }, [messages, pending, error]);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const value = question.trim();
    if (!value || pending || sources.length === 0) {
      return;
    }
    setPending(true);
    setError("");
    const history = messages;
    setStore((currentStore) => updateActive(currentStore, [...history, { role: "user", text: value }]));
    setQuestion("");
    try {
      const result = await askCivicChat(value, history, sources);
      if (
        result.error === CHAT_EMAIL_REQUIRED ||
        result.error?.includes("Email required") ||
        result.error?.includes("Sign in")
      ) {
        setGate("locked");
        setGateError("");
        setError("");
        return;
      }
      if (result.error) {
        setError(result.error);
      }
      setStore((currentStore) => {
        const active = activeChat(currentStore);
        return updateActive(
          currentStore,
          [...active.messages, { role: "assistant", text: result.answer, items: result.items }],
          { usage: addUsage(active.usage, usageFromResponse(result)) }
        );
      });
    } catch {
      setError("Could not reach the chat API.");
    } finally {
      setPending(false);
    }
  }

  function syncEmailValidity(input: HTMLInputElement) {
    setEmailInvalid(!input.checkValidity());
  }

  async function onUnlock(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const input = form.elements.namedItem("email");
    if (!(input instanceof HTMLInputElement)) {
      return;
    }
    syncEmailValidity(input);
    if (!input.checkValidity()) {
      return;
    }
    setGateError("");
    try {
      const result = await unlockChat(input.value);
      if (result.unlocked) {
        setGate("open");
        return;
      }
      setGateError(result.error || "Enter a valid email.");
    } catch {
      setGateError("Could not unlock chat.");
    }
  }

  function onComposerKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key !== "Enter" || event.shiftKey) {
      return;
    }
    event.preventDefault();
    event.currentTarget.form?.requestSubmit();
  }

  function onChatClick(event: MouseEvent<HTMLDivElement>) {
    if (event.defaultPrevented || event.button !== 0) return;
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const target = event.target;
    if (!(target instanceof Element)) return;
    const link = target.closest("a.article-source-link, a[href^='/articles/']");
    if (!(link instanceof HTMLAnchorElement)) return;
    if (link.classList.contains("video-jump-link")) return;
    const slug = articleSlugFromHref(link.getAttribute("href") || "");
    if (!slug) return;
    event.preventDefault();
    setArticleQuery(link.closest("[data-chat-question]")?.getAttribute("data-chat-question") || "");
    setArticleSlug(slug);
  }

  function onNewChat() {
    if (pending) return;
    if (messages.length === 0) return;
    const chat = emptyChat();
    setError("");
    setStore((currentStore) => ({
      ...currentStore,
      activeId: chat.id,
      chats: [chat, ...currentStore.chats],
    }));
  }

  function removeActiveChat() {
    setError("");
    setStore((currentStore) => {
      const remaining = currentStore.chats.filter((chat) => chat.id !== currentStore.activeId);
      if (remaining.length === 0) {
        const chat = emptyChat();
        return { ...currentStore, activeId: chat.id, chats: [chat] };
      }
      return { ...currentStore, chats: remaining, activeId: remaining[0].id };
    });
  }

  function onDeleteChat() {
    if (pending) return;
    if (messages.length === 0) {
      removeActiveChat();
      return;
    }
    deleteDialogRef.current?.showModal();
  }

  function onDeleteDialogClose() {
    if (deleteDialogRef.current?.returnValue === "delete") {
      removeActiveChat();
    }
  }

  function onDeleteDialogClick(event: MouseEvent<HTMLDialogElement>) {
    if ("closedBy" in HTMLDialogElement.prototype) return;
    if (event.target !== event.currentTarget) return;
    event.currentTarget.close();
  }

  return (
    <div
      className="civic-chat mx-auto flex h-full min-h-0 w-full max-w-3xl flex-1 flex-col"
      onClick={onChatClick}
    >
      <div className="civic-chat-shell flex min-h-0 flex-1 flex-col">
        {gate === "locked" ? (
          <div className="civic-chat-gate">
            <article className="civic-chat-bubble civic-chat-bubble-bot max-w-[85%] px-4 py-3">
              <p className="font-sans text-xs font-semibold uppercase tracking-[0.14em] text-brand">
                FRJ1
              </p>
              <p className="nyt-dek mt-2 text-base">
                Ask about votes, budgets, or agenda items.
              </p>
            </article>
            <p className="font-sans text-sm text-muted-foreground">
              Sign in to use chat.
            </p>
            {gateError ? (
              <p className="mt-2 font-sans text-sm text-destructive" role="alert">
                {gateError}
              </p>
            ) : null}
            <a
              href="/signin/?next=/chat/"
              className="mt-2 inline-flex h-12 items-center rounded-none border-2 border-chrome px-4 font-sans text-sm font-semibold uppercase tracking-[0.14em] shadow-[2px_2px_0_0_var(--chrome)] no-underline"
            >
              Sign in
            </a>
          </div>
        ) : null}
        {gate === "loading" ? (
          <p className="px-3 py-4 font-sans text-sm text-muted-foreground">Checking chat access.</p>
        ) : null}
        {gate === "open" ? (
          <>
        {mailAsk ? (
          <div className="border-b border-chrome px-3 py-3">
            <p className="font-sans text-sm">Get the weekly email at this address?</p>
            <div className="mt-2 flex gap-2">
              <button
                type="button"
                className="hard-shadow h-10 px-3 font-sans text-xs font-semibold uppercase tracking-[0.14em]"
                onClick={() => onMailingAnswer(true)}
              >
                Yes
              </button>
              <button
                type="button"
                className="h-10 border border-chrome px-3 font-sans text-xs font-semibold uppercase tracking-[0.14em]"
                onClick={() => onMailingAnswer(false)}
              >
                No
              </button>
            </div>
          </div>
        ) : null}
        {mailNote ? <p className="px-3 pt-3 font-sans text-sm">{mailNote}</p> : null}
        <div className="civic-chat-toolbar shrink-0 px-3 py-3">
          <div className="flex items-center gap-2">
            <label htmlFor={selectId} className="sr-only">
              Chats
            </label>
            <select
              id={selectId}
              value={current.id}
              disabled={pending}
              onChange={(event) => {
                setError("");
                setStore((currentStore) => ({ ...currentStore, activeId: event.target.value }));
              }}
              className="civic-chat-control h-10 min-w-0 flex-1 px-2 font-sans text-sm"
            >
              {store.chats.map((chat) => (
                <option key={chat.id} value={chat.id}>
                  {chat.title}
                </option>
              ))}
            </select>
            <Button
              type="button"
              variant="outline"
              disabled={pending}
              onClick={onNewChat}
              className="h-10 rounded-none border-2 border-chrome px-3 font-sans text-xs font-semibold uppercase tracking-[0.14em] shadow-[2px_2px_0_0_var(--chrome)]"
            >
              <PlusIcon className="size-4" strokeWidth={2.5} aria-hidden />
              New
            </Button>
            <Button
              type="button"
              variant="outline"
              disabled={pending}
              onClick={onDeleteChat}
              className="h-10 rounded-none border-2 border-chrome px-3 font-sans text-xs font-semibold uppercase tracking-[0.14em] shadow-[2px_2px_0_0_var(--chrome)]"
            >
              <Trash2Icon className="size-4" strokeWidth={2.5} aria-hidden />
              Delete
            </Button>
          </div>

          <div className="mt-3">
            <p id={meterId} className="font-sans text-xs font-semibold uppercase tracking-[0.14em] text-muted-foreground">
              Context {used.toLocaleString()} / {windowSize.toLocaleString()} ({percent}%)
            </p>
            <progress
              className="civic-chat-context mt-1 h-1.5 w-full"
              max={windowSize}
              value={used}
              aria-labelledby={meterId}
            />
          </div>

          <fieldset className="mt-3" disabled={pending}>
            <legend className="font-sans text-xs font-semibold uppercase tracking-[0.14em] text-muted-foreground">
              Look in
            </legend>
            <div className="mt-2 flex flex-wrap gap-x-4 gap-y-2">
              <label className="flex items-center gap-2 font-sans text-sm">
                <input
                  type="checkbox"
                  className="size-4 accent-foreground"
                  checked={sources.length === CHAT_SOURCES.length}
                  onChange={() => {
                    setSources(
                      sources.length === CHAT_SOURCES.length
                        ? []
                        : CHAT_SOURCES.map((item) => item.id)
                    );
                  }}
                />
                All sources
              </label>
              {CHAT_SOURCES.map((option) => (
                <label key={option.id} className="flex items-center gap-2 font-sans text-sm">
                  <input
                    type="checkbox"
                    className="size-4 accent-foreground"
                    checked={sources.includes(option.id)}
                    onChange={() => {
                      setSources((current) =>
                        current.includes(option.id)
                          ? current.filter((id) => id !== option.id)
                          : [...current, option.id]
                      );
                    }}
                  />
                  {option.label}
                </label>
              ))}
            </div>
          </fieldset>
        </div>

        <div
          id={liveId}
          ref={scrollerRef}
          className="civic-chat-thread min-h-0 flex-1 space-y-4 overflow-y-auto overscroll-contain px-3 py-4"
          aria-live="polite"
          aria-relevant="additions"
        >
          {messages.length === 0 && !pending ? (
            <article className="civic-chat-bubble civic-chat-bubble-bot mr-auto max-w-[85%] px-4 py-3">
              <p className="font-sans text-xs font-semibold uppercase tracking-[0.14em] text-brand">
                FRJ1
              </p>
              <p className="nyt-dek mt-2 text-base">
                Ask about votes, budgets, or agenda items.
              </p>
            </article>
          ) : null}

          {messages.map((message, index) => (
            <article
              key={`${message.role}-${index}`}
              className={cn(
                "civic-chat-bubble max-w-[85%] px-4 py-3",
                message.role === "user"
                  ? "civic-chat-bubble-user ml-auto"
                  : "civic-chat-bubble-bot mr-auto"
              )}
            >
              <p
                className={cn(
                  "font-sans text-xs font-semibold uppercase tracking-[0.14em]",
                  message.role === "user" ? "text-muted-foreground" : "text-brand"
                )}
              >
                {message.role === "user" ? "You" : "FRJ1"}
              </p>
              {message.role === "assistant" ? (
                <ChatAnswer
                  text={message.text}
                  hits={message.items}
                  question={
                    index > 0 && messages[index - 1]?.role === "user"
                      ? messages[index - 1].text
                      : ""
                  }
                />
              ) : (
                <p className="nyt-dek mt-2 whitespace-pre-wrap text-base">{message.text}</p>
              )}
            </article>
          ))}

          {pending ? (
            <article className="civic-chat-bubble civic-chat-bubble-bot mr-auto max-w-[85%] px-4 py-3" aria-busy="true">
              <p className="font-sans text-xs font-semibold uppercase tracking-[0.14em] text-brand">
                FRJ1
              </p>
              <p className="frj1-thinking nyt-dek mt-2 text-base text-muted-foreground" aria-label="FRJ1 is thinking">
                <span aria-hidden>.</span>
                <span aria-hidden>.</span>
                <span aria-hidden>.</span>
              </p>
            </article>
          ) : null}

          {error ? (
            <Alert variant="destructive" className="rounded-none border-2 border-destructive">
              <AlertTitle>Chat unavailable</AlertTitle>
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          ) : null}
        </div>

        <form
          action="/api/chat"
          method="POST"
          onSubmit={onSubmit}
          className="civic-chat-composer mb-[50px] flex shrink-0 items-end gap-2 px-3 py-3 sm:mb-0"
        >
          <label htmlFor={fieldId} className="sr-only">
            Message
          </label>
          <textarea
            id={fieldId}
            name="q"
            required
            rows={1}
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            onKeyDown={onComposerKeyDown}
            placeholder="Message FRJ1"
            enterKeyHint="send"
            className="civic-chat-control min-h-12 max-h-[10lh] field-sizing-content content-center flex-1 resize-none px-3 py-2 text-base outline-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand"
          />
          <Button
            type="submit"
            disabled={pending || sources.length === 0}
            className="h-12 min-w-20 rounded-none border-2 border-chrome px-4 font-sans text-sm font-semibold uppercase tracking-[0.14em] shadow-[2px_2px_0_0_var(--chrome)]"
          >
            Send
          </Button>
        </form>
          </>
        ) : null}
      </div>
      <dialog
        ref={deleteDialogRef}
        closedBy="any"
        aria-labelledby={deleteTitleId}
        onClose={onDeleteDialogClose}
        onClick={onDeleteDialogClick}
        className="civic-chat-delete m-auto w-[min(24rem,calc(100vw-1.5rem))] border-2 border-chrome bg-background p-0 text-foreground backdrop:bg-black/40"
      >
        <div className="px-4 py-3">
          <h2 id={deleteTitleId} className="font-sans text-sm font-semibold uppercase tracking-[0.14em]">
            Delete this chat?
          </h2>
          <p className="nyt-dek mt-2 text-base">{current.title}</p>
        </div>
        <form method="dialog" className="flex justify-end gap-2 border-t border-chrome px-4 py-3">
          <Button
            type="submit"
            value=""
            variant="outline"
            className="h-10 rounded-none px-3 font-sans text-xs font-semibold uppercase tracking-[0.14em]"
          >
            Cancel
          </Button>
          <Button
            type="submit"
            value="delete"
            variant="destructive"
            className="h-10 rounded-none px-3 font-sans text-xs font-semibold uppercase tracking-[0.14em]"
          >
            Delete
          </Button>
        </form>
      </dialog>
      <ArticleReader
        slug={articleSlug}
        query={articleQuery}
        onClose={() => setArticleSlug(null)}
      />
    </div>
  );
}
