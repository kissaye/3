"""
Digital twin layer: build time-based finance snapshots.
"""
from __future__ import annotations

from datetime import datetime
from typing import Dict

import pandas as pd


def build_finance_snapshots(
    projects: pd.DataFrame,
    budget_total: pd.DataFrame,
    expense_detail: pd.DataFrame,
    config: Dict,
) -> pd.DataFrame:
    if projects.empty or budget_total.empty or expense_detail.empty:
        return pd.DataFrame(
            columns=[
                "snapshot_id",
                "project_id",
                "period_start",
                "period_end",
                "budget_total",
                "expense_total",
                "execution_rate",
                "risk_state",
                "notes",
            ]
        )

    expense_detail = expense_detail.copy()
    expense_detail["expense_date"] = pd.to_datetime(expense_detail["expense_date"], errors="coerce")
    expense_detail = expense_detail.dropna(subset=["expense_date"])
    expense_detail["period"] = expense_detail["expense_date"].dt.to_period("M")

    budget_map = budget_total.groupby("project_id")["approved_budget_total"].sum().to_dict()
    monthly = expense_detail.groupby(["project_id", "period"])["amount"].sum().reset_index()

    normal_min, normal_max = config["execution_rate"]["normal_range"]["overall"]
    warning_min, warning_max = config["execution_rate"]["warning_range"]["overall"]

    rows = []
    now_tag = datetime.now().strftime("%Y%m%d%H%M%S")
    for idx, row in monthly.iterrows():
        project_id = row["project_id"]
        period = row["period"]
        expense_total = float(row["amount"])
        budget_total_val = float(budget_map.get(project_id, 0))
        execution_rate = expense_total / budget_total_val if budget_total_val > 0 else 0.0

        if warning_min <= execution_rate <= warning_max:
            risk_state = "normal" if normal_min <= execution_rate <= normal_max else "warning"
        else:
            risk_state = "anomaly"

        period_start = period.start_time.date().isoformat()
        period_end = period.end_time.date().isoformat()

        rows.append(
            {
                "snapshot_id": f"SN{now_tag}{idx:04d}",
                "project_id": project_id,
                "period_start": period_start,
                "period_end": period_end,
                "budget_total": round(budget_total_val, 2),
                "expense_total": round(expense_total, 2),
                "execution_rate": round(execution_rate, 4),
                "risk_state": risk_state,
                "notes": "",
            }
        )

    return pd.DataFrame(rows)
