"""
Data quality checks for ingestion pipelines.
Produces a lightweight report for auditing.
"""
from __future__ import annotations

from typing import Dict, List, Optional

import pandas as pd

from db import TABLES


def _issue(level: str, message: str, column: str | None = None) -> Dict[str, str]:
    payload = {"level": level, "message": message}
    if column:
        payload["column"] = column
    return payload


def _required_columns(table_name: str) -> List[str]:
    return [name for name, _ in TABLES.get(table_name, [])]


def check_required_columns(table_name: str, df: pd.DataFrame) -> List[Dict[str, str]]:
    required = _required_columns(table_name)
    missing = [c for c in required if c not in df.columns]
    if not missing:
        return []
    return [_issue("error", f"missing required columns: {', '.join(missing)}")]


def check_primary_key_duplicates(table_name: str, df: pd.DataFrame) -> List[Dict[str, str]]:
    if df.empty:
        return []
    pk = _required_columns(table_name)[:1]
    if not pk or pk[0] not in df.columns:
        return []
    dup = df[df[pk[0]].duplicated()]
    if dup.empty:
        return []
    return [_issue("error", f"duplicate primary keys detected: {len(dup)}", column=pk[0])]


def check_null_ratio(df: pd.DataFrame, column: str, max_ratio: float = 0.2) -> List[Dict[str, str]]:
    if df.empty or column not in df.columns:
        return []
    null_ratio = df[column].isna().mean()
    if null_ratio > max_ratio:
        return [_issue("warn", f"high null ratio {null_ratio:.2%} (> {max_ratio:.0%})", column=column)]
    return []


def check_numeric_ranges(df: pd.DataFrame, column: str, min_val: float | None = None, max_val: float | None = None) -> List[Dict[str, str]]:
    if df.empty or column not in df.columns:
        return []
    series = pd.to_numeric(df[column], errors="coerce")
    issues: List[Dict[str, str]] = []
    if min_val is not None:
        bad = series < min_val
        if bad.any():
            issues.append(_issue("warn", f"{bad.sum()} values < {min_val}", column=column))
    if max_val is not None:
        bad = series > max_val
        if bad.any():
            issues.append(_issue("warn", f"{bad.sum()} values > {max_val}", column=column))
    return issues


def check_referential_integrity(
    df: pd.DataFrame,
    column: str,
    ref_df: pd.DataFrame,
    ref_col: str,
    table_name: str,
) -> List[Dict[str, str]]:
    if df.empty or ref_df.empty:
        return []
    if column not in df.columns or ref_col not in ref_df.columns:
        return []
    missing = df[~df[column].isin(ref_df[ref_col])]
    if missing.empty:
        return []
    return [_issue("error", f"{len(missing)} rows fail FK {table_name}.{column} -> {ref_col}", column=column)]


def run_quality_checks(
    table_name: str,
    df: pd.DataFrame,
    ref_tables: Optional[Dict[str, pd.DataFrame]] = None,
) -> Dict[str, object]:
    issues: List[Dict[str, str]] = []
    issues.extend(check_required_columns(table_name, df))
    issues.extend(check_primary_key_duplicates(table_name, df))

    # Basic null checks for key columns
    for col in _required_columns(table_name)[:1]:
        issues.extend(check_null_ratio(df, col, max_ratio=0.0))

    # Numeric range sanity checks
    for col in df.columns:
        if "amount" in col or "budget" in col:
            issues.extend(check_numeric_ranges(df, col, min_val=0))
        if col == "execution_rate":
            issues.extend(check_numeric_ranges(df, col, min_val=0, max_val=2))
        if col == "risk_score":
            issues.extend(check_numeric_ranges(df, col, min_val=0, max_val=100))

    # FK checks (optional, only when ref tables provided)
    if ref_tables:
        if table_name == "budget_total" and "projects" in ref_tables:
            issues.extend(check_referential_integrity(df, "project_id", ref_tables["projects"], "project_id", table_name))
        if table_name == "budget_item" and "budget_total" in ref_tables:
            issues.extend(check_referential_integrity(df, "budget_id", ref_tables["budget_total"], "budget_id", table_name))
        if table_name == "expense_detail" and "projects" in ref_tables:
            issues.extend(check_referential_integrity(df, "project_id", ref_tables["projects"], "project_id", table_name))
        if table_name == "expense_detail" and "budget_item" in ref_tables:
            issues.extend(check_referential_integrity(df, "budget_item_id", ref_tables["budget_item"], "budget_item_id", table_name))
        if table_name == "voucher" and "expense_detail" in ref_tables:
            issues.extend(check_referential_integrity(df, "expense_id", ref_tables["expense_detail"], "expense_id", table_name))
        if table_name == "multimodal_evidence" and "expense_detail" in ref_tables:
            issues.extend(check_referential_integrity(df, "expense_id", ref_tables["expense_detail"], "expense_id", table_name))
        if table_name == "audit_hash" and "expense_detail" in ref_tables:
            issues.extend(check_referential_integrity(df, "expense_id", ref_tables["expense_detail"], "expense_id", table_name))
        if table_name == "execution_rate" and "projects" in ref_tables:
            issues.extend(check_referential_integrity(df, "project_id", ref_tables["projects"], "project_id", table_name))

    passed = not any(i["level"] == "error" for i in issues)
    return {
        "table": table_name,
        "rows": int(len(df)),
        "passed": passed,
        "issues": issues,
    }
