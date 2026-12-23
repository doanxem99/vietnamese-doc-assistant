"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { ChatPanel, type ChatMessage } from "@/components/ChatPanel";
import { CitationPanel } from "@/components/CitationPanel";
import { WorkspaceSidebar } from "@/components/WorkspaceSidebar";
import {
  askQuestionStream,
  cleanFile,
  createWorkspace,
  listFiles,
  listWorkspaces,
  retryFile,
  submitFeedback,
  uploadFile,
  type Citation,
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
  const [sidebarError, setSidebarError] = useState<string | null>(null);
  const [uploadBusy, setUploadBusy] = useState(false);
  const [retryingId, setRetryingId] = useState<string | null>(null);
  const [cleaningId, setCleaningId] = useState<string | null>(null);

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
        await uploadFile(selectedWorkspaceId, file);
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

  const handleAsk = async () => {
    const trimmed = question.trim();
    if (!selectedWorkspaceId || asking || !trimmed) {
      return;
    }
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
      await askQuestionStream(selectedWorkspaceId, trimmed, {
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
            error: null,
          }));
        },
      });
    } catch (error: unknown) {
      updateAssistant(assistantId, (message) => ({
        ...message,
        pending: false,
        error:
          error instanceof Error
            ? error.message
            : "Không nhận được câu trả lời. Vui lòng thử lại.",
      }));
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
            <Link
              href="/privacy"
              className="font-medium text-accent-strong underline underline-offset-2 hover:text-ink"
            >
              Dữ liệu
            </Link>
            <Link
              href="/account"
              className="max-w-[12rem] truncate font-medium text-accent-strong underline underline-offset-2 hover:text-ink"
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
            setMessages([]);
          }}
          onCreateWorkspace={handleCreateWorkspace}
          files={files}
          filesLoading={filesLoading}
          uploadBusy={uploadBusy}
          onUpload={handleUpload}
          onRetry={handleRetry}
          retryingId={retryingId}
          onClean={handleClean}
          cleaningId={cleaningId}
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
        />
        <CitationPanel
          citation={selectedCitation}
          citationNumber={selectedCitationNumber}
        />
      </main>
    </div>
  );
}
