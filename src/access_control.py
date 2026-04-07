"""
Role-based access control and action logging.
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Dict

import pandas as pd


ROLE_SCOPES = {
    "dean": "all",
    "auditor": "all",
    "owner": "self",
    "project_lead": "self",
}


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def filter_tables_for_role(tables: Dict[str, pd.DataFrame], role: str, leader_id: str | None = None) -> Dict[str, pd.DataFrame]:
    if ROLE_SCOPES.get(role) == "all":
        return {k: v.copy() for k, v in tables.items()}

    projects = tables.get("projects", pd.DataFrame()).copy()
    if projects.empty or not leader_id:
        return {k: pd.DataFrame(columns=v.columns) for k, v in tables.items()}

    projects = projects[projects["leader_id"] == leader_id]
    project_ids = set(projects["project_id"].tolist())

    budget_total = tables.get("budget_total", pd.DataFrame()).copy()
    budget_total = budget_total[budget_total["project_id"].isin(project_ids)] if not budget_total.empty else budget_total
    budget_ids = set(budget_total["budget_id"].tolist()) if not budget_total.empty else set()

    budget_item = tables.get("budget_item", pd.DataFrame()).copy()
    budget_item = budget_item[budget_item["budget_id"].isin(budget_ids)] if not budget_item.empty else budget_item

    expense_detail = tables.get("expense_detail", pd.DataFrame()).copy()
    expense_detail = expense_detail[expense_detail["project_id"].isin(project_ids)] if not expense_detail.empty else expense_detail
    expense_ids = set(expense_detail["expense_id"].tolist()) if not expense_detail.empty else set()

    execution_rate = tables.get("execution_rate", pd.DataFrame()).copy()
    execution_rate = execution_rate[execution_rate["project_id"].isin(project_ids)] if not execution_rate.empty else execution_rate

    voucher = tables.get("voucher", pd.DataFrame()).copy()
    voucher = voucher[voucher["expense_id"].isin(expense_ids)] if not voucher.empty else voucher

    multimodal = tables.get("multimodal", pd.DataFrame()).copy()
    multimodal = multimodal[multimodal["expense_id"].isin(expense_ids)] if not multimodal.empty else multimodal

    finance_snapshot = tables.get("finance_snapshot", pd.DataFrame()).copy()
    finance_snapshot = finance_snapshot[finance_snapshot["project_id"].isin(project_ids)] if not finance_snapshot.empty else finance_snapshot

    analysis_report = tables.get("analysis_report", pd.DataFrame()).copy()
    analysis_report = analysis_report[analysis_report["project_id"].isin(project_ids)] if not analysis_report.empty else analysis_report

    return {
        **tables,
        "projects": projects,
        "budget_total": budget_total,
        "budget_item": budget_item,
        "expense_detail": expense_detail,
        "execution_rate": execution_rate,
        "voucher": voucher,
        "multimodal": multimodal,
        "finance_snapshot": finance_snapshot,
        "analysis_report": analysis_report,
    }


def build_scope(tables_view: Dict[str, pd.DataFrame]) -> Dict[str, set]:
    def _ids(df: pd.DataFrame, col: str) -> set:
        return set(df[col].tolist()) if not df.empty and col in df.columns else set()

    return {
        "project_ids": _ids(tables_view.get("projects", pd.DataFrame()), "project_id"),
        "budget_ids": _ids(tables_view.get("budget_total", pd.DataFrame()), "budget_id"),
        "expense_ids": _ids(tables_view.get("expense_detail", pd.DataFrame()), "expense_id"),
    }


def filter_df_by_scope(table_name: str, df: pd.DataFrame, scope: Dict[str, set]) -> pd.DataFrame:
    if df.empty:
        return df
    project_ids = scope.get("project_ids", set())
    budget_ids = scope.get("budget_ids", set())
    expense_ids = scope.get("expense_ids", set())

    if table_name in ("projects", "budget_total", "execution_rate", "finance_snapshot", "ai_analysis"):
        return df[df["project_id"].isin(project_ids)] if "project_id" in df.columns else df
    if table_name == "budget_item":
        return df[df["budget_id"].isin(budget_ids)] if "budget_id" in df.columns else df
    if table_name == "expense_detail":
        return df[df["project_id"].isin(project_ids)] if "project_id" in df.columns else df
    if table_name in ("voucher", "multimodal_evidence", "audit_hash"):
        return df[df["expense_id"].isin(expense_ids)] if "expense_id" in df.columns else df
    if table_name == "audit_case":
        return df[df["project_id"].isin(project_ids)] if "project_id" in df.columns else df
    if table_name == "audit_log":
        return df
    return df


def log_action(
    conn,
    actor_role: str,
    action: str,
    target_type: str,
    target_id: str,
    project_id: str = "",
    note: str = "",
    before_snapshot: Dict | None = None,
    after_snapshot: Dict | None = None,
) -> None:
    log_id = f"AL{datetime.now().strftime('%Y%m%d%H%M%S%f')}"
    before_text = json.dumps(before_snapshot, ensure_ascii=False) if before_snapshot else ""
    after_text = json.dumps(after_snapshot, ensure_ascii=False) if after_snapshot else ""
    conn.execute(
        """
        INSERT INTO action_log (log_id, actor_role, action, project_id, target_type, target_id, note, before_snapshot, after_snapshot, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (log_id, actor_role, action, project_id or "", target_type, target_id, note, before_text, after_text, _now()),
    )
