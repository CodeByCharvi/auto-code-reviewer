import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Route, Routes, useNavigate, useParams } from "react-router-dom";
import { api, checkKey, config, downloadUrl, Finding, getKey, leaveSession, Review, setKey } from "./api";

const statusLabel: Record<Review["status"], string> = {
  queued: "Waiting", running: "Reviewing", done: "Done", failed: "Failed",
};
const statusColor: Record<Review["status"], string> = {
  queued: "text-soft", running: "text-marker", done: "text-pass", failed: "text-redline",
};
const sevBar = { high: "border-redline", medium: "border-marker", low: "border-note" } as const;

function History() {
  const { data = [] } = useQuery({
    queryKey: ["reviews"], queryFn: api.list,
    refetchInterval: (q) => (q.state.data?.some((r) => r.status === "queued" || r.status === "running") ? 2000 : false),
  });
  return (
    <nav aria-label="Review history" className="flex flex-col gap-1">
      {data.length === 0 && <p className="text-sm text-soft">Your reviews appear here and are deleted when you leave.</p>}
      {data.map((r) => (
        <NavLink key={r.id} to={`/reviews/${r.id}`}
          className={({ isActive }) => `block rounded px-3 py-2 text-sm ${isActive ? "bg-white shadow-sm" : "hover:bg-white/60"}`}>
          <span className="block truncate font-medium">{r.source_ref.replace("https://github.com/", "")}</span>
          <span className={`text-xs ${statusColor[r.status]}`}>
            {statusLabel[r.status]}{r.status === "done" && ` · ${r.stats.findings ?? 0} findings`}
          </span>
        </NavLink>
      ))}
    </nav>
  );
}

function NewReview() {
  const qc = useQueryClient();
  const nav = useNavigate();
  const fileRef = useRef<HTMLInputElement>(null);
  const [url, setUrl] = useState("");
  const done = (r: Review) => { qc.invalidateQueries({ queryKey: ["reviews"] }); nav(`/reviews/${r.id}`); };
  const zip = useMutation({ mutationFn: api.uploadZip, onSuccess: done });
  const gh = useMutation({ mutationFn: api.github, onSuccess: done });
  const error = (zip.error ?? gh.error) as Error | null;

  return (
    <div className="max-w-xl">
      <h1 className="font-serif text-4xl leading-tight">Review a codebase</h1>
      <p className="mt-3 text-soft">Get a list of bugs, security issues and leaked secrets, plus a README, API reference and architecture summary written from the code.</p>

      <section className="mt-8">
        <h2 className="font-medium">Upload a ZIP</h2>
        <p className="text-sm text-soft">Up to 20 MB. Python gets the deepest checks.</p>
        <input ref={fileRef} type="file" accept=".zip" className="sr-only" id="zip"
          onChange={(e) => e.target.files?.[0] && zip.mutate(e.target.files[0])} />
        <label htmlFor="zip" className="mt-3 inline-block cursor-pointer rounded bg-ink px-4 py-2 text-sm font-medium text-white hover:bg-ink/90">
          {zip.isPending ? "Uploading…" : "Choose ZIP file"}
        </label>
      </section>

      <section className="mt-8">
        <h2 className="font-medium">Or use a GitHub repository</h2>
        <form className="mt-3 flex gap-2" onSubmit={(e) => { e.preventDefault(); gh.mutate(url); }}>
          <input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://github.com/owner/repo"
            aria-label="GitHub repository URL" className="min-w-0 flex-1 rounded border border-line bg-white px-3 py-2 text-sm" />
          <button disabled={!url || gh.isPending} className="rounded bg-ink px-4 py-2 text-sm font-medium text-white disabled:opacity-40">
            {gh.isPending ? "Starting…" : "Review repository"}
          </button>
        </form>
      </section>
      {error && <p role="alert" className="mt-4 text-sm text-redline">{error.message}</p>}
    </div>
  );
}

function FindingRow({ f }: { f: Finding }) {
  return (
    <li className={`border-l-4 ${sevBar[f.severity]} bg-white px-4 py-3`}>
      <p className="text-sm">{f.message}</p>
      <p className="mt-1 font-mono text-xs text-soft">{f.file}:{f.line} · {f.tool} {f.rule} · {f.severity}</p>
    </li>
  );
}

