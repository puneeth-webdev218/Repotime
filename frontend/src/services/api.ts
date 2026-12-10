import type {
  ADR,
  AnalyticsData,
  ArchitectureMilestone,
  ArchitectureOverview,
  ArchitectureSnapshot,
  AuthResponse,
  ChatMessage,
  ChatSession,
  ChatSessionDetail,
  CodeDatabaseModel,
  CodeEndpoint,
  CodeOverview,
  CodeRelationship,
  CommitComparison,
  CommitDetail,
  CommitRelationship,
  EvolutionStage,
  PaginatedCommits,
  ProcessingJob,
  Repository,
  RepositoryFileDetail,
  RepositoryFileSummary,
  TimelineData,
  User,
} from "@/types";

const TOKEN_STORAGE_KEY = "repotime_token";

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_STORAGE_KEY);
}

export function setStoredToken(token: string | null): void {
  if (token) {
    localStorage.setItem(TOKEN_STORAGE_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
  }
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

const API_BASE = import.meta.env.VITE_API_URL || "";

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(options.headers || {});
  if (!headers.has("Content-Type") && !(options.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });

  if (res.status === 204) {
    return undefined as T;
  }

  const contentType = res.headers.get("content-type") || "";
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    if (contentType.includes("application/json")) {
      const errBody = await res.json().catch(() => null);
      if (errBody?.detail) {
        detail = typeof errBody.detail === "string" ? errBody.detail : JSON.stringify(errBody.detail);
      }
    } else {
      detail = (await res.text().catch(() => detail)) || detail;
    }
    throw new ApiError(res.status, detail);
  }

  if (contentType.includes("application/json")) {
    return res.json() as Promise<T>;
  }
  return (await res.text()) as unknown as T;
}

