"""Configurable LLM & Embedding client (Gemini and OpenAI-compatible) with retries, timeouts, and structured JSON output."""

import asyncio
import json
import logging
import re
from typing import Any, Dict, List, Optional

import httpx

from app.config import get_settings
from app.utils.prompts import SYSTEM_GUARDRAILS

logger = logging.getLogger(__name__)


class LLMNotConfiguredError(RuntimeError):
    """Raised when no LLM API key is configured."""


class LLMCallError(RuntimeError):
    """Raised when an upstream LLM API call fails after retries."""


def _extract_json_object(raw_text: str) -> Dict[str, Any]:
    text = (raw_text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        try:
            parsed = json.loads(text[start : end + 1])
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass
    raise LLMCallError("Model did not return a valid JSON object.")


class LLMService:
    """Async LLM and embedding service supporting Gemini and OpenAI-compatible endpoints."""

    def __init__(
        self,
        provider: Optional[str] = None,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
    ) -> None:
        settings = get_settings()
        self.provider = (provider or settings.llm_provider or "gemini").lower()
        default_model = "openai/gpt-oss-120b" if self.provider == "groq" else (settings.llm_model or "gemini-2.5-flash")
        chosen_model = model or settings.llm_model or default_model
        if self.provider == "groq" and chosen_model.startswith("gemini"):
            chosen_model = "openai/gpt-oss-120b"
        self.model = chosen_model

        if api_key is not None:
            self.api_key = api_key.strip()
        elif self.provider == "groq":
            self.api_key = (settings.llm_api_key or settings.groq_api_key or "").strip()
        else:
            self.api_key = (settings.llm_api_key or "").strip()

        self.base_url = settings.llm_base_url.strip()
        if self.provider == "groq" and not self.base_url:
            self.base_url = "https://api.groq.com/openai/v1"

        self.embedding_provider = (settings.embedding_provider or self.provider).lower()
        self.embedding_model = settings.embedding_model or "text-embedding-004"
        self.embedding_dim = settings.embedding_dim
        self.timeout = float(settings.llm_timeout_seconds)
        self.max_retries = max(1, settings.llm_max_retries)

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    async def generate_json(self, user_prompt: str, system_prompt: str = SYSTEM_GUARDRAILS) -> Dict[str, Any]:
        if not self.is_configured:
            raise LLMNotConfiguredError("LLM API key is not configured.")

        last_exc: Optional[Exception] = None
        for attempt in range(self.max_retries):
            try:
                if self.provider == "gemini":
                    raw = await self._call_gemini_json(system_prompt, user_prompt)
                else:
                    raw = await self._call_openai_json(system_prompt, user_prompt)
                return _extract_json_object(raw)
            except (httpx.TimeoutException, httpx.HTTPStatusError, LLMCallError) as exc:
                last_exc = exc
                status_code = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
                if status_code is not None and status_code not in {429, 500, 502, 503, 504}:
                    raise LLMCallError(f"LLM API error ({status_code}): {exc}") from exc
                wait_s = min(8.0, 1.5 * (2**attempt))
                logger.warning("LLM call retry %d/%d after error: %s", attempt + 1, self.max_retries, type(exc).__name__)
                await asyncio.sleep(wait_s)
            except httpx.HTTPError as exc:
                last_exc = exc
                await asyncio.sleep(1.5 * (2**attempt))

        raise LLMCallError(f"LLM call failed after {self.max_retries} attempts: {last_exc}")

    async def _call_gemini_json(self, system_prompt: str, user_prompt: str) -> str:
        model_name = self.model if self.model.startswith("models/") else f"models/{self.model}"
        url = f"https://generativelanguage.googleapis.com/v1beta/{model_name}:generateContent"
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": 0.1,
                "responseMimeType": "application/json",
            },
        }
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(url, params={"key": self.api_key}, json=payload)
            resp.raise_for_status()
            data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            raise LLMCallError("Gemini returned no candidates.")
        parts = candidates[0].get("content", {}).get("parts", [])
        return "".join(p.get("text", "") for p in parts)

    async def _call_openai_json(self, system_prompt: str, user_prompt: str) -> str:
        base = self.base_url.rstrip("/") if self.base_url else "https://api.openai.com/v1"
        url = f"{base}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
        choices = data.get("choices") or []
        if not choices:
            raise LLMCallError("OpenAI-compatible endpoint returned no choices.")
        return choices[0].get("message", {}).get("content", "")

    async def embed_texts(self, texts: List[str]) -> List[List[float]]:
        """Generate vector embeddings via configured provider."""
        if self.embedding_provider in {"groq", "local", "none"}:
            raise LLMNotConfiguredError("Using local deterministic embeddings when embedding_provider is groq/local.")
        if not self.is_configured:
            raise LLMNotConfiguredError("Embedding API key is not configured.")
        if not texts:
            return []

        if self.embedding_provider == "gemini":
            return await self._embed_gemini(texts)
        return await self._embed_openai(texts)

    async def _embed_gemini(self, texts: List[str]) -> List[List[float]]:
        model_name = (
            self.embedding_model
            if self.embedding_model.startswith("models/")
            else f"models/{self.embedding_model}"
        )
        url = f"https://generativelanguage.googleapis.com/v1beta/{model_name}:batchEmbedContents"
        requests_payload = [
            {
                "model": model_name,
                "content": {"parts": [{"text": t[:6000]}]},
                "outputDimensionality": self.embedding_dim,
            }
            for t in texts
        ]
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(
                url,
                params={"key": self.api_key},
                json={"requests": requests_payload},
            )
            resp.raise_for_status()
            data = resp.json()
        embeddings = data.get("embeddings") or []
        return [e.get("values", []) for e in embeddings]

    async def _embed_openai(self, texts: List[str]) -> List[List[float]]:
        base = self.base_url.rstrip("/") if self.base_url else "https://api.openai.com/v1"
        url = f"{base}/embeddings"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {"model": self.embedding_model, "input": [t[:6000] for t in texts]}
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
        items = sorted(data.get("data", []), key=lambda x: x.get("index", 0))
        return [item.get("embedding", []) for item in items]
