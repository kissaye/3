"""
One-click API diagnosis for LLM endpoints.

- OpenAI-compatible: /v1/chat/completions (NVIDIA NIM / OpenAI / DeepSeek etc.)
- ZhipuAI: official SDK (recommended default for this repo)
"""
from __future__ import annotations

import os

import requests


def explain_status(status: int) -> str:
    if status == 200:
        return "OK: API call succeeded."
    if status == 401:
        return "Unauthorized: API key invalid or expired."
    if status == 403:
        return "Forbidden: key lacks access to this model or endpoint."
    if status == 404:
        return "Not Found: endpoint URL is incorrect."
    if status == 429:
        return "Too Many Requests: rate limit exceeded."
    if 500 <= status < 600:
        return "Server Error: provider service issue. Try later."
    return "Unknown status. Check response body for details."


def main() -> None:
    provider = (os.getenv("AI_PROVIDER", "") or "").strip().lower()
    if provider in ("zhipu", "zhipuai", "glm"):
        api_key = os.getenv("ZHIPU_API_KEY") or os.getenv("AI_API_KEY")
        if not api_key:
            print("[ERROR] Missing Zhipu API key env var.")
            print("Set: ZHIPU_API_KEY (recommended) or AI_API_KEY")
            return
        model = os.getenv("AI_MODEL") or "glm-4.7-flash"
        try:
            from zhipuai import ZhipuAI  # type: ignore

            client = ZhipuAI(api_key=api_key)
            resp = client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": "You are a helpful assistant."},
                    {"role": "user", "content": "Say hello in one short sentence."},
                ],
                temperature=0.2,
                max_tokens=256,
            )
            print("Provider: zhipu")
            print("Model:", model)
            try:
                print("Output:", resp.choices[0].message.content)
            except Exception:
                print("Raw:", resp)
        except Exception as e:
            print("[ERROR]", e)
        return

    api_key = os.getenv("AI_API_KEY") or os.getenv("NVIDIA_API_KEY") or os.getenv("OPENAI_API_KEY")
    if not api_key:
        print("[ERROR] Missing API key env var.")
        print("Set one of: AI_API_KEY / NVIDIA_API_KEY / OPENAI_API_KEY (OpenAI-compatible)")
        print("Example: set NVIDIA_API_KEY=YOUR_KEY")
        print("Or for Zhipu: set AI_PROVIDER=zhipu & set ZHIPU_API_KEY=YOUR_KEY")
        return

    endpoint = os.getenv("AI_API_ENDPOINT") or os.getenv(
        "NVIDIA_API_ENDPOINT",
        "https://integrate.api.nvidia.com/v1/chat/completions",
    )
    model = os.getenv("AI_MODEL") or os.getenv("NVIDIA_MODEL", "meta/llama-4-maverick-17b-128e-instruct")

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": "You are a helpful assistant."},
            {"role": "user", "content": "Say hello in one short sentence."},
        ],
        "temperature": 0.2,
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    try:
        resp = requests.post(endpoint, json=payload, headers=headers, timeout=30)
        print("Endpoint:", endpoint)
        print("Model:", model)
        print("Status:", resp.status_code)
        print("Hint:", explain_status(resp.status_code))
        print("Body (first 1000 chars):", resp.text[:1000])
    except Exception as e:
        print("[ERROR]", e)


if __name__ == "__main__":
    main()
