"use client";

import { useEffect, useRef, type ReactNode } from "react";

import {
  apiUrl,
  isWordCitation,
  type ArtifactRef,
  type Citation,
} from "@/lib/api";

import { AnswerFeedback } from "./AnswerFeedback";

export type MessageUsage = {
  totalTokens: number;
  costUsd: number | null;
  totalSeconds: number;
  model: string | null;
  routingDecision: {
    difficulty: "easy" | "hard";
    model: string;
    reason: string;
    score: number;
    signals: string[];
  } | null;
};

export type ChatMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations: Citation[];
  artifacts: ArtifactRef[];
  runId?: string;
  pending?: boolean;
  error?: string | null;
  refusal?: boolean;
  verifierPassed?: boolean;
  limitReached?: boolean;
  usage?: MessageUsage;
  feedbackRating?: 1 | -1;
  feedbackNote?: string | null;
  status?: string;
  retryQuestion?: string;
};

function formatTokens(value: number): string {
  return `${value.toLocaleString("vi-VN")} token`;
}

function formatCost(value: number | null): string {
  if (value === null) {
    return "chi phí không rõ";
  }
  return `${value.toLocaleString("vi-VN", {
    minimumFractionDigits: 4,
    maximumFractionDigits: 4,
  })} USD`;
}

function formatSeconds(value: number): string {
  return `${value.toLocaleString("vi-VN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })} giây`;
}

function routingLabel(usage: MessageUsage): string | null {
  if (!usage.routingDecision) {
    return null;
  }
  const level =
    usage.routingDecision.difficulty === "easy"
      ? "Câu đơn giản"
      : "Câu phức tạp";
  return `${level} · ${usage.routingDecision.model}`;
}

type Props = {
  workspaceSelected: boolean;
  filesReady: boolean;
  isAdmin: boolean;
  sidebarOpen: boolean;
  onOpenSidebar: () => void;
  messages: ChatMessage[];
  question: string;
  onQuestionChange: (value: string) => void;
  onAsk: () => Promise<void>;
  asking: boolean;
  onStop: () => void;
  onRetryQuestion: (question: string) => void;
  onCitationSelect: (citation: Citation, number: number) => void;
  selectedCitationId: string | null;
  onFeedback: (runId: string, rating: 1 | -1, note: string) => Promise<void>;
  canExportConversation: boolean;
  onExportConversation: (format: "docx" | "pdf") => Promise<void>;
  exportingFormat: "docx" | "pdf" | null;
  exportError: string | null;
};

type InlineContext = {
  citations: Citation[];
  onCitationSelect: (citation: Citation, number: number) => void;
  selectedCitationId: string | null;
};

function CitationButton({
  number,
  citation,
  context,
}: {
  number: number;
  citation: Citation;
  context: InlineContext;
}) {
  const selected = context.selectedCitationId === citation.chunk_id;
  return (
    <button
      type="button"
      aria-label={`Mở trích dẫn ${number}: ${citation.file_name ?? "nguồn"}`}
      aria-pressed={selected}
      className={`mx-0.5 inline-flex min-h-6 min-w-6 items-center justify-center rounded px-1 align-baseline text-xs font-semibold tabular-nums ${
        selected
          ? "bg-accent text-on-accent"
          : "bg-accent-soft text-accent-strong hover:bg-accent hover:text-on-accent"
      }`}
      onClick={() => context.onCitationSelect(citation, number)}
    >
      [{number}]
    </button>
  );
}

function renderInline(
  text: string,
  context: InlineContext,
  keyPrefix: string,
): ReactNode[] {
  const nodes: ReactNode[] = [];
  const pattern = /\*\*([^*]+)\*\*|\[(\d+)\]/g;
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  while ((match = pattern.exec(text)) !== null) {
    if (match.index > lastIndex) {
      nodes.push(text.slice(lastIndex, match.index));
    }
    if (match[1] !== undefined) {
      nodes.push(
        <strong
          key={`${keyPrefix}-strong-${match.index}`}
          className="font-semibold"
        >
          {renderInline(
            match[1],
            context,
            `${keyPrefix}-strong-${match.index}`,
          )}
        </strong>,
      );
    } else if (match[2] !== undefined) {
      const number = Number(match[2]);
      const citation = context.citations[number - 1];
      if (citation) {
        nodes.push(
          <CitationButton
            key={`${keyPrefix}-cite-${match.index}`}
            number={number}
            citation={citation}
            context={context}
          />,
        );
      } else {
        nodes.push(match[0]);
      }
    }
    lastIndex = pattern.lastIndex;
  }
  if (lastIndex < text.length) {
    nodes.push(text.slice(lastIndex));
  }
  return nodes;
}

