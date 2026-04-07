"""
Import AI-generated project CSV files into the demo schema.

Inputs (default):
  - basic_projects.csv
  - research_projects_detailed.csv

Output tables:
  - projects
  - budget_total
  - budget_item
  - expense_detail

Also clears stale dependent tables to keep data consistent:
  - voucher, multimodal_evidence, evidence_structured, audit_hash
  - audit_case, audit_log, rule_hit_log
  - budget_adjustment_history, project_approval_note
  - ai_analysis, resource_optimization, governance_decision
  - execution_rate, finance_snapshot, action_log, data_governance, etl_state, sync_job_log
"""
from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

import pandas as pd

from db import TABLES, connect, init_db, replace_table


def _now_date() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _safe_str(v: object) -> str:
    return str(v or "").strip()


def _safe_float(v: object, default: float = 0.0) -> float:
    try:
        return float(v)
    except Exception:
        return default


def _date_or_default(v: object, default: str) -> str:
    text = _safe_str(v)
    if not text:
        return default
    try:
        return pd.to_datetime(text, errors="raise").strftime("%Y-%m-%d")
    except Exception:
        return default


def _map_project_type(text: object) -> str:
    s = _safe_str(text)
    if "教学" in s:
        return "teaching"
    if any(k in s for k in ("成果转化", "创新", "创业")):
        return "innovation"
    if any(k in s for k in ("研究", "研发", "开发", "基金", "合作")):
        return "research"
    return "other"


def _map_project_status(text: object, year: int | None = None) -> str:
    s = _safe_str(text)
    if any(k in s for k in ("进行", "在研")):
        return "ongoing"
    if any(k in s for k in ("结题", "完成")):
        return "completed"
    if any(k in s for k in ("暂停", "中止")):
        return "paused"
    if year is not None:
        return "completed" if year < datetime.now().year else "ongoing"
    return "ongoing"


def _build_rows_from_detailed(df: pd.DataFrame) -> tuple[list[dict], list[dict], list[dict], list[dict]]:
    projects: list[dict] = []
    budgets: list[dict] = []
    budget_items: list[dict] = []
    expenses: list[dict] = []
    today = _now_date()

    for _, row in df.iterrows():
        pid = _safe_str(row.get("项目编号"))
        if not pid:
            continue
        pname = _safe_str(row.get("项目名称")) or pid
        ptype = _map_project_type(row.get("项目类型"))
        status = _map_project_status(row.get("项目状态"))
        start = _date_or_default(row.get("开始日期"), today)
        end = _date_or_default(row.get("结束日期"), start)
        leader = _safe_str(row.get("项目负责人")) or "unknown"
        dept = _safe_str(row.get("所属部门")) or "未知院系"
        note = _safe_str(row.get("备注")) or "来源: research_projects_detailed.csv"

        total_budget = max(0.0, _safe_float(row.get("总经费(万元)")) * 10000.0)
        spent = max(0.0, _safe_float(row.get("已支出经费(万元)")) * 10000.0)
        approval_date = start

        bid = f"B_{pid}"
        biid = f"BI_{pid}_manual"
        eid = f"E_{pid}_01"

        projects.append(
            {
                "project_id": pid,
                "project_name": pname,
                "project_type": ptype,
                "dept_id": dept,
                "leader_id": leader,
                "start_date": start,
                "end_date": end,
                "risk_level": "auto",
                "status": status,
                "note": note,
                "risk_score": None,
                "risk_reason": "",
                "ai_summary": "",
            }
        )

        budgets.append(
            {
                "budget_id": bid,
                "project_id": pid,
                "base_budget_total": round(total_budget, 2),
                "adjustment_ratio": 0.0,
                "adjust_budget": 0.0,
                "approved_budget_total": round(total_budget, 2),
                "approval_date": approval_date,
                "adjust_reason": "",
                "adjust_date": "",
            }
        )

        budget_items.append(
            {
                "budget_item_id": biid,
                "budget_id": bid,
                "cost_category": "manual",
                "base_amount": round(total_budget, 2),
                "approved_amount": round(total_budget, 2),
                "calc_formula": "imported_total_budget",
                "data_source": "research_projects_detailed.csv",
            }
        )

        if spent > 0:
            expenses.append(
                {
                    "expense_id": eid,
                    "project_id": pid,
                    "cost_category": "manual",
                    "amount": round(spent, 2),
                    "expense_date": end or start or today,
                    "payee": leader,
                    "pay_method": "manual",
                    "budget_item_id": biid,
                    "status": "valid",
                    "change_doc_id": "",
                }
            )

    return projects, budgets, budget_items, expenses


