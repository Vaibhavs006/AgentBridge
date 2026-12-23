"""Layer 4b - LLMClient: send slices + structure summary to Gemini and get strict JSON back."""

import json
import logging
import time
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field, ValidationError

from agentbridge.recommendation.slices import SliceBundle

logger = logging.getLogger(__name__)


class LLMError(Exception):
    """Any failure to obtain a valid structured response from the LLM."""


class LLMQuotaError(LLMError):
    """The model's daily quota is used up; retrying today is pointless."""

    def __init__(self, model: str, resets_at: str | None) -> None:
        super().__init__(f"daily quota for {model} is used up")
        self.resets_at = resets_at


class LLMRecommendation(BaseModel):
    function_id: str
    agent_suitable: bool
    framework: Literal["LangGraph", "CrewAI", "PydanticAI", "none"]
    agent_role: str = Field(description="What the agent would do, in one sentence")
    rationale: str
    integration_pattern: Literal["shadow", "sidecar", "wrapper", "strangler", "none"]
    refactoring_steps: list[str]
    risks: list[str]
    confidence: float = Field(description="0.0 - 1.0")


class LLMPlaybookResponse(BaseModel):
    summary: str
    recommendations: list[LLMRecommendation]


SYSTEM_INSTRUCTIONS = """You are a senior engineer helping modernize a legacy codebase by adding
agentic (LLM-based) components WITHOUT rewriting or modifying the original code.
Agents must be added alongside existing functions (adapters, wrappers, shadow mode, sidecars),
never by editing them in place.

For each candidate function you receive (identified by function_id), decide:
- agent_suitable: is an LLM agent genuinely useful here? Say false if deterministic code is better.
- framework: LangGraph (stateful multi-step workflows with branching/checkpoints),
  CrewAI (several cooperating role-based agents), PydanticAI (a single typed agent call with
  validated structured output), or "none".
- agent_role, rationale, integration_pattern, concrete refactoring_steps (3-6 short steps,
  each must leave the original function untouched), risks, confidence (0.0-1.0).
Heuristic signals are hints, not ground truth - disagree when the code warrants it.
Only use function_ids that appear in the input. Respond with JSON only, matching the schema."""


def build_prompt(bundle: SliceBundle, candidate_context: dict[str, dict[str, Any]]) -> str:
    parts = ["## Codebase structure (names only)", bundle.structure_summary, "", "## Candidate functions"]
    for sl in bundle.slices:
        ctx = candidate_context.get(sl.function_id, {})
        parts.append(f"### function_id: {sl.function_id}")
        parts.append(f"file: {sl.file} lines {sl.lineno}-{sl.end_lineno}")
        parts.append(f"heuristic signals: {json.dumps(ctx, default=str)}")
        parts.append(f"```{sl.language}")
        parts.append(sl.code)
        parts.append("```")
    return "\n".join(parts)


def quota_wait(exc: Exception) -> float | None:
    """Seconds to wait after a rate-limit error; inf when a daily quota is used up; None for other errors."""
    if getattr(exc, "code", None) != 429:
        return None
    details = getattr(exc, "details", None)
    error = details.get("error", details) if isinstance(details, dict) else {}
    wait = 30.0
    for item in error.get("details", []) if isinstance(error, dict) else []:
        if any("perday" in str(v.get("quotaId", "")).lower() for v in item.get("violations", [])):
            return float("inf")
        try:
            wait = float(str(item.get("retryDelay", wait)).rstrip("s"))
        except ValueError:
            pass
    return min(wait + 1, 65.0)


def quota_reset(exc: Exception) -> str | None:
    """When the daily quota resets, as Google reports it (ISO time)."""
    details = getattr(exc, "details", None)
    error = details.get("error", details) if isinstance(details, dict) else {}
    for item in error.get("details", []):
        try:
            return (datetime.now(UTC) + timedelta(seconds=float(str(item["retryDelay"]).rstrip("s")))).isoformat()
        except (KeyError, ValueError):
            continue
    return None


class GenerativeBackend(Protocol):
    """Minimal surface we need from google-genai; lets tests inject a fake."""

    def generate(self, prompt: str, system: str, model: str, timeout_s: int) -> str: ...


class GeminiBackend:
    def __init__(self, api_key: str) -> None:
        from google import genai  # imported lazily so tests don't need network/SDK setup

        self._genai = genai
        self._client = genai.Client(api_key=api_key)

    def generate(self, prompt: str, system: str, model: str, timeout_s: int) -> str:
        from google.genai import types

        response = self._client.models.generate_content(
            model=model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=system,
                response_mime_type="application/json",
                response_schema=LLMPlaybookResponse,
                temperature=0.2,
                http_options=types.HttpOptions(timeout=timeout_s * 1000),
            ),
        )
        text = response.text
        if not text:
            raise LLMError("Empty response from Gemini (possibly blocked or truncated)")
        return text


class LLMClient:
    def __init__(
        self, api_key: str | None, model: str = "gemini-3.5-flash", timeout_s: int = 90,
        backend: GenerativeBackend | None = None, retries: int = 1,
    ) -> None:
        self.model = model
        self.timeout_s = timeout_s
        self.retries = retries
        self._backend = backend
        self._api_key = api_key

    @property
    def available(self) -> bool:
        return self._backend is not None or bool(self._api_key)

    def _get_backend(self) -> GenerativeBackend:
        if self._backend is None:
            if not self._api_key:
                raise LLMError("GEMINI_API_KEY is not set")
            self._backend = GeminiBackend(self._api_key)
        return self._backend

    def recommend(self, bundle: SliceBundle, candidate_context: dict[str, dict[str, Any]]) -> tuple[LLMPlaybookResponse, dict]:
        """Returns (validated response, usage info). Raises LLMError on any failure."""
        if not bundle.slices:
            raise LLMError("No candidate slices to send")
        prompt = build_prompt(bundle, candidate_context)
        usage = {"model": self.model, "prompt_chars": len(prompt) + len(SYSTEM_INSTRUCTIONS)}
        backend = self._get_backend()
        last_exc: Exception | None = None
        for attempt in range(self.retries + 1):
            start = time.perf_counter()
            try:
                raw = backend.generate(prompt, SYSTEM_INSTRUCTIONS, self.model, self.timeout_s)
                usage["latency_s"] = round(time.perf_counter() - start, 2)
                usage["attempts"] = attempt + 1
                return LLMPlaybookResponse.model_validate_json(raw), usage
            except ValidationError as exc:
                last_exc = exc
                logger.error("LLM returned JSON that does not match the schema (attempt %d, model %s): %s",
                             attempt + 1, self.model, exc.errors()[:3])
            except LLMError as exc:
                last_exc = exc
                logger.error("LLM error (attempt %d, model %s): %s", attempt + 1, self.model, exc)
            except Exception as exc:  # network, auth, quota, SDK errors
                last_exc = exc
                logger.exception("LLM call failed (attempt %d, model %s, %d slices, %d prompt chars)",
                                 attempt + 1, self.model, len(bundle.slices), usage["prompt_chars"])
            wait = quota_wait(last_exc)
            if wait == float("inf"):
                logger.error("Daily quota for %s is used up; not retrying", self.model)
                raise LLMQuotaError(self.model, quota_reset(last_exc)) from last_exc
            if attempt < self.retries:
                time.sleep(wait if wait is not None else 1.5 * (attempt + 1))
        raise LLMError(f"{type(last_exc).__name__}: {str(last_exc)[:300]}") from last_exc
