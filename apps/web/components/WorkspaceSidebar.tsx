"use client";

import Link from "next/link";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";

import type { Conversation, FileRecord, Workspace } from "@/lib/api";

import { ConversationHistory } from "./ConversationHistory";

type Props = {
  workspaces: Workspace[];
  workspacesLoading: boolean;
  selectedWorkspaceId: string | null;
  onSelectWorkspace: (id: string) => void;
  onDeleteWorkspace: () => void;
  onCreateWorkspace: (name: string) => Promise<void>;
  conversations: Conversation[];
  conversationsLoading: boolean;
  selectedConversationId: string | null;
  historyDisabled: boolean;
  onSelectConversation: (conversationId: string) => void;
  onDeleteConversation: (conversationId: string) => void;
  onNewConversation: () => void;
  files: FileRecord[];
  filesLoading: boolean;
  uploadBusy: boolean;
  onUpload: (files: FileList) => Promise<void>;
  onRetry: (fileId: string) => Promise<void>;
  retryingId: string | null;
  onDeleteFile: (fileId: string) => void;
  onClean: (fileId: string) => Promise<void>;
  cleaningId: string | null;
  onExportFile: (fileId: string, originalName: string) => Promise<void>;
  exportingFileId: string | null;
  error: string | null;
  notice: string | null;
  openOnMobile: boolean;
  onClose: () => void;
};

const STATUS_LABEL: Record<FileRecord["status"], string> = {
  queued: "Đang chờ",
  processing: "Đang xử lý",
  ready: "Sẵn sàng",
  failed: "Lỗi",
};

const STATUS_CLASS: Record<FileRecord["status"], string> = {
  queued: "bg-surface-muted text-muted",
  processing: "bg-warn-bg text-warn-ink",
  ready: "bg-accent-soft text-accent-strong",
  failed: "bg-danger-bg text-danger-ink",
};

const CLEANING_DISMISSED_STORAGE_KEY = "vda:dismissed-cleaning-files";

function subscribeDismissedCleaning(onStoreChange: () => void): () => void {
  if (typeof window === "undefined") {
    return () => undefined;
  }
  window.addEventListener("storage", onStoreChange);
  return () => window.removeEventListener("storage", onStoreChange);
}

function getDismissedCleaningSnapshot(): string {
  try {
    return window.localStorage.getItem(CLEANING_DISMISSED_STORAGE_KEY) ?? "[]";
  } catch {
    return "[]";
  }
}

function parseDismissedCleaning(snapshot: string): Set<string> {
  try {
    const parsed: unknown = JSON.parse(snapshot);
    if (!Array.isArray(parsed)) {
      return new Set();
    }
    return new Set(
      parsed.filter((value): value is string => typeof value === "string"),
    );
  } catch {
    return new Set();
  }
}

function sortFiles(files: FileRecord[]): FileRecord[] {
  return [...files].sort((left, right) => {
    const leftFailed = left.status === "failed" ? 0 : 1;
    const rightFailed = right.status === "failed" ? 0 : 1;
    if (leftFailed !== rightFailed) {
      return leftFailed - rightFailed;
    }
    const leftTime = Date.parse(left.created_at);
    const rightTime = Date.parse(right.created_at);
    if (
      Number.isFinite(leftTime) &&
      Number.isFinite(rightTime) &&
      leftTime !== rightTime
    ) {
      return rightTime - leftTime;
    }
    return left.original_name.localeCompare(right.original_name, "vi");
  });
}

