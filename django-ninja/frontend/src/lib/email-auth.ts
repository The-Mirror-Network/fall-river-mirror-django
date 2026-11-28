/**
 * Email authentication via django-allauth headless API.
 */

export function getCsrfToken(): string {
  const match = document.cookie.match(/csrftoken=([^;]+)/);
  return match ? match[1] : "";
}

export async function requestEmailCode(email: string): Promise<void> {
  const res = await fetch("/api/_allauth/browser/v1/auth/code/request", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCsrfToken(),
    },
    body: JSON.stringify({ email }),
  });

  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new Error(
      data.errors?.[0]?.message || "Failed to send code. Try again."
    );
  }
}

export async function verifyEmailCode(
  email: string,
  code: string
): Promise<void> {
  const res = await fetch("/api/_allauth/browser/v1/auth/code/confirm", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCsrfToken(),
    },
    body: JSON.stringify({ code }),
  });

  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new Error(
      data.errors?.[0]?.message || "Invalid or expired code. Try again."
    );
  }
}
