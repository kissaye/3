"""
Lightweight domain knowledge retrieval for governance Q&A.
No external vector DB dependency; uses keyword scoring for demo-stage RAG.
"""
from __future__ import annotations

import os
import re
import math
from typing import Any, Dict, List

import yaml


TOKEN_RE = re.compile(r"[A-Za-z0-9_]{2,}|[\u4e00-\u9fff]{2,}")
STOPWORDS = {
    "请给出",
    "如何",
    "哪些",
    "以及",
    "需要",
    "可以",
    "我们",
    "项目",
    "系统",
    "风险",
    "规则",
    "流程",
    "建议",
}

DOMAIN_TERMS = [
    "\u9884\u7b97", "\u6267\u884c\u7387", "\u504f\u79bb", "\u8d85\u652f", "\u7ee9\u6548",
    "\u51ed\u8bc1", "\u53d1\u7968", "\u62a5\u9500", "\u5ba1\u6279", "\u6574\u6539",
    "\u5ba1\u8ba1", "\u901a\u77e5", "\u53cd\u9988", "\u65f6\u9650", "\u95ed\u73af",
    "\u591a\u6a21\u6001", "\u8bc1\u636e", "\u4e00\u81f4\u6027", "\u5408\u540c", "\u62db\u6295\u6807",
    "\u9a8c\u6536", "\u62e8\u4ed8", "\u5408\u89c4", "\u9690\u79c1", "\u8131\u654f", "\u533f\u540d\u5316",
    "budget", "execution", "voucher", "invoice", "audit", "compliance",
]


def _normalize_entry(item: dict, idx: int) -> dict:
    tags = item.get("tags", []) or []
    tags = [str(t).strip() for t in tags if str(t).strip()]
    applies_to = item.get("applies_to", []) or []
    applies_to = [str(t).strip() for t in applies_to if str(t).strip()]
    return {
        "id": str(item.get("id", f"KB_{idx:03d}")).strip() or f"KB_{idx:03d}",
        "title": str(item.get("title", "")).strip(),
        "category": str(item.get("category", "")).strip(),
        "tags": tags,
        "applies_to": applies_to,
        "source": str(item.get("source", "")).strip(),
        "content": str(item.get("content", "")).strip(),
    }


def _extract_tokens(text: str) -> List[str]:
    if not text:
        return []

    raw = str(text)
    low = raw.lower()
    bag: list[str] = []

    # Keep english/number tokens.
    for tok in TOKEN_RE.findall(raw):
        t = tok.strip().lower()
        if not t or t in STOPWORDS:
            continue
        # very long pure-CJK segment (often a whole sentence) is not useful as a token.
        if re.fullmatch(r"[\u4e00-\u9fff]{5,}", t):
            continue
        bag.append(t)

    # Domain keyword extraction for Chinese/English governance terms.
    for term in DOMAIN_TERMS:
        if term and term in low:
            bag.append(term.lower())

    # Lightweight fallback bigrams on Chinese segments to improve recall.
    for seg in re.findall(r"[\u4e00-\u9fff]{2,}", raw):
        if len(seg) <= 4:
            bag.append(seg.lower())
            continue
        for i in range(len(seg) - 1):
            gram = seg[i : i + 2]
            if len(gram) == 2:
                bag.append(gram.lower())

    # De-duplicate while preserving order, and cap size.
    out: list[str] = []
    seen = set()
    for tok in bag:
        t = str(tok).strip().lower()
        if not t or t in STOPWORDS or t in seen:
            continue
        seen.add(t)
        out.append(t)
        if len(out) >= 80:
            break
    return out


def _tokenize_for_bm25(text: str) -> List[str]:
    """Tokenize with duplicates (for BM25 tf), still lightweight and CJK-friendly."""
    if not text:
        return []

    raw = str(text)
    low = raw.lower()
    bag: list[str] = []

    for tok in TOKEN_RE.findall(raw):
        t = tok.strip().lower()
        if not t or t in STOPWORDS:
            continue
        if re.fullmatch(r"[\u4e00-\u9fff]{6,}", t):
            # long CJK sentence-like chunk is noisy
            continue
        bag.append(t)

    for term in DOMAIN_TERMS:
        if term and term in low:
            bag.append(term.lower())

    # Small CJK bigrams to improve recall (keeps duplicates)
    for seg in re.findall(r"[\u4e00-\u9fff]{2,}", raw):
        seg = seg.strip()
        if not seg:
            continue
        if len(seg) <= 4:
            bag.append(seg.lower())
        else:
            for i in range(len(seg) - 1):
                bag.append(seg[i : i + 2].lower())

    # Cap to avoid extreme payloads.
    return bag[:200]


