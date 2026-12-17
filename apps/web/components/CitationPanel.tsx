"use client";

import type { Citation } from "@/lib/api";

type Props = {
  citation: Citation | null;
  citationNumber: number | null;
};

export function CitationPanel({ citation, citationNumber }: Props) {
  return (
    <aside
      aria-label="Nguồn trích dẫn"
      className="min-h-0 border-t border-line bg-surface p-3 lg:border-t-0 lg:border-l"
    >
      <h2 className="text-sm font-semibold text-ink">Nguồn trích dẫn</h2>
      {citation ? (
        <div className="mt-2">
          <p className="text-xs font-semibold text-ink">
            {citationNumber ? `[${citationNumber}] ` : ""}
            {citation.file_name ?? "Không rõ tệp"}
          </p>
          <p className="mt-0.5 text-[11px] text-muted tabular-nums">
            {citation.page_number
              ? `Trang ${citation.page_number}`
              : "Không có số trang"}
            {citation.section ? ` · ${citation.section}` : ""}
          </p>
          <div className="mt-2 max-h-64 overflow-y-auto rounded-md bg-surface-muted p-2 text-xs leading-relaxed text-ink lg:max-h-[calc(100vh-16rem)]">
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
  );
}
