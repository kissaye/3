"""
Rule engine for governance auditing.
AI output is enhanced with lightweight RAG and still has transparent fallback.
"""
from __future__ import annotations

import json
import os
import re
from typing import Dict, Optional

from knowledge_base import format_knowledge_context, retrieve_knowledge
from llm_client import LLMClient


BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _normalize_list(value) -> list[str]:
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


def _extract_json(text: str) -> dict:
    raw = str(text or "").strip()
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except Exception:
        pass

    # Try fenced block
    block = re.search(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", raw, flags=re.IGNORECASE)
    if block:
        try:
            data = json.loads(block.group(1))
            return data if isinstance(data, dict) else {}
        except Exception:
            pass

    # Try first object-like block
    obj = re.search(r"(\{[\s\S]*\})", raw)
    if obj:
        try:
            data = json.loads(obj.group(1))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}
    return {}


def build_prompt(
    question: str,
    context: Optional[str] = None,
    workflow_hint: Optional[str] = None,
    kb_context: Optional[str] = None,
) -> str:
    base = (
        "你是高校财务治理规则助手。"
        "请基于给定的项目上下文、流程模板和知识库引用，输出结构化审计建议。"
        "要求："
        "1) 输出必须是JSON对象；"
        "2) 字段至少包含：problem, steps, risk_points, evidence, suggestion, summary, references；"
        "3) 额外字段必须包含：missing_materials, assumptions；"
        "4) steps/risk_points/evidence/missing_materials/assumptions 必须是字符串数组；"
        "5) references 必须是知识库条目ID列表（从“知识库引用”段落中的条目ID选择），禁止编造不存在的ID；"
        "6) 若知识库未覆盖，请将 references 置空数组，并在 summary 里说明“未命中知识库，基于通用治理经验”。"
        f"\n问题: {question}"
    )
    if context:
        base += f"\n项目与证据上下文:\n{context}"
    if workflow_hint:
        base += f"\n流程模板上下文:\n{workflow_hint}"
    if kb_context:
        base += f"\n知识库引用:\n{kb_context}"
    return base



def _confidence_level(score: float) -> str:
    if score >= 80:
        return "high"
    if score >= 60:
        return "medium"
    return "low"


def _attach_confidence(output: Dict[str, object], kb_hits: list[dict]) -> Dict[str, object]:
    steps_n = len(_normalize_list(output.get("steps")))
    risk_n = len(_normalize_list(output.get("risk_points")))
    evidence_n = len(_normalize_list(output.get("evidence")))

    structure_score = (
        (1.0 if str(output.get("problem", "")).strip() else 0.0)
        + (1.0 if str(output.get("summary", "")).strip() else 0.0)
        + (1.0 if str(output.get("suggestion", "")).strip() else 0.0)
    ) / 3.0
    action_score = min(1.0, steps_n / 6.0)
    evidence_score = min(1.0, (risk_n + evidence_n) / 8.0)
    knowledge_score = min(1.0, len(kb_hits) / 3.0)

    total = (
        structure_score * 0.20
        + action_score * 0.30
        + evidence_score * 0.25
        + knowledge_score * 0.25
    ) * 100
    score = round(total, 1)

    output["rule_confidence_score"] = score
    output["rule_confidence_level"] = _confidence_level(score)
    output["rule_confidence_detail"] = {
        "structure": round(structure_score * 100, 1),
        "actions": round(action_score * 100, 1),
        "evidence": round(evidence_score * 100, 1),
        "knowledge": round(knowledge_score * 100, 1),
    }
    return output


def template_rules(
    question: str,
    context: Optional[str] = None,
    workflow_hint: Optional[str] = None,
    knowledge_trace: Optional[list[dict]] = None,
) -> Dict[str, object]:
    steps = [
        "识别预算项与支出项",
        "核对凭证完整性",
        "比对执行率阈值",
        "关联多模态证据",
        "给出合规结论",
    ]
    if workflow_hint:
        steps.insert(0, "按项目类型流程模板确认当前应执行的审核阶段")

    references = [str(item.get("id", "")).strip() for item in (knowledge_trace or []) if str(item.get("id", "")).strip()]
    output = {
        "problem": question,
        "steps": steps,
        "risk_points": ["预算超支", "凭证缺失", "审批缺失", "多模态不一致"],
        "evidence": ["预算表", "支出明细", "凭证", "会议/图片/音频说明"],
        "suggestion": "补齐变更审批或调整预算; 标记异常需人工复核",
        "summary": "按预算-凭证-执行率-多模态四步核验，形成审计结论。",
        "references": references,
        "missing_materials": [
            "制度条款/阈值依据（若本校制度差异较大）",
            "发票/合同/验收单原件或可核验的电子凭证",
            "审批流转记录（如预算调整、采购审批）",
        ],
        "assumptions": [
            "在未接入校内财务/票据核验系统前，默认文件哈希留痕可代表“文件未被篡改”但不代表“票据真伪”",
            "多模态证据仅用于辅助核验场景一致性，关键结论以制度与财务数据为准",
        ],
        "context": context or "",
        "workflow_hint": workflow_hint or "",
        "knowledge_trace": knowledge_trace or [],
        "knowledge_explain": "",
    }
    if knowledge_trace:
        ids = [str(x.get("id", "")).strip() for x in knowledge_trace if isinstance(x, dict) and str(x.get("id", "")).strip()]
        output["knowledge_explain"] = f"RAG命中：{', '.join(ids[:3])}" if ids else ""
    return _attach_confidence(output, knowledge_trace or [])


