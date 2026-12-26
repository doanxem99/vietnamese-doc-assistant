"use client";

import { useState } from "react";

type Rating = 1 | -1;

type Props = {
  runId: string;
  initialRating?: Rating;
  initialNote?: string | null;
  onFeedback: (runId: string, rating: Rating, note: string) => Promise<void>;
};

export function AnswerFeedback({
  runId,
  initialRating,
  initialNote,
  onFeedback,
}: Props) {
  const [rating, setRating] = useState<Rating | null>(initialRating ?? null);
  const [note, setNote] = useState(initialNote ?? "");
  const [pending, setPending] = useState(false);
  const [saved, setSaved] = useState(initialRating !== undefined);
  const [error, setError] = useState<string | null>(null);

  const save = async (value: Rating, noteValue: string) => {
    if (pending) {
      return;
    }
    setRating(value);
    setError(null);
    setSaved(false);
    setPending(true);
    try {
      await onFeedback(runId, value, noteValue);
      setSaved(true);
    } catch (caught: unknown) {
      setError(
        caught instanceof Error
          ? caught.message
          : "Không lưu được phản hồi. Vui lòng thử lại.",
      );
    } finally {
      setPending(false);
    }
  };

  const chooseRating = (value: Rating) => {
    if (pending) {
      return;
    }
    if (rating === value && saved) {
      return;
    }
    void save(value, value === -1 ? note : "");
  };

  return (
    <div
      role="group"
      aria-label="Phản hồi câu trả lời"
      className="mt-2 border-t border-line pt-2"
    >
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="text-xs font-medium text-muted">
          Câu trả lời hữu ích?
        </span>
        <button
          type="button"
          aria-label="Đánh giá câu trả lời hữu ích"
          aria-pressed={rating === 1}
          disabled={pending}
          className={`min-h-8 rounded-md border px-2 text-xs font-semibold disabled:cursor-not-allowed disabled:opacity-50 ${
            rating === 1
              ? "border-accent bg-accent-soft text-accent-strong"
              : "border-line bg-surface text-ink hover:bg-surface-muted"
          }`}
          onClick={() => chooseRating(1)}
        >
          Hữu ích
        </button>
        <button
          type="button"
          aria-label="Đánh giá câu trả lời chưa hữu ích"
          aria-pressed={rating === -1}
          disabled={pending}
          className={`min-h-8 rounded-md border px-2 text-xs font-semibold disabled:cursor-not-allowed disabled:opacity-50 ${
            rating === -1
              ? "border-danger-ink bg-danger-bg text-danger-ink"
              : "border-line bg-surface text-ink hover:bg-surface-muted"
          }`}
          onClick={() => chooseRating(-1)}
        >
          Chưa hữu ích
        </button>
        {saved ? (
          <span
            role="status"
            className="text-xs font-medium text-accent-strong"
          >
            Đã lưu phản hồi.
          </span>
        ) : null}
      </div>
      {rating === -1 ? (
        <div className="mt-2 flex flex-col gap-1.5 sm:flex-row">
          <label
            htmlFor={`feedback-note-${runId}`}
            className="min-w-0 flex-1 text-xs font-medium text-muted"
          >
            Ghi chú thêm (không bắt buộc)
            <input
              id={`feedback-note-${runId}`}
              type="text"
              value={note}
              onChange={(event) => {
                setNote(event.target.value);
                setSaved(false);
                setError(null);
              }}
              placeholder="Điều gì còn thiếu hoặc chưa đúng?"
              maxLength={2000}
              disabled={pending}
              className="mt-1 min-h-9 w-full rounded-md border border-line-strong bg-surface px-2 py-1 text-xs text-ink placeholder:text-muted disabled:opacity-50"
            />
          </label>
          <button
            type="button"
            disabled={pending}
            onClick={() => void save(-1, note)}
            className="min-h-9 shrink-0 self-end rounded-md bg-accent px-2.5 text-xs font-semibold text-on-accent hover:bg-accent-strong disabled:cursor-not-allowed disabled:opacity-50 sm:self-end"
          >
            {pending ? "Đang lưu..." : "Lưu ghi chú"}
          </button>
        </div>
      ) : null}
      {error ? (
        <p role="alert" className="mt-1 text-xs text-danger-ink">
          {error}
        </p>
      ) : null}
    </div>
  );
}
