from __future__ import annotations

"""Simple LLM client with a safe dry-run mode.

- Default path: OpenAI-compatible /v1/chat/completions HTTP endpoints (NVIDIA NIM, OpenAI-compatible vendors).
- Optional path: ZhipuAI official SDK via `zhipuai` (recommended).

This module NEVER stores API keys in files. Use environment variables instead.
"""

import os
from typing import Dict, Optional
from urllib.parse import urlparse

import requests

try:
    # Preferred official dependency (recommended): `pip install zhipuai`
    # ZhipuAI Python SDK API is OpenAI-like: client.chat.completions.create(...)
    from zhipuai import ZhipuAI as _ZhipuClient  # type: ignore
except Exception:  # pragma: no cover
    _ZhipuClient = None

try:
    # Backward-compat: some examples use `from zai import ZhipuAiClient`
    # NOTE: PyPI has unrelated packages named `zai`; this is only a fallback.
    from zai import ZhipuAiClient as _ZhipuClientLegacy  # type: ignore
except Exception:  # pragma: no cover
    _ZhipuClientLegacy = None


class LLMClient:
    def __init__(self, provider: str, api_key_env: str, endpoint: str, model: str, dry_run: bool = True):
        self.provider = provider
        self.api_key_env = api_key_env
        self.endpoint = self._normalize_endpoint(endpoint)
        self.model = model
        self.dry_run = dry_run

    @staticmethod
    def _normalize_endpoint(endpoint: str) -> str:
        ep = str(endpoint or "").strip()
        if not ep:
            return ""
        ep = ep.rstrip("/")
        if ep.endswith("/chat/completions"):
            return ep
        parsed = urlparse(ep)
        path = (parsed.path or "").rstrip("/")
        if path in ("", "/v1"):
            if path == "/v1":
                return ep + "/chat/completions"
            return ep + "/v1/chat/completions"
        return ep

    def _is_zhipu(self) -> bool:
        p = str(self.provider or "").strip().lower()
        return p in ("zhipu", "zhipuai", "glm", "zhipu_glm")

    def _get_api_key(self) -> Optional[str]:
        # Prefer configured env var, then fallback aliases for easier provider switch.
        if self.api_key_env:
            v = os.getenv(self.api_key_env)
            if v:
                return v
        for k in ("AI_API_KEY", "NVIDIA_API_KEY", "OPENAI_API_KEY", "ZHIPU_API_KEY"):
            if k == self.api_key_env:
                continue
            v = os.getenv(k)
            if v:
                return v
        return None

    def _parse_chat_response(self, data: Dict) -> str:
        # Try OpenAI-style response first
        try:
            return data["choices"][0]["message"]["content"]
        except Exception:
            # Fallback to common keys
            return data.get("content") or data.get("result") or str(data)

    def _post_with_proxy_fallback(self, payload: Dict, headers: Dict, timeout: int) -> requests.Response:
        """Try once with env proxies, then retry with trust_env=False if proxy is broken."""
        try:
            resp = requests.post(self.endpoint, json=payload, headers=headers, timeout=timeout)
            resp.raise_for_status()
            return resp
        except requests.exceptions.RequestException as first_error:
            has_proxy_env = any(
                os.getenv(k)
                for k in (
                    "HTTP_PROXY",
                    "HTTPS_PROXY",
                    "ALL_PROXY",
                    "http_proxy",
                    "https_proxy",
                    "all_proxy",
                )
            )
            if not isinstance(first_error, requests.exceptions.ProxyError) and not has_proxy_env:
                raise
            session = requests.Session()
            session.trust_env = False
            resp = session.post(self.endpoint, json=payload, headers=headers, timeout=timeout)
            resp.raise_for_status()
            return resp

    def _zhipu_chat(self, messages: list, timeout: int = 60) -> Dict[str, str]:
        if _ZhipuClient is None and _ZhipuClientLegacy is None:
            return {
                "provider": self.provider,
                "model": self.model,
                "content": "[ERROR] Zhipu client not installed. Install: pip install zhipuai",
            }

        api_key = self._get_api_key()
        if not api_key:
            return {
                "provider": self.provider,
                "model": self.model,
                "content": "[ERROR] Missing API key. Set environment variable: " + (self.api_key_env or "ZHIPU_API_KEY"),
            }

        model = self.model or "glm-4.7-flash"

        thinking_env = str(os.getenv("AI_THINKING", "")).strip().lower()
        thinking = {"type": "enabled"} if thinking_env in ("1", "true", "enabled", "on", "yes") else None

        try:
            max_tokens = int(os.getenv("AI_MAX_TOKENS", "") or 4096)
        except Exception:
            max_tokens = 4096
        try:
            temperature = float(os.getenv("AI_TEMPERATURE", "") or 0.2)
        except Exception:
            temperature = 0.2

        stream_env = str(os.getenv("AI_STREAM", "")).strip().lower()
        stream = stream_env in ("1", "true", "enabled", "on", "yes")

        try:
            ClientCls = _ZhipuClient or _ZhipuClientLegacy
            # Official SDK uses `ZhipuAI(api_key=...)`; legacy example uses `ZhipuAiClient(api_key=...)`.
            client = ClientCls(api_key=api_key)  # type: ignore[misc]
            resp = client.chat.completions.create(
                model=model,
                messages=messages,
                thinking=thinking if thinking else None,
                stream=stream,
                max_tokens=max_tokens,
                temperature=temperature,
            )

            if stream and hasattr(resp, "__iter__"):
                parts: list[str] = []
                for chunk in resp:
                    try:
                        delta = chunk.choices[0].delta
                        reasoning = getattr(delta, "reasoning_content", "") or ""
                        content = getattr(delta, "content", "") or ""
                        if reasoning:
                            parts.append(str(reasoning))
                        if content:
                            parts.append(str(content))
                    except Exception:
                        continue
                return {"provider": self.provider, "model": model, "content": "".join(parts).strip()}

            try:
                return {"provider": self.provider, "model": model, "content": resp.choices[0].message.content}
            except Exception:
                return {"provider": self.provider, "model": model, "content": str(resp)}
        except Exception as e:
            return {"provider": self.provider, "model": model, "content": f"[ERROR] {e}"}

    def generate(self, prompt: str) -> Dict[str, str]:
        # Safe default: do not call external APIs unless dry_run is False
        if self.dry_run:
            return {
                "provider": self.provider,
                "model": self.model,
                "content": "[DRY_RUN] Placeholder response. Configure endpoint/model and disable dry_run to use API.",
            }

        if self._is_zhipu():
            messages = [
                {"role": "system", "content": "你是高校治理审计助手。请始终使用中文回答。"},
                {"role": "user", "content": prompt},
            ]
            return self._zhipu_chat(messages, timeout=60)

        api_key = self._get_api_key()
        if not api_key:
            return {
                "provider": self.provider,
                "model": self.model,
                "content": "[ERROR] Missing API key. Set environment variable: " + self.api_key_env,
            }

        if not self.endpoint:
            return {
                "provider": self.provider,
                "model": self.model,
                "content": "[ERROR] Missing API endpoint. Configure in configs/app_config.yaml",
            }

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": "你是高校治理审计助手。请始终使用中文回答。"},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.2,
        }
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        try:
            resp = self._post_with_proxy_fallback(payload, headers, timeout=30)
            data = resp.json()
            content = self._parse_chat_response(data)
            return {"provider": self.provider, "model": self.model, "content": content}
        except Exception as e:
            return {"provider": self.provider, "model": self.model, "content": f"[ERROR] {e}"}

    def generate_chat(self, messages: list) -> Dict[str, str]:
        # Chat with custom messages (supports multimodal content blocks)
        if self.dry_run:
            return {
                "provider": self.provider,
                "model": self.model,
                "content": "[DRY_RUN] Placeholder response. Configure endpoint/model and disable dry_run to use API.",
            }

        if self._is_zhipu():
            # Zhipu SDK: keep content text-only for compatibility.
            safe_messages = []
            for msg in messages:
                if not isinstance(msg, dict):
                    continue
                role = msg.get("role")
                content = msg.get("content")
                if isinstance(content, list):
                    content = "\n".join(
                        [
                            str(x.get("text", ""))
                            for x in content
                            if isinstance(x, dict) and x.get("type") == "text"
                        ]
                    ).strip()
                safe_messages.append({"role": role, "content": content})
            if not any(m.get("role") == "system" for m in safe_messages):
                safe_messages = [{"role": "system", "content": "你是高校治理审计助手。请始终使用中文回答。"}, *safe_messages]
            return self._zhipu_chat(safe_messages, timeout=90)

        api_key = self._get_api_key()
        if not api_key:
            return {
                "provider": self.provider,
                "model": self.model,
                "content": "[ERROR] Missing API key. Set environment variable: " + self.api_key_env,
            }

        if not self.endpoint:
            return {
                "provider": self.provider,
                "model": self.model,
                "content": "[ERROR] Missing API endpoint. Configure in configs/app_config.yaml",
            }

        if not any(msg.get("role") == "system" for msg in messages if isinstance(msg, dict)):
            messages = [
                {"role": "system", "content": "你是高校治理审计助手。请始终使用中文回答。"},
                *messages,
            ]

        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.2,
        }
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        try:
            resp = self._post_with_proxy_fallback(payload, headers, timeout=60)
            data = resp.json()
            content = self._parse_chat_response(data)
            return {"provider": self.provider, "model": self.model, "content": content}
        except Exception as e:
            return {"provider": self.provider, "model": self.model, "content": f"[ERROR] {e}"}
