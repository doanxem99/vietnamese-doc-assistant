"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { AuthForm } from "@/components/AuthForm";
import { useCurrentUser } from "@/lib/auth-client";

export default function LoginPage() {
  const router = useRouter();
  const { user, loading } = useCurrentUser();

  useEffect(() => {
    if (!loading && user) {
      router.replace("/");
    }
  }, [loading, user, router]);

  return (
    <main className="flex min-h-screen items-center justify-center bg-bg px-4 py-6">
      {loading || user ? (
        <p className="text-sm text-muted" role="status">
          Đang kiểm tra đăng nhập...
        </p>
      ) : (
        <AuthForm onAuthenticated={() => router.replace("/")} />
      )}
    </main>
  );
}