export const api = {
  // Auth & Settings
  register: (payload: { email: string; username: string; full_name: string; password: string }) =>
    request<AuthResponse>("/api/auth/register", { method: "POST", body: JSON.stringify(payload) }),
  login: (payload: { email_or_username: string; password: string }) =>
    request<AuthResponse>("/api/auth/login", { method: "POST", body: JSON.stringify(payload) }),
  me: () => request<User>("/api/auth/me"),
  updateSettings: (payload: {
    full_name?: string;
    preferred_llm_provider?: string;
    preferred_llm_model?: string;
    llm_api_key?: string;
    disconnect_github?: boolean;
  }) => request<User>("/api/auth/settings", { method: "PUT", body: JSON.stringify(payload) }),
  getGitHubOAuthUrl: () => request<{ authorize_url: string }>("/api/auth/github/url"),
  githubCallback: (code: string) =>
    request<User>("/api/auth/github/callback", { method: "POST", body: JSON.stringify({ code }) }),
  connectGitHubToken: (personal_access_token: string) =>
    request<User>("/api/auth/github/token", {
      method: "POST",
      body: JSON.stringify({ personal_access_token }),
    }),

  // Repositories
  listRepositories: () => request<Repository[]>("/api/repositories"),
  createRepository: (payload: {
    source_type: string;
    source_url: string;
    name?: string;
    branch?: string;
    auto_analyze?: boolean;
  }) => request<Repository>("/api/repositories", { method: "POST", body: JSON.stringify(payload) }),
  getRepository: (id: string) => request<Repository>(`/api/repositories/${id}`),
  deleteRepository: (id: string) => request<void>(`/api/repositories/${id}`, { method: "DELETE" }),
  analyzeRepository: (id: string, force_reanalyze = false) =>
    request<ProcessingJob>(`/api/repositories/${id}/analyze`, {
      method: "POST",
      body: JSON.stringify({ force_reanalyze }),
    }),
  getRepositoryStatus: (id: string) => request<ProcessingJob>(`/api/repositories/${id}/status`),

  // Commits
  listCommits: (
    id: string,
    params: {
      page?: number;
      page_size?: number;
      category?: string;
      author?: string;
      branch?: string;
      search?: string;
      architectural_only?: boolean;
      order?: "asc" | "desc";
    } = {}
  ) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "" && v !== false) {
        qs.set(k, String(v));
      }
    });
    return request<PaginatedCommits>(`/api/repositories/${id}/commits?${qs.toString()}`);
  },
  getCommitDetail: (id: string, commitHash: string) =>
    request<CommitDetail>(`/api/repositories/${id}/commits/${commitHash}`),

  // Timeline
  getTimeline: (id: string) => request<TimelineData>(`/api/repositories/${id}/timeline`),

  // Architecture & ADRs
  getArchitecture: (id: string) => request<ArchitectureOverview>(`/api/repositories/${id}/architecture`),
  getArchitectureSnapshots: (id: string) =>
    request<ArchitectureSnapshot[]>(`/api/repositories/${id}/architecture/snapshots`),
  getMilestones: (id: string) => request<ArchitectureMilestone[]>(`/api/repositories/${id}/milestones`),
  getAdrs: (id: string) => request<ADR[]>(`/api/repositories/${id}/adrs`),
  updateAdr: (
    id: string,
    adrId: string,
    payload: Partial<Pick<ADR, "title" | "status" | "context" | "decision" | "alternatives" | "consequences">>
  ) => request<ADR>(`/api/repositories/${id}/adrs/${adrId}`, { method: "PUT", body: JSON.stringify(payload) }),
  exportAdrMarkdown: (id: string, adrId: string) =>
    request<string>(`/api/repositories/${id}/adrs/${adrId}/export`),

  // Chat
  askChat: (id: string, question: string, session_id?: string) =>
    request<{ session_id: string; user_message: ChatMessage; assistant_message: ChatMessage }>(
      `/api/repositories/${id}/chat`,
      { method: "POST", body: JSON.stringify({ question, session_id }) }
    ),
  listChatSessions: (id: string) => request<ChatSession[]>(`/api/repositories/${id}/chat/sessions`),
  getChatSession: (sessionId: string) => request<ChatSessionDetail>(`/api/chat/sessions/${sessionId}`),
  deleteChatSession: (sessionId: string) =>
    request<void>(`/api/chat/sessions/${sessionId}`, { method: "DELETE" }),

  // Analytics & Compare
  getAnalytics: (id: string) => request<AnalyticsData>(`/api/repositories/${id}/analytics`),
  compareCommits: (id: string, base: string, target: string) =>
    request<CommitComparison>(
      `/api/repositories/${id}/compare?base=${encodeURIComponent(base)}&target=${encodeURIComponent(target)}`
    ),

  // Source Code Intelligence & Evolution Story
  getCodeOverview: (id: string) => request<CodeOverview>(`/api/repositories/${id}/code/overview`),
  listCodeFiles: (id: string, search?: string) =>
    request<RepositoryFileSummary[]>(
      `/api/repositories/${id}/code/files${search ? `?search=${encodeURIComponent(search)}` : ""}`
    ),
  getCodeFileDetail: (id: string, path: string) =>
    request<RepositoryFileDetail>(
      `/api/repositories/${id}/code/files/content?path=${encodeURIComponent(path)}`
    ),
  listCodeEndpoints: (id: string) => request<CodeEndpoint[]>(`/api/repositories/${id}/code/endpoints`),
  listCodeModels: (id: string) => request<CodeDatabaseModel[]>(`/api/repositories/${id}/code/models`),
  listCodeRelationships: (id: string) => request<CodeRelationship[]>(`/api/repositories/${id}/code/relationships`),
  getEvolutionStory: (id: string) => request<EvolutionStage[]>(`/api/repositories/${id}/evolution-story`),
  getCommitRelationships: (id: string) =>
    request<CommitRelationship[]>(`/api/repositories/${id}/commit-relationships`),
};