type TableAlignment = "left" | "center" | "right" | null;

type MarkdownBlock =
  | { kind: "paragraph"; lines: string[] }
  | { kind: "list"; ordered: boolean; items: string[] }
  | {
      kind: "table";
      headers: string[];
      aligns: TableAlignment[];
      rows: string[][];
    };

const UNORDERED_ITEM_RE = /^\s*[-*+]\s+(.+)$/;
const ORDERED_ITEM_RE = /^\s*\d+[.)]\s+(.+)$/;

function splitTableRow(line: string): string[] {
  let trimmed = line.trim();
  if (trimmed.startsWith("|")) {
    trimmed = trimmed.slice(1);
  }
  if (trimmed.endsWith("|")) {
    trimmed = trimmed.slice(0, -1);
  }
  return trimmed.split("|").map((cell) => cell.trim());
}

function parseTableAlignments(line: string): TableAlignment[] | null {
  const cells = splitTableRow(line);
  if (cells.length === 0) {
    return null;
  }
  const alignments: TableAlignment[] = [];
  for (const cell of cells) {
    if (!/^:?-{3,}:?$/.test(cell)) {
      return null;
    }
    if (cell.startsWith(":") && cell.endsWith(":")) {
      alignments.push("center");
    } else if (cell.endsWith(":")) {
      alignments.push("right");
    } else if (cell.startsWith(":")) {
      alignments.push("left");
    } else {
      alignments.push(null);
    }
  }
  return alignments;
}

function isTableStart(lines: string[], index: number): boolean {
  return (
    lines[index].includes("|") &&
    index + 1 < lines.length &&
    parseTableAlignments(lines[index + 1]) !== null
  );
}

function parseMarkdownBlocks(content: string): MarkdownBlock[] {
  const lines = content.replace(/\r\n?/g, "\n").split("\n");
  const blocks: MarkdownBlock[] = [];
  let index = 0;
  while (index < lines.length) {
    const line = lines[index];
    if (!line.trim()) {
      index += 1;
      continue;
    }
    if (isTableStart(lines, index)) {
      const headers = splitTableRow(line);
      const aligns = parseTableAlignments(lines[index + 1]) ?? [];
      const columnCount = Math.max(headers.length, aligns.length);
      const normalizedHeaders = Array.from(
        { length: columnCount },
        (_, column) => headers[column] ?? "",
      );
      const normalizedAligns = Array.from(
        { length: columnCount },
        (_, column) => aligns[column] ?? null,
      );
      index += 2;
      const rows: string[][] = [];
      while (
        index < lines.length &&
        lines[index].trim() &&
        lines[index].includes("|")
      ) {
        const cells = splitTableRow(lines[index]);
        rows.push(
          Array.from(
            { length: columnCount },
            (_, column) => cells[column] ?? "",
          ),
        );
        index += 1;
      }
      blocks.push({
        kind: "table",
        headers: normalizedHeaders,
        aligns: normalizedAligns,
        rows,
      });
      continue;
    }
    const unordered = UNORDERED_ITEM_RE.exec(line);
    const ordered = unordered ? null : ORDERED_ITEM_RE.exec(line);
    if (unordered || ordered) {
      const orderedList = Boolean(ordered);
      const items: string[] = [];
      while (index < lines.length) {
        const match = orderedList
          ? ORDERED_ITEM_RE.exec(lines[index])
          : UNORDERED_ITEM_RE.exec(lines[index]);
        if (!match) {
          break;
        }
        items.push(match[1].trim());
        index += 1;
      }
      blocks.push({ kind: "list", ordered: orderedList, items });
      continue;
    }
    const paragraphLines: string[] = [line];
    index += 1;
    while (
      index < lines.length &&
      lines[index].trim() &&
      !UNORDERED_ITEM_RE.test(lines[index]) &&
      !ORDERED_ITEM_RE.test(lines[index]) &&
      !isTableStart(lines, index)
    ) {
      paragraphLines.push(lines[index]);
      index += 1;
    }
    blocks.push({ kind: "paragraph", lines: paragraphLines });
  }
  return blocks;
}

