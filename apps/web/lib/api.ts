export type Workspace = {
  id: string;
  name: string;
  created_at: string;
};

export type FileStatus = "queued" | "processing" | "ready" | "failed";

export type FileRecord = {
  id: string;
  workspace_id: string;
  original_name: string;
  file_type: string;
  size_bytes: number;
  status: FileStatus;
  error_message: string | null;
  detected_problems: string[];
  clean_applied: boolean;
  created_at: string;
  updated_at: string;
};

export type Citation = {
  chunk_id: string;
  file_id: string | null;
  file_name: string | null;
  page_number: number | null;
  section: string | null;
  text: string | null;
};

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
  answer: string;
  verifier_passed: boolean;
  verifier_errors: string[];
  limit_reached: boolean;
  refusal: boolean;
  total_tokens: number;
  total_seconds: number;
};

export type StreamHandlers = {
  onDelta: (text: string) => void;
  onCitations: (citations: Citation[]) => void;
  onArtifacts: (artifacts: ArtifactRef[]) => void;
  onDone: (payload: DonePayload) => void;
};

const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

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
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers ?? {}),
      },
    });
  } catch {
    throw new Error("Không kết nối được API. Kiểm tra máy chủ rồi thử lại.");
  }
  if (!response.ok) {
    throw new Error(await readError(response));
  }
  return (await response.json()) as T;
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

export async function uploadFile(
  workspaceId: string,
  file: File,
): Promise<FileRecord> {
  const body = new FormData();
  body.append("file", file, file.name);
  let response: Response;
  try {
    response = await fetch(`${API_BASE}/workspaces/${workspaceId}/files`, {
      method: "POST",
      body,
    });
  } catch {
    throw new Error("Không kết nối được API. Kiểm tra máy chủ rồi thử lại.");
  }
  if (!response.ok) {
    throw new Error(await readError(response));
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
  signal?: AbortSignal,
): Promise<void> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}/workspaces/${workspaceId}/questions`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
      signal,
    });
  } catch {
    throw new Error("Không kết nối được API. Kiểm tra máy chủ rồi thử lại.");
  }
  if (!response.ok) {
    throw new Error(await readError(response));
  }
  if (!response.body) {
    throw new Error("Máy chủ không trả về luồng câu trả lời.");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  const handleBlock = (block: string): void => {
    const parsed = parseSseBlock(block);
    if (!parsed) {
      return;
    }
    if (parsed.event === "answer_delta") {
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
      handlers.onDone(parsed.data as DonePayload);
    } else if (parsed.event === "error") {
      const payload = parsed.data as { message?: string };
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
  } catch (error) {
    if (error instanceof Error && error.name === "AbortError") {
      throw error;
    }
    throw error instanceof Error
      ? error
      : new Error("Luồng câu trả lời bị gián đoạn.");
  }
}
