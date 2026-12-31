import { useState, type FormEvent } from "react";

export function MailingListForm() {
  const [email, setEmail] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending) return;
    setPending(true);
    setMessage("");
    setError("");
    try {
      const response = await fetch("/api/mailing-list/join", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ email }),
      });
      const body = (await response.json()) as { status?: string; detail?: string };
      if (!response.ok) {
        setError(body.detail || "That email could not be added.");
        return;
      }
      if (body.status === "already") {
        setMessage("That email is already on the list.");
        return;
      }
      setMessage("Check that inbox for a confirm link.");
      setEmail("");
    } catch {
      setError("That email could not be added.");
    } finally {
      setPending(false);
    }
  }

  return (
    <form onSubmit={onSubmit} className="mt-6 flex flex-col gap-3">
      <label className="font-sans text-sm font-semibold uppercase tracking-[0.14em]">
        Email
        <input
          type="email"
          required
          autoComplete="email"
          value={email}
          onChange={(event) => setEmail(event.target.value)}
          className="mt-2 w-full border border-gray-300 px-4 py-2 font-serif font-normal normal-case tracking-normal"
        />
      </label>
      {error ? (
        <p className="font-serif text-base text-destructive" role="alert">
          {error}
        </p>
      ) : null}
      {message ? <p className="font-serif text-base">{message}</p> : null}
      <button
        type="submit"
        disabled={pending}
        className="hard-shadow mt-2 flex h-12 w-full items-center justify-center font-sans text-sm font-semibold uppercase tracking-[0.14em] disabled:opacity-50"
      >
        Join the list
      </button>
    </form>
  );
}
