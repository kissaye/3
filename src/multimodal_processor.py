"""
Phase 5: Multimodal processor (local, lightweight).
- Images: read width/height via Pillow
- Audio (wav only): read duration via wave module
No external AI calls are required.
"""
from __future__ import annotations

import base64
import json
import os
import re
import wave
from typing import Dict, Tuple

from PIL import Image

from llm_client import LLMClient
from utils import load_config


def _extract_json(text: str) -> Dict[str, object]:
    if not text:
        return {}
    try:
        return json.loads(text)
    except Exception:
        match = re.search(r"\{.*\}", text, re.S)
        if not match:
            return {}
        try:
            return json.loads(match.group(0))
        except Exception:
            return {}


def _detect_image_mime(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    if ext in [".jpg", ".jpeg"]:
        return "image/jpeg"
    return "image/png"


def _image_ai_extract(path: str) -> Dict[str, object]:
    config = load_config("configs/app_config.yaml")
    cfg = config.get("multimodal_ai", {})
    if not cfg.get("enabled", False):
        return {}

    client = LLMClient(
        provider=cfg.get("ai_provider", ""),
        api_key_env=cfg.get("api_key_env", "OPENAI_API_KEY"),
        endpoint=cfg.get("endpoint", ""),
        model=cfg.get("model", ""),
        dry_run=cfg.get("dry_run", True),
    )
    if client.dry_run:
        return {}

    with open(path, "rb") as f:
        img_b64 = base64.b64encode(f.read()).decode("utf-8")

    mime = _detect_image_mime(path)

    fewshot_text = ""
    try:
        if cfg.get("fewshot_enabled", False):
            import yaml

            rel = str(cfg.get("fewshot_path", "configs/multimodal_fewshot.yaml")).strip()
            fs_path = rel if os.path.isabs(rel) else os.path.join(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")), rel)
            if os.path.exists(fs_path):
                payload = {}
                with open(fs_path, "r", encoding="utf-8") as f:
                    payload = yaml.safe_load(f) or {}
                ex = payload.get("examples", []) if isinstance(payload, dict) else []
                if isinstance(ex, list) and ex:
                    parts = ["以下为少量示例（few-shot），请学习其输出格式："]
                    for i, item in enumerate(ex[:3], start=1):
                        if not isinstance(item, dict):
                            continue
                        hint = str(item.get("user_hint", "")).strip()
                        out = item.get("output_json", {})
                        try:
                            out_text = json.dumps(out, ensure_ascii=False)
                        except Exception:
                            out_text = "{}"
                        if hint:
                            parts.append(f"示例{i} 场景提示: {hint}")
                        parts.append(f"示例{i} 输出: {out_text}")
                    fewshot_text = "\n".join(parts).strip()
    except Exception:
        fewshot_text = ""
    messages = [
        {
            "role": "system",
            "content": (
                "你是高校治理多模态证据分析助手。"
                "你必须输出严格JSON，不要包含代码块，不要输出额外解释。"
                "字段必须包含：scene, people_count, has_invoice, key_objects, summary。"
                "has_invoice 只能是 yes/no/unknown。"
            ),
        },
        {
            "role": "user",
            "content": [
                {
                    "type": "text",
                    "text": (
                        "请根据图片内容输出JSON："
                        "{\"scene\":\"会议/课堂/实验/采购/差旅/施工/票据/其他\","
                        "\"people_count\":0,"
                        "\"has_invoice\":\"yes/no/unknown\","
                        "\"key_objects\":[\"\"],\"summary\":\"\"}。"
                        "如果无法确定某字段，请使用 unknown/空值，并在 summary 说明不确定点。"
                        + (f"\n\n{fewshot_text}" if fewshot_text else "")
                    ),
                },
                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{img_b64}"}},
            ],
        },
    ]
    resp = client.generate_chat(messages).get("content", "")
    return _extract_json(resp)


def _text_ai_summary(text: str) -> Dict[str, object]:
    config = load_config("configs/app_config.yaml")
    cfg = config.get("multimodal_ai", {})
    if not cfg.get("enabled", False):
        return {}
    client = LLMClient(
        provider=cfg.get("ai_provider", ""),
        api_key_env=cfg.get("api_key_env", "OPENAI_API_KEY"),
        endpoint=cfg.get("endpoint", ""),
        model=cfg.get("model", ""),
        dry_run=cfg.get("dry_run", True),
    )
    if client.dry_run:
        return {}
    prompt = (
        "你是高校治理多模态证据分析助手。请输出严格JSON："
        "{\"summary\":\"\",\"keywords\":[\"\"]}。\n"
        f"内容：{text[:2000]}"
    )
    resp = client.generate(prompt).get("content", "")
    return _extract_json(resp)


def extract_image_info(path: str) -> Tuple[str, float]:
    # Return extracted_info string and confidence
    with Image.open(path) as img:
        width, height = img.size
    info: Dict[str, object] = {"image_width": width, "image_height": height}
    ai_info = _image_ai_extract(path)
    if ai_info:
        info.update(ai_info)
    confidence = 0.9 if ai_info else 0.8
    return json.dumps(info, ensure_ascii=False), confidence


def _read_transcript(path: str) -> str:
    base, _ = os.path.splitext(path)
    for ext in (".txt", ".md"):
        t_path = base + ext
        if os.path.exists(t_path):
            try:
                with open(t_path, "r", encoding="utf-8") as f:
                    return f.read().strip()
            except Exception:
                return ""
    return ""


def extract_audio_info(path: str) -> Tuple[str, float]:
    # Only supports WAV without extra dependencies
    with wave.open(path, "rb") as wf:
        frames = wf.getnframes()
        rate = wf.getframerate()
        duration = frames / float(rate) if rate else 0
    info: Dict[str, object] = {"audio_duration_sec": round(duration, 2)}
    transcript = _read_transcript(path)
    if transcript:
        info["transcript_len"] = len(transcript)
        ai_info = _text_ai_summary(transcript)
        if ai_info:
            info.update(ai_info)
    confidence = 0.8 if transcript else 0.7
    return json.dumps(info, ensure_ascii=False), confidence


def extract_evidence(path: str) -> Dict[str, str]:
    # Decide type by extension
    ext = os.path.splitext(path)[1].lower()
    if ext in [".png", ".jpg", ".jpeg"]:
        info, conf = extract_image_info(path)
        return {"evidence_type": "image", "extracted_info": info, "confidence": conf}
    if ext in [".wav"]:
        info, conf = extract_audio_info(path)
        return {"evidence_type": "audio", "extracted_info": info, "confidence": conf}
    if ext in [".txt", ".md"]:
        try:
            with open(path, "r", encoding="utf-8") as f:
                text = f.read().strip()
        except Exception:
            text = ""
        info: Dict[str, object] = {"text_len": len(text)}
        if text:
            ai_info = _text_ai_summary(text)
            if ai_info:
                info.update(ai_info)
        return {"evidence_type": "text", "extracted_info": json.dumps(info, ensure_ascii=False), "confidence": 0.7}

    # Unsupported format placeholder
    return {"evidence_type": "unknown", "extracted_info": "unsupported_format", "confidence": 0.0}


def enrich_with_ai(path: str, extracted_info: str) -> str:
    # Optional AI enrichment based on extracted metadata
    parsed = _extract_json(extracted_info)
    if parsed and isinstance(parsed, dict) and parsed.get("summary"):
        return str(parsed.get("summary"))

    config = load_config("configs/app_config.yaml")
    ai_cfg = config.get("multimodal_ai", {})
    if not ai_cfg.get("enabled", False):
        return ""
    client = LLMClient(
        provider=ai_cfg.get("ai_provider", ""),
        api_key_env=ai_cfg.get("api_key_env", "OPENAI_API_KEY"),
        endpoint=ai_cfg.get("endpoint", ""),
        model=ai_cfg.get("model", ""),
        dry_run=ai_cfg.get("dry_run", True),
    )
    if client.dry_run:
        return ""

    prompt = (
        "你是高校治理的多模态证据分析助手。\n"
        "请根据文件类型与元信息生成简短解释，说明对审计的帮助。\n"
        f"文件: {path}\n"
        f"元信息: {extracted_info}\n"
        "输出: 1-2句中文说明。"
    )
    result = client.generate(prompt)
    return result.get("content", "") or ""


def analyze_invoice_image(path: str) -> Dict[str, str]:
    # Use vision-capable LLM to extract invoice fields and reasonableness
    config = load_config("configs/app_config.yaml")
    cfg = config.get("vision_ai", {})
    client = LLMClient(
        provider=cfg.get("ai_provider", ""),
        api_key_env=cfg.get("api_key_env", "OPENAI_API_KEY"),
        endpoint=cfg.get("endpoint", ""),
        model=cfg.get("model", ""),
        dry_run=cfg.get("dry_run", True),
    )

    if not cfg.get("enabled", False):
        return {"ai_decision": "manual", "ai_reason": "vision_ai disabled", "ai_items": "", "ai_total": ""}
    if client.dry_run:
        return {"ai_decision": "manual", "ai_reason": "vision_ai dry_run", "ai_items": "", "ai_total": "", "ai_raw": ""}

    with open(path, "rb") as f:
        img_b64 = base64.b64encode(f.read()).decode("utf-8")

    mime = _detect_image_mime(path)

    fewshot_text = ""
    try:
        if cfg.get("fewshot_enabled", False):
            import yaml

            rel = str(cfg.get("fewshot_path", "configs/vision_fewshot.yaml")).strip()
            fs_path = rel if os.path.isabs(rel) else os.path.join(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")), rel)
            if os.path.exists(fs_path):
                payload = {}
                with open(fs_path, "r", encoding="utf-8") as f:
                    payload = yaml.safe_load(f) or {}
                ex = payload.get("examples", []) if isinstance(payload, dict) else []
                if isinstance(ex, list) and ex:
                    parts = ["以下为少量示例（few-shot），请学习其输出格式："]
                    for i, item in enumerate(ex[:2], start=1):
                        if not isinstance(item, dict):
                            continue
                        hint = str(item.get("user_hint", "")).strip()
                        out = item.get("output_json", {})
                        try:
                            out_text = json.dumps(out, ensure_ascii=False)
                        except Exception:
                            out_text = "{}"
                        if hint:
                            parts.append(f"示例{i} 场景提示: {hint}")
                        parts.append(f"示例{i} 输出: {out_text}")
                    fewshot_text = "\n".join(parts).strip()
    except Exception:
        fewshot_text = ""

    messages = [
        {
            "role": "system",
            "content": (
                "你是高校财务发票审核助手。"
                "你必须输出严格JSON，不要包含代码块，不要输出额外解释。"
                "字段必须包含：items,total,currency,reasonable,reason。"
                "reasonable 只能是 yes/no/unknown。"
            ),
        },
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "请识别发票并输出JSON："
                 "{\"items\":[{\"name\":\"\",\"qty\":1,\"unit_price\":0}],"
                 "\"total\":0,\"currency\":\"CNY\","
                 "\"reasonable\":\"yes/no/unknown\",\"reason\":\"\"}。"
                 + (f"\n\n{fewshot_text}" if fewshot_text else "")},
                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{img_b64}"}},
            ],
        },
    ]
    resp = client.generate_chat(messages).get("content", "")
    return {"ai_raw": resp}


def parse_invoice_ai(raw: str) -> Dict[str, str]:
    # Best-effort JSON parsing from AI response
    import json
    import re

    if not raw:
        return {"ai_items": "", "ai_total": "", "ai_reasonable": "", "ai_reason": ""}
    try:
        text = str(raw or "").strip()
        try:
            data = json.loads(text)
        except Exception:
            block = re.search(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", text, flags=re.IGNORECASE)
            if block:
                data = json.loads(block.group(1))
            else:
                obj = re.search(r"(\{[\s\S]*\})", text)
                data = json.loads(obj.group(1)) if obj else {}
        items = data.get("items", [])
        items_str = "; ".join([f"{i.get('name','')},{i.get('qty','')},{i.get('unit_price','')}" for i in items])
        return {
            "ai_items": items_str,
            "ai_total": str(data.get("total", "")),
            "ai_reasonable": str(data.get("reasonable", "")),
            "ai_reason": str(data.get("reason", "")),
        }
    except Exception:
        return {"ai_items": "", "ai_total": "", "ai_reasonable": "", "ai_reason": ""}
