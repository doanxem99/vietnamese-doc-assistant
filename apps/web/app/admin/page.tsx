"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import {
  getAdminEvaluationRuns,
  type EvaluationDashboard,
  type EvaluationRunSummary,
} from "@/lib/api";
import { useCurrentUser } from "@/lib/auth-client";

function formatPercent(value: number): string {
  return value.toLocaleString("vi-VN", {
    style: "percent",
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  });
}

function formatTokens(value: number): string {
  return value.toLocaleString("vi-VN", {
    maximumFractionDigits: 1,
  });
}

function formatSeconds(value: number): string {
  return `${value.toLocaleString("vi-VN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })} giây`;
}

function formatDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return date.toLocaleString("vi-VN", {
    dateStyle: "short",
    timeStyle: "short",
  });
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="mt-0.5 text-sm font-semibold text-ink tabular-nums">
        {value}
      </dd>
    </div>
  );
}

function MetricsGrid({
  run,
}: {
  run: Pick<
    EvaluationRunSummary,
    | "accuracy"
    | "citation_correctness"
    | "refusal_accuracy"
    | "stability"
    | "average_tokens_per_question"
    | "median_latency_seconds"
  >;
}) {
  return (
    <dl className="grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-3 lg:grid-cols-6">
      <Metric label="Độ chính xác" value={formatPercent(run.accuracy)} />
      <Metric
        label="Trích dẫn"
        value={formatPercent(run.citation_correctness)}
      />
      <Metric label="Từ chối" value={formatPercent(run.refusal_accuracy)} />
      <Metric label="Ổn định" value={formatPercent(run.stability)} />
      <Metric
        label="Chi phí"
        value={`${formatTokens(run.average_tokens_per_question)} token/câu`}
      />
      <Metric
        label="Độ trễ"
        value={formatSeconds(run.median_latency_seconds)}
      />
    </dl>
  );
}

