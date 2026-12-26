"use client";

import { useEffect, useState } from "react";

import { ApiError, getMe, type User } from "./api";

export function useCurrentUser() {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [unauthorized, setUnauthorized] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const onUnauthorized = () => {
      setUser(null);
      setUnauthorized(true);
    };
    window.addEventListener("vda:unauthorized", onUnauthorized);
    getMe()
      .then((current) => {
        if (!cancelled) {
          setUser(current);
          setUnauthorized(false);
        }
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          if (error instanceof ApiError && error.status === 401) {
            setUser(null);
            setUnauthorized(true);
          }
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

  return { user, setUser, loading, unauthorized };
}
