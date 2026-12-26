"use client";

import { useEffect, useRef } from "react";

import { isWordCitation, type Citation } from "@/lib/api";

type Props = {
  citation: Citation | null;
  citationNumber: number | null;
  onClose: () => void;
};

export function CitationPanel({ citation, citationNumber, onClose }: Props) {
  const headingRef = useRef<HTMLHeadingElement>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (typeof window === "undefined") {
      return;
    }
    const isSmallScreen = window.matchMedia("(max-width: 1023px)").matches;
    if (citation) {
      if (isSmallScreen) {
        if (!previousFocusRef.current) {
          previousFocusRef.current =
            document.activeElement instanceof HTMLElement
              ? document.activeElement
              : null;
        }
        headingRef.current?.focus();
      }
    } else if (previousFocusRef.current) {
      previousFocusRef.current.focus();
      previousFocusRef.current = null;
    }
  }, [citation]);

  return (
    <>
      {citation ? (
        <button
          type="button"
          aria-label="Đóng nguồn trích dẫn"
          className="fixed inset-0 z-40 cursor-default bg-ink/40 lg:hidden"
          onClick={onClose}
        />
      ) : null}
      <aside
        id="citation-panel"
        aria-label="Nguồn trích dẫn"
        tabIndex={citation ? -1 : undefined}
        className={`min-h-0 border-line bg-surface ${
          citation
            ? "fixed inset-x-0 bottom-0 z-50 max-h-[72dvh] overflow-y-auto rounded-t-lg border-t p-4 shadow-xl lg:static lg:z-auto lg:max-h-none lg:overflow-y-auto lg:rounded-none lg:border-t-0 lg:border-l lg:p-3 lg:shadow-none"
            : "hidden lg:block lg:border-l lg:p-3"
        }`}
      >
        <div className="flex items-center justify-between gap-2">
          <h2
            ref={headingRef}
            tabIndex={-1}
            className="text-sm font-semibold text-ink"
          >
            Nguồn trích dẫn
          </h2>
          <button
            type="button"
            className="min-h-9 rounded-md border border-line bg-surface px-2 text-xs font-semibold text-ink hover:bg-surface-muted lg:hidden"
            onClick={onClose}
          >
            Đóng
          </button>
        </div>
        {citation ? (
          <div className="mt-2">
            <p className="text-xs font-semibold text-ink">
              {citationNumber ? `[${citationNumber}] ` : ""}
              {citation.file_name ?? "Không rõ tệp"}
            </p>
            <p className="mt-0.5 text-xs text-muted tabular-nums">
              {isWordCitation(citation)
                ? citation.section?.trim() || "Không có tiêu đề mục"
                : `${
                    citation.page_number
                      ? `Trang ${citation.page_number}`
                      : "Không có số trang"
                  }${citation.section ? ` · ${citation.section}` : ""}`}
            </p>
            <div className="mt-2 max-h-64 overflow-y-auto rounded-md bg-surface-muted p-2 text-xs leading-relaxed whitespace-pre-wrap text-ink lg:max-h-[calc(100vh-16rem)]">
              {citation.text ?? "Không có nội dung trích dẫn."}
            </div>
          </div>
        ) : (
          <p className="mt-2 text-xs text-muted">
            Chọn một trích dẫn trong câu trả lời để xem đoạn nguồn, tên tệp và
            trang.
          </p>
        )}
      </aside>
    </>
  );
}
