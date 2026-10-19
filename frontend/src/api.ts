export type Review = {
  id: string; source_type: string; source_ref: string;
  status: "queued" | "running" | "done" | "failed";
  attempts: number; error: string | null;
  stats: Record<string, any>; created_at: string; finished_at: string | null;
};
export type Finding = { tool: string; rule: string; severity: "high" | "medium" | "low"; file: string; line: number; message: string };
export type ReviewDetail = Review & { findings: Finding[]; doc_names: string[] };

const KEY = "demo-key";
export const getKey = () => sessionStorage.getItem(KEY) ?? "";
export const setKey = (k: string) => sessionStorage.setItem(KEY, k);
export const clearKey = () => sessionStorage.removeItem(KEY);

function req(url: string, init: RequestInit = {}) {
  const headers = new Headers(init.headers);
  if (getKey()) headers.set("x-demo-key", getKey());
  return fetch(url, { ...init, headers });
}

async function json<T>(res: Response): Promise<T> {
  if (res.status === 401) {
    clearKey();
    throw new Error("Wrong or missing demo password");
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? `Request failed (${res.status})`);
  }
  return res.json();
}

export const config = () => fetch("/api/config").then((r) => r.json() as Promise<{ protected: boolean }>);
export const checkKey = (k: string) => fetch("/api/auth/check", { headers: { "x-demo-key": k } }).then((r) => r.ok);
export const downloadUrl = (id: string, name: string) =>
  `/api/reviews/${id}/docs/${name}${getKey() ? `?key=${encodeURIComponent(getKey())}` : ""}`;

export const api = {
  list: () => req("/api/reviews").then(json<Review[]>),
  get: (id: string) => req(`/api/reviews/${id}`).then(json<ReviewDetail>),
  doc: (id: string, name: string) => req(`/api/reviews/${id}/docs/${name}`).then((r) => r.text()),
  uploadZip: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return req("/api/reviews", { method: "POST", body: form }).then(json<Review>);
  },
  github: (url: string) =>
    req("/api/reviews/github", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ url }),
    }).then(json<Review>),
};