def _build_rows_from_basic(df: pd.DataFrame, existing_pids: set[str]) -> tuple[list[dict], list[dict], list[dict], list[dict]]:
    projects: list[dict] = []
    budgets: list[dict] = []
    budget_items: list[dict] = []
    expenses: list[dict] = []
    current_year = datetime.now().year

    for idx, row in df.iterrows():
        pid = _safe_str(row.get("项目编号"))
        if not pid or pid in existing_pids:
            continue
        pname = _safe_str(row.get("项目名称")) or pid
        leader = _safe_str(row.get("负责人")) or "unknown"
        year_val = int(_safe_float(row.get("年份"), current_year))
        start = f"{year_val:04d}-01-01"
        end = f"{year_val:04d}-12-31"
        status = _map_project_status("", year=year_val)
        total_budget = max(0.0, _safe_float(row.get("总经费")) * 10000.0)
        # No spending field in this file: synthesize a conservative 35% execution for demo continuity.
        spent = round(total_budget * 0.35, 2)

        bid = f"B_{pid}"
        biid = f"BI_{pid}_manual"
        eid = f"E_{pid}_01"

        projects.append(
            {
                "project_id": pid,
                "project_name": pname,
                "project_type": "research",
                "dept_id": "未知院系",
                "leader_id": leader,
                "start_date": start,
                "end_date": end,
                "risk_level": "auto",
                "status": status,
                "note": "来源: basic_projects.csv",
                "risk_score": None,
                "risk_reason": "",
                "ai_summary": "",
            }
        )
        budgets.append(
            {
                "budget_id": bid,
                "project_id": pid,
                "base_budget_total": round(total_budget, 2),
                "adjustment_ratio": 0.0,
                "adjust_budget": 0.0,
                "approved_budget_total": round(total_budget, 2),
                "approval_date": start,
                "adjust_reason": "",
                "adjust_date": "",
            }
        )
        budget_items.append(
            {
                "budget_item_id": biid,
                "budget_id": bid,
                "cost_category": "manual",
                "base_amount": round(total_budget, 2),
                "approved_amount": round(total_budget, 2),
                "calc_formula": "imported_total_budget",
                "data_source": "basic_projects.csv",
            }
        )
        if spent > 0:
            expenses.append(
                {
                    "expense_id": eid,
                    "project_id": pid,
                    "cost_category": "manual",
                    "amount": spent,
                    "expense_date": end,
                    "payee": leader,
                    "pay_method": "manual",
                    "budget_item_id": biid,
                    "status": "valid",
                    "change_doc_id": "",
                }
            )

    return projects, budgets, budget_items, expenses


def _to_df(table: str, rows: list[dict]) -> pd.DataFrame:
    cols = [name for name, _ in TABLES[table]]
    if not rows:
        return pd.DataFrame(columns=cols)
    df = pd.DataFrame(rows)
    for col in cols:
        if col not in df.columns:
            df[col] = None
    return df[cols]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-dir", default=str(Path(__file__).resolve().parents[1]))
    ap.add_argument("--basic", default="basic_projects.csv")
    ap.add_argument("--detailed", default="research_projects_detailed.csv")
    ap.add_argument("--db", default="data/app.db")
    args = ap.parse_args()

    base = Path(args.base_dir)
    basic_path = base / args.basic
    detailed_path = base / args.detailed
    db_path = base / args.db

    if not basic_path.exists():
        raise FileNotFoundError(f"Missing file: {basic_path}")
    if not detailed_path.exists():
        raise FileNotFoundError(f"Missing file: {detailed_path}")

    basic_df = pd.read_csv(basic_path)
    detailed_df = pd.read_csv(detailed_path)

    p1, b1, bi1, e1 = _build_rows_from_detailed(detailed_df)
    existing = {r["project_id"] for r in p1}
    p2, b2, bi2, e2 = _build_rows_from_basic(basic_df, existing)

    projects_df = _to_df("projects", p1 + p2).drop_duplicates(subset=["project_id"], keep="first")
    budgets_df = _to_df("budget_total", b1 + b2).drop_duplicates(subset=["budget_id"], keep="first")
    budget_items_df = _to_df("budget_item", bi1 + bi2).drop_duplicates(subset=["budget_item_id"], keep="first")
    expenses_df = _to_df("expense_detail", e1 + e2).drop_duplicates(subset=["expense_id"], keep="first")

    init_db(str(db_path))
    conn = connect(str(db_path))
    replace_table(conn, "projects", projects_df)
    replace_table(conn, "budget_total", budgets_df)
    replace_table(conn, "budget_item", budget_items_df)
    replace_table(conn, "expense_detail", expenses_df)

    clear_tables = [
        "voucher",
        "multimodal_evidence",
        "evidence_structured",
        "audit_hash",
        "audit_case",
        "audit_log",
        "rule_hit_log",
        "budget_adjustment_history",
        "project_approval_note",
        "ai_analysis",
        "resource_optimization",
        "governance_decision",
        "execution_rate",
        "finance_snapshot",
        "action_log",
        "data_governance",
        "etl_state",
        "sync_job_log",
    ]
    for table in clear_tables:
        replace_table(conn, table, pd.DataFrame(columns=[name for name, _ in TABLES[table]]))

    conn.commit()
    conn.close()

    print(f"Imported projects={len(projects_df)}, budgets={len(budgets_df)}, budget_items={len(budget_items_df)}, expenses={len(expenses_df)}")
    print(f"Database updated: {db_path}")
    print("Next step: call POST /api/analysis/run to rebuild analysis and CSV exports.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

