"""Optional LLM summary. Off unless ANTHROPIC_API_KEY is set; failures never fail a job."""
import httpx

from .config import settings


def summarize(name: str, stats: dict, findings: list[dict]) -> str:
    if not settings.anthropic_api_key:
        return ""
    top = "\n".join(f"- [{f['severity']}] {f['file']}:{f['line']} {f['rule']}: {f['message']}" for f in findings[:15])
    prompt = (f"You are reviewing the repository '{name}'. Stats: {stats}.\nTop findings:\n{top or 'none'}\n\n"
              "Write a 4-6 sentence plain-English summary for a developer: what to fix first and why. No preamble.")
    try:
        r = httpx.post(
            "https://api.anthropic.com/v1/messages", timeout=40,
            headers={"x-api-key": settings.anthropic_api_key, "anthropic-version": "2023-06-01"},
            json={"model": settings.llm_model, "max_tokens": 500, "messages": [{"role": "user", "content": prompt}]},
        )
        r.raise_for_status()
        return "".join(b.get("text", "") for b in r.json().get("content", []))
    except Exception:
        return ""
