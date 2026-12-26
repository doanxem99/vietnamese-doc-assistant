import Link from "next/link";

export default function NotFound() {
  return (
    <main className="flex min-h-screen items-center justify-center bg-bg px-4 py-6">
      <div className="w-full max-w-md rounded-md border border-line bg-surface p-5">
        <svg
          aria-hidden="true"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.5"
          strokeLinecap="round"
          strokeLinejoin="round"
          className="h-7 w-7 text-muted"
        >
          <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" />
          <path d="M14 3v5h5" />
          <path d="M9.5 13.5h5" />
          <path d="M9.5 17h3" />
        </svg>
        <h1 className="mt-3 text-base font-semibold text-ink">
          Không tìm thấy trang
        </h1>
        <p className="mt-1.5 text-sm leading-relaxed text-muted">
          Địa chỉ bạn mở không tồn tại hoặc đã bị thay đổi.
        </p>
        <Link
          href="/"
          className="mt-4 inline-flex min-h-11 items-center rounded-md bg-accent px-3 text-sm font-semibold text-on-accent hover:bg-accent-strong"
        >
          Về trang làm việc
        </Link>
      </div>
    </main>
  );
}
