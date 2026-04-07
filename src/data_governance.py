"""
Data governance: schema rules, profiling, and quality scoring.
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Dict, List

import pandas as pd
import yaml


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def load_governance_rules(path: str = "configs/data_governance.yaml") -> Dict[str, object]:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    except Exception:
        return {}


def _issue(level: str, message: str, column: str | None = None, sample: str | None = None) -> Dict[str, str]:
    payload = {"level": level, "message": message}
    if column:
        payload["column"] = column
    if sample:
        payload["sample"] = sample
    return payload


def profile_table(df: pd.DataFrame) -> Dict[str, object]:
    profile: Dict[str, object] = {
        "rows": int(len(df)),
        "columns": int(len(df.columns)),
        "null_ratio": {},
        "distinct_count": {},
        "numeric_stats": {},
        "date_stats": {},
    }
    if df.empty:
        return profile

    for col in df.columns:
        series = df[col]
        profile["null_ratio"][col] = round(float(series.isna().mean()), 4)
        profile["distinct_count"][col] = int(series.nunique(dropna=True))

        if pd.api.types.is_numeric_dtype(series):
            profile["numeric_stats"][col] = {
                "min": _safe_float(series.min()),
                "max": _safe_float(series.max()),
                "mean": _safe_float(series.mean()),
            }

        if "date" in col:
            parsed = pd.to_datetime(series, errors="coerce")
            if parsed.notna().any():
                profile["date_stats"][col] = {
                    "min": str(parsed.min().date()),
                    "max": str(parsed.max().date()),
                }
    return profile


def _safe_float(val: object, default: float = 0.0) -> float:
    try:
        return float(val)
    except Exception:
        return default


def validate_rules(table_name: str, df: pd.DataFrame, rules: Dict[str, object]) -> List[Dict[str, str]]:
    issues: List[Dict[str, str]] = []
    table_rules = (rules.get("tables") or {}).get(table_name, {})
    if not table_rules:
        return issues

    required = table_rules.get("required", [])
    missing = [c for c in required if c not in df.columns]
    if missing:
        issues.append(_issue("error", f"缺少必填列：{', '.join(missing)}"))

    unique_cols = table_rules.get("unique", [])
    for col in unique_cols:
        if col in df.columns:
            dup = df[df[col].duplicated()]
            if not dup.empty:
                issues.append(_issue("error", f"唯一列存在重复值（{len(dup)}）", column=col))

    enums = table_rules.get("enums", {})
    for col, allowed in enums.items():
        if col in df.columns:
            invalid = df[~df[col].isin(allowed) & df[col].notna()]
            if not invalid.empty:
                sample = str(invalid[col].dropna().unique()[:5])
                issues.append(_issue("warn", f"枚举值不合法（{len(invalid)}）", column=col, sample=sample))

    numeric_ranges = table_rules.get("numeric_ranges", {})
    for col, rng in numeric_ranges.items():
        if col in df.columns:
            series = pd.to_numeric(df[col], errors="coerce")
            min_val = rng.get("min")
            max_val = rng.get("max")
            if min_val is not None and (series < float(min_val)).any():
                issues.append(_issue("warn", f"值低于 {min_val}", column=col))
            if max_val is not None and (series > float(max_val)).any():
                issues.append(_issue("warn", f"值高于 {max_val}", column=col))

    date_cols = table_rules.get("date_columns", [])
    for col in date_cols:
        if col in df.columns:
            parsed = pd.to_datetime(df[col], errors="coerce")
            invalid = parsed.isna() & df[col].notna()
            if invalid.any():
                issues.append(_issue("warn", f"日期格式无效（{invalid.sum()}）", column=col))

    return issues


def quality_score(issues: List[Dict[str, str]], row_count: int) -> float:
    score = 100.0
    for issue in issues:
        if issue.get("level") == "error":
            score -= 20
        else:
            score -= 8
    if row_count == 0:
        score -= 10
    return max(0.0, round(score, 2))


def build_governance_report(table_name: str, df: pd.DataFrame, rules: Dict[str, object]) -> Dict[str, object]:
    profile = profile_table(df)
    issues = validate_rules(table_name, df, rules)
    score = quality_score(issues, int(profile.get("rows", 0)))
    return {
        "table": table_name,
        "row_count": int(profile.get("rows", 0)),
        "quality_score": score,
        "issues": issues,
        "profile": profile,
        "created_at": _now(),
    }


def serialize_json(payload: Dict[str, object]) -> str:
    return json.dumps(payload, ensure_ascii=False)
