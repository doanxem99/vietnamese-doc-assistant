"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { ChatPanel, type ChatMessage } from "@/components/ChatPanel";
import { CitationPanel } from "@/components/CitationPanel";
import { WorkspaceSidebar } from "@/components/WorkspaceSidebar";
import {
  ApiError,
  askQuestionStream,
  cleanFile,
  createWorkspace,
  deleteConversation,
  deleteFile,
  deleteWorkspace,
  downloadConversationExport,
  downloadTableExport,
  getConversation,
  listConversations,
  listFiles,
  listWorkspaces,
  retryFile,
  submitFeedback,
  uploadFile,
  type Citation,
  type Conversation,
  type ConversationMessage,
  type FileRecord,
  type Workspace,
} from "@/lib/api";
import { useCurrentUser } from "@/lib/auth-client";

function makeId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return crypto.randomUUID();
  }
  return `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function toChatMessage(message: ConversationMessage): ChatMessage {
  return {
    id: message.id,
    role: message.role,
    content: message.content,
    citations: message.citations,
    artifacts: message.artifacts,
    runId: message.run_id ?? undefined,
    pending: false,
    error: null,
    verifierPassed: message.verifier_passed ?? undefined,
    limitReached: message.limit_reached ?? false,
    usage:
      message.role === "assistant"
        ? {
            totalTokens: message.total_tokens ?? 0,
            costUsd: message.cost_usd ?? null,
            totalSeconds: message.total_seconds ?? 0,
            model: message.model ?? message.routing_decision?.model ?? null,
            routingDecision: message.routing_decision ?? null,
          }
        : undefined,
  };
}

export default function HomePage() {
  const router = useRouter();
  const { user, loading: authLoading } = useCurrentUser();
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [workspacesLoading, setWorkspacesLoading] = useState(true);
  const [selectedWorkspaceId, setSelectedWorkspaceId] = useState<string | null>(
    null,
  );
  const [files, setFiles] = useState<FileRecord[]>([]);
  const [filesLoading, setFilesLoading] = useState(false);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [conversationsLoading, setConversationsLoading] = useState(false);
  const [selectedConversationId, setSelectedConversationId] = useState<
    string | null
  >(null);
  const [sidebarError, setSidebarError] = useState<string | null>(null);
  const [uploadBusy, setUploadBusy] = useState(false);
  const [retryingId, setRetryingId] = useState<string | null>(null);
  const [cleaningId, setCleaningId] = useState<string | null>(null);
  const [exportingFileId, setExportingFileId] = useState<string | null>(null);
  const [exportingFormat, setExportingFormat] = useState<"docx" | "pdf" | null>(
    null,
  );
  const [exportError, setExportError] = useState<string | null>(null);

  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [selectedCitation, setSelectedCitation] = useState<Citation | null>(
    null,
  );
  const [selectedCitationNumber, setSelectedCitationNumber] = useState<
    number | null
  >(null);

  useEffect(() => {
    if (!authLoading && !user) {
      router.replace("/login");
    }
  }, [authLoading, user, router]);

  useEffect(() => {
    let cancelled = false;
    if (!user) {
      return () => {
        cancelled = true;
      };
    }
    setWorkspacesLoading(true);
    listWorkspaces()
      .then((items) => {
        if (cancelled) {
          return;
        }
        setWorkspaces(items);
        setSelectedWorkspaceId(items[0]?.id ?? null);
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setSidebarError(
            error instanceof Error
              ? error.message
              : "Không tải được không gian làm việc.",
          );
        }
      })
      .finally(() => {
        if (!cancelled) {
          setWorkspacesLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [user]);

  const refreshFiles = useCallback(async (workspaceId: string) => {
    try {
      const items = await listFiles(workspaceId);
      setFiles(items);
      setSidebarError(null);
    } catch (error: unknown) {
      setSidebarError(
        error instanceof Error
          ? error.message
          : "Không tải được danh sách tệp.",
      );
    }
  }, []);

  useEffect(() => {
    if (!selectedWorkspaceId) {
      setFiles([]);
      setConversations([]);
      return;
    }
    let cancelled = false;
    setFilesLoading(true);
    setSelectedCitation(null);
    setSelectedCitationNumber(null);
    listFiles(selectedWorkspaceId)
      .then((items) => {
        if (!cancelled) {
          setFiles(items);
          setSidebarError(null);
        }
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setSidebarError(
            error instanceof Error
              ? error.message
              : "Không tải được danh sách tệp.",
          );
        }
      })
      .finally(() => {
        if (!cancelled) {
          setFilesLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [selectedWorkspaceId]);

  const refreshConversations = useCallback(async (workspaceId: string) => {
    try {
      const items = await listConversations(workspaceId);
      setConversations(items);
    } catch (error: unknown) {
      setSidebarError(
        error instanceof Error
          ? error.message
          : "Không tải được lịch sử trò chuyện.",
      );
    }
  }, []);

  useEffect(() => {
    if (!selectedWorkspaceId) {
      setConversations([]);
      setConversationsLoading(false);
      return;
    }
    let cancelled = false;
    setConversationsLoading(true);
    listConversations(selectedWorkspaceId)
      .then((items) => {
        if (!cancelled) {
          setConversations(items);
        }
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setSidebarError(
            error instanceof Error
              ? error.message
              : "Không tải được lịch sử trò chuyện.",
          );
        }
      })
      .finally(() => {
        if (!cancelled) {
          setConversationsLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [selectedWorkspaceId]);

  useEffect(() => {
    if (!selectedWorkspaceId) {
      return;
    }
    const hasPending = files.some(
      (file) => file.status === "queued" || file.status === "processing",
    );
    if (!hasPending) {
      return;
    }
    const timer = window.setInterval(() => {
      void refreshFiles(selectedWorkspaceId);
    }, 2000);
    return () => window.clearInterval(timer);
  }, [files, refreshFiles, selectedWorkspaceId]);

  const handleCreateWorkspace = async (name: string) => {
    try {
      const workspace = await createWorkspace(name);
      setWorkspaces((current) => [...current, workspace]);
      setSelectedWorkspaceId(workspace.id);
      setSelectedConversationId(null);
      setMessages([]);
      setSelectedCitation(null);
      setSelectedCitationNumber(null);
      setSidebarError(null);
    } catch (error: unknown) {
      setSidebarError(
        error instanceof Error
          ? error.message
          : "Không tạo được không gian làm việc.",
      );
    }
  };

  const handleUpload = async (selectedFiles: FileList) => {
    if (!selectedWorkspaceId || uploadBusy) {
      return;
    }
    setUploadBusy(true);
    setSidebarError(null);
    try {
      for (const file of Array.from(selectedFiles)) {
        try {
          await uploadFile(selectedWorkspaceId, file);
        } catch (error: unknown) {
          if (error instanceof ApiError && error.status === 409) {
            if (
              window.confirm(
                `Tệp "${file.name}" đã tồn tại. Thay bằng bản mới?`,
              )
            ) {
              await uploadFile(selectedWorkspaceId, file, { replace: true });
            }
            continue;
          }
          throw error;
        }
      }
      await refreshFiles(selectedWorkspaceId);
    } catch (error: unknown) {
      setSidebarError(
        error instanceof Error ? error.message : "Không tải được tệp lên.",
      );
      await refreshFiles(selectedWorkspaceId);
    } finally {
      setUploadBusy(false);
    }
  };

  const handleDeleteFile = async (fileId: string) => {
    if (!selectedWorkspaceId || !window.confirm("Xóa tệp này?")) {
      return;
    }
    try {
      await deleteFile(selectedWorkspaceId, fileId);
      await refreshFiles(selectedWorkspaceId);
    } catch (error: unknown) {
      setSidebarError(
        error instanceof Error ? error.message : "Không thể xóa tệp.",
      );
    }
  };

  const handleDeleteConversation = async (conversationId: string) => {
    if (!selectedWorkspaceId || !window.confirm("Xóa cuộc trò chuyện này?")) {
      return;
    }
    try {
      await deleteConversation(selectedWorkspaceId, conversationId);
      if (selectedConversationId === conversationId) {
        setSelectedConversationId(null);
        setMessages([]);
      }
      await refreshConversations(selectedWorkspaceId);
    } catch (error: unknown) {
      setSidebarError(
        error instanceof Error
          ? error.message
          : "Không thể xóa cuộc trò chuyện.",
      );
    }
  };

  const handleDeleteWorkspace = async () => {
    if (
      !selectedWorkspaceId ||
      !window.confirm("Xóa không gian làm việc và toàn bộ dữ liệu bên trong?")
    ) {
      return;
    }
    try {
      await deleteWorkspace(selectedWorkspaceId);
      const items = await listWorkspaces();
      setWorkspaces(items);
      setSelectedWorkspaceId(items[0]?.id ?? null);
      setSelectedConversationId(null);
      setFiles([]);
      setConversations([]);
      setMessages([]);
      setSelectedCitation(null);
      setSelectedCitationNumber(null);
    } catch (error: unknown) {
      setSidebarError(
        error instanceof Error
          ? error.message
          : "Không thể xóa không gian làm việc.",
      );
    }
  };

  const handleRetry = async (fileId: string) => {
    if (!selectedWorkspaceId) {
      return;
    }
    setRetryingId(fileId);
    setSidebarError(null);
    try {
      await retryFile(selectedWorkspaceId, fileId);
      await refreshFiles(selectedWorkspaceId);
    } catch (error: unknown) {
      setSidebarError(
        error instanceof Error ? error.message : "Không thử lại được tệp.",
      );
    } finally {
      setRetryingId(null);
    }
  };

  const handleClean = async (fileId: string) => {
    if (!selectedWorkspaceId) {
      return;
    }
    setCleaningId(fileId);
    setSidebarError(null);
    try {
      await cleanFile(selectedWorkspaceId, fileId);
      await refreshFiles(selectedWorkspaceId);
    } catch (error: unknown) {
      setSidebarError(
        error instanceof Error ? error.message : "Không làm sạch được tệp.",
      );
    } finally {
      setCleaningId(null);
    }
  };

  const handleExportFile = async (fileId: string, originalName: string) => {
    if (!selectedWorkspaceId || exportingFileId) {
      return;
    }
    setExportingFileId(fileId);
    setSidebarError(null);
    try {
      await downloadTableExport(selectedWorkspaceId, fileId, originalName);
    } catch (error: unknown) {
      setSidebarError(
        error instanceof Error ? error.message : "Không thể xuất bảng tính.",
      );
    } finally {
      setExportingFileId(null);
    }
  };

  const handleExportConversation = async (format: "docx" | "pdf") => {
    if (!selectedWorkspaceId || !selectedConversationId || exportingFormat) {
      return;
    }
    setExportingFormat(format);
    setExportError(null);
    try {
      await downloadConversationExport(
        selectedWorkspaceId,
        selectedConversationId,
        format,
      );
    } catch (error: unknown) {
      setExportError(
        error instanceof Error ? error.message : "Không thể xuất hội thoại.",
      );
    } finally {
      setExportingFormat(null);
    }
  };

  const handleFeedback = async (
    runId: string,
    rating: 1 | -1,
    note: string,
  ) => {
    if (!selectedWorkspaceId) {
      throw new Error("Chưa chọn không gian làm việc.");
    }
    await submitFeedback(selectedWorkspaceId, runId, rating, note);
  };

  const updateAssistant = (
    assistantId: string,
    update: (message: ChatMessage) => ChatMessage,
  ) => {
    setMessages((current) =>
      current.map((message) =>
        message.id === assistantId ? update(message) : message,
      ),
    );
  };

  const handleSelectConversation = async (conversationId: string) => {
    if (!selectedWorkspaceId || asking) {
      return;
    }
    setSelectedConversationId(conversationId);
    setSelectedCitation(null);
    setSelectedCitationNumber(null);
    setExportError(null);
    setSidebarError(null);
    try {
      const detail = await getConversation(selectedWorkspaceId, conversationId);
      setMessages(detail.messages.map(toChatMessage));
    } catch (error: unknown) {
      setSelectedConversationId(null);
      setMessages([]);
      setSidebarError(
        error instanceof Error
          ? error.message
          : "Không tải được cuộc trò chuyện.",
      );
    }
  };

  const handleNewConversation = () => {
    if (asking) {
      return;
    }
    setSelectedConversationId(null);
    setMessages([]);
    setSelectedCitation(null);
    setSelectedCitationNumber(null);
    setExportError(null);
    setSidebarError(null);
  };

  const handleAsk = async () => {
    const trimmed = question.trim();
    if (!selectedWorkspaceId || asking || !trimmed) {
      return;
    }
    const workspaceId = selectedWorkspaceId;
    const assistantId = makeId();
    const userMessage: ChatMessage = {
      id: makeId(),
      role: "user",
      content: trimmed,
      citations: [],
      artifacts: [],
    };
    const assistantMessage: ChatMessage = {
      id: assistantId,
      role: "assistant",
      content: "",
      citations: [],
      artifacts: [],
      pending: true,
    };
    setMessages((current) => [...current, userMessage, assistantMessage]);
    setQuestion("");
    setAsking(true);
    setSelectedCitation(null);
    setSelectedCitationNumber(null);
    try {
      await askQuestionStream(
        workspaceId,
        trimmed,
        {
          onDelta: (text) => {
            updateAssistant(assistantId, (message) => ({
              ...message,
              content: message.content + text,
            }));
          },
          onCitations: (citations) => {
            updateAssistant(assistantId, (message) => ({
              ...message,
              citations,
            }));
          },
          onArtifacts: (artifacts) => {
            updateAssistant(assistantId, (message) => ({
              ...message,
              artifacts,
            }));
          },
          onDone: (payload) => {
            updateAssistant(assistantId, (message) => ({
              ...message,
              content: payload.answer || message.content,
              runId: payload.run_id,
              pending: false,
              refusal: payload.refusal,
              verifierPassed: payload.verifier_passed,
              limitReached: payload.limit_reached,
              error: null,
              usage: {
                totalTokens: payload.total_tokens,
                costUsd: payload.cost_usd ?? null,
                totalSeconds: payload.total_seconds,
                model: payload.model ?? payload.routing_decision?.model ?? null,
                routingDecision: payload.routing_decision ?? null,
              },
            }));
            setSelectedConversationId(payload.conversation_id);
          },
        },
        { conversationId: selectedConversationId },
      );
      await refreshConversations(workspaceId);
    } catch (error: unknown) {
      updateAssistant(assistantId, (message) => ({
        ...message,
        pending: false,
        error:
          error instanceof Error
            ? error.message
            : "Không nhận được câu trả lời. Vui lòng thử lại.",
      }));
      await refreshConversations(workspaceId);
    } finally {
      setAsking(false);
    }
  };

  const handleCitationSelect = (citation: Citation) => {
    setSelectedCitation(citation);
    const reversed = [...messages].reverse();
    const owner = reversed.find((message) =>
      message.citations.some((item) => item.chunk_id === citation.chunk_id),
    );
    const index = owner
      ? owner.citations.findIndex((item) => item.chunk_id === citation.chunk_id)
      : -1;
    setSelectedCitationNumber(index >= 0 ? index + 1 : null);
  };

  const filesReady = files.some((file) => file.status === "ready");

  if (authLoading || !user) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-bg">
        <p className="text-sm text-muted" role="status">
          Đang kiểm tra đăng nhập...
        </p>
      </div>
    );
  }

  return (
    <div className="flex min-h-screen flex-col bg-bg lg:h-screen lg:min-h-0 lg:overflow-hidden">
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-line bg-surface px-3 py-2">
        <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
          <h1 className="text-base font-semibold text-ink">Trợ lý tài liệu</h1>
          <p className="text-xs text-muted">
            Hỏi đáp có trích dẫn cho doanh nghiệp nhỏ
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-muted">
          <span>Dữ liệu mẫu trong hệ thống là dữ liệu tổng hợp</span>
          <nav aria-label="Tài khoản" className="flex items-center gap-2">
            {user.is_admin ? (
              <Link
                href="/admin"
                className="inline-flex min-h-8 items-center font-medium text-accent-strong underline underline-offset-2 hover:text-ink"
              >
                Quản trị
              </Link>
            ) : null}
            <Link
              href="/privacy"
              className="inline-flex min-h-8 items-center font-medium text-accent-strong underline underline-offset-2 hover:text-ink"
            >
              Dữ liệu
            </Link>
            <Link
              href="/account"
              className="inline-flex min-h-8 max-w-[12rem] items-center truncate font-medium text-accent-strong underline underline-offset-2 hover:text-ink"
            >
              {user.email}
            </Link>
          </nav>
        </div>
      </header>

      <main className="grid min-h-0 flex-1 grid-cols-1 lg:grid-cols-[minmax(240px,280px)_minmax(0,1fr)_minmax(260px,340px)] lg:overflow-hidden">
        <WorkspaceSidebar
          workspaces={workspaces}
          workspacesLoading={workspacesLoading}
          selectedWorkspaceId={selectedWorkspaceId}
          onSelectWorkspace={(id) => {
            setSelectedWorkspaceId(id);
            setSelectedConversationId(null);
            setConversations([]);
            setMessages([]);
          }}
          onCreateWorkspace={handleCreateWorkspace}
          conversations={conversations}
          conversationsLoading={conversationsLoading}
          selectedConversationId={selectedConversationId}
          historyDisabled={asking}
          onSelectConversation={(conversationId) => {
            void handleSelectConversation(conversationId);
          }}
          onDeleteConversation={(conversationId) => {
            void handleDeleteConversation(conversationId);
          }}
          onNewConversation={handleNewConversation}
          onDeleteWorkspace={() => {
            void handleDeleteWorkspace();
          }}
          onDeleteFile={(fileId) => {
            void handleDeleteFile(fileId);
          }}
          files={files}
          filesLoading={filesLoading}
          uploadBusy={uploadBusy}
          onUpload={handleUpload}
          onRetry={handleRetry}
          retryingId={retryingId}
          onClean={handleClean}
          cleaningId={cleaningId}
          onExportFile={handleExportFile}
          exportingFileId={exportingFileId}
          error={sidebarError}
        />
        <ChatPanel
          workspaceSelected={Boolean(selectedWorkspaceId)}
          filesReady={filesReady}
          messages={messages}
          question={question}
          onQuestionChange={setQuestion}
          onAsk={handleAsk}
          asking={asking}
          onCitationSelect={handleCitationSelect}
          selectedCitationId={selectedCitation?.chunk_id ?? null}
          onFeedback={handleFeedback}
          canExportConversation={
            Boolean(selectedConversationId) && messages.length > 0
          }
          onExportConversation={handleExportConversation}
          exportingFormat={exportingFormat}
          exportError={exportError}
        />
        <CitationPanel
          citation={selectedCitation}
          citationNumber={selectedCitationNumber}
        />
      </main>
    </div>
  );
}