def load_knowledge_base(config: Dict[str, Any], base_dir: str) -> Dict[str, Any]:
    kb_cfg = config.get("knowledge_base", {}) if isinstance(config, dict) else {}
    if not isinstance(kb_cfg, dict) or not kb_cfg.get("enabled", False):
        return {
            "entries": [],
            "source_path": "",
            "top_k": 3,
            "min_score": 1,
            "bm25_k1": 1.4,
            "bm25_b": 0.75,
            "score_scale": 10.0,
        }

    rel_path = str(kb_cfg.get("source_path", "configs/knowledge_base.yaml")).strip()
    source_path = rel_path if os.path.isabs(rel_path) else os.path.join(base_dir, rel_path)
    top_k = max(1, min(int(kb_cfg.get("top_k", 3)), 8))
    min_score = max(1, int(kb_cfg.get("min_score", 1)))
    if not os.path.exists(source_path):
        return {"entries": [], "source_path": source_path, "top_k": top_k, "min_score": min_score}

    payload = {}
    try:
        with open(source_path, "r", encoding="utf-8") as f:
            payload = yaml.safe_load(f) or {}
    except Exception:
        payload = {}

    rows = payload.get("entries", []) if isinstance(payload, dict) else []
    if not isinstance(rows, list):
        rows = []
    entries = []
    for idx, item in enumerate(rows, start=1):
        if isinstance(item, dict):
            norm = _normalize_entry(item, idx)
            if norm.get("title") and norm.get("content"):
                entries.append(norm)

    return {
        "entries": entries,
        "source_path": source_path,
        "top_k": top_k,
        "min_score": min_score,
        "bm25_k1": float(kb_cfg.get("bm25_k1", 1.4)),
        "bm25_b": float(kb_cfg.get("bm25_b", 0.75)),
        "score_scale": float(kb_cfg.get("score_scale", 10.0)),
    }


