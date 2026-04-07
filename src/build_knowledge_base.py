"""
Build structured governance knowledge base entries from raw policy/rule files.
Supported inputs: .txt, .md, .docx, .pdf(optional), .csv.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import os
import re
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List

import yaml

try:
    from pypdf import PdfReader  # type: ignore
except Exception:
    PdfReader = None


TOKEN_RE = re.compile(r"[A-Za-z0-9_]{2,}|[\u4e00-\u9fff]{2,}")
SPLIT_RE = re.compile(r"\n\s*\n+")

CATEGORY_HINTS = {
    "compliance": ["合规", "个人信息", "隐私", "数据安全", "脱敏", "匿名"],
    "audit_process": ["审计", "通知", "反馈", "整改", "时限", "流程"],
    "budget_control": ["预算", "执行率", "偏离", "超支", "绩效"],
    "infrastructure": ["基建", "工程", "招投标", "验收", "合同"],
    "operations": ["行政", "日常", "报销", "发票", "办公"],
    "evidence": ["凭证", "证据", "多模态", "哈希", "存证", "链路"],
}

APPLIES_HINTS = {
    "infrastructure": ["基建", "工程", "招投标", "验收", "土建"],
    "operations": ["行政", "办公", "后勤", "日常", "报销"],
    "research_competition": ["科研", "竞赛", "大创", "课题", "项目"],
}


def _read_text_file(path: Path) -> str:
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
        try:
            return path.read_text(encoding=enc)
        except Exception:
            continue
    return path.read_text(encoding="utf-8", errors="ignore")


def _read_docx(path: Path) -> str:
    try:
        with zipfile.ZipFile(path, "r") as zf:
            data = zf.read("word/document.xml").decode("utf-8", errors="ignore")
    except Exception:
        return ""
    paragraphs = re.findall(r"<w:t[^>]*>(.*?)</w:t>", data)
    text = "\n".join(paragraphs)
    text = text.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    return text


def _read_pdf(path: Path) -> str:
    if PdfReader is None:
        return ""
    try:
        reader = PdfReader(str(path))
        parts: List[str] = []
        for page in reader.pages:
            parts.append(page.extract_text() or "")
        return "\n".join(parts)
    except Exception:
        return ""


def _chunks_from_text(text: str, min_len: int = 80) -> List[str]:
    raw = (text or "").replace("\r", "")
    if not raw.strip():
        return []

    # Try heading-aware split first.
    heading_parts = re.split(r"\n(?=#|第[一二三四五六七八九十百]+条)", raw)
    if len(heading_parts) > 1:
        chunks = [x.strip() for x in heading_parts if len(x.strip()) >= min_len]
        if chunks:
            return chunks

    # Fallback paragraph merge.
    paras = [x.strip() for x in SPLIT_RE.split(raw) if x.strip()]
    merged: List[str] = []
    buf = ""
    for p in paras:
        if len(buf) < 260:
            buf = f"{buf}\n{p}".strip() if buf else p
        else:
            merged.append(buf)
            buf = p
    if buf:
        merged.append(buf)
    return [x for x in merged if len(x) >= min_len]


def _infer_category(text: str, file_name: str) -> str:
    low = f"{file_name}\n{text}".lower()
    best = "general"
    best_score = 0
    for cat, kws in CATEGORY_HINTS.items():
        score = sum(1 for kw in kws if kw.lower() in low)
        if score > best_score:
            best = cat
            best_score = score
    return best


def _infer_applies(text: str, file_name: str) -> List[str]:
    low = f"{file_name}\n{text}".lower()
    out: List[str] = []
    for profile, kws in APPLIES_HINTS.items():
        if any(kw.lower() in low for kw in kws):
            out.append(profile)
    if not out:
        return ["research_competition", "infrastructure", "operations"]
    return out


def _infer_tags(text: str) -> List[str]:
    tokens = [t for t in TOKEN_RE.findall(text) if len(t) >= 2]
    freq: Dict[str, int] = {}
    for t in tokens:
        freq[t] = freq.get(t, 0) + 1
    top = sorted(freq.items(), key=lambda kv: kv[1], reverse=True)
    tags = [k for k, _ in top[:8]]
    # Keep only meaningful-looking tokens.
    tags = [t for t in tags if not t.isdigit() and len(t) <= 16]
    return tags[:6]


def _mk_id(prefix: str, idx: int) -> str:
    safe = re.sub(r"[^A-Za-z0-9]+", "_", prefix).strip("_").upper() or "KB"
    return f"KB_{safe}_{idx:03d}"


def _hash_content(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8", errors="ignore")).hexdigest()[:16]


def _rows_from_csv(path: Path) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for i, row in enumerate(reader, start=1):
            title = str(row.get("title", "")).strip() or f"{path.stem}-{i}"
            content = str(row.get("content", "")).strip()
            if not content:
                continue
            category = str(row.get("category", "")).strip() or _infer_category(content, path.name)
            source = str(row.get("source", "")).strip() or path.name
            tags = [x.strip() for x in str(row.get("tags", "")).split(",") if x.strip()]
            applies = [x.strip() for x in str(row.get("applies_to", "")).split(",") if x.strip()]
            if not applies:
                applies = _infer_applies(content, path.name)
            if not tags:
                tags = _infer_tags(content)
            rows.append(
                {
                    "title": title,
                    "category": category,
                    "tags": tags,
                    "applies_to": applies,
                    "source": source,
                    "content": content,
                }
            )
    return rows


def _file_to_entries(path: Path) -> List[Dict[str, Any]]:
    ext = path.suffix.lower()
    if ext == ".csv":
        return _rows_from_csv(path)

    if ext in (".txt", ".md"):
        text = _read_text_file(path)
    elif ext == ".docx":
        text = _read_docx(path)
    elif ext == ".pdf":
        text = _read_pdf(path)
    else:
        return []

    chunks = _chunks_from_text(text)
    out: List[Dict[str, Any]] = []
    for i, chunk in enumerate(chunks, start=1):
        lines = [x.strip() for x in chunk.split("\n") if x.strip()]
        title = lines[0][:48] if lines else f"{path.stem}-{i}"
        content = "\n".join(lines)
        if len(content) < 60:
            continue
        out.append(
            {
                "title": title,
                "category": _infer_category(content, path.name),
                "tags": _infer_tags(content),
                "applies_to": _infer_applies(content, path.name),
                "source": path.name,
                "content": content,
            }
        )
    return out


def _load_existing(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception:
        return []
    rows = data.get("entries", []) if isinstance(data, dict) else []
    out = []
    if isinstance(rows, list):
        for row in rows:
            if isinstance(row, dict) and row.get("content") and row.get("title"):
                out.append(dict(row))
    return out


def _iter_files(input_dir: Path) -> Iterable[Path]:
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        if p.suffix.lower() in (".txt", ".md", ".docx", ".pdf", ".csv"):
            yield p


def build_kb(input_dir: Path, output_path: Path, keep_existing: bool = True) -> Dict[str, Any]:
    existing = _load_existing(output_path) if keep_existing else []

    # Start from existing and dedupe by content hash.
    merged: List[Dict[str, Any]] = []
    seen = set()
    for row in existing:
        h = _hash_content(str(row.get("content", "")))
        if h in seen:
            continue
        seen.add(h)
        merged.append(row)

    new_count = 0
    for path in _iter_files(input_dir):
        for row in _file_to_entries(path):
            h = _hash_content(row.get("content", ""))
            if h in seen:
                continue
            seen.add(h)
            new_count += 1
            merged.append(row)

    # Fill id deterministically in current order.
    for i, row in enumerate(merged, start=1):
        if not str(row.get("id", "")).strip():
            row["id"] = _mk_id(str(row.get("source", "kb")), i)

    payload = {
        "version": f"v{datetime.now().strftime('%Y.%m.%d')}",
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "updated_by": "build_knowledge_base.py",
        "entries": merged,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(yaml.safe_dump(payload, allow_unicode=True, sort_keys=False), encoding="utf-8")

    by_cat: Dict[str, int] = {}
    by_profile: Dict[str, int] = {}
    for row in merged:
        cat = str(row.get("category", "general"))
        by_cat[cat] = by_cat.get(cat, 0) + 1
        for p in row.get("applies_to", []) or []:
            key = str(p)
            by_profile[key] = by_profile.get(key, 0) + 1

    return {
        "output": str(output_path),
        "total_entries": len(merged),
        "new_entries": new_count,
        "categories": by_cat,
        "applies_to": by_profile,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Build structured knowledge base YAML from raw files")
    ap.add_argument("--input-dir", default="data/knowledge_raw", help="Directory containing txt/pdf/docx/csv files")
    ap.add_argument("--output", default="configs/knowledge_base.yaml", help="Output YAML path")
    ap.add_argument("--replace", action="store_true", help="Replace existing KB instead of merge")
    args = ap.parse_args()

    input_dir = Path(args.input_dir)
    output = Path(args.output)
    if not input_dir.exists():
        raise SystemExit(f"input directory not found: {input_dir}")

    report = build_kb(input_dir=input_dir, output_path=output, keep_existing=not args.replace)
    print(yaml.safe_dump(report, allow_unicode=True, sort_keys=False))


if __name__ == "__main__":
    main()
