const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000/api/v1";

export interface AuthSession {
  access_token: string;
  role: "ADMIN" | "OFFICER";
  user_id: string;
  full_name: string;
}

async function request<T>(path: string, token?: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers || {});
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (!(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const res = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const err = await res.json();
      msg = err.detail || msg;
    } catch {
      // ignore non-json error
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export const api = {
  login: (email: string, password: string) =>
    request<AuthSession>("/auth/login", undefined, {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),

  listInspections: (token: string) => request<any[]>("/inspections", token),

  getInspection: (token: string, id: string) => request<any>(`/inspections/${id}`, token),

  createInspection: (token: string, formData: FormData) =>
    request<any>("/inspections", token, { method: "POST", body: formData }),

  runOcr: (token: string, id: string, tokensByFrame?: Record<string, any>) =>
    request<any>(`/inspections/${id}/ocr`, token, {
      method: "POST",
      body: JSON.stringify(tokensByFrame ? { tokens_by_frame: tokensByFrame } : {}),
    }),

  evaluateInspection: (token: string, id: string) =>
    request<any>(`/inspections/${id}/evaluate`, token, {
      method: "POST",
      body: JSON.stringify({ async_mode: false }),
    }),

  getResults: (token: string, id: string) => request<any>(`/inspections/${id}/results`, token),

  listCategories: (token: string) => request<any[]>("/inspections/meta/categories", token),

  submitReview: (
    token: string,
    id: string,
    payload: { action: string; notes?: string; selected_category_id?: string }
  ) =>
    request<any>(`/inspections/${id}/review`, token, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  generateReport: (token: string, id: string) =>
    request<any>(`/inspections/${id}/report`, token, { method: "POST" }),

  getReports: (token: string, id: string) => request<any[]>(`/inspections/${id}/report`, token),

  // Admin
  listRules: (token: string) => request<any[]>("/admin/rules", token),

  compileYamlRule: (token: string, yaml_source: string) =>
    request<any>("/admin/rules/compile-yaml", token, {
      method: "POST",
      body: JSON.stringify({ yaml_source }),
    }),

  listComplaints: (token: string) => request<any[]>("/admin/complaints", token),

  listAuditLogs: (token: string) => request<any[]>("/admin/audit-logs?limit=50", token),

  listUsers: (token: string) => request<any[]>("/admin/users", token),
};
