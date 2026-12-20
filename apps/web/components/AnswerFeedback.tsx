"use client";

import { useState } from "react";

type Rating = 1 | -1;

type Props = {
  runId: string;
  onFeedback: (runId: string, rating: Rating, note: string) => Promise<void>;
};

export function AnswerFeedback({ runId, onFeedback }: Props) {
  const [rating, setRating] = useState<Rating | null>(null);
  const [note, setNote] = useState("");
  const [pending, setPending] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const chooseRating = (value: Rating) => {
    setRating(value);
    setSaved(false);
    setError(null);
  };

  const handleSave = async () => {
    if (rating === null || pending) {
      return;
    }
    setPending(true);
    setError(null);
    try {
      await onFeedback(runId, rating, note);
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

  return (
    <div
      role="group"
      aria-label="Phản hồi câu trả lời"
      className="mt-2 border-t border-line pt-2"
    >
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="text-[11px] font-medium text-muted">
          Câu trả lời hữu ích?
        </span>
        <button
          type="button"
          aria-label="Đánh giá câu trả lời hữu ích"
          aria-pressed={rating === 1}
          className={`min-h-8 rounded-md border px-2 text-[11px] font-semibold ${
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
          className={`min-h-8 rounded-md border px-2 text-[11px] font-semibold ${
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
            className="text-[11px] font-medium text-accent-strong"
          >
            Đã lưu phản hồi.
          </span>
        ) : null}
      </div>
      <div className="mt-1.5 flex flex-col gap-1.5 sm:flex-row">
        <label htmlFor={`feedback-note-${runId}`} className="sr-only">
          Ghi chú phản hồi
        </label>
        <input
          id={`feedback-note-${runId}`}
          type="text"
          value={note}
          onChange={(event) => {
            setNote(event.target.value);
            setSaved(false);
            setError(null);
          }}
          placeholder="Ghi chú thêm (không bắt buộc)"
          maxLength={2000}
          disabled={pending}
          className="min-h-8 min-w-0 flex-1 rounded-md border border-line bg-surface px-2 py-1 text-[11px] text-ink placeholder:text-muted disabled:opacity-50"
        />
        <button
          type="button"
          disabled={rating === null || pending}
          onClick={() => void handleSave()}
          className="min-h-8 shrink-0 rounded-md bg-accent px-2 text-[11px] font-semibold text-on-accent hover:bg-accent-strong disabled:cursor-not-allowed disabled:opacity-50"
        >
          {pending ? "Đang lưu..." : "Gửi phản hồi"}
        </button>
      </div>
      {error ? (
        <p role="alert" className="mt-1 text-[11px] text-danger-ink">
          {error}
        </p>
      ) : null}
    </div>
  );
}
