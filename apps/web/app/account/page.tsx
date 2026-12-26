"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { deleteAccount, logout } from "@/lib/api";
import { useCurrentUser } from "@/lib/auth-client";

export default function AccountPage() {
  const router = useRouter();
  const { user, setUser, loading, unauthorized } = useCurrentUser();
  const [busy, setBusy] = useState<"logout" | "delete" | null>(null);
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!loading && !user && unauthorized) {
      router.replace("/login");
    }
  }, [loading, unauthorized, user, router]);

  const handleLogout = async () => {
    if (busy) {
      return;
    }
    setBusy("logout");
    setError(null);
    try {
      await logout();
      setUser(null);
      router.replace("/login");
    } catch (caught: unknown) {
      setError(
        caught instanceof Error
          ? caught.message
          : "Không thể đăng xuất. Vui lòng thử lại.",
      );
      setBusy(null);
    }
  };

  const handleDelete = async () => {
    if (busy) {
      return;
    }
    setBusy("delete");
    setError(null);
    try {
      await deleteAccount();
      setUser(null);
      router.replace("/login");
    } catch (caught: unknown) {
      setError(
        caught instanceof Error
          ? caught.message
          : "Không thể xóa dữ liệu. Vui lòng thử lại.",
      );
      setBusy(null);
    }
  };

  if (loading || !user) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-bg px-4 py-6">
        <p className="text-sm text-muted" role="status">
          Đang kiểm tra đăng nhập...
        </p>
      </main>
    );
  }

  return (
    <main className="min-h-screen bg-bg px-4 py-6">
      <div className="mx-auto w-full max-w-2xl">
        <header className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 border-b border-line pb-3">
          <h1 className="text-base font-semibold text-ink">Tài khoản</h1>
          <nav aria-label="Tài khoản" className="flex items-center gap-2">
            <Link
              href="/"
              className="inline-flex min-h-8 items-center text-xs font-medium text-accent-strong underline underline-offset-2 hover:text-ink"
            >
              Về trang làm việc
            </Link>
            <button
              type="button"
              disabled={busy !== null}
              onClick={() => void handleLogout()}
              className="min-h-8 rounded-md border border-line bg-surface px-2 text-xs font-semibold text-ink hover:bg-surface-muted disabled:cursor-not-allowed disabled:opacity-50"
            >
              {busy === "logout" ? "Đang đăng xuất..." : "Đăng xuất"}
            </button>
          </nav>
        </header>

        {error ? (
          <p
            role="alert"
            className="mt-4 rounded-md bg-danger-bg px-3 py-2 text-sm text-danger-ink"
          >
            {error}
          </p>
        ) : null}

        <section className="mt-4 rounded-md border border-line bg-surface p-4">
          <h2 className="text-sm font-semibold text-ink">Đăng nhập</h2>
          <p className="mt-1.5 text-sm text-ink">{user.email}</p>
          <p className="mt-1 text-xs text-muted">
            Phiên đăng nhập được lưu bằng cookie bảo mật và hết hạn sau 7 ngày.
          </p>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <Link
              href="/privacy"
              className="inline-flex min-h-11 items-center rounded-md border border-line bg-surface px-3 text-sm font-semibold text-ink hover:bg-surface-muted"
            >
              Chính sách dữ liệu
            </Link>
          </div>
        </section>

        <section className="mt-4 rounded-md border border-line bg-surface p-4">
          <h2 className="text-sm font-semibold text-ink">
            Xóa toàn bộ dữ liệu
          </h2>
          <p className="mt-1.5 max-w-prose text-sm leading-relaxed text-muted">
            Thao tác này xóa tài khoản, các không gian làm việc, tệp đã tải lên,
            đoạn văn và embedding, hội thoại, phản hồi, nhật ký chạy và tệp đầu
            ra do bạn tạo khỏi cơ sở dữ liệu và ổ đĩa ngay. Bản sao lưu tự động
            trên máy chủ (cơ sở dữ liệu và tệp) vẫn được giữ tối đa 14 ngày theo
            chính sách lưu trữ; nếu khôi phục bản sao lưu, hãy xóa lại tài khoản
            này. Không thể hoàn tác thao tác xóa trực tiếp.
          </p>
          {!confirmingDelete ? (
            <button
              type="button"
              disabled={busy !== null}
              onClick={() => {
                setError(null);
                setConfirmingDelete(true);
              }}
              className="mt-3 min-h-11 rounded-md border border-danger-ink px-3 text-sm font-semibold text-danger-ink hover:bg-danger-bg disabled:cursor-not-allowed disabled:opacity-50"
            >
              Xóa toàn bộ dữ liệu
            </button>
          ) : (
            <div className="mt-3 rounded-md border border-danger-ink/40 bg-danger-bg p-3 text-danger-ink">
              <p className="text-sm font-semibold">Xác nhận xóa tài khoản?</p>
              <p className="mt-1 text-xs leading-relaxed">
                Dữ liệu trực tiếp của bạn sẽ bị xóa khỏi cơ sở dữ liệu và ổ đĩa
                ngay khi bạn xác nhận. Bản sao lưu tự động được giữ tối đa 14
                ngày; nếu khôi phục bản sao lưu, hãy xóa lại tài khoản này.
              </p>
              <div className="mt-3 flex flex-wrap gap-2">
                <button
                  type="button"
                  disabled={busy !== null}
                  onClick={() => void handleDelete()}
                  className="min-h-11 rounded-md bg-danger-ink px-3 text-sm font-semibold text-surface hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {busy === "delete" ? "Đang xóa..." : "Xác nhận xóa"}
                </button>
                <button
                  type="button"
                  disabled={busy !== null}
                  onClick={() => setConfirmingDelete(false)}
                  className="min-h-11 rounded-md border border-line bg-surface px-3 text-sm font-semibold text-ink hover:bg-surface-muted disabled:cursor-not-allowed disabled:opacity-50"
                >
                  Hủy
                </button>
              </div>
            </div>
          )}
        </section>
      </div>
    </main>
  );
}