function ReviewPage() {
  const { id = "" } = useParams();
  const [tab, setTab] = useState<string>("findings");
  const { data: r, error } = useQuery({
    queryKey: ["review", id], queryFn: () => api.get(id),
    refetchInterval: (q) => (q.state.data && (q.state.data.status === "queued" || q.state.data.status === "running") ? 1500 : false),
  });
  const doc = useQuery({ queryKey: ["doc", id, tab], queryFn: () => api.doc(id, tab), enabled: tab !== "findings" && r?.status === "done" });

  if (error) return <p role="alert" className="text-redline">{(error as Error).message}</p>;
  if (!r) return <p className="text-soft">Loading…</p>;

  return (
    <div>
      <h1 className="font-serif text-3xl break-words">{r.source_ref.replace("https://github.com/", "")}</h1>
      <p className={`mt-1 text-sm ${statusColor[r.status]}`} role="status">{statusLabel[r.status]}{r.attempts > 1 && ` (attempt ${r.attempts})`}</p>
      {r.status === "failed" && <p className="mt-4 rounded border border-redline bg-white p-4 text-sm">{r.error}</p>}
      {(r.status === "queued" || r.status === "running") && <p className="mt-6 text-soft">The review is running. This page updates when it finishes.</p>}

      {r.status === "done" && (
        <>
          <dl className="mt-6 flex flex-wrap gap-x-8 gap-y-2 text-sm">
            {([["High", r.stats.high, "text-redline"], ["Medium", r.stats.medium, "text-marker"], ["Low", r.stats.low, "text-note"], ["Files", r.stats.files, ""], ["Routes", r.stats.routes, ""]] as const).map(([k, v, c]) => (
              <div key={k}><dt className="text-soft">{k}</dt><dd className={`text-2xl font-serif ${c}`}>{v ?? 0}</dd></div>
            ))}
          </dl>
          <div role="tablist" className="mt-8 flex flex-wrap gap-1 border-b border-line">
            {["findings", ...r.doc_names].map((t) => (
              <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)}
                className={`px-3 py-2 text-sm ${tab === t ? "border-b-2 border-ink font-medium" : "text-soft hover:text-ink"}`}>
                {t === "findings" ? `Findings (${r.findings.length})` : t}
              </button>
            ))}
          </div>
          {tab === "findings" ? (
            r.findings.length === 0 ? <p className="mt-6 text-pass">No issues found.</p> :
            <ul className="mt-4 flex flex-col gap-2">{r.findings.slice(0, 300).map((f, i) => <FindingRow key={i} f={f} />)}</ul>
          ) : (
            <div className="mt-4">
              <a href={downloadUrl(id, tab)} download className="text-sm text-note underline">Download {tab}</a>
              <pre className="mt-3 max-h-[60vh] overflow-auto whitespace-pre-wrap rounded bg-white p-4 font-mono text-xs leading-relaxed">{doc.data ?? "Loading…"}</pre>
            </div>
          )}
        </>
      )}
    </div>
  );
}

function PasswordGate({ onUnlock }: { onUnlock: () => void }) {
  const [pw, setPw] = useState("");
  const [bad, setBad] = useState(false);
  return (
    <div className="mx-auto max-w-sm px-4 py-24">
      <h1 className="font-serif text-3xl">Auto Code Reviewer</h1>
      <p className="mt-3 text-soft">This demo is private. Enter the password from my resume or email.</p>
      <form className="mt-6 flex gap-2" onSubmit={async (e) => {
        e.preventDefault();
        if (await checkKey(pw)) { setKey(pw); onUnlock(); } else setBad(true);
      }}>
        <input type="password" value={pw} onChange={(e) => setPw(e.target.value)} aria-label="Demo password"
          className="min-w-0 flex-1 rounded border border-line bg-white px-3 py-2 text-sm" />
        <button className="rounded bg-ink px-4 py-2 text-sm font-medium text-white">Open demo</button>
      </form>
      {bad && <p role="alert" className="mt-3 text-sm text-redline">That password is not right. Try again.</p>}
    </div>
  );
}

export default function App() {
  // Closing the tab tells the server to delete this visitor's reviews (after a short grace period).
  useEffect(() => {
    window.addEventListener("pagehide", leaveSession);
    return () => window.removeEventListener("pagehide", leaveSession);
  }, []);
  const cfg = useQuery({ queryKey: ["config"], queryFn: config });
  const [unlocked, setUnlocked] = useState(() => !!getKey());
  if (cfg.isLoading) return null;
  if (cfg.data?.protected && !unlocked) return <PasswordGate onUnlock={() => setUnlocked(true)} />;
  return (
    <div className="mx-auto grid min-h-screen max-w-6xl gap-8 px-4 py-8 md:grid-cols-[16rem_1fr]">
      <aside>
        <Link to="/" className="mb-6 block font-serif text-xl">Auto Code Reviewer</Link>
        <Link to="/" className="mb-4 block text-sm text-note underline">New review</Link>
        <History />
      </aside>
      <main><Routes><Route path="/" element={<NewReview />} /><Route path="/reviews/:id" element={<ReviewPage />} /></Routes></main>
    </div>
  );
}
