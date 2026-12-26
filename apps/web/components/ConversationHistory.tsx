"use client";

import type { Conversation } from "@/lib/api";

type Props = {
  conversations: Conversation[];
  loading: boolean;
  selectedConversationId: string | null;
  disabled: boolean;
  onSelectConversation: (conversationId: string) => void;
  onDeleteConversation: (conversationId: string) => void;
  onNewConversation: () => void;
};

function formatConversationTimestamp(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return "";
  }
  return new Intl.DateTimeFormat("vi-VN", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(date);
}

export function ConversationHistory({
  conversations,
  loading,
  selectedConversationId,
  disabled,
  onSelectConversation,
  onDeleteConversation,
  onNewConversation,
}: Props) {
  return (
    <section
      aria-label="Lịch sử trò chuyện"
      className="border-b border-line p-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-1.5">
        <h2 className="whitespace-nowrap text-sm font-semibold text-ink">
          Lịch sử trò chuyện
        </h2>
        <button
          type="button"
          disabled={disabled}
          onClick={onNewConversation}
          className="min-h-8 shrink-0 rounded-md border border-line bg-surface px-2 text-xs font-semibold text-ink hover:bg-surface-muted disabled:cursor-not-allowed disabled:opacity-50"
        >
          Cuộc trò chuyện mới
        </button>
      </div>
      {loading ? (
        <p className="mt-2 text-xs text-muted" role="status">
          Đang tải lịch sử...
        </p>
      ) : conversations.length === 0 ? (
        <p className="mt-2 text-xs leading-relaxed text-muted">
          Chưa có cuộc trò chuyện. Đặt câu hỏi để bắt đầu.
        </p>
      ) : (
        <ul className="mt-2 space-y-1">
          {conversations.map((conversation) => {
            const selected = selectedConversationId === conversation.id;
            const timestamp = formatConversationTimestamp(
              conversation.created_at,
            );
            return (
              <li key={conversation.id} className="flex items-start gap-1">
                <button
                  type="button"
                  title={conversation.title}
                  aria-current={selected ? "true" : undefined}
                  disabled={disabled}
                  onClick={() => onSelectConversation(conversation.id)}
                  className={`min-h-9 min-w-0 flex-1 rounded-md px-2 py-1 text-left text-xs disabled:cursor-not-allowed disabled:opacity-50 ${
                    selected
                      ? "bg-accent-soft font-semibold text-accent-strong"
                      : "text-ink hover:bg-surface-muted"
                  }`}
                >
                  <span className="line-clamp-2 break-words [overflow-wrap:anywhere]">
                    {conversation.title}
                  </span>
                  {timestamp ? (
                    <span className="mt-0.5 block text-[11px] font-normal text-muted tabular-nums">
                      {timestamp}
                    </span>
                  ) : null}
                </button>
                <button
                  type="button"
                  aria-label={`Xóa cuộc trò chuyện ${conversation.title}`}
                  disabled={disabled}
                  onClick={() => onDeleteConversation(conversation.id)}
                  className="min-h-8 shrink-0 rounded-md border border-danger-ink/50 px-1.5 text-xs font-semibold text-danger-ink hover:bg-danger-bg disabled:cursor-not-allowed disabled:opacity-50"
                >
                  Xóa
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