function alignmentClass(alignment: TableAlignment): string {
  if (alignment === "center") {
    return "text-center";
  }
  if (alignment === "right") {
    return "text-right";
  }
  return "text-left";
}

function AnswerText({
  content,
  citations,
  onCitationSelect,
  selectedCitationId,
}: {
  content: string;
  citations: Citation[];
  onCitationSelect: (citation: Citation, number: number) => void;
  selectedCitationId: string | null;
}) {
  const context: InlineContext = {
    citations,
    onCitationSelect,
    selectedCitationId,
  };
  const blocks = parseMarkdownBlocks(content);
  return (
    <div className="max-w-[72ch] space-y-2 break-words text-sm leading-relaxed text-ink [overflow-wrap:anywhere]">
      {blocks.map((block, blockIndex) => {
        if (block.kind === "paragraph") {
          return (
            <p key={`paragraph-${blockIndex}`} className="whitespace-pre-wrap">
              {block.lines.map((line, lineIndex) => (
                <span key={`line-${blockIndex}-${lineIndex}`}>
                  {renderInline(
                    line,
                    context,
                    `line-${blockIndex}-${lineIndex}`,
                  )}
                  {lineIndex < block.lines.length - 1 ? <br /> : null}
                </span>
              ))}
            </p>
          );
        }
        if (block.kind === "list") {
          const items = block.items.map((item, itemIndex) => (
            <li key={`item-${blockIndex}-${itemIndex}`}>
              {renderInline(item, context, `item-${blockIndex}-${itemIndex}`)}
            </li>
          ));
          if (block.ordered) {
            return (
              <ol
                key={`list-${blockIndex}`}
                className="list-decimal space-y-1 pl-5"
              >
                {items}
              </ol>
            );
          }
          return (
            <ul key={`list-${blockIndex}`} className="list-disc space-y-1 pl-5">
              {items}
            </ul>
          );
        }
        return (
          <div
            key={`table-${blockIndex}`}
            className="overflow-x-auto rounded-md border border-line"
          >
            <table className="w-full border-collapse text-left text-xs sm:text-sm">
              <thead className="bg-surface-muted">
                <tr>
                  {block.headers.map((header, columnIndex) => (
                    <th
                      key={`header-${columnIndex}`}
                      scope="col"
                      className={`border-b border-line px-2 py-1.5 align-top font-semibold ${alignmentClass(
                        block.aligns[columnIndex] ?? null,
                      )}`}
                    >
                      {renderInline(
                        header,
                        context,
                        `header-${blockIndex}-${columnIndex}`,
                      )}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {block.rows.map((row, rowIndex) => (
                  <tr key={`row-${rowIndex}`}>
                    {row.map((cell, columnIndex) => (
                      <td
                        key={`cell-${rowIndex}-${columnIndex}`}
                        className={`border-t border-line px-2 py-1.5 align-top ${alignmentClass(
                          block.aligns[columnIndex] ?? null,
                        )}`}
                      >
                        {renderInline(
                          cell,
                          context,
                          `cell-${blockIndex}-${rowIndex}-${columnIndex}`,
                        )}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        );
      })}
    </div>
  );
}

function ArtifactPanels({ artifacts }: { artifacts: ArtifactRef[] }) {
  return (
    <div className="mt-2 space-y-2">
      {artifacts.map((artifact, index) => {
        const files = artifact.files ?? [];
        const images = files.filter((file) =>
          file.media_type.startsWith("image/"),
        );
        return (
          <div
            key={artifact.run_id}
            className="rounded-md border border-line bg-bg p-2"
          >
            {images.map((file) => (
              <figure key={file.name} className="mb-2">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={apiUrl(file.url)}
                  alt={`Biểu đồ ${file.name}`}
                  className="max-h-72 max-w-full rounded border border-line bg-surface"
                />
                <figcaption className="mt-1 text-xs text-muted tabular-nums">
                  {file.name}
                </figcaption>
              </figure>
            ))}
            <details>
              <summary className="min-h-8 cursor-pointer py-1 text-xs font-semibold text-ink">
                Mã Python và kết quả
                {artifacts.length > 1 ? ` ${index + 1}` : ""}
              </summary>
              <div className="mt-1 space-y-2">
                {artifact.code ? (
                  <div>
                    <p className="text-xs font-medium text-muted">Mã Python</p>
                    <pre className="mt-1 max-h-60 overflow-auto rounded bg-surface p-2 text-xs leading-relaxed text-ink">
                      <code>{artifact.code}</code>
                    </pre>
                  </div>
                ) : null}
                {artifact.stdout ? (
                  <div>
                    <p className="text-xs font-medium text-muted">Kết quả</p>
                    <pre className="mt-1 max-h-40 overflow-auto rounded bg-surface p-2 text-xs leading-relaxed whitespace-pre-wrap text-ink">
                      {artifact.stdout}
                    </pre>
                  </div>
                ) : null}
                {artifact.stderr ? (
                  <div>
                    <p className="text-xs font-medium text-danger-ink">Lỗi</p>
                    <pre className="mt-1 max-h-32 overflow-auto rounded bg-danger-bg p-2 text-xs leading-relaxed whitespace-pre-wrap text-danger-ink">
                      {artifact.stderr}
                    </pre>
                  </div>
                ) : null}
                {files.length > 0 ? (
                  <ul className="flex flex-wrap gap-1.5">
                    {files.map((file) => (
                      <li
                        key={file.name}
                        className="rounded border border-line bg-surface px-1.5 py-0.5 text-xs text-muted tabular-nums"
                      >
                        <a
                          href={apiUrl(file.url)}
                          download={file.name}
                          className="underline underline-offset-2 hover:text-ink"
                        >
                          {file.name}
                        </a>
                      </li>
                    ))}
                  </ul>
                ) : null}
              </div>
            </details>
          </div>
        );
      })}
    </div>
  );
}

export function ChatPanel({
  workspaceSelected,
  filesReady,
  isAdmin,
  sidebarOpen,
  onOpenSidebar,
  messages,
  question,
  onQuestionChange,
  onAsk,
  asking,
  onStop,
  onRetryQuestion,
  onCitationSelect,
  selectedCitationId,
  onFeedback,
  canExportConversation,
  onExportConversation,
  exportingFormat,
  exportError,
}: Props) {
  const scrollContainerRef = useRef<HTMLDivElement>(null);
  const stayAtBottomRef = useRef(true);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const canSubmit =
    workspaceSelected && filesReady && !asking && question.trim().length > 0;

  useEffect(() => {
    const container = scrollContainerRef.current;
    if (!container) {
      return;
    }
    if (messages.length === 0) {
      container.scrollTop = 0;
      stayAtBottomRef.current = true;
      return;
    }
    if (stayAtBottomRef.current) {
      container.scrollTop = container.scrollHeight;
    }
  }, [messages]);

  const handleScroll = () => {
    const container = scrollContainerRef.current;
    if (!container) {
      return;
    }
    stayAtBottomRef.current =
      container.scrollHeight - container.scrollTop - container.clientHeight <
      64;
  };

  const handleSubmit = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!canSubmit) {
      return;
    }
    stayAtBottomRef.current = true;
    textareaRef.current?.focus();
    void onAsk();
  };

  const handleQuestionKeyDown = (
    event: React.KeyboardEvent<HTMLTextAreaElement>,
  ) => {
    if (
      event.key !== "Enter" ||
      event.shiftKey ||
      event.nativeEvent.isComposing
    ) {
      return;
    }
    event.preventDefault();
    if (!canSubmit) {
      return;
    }
    stayAtBottomRef.current = true;
    void onAsk();
  };

  return (
    <section
      aria-label="Hỏi đáp tài liệu"
      className="flex min-h-0 flex-col overflow-hidden bg-bg"
    >
      <div className="flex shrink-0 items-center justify-between gap-2 border-b border-line bg-surface px-3 py-2 lg:hidden">
        <button
          type="button"
          aria-controls="workspace-sidebar"
          aria-expanded={sidebarOpen}
          className="min-h-9 rounded-md border border-line bg-surface px-3 text-xs font-semibold text-ink hover:bg-surface-muted"
          onClick={onOpenSidebar}
        >
          Tài liệu &amp; lịch sử
        </button>
        {!filesReady ? (
          <span className="text-xs text-warn-ink">Chưa có tệp sẵn sàng</span>
        ) : null}
      </div>
      <div
        ref={scrollContainerRef}
        onScroll={handleScroll}
        className="min-h-0 flex-1 overflow-y-auto p-3"
      >
        {!workspaceSelected ? (
          <div className="rounded-md border border-line bg-surface p-3">
            <h2 className="text-sm font-semibold text-ink">
              Bắt đầu với một không gian làm việc
            </h2>
            <p className="mt-1 text-xs text-muted">
              Tạo không gian ở cột bên trái, tải tài liệu lên, rồi đặt câu hỏi
              bằng tiếng Việt.
            </p>
          </div>
        ) : messages.length === 0 ? (
          <div className="rounded-md border border-line bg-surface p-3">
            <h2 className="text-sm font-semibold text-ink">
              Hỏi về tài liệu của bạn
            </h2>
            <p className="mt-1 text-xs text-muted">
              Ví dụ: Thời hạn thanh toán trong hợp đồng với khách hàng An Nhiên
              là bao nhiêu ngày? Hoặc: Doanh thu tháng nào cao nhất năm 2026?
            </p>
            {!filesReady ? (
              <p className="mt-2 text-xs text-warn-ink">
                Tải tệp lên và chờ trạng thái “Sẵn sàng” trước khi hỏi.
              </p>
            ) : null}
          </div>
        ) : (
          <ol className="space-y-3" aria-live="polite">
            {messages.map((message) => (
              <li
                key={message.id}
                className={
                  message.role === "user"
                    ? "ml-auto max-w-[92%] rounded-md bg-accent-soft px-3 py-2"
                    : "max-w-[96%] rounded-md border border-line bg-surface px-3 py-2"
                }
              >
                <p className="mb-1 text-xs font-semibold tracking-wide text-muted uppercase">
                  {message.role === "user" ? "Bạn" : "Trợ lý"}
                </p>
                {message.role === "user" ? (
                  <p className="break-words text-sm leading-relaxed whitespace-pre-wrap text-ink [overflow-wrap:anywhere]">
                    {message.content}
                  </p>
                ) : message.pending && !message.content ? (
                  <p className="text-sm text-muted" role="status">
                    {message.status ??
                      "Đang tìm trong tài liệu và tính toán..."}
                  </p>
                ) : (
                  <>
                    {message.verifierPassed === false &&
                    !message.limitReached ? (
                      <p
                        role="status"
                        className="mb-2 rounded-md bg-warn-bg px-2 py-1.5 text-xs font-medium leading-snug text-warn-ink"
                      >
                        Chưa kiểm chứng được số liệu trong câu trả lời này. Hãy
                        đối chiếu với nguồn.
                      </p>
                    ) : null}
                    {message.refusal ? (
                      <p className="rounded-md bg-warn-bg px-2 py-1.5 text-sm font-medium break-words whitespace-pre-line text-warn-ink [overflow-wrap:anywhere]">
                        {message.content}
                      </p>
                    ) : (
                      <AnswerText
                        content={message.content}
                        citations={message.citations}
                        onCitationSelect={onCitationSelect}
                        selectedCitationId={selectedCitationId}
                      />
                    )}
                    {message.pending ? (
                      <p className="mt-1 text-xs text-muted" role="status">
                        {message.status ?? "Đang nhận câu trả lời..."}
                      </p>
                    ) : null}
                    {message.citations.length > 0 ? (
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        {message.citations.map((citation, index) => (
                          <button
                            key={citation.chunk_id}
                            type="button"
                            className={`min-h-8 rounded-md border px-2 text-left text-xs font-medium tabular-nums ${
                              selectedCitationId === citation.chunk_id
                                ? "border-accent bg-accent-soft text-accent-strong"
                                : "border-line bg-surface text-ink hover:bg-surface-muted"
                            }`}
                            onClick={() =>
                              onCitationSelect(citation, index + 1)
                            }
                          >
                            [{index + 1}] {citation.file_name ?? "Nguồn"}
                            {isWordCitation(citation)
                              ? citation.section
                                ? ` · ${citation.section}`
                                : ""
                              : citation.page_number
                                ? ` · trang ${citation.page_number}`
                                : ""}
                          </button>
                        ))}
                      </div>
                    ) : null}
                    {message.artifacts.length > 0 ? (
                      <ArtifactPanels artifacts={message.artifacts} />
                    ) : null}
                    {message.error ? (
                      <p
                        role="alert"
                        className="mt-2 rounded-md bg-danger-bg px-2 py-1.5 text-xs text-danger-ink"
                      >
                        {message.error}
                      </p>
                    ) : null}
                    {message.retryQuestion ? (
                      <button
                        type="button"
                        className="mt-2 min-h-9 rounded-md border border-accent bg-accent-soft px-2.5 text-xs font-semibold text-accent-strong hover:bg-accent hover:text-on-accent disabled:cursor-not-allowed disabled:opacity-50"
                        disabled={asking}
                        onClick={() =>
                          onRetryQuestion(message.retryQuestion ?? "")
                        }
                      >
                        Gửi lại
                      </button>
                    ) : null}
                    {isAdmin && message.usage ? (
                      <div
                        aria-label="Thống kê sử dụng"
                        className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 border-t border-line pt-2 text-xs text-muted tabular-nums"
                      >
                        <span>{formatTokens(message.usage.totalTokens)}</span>
                        <span aria-hidden="true">·</span>
                        <span>{formatCost(message.usage.costUsd)}</span>
                        <span aria-hidden="true">·</span>
                        <span>{formatSeconds(message.usage.totalSeconds)}</span>
                        {routingLabel(message.usage) ? (
                          <span className="rounded bg-surface-muted px-1.5 py-0.5 font-medium text-ink">
                            {routingLabel(message.usage)}
                          </span>
                        ) : null}
                      </div>
                    ) : null}
                    {message.runId && !message.pending ? (
                      <AnswerFeedback
                        runId={message.runId}
                        initialRating={message.feedbackRating}
                        initialNote={message.feedbackNote}
                        onFeedback={onFeedback}
                      />
                    ) : null}
                  </>
                )}
              </li>
            ))}
          </ol>
        )}
      </div>

      {canExportConversation ? (
        <div className="flex shrink-0 flex-wrap items-center gap-2 border-t border-line bg-surface px-3 py-2">
          <span className="text-xs font-medium text-muted">Xuất hội thoại</span>
          <button
            type="button"
            disabled={exportingFormat !== null}
            onClick={() => void onExportConversation("docx")}
            className="min-h-8 rounded-md border border-line bg-surface px-2 text-xs font-semibold text-ink hover:bg-surface-muted disabled:cursor-not-allowed disabled:opacity-50"
          >
            {exportingFormat === "docx" ? "Đang xuất..." : "Xuất DOCX"}
          </button>
          <button
            type="button"
            disabled={exportingFormat !== null}
            onClick={() => void onExportConversation("pdf")}
            className="min-h-8 rounded-md border border-line bg-surface px-2 text-xs font-semibold text-ink hover:bg-surface-muted disabled:cursor-not-allowed disabled:opacity-50"
          >
            {exportingFormat === "pdf" ? "Đang xuất..." : "Xuất PDF"}
          </button>
          {exportError ? (
            <span role="alert" className="text-xs text-danger-ink">
              {exportError}
            </span>
          ) : null}
        </div>
      ) : null}

      <form
        className="shrink-0 border-t border-line bg-surface p-3"
        onSubmit={handleSubmit}
      >
        <label
          htmlFor="question-input"
          className="block text-xs font-medium text-muted"
        >
          Câu hỏi
        </label>
        <div className="mt-1 flex flex-col gap-2 sm:flex-row">
          <textarea
            ref={textareaRef}
            id="question-input"
            className="min-h-11 flex-1 resize-y rounded-md border border-line-strong bg-surface px-2 py-1.5 text-sm text-ink placeholder:text-muted disabled:opacity-50"
            rows={2}
            value={question}
            onChange={(event) => onQuestionChange(event.target.value)}
            onKeyDown={handleQuestionKeyDown}
            placeholder="Nhập câu hỏi bằng tiếng Việt..."
            disabled={!workspaceSelected}
          />
          {asking ? (
            <button
              type="button"
              className="min-h-11 shrink-0 rounded-md border border-danger-ink/60 bg-surface px-4 text-sm font-semibold text-danger-ink hover:bg-danger-bg"
              onClick={onStop}
            >
              Dừng
            </button>
          ) : (
            <button
              type="submit"
              className="min-h-11 shrink-0 rounded-md bg-accent px-4 text-sm font-semibold text-on-accent hover:bg-accent-strong disabled:cursor-not-allowed disabled:opacity-50"
              disabled={!canSubmit}
            >
              Gửi câu hỏi
            </button>
          )}
        </div>
        {workspaceSelected && !filesReady ? (
          <p className="mt-1 text-xs text-warn-ink">
            Cần ít nhất một tệp ở trạng thái “Sẵn sàng” để đặt câu hỏi.
          </p>
        ) : null}
      </form>
    </section>
  );
}
