export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type Signal = { kind: string; detail: string; weight: number };

export type Assessment = {
  function_id: string;
  name: string;
  qualname: string;
  module: string;
  file: string;
  lineno: number;
  end_lineno: number;
  signature: string;
  complexity: number;
  loc: number;
  signals: Signal[];
  score: number;
  verdict: "candidate" | "rejected";
  rejection_reason: string | null;
  risk_level: "low" | "medium" | "high";
  risk_reasons: string[];
  io_libraries: string[];
  suggested_framework: string | null;
  framework_reason: string | null;
  explanation: string;
  language?: string;
  ml_probability?: number | null;
  ml_factors?: string[];
};

export type FunctionRow = {
  id: string;
  qualname: string;
  file: string;
  lineno: number;
  complexity: number;
  rank: string;
  loc: number;
};

export type GraphNode = {
  id: string;
  module: string;
  fan_in: number;
  fan_out: number;
  in_cycle: boolean;
  highly_coupled: boolean;
};

export type Report = {
  id: string;
  source: string;
  source_kind?: string | null;
  commit?: string | null;
  status: "running" | "completed" | "failed";
  stage?: "download" | "read" | "score";
  error?: string | null;
  created_at?: string;
  completed_at?: string | null;
  settings?: Record<string, unknown>;
  stats?: Record<string, number | Record<string, number>>;
  timings?: Record<string, number>;
  functions?: FunctionRow[];
  graph?: {
    nodes: GraphNode[];
    edges: { source: string; target: string }[];
    cycles: string[][];
    cyclic_components: string[][];
    coupled_threshold: number;
  };
  candidates?: Assessment[];
  rejected?: Assessment[];
  parse_errors?: { file: string; error: string }[];
  llm_budget?: Record<string, number>;
  source_unchanged?: boolean | null;
};

export type ReportListItem = {
  id: string;
  source: string;
  status: Report["status"];
  created_at?: string;
  stats?: Report["stats"];
  has_playbook: boolean;
  ai_reviewed?: boolean;
  suitable?: number;
  confirmed?: boolean;
};

export type PlaybookEntry = {
  function_id: string;
  qualname: string;
  file: string;
  lineno: number;
  signature: string;
  complexity: number;
  risk_level: string;
  risk_reasons: string[];
  heuristic_score: number;
  heuristic_signals: Signal[];
  heuristic_framework: string | null;
  recommended: boolean;
  framework: string;
  framework_source: "llm" | "heuristic";
  agent_role: string;
  rationale: string;
  integration_pattern: string;
  refactoring_steps: string[];
  risks: string[];
  confidence: number | null;
  llm_agrees_with_heuristic: boolean | null;
  slice_sent_to_llm: boolean;
  language?: string;
  reviewed_by?: string | null;
  by_backup?: boolean;
};

export type Scaffold = { function_id: string; framework: string; filename: string; install: string; code: string };

export type LabelTask = {
  total: number;
  done: number;
  item: null | {
    item_id: string;
    repo: string;
    function_id: string;
    language: string;
    signature: string;
    url: string | null;
    code: string | null;
  };
};

export type Playbook = {
  report_id: string;
  source: string;
  created_at: string;
  mode: "llm+heuristics" | "heuristics-only";
  fallback_reason: string | null;
  model: string | null;
  summary: string;
  guardrails: string[];
  entries: PlaybookEntry[];
  framework_counts: Record<string, number>;
  llm_usage: Record<string, number | string | boolean>;
  warnings?: string[];
  quota_resets_at?: string | null;
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
      cache: "no-store",
    });
  } catch {
    throw new Error(`The AgentBridge server isn't answering at ${API_URL}. Start the backend, then try again.`);
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail ?? body);
    } catch {
      /* non-JSON error body */
    }
    const err = new Error(detail) as Error & { status?: number };
    err.status = res.status;
    throw err;
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => request<{ status: string; llm_configured: boolean; gemini_model: string; complexity_threshold: number }>("/health"),
  analyze: (source: string) => request<{ id: string; status: string }>("/analyze", { method: "POST", body: JSON.stringify({ source }) }),
  reports: () => request<ReportListItem[]>("/reports"),
  report: (id: string) => request<Report>(`/reports/${id}`),
  createPlaybook: (id: string) => request<Playbook>(`/playbook/${id}`, { method: "POST" }),
  scaffold: (id: string, functionId: string) => request<Scaffold>(`/scaffold/${id}?function_id=${encodeURIComponent(functionId)}`),
  labelTask: (reviewer: string) => request<LabelTask>(`/labelling?reviewer=${encodeURIComponent(reviewer)}`),
  saveLabel: (body: { item_id: string; label: boolean; reviewer: string; note: string }) =>
    request<{ saved: boolean }>("/labelling", { method: "POST", body: JSON.stringify(body) }),
  playbook: (id: string) => request<Playbook>(`/playbook/${id}`),
};