def retrieve_knowledge(config: Dict[str, Any], query_text: str, base_dir: str) -> List[dict]:
    kb = load_knowledge_base(config, base_dir=base_dir)
    entries = kb.get("entries", [])
    if not entries:
        return []

    q_tokens = _extract_tokens(query_text)  # dedup for matched_tokens display
    q_terms = _tokenize_for_bm25(query_text)
    if not q_terms:
        return []

    # BM25-lite scoring without external deps. Field boosts improve relevance and explainability.
    k1 = float(kb.get("bm25_k1", 1.4))
    b = float(kb.get("bm25_b", 0.75))
    score_scale = float(kb.get("score_scale", 10.0))

    docs = []
    df: dict[str, int] = {}
    for item in entries:
        title = str(item.get("title", "")).strip()
        content = str(item.get("content", "")).strip()
        tags = " ".join([str(t).strip() for t in (item.get("tags", []) or []) if str(t).strip()])
        applies = " ".join([str(t).strip() for t in (item.get("applies_to", []) or []) if str(t).strip()])

        t_title = _tokenize_for_bm25(title)
        t_tags = _tokenize_for_bm25(tags)
        t_applies = _tokenize_for_bm25(applies)
        t_content = _tokenize_for_bm25(content)

        # Use a simple concatenation; field boosts are applied at scoring time.
        all_terms = [*t_title, *t_tags, *t_applies, *t_content]
        if not all_terms:
            continue

        # document frequency
        for term in set(all_terms):
            df[term] = df.get(term, 0) + 1

        docs.append(
            {
                "item": item,
                "terms": all_terms,
                "terms_title": t_title,
                "terms_tags": t_tags,
                "terms_applies": t_applies,
                "terms_content": t_content,
                "dl": len(all_terms),
            }
        )

    if not docs:
        return []

    N = len(docs)
    avgdl = sum(d.get("dl", 0) for d in docs) / float(N or 1)

    def _idf(term: str) -> float:
        dfi = df.get(term, 0)
        return math.log((N - dfi + 0.5) / (dfi + 0.5) + 1.0)

    def _bm25(terms: list[str], term: str, dl: int) -> float:
        tf = 0
        for t in terms:
            if t == term:
                tf += 1
        if tf <= 0:
            return 0.0
        denom = tf + k1 * (1.0 - b + b * (float(dl) / float(avgdl or 1.0)))
        return _idf(term) * (tf * (k1 + 1.0) / float(denom or 1.0))

    out: list[dict] = []
    for d in docs:
        item = d["item"]
        dl = int(d.get("dl", 0) or 1)

        score = 0.0
        for term in q_terms:
            # Field boosts: title/tags/applies are stronger signals than content.
            score += _bm25(d["terms_title"], term, dl) * 2.4
            score += _bm25(d["terms_tags"], term, dl) * 2.8
            score += _bm25(d["terms_applies"], term, dl) * 2.0
            score += _bm25(d["terms_content"], term, dl) * 1.0

        # Phrase boost (helps "预算执行率/凭证缺失/整改闭环" etc.)
        q_low = str(query_text or "").lower()
        content_low = (str(item.get("title", "")) + "\n" + str(item.get("content", ""))).lower()
        for tok in q_tokens[:12]:
            if tok and len(tok) >= 2 and tok in q_low and tok in content_low:
                score += 0.35

        score *= score_scale

        # Matched token explainability for UI.
        title_low = str(item.get("title", "")).lower()
        content_low2 = str(item.get("content", "")).lower()
        tags_low = [str(t).lower() for t in (item.get("tags", []) or [])]
        applies_low = [str(t).lower() for t in (item.get("applies_to", []) or [])]
        matched: list[str] = []
        matched_fields = {"title": [], "tags": [], "applies_to": [], "content": []}
        for tok in q_tokens:
            hit = False
            if tok in title_low or tok in content_low2:
                hit = True
            if tok in tags_low or tok in applies_low:
                hit = True
            if hit and tok not in matched:
                matched.append(tok)
            if len(matched) >= 24:
                break

        if score >= float(kb.get("min_score", 1)):
            for tok in q_tokens:
                if tok and tok in title_low and tok not in matched_fields["title"]:
                    matched_fields["title"].append(tok)
                if tok and tok in tags_low and tok not in matched_fields["tags"]:
                    matched_fields["tags"].append(tok)
                if tok and tok in applies_low and tok not in matched_fields["applies_to"]:
                    matched_fields["applies_to"].append(tok)
                if tok and tok in content_low2 and tok not in matched_fields["content"]:
                    matched_fields["content"].append(tok)
                if sum(len(v) for v in matched_fields.values()) >= 18:
                    break
            out.append(
                {
                    "id": item.get("id", ""),
                    "title": item.get("title", ""),
                    "category": item.get("category", ""),
                    "source": item.get("source", ""),
                    "content": item.get("content", ""),
                    "tags": item.get("tags", []),
                    "applies_to": item.get("applies_to", []),
                    "score": round(float(score), 2),
                    "matched_tokens": matched,
                    "matched_fields": matched_fields,
                }
            )

    out.sort(key=lambda x: float(x.get("score", 0.0)), reverse=True)
    return out[: int(kb.get("top_k", 3) or 3)]


def format_knowledge_context(hits: List[dict], max_chars: int = 2500) -> str:
    if not hits:
        return ""
    lines: List[str] = []

    def _excerpt(item: dict, limit: int = 320) -> str:
        content = str(item.get("content", "") or "").replace("\r", "").strip()
        if not content:
            return ""
        low = content.lower()
        toks = item.get("matched_tokens", []) or []
        pos = -1
        for t in toks[:8]:
            tt = str(t or "").lower().strip()
            if not tt:
                continue
            p = low.find(tt)
            if p >= 0:
                pos = p
                break
        if pos < 0:
            return content[:limit]
        start = max(0, pos - 90)
        end = min(len(content), pos + 200)
        seg = content[start:end]
        if start > 0:
            seg = "..." + seg
        if end < len(content):
            seg = seg + "..."
        return seg[:limit]

    for idx, item in enumerate(hits, start=1):
        lines.append(
            f"[KB{idx}] {item.get('id', '')} | {item.get('title', '')} | 来源: {item.get('source', '')}"
        )
        lines.append(f"摘录: {_excerpt(item)}")
    text = "\n".join(lines)
    return text[:max_chars]
