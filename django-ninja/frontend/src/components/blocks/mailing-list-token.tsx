import { useEffect, useState } from "react";

type MailingListTokenProps = {
  action: "confirm" | "unsubscribe";
};

function tokenFromLocation(): string {
  if (typeof window === "undefined") return "";
  return new URLSearchParams(window.location.search).get("token")?.trim() ?? "";
}

export function MailingListToken({ action }: MailingListTokenProps) {
  const [message, setMessage] = useState("Checking that link.");
  const [error, setError] = useState("");

  useEffect(() => {
    const token = tokenFromLocation();
    if (!token) {
      setMessage("");
      setError("That link is missing a token.");
      return;
    }
    let cancelled = false;
    const path = action === "confirm" ? "/api/mailing-list/confirm" : "/api/mailing-list/unsubscribe";
    fetch(path, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({ token }),
    })
      .then(async (response) => {
        const body = (await response.json()) as { detail?: string };
        if (cancelled) return;
        if (!response.ok) {
          setMessage("");
          setError(body.detail || "That link is no longer valid.");
          return;
        }
        setMessage(
          action === "confirm"
            ? "You're on the weekly list."
            : "You're off the weekly list. The account stays."
        );
      })
      .catch(() => {
        if (!cancelled) {
          setMessage("");
          setError("That link could not be opened.");
        }
      });
    return () => {
      cancelled = true;
    };
  }, [action]);

  return (
    <>
      {message ? <p className="nyt-dek mt-5 text-lg">{message}</p> : null}
      {error ? (
        <p className="nyt-dek mt-5 text-lg text-destructive" role="alert">
          {error}
        </p>
      ) : null}
    </>
  );
}
