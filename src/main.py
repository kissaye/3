"""Entry point for Phase 1-3."""
from __future__ import annotations

import argparse
import os

from generate_sample_data import main as run_phase1
from etl import run_ingestion
from phase2_pipeline import run_phase2
from phase3_pipeline import run_phase3
from phase4_pipeline import run_phase4
from phase5_pipeline import run_phase5
from utils import load_config
from db import load_csvs_to_db


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Campus governance demo pipeline")
    parser.add_argument(
        "--phase",
        choices=["1", "2", "3", "4", "5", "etl", "all"],
        default="all",
        help="Run phase 1 (data), phase 2 (graph), phase 3 (rule engine), phase 4 (twin/analysis), phase 5 (multimodal), etl, or all",
    )
    parser.add_argument(
        "--clean",
        action="store_true",
        help="Delete generated CSVs and SQLite DB before running",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    config = load_config("configs/app_config.yaml")
    data_dir = config["output"]["data_dir"]
    db_path = config.get("storage", {}).get("sqlite_path", "data/app.db")

    if args.clean:
        # Clean generated files
        for fname in [
            "projects.csv",
            "budget_total.csv",
            "budget_item.csv",
            "expense_detail.csv",
            "voucher.csv",
            "multimodal_evidence.csv",
            "audit_hash.csv",
            "execution_rate.csv",
        ]:
            path = f"{data_dir}/{fname}"
            if os.path.exists(path):
                os.remove(path)
        if os.path.exists(db_path):
            os.remove(db_path)

    if args.phase in ("1", "all"):
        run_phase1()

    if args.phase in ("2", "all"):
        run_phase2(data_dir, "reports/project_graph.html")

    if args.phase in ("3", "all"):
        run_phase3("reports")

    if args.phase in ("4", "all"):
        run_phase4(data_dir, db_path, "reports")

    if args.phase in ("5", "all"):
        run_phase5()

    if args.phase in ("etl", "all"):
        run_ingestion("configs/app_config.yaml", output_report="reports/etl_quality_report.json")

    # Load CSV outputs into SQLite for product-prototype mode
    if args.phase != "etl":
        load_csvs_to_db(db_path, data_dir)


if __name__ == "__main__":
    main()
