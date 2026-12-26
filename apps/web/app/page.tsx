"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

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

const ALLOWED_UPLOAD_EXTENSIONS = new Set([".pdf", ".docx", ".xlsx", ".csv"]);
const MAX_UPLOAD_BYTES = 20 * 1024 * 1024;
const WORKSPACE_QUERY_PARAM = "workspace";
const CONVERSATION_QUERY_PARAM = "conversation";

function makeId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return crypto.randomUUID();
  }
  return `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function errorMessage(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback;
}

function validateUploadFile(file: File): string | null {
  const dotIndex = file.name.lastIndexOf(".");
  const extension =
    dotIndex >= 0 ? file.name.slice(dotIndex).toLowerCase() : "";
  if (!ALLOWED_UPLOAD_EXTENSIONS.has(extension)) {
    return "định dạng không được hỗ trợ (chỉ nhận PDF, DOCX, XLSX, CSV)";
  }
  if (file.size === 0) {
    return "tệp rỗng";
  }
  if (file.size > MAX_UPLOAD_BYTES) {
    return "vượt quá 20 MB";
  }
  return null;
}

function readInitialSelection(): {
  workspaceId: string | null;
  conversationId: string | null;
} {
  if (typeof window === "undefined") {
    return { workspaceId: null, conversationId: null };
  }
  const params = new URLSearchParams(window.location.search);
  return {
    workspaceId: params.get(WORKSPACE_QUERY_PARAM),
    conversationId: params.get(CONVERSATION_QUERY_PARAM),
  };
}

function syncSelectionUrl(
  workspaceId: string | null,
  conversationId: string | null,
): void {
  if (typeof window === "undefined") {
    return;
  }
  const url = new URL(window.location.href);
  if (workspaceId) {
    url.searchParams.set(WORKSPACE_QUERY_PARAM, workspaceId);
  } else {
    url.searchParams.delete(WORKSPACE_QUERY_PARAM);
  }
  if (workspaceId && conversationId) {
    url.searchParams.set(CONVERSATION_QUERY_PARAM, conversationId);
  } else {
    url.searchParams.delete(CONVERSATION_QUERY_PARAM);
  }
  const next = `${url.pathname}${url.search}${url.hash}`;
  const current = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  if (next !== current) {
    window.history.replaceState(window.history.state, "", next);
  }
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
    feedbackRating: message.feedback_rating ?? undefined,
    feedbackNote: message.feedback_note ?? null,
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
  const { user, loading: authLoading, unauthorized } = useCurrentUser();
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
  const [sidebarNotice, setSidebarNotice] = useState<string | null>(null);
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
  const [selectionInitialized, setSelectionInitialized] = useState(false);
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const selectedWorkspaceIdRef = useRef<string | null>(null);
  const conversationRequestRef = useRef(0);
  const askAbortRef = useRef<AbortController | null>(null);
  const activeAssistantIdRef = useRef<string | null>(null);

  const setSelectedWorkspace = useCallback((workspaceId: string | null) => {
    selectedWorkspaceIdRef.current = workspaceId;
    setSelectedWorkspaceId(workspaceId);
    setSelectedCitation(null);
    setSelectedCitationNumber(null);
    if (workspaceId) {
      setFilesLoading(true);
      setConversationsLoading(true);
    } else {
      setFiles([]);
      setConversations([]);
      setFilesLoading(false);
      setConversationsLoading(false);
    }
  }, []);

  const abortActiveAnswer = useCallback(() => {
    const controller = askAbortRef.current;
    askAbortRef.current = null;
    activeAssistantIdRef.current = null;
    if (controller) {
      controller.abort();
    }
    setAsking(false);
  }, []);

  const loadConversation = useCallback(
    async (workspaceId: string, conversationId: string) => {
      const requestId = conversationRequestRef.current + 1;
      conversationRequestRef.current = requestId;
      try {
        const detail = await getConversation(workspaceId, conversationId);
        if (
          conversationRequestRef.current !== requestId ||
          selectedWorkspaceIdRef.current !== workspaceId
        ) {
          return;
        }
        setMessages(detail.messages.map(toChatMessage));
      } catch (error: unknown) {
        if (
          conversationRequestRef.current !== requestId ||
          selectedWorkspaceIdRef.current !== workspaceId
        ) {
          return;
        }
        setSelectedConversationId(null);
        setMessages([]);
        setSidebarError(errorMessage(error, "Không tải được cuộc trò chuyện."));
      }
    },
    [],
  );

  useEffect(() => {
    if (!authLoading && !user && unauthorized) {
      router.replace("/login");
    }
  }, [authLoading, unauthorized, user, router]);

  useEffect(() => {
    return () => {
      askAbortRef.current?.abort();
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    if (!user) {
      return () => {
        cancelled = true;
      };
    }
    listWorkspaces()
      .then((items) => {
        if (cancelled) {
          return;
        }
        setWorkspaces(items);
        const urlSelection = readInitialSelection();
        const requestedWorkspace = urlSelection.workspaceId
          ? items.find((item) => item.id === urlSelection.workspaceId)
          : undefined;
        const workspaceId = requestedWorkspace?.id ?? items[0]?.id ?? null;
        setSelectedWorkspace(workspaceId);
        setSelectedConversationId(null);
        setConversations([]);
        setFiles([]);
        setMessages([]);
        setSelectedCitation(null);
        setSelectedCitationNumber(null);
        if (requestedWorkspace && urlSelection.conversationId) {
          setSelectedConversationId(urlSelection.conversationId);
          void loadConversation(
            requestedWorkspace.id,
            urlSelection.conversationId,
          );
        }
        setSelectionInitialized(true);
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setSidebarError(
            errorMessage(error, "Không tải được không gian làm việc."),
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
  }, [loadConversation, setSelectedWorkspace, user]);

  useEffect(() => {
    if (!selectionInitialized || !user) {
      return;
    }
    syncSelectionUrl(selectedWorkspaceId, selectedConversationId);
  }, [selectedConversationId, selectedWorkspaceId, selectionInitialized, user]);

  const refreshFiles = useCallback(async (workspaceId: string) => {
    try {
      const items = await listFiles(workspaceId);
      if (selectedWorkspaceIdRef.current !== workspaceId) {
        return;
      }
      setFiles(items);
    } catch (error: unknown) {
      if (selectedWorkspaceIdRef.current !== workspaceId) {
        return;
      }
      setSidebarError(errorMessage(error, "Không tải được danh sách tệp."));
    }
  }, []);

  useEffect(() => {
    if (!selectedWorkspaceId) {
      return;
    }
    let cancelled = false;
    listFiles(selectedWorkspaceId)
      .then((items) => {
        if (
          !cancelled &&
          selectedWorkspaceIdRef.current === selectedWorkspaceId
        ) {
          setFiles(items);
        }
      })
      .catch((error: unknown) => {
        if (
          !cancelled &&
          selectedWorkspaceIdRef.current === selectedWorkspaceId
        ) {
          setSidebarError(errorMessage(error, "Không tải được danh sách tệp."));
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
      if (selectedWorkspaceIdRef.current !== workspaceId) {
        return;
      }
      setConversations(items);
    } catch (error: unknown) {
      if (selectedWorkspaceIdRef.current !== workspaceId) {
        return;
      }
      setSidebarError(
        errorMessage(error, "Không tải được lịch sử trò chuyện."),
      );
    }
  }, []);

  useEffect(() => {
    if (!selectedWorkspaceId) {
      return;
    }
    let cancelled = false;
    listConversations(selectedWorkspaceId)
      .then((items) => {
        if (
          !cancelled &&
          selectedWorkspaceIdRef.current === selectedWorkspaceId
        ) {
          setConversations(items);
        }
      })
      .catch((error: unknown) => {
        if (
          !cancelled &&
          selectedWorkspaceIdRef.current === selectedWorkspaceId
        ) {
          setSidebarError(
            errorMessage(error, "Không tải được lịch sử trò chuyện."),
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
      abortActiveAnswer();
      conversationRequestRef.current += 1;
      setSelectedWorkspace(workspace.id);
      setSelectedConversationId(null);
      setConversations([]);
      setFiles([]);
      setMessages([]);
      setSelectedCitation(null);
      setSelectedCitationNumber(null);
      setExportError(null);
      setSidebarError(null);
      setSidebarNotice(null);
      setMobileSidebarOpen(false);
    } catch (error: unknown) {
      setSidebarError(
        errorMessage(error, "Không tạo được không gian làm việc."),
      );
    }
  };

  const handleUpload = async (selectedFiles: FileList) => {
    const workspaceId = selectedWorkspaceIdRef.current;
    if (!workspaceId || uploadBusy) {
      return;
    }
    const filesToUpload = Array.from(selectedFiles);
    if (filesToUpload.length === 0) {
      return;
    }
    setUploadBusy(true);
    setSidebarError(null);
    setSidebarNotice(null);
    const failures: string[] = [];
    let uploaded = 0;
    try {
      for (const file of filesToUpload) {
        const validationError = validateUploadFile(file);
        if (validationError) {
          failures.push(`${file.name}: ${validationError}`);
          continue;
        }
        try {
          await uploadFile(workspaceId, file);
          uploaded += 1;
        } catch (error: unknown) {
          if (error instanceof ApiError && error.status === 409) {
            if (
              window.confirm(
                `Tệp "${file.name}" đã tồn tại. Thay bằng bản mới?`,
              )
            ) {
              try {
                await uploadFile(workspaceId, file, { replace: true });
                uploaded += 1;
              } catch (replaceError: unknown) {
                failures.push(
                  `${file.name}: ${errorMessage(replaceError, "không tải được tệp")}`,
                );
              }
            } else {
              failures.push(`${file.name}: không thay thế tệp đã có`);
            }
            continue;
          }
          failures.push(
            `${file.name}: ${errorMessage(error, "không tải được tệp")}`,
          );
        }
      }
      await refreshFiles(workspaceId);
      if (selectedWorkspaceIdRef.current !== workspaceId) {
        return;
      }
      if (failures.length > 0) {
        setSidebarError(
          [
            `Đã tải ${uploaded}/${filesToUpload.length} tệp.`,
            ...failures.map((failure) => `- ${failure}`),
          ].join("\n"),
        );
      } else {
        setSidebarError(null);
        setSidebarNotice(`Đã tải ${uploaded}/${filesToUpload.length} tệp.`);
      }
    } finally {
      setUploadBusy(false);
    }
  };

  const handleDeleteFile = async (fileId: string) => {
    if (!selectedWorkspaceId || !window.confirm("Xóa tệp này?")) {
      return;
    }
    setSidebarNotice(null);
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
    const workspaceId = selectedWorkspaceIdRef.current;
    if (!workspaceId || !window.confirm("Xóa cuộc trò chuyện này?")) {
      return;
    }
    setSidebarNotice(null);
    try {
      await deleteConversation(workspaceId, conversationId);
      if (selectedWorkspaceIdRef.current !== workspaceId) {
        return;
      }
      if (selectedConversationId === conversationId) {
        conversationRequestRef.current += 1;
        setSelectedConversationId(null);
        setMessages([]);
      }
      await refreshConversations(workspaceId);
    } catch (error: unknown) {
      if (selectedWorkspaceIdRef.current !== workspaceId) {
        return;
      }
      setSidebarError(errorMessage(error, "Không thể xóa cuộc trò chuyện."));
    }
  };

  const handleDeleteWorkspace = async () => {
    const workspaceId = selectedWorkspaceIdRef.current;
    if (
      !workspaceId ||
      !window.confirm("Xóa không gian làm việc và toàn bộ dữ liệu bên trong?")
    ) {
      return;
    }
    abortActiveAnswer();
    conversationRequestRef.current += 1;
    setSidebarNotice(null);
    try {
      await deleteWorkspace(workspaceId);
      const items = await listWorkspaces();
      setWorkspaces(items);
      setSelectedWorkspace(items[0]?.id ?? null);
      setSelectedConversationId(null);
      setFiles([]);
      setConversations([]);
      setMessages([]);
      setSelectedCitation(null);
      setSelectedCitationNumber(null);
      setExportError(null);
      setSidebarError(null);
      setSidebarNotice(null);
      setMobileSidebarOpen(false);
    } catch (error: unknown) {
      setSidebarError(
        errorMessage(error, "Không thể xóa không gian làm việc."),
      );
    }
  };

  const handleRetry = async (fileId: string) => {
    if (!selectedWorkspaceId) {
      return;
    }
    setRetryingId(fileId);
    setSidebarError(null);
    setSidebarNotice(null);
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
    setSidebarNotice(null);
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
    setSidebarNotice(null);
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
    const workspaceId = selectedWorkspaceIdRef.current;
    if (!workspaceId) {
      throw new Error("Chưa chọn không gian làm việc.");
    }
    const record = await submitFeedback(workspaceId, runId, rating, note);
    if (selectedWorkspaceIdRef.current !== workspaceId) {
      return;
    }
    setMessages((current) =>
      current.map((message) =>
        message.runId === runId
          ? {
              ...message,
              feedbackRating: record.rating,
              feedbackNote: record.note,
            }
          : message,
      ),
    );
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

  const handleSelectConversation = (conversationId: string) => {
    const workspaceId = selectedWorkspaceIdRef.current;
    if (!workspaceId || asking) {
      return;
    }
    setSelectedConversationId(conversationId);
    setMessages([]);
    setSelectedCitation(null);
    setSelectedCitationNumber(null);
    setExportError(null);
    setSidebarError(null);
    setSidebarNotice(null);
    setMobileSidebarOpen(false);
    void loadConversation(workspaceId, conversationId);
  };

  const handleNewConversation = () => {
    if (asking) {
      return;
    }
    conversationRequestRef.current += 1;
    setSelectedConversationId(null);
    setMessages([]);
    setSelectedCitation(null);
    setSelectedCitationNumber(null);
    setExportError(null);
    setSidebarError(null);
    setSidebarNotice(null);
    setMobileSidebarOpen(false);
  };

  const handleSelectWorkspace = (workspaceId: string) => {
    if (!workspaceId || selectedWorkspaceIdRef.current === workspaceId) {
      return;
    }
    abortActiveAnswer();
    conversationRequestRef.current += 1;
    setSelectedWorkspace(workspaceId);
    setSelectedConversationId(null);
    setConversations([]);
    setFiles([]);
    setMessages([]);
    setSelectedCitation(null);
    setSelectedCitationNumber(null);
    setExportError(null);
    setSidebarError(null);
    setSidebarNotice(null);
    setMobileSidebarOpen(false);
  };

  const askQuestion = async (questionOverride?: string) => {
    const trimmed = (questionOverride ?? question).trim();
    const workspaceId = selectedWorkspaceIdRef.current;
    if (!workspaceId || asking || !trimmed) {
      return;
    }
    const controller = new AbortController();
    askAbortRef.current = controller;
    const assistantId = makeId();
    activeAssistantIdRef.current = assistantId;
    const isActive = () =>
      !controller.signal.aborted &&
      selectedWorkspaceIdRef.current === workspaceId;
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
          onConversation: (conversationId) => {
            if (!isActive()) {
              return;
            }
            setSelectedConversationId(conversationId);
          },
          onStatus: (status) => {
            if (!isActive()) {
              return;
            }
            updateAssistant(assistantId, (message) => ({
              ...message,
              status,
            }));
          },
          onDelta: (text) => {
            if (!isActive()) {
              return;
            }
            updateAssistant(assistantId, (message) => ({
              ...message,
              content: message.content + text,
            }));
          },
          onCitations: (citations) => {
            if (!isActive()) {
              return;
            }
            updateAssistant(assistantId, (message) => ({
              ...message,
              citations,
            }));
          },
          onArtifacts: (artifacts) => {
            if (!isActive()) {
              return;
            }
            updateAssistant(assistantId, (message) => ({
              ...message,
              artifacts,
            }));
          },
          onDone: (payload) => {
            if (!isActive()) {
              return;
            }
            updateAssistant(assistantId, (message) => ({
              ...message,
              content: payload.answer || message.content,
              runId: payload.run_id,
              pending: false,
              status: undefined,
              retryQuestion: undefined,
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
        { conversationId: selectedConversationId, signal: controller.signal },
      );
      await refreshConversations(workspaceId);
    } catch (error: unknown) {
      if (error instanceof ApiError && error.status === 401) {
        return;
      }
      if (isActive()) {
        const failureText = errorMessage(
          error,
          "Không thể xử lý câu hỏi. Vui lòng thử lại.",
        );
        updateAssistant(assistantId, (message) => ({
          ...message,
          content: message.content || failureText,
          pending: false,
          status: undefined,
          error: message.content ? failureText : null,
          retryQuestion: trimmed,
        }));
        if (selectedWorkspaceIdRef.current === workspaceId) {
          setQuestion(trimmed);
        }
        await refreshConversations(workspaceId);
      }
    } finally {
      if (askAbortRef.current === controller) {
        askAbortRef.current = null;
        activeAssistantIdRef.current = null;
        setAsking(false);
      }
    }
  };

  const handleAsk = async () => {
    await askQuestion();
  };

  const handleRetryQuestion = (questionText: string) => {
    setQuestion(questionText);
    void askQuestion(questionText);
  };

  const handleStop = () => {
    const controller = askAbortRef.current;
    const assistantId = activeAssistantIdRef.current;
    askAbortRef.current = null;
    activeAssistantIdRef.current = null;
    if (controller) {
      controller.abort();
    }
    setAsking(false);
    if (assistantId) {
      updateAssistant(assistantId, (message) => ({
        ...message,
        pending: false,
        status: undefined,
        content: message.content || "Đã dừng trả lời.",
      }));
    }
    const workspaceId = selectedWorkspaceIdRef.current;
    if (workspaceId) {
      void refreshConversations(workspaceId);
    }
  };

  const closeCitation = () => {
    setSelectedCitation(null);
    setSelectedCitationNumber(null);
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
    <div className="flex h-dvh min-h-0 flex-col overflow-hidden bg-bg">
      <header className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-line bg-surface px-3 py-2">
        <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
          <h1 className="text-base font-semibold text-ink">Trợ lý tài liệu</h1>
          <p className="text-xs text-muted">
            Hỏi đáp có trích dẫn cho doanh nghiệp nhỏ
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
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

      <main className="relative grid min-h-0 flex-1 grid-cols-1 grid-rows-1 overflow-hidden lg:grid-cols-[minmax(240px,280px)_minmax(0,1fr)_minmax(260px,340px)]">
        {mobileSidebarOpen ? (
          <button
            type="button"
            aria-label="Đóng tài liệu và lịch sử"
            className="fixed inset-0 z-30 cursor-default bg-ink/40 lg:hidden"
            onClick={() => setMobileSidebarOpen(false)}
          />
        ) : null}
        <WorkspaceSidebar
          workspaces={workspaces}
          workspacesLoading={workspacesLoading}
          selectedWorkspaceId={selectedWorkspaceId}
          onSelectWorkspace={handleSelectWorkspace}
          onCreateWorkspace={handleCreateWorkspace}
          conversations={conversations}
          conversationsLoading={conversationsLoading}
          selectedConversationId={selectedConversationId}
          historyDisabled={asking}
          onSelectConversation={handleSelectConversation}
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
          notice={sidebarNotice}
          openOnMobile={mobileSidebarOpen}
          onClose={() => setMobileSidebarOpen(false)}
        />
        <ChatPanel
          workspaceSelected={Boolean(selectedWorkspaceId)}
          filesReady={filesReady}
          isAdmin={user.is_admin}
          sidebarOpen={mobileSidebarOpen}
          onOpenSidebar={() => setMobileSidebarOpen(true)}
          messages={messages}
          question={question}
          onQuestionChange={setQuestion}
          onAsk={handleAsk}
          asking={asking}
          onStop={handleStop}
          onRetryQuestion={handleRetryQuestion}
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
          onClose={closeCitation}
        />
      </main>
    </div>
  );
}