export default function AdminPage() {
  const router = useRouter();
  const { user, loading: authLoading, unauthorized } = useCurrentUser();
  const [dashboard, setDashboard] = useState<EvaluationDashboard | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    if (!authLoading && !user && unauthorized) {
      router.replace("/login");
    }
  }, [authLoading, unauthorized, user, router]);

  useEffect(() => {
    if (!user?.is_admin) {
      return;
    }
    let cancelled = false;
    getAdminEvaluationRuns()
      .then((data) => {
        if (!cancelled) {
          setDashboard(data);
        }
      })
      .catch((caught: unknown) => {
        if (!cancelled) {
          setError(
            caught instanceof Error
              ? caught.message
              : "Không tải được báo cáo đánh giá.",
          );
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [user, reloadKey]);

  if (authLoading || !user) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-bg px-4 py-6">
        <p className="text-sm text-muted" role="status">
          Đang kiểm tra đăng nhập...
        </p>
      </main>
    );
  }

  if (!user.is_admin) {
    return (
      <main className="min-h-screen bg-bg px-4 py-6">
        <div className="mx-auto w-full max-w-2xl">
          <header className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 border-b border-line pb-3">
            <h1 className="text-base font-semibold text-ink">
              Quản trị đánh giá
            </h1>
            <Link
              href="/"
              className="inline-flex min-h-8 items-center text-xs font-medium text-accent-strong underline underline-offset-2 hover:text-ink"
            >
              Về trang làm việc
            </Link>
          </header>
          <section className="mt-4 rounded-md border border-line bg-surface p-4">
            <h2 className="text-sm font-semibold text-ink">
              Không có quyền truy cập
            </h2>
            <p className="mt-1 max-w-prose text-sm leading-relaxed text-muted">
              Trang quản trị chỉ dành cho tài khoản quản trị viên. Tài khoản
              hiện tại không có quyền xem báo cáo đánh giá.
            </p>
            <Link
              href="/"
              className="mt-3 inline-flex min-h-11 items-center rounded-md bg-accent px-3 text-sm font-semibold text-on-accent hover:bg-accent-strong"
            >
              Về trang làm việc
            </Link>
          </section>
        </div>
      </main>
    );
  }

  return (
    <main className="min-h-screen bg-bg px-4 py-6">
      <div className="mx-auto w-full max-w-5xl">
        <header className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 border-b border-line pb-3">
          <div>
            <h1 className="text-base font-semibold text-ink">
              Quản trị đánh giá
            </h1>
            <p className="mt-0.5 text-xs text-muted">
              So sánh độ chính xác, trích dẫn, ổn định và chi phí qua các lần
              đánh giá.
            </p>
          </div>
          <nav
            aria-label="Điều hướng"
            className="flex flex-wrap items-center gap-3 text-xs font-medium"
          >
            <Link
              href="/"
              className="inline-flex min-h-8 items-center text-accent-strong underline underline-offset-2 hover:text-ink"
            >
              Về trang làm việc
            </Link>
            <Link
              href="/account"
              className="inline-flex min-h-8 items-center text-accent-strong underline underline-offset-2 hover:text-ink"
            >
              Tài khoản
            </Link>
          </nav>
        </header>

        {loading ? (
          <p className="mt-4 text-sm text-muted" role="status">
            Đang tải báo cáo đánh giá...
          </p>
        ) : error ? (
          <div
            role="alert"
            className="mt-4 rounded-md bg-danger-bg px-3 py-2 text-sm text-danger-ink"
          >
            <p>{error}</p>
            <button
              type="button"
              className="mt-2 min-h-8 rounded-md border border-danger-ink px-2 text-xs font-semibold hover:bg-surface"
              onClick={() => {
                setLoading(true);
                setError(null);
                setReloadKey((current) => current + 1);
              }}
            >
              Thử lại
            </button>
          </div>
        ) : dashboard && dashboard.run_count === 0 ? (
          <section className="mt-4 rounded-md border border-line bg-surface p-4">
            <h2 className="text-sm font-semibold text-ink">
              Chưa có báo cáo đánh giá
            </h2>
            <p className="mt-1 max-w-prose text-sm leading-relaxed text-muted">
              Các báo cáo JSON trong thư mục đánh giá sẽ xuất hiện ở đây sau khi
              chạy <code>python -m evals.run</code>.
            </p>
          </section>
        ) : dashboard ? (
          <>
            {dashboard.averages ? (
              <section
                aria-label="Tóm tắt đánh giá"
                className="mt-4 rounded-md border border-line bg-surface p-4"
              >
                <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
                  <h2 className="text-sm font-semibold text-ink">
                    Trung bình {dashboard.averages.run_count} báo cáo
                  </h2>
                  <span className="text-xs text-muted tabular-nums">
                    {dashboard.run_count} lần đánh giá
                  </span>
                </div>
                <div className="mt-3">
                  <MetricsGrid run={dashboard.averages} />
                </div>
              </section>
            ) : null}

            <section aria-label="Các lần đánh giá" className="mt-4 space-y-3">
              {dashboard.runs.map((run) => (
                <article
                  key={run.run_id}
                  className="rounded-md border border-line bg-surface p-4"
                >
                  <header className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
                    <div className="min-w-0">
                      <h2 className="text-sm font-semibold text-ink">
                        {run.split} · {run.questions} câu ×{" "}
                        {run.runs_per_question} lượt
                      </h2>
                      <p className="mt-0.5 text-xs text-muted tabular-nums">
                        {formatDate(run.generated_at)} · commit{" "}
                        <code>{run.commit}</code> · {run.provider}
                      </p>
                    </div>
                    <span className="text-xs text-muted">{run.run_id}</span>
                  </header>
                  <div className="mt-3">
                    <MetricsGrid run={run} />
                  </div>
                  <p className="mt-3 border-t border-line pt-2 text-xs text-muted tabular-nums">
                    Tổng {formatTokens(run.total_tokens)} token ·{" "}
                    {run.total_cost_usd === null
                      ? "chi phí không rõ"
                      : `${run.total_cost_usd.toLocaleString("vi-VN", {
                          minimumFractionDigits: 4,
                          maximumFractionDigits: 4,
                        })} USD`}
                  </p>
                </article>
              ))}
            </section>
          </>
        ) : (
          <p className="mt-4 text-sm text-muted" role="status">
            Không có dữ liệu đánh giá.
          </p>
        )}
      </div>
    </main>
  );
}
