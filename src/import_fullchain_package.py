"""
Import the generated full-chain package into SQLite demo DB.

Default package:
  data/fullchain_package_v2
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from db import connect, init_db, replace_table
from utils import load_config


IMPORT_ORDER = [
    "projects",
    "budget_total",
    "budget_item",
    "expense_detail",
    "voucher",
    "multimodal_evidence",
    "evidence_structured",
    "audit_hash",
    "audit_chain_event",
    "project_approval_note",
    "rule_hit_log",
    "ai_analysis",
    "execution_rate",
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--package-dir", default="data/fullchain_package_v2")
    ap.add_argument("--config", default="configs/app_config.yaml")
    args = ap.parse_args()

    package_dir = Path(args.package_dir)
    if not package_dir.exists():
        raise FileNotFoundError(f"package dir not found: {package_dir}")

    cfg = load_config(args.config)
    db_path = cfg.get("storage", {}).get("sqlite_path", "data/app.db")
    db = Path(db_path)
    if not db.is_absolute():
        db = Path(__file__).resolve().parents[1] / db

    init_db(str(db))
    conn = connect(str(db))

    for table in IMPORT_ORDER:
        fp = package_dir / f"{table}.csv"
        if not fp.exists():
            raise FileNotFoundError(f"missing required table csv: {fp}")
        df = pd.read_csv(fp, encoding="utf-8-sig").fillna("")
        replace_table(conn, table, df)
        print(f"imported {table}: {len(df)}")

    conn.commit()
    conn.close()
    print(f"done. db={db}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

