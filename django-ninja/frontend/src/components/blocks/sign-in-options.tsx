import { useEffect, useRef, useState } from "react";

import {
  AUTH_PROVIDERS,
  accountLabel,
  fetchAuthMe,
  fetchAuthProviders,
  providerStartHref,
  signOut,
  type AuthMe,
  type AuthProviders,
} from "@/lib/auth";
import {
  requestEmailCode,
  verifyEmailCode,
  getCsrfToken,
} from "@/lib/email-auth";

type SignInOptionsProps = {
  error?: string;
  next?: string;
};

function StaffLoginDialog({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [csrf, setCsrf] = useState("");
  const [loadError, setLoadError] = useState("");

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    setCsrf("");
    setLoadError("");
    fetch("/admin/login/", { credentials: "same-origin" })
      .then((response) => response.text())
      .then((html) => {
        const match = html.match(/name="csrfmiddlewaretoken" value="([^"]+)"/);
        if (cancelled) return;
        if (match) setCsrf(match[1]);
        else setLoadError("The staff sign-in form could not be opened.");
      })
      .catch(() => {
        if (!cancelled) setLoadError("The staff sign-in form could not be opened.");
      });
    return () => {
      cancelled = true;
    };
  }, [open]);

  return (
    <dialog
      ref={dialogRef}
      className="m-auto w-[min(24rem,calc(100vw-2rem))] border border-chrome bg-background p-6 text-foreground backdrop:bg-black/50"
      onClose={onClose}
      onClick={(event) => {
        if (event.target === dialogRef.current) onClose();
      }}
    >
      <form method="post" action="/admin/login/" className="flex flex-col gap-3">
        <h2 className="font-sans text-sm font-semibold uppercase tracking-[0.14em]">
          Staff sign in
        </h2>
        <p className="font-serif text-base text-muted-foreground">
          Use the email or username and password for your staff account.
        </p>
        {loadError ? (
          <p className="font-serif text-base text-destructive" role="alert">
            {loadError}
          </p>
        ) : null}
        <input type="hidden" name="csrfmiddlewaretoken" value={csrf} />
        <input type="hidden" name="next" value="/admin/" />
        <label className="font-sans text-sm font-semibold uppercase tracking-[0.14em]">
          Username or email
          <input
            name="username"
            type="text"
            required
            autoComplete="username"
            autoFocus
            className="mt-2 w-full border border-gray-300 px-4 py-2 font-serif font-normal normal-case tracking-normal"
          />
        </label>
        <label className="font-sans text-sm font-semibold uppercase tracking-[0.14em]">
          Password
          <input
            name="password"
            type="password"
            required
            autoComplete="current-password"
            className="mt-2 w-full border border-gray-300 px-4 py-2 font-serif font-normal normal-case tracking-normal"
          />
        </label>
        <button
          type="submit"
          disabled={!csrf}
          className="hard-shadow mt-2 flex h-12 w-full items-center justify-center font-sans text-sm font-semibold uppercase tracking-[0.14em] disabled:opacity-50"
        >
          Sign in
        </button>
        <button
          type="button"
          className="font-serif text-sm underline"
          onClick={onClose}
        >
          Cancel
        </button>
      </form>
    </dialog>
  );
}

const ERRORS: Record<string, string> = {
  denied: "Sign-in was cancelled. Try again when you are ready.",
  oauth: "That sign-in option is not available yet, or the provider sent us back empty-handed.",
};

