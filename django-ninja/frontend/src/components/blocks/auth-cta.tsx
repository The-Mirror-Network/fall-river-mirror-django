import { useEffect, useState } from "react";

import { accountLabel, fetchAuthMe, type AuthMe } from "@/lib/auth";

export function AuthCta() {
  const [me, setMe] = useState<AuthMe | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetchAuthMe()
      .then((value) => {
        if (!cancelled) {
          setMe(value);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setMe(null);
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <a href="/signin/" className="header-auth-cta">
      {accountLabel(me)}
    </a>
  );
}
