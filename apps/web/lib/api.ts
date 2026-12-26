export type User = {
  id: string;
  email: string;
  is_admin: boolean;
  created_at: string;
};

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export type Workspace = {
  id: string;
  name: string;
  created_at: string;
};

export type FileStatus = "queued" | "processing" | "ready" | "failed";

export type Conversation = {
  id: string;
  workspace_id: string;
  title: string;
  created_at: string;
};

export type RoutingDecision = {
  difficulty: "easy" | "hard";
  model: string;
  reason: string;
  score: number;
  signals: string[];
};

export type EvaluationRunSummary = {
  run_id: string;
  generated_at: string;
  commit: string;
  provider: string;
  split: string;
  questions: number;
  runs_per_question: number;
  accuracy: number;
  citation_correctness: number;
  refusal_accuracy: number;
  stability: number;
  average_tokens_per_question: number;
  median_latency_seconds: number;
  total_tokens: number;
  total_cost_usd: number | null;
};

export type EvaluationAverages = {
  accuracy: number;
  citation_correctness: number;
  refusal_accuracy: number;
  stability: number;
  average_tokens_per_question: number;
  median_latency_seconds: number;
  run_count: number;
};

export type EvaluationDashboard = {
  run_count: number;
  runs: EvaluationRunSummary[];
  averages: EvaluationAverages | null;
};

export type ConversationMessage = {
  id: string;
  conversation_id: string;
  workspace_id: string;
  role: "user" | "assistant";
  content: string;
  citations: Citation[];
  artifacts: ArtifactRef[];
  run_id: string | null;
  created_at: string;
  total_tokens?: number;
  cost_usd?: number | null;
  total_seconds?: number;
  routing_decision?: RoutingDecision | null;
  model?: string | null;
  verifier_passed?: boolean | null;
  limit_reached?: boolean;
  feedback_rating?: 1 | -1 | null;
  feedback_note?: string | null;
};

export type ConversationDetail = Conversation & {
  messages: ConversationMessage[];
};

export type FileRecord = {
  id: string;
  workspace_id: string;
  original_name: string;
  file_type: string;
  size_bytes: number;
  status: FileStatus;
  error_message: string | null;
  retryable: boolean;
  detected_problems: string[];
  cleaning_preview: Record<string, string[]>;
  clean_applied: boolean;
  created_at: string;
  updated_at: string;
};

export type Citation = {
  chunk_id: string;
  file_id: string | null;
  file_name: string | null;
  file_type?: string | null;
  page_number: number | null;
  section: string | null;
  text: string | null;
};

export function isWordCitation(
  citation: Pick<Citation, "file_name" | "file_type">,
): boolean {
  if (citation.file_type?.toLowerCase() === "docx") {
    return true;
  }
  return citation.file_name?.toLowerCase().endsWith(".docx") === true;
}

export type ArtifactFile = {
  name: string;
  path: string;
  media_type: string;
  size_bytes: number;
  url: string;
};

export type ArtifactRef = {
  run_id: string;
  code?: string;
  stdout?: string;
  stderr?: string;
  files?: ArtifactFile[];
};

export type FeedbackRecord = {
  id: string;
  workspace_id: string;
  run_id: string;
  rating: 1 | -1;
  note: string | null;
  created_at: string;
};

export function apiUrl(path: string): string {
  return path.startsWith("http") ? path : `${API_BASE}${path}`;
}

export type DonePayload = {
  run_id: string;
  conversation_id: string;
  answer: string;
  verifier_passed: boolean;
  verifier_errors: string[];
  limit_reached: boolean;
  refusal: boolean;
  total_tokens: number;
  cost_usd: number | null;
  total_seconds: number;
  model?: string | null;
  routing_decision?: RoutingDecision | null;
};

export type StreamHandlers = {
  onConversation?: (conversationId: string) => void;
  onStatus?: (message: string) => void;
  onDelta: (text: string) => void;
  onCitations: (citations: Citation[]) => void;
  onArtifacts: (artifacts: ArtifactRef[]) => void;
  onDone: (payload: DonePayload) => void;
};

const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

function notifyUnauthorized(path: string, status: number): void {
  if (
    status === 401 &&
    !path.startsWith("/auth/") &&
    typeof window !== "undefined"
  ) {
    window.dispatchEvent(new Event("vda:unauthorized"));
  }
}

async function readError(response: Response): Promise<string> {
  try {
    const data = (await response.json()) as { detail?: unknown };
    if (typeof data.detail === "string") {
      return data.detail;
    }
  } catch {
    // fall through to the status message
  }
  return `Yêu cầu thất bại (HTTP ${response.status}).`;
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...init,
      credentials: "include",
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers ?? {}),
      },
    });
  } catch {
    throw new Error("Không kết nối được API. Kiểm tra máy chủ rồi thử lại.");
  }
  if (!response.ok) {
    notifyUnauthorized(path, response.status);
    throw new ApiError(await readError(response), response.status);
  }
  return (await response.json()) as T;
}

