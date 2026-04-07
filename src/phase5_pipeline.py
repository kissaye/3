"""
Phase 5 pipeline: batch process files under uploads_dir and append to multimodal_evidence.csv.
File naming rule: files placed under data/uploads/<expense_id>/...
"""
from __future__ import annotations

import glob
import os

from multimodal_uploader import append_evidence
from db import connect, replace_table
from utils import ensure_dir, load_config, read_csv_robust


def run_phase5() -> None:
    config = load_config("configs/app_config.yaml")
    data_dir = config["output"]["data_dir"]
    uploads_dir = config["output"].get("uploads_dir", "data/uploads")
    ensure_dir(uploads_dir)

    total = 0
    # Each subfolder is an expense_id
    for expense_id in os.listdir(uploads_dir):
        exp_path = os.path.join(uploads_dir, expense_id)
        if not os.path.isdir(exp_path):
            continue
        files = glob.glob(os.path.join(exp_path, "*"))
        if not files:
            continue
        total += append_evidence(expense_id, files, evidence_csv=f"{data_dir}/multimodal_evidence.csv")

    # Sync to DB
    mm_path = f"{data_dir}/multimodal_evidence.csv"
    if os.path.exists(mm_path):
        mm_df = read_csv_robust(mm_path)
        conn = connect(config.get("storage", {}).get("sqlite_path", "data/app.db"))
        replace_table(conn, "multimodal_evidence", mm_df)
        conn.commit()
        conn.close()

    print(f"Phase 5 complete. Added {total} evidence rows.")


if __name__ == "__main__":
    run_phase5()