export function SignInOptions({ error = "", next = "" }: SignInOptionsProps) {
  const [me, setMe] = useState<AuthMe | null>(null);
  const [providers, setProviders] = useState<AuthProviders | null>(null);
  const [busy, setBusy] = useState(false);
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [step, setStep] = useState<"email" | "code">("email");
  const [errorMsg, setErrorMsg] = useState("");
  const [staffOpen, setStaffOpen] = useState(false);
  const [justSignedIn, setJustSignedIn] = useState(false);

  useEffect(() => {
    let cancelled = false;
    Promise.all([fetchAuthMe(), fetchAuthProviders()])
      .then(([account, flags]) => {
        if (!cancelled) {
          setMe(account);
          setProviders(flags);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setProviders({
            github: false,
            google: false,
            apple: false,
            facebook: false,
          });
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  async function onSignOut() {
    setBusy(true);
    try {
      await signOut();
      window.location.assign("/");
    } catch {
      setBusy(false);
    }
  }

  async function onRequestCode(e: React.FormEvent) {
    e.preventDefault();
    setErrorMsg("");
    setBusy(true);

    try {
      await requestEmailCode(email);
      setStep("code");
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Failed to send code. Try again."
      );
    } finally {
      setBusy(false);
    }
  }

  async function onVerifyCode(e: React.FormEvent) {
    e.preventDefault();
    setErrorMsg("");
    setBusy(true);

    try {
      await verifyEmailCode(email, code);
      setMe(await fetchAuthMe());
      setJustSignedIn(true);
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Invalid or expired code."
      );
    } finally {
      setBusy(false);
    }
  }

  const staffLogin = (
    <>
      <p className="mt-8 text-center">
        <button
          type="button"
          className="font-serif text-sm text-muted-foreground underline hover:text-foreground"
          onClick={() => setStaffOpen(true)}
        >
          Staff sign in
        </button>
      </p>
      <StaffLoginDialog open={staffOpen} onClose={() => setStaffOpen(false)} />
    </>
  );

  if (me?.authenticated) {
    const who = me.display_name || me.email || accountLabel(me);
    const continueHref =
      next.startsWith("/") && !next.startsWith("//") ? next : "/";
    return (
      <div className="mt-8">
        <p className="nyt-dek text-lg" role="status">
          {justSignedIn
            ? `That code worked. You're signed in as ${who}.`
            : `Signed in as ${who}.`}
        </p>
        <p className="mt-3 font-serif text-base text-muted-foreground">
          Stay on this page, or go back to reading when you want.
        </p>
        <div className="mt-6 flex flex-col items-start gap-3">
          <a
            href={continueHref}
            className="hard-shadow inline-flex h-12 items-center justify-center px-5 font-sans text-sm font-semibold uppercase tracking-[0.14em]"
          >
            {continueHref === "/" ? "Back to the paper" : "Continue"}
          </a>
          <button
            type="button"
            className="font-serif text-sm text-muted-foreground underline hover:text-foreground"
            disabled={busy}
            onClick={onSignOut}
          >
            Sign out
          </button>
        </div>
        {staffLogin}
      </div>
    );
  }

  return (
    <div className="mt-8">
      {error && ERRORS[error] ? (
        <p className="mb-6 font-serif text-base text-destructive" role="alert">
          {ERRORS[error]}
        </p>
      ) : null}
      {errorMsg ? (
        <p className="mb-6 font-serif text-base text-destructive" role="alert">
          {errorMsg}
        </p>
      ) : null}

      {step === "email" ? (
        <form onSubmit={onRequestCode} className="mb-6">
          <label className="mb-2 block font-sans text-sm font-semibold uppercase tracking-[0.14em]">
            Email
          </label>
          <input
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
            className="mb-3 w-full border border-gray-300 px-4 py-2 font-serif"
            placeholder="you@example.com"
            disabled={busy}
          />
          <button
            type="submit"
            disabled={busy}
            className="hard-shadow flex h-12 w-full items-center justify-center font-sans text-sm font-semibold uppercase tracking-[0.14em]"
          >
            {busy ? "Sending..." : "Email me a code"}
          </button>
        </form>
      ) : (
        <form onSubmit={onVerifyCode} className="mb-6">
          <p className="mb-3 font-serif text-base">
            Check your email for a code (expires in 3 minutes).
          </p>
          <label className="mb-2 block font-sans text-sm font-semibold uppercase tracking-[0.14em]">
            Code
          </label>
          <input
            type="text"
            value={code}
            onChange={(e) => setCode(e.target.value)}
            required
            className="mb-3 w-full border border-gray-300 px-4 py-2 font-mono text-lg"
            placeholder="123456"
            disabled={busy}
            autoComplete="one-time-code"
          />
          <button
            type="submit"
            disabled={busy}
            className="hard-shadow mb-3 flex h-12 w-full items-center justify-center font-sans text-sm font-semibold uppercase tracking-[0.14em]"
          >
            {busy ? "Verifying..." : "Verify code"}
          </button>
          <button
            type="button"
            onClick={() => {
              setStep("email");
              setCode("");
              setErrorMsg("");
            }}
            className="font-serif text-sm underline"
            disabled={busy}
          >
            Use a different email
          </button>
        </form>
      )}

      <div className="mb-4 flex items-center gap-3">
        <div className="flex-1 border-t border-gray-300" />
        <span className="font-sans text-xs uppercase tracking-wider text-muted-foreground">
          Or continue with
        </span>
        <div className="flex-1 border-t border-gray-300" />
      </div>

      <ul className="flex flex-col gap-3">
        {AUTH_PROVIDERS.map((provider) => {
          const ready = providers?.[provider.id] ?? false;
          const href = next
            ? `${providerStartHref(provider.id)}&next=${encodeURIComponent(next)}`
            : providerStartHref(provider.id);
          return (
            <li key={provider.id}>
              {ready ? (
                <a
                  href={href}
                  className="hard-shadow flex h-12 w-full items-center justify-center font-sans text-sm font-semibold uppercase tracking-[0.14em]"
                >
                  {provider.label}
                </a>
              ) : (
                <span className="hard-shadow flex h-12 w-full items-center justify-center font-sans text-sm font-semibold uppercase tracking-[0.14em] opacity-50">
                  {provider.label}
                </span>
              )}
            </li>
          );
        })}
      </ul>
      {providers && AUTH_PROVIDERS.every((provider) => !providers[provider.id]) ? (
        <p className="mt-6 font-serif text-base text-muted-foreground">
          The site owner still needs to turn on GitHub and Google in the server settings.
        </p>
      ) : null}

      {staffLogin}
    </div>
  );
}
