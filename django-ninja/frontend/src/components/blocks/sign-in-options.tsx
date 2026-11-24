import { useEffect, useState } from "react";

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

type SignInOptionsProps = {
  error?: string;
};

const ERRORS: Record<string, string> = {
  denied: "Sign-in was cancelled. Try again when you are ready.",
  oauth: "That sign-in option is not available yet, or the provider sent us back empty-handed.",
};

export function SignInOptions({ error = "" }: SignInOptionsProps) {
  const [me, setMe] = useState<AuthMe | null>(null);
  const [providers, setProviders] = useState<AuthProviders | null>(null);
  const [busy, setBusy] = useState(false);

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

  if (me?.authenticated) {
    return (
      <div className="mt-8">
        <p className="nyt-dek text-lg">
          Signed in as {me.display_name || me.email || accountLabel(me)}.
        </p>
        <button
          type="button"
          className="hard-shadow mt-6 inline-flex h-12 items-center justify-center px-5 font-sans text-sm font-semibold uppercase tracking-[0.14em]"
          disabled={busy}
          onClick={onSignOut}
        >
          Sign out
        </button>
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
      <ul className="flex flex-col gap-3">
        {AUTH_PROVIDERS.map((provider) => {
          const ready = providers?.[provider.id] ?? false;
          return (
            <li key={provider.id}>
              {ready ? (
                <a
                  href={providerStartHref(provider.id)}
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
      {providers && !Object.values(providers).some(Boolean) ? (
        <p className="mt-6 font-serif text-base text-muted-foreground">
          The site owner still needs to turn on GitHub, Google, Apple, and
          Facebook in the server settings.
        </p>
      ) : null}
    </div>
  );
}
