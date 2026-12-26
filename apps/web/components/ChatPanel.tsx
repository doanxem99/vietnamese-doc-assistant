"use client";

import { apiUrl, type ArtifactRef, type Citation } from "@/lib/api";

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
  messages: ChatMessage[];
  question: string;
  onQuestionChange: (value: string) => void;
  onAsk: () => Promise<void>;
  asking: boolean;
  onCitationSelect: (citation: Citation) => void;
  selectedCitationId: string | null;
  onFeedback: (runId: string, rating: 1 | -1, note: string) => Promise<void>;
  canExportConversation: boolean;
  onExportConversation: (format: "docx" | "pdf") => Promise<void>;
  exportingFormat: "docx" | "pdf" | null;
  exportError: string | null;
};

function AnswerText({
  content,
  citations,
  onCitationSelect,
  selectedCitationId,
}: {
  content: string;
  citations: Citation[];
  onCitationSelect: (citation: Citation) => void;
  selectedCitationId: string | null;
}) {
  const parts = content.split(/(\[\d+\])/g);
  return (
    <p className="text-sm leading-relaxed whitespace-pre-wrap text-ink">
      {parts.map((part, index) => {
        const match = /^\[(\d+)\]$/.exec(part);
        if (!match) {
          return <span key={`${index}-${part.slice(0, 8)}`}>{part}</span>;
        }
        const number = Number(match[1]);
        const citation = citations[number - 1];
        if (!citation) {
          return <span key={`${index}-${part}`}>{part}</span>;
        }
        const selected = selectedCitationId === citation.chunk_id;
        return (
          <button
            key={`${index}-${citation.chunk_id}`}
            type="button"
            aria-label={`Mở trích dẫn ${number}: ${citation.file_name ?? "nguồn"}`}
            aria-pressed={selected}
            className={`mx-0.5 inline-flex min-h-6 min-w-6 items-center justify-center rounded px-1 align-baseline text-xs font-semibold tabular-nums ${
              selected
                ? "bg-accent text-on-accent"
                : "bg-accent-soft text-accent-strong hover:bg-accent hover:text-on-accent"
            }`}
            onClick={() => onCitationSelect(citation)}
          >
            [{number}]
          </button>
        );
      })}
    </p>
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
                <figcaption className="mt-1 text-[11px] text-muted tabular-nums">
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
                    <p className="text-[11px] font-medium text-muted">
                      Mã Python
                    </p>
                    <pre className="mt-1 max-h-60 overflow-auto rounded bg-surface p-2 text-[11px] leading-relaxed text-ink">
                      <code>{artifact.code}</code>
                    </pre>
                  </div>
                ) : null}
                {artifact.stdout ? (
                  <div>
                    <p className="text-[11px] font-medium text-muted">
                      Kết quả
                    </p>
                    <pre className="mt-1 max-h-40 overflow-auto rounded bg-surface p-2 text-[11px] leading-relaxed whitespace-pre-wrap text-ink">
                      {artifact.stdout}
                    </pre>
                  </div>
                ) : null}
                {artifact.stderr ? (
                  <div>
                    <p className="text-[11px] font-medium text-danger-ink">
                      Lỗi
                    </p>
                    <pre className="mt-1 max-h-32 overflow-auto rounded bg-danger-bg p-2 text-[11px] leading-relaxed whitespace-pre-wrap text-danger-ink">
                      {artifact.stderr}
                    </pre>
                  </div>
                ) : null}
                {files.length > 0 ? (
                  <ul className="flex flex-wrap gap-1.5">
                    {files.map((file) => (
                      <li
                        key={file.name}
                        className="rounded border border-line bg-surface px-1.5 py-0.5 text-[11px] text-muted tabular-nums"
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
  messages,
  question,
  onQuestionChange,
  onAsk,
  asking,
  onCitationSelect,
  selectedCitationId,
  onFeedback,
  canExportConversation,
  onExportConversation,
  exportingFormat,
  exportError,
}: Props) {
  const handleSubmit = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    void onAsk();
  };

  return (
    <section
      aria-label="Hỏi đáp tài liệu"
      className="flex min-h-0 flex-col bg-bg"
    >
      <div className="min-h-0 flex-1 overflow-y-auto p-3">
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
                <p className="mb-1 text-[11px] font-semibold tracking-wide text-muted uppercase">
                  {message.role === "user" ? "Bạn" : "Trợ lý"}
                </p>
                {message.role === "user" ? (
                  <p className="text-sm leading-relaxed whitespace-pre-wrap text-ink">
                    {message.content}
                  </p>
                ) : message.pending && !message.content ? (
                  <p className="text-sm text-muted" role="status">
                    Đang tìm trong tài liệu và tính toán...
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
                      <p className="rounded-md bg-warn-bg px-2 py-1.5 text-sm font-medium whitespace-pre-line text-warn-ink">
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
                      <p className="mt-1 text-[11px] text-muted" role="status">
                        Đang nhận câu trả lời...
                      </p>
                    ) : null}
                    {message.citations.length > 0 ? (
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        {message.citations.map((citation, index) => (
                          <button
                            key={citation.chunk_id}
                            type="button"
                            className={`min-h-8 rounded-md border px-2 text-left text-[11px] font-medium tabular-nums ${
                              selectedCitationId === citation.chunk_id
                                ? "border-accent bg-accent-soft text-accent-strong"
                                : "border-line bg-surface text-ink hover:bg-surface-muted"
                            }`}
                            onClick={() => onCitationSelect(citation)}
                          >
                            [{index + 1}] {citation.file_name ?? "Nguồn"}
                            {citation.page_number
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
                    {message.usage ? (
                      <div
                        aria-label="Thống kê sử dụng"
                        className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 border-t border-line pt-2 text-[11px] text-muted tabular-nums"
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
        <div className="flex flex-wrap items-center gap-2 border-t border-line bg-surface px-3 py-2">
          <span className="text-[11px] font-medium text-muted">
            Xuất hội thoại
          </span>
          <button
            type="button"
            disabled={exportingFormat !== null}
            onClick={() => void onExportConversation("docx")}
            className="min-h-8 rounded-md border border-line bg-surface px-2 text-[11px] font-semibold text-ink hover:bg-surface-muted disabled:cursor-not-allowed disabled:opacity-50"
          >
            {exportingFormat === "docx" ? "Đang xuất..." : "Xuất DOCX"}
          </button>
          <button
            type="button"
            disabled={exportingFormat !== null}
            onClick={() => void onExportConversation("pdf")}
            className="min-h-8 rounded-md border border-line bg-surface px-2 text-[11px] font-semibold text-ink hover:bg-surface-muted disabled:cursor-not-allowed disabled:opacity-50"
          >
            {exportingFormat === "pdf" ? "Đang xuất..." : "Xuất PDF"}
          </button>
          {exportError ? (
            <span role="alert" className="text-[11px] text-danger-ink">
              {exportError}
            </span>
          ) : null}
        </div>
      ) : null}

      <form
        className="border-t border-line bg-surface p-3"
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
            id="question-input"
            className="min-h-11 flex-1 resize-y rounded-md border border-line bg-surface px-2 py-1.5 text-sm text-ink placeholder:text-muted"
            rows={2}
            value={question}
            onChange={(event) => onQuestionChange(event.target.value)}
            placeholder="Nhập câu hỏi bằng tiếng Việt..."
            disabled={!workspaceSelected || asking}
          />
          <button
            type="submit"
            className="min-h-11 shrink-0 rounded-md bg-accent px-4 text-sm font-semibold text-on-accent hover:bg-accent-strong disabled:cursor-not-allowed disabled:opacity-50"
            disabled={
              !workspaceSelected || !filesReady || asking || !question.trim()
            }
          >
            {asking ? "Đang trả lời..." : "Gửi câu hỏi"}
          </button>
        </div>
        {workspaceSelected && !filesReady ? (
          <p className="mt-1 text-[11px] text-warn-ink">
            Cần ít nhất một tệp ở trạng thái “Sẵn sàng” để đặt câu hỏi.
          </p>
        ) : null}
      </form>
    </section>
  );
}
