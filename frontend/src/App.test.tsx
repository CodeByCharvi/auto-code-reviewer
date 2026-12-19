import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import App from "./App";

const finding = (o = {}) => ({ tool: "bandit", rule: "B602", severity: "high", file: "app/utils.py", line: 20, message: "shell=True used", ...o });
const detail = {
  id: "r1", source_type: "zip", source_ref: "demo-shop-api.zip", status: "done", attempts: 1, error: null,
  stats: { high: 1, medium: 0, low: 0, files: 12, routes: 4, findings: 1 }, created_at: "2026-10-20T00:00:00Z", finished_at: null,
  findings: [finding()], doc_names: ["README.md", "REVIEW_REPORT.md"],
};

function mockApi(routes: Record<string, unknown>) {
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    const key = Object.keys(routes).find((k) => url === k || url.startsWith(k));
    if (!key) return new Response("{}", { status: 404 });
    const body = routes[key];
    return new Response(typeof body === "string" ? body : JSON.stringify(body), { status: 200 });
  }));
}

function renderApp(path = "/") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}><App /></MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("App", () => {
  it("shows the upload page and an empty history when nothing is reviewed yet", async () => {
    mockApi({ "/api/config": { protected: false }, "/api/reviews": [] });
    renderApp();
    expect(await screen.findByRole("heading", { name: "Review a codebase" })).toBeInTheDocument();
    expect(screen.getByText(/Your reviews appear here/)).toBeInTheDocument();
    expect(screen.getByLabelText("GitHub repository URL")).toBeInTheDocument();
  });

  it("asks for the demo password when the server is protected, and unlocks on the right one", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url === "/api/config") return new Response(JSON.stringify({ protected: true }));
      if (url === "/api/auth/check") {
        const ok = new Headers(init?.headers).get("x-demo-key") === "letmein";
        return new Response("{}", { status: ok ? 200 : 401 });
      }
      return new Response("[]");
    }));
    renderApp();
    const box = await screen.findByLabelText("Demo password");
    await userEvent.type(box, "nope");
    await userEvent.click(screen.getByRole("button", { name: "Open demo" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("not right");

    await userEvent.clear(box);
    await userEvent.type(box, "letmein");
    await userEvent.click(screen.getByRole("button", { name: "Open demo" }));
    expect(await screen.findByRole("heading", { name: "Review a codebase" })).toBeInTheDocument();
    expect(sessionStorage.getItem("demo-key")).toBe("letmein");
  });

  it("renders stats, findings and doc tabs for a finished review", async () => {
    mockApi({
      "/api/config": { protected: false }, "/api/reviews/r1/docs/README.md": "# Hello docs",
      "/api/reviews/r1": detail, "/api/reviews": [detail],
    });
    renderApp("/reviews/r1");
    expect(await screen.findByText("shell=True used")).toBeInTheDocument();
    expect(screen.getByText(/app\/utils\.py:20/)).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Findings (1)" })).toBeInTheDocument();

    await userEvent.click(screen.getByRole("tab", { name: "README.md" }));
    await waitFor(() => expect(screen.getByText("# Hello docs")).toBeInTheDocument());
    expect(screen.getByRole("link", { name: "Download README.md" })).toHaveAttribute("href", expect.stringMatching(/^\/api\/reviews\/r1\/docs\/README\.md\?vid=[\w-]+$/));
  });

  it("shows the error when a review failed", async () => {
    const failed = { ...detail, status: "failed", error: "Unsafe path in archive: ../x", findings: [] };
    mockApi({ "/api/config": { protected: false }, "/api/reviews/r1": failed, "/api/reviews": [failed] });
    renderApp("/reviews/r1");
    expect(await screen.findByText(/Unsafe path in archive/)).toBeInTheDocument();
  });

  it("sends the same private visitor id with every request", async () => {
    const seen: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const id = new Headers(init?.headers).get("x-visitor-id");
      if (String(input).startsWith("/api/reviews")) seen.push(id ?? "");
      return new Response(String(input) === "/api/config" ? JSON.stringify({ protected: false }) : "[]");
    }));
    renderApp();
    await screen.findByRole("heading", { name: "Review a codebase" });
    expect(seen.length).toBeGreaterThan(0);
    expect(new Set(seen).size).toBe(1);
    expect(seen[0]).toMatch(/^[A-Za-z0-9-]{8,64}$/);
    expect(sessionStorage.getItem("visitor-id")).toBe(seen[0]);
  });

  it("tells the server when the tab is closed", async () => {
    const beacon = vi.fn();
    Object.defineProperty(navigator, "sendBeacon", { value: beacon, configurable: true });
    mockApi({ "/api/config": { protected: false }, "/api/reviews": [] });
    renderApp();
    await screen.findByRole("heading", { name: "Review a codebase" });
    window.dispatchEvent(new Event("pagehide"));
    expect(beacon).toHaveBeenCalledWith("/api/session/end", expect.any(Blob));
  });
});
