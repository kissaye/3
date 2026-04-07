"""
Phase 4 pipeline: digital twin snapshots + analysis report.
"""
from __future__ import annotations

import os

from analytics import build_analysis_report, build_optimization_plan
from digital_twin import build_finance_snapshots
from db import connect, init_db, replace_table
from utils import ensure_dir, load_config, read_csv_robust, save_csv


def _load_csv(path: str) -> pd.DataFrame:
    if not os.path.exists(path):
        return pd.DataFrame()
    return read_csv_robust(path)


def run_phase4(data_dir: str, db_path: str, output_dir: str) -> None:
    config = load_config("configs/app_config.yaml")
    ensure_dir(data_dir)
    ensure_dir(output_dir)

    projects = _load_csv(f"{data_dir}/projects.csv")
    budget_total = _load_csv(f"{data_dir}/budget_total.csv")
    expense_detail = _load_csv(f"{data_dir}/expense_detail.csv")
    execution_rate = _load_csv(f"{data_dir}/execution_rate.csv")
    voucher = _load_csv(f"{data_dir}/voucher.csv")
    multimodal = _load_csv(f"{data_dir}/multimodal_evidence.csv")

    snapshot_df = build_finance_snapshots(projects, budget_total, expense_detail, config)
    analysis_df = build_analysis_report(projects, budget_total, execution_rate, expense_detail, voucher, multimodal, config)
    opt_df = build_optimization_plan(projects, budget_total, analysis_df, config)

    snapshot_path = f"{data_dir}/finance_snapshot.csv"
    analysis_path = f"{data_dir}/analysis_report.csv"
    opt_path = f"{data_dir}/resource_optimization.csv"
    save_csv(snapshot_df, snapshot_path)
    save_csv(analysis_df, analysis_path)
    save_csv(opt_df, opt_path)

    # Ensure schema exists even when DB file was deleted during demo reset.
    init_db(db_path)
    conn = connect(db_path)
    replace_table(conn, "finance_snapshot", snapshot_df)
    replace_table(conn, "ai_analysis", analysis_df)
    replace_table(conn, "resource_optimization", opt_df)
    conn.commit()
    conn.close()

    save_csv(snapshot_df.head(200), f"{output_dir}/finance_snapshot_preview.csv")
    save_csv(analysis_df.head(200), f"{output_dir}/analysis_report_preview.csv")
    save_csv(opt_df.head(200), f"{output_dir}/resource_optimization_preview.csv")


if __name__ == "__main__":
    cfg = load_config("configs/app_config.yaml")
    run_phase4(cfg["output"]["data_dir"], cfg.get("storage", {}).get("sqlite_path", "data/app.db"), "reports")
