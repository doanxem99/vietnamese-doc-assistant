"use client";

import type { Conversation } from "@/lib/api";

type Props = {
  conversations: Conversation[];
  loading: boolean;
  selectedConversationId: string | null;
  disabled: boolean;
  onSelectConversation: (conversationId: string) => void;
  onNewConversation: () => void;
};

export function ConversationHistory({
  conversations,
  loading,
  selectedConversationId,
  disabled,
  onSelectConversation,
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
          className="min-h-8 shrink-0 rounded-md border border-line bg-surface px-2 text-[11px] font-semibold text-ink hover:bg-surface-muted disabled:cursor-not-allowed disabled:opacity-50"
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
        <ul className="mt-2 max-h-40 space-y-1 overflow-y-auto">
          {conversations.map((conversation) => {
            const selected = selectedConversationId === conversation.id;
            return (
              <li key={conversation.id}>
                <button
                  type="button"
                  title={conversation.title}
                  aria-current={selected ? "true" : undefined}
                  disabled={disabled}
                  onClick={() => onSelectConversation(conversation.id)}
                  className={`min-h-9 w-full truncate rounded-md px-2 text-left text-xs disabled:cursor-not-allowed disabled:opacity-50 ${
                    selected
                      ? "bg-accent-soft font-semibold text-accent-strong"
                      : "text-ink hover:bg-surface-muted"
                  }`}
                >
                  {conversation.title}
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