async function requestNoContent(
  path: string,
  init?: RequestInit,
): Promise<void> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...init,
      credentials: "include",
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers ?? {}),
      },
    });
  } catch {
    throw new Error("Không kết nối được API. Kiểm tra máy chủ rồi thử lại.");
  }
  if (!response.ok) {
    notifyUnauthorized(path, response.status);
    throw new ApiError(await readError(response), response.status);
  }
}

export async function signup(email: string, password: string): Promise<User> {
  return requestJson<User>("/auth/signup", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
}

export async function login(email: string, password: string): Promise<User> {
  return requestJson<User>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
}

export async function logout(): Promise<void> {
  await requestNoContent("/auth/logout", { method: "POST" });
}

export async function getMe(): Promise<User> {
  return requestJson<User>("/auth/me");
}

export async function deleteAccount(): Promise<void> {
  await requestNoContent("/auth/account", { method: "DELETE" });
}

export async function deleteFile(
  workspaceId: string,
  fileId: string,
): Promise<void> {
  await requestNoContent(`/workspaces/${workspaceId}/files/${fileId}`, {
    method: "DELETE",
  });
}

export async function deleteConversation(
  workspaceId: string,
  conversationId: string,
): Promise<void> {
  await requestNoContent(
    `/workspaces/${workspaceId}/conversations/${conversationId}`,
    { method: "DELETE" },
  );
}

export async function deleteWorkspace(workspaceId: string): Promise<void> {
  await requestNoContent(`/workspaces/${workspaceId}`, { method: "DELETE" });
}

export async function getAdminEvaluationRuns(): Promise<EvaluationDashboard> {
  return requestJson<EvaluationDashboard>("/admin/evaluation-runs");
}

export async function listWorkspaces(): Promise<Workspace[]> {
  return requestJson<Workspace[]>("/workspaces");
}

export async function createWorkspace(name: string): Promise<Workspace> {
  return requestJson<Workspace>("/workspaces", {
    method: "POST",
    body: JSON.stringify({ name }),
  });
}

export async function listFiles(workspaceId: string): Promise<FileRecord[]> {
  return requestJson<FileRecord[]>(`/workspaces/${workspaceId}/files`);
}

export async function listConversations(
  workspaceId: string,
): Promise<Conversation[]> {
  return requestJson<Conversation[]>(
    `/workspaces/${workspaceId}/conversations`,
  );
}

export async function getConversation(
  workspaceId: string,
  conversationId: string,
): Promise<ConversationDetail> {
  return requestJson<ConversationDetail>(
    `/workspaces/${workspaceId}/conversations/${conversationId}`,
  );
}

function triggerDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename.replace(/[\\/:*?"<>|]+/g, "-");
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

async function fetchDownload(path: string): Promise<Blob> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, { credentials: "include" });
  } catch {
    throw new Error("Không kết nối được API. Kiểm tra máy chủ rồi thử lại.");
  }
  if (!response.ok) {
    notifyUnauthorized(path, response.status);
    throw new ApiError(await readError(response), response.status);
  }
  return response.blob();
}

export async function downloadConversationExport(
  workspaceId: string,
  conversationId: string,
  format: "docx" | "pdf",
): Promise<void> {
  const blob = await fetchDownload(
    `/workspaces/${workspaceId}/conversations/${conversationId}/export/${format}`,
  );
  triggerDownload(blob, `hoi-thoai-${conversationId.slice(0, 8)}.${format}`);
}

export async function downloadTableExport(
  workspaceId: string,
  fileId: string,
  originalName: string,
): Promise<void> {
  const blob = await fetchDownload(
    `/workspaces/${workspaceId}/files/${fileId}/export.xlsx`,
  );
  const stem = originalName.replace(/\.[^.]+$/, "") || "bang-tinh";
  triggerDownload(blob, `${stem}.xlsx`);
}

export async function uploadFile(
  workspaceId: string,
  file: File,
  options?: { replace?: boolean },
): Promise<FileRecord> {
  const body = new FormData();
  body.append("file", file, file.name);
  if (options?.replace) {
    body.append("replace", "true");
  }
  let response: Response;
  try {
    response = await fetch(`${API_BASE}/workspaces/${workspaceId}/files`, {
      method: "POST",
      credentials: "include",
      body,
    });
  } catch {
    throw new Error("Không kết nối được API. Kiểm tra máy chủ rồi thử lại.");
  }
  if (!response.ok) {
    notifyUnauthorized(`/workspaces/${workspaceId}/files`, response.status);
    throw new ApiError(await readError(response), response.status);
  }
  return (await response.json()) as FileRecord;
}

