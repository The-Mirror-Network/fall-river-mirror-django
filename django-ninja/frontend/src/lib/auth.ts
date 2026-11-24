export type AuthProviders = {
  github: boolean;
  google: boolean;
  apple: boolean;
  facebook: boolean;
};

export type AuthMe = {
  authenticated: boolean;
  email: string;
  display_name: string;
  provider: string;
};

export const AUTH_PROVIDERS = [
  { id: "github" as const, label: "Continue with GitHub" },
  { id: "google" as const, label: "Continue with Google" },
  { id: "apple" as const, label: "Continue with Apple" },
  { id: "facebook" as const, label: "Continue with Facebook" },
];

export async function fetchAuthProviders(): Promise<AuthProviders> {
  const res = await fetch("/api/auth/providers");
  if (!res.ok) {
    throw new Error("Could not load sign-in options.");
  }
  return res.json();
}

export async function fetchAuthMe(): Promise<AuthMe> {
  const res = await fetch("/api/auth/me");
  if (!res.ok) {
    throw new Error("Could not load account.");
  }
  return res.json();
}

export async function signOut(): Promise<void> {
  const res = await fetch("/api/auth/logout", { method: "POST" });
  if (!res.ok) {
    throw new Error("Could not sign out.");
  }
}

export function providerStartHref(provider: string, next = "/"): string {
  const params = new URLSearchParams({ next });
  return `/api/auth/${provider}/start?${params}`;
}

export function accountLabel(me: AuthMe | null): string {
  if (!me?.authenticated) {
    return "Sign in / Sign up";
  }
  const raw = (me.display_name || me.email || "Account").trim();
  const short = raw.includes("@") ? raw.split("@", 1)[0] : raw;
  return short.slice(0, 18) || "Account";
}