def run_rule_engine(
    question: str,
    config: Dict,
    context: Optional[str] = None,
    workflow_hint: Optional[str] = None,
    knowledge_query: Optional[str] = None,
) -> Dict[str, object]:
    re_cfg = config.get("rule_engine", {})
    query_text = "\n".join(
        [
            str(question or "").strip(),
            str(context or "").strip(),
            str(workflow_hint or "").strip(),
            str(knowledge_query or "").strip(),
        ]
    )
    kb_hits = retrieve_knowledge(config, query_text=query_text, base_dir=BASE_DIR)
    kb_context = format_knowledge_context(kb_hits)

    def _kb_explain(hits: list[dict]) -> str:
        if not hits:
            return ""
        parts = []
        for h in hits[:2]:
            hid = str(h.get("id", "")).strip()
            fields = h.get("matched_fields", {}) if isinstance(h.get("matched_fields"), dict) else {}
            title_t = ", ".join([str(x) for x in (fields.get("title") or [])][:4])
            tag_t = ", ".join([str(x) for x in (fields.get("tags") or [])][:4])
            app_t = ", ".join([str(x) for x in (fields.get("applies_to") or [])][:4])
            cont_t = ", ".join([str(x) for x in (fields.get("content") or [])][:4])
            segs = []
            if title_t or tag_t:
                segs.append(f"标题/标签:{', '.join([t for t in [title_t, tag_t] if t])}")
            if app_t:
                segs.append(f"画像:{app_t}")
            if cont_t and not segs:
                segs.append(f"正文:{cont_t}")
            tok = ", ".join([str(x) for x in (h.get('matched_tokens') or [])][:6])
            if tok:
                segs.append(f"关键词:{tok}")
            reason = "；".join(segs) if segs else "相似度匹配"
            if hid:
                parts.append(f"{hid}({reason})")
        return "RAG命中依据：" + "；".join(parts)

    client = LLMClient(
        provider=re_cfg.get("ai_provider", ""),
        api_key_env=re_cfg.get("api_key_env", "OPENAI_API_KEY"),
        endpoint=re_cfg.get("endpoint", ""),
        model=re_cfg.get("model", ""),
        dry_run=re_cfg.get("dry_run", True),
    )

    if re_cfg.get("enabled", True) and not client.dry_run:
        prompt = build_prompt(question, context, workflow_hint=workflow_hint, kb_context=kb_context)
        result = client.generate(prompt)
        content = str(result.get("content", "") or "")
        parsed = _extract_json(content)

        if parsed:
            output = {
                "problem": str(parsed.get("problem") or question),
                "steps": _normalize_list(parsed.get("steps")),
                "risk_points": _normalize_list(parsed.get("risk_points")),
                "evidence": _normalize_list(parsed.get("evidence")),
                "suggestion": str(parsed.get("suggestion") or "").strip(),
                "summary": str(parsed.get("summary") or "").strip(),
                "references": _normalize_list(parsed.get("references")),
                "missing_materials": _normalize_list(parsed.get("missing_materials")),
                "assumptions": _normalize_list(parsed.get("assumptions")),
                "context": context or "",
                "workflow_hint": workflow_hint or "",
                "knowledge_trace": kb_hits,
                "knowledge_used": bool(kb_hits),
                "knowledge_explain": _kb_explain(kb_hits),
                "raw_model_output": content[:6000],
            }
            return _attach_confidence(output, kb_hits)

        fallback = {
            "problem": question,
            "steps": [content] if content else ["模型未返回可解析内容，请人工复核"],
            "risk_points": ["(由模型输出)"],
            "evidence": ["(由模型输出)"],
            "suggestion": "(由模型输出)",
            "summary": "(由模型输出)",
            "references": [item.get("id", "") for item in kb_hits if item.get("id")],
            "missing_materials": ["(由模型输出，未解析)"],
            "assumptions": ["(由模型输出，未解析)"],
            "context": context or "",
            "workflow_hint": workflow_hint or "",
            "knowledge_trace": kb_hits,
            "knowledge_used": bool(kb_hits),
            "knowledge_explain": _kb_explain(kb_hits),
            "raw_model_output": content[:6000],
        }
        return _attach_confidence(fallback, kb_hits)

    out = template_rules(question, context, workflow_hint=workflow_hint, knowledge_trace=kb_hits)
    if isinstance(out, dict) and kb_hits:
        out["knowledge_used"] = bool(kb_hits)
        out["knowledge_explain"] = _kb_explain(kb_hits)
    return out