export async function retryFile(
  workspaceId: string,
  fileId: string,
): Promise<FileRecord> {
  return requestJson<FileRecord>(
    `/workspaces/${workspaceId}/files/${fileId}/retry`,
    { method: "POST" },
  );
}

export async function cleanFile(
  workspaceId: string,
  fileId: string,
): Promise<FileRecord> {
  return requestJson<FileRecord>(
    `/workspaces/${workspaceId}/files/${fileId}/clean`,
    { method: "POST" },
  );
}

export async function submitFeedback(
  workspaceId: string,
  runId: string,
  rating: 1 | -1,
  note: string,
): Promise<FeedbackRecord> {
  const trimmed = note.trim();
  return requestJson<FeedbackRecord>(
    `/workspaces/${workspaceId}/runs/${runId}/feedback`,
    {
      method: "POST",
      body: JSON.stringify({ rating, note: trimmed || null }),
    },
  );
}

function parseSseBlock(block: string): { event: string; data: unknown } | null {
  let eventName = "";
  const dataLines: string[] = [];
  for (const line of block.split("\n")) {
    if (line.startsWith("event:")) {
      eventName = line.slice(6).trim();
    } else if (line.startsWith("data:")) {
      dataLines.push(line.slice(5).trim());
    }
  }
  if (!eventName || dataLines.length === 0) {
    return null;
  }
  return { event: eventName, data: JSON.parse(dataLines.join("\n")) };
}

export async function askQuestionStream(
  workspaceId: string,
  question: string,
  handlers: StreamHandlers,
  options?: { conversationId?: string | null; signal?: AbortSignal },
): Promise<void> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}/workspaces/${workspaceId}/questions`, {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        question,
        conversation_id: options?.conversationId ?? null,
      }),
      signal: options?.signal,
    });
  } catch (error) {
    if (error instanceof Error && error.name === "AbortError") {
      throw error;
    }
    throw new Error("Không kết nối được API. Kiểm tra máy chủ rồi thử lại.");
  }
  if (!response.ok) {
    notifyUnauthorized(`/workspaces/${workspaceId}/questions`, response.status);
    throw new ApiError(await readError(response), response.status);
  }
  if (!response.body) {
    throw new Error("Máy chủ không trả về luồng câu trả lời.");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let doneReceived = false;

  const handleBlock = (block: string): void => {
    const parsed = parseSseBlock(block);
    if (!parsed) {
      return;
    }
    if (parsed.event === "conversation") {
      const payload = parsed.data as { conversation_id?: string };
      if (typeof payload.conversation_id === "string") {
        handlers.onConversation?.(payload.conversation_id);
      }
    } else if (parsed.event === "status") {
      const payload = parsed.data as { message?: string };
      if (typeof payload.message === "string") {
        handlers.onStatus?.(payload.message);
      }
    } else if (parsed.event === "answer_delta") {
      const payload = parsed.data as { text?: string };
      if (typeof payload.text === "string") {
        handlers.onDelta(payload.text);
      }
    } else if (parsed.event === "citations") {
      const payload = parsed.data as { citations?: Citation[] };
      handlers.onCitations(payload.citations ?? []);
    } else if (parsed.event === "artifacts") {
      const payload = parsed.data as { artifacts?: ArtifactRef[] };
      handlers.onArtifacts(payload.artifacts ?? []);
    } else if (parsed.event === "done") {
      doneReceived = true;
      handlers.onDone(parsed.data as DonePayload);
    } else if (parsed.event === "error") {
      const payload = parsed.data as {
        message?: string;
        conversation_id?: string;
      };
      if (typeof payload.conversation_id === "string") {
        handlers.onConversation?.(payload.conversation_id);
      }
      throw new Error(
        payload.message ?? "Không thể xử lý câu hỏi. Vui lòng thử lại.",
      );
    }
  };

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) {
        break;
      }
      buffer += decoder.decode(value, { stream: true });
      const blocks = buffer.split("\n\n");
      buffer = blocks.pop() ?? "";
      for (const block of blocks) {
        if (block.trim()) {
          handleBlock(block);
        }
      }
    }
    if (buffer.trim()) {
      handleBlock(buffer);
    }
    if (!doneReceived) {
      throw new Error(
        "Kết nối bị gián đoạn trước khi câu trả lời hoàn tất. Vui lòng thử lại.",
      );
    }
  } catch (error) {
    if (error instanceof Error && error.name === "AbortError") {
      throw error;
    }
    throw error instanceof Error
      ? error
      : new Error("Luồng câu trả lời bị gián đoạn.");
  }
}