function formatSize(bytes: number): string {
  if (bytes < 1024) {
    return `${bytes} B`;
  }
  if (bytes < 1024 * 1024) {
    return `${Math.round(bytes / 1024)} KB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function WorkspaceSidebar({
  workspaces,
  workspacesLoading,
  selectedWorkspaceId,
  onSelectWorkspace,
  onDeleteWorkspace,
  onCreateWorkspace,
  conversations,
  conversationsLoading,
  selectedConversationId,
  historyDisabled,
  onSelectConversation,
  onDeleteConversation,
  onNewConversation,
  files,
  filesLoading,
  uploadBusy,
  onUpload,
  onRetry,
  retryingId,
  onDeleteFile,
  onClean,
  cleaningId,
  onExportFile,
  exportingFileId,
  error,
  notice,
  openOnMobile,
  onClose,
}: Props) {
  const [name, setName] = useState("");
  const [creating, setCreating] = useState(false);
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [locallyDismissed, setLocallyDismissed] = useState<Set<string>>(
    () => new Set(),
  );
  const storedDismissed = useSyncExternalStore(
    subscribeDismissedCleaning,
    getDismissedCleaningSnapshot,
    () => "[]",
  );
  const dismissedCleaningIds = new Set([
    ...parseDismissedCleaning(storedDismissed),
    ...locallyDismissed,
  ]);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const asideRef = useRef<HTMLElement>(null);

  useEffect(() => {
    if (openOnMobile) {
      asideRef.current?.scrollTo({ top: 0 });
    }
  }, [openOnMobile]);

  const dismissCleaning = (fileId: string) => {
    setLocallyDismissed((current) => {
      const next = new Set(current);
      next.add(fileId);
      return next;
    });
    try {
      const stored = parseDismissedCleaning(
        window.localStorage.getItem(CLEANING_DISMISSED_STORAGE_KEY) ?? "[]",
      );
      stored.add(fileId);
      window.localStorage.setItem(
        CLEANING_DISMISSED_STORAGE_KEY,
        JSON.stringify([...stored]),
      );
    } catch {
      // Ignore unavailable local storage.
    }
  };

  const handleCreate = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const trimmed = name.trim();
    if (!trimmed || creating) {
      return;
    }
    setCreating(true);
    try {
      await onCreateWorkspace(trimmed);
      setName("");
      setShowCreateForm(false);
    } finally {
      setCreating(false);
    }
  };

  const orderedFiles = sortFiles(files);

  return (
    <aside
      ref={asideRef}
      id="workspace-sidebar"
      aria-label="Không gian làm việc và tệp"
      className={`min-h-0 flex-col border-line bg-surface ${
        openOnMobile
          ? "fixed inset-y-0 left-0 z-40 flex w-[min(22rem,92vw)] overflow-y-auto border-r shadow-xl lg:static lg:z-auto lg:w-auto lg:shrink-0 lg:overflow-y-auto lg:border-r lg:shadow-none"
          : "hidden overflow-y-auto border-r lg:flex"
      }`}
    >
      <div className="shrink-0 border-b border-line p-3">
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-ink">
            Không gian làm việc
          </h2>
          <button
            type="button"
            className="min-h-8 rounded-md border border-line bg-surface px-2 text-xs font-semibold text-ink hover:bg-surface-muted lg:hidden"
            onClick={onClose}
          >
            Đóng
          </button>
        </div>
        {workspacesLoading ? (
          <p className="mt-1 text-xs text-muted" role="status">
            Đang tải không gian làm việc...
          </p>
        ) : workspaces.length > 0 ? (
          <div className="mt-2">
            <label className="block text-xs font-medium text-muted">
              Chọn không gian
              <select
                className="mt-1 min-h-11 w-full rounded-md border border-line-strong bg-surface px-2 text-sm text-ink"
                value={selectedWorkspaceId ?? ""}
                onChange={(event) => onSelectWorkspace(event.target.value)}
              >
                {workspaces.map((workspace) => (
                  <option key={workspace.id} value={workspace.id}>
                    {workspace.name}
                  </option>
                ))}
              </select>
            </label>
          </div>
        ) : (
          <p className="mt-1 text-xs text-muted">
            Chưa có không gian làm việc. Tạo một không gian để bắt đầu.
          </p>
        )}

        {!workspacesLoading ? (
          <div className="mt-1.5 flex flex-nowrap items-center gap-1.5">
            {workspaces.length > 0 ? (
              <button
                type="button"
                disabled={!selectedWorkspaceId}
                onClick={onDeleteWorkspace}
                className="min-h-8 min-w-0 flex-1 truncate rounded-md border border-danger-ink/50 px-1.5 text-xs font-semibold whitespace-nowrap text-danger-ink hover:bg-danger-bg disabled:cursor-not-allowed disabled:opacity-50"
              >
                Xóa không gian
              </button>
            ) : null}
            <button
              type="button"
              aria-expanded={showCreateForm}
              aria-controls="create-workspace-form"
              className="min-h-8 min-w-0 flex-1 truncate rounded-md border border-line bg-surface px-1.5 text-xs font-semibold whitespace-nowrap text-ink hover:bg-surface-muted"
              onClick={() => setShowCreateForm((current) => !current)}
            >
              {showCreateForm ? "Ẩn tạo không gian" : "Tạo không gian mới"}
            </button>
          </div>
        ) : null}

        {showCreateForm ? (
          <form
            id="create-workspace-form"
            className="mt-2"
            onSubmit={handleCreate}
          >
            <label className="block text-xs font-medium text-muted">
              Tên không gian mới
              <input
                className="mt-1 min-h-11 w-full rounded-md border border-line-strong bg-surface px-2 text-sm text-ink"
                value={name}
                onChange={(event) => setName(event.target.value)}
                placeholder="Ví dụ: Cửa hàng Minh An"
                maxLength={200}
                disabled={creating}
              />
            </label>
            <button
              type="submit"
              className="mt-2 min-h-11 w-full rounded-md bg-accent px-3 text-sm font-semibold text-on-accent hover:bg-accent-strong disabled:cursor-not-allowed disabled:opacity-50"
              disabled={creating || !name.trim()}
            >
              {creating ? "Đang tạo..." : "Tạo không gian"}
            </button>
          </form>
        ) : null}
      </div>

      <ConversationHistory
        conversations={conversations}
        loading={conversationsLoading}
        selectedConversationId={selectedConversationId}
        disabled={historyDisabled || !selectedWorkspaceId}
        onSelectConversation={onSelectConversation}
        onDeleteConversation={onDeleteConversation}
        onNewConversation={onNewConversation}
      />

      <div className="flex min-h-[24rem] shrink-0 flex-col p-3">
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-ink">Tài liệu</h2>
          <span className="text-xs text-muted tabular-nums">
            {files.length} tệp
          </span>
        </div>

        <label className="mt-2 block text-xs font-medium text-muted">
          Tải tệp lên (PDF, DOCX, XLSX, CSV; tối đa 20 MB)
          <input
            ref={fileInputRef}
            type="file"
            multiple
            accept=".pdf,.docx,.xlsx,.csv"
            tabIndex={-1}
            className="sr-only"
            disabled={!selectedWorkspaceId || uploadBusy}
            onChange={(event) => {
              const selected = event.target.files;
              if (selected && selected.length > 0) {
                void onUpload(selected);
              }
              event.target.value = "";
            }}
          />
        </label>
        <button
          type="button"
          className="mt-1 min-h-11 w-full rounded-md border border-line bg-surface px-3 text-sm font-semibold text-ink hover:bg-surface-muted disabled:cursor-not-allowed disabled:opacity-50"
          disabled={!selectedWorkspaceId || uploadBusy}
          onClick={() => fileInputRef.current?.click()}
        >
          {uploadBusy ? "Đang tải tệp lên..." : "Chọn tệp để tải lên"}
        </button>
        <p className="mt-1.5 text-xs leading-relaxed text-muted">
          Nội dung tệp được gửi tới nhà cung cấp AI bên ngoài.{" "}
          <Link
            href="/privacy"
            className="inline-flex min-h-6 items-center text-accent-strong underline underline-offset-2 hover:text-ink"
          >
            Chính sách dữ liệu
          </Link>
        </p>

        {notice ? (
          <p
            role="status"
            className="mt-2 rounded-md bg-accent-soft px-2 py-1.5 text-xs whitespace-pre-line text-accent-strong"
          >
            {notice}
          </p>
        ) : null}

        {error ? (
          <p
            role="alert"
            className="mt-2 rounded-md bg-danger-bg px-2 py-1.5 text-xs whitespace-pre-line text-danger-ink"
          >
            {error}
          </p>
        ) : null}

        <div className="mt-3">
          {!selectedWorkspaceId ? (
            <p className="text-xs text-muted">
              Tạo không gian làm việc để tải tài liệu lên.
            </p>
          ) : filesLoading ? (
            <p className="text-xs text-muted" role="status">
              Đang tải danh sách tệp...
            </p>
          ) : files.length === 0 ? (
            <p className="text-xs text-muted">
              Chưa có tệp nào. Tải hợp đồng, bảng giá hoặc bảng tính lên để bắt
              đầu.
            </p>
          ) : (
            <ul className="divide-y divide-line">
              {orderedFiles.map((file) => (
                <li key={file.id} className="py-2">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p
                        title={file.original_name}
                        className="line-clamp-2 break-words text-xs font-medium text-ink [overflow-wrap:anywhere]"
                      >
                        {file.original_name}
                      </p>
                      <p className="mt-0.5 text-xs text-muted tabular-nums">
                        {file.file_type.toUpperCase()} ·{" "}
                        {formatSize(file.size_bytes)}
                      </p>
                    </div>
                    <span
                      className={`shrink-0 rounded px-1.5 py-0.5 text-xs font-medium ${STATUS_CLASS[file.status]}`}
                    >
                      {STATUS_LABEL[file.status]}
                    </span>
                  </div>
                  <div className="mt-1 flex flex-wrap items-center gap-1.5">
                    {file.status === "ready" &&
                    (file.file_type === "xlsx" || file.file_type === "csv") ? (
                      <button
                        type="button"
                        className="min-h-8 rounded-md border border-line px-2 text-xs font-semibold text-ink hover:bg-surface-muted disabled:cursor-not-allowed disabled:opacity-50"
                        disabled={exportingFileId === file.id}
                        onClick={() =>
                          void onExportFile(file.id, file.original_name)
                        }
                      >
                        {exportingFileId === file.id
                          ? "Đang xuất..."
                          : "Xuất XLSX"}
                      </button>
                    ) : null}
                    <button
                      type="button"
                      aria-label={`Xóa tệp ${file.original_name}`}
                      className="min-h-8 rounded-md border border-danger-ink/50 px-2 text-xs font-semibold text-danger-ink hover:bg-danger-bg"
                      onClick={() => onDeleteFile(file.id)}
                    >
                      Xóa
                    </button>
                  </div>
                  {file.status === "failed" && file.retryable ? (
                    <div className="mt-1.5">
                      {file.error_message ? (
                        <p className="text-xs text-danger-ink">
                          {file.error_message}
                        </p>
                      ) : null}
                      <button
                        type="button"
                        className="mt-1 min-h-8 rounded-md border border-line px-2 text-xs font-semibold text-ink hover:bg-surface-muted disabled:opacity-50"
                        disabled={retryingId === file.id}
                        onClick={() => void onRetry(file.id)}
                      >
                        {retryingId === file.id ? "Đang thử lại..." : "Thử lại"}
                      </button>
                    </div>
                  ) : null}
                  {file.status === "ready" &&
                  file.detected_problems.length > 0 &&
                  !file.clean_applied &&
                  !dismissedCleaningIds.has(file.id) ? (
                    <div
                      role="group"
                      aria-label={`Đề xuất làm sạch dữ liệu cho ${file.original_name}`}
                      className="mt-1.5 rounded-md border border-warn-ink/40 bg-warn-bg px-2 py-1.5 text-warn-ink"
                    >
                      <p className="text-xs font-semibold">
                        Phát hiện lỗi định dạng
                      </p>
                      <ul className="mt-1 list-disc space-y-0.5 pl-4 text-xs leading-snug">
                        {file.detected_problems.slice(0, 3).map((problem) => (
                          <li key={problem}>{problem}</li>
                        ))}
                        {file.detected_problems.length > 3 ? (
                          <li className="list-none">
                            +{file.detected_problems.length - 3} lỗi khác
                          </li>
                        ) : null}
                      </ul>
                      <p className="mt-1 text-xs leading-snug">
                        Làm sạch trên bản sao? Tệp gốc không bị thay đổi.
                      </p>
                      {Object.keys(file.cleaning_preview).length > 0 ? (
                        <div className="mt-1.5 space-y-0.5 border-t border-warn-ink/20 pt-1.5 text-xs leading-snug">
                          {Object.entries(file.cleaning_preview)
                            .slice(0, 3)
                            .map(([column, examples]) => (
                              <p
                                key={column}
                                className="break-words tabular-nums"
                              >
                                <span className="font-semibold">{column}:</span>{" "}
                                {examples.join("; ")}
                              </p>
                            ))}
                        </div>
                      ) : null}
                      <div className="mt-1.5 flex flex-wrap gap-1.5">
                        <button
                          type="button"
                          className="min-h-8 rounded-md bg-accent px-2 text-xs font-semibold text-on-accent hover:bg-accent-strong disabled:cursor-not-allowed disabled:opacity-50"
                          disabled={cleaningId === file.id}
                          aria-busy={cleaningId === file.id}
                          onClick={() => void onClean(file.id)}
                        >
                          {cleaningId === file.id
                            ? "Đang làm sạch..."
                            : "Làm sạch bản sao"}
                        </button>
                        <button
                          type="button"
                          className="min-h-8 rounded-md border border-line bg-surface px-2 text-xs font-semibold text-ink hover:bg-surface-muted disabled:cursor-not-allowed disabled:opacity-50"
                          disabled={cleaningId === file.id}
                          onClick={() => dismissCleaning(file.id)}
                        >
                          Giữ nguyên
                        </button>
                      </div>
                    </div>
                  ) : file.status === "ready" && file.clean_applied ? (
                    <p className="mt-1 text-xs text-muted">
                      Đã làm sạch bản sao
                    </p>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </aside>
  );
}
