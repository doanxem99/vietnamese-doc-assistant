"use client";

import Link from "next/link";
import { useState } from "react";

import { login, signup, type User } from "@/lib/api";

type Mode = "login" | "signup";

type Props = {
  onAuthenticated: (user: User) => void;
};

export function AuthForm({ onAuthenticated }: Props) {
  const [mode, setMode] = useState<Mode>("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const switchMode = (nextMode: Mode) => {
    if (nextMode !== mode) {
      setMode(nextMode);
      setError(null);
    }
  };

  const handleSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const trimmedEmail = email.trim();
    if (!trimmedEmail || !password) {
      setError("Vui lòng nhập email và mật khẩu.");
      return;
    }
    setPending(true);
    setError(null);
    try {
      const user =
        mode === "signup"
          ? await signup(trimmedEmail, password)
          : await login(trimmedEmail, password);
      onAuthenticated(user);
    } catch (caught: unknown) {
      setError(
        caught instanceof Error
          ? caught.message
          : "Không thể đăng nhập. Vui lòng thử lại.",
      );
    } finally {
      setPending(false);
    }
  };

  const submitLabel = mode === "signup" ? "Tạo tài khoản" : "Đăng nhập";
  const pendingLabel =
    mode === "signup" ? "Đang tạo tài khoản..." : "Đang đăng nhập...";

  return (
    <div className="w-full max-w-sm">
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
        <h1 className="text-lg font-semibold text-ink">Trợ lý tài liệu</h1>
        <Link
          href="/privacy"
          className="inline-flex min-h-8 items-center text-xs font-medium text-accent-strong underline underline-offset-2 hover:text-ink"
        >
          Chính sách dữ liệu
        </Link>
      </div>
      <p className="mt-1.5 text-xs leading-relaxed text-muted">
        Đăng nhập để lưu lịch sử hỏi đáp và quản lý dữ liệu của bạn.
      </p>

      <section
        aria-label="Đăng nhập hoặc tạo tài khoản"
        className="mt-4 rounded-md border border-line bg-surface p-4"
      >
        <div
          role="group"
          aria-label="Chọn hình thức đăng nhập"
          className="grid grid-cols-2 gap-1 rounded-md bg-surface-muted p-1"
        >
          <button
            type="button"
            aria-pressed={mode === "login"}
            className={`min-h-9 rounded-md px-2 text-xs font-semibold ${
              mode === "login"
                ? "bg-surface text-ink"
                : "text-muted hover:text-ink"
            }`}
            onClick={() => switchMode("login")}
          >
            Đăng nhập
          </button>
          <button
            type="button"
            aria-pressed={mode === "signup"}
            className={`min-h-9 rounded-md px-2 text-xs font-semibold ${
              mode === "signup"
                ? "bg-surface text-ink"
                : "text-muted hover:text-ink"
            }`}
            onClick={() => switchMode("signup")}
          >
            Đăng ký
          </button>
        </div>

        <form className="mt-4 space-y-3" onSubmit={handleSubmit}>
          <label className="block text-xs font-medium text-muted">
            Email
            <input
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              placeholder="ten@doanhnghiep.vn"
              disabled={pending}
              className="mt-1 min-h-11 w-full rounded-md border border-line bg-surface px-3 text-sm text-ink placeholder:text-muted disabled:opacity-50"
            />
          </label>
          <label className="block text-xs font-medium text-muted">
            Mật khẩu
            <input
              type="password"
              autoComplete={
                mode === "signup" ? "new-password" : "current-password"
              }
              required
              minLength={mode === "signup" ? 8 : undefined}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              disabled={pending}
              className="mt-1 min-h-11 w-full rounded-md border border-line bg-surface px-3 text-sm text-ink disabled:opacity-50"
            />
          </label>
          {mode === "signup" ? (
            <p className="text-[11px] text-muted">
              Mật khẩu cần ít nhất 8 ký tự.
            </p>
          ) : null}
          {error ? (
            <p
              role="alert"
              className="rounded-md bg-danger-bg px-2.5 py-2 text-xs text-danger-ink"
            >
              {error}
            </p>
          ) : null}
          <button
            type="submit"
            disabled={pending}
            className="min-h-11 w-full rounded-md bg-accent px-4 text-sm font-semibold text-on-accent hover:bg-accent-strong disabled:cursor-not-allowed disabled:opacity-50"
          >
            {pending ? pendingLabel : submitLabel}
          </button>
        </form>
      </section>
    </div>
  );
}
