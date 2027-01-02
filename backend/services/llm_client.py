"""
LLM provider client behind LLM_PROVIDER=disabled|gemini|ollama.

TECHNICAL: Uses httpx directly against Google Gemini Flash REST API
(gemini-2.0-flash) or local Ollama (/api/generate) with strict timeout and
output token cap. Never logs API keys. Raises LLMDisabledError (mapped to 503)
when unconfigured or disabled.

Wave: 3 | Gemini Flash default + Ollama local fallback
"""

from __future__ import annotations

import logging
import os

import httpx

logger = logging.getLogger("caissaminds.llm")

DEFAULT_GEMINI_MODEL = "gemini-2.0-flash"
DEFAULT_OLLAMA_MODEL = "llama3.2"


class LLMDisabledError(RuntimeError):
    """Raised when LLM_PROVIDER is disabled or required credentials are missing."""


def get_llm_provider() -> str:
    return (os.getenv("LLM_PROVIDER") or "disabled").strip().lower()


def generate_text(
    prompt: str,
    *,
    system_prompt: str = "",
    max_output_tokens: int = 350,
    timeout_seconds: float = 15.0,
) -> tuple[str, str]:
    """
    Generates a coaching reply using the configured provider.

    Returns:
        (text, provider_label)
    """
    provider = get_llm_provider()
    if provider == "disabled":
        raise LLMDisabledError("AI coaching LLM is disabled (set LLM_PROVIDER=gemini or ollama).")

    if provider == "gemini":
        api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
        if not api_key:
            raise LLMDisabledError("GEMINI_API_KEY is missing (required when LLM_PROVIDER=gemini).")
        model = (os.getenv("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL).strip()
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        body: dict = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"maxOutputTokens": max_output_tokens, "temperature": 0.4},
        }
        if system_prompt:
            body["systemInstruction"] = {"parts": [{"text": system_prompt}]}
        with httpx.Client(timeout=timeout_seconds) as client:
            resp = client.post(url, params={"key": api_key}, json=body)
            resp.raise_for_status()
            data = resp.json()
        candidates = data.get("candidates") or []
        parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
        text = "".join(str(p.get("text", "")) for p in parts).strip()
        if not text:
            raise RuntimeError("Gemini returned an empty response.")
        return text, f"gemini:{model}"

    if provider == "ollama":
        base_url = (os.getenv("OLLAMA_URL") or "http://127.0.0.1:11434").strip().rstrip("/")
        model = (os.getenv("OLLAMA_MODEL") or DEFAULT_OLLAMA_MODEL).strip()
        full_prompt = f"{system_prompt}\n\n{prompt}".strip() if system_prompt else prompt
        payload = {
            "model": model,
            "prompt": full_prompt,
            "stream": False,
            "options": {"num_predict": max_output_tokens, "temperature": 0.4},
        }
        with httpx.Client(timeout=timeout_seconds) as client:
            resp = client.post(f"{base_url}/api/generate", json=payload)
            resp.raise_for_status()
            text = str(resp.json().get("response", "")).strip()
        if not text:
            raise RuntimeError("Ollama returned an empty response.")
        return text, f"ollama:{model}"

    raise LLMDisabledError(f"Unknown LLM_PROVIDER={provider!r} (expected disabled, gemini, or ollama).")
