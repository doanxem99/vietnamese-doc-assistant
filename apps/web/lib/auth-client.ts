"use client";

import { useEffect, useState } from "react";

import { getMe, type User } from "./api";

export function useCurrentUser() {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    const onUnauthorized = () => {
      setUser(null);
    };
    window.addEventListener("vda:unauthorized", onUnauthorized);
    getMe()
      .then((current) => {
        if (!cancelled) {
          setUser(current);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setUser(null);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
      window.removeEventListener("vda:unauthorized", onUnauthorized);
    };
  }, []);

  return { user, setUser, loading };
}
