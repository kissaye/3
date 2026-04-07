"""
Lightweight ETL for data sensing layer.
Supports CSV sources with incremental sync and quality checks.
"""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime
from typing import Dict, List, Tuple

import pandas as pd

from db import connect, init_db, upsert_table
from data_governance import build_governance_report, load_governance_rules, serialize_json
from quality import run_quality_checks
from utils import ensure_dir, load_config, read_csv_robust


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _hash_df(df: pd.DataFrame) -> str:
    if df.empty:
        return ""
    hashed = pd.util.hash_pandas_object(df, index=True).values
    return hashlib.sha256(hashed.tobytes()).hexdigest()


def _load_csv(path: str) -> pd.DataFrame:
    if not os.path.exists(path):
        return pd.DataFrame()
    return read_csv_robust(path)


def _default_sources(data_dir: str) -> List[Dict[str, str]]:
    return [
        {"name": "projects_csv", "type": "csv", "path": os.path.join(data_dir, "projects.csv"), "table": "projects"},
        {"name": "budget_total_csv", "type": "csv", "path": os.path.join(data_dir, "budget_total.csv"), "table": "budget_total"},
        {"name": "budget_item_csv", "type": "csv", "path": os.path.join(data_dir, "budget_item.csv"), "table": "budget_item"},
        {"name": "expense_detail_csv", "type": "csv", "path": os.path.join(data_dir, "expense_detail.csv"), "table": "expense_detail"},
        {"name": "voucher_csv", "type": "csv", "path": os.path.join(data_dir, "voucher.csv"), "table": "voucher"},
        {"name": "multimodal_csv", "type": "csv", "path": os.path.join(data_dir, "multimodal_evidence.csv"), "table": "multimodal_evidence"},
        {"name": "audit_hash_csv", "type": "csv", "path": os.path.join(data_dir, "audit_hash.csv"), "table": "audit_hash"},
        {"name": "execution_rate_csv", "type": "csv", "path": os.path.join(data_dir, "execution_rate.csv"), "table": "execution_rate"},
    ]


def _read_etl_state(conn, source_name: str) -> Dict[str, object]:
    row = conn.execute(
        "SELECT source_name, last_sync, last_mtime, last_hash, row_count, note FROM etl_state WHERE source_name = ?",
        (source_name,),
    ).fetchone()
    if not row:
        return {}
    return {
        "source_name": row[0],
        "last_sync": row[1],
        "last_mtime": row[2],
        "last_hash": row[3],
        "row_count": row[4],
        "note": row[5],
    }


def _write_etl_state(conn, source_name: str, mtime: float, df_hash: str, row_count: int, note: str = "") -> None:
    conn.execute(
        """
        INSERT OR REPLACE INTO etl_state (source_name, last_sync, last_mtime, last_hash, row_count, note)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (source_name, _now(), mtime, df_hash, row_count, note),
    )


def run_ingestion(
    config_path: str = "configs/app_config.yaml",
    output_report: str = "reports/etl_quality_report.json",
    governance_report: str = "reports/data_governance_report.json",
) -> Dict[str, object]:
    config = load_config(config_path)
    data_dir = config["output"]["data_dir"]
    sources = config.get("ingestion", {}).get("sources") or _default_sources(data_dir)
    rules = load_governance_rules()

    init_db(config.get("storage", {}).get("sqlite_path", "data/app.db"))
    conn = connect(config.get("storage", {}).get("sqlite_path", "data/app.db"))

    reports: List[Dict[str, object]] = []
    gov_reports: List[Dict[str, object]] = []
    for src in sources:
        if src.get("type") != "csv":
            reports.append({"source": src.get("name"), "table": src.get("table"), "skipped": True, "reason": "unsupported source type"})
            continue

        path = src.get("path", "")
        table = src.get("table", "")
        name = src.get("name", path)
        if not path or not table:
            reports.append({"source": name, "table": table, "skipped": True, "reason": "missing path or table"})
            continue

        mtime = os.path.getmtime(path) if os.path.exists(path) else 0.0
        last_state = _read_etl_state(conn, name)
        if last_state and last_state.get("last_mtime") == mtime:
            reports.append({"source": name, "table": table, "skipped": True, "reason": "no changes"})
            continue

        df = _load_csv(path)
        # Reference tables for FK checks
        ref_tables = {}
        for ref in ("projects", "budget_total", "budget_item", "expense_detail"):
            ref_path = os.path.join(data_dir, f"{ref}.csv")
            if os.path.exists(ref_path):
                ref_tables[ref] = _load_csv(ref_path)

        report = run_quality_checks(table, df, ref_tables=ref_tables)
        report["source"] = name
        reports.append(report)

        gov = build_governance_report(table, df, rules)
        gov["source"] = name
        gov_reports.append(gov)
        conn.execute(
            """
            INSERT INTO data_governance
            (profile_id, table_name, source_name, row_count, data_hash, quality_score, issues_json, profile_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"GOV{datetime.now().strftime('%Y%m%d%H%M%S%f')}",
                table,
                name,
                int(gov.get("row_count", 0)),
                _hash_df(df),
                float(gov.get("quality_score", 0)),
                serialize_json({"issues": gov.get("issues", [])}),
                serialize_json(gov.get("profile", {})),
                gov.get("created_at", _now()),
            ),
        )

        if report["passed"]:
            upsert_table(conn, table, df)
            df_hash = _hash_df(df)
            _write_etl_state(conn, name, mtime, df_hash, len(df), note="ok")
        else:
            _write_etl_state(conn, name, mtime, "", len(df), note="quality_failed")

    conn.commit()
    conn.close()

    ensure_dir(os.path.dirname(output_report) or ".")
    with open(output_report, "w", encoding="utf-8") as f:
        json.dump(reports, f, ensure_ascii=False, indent=2)
    with open(governance_report, "w", encoding="utf-8") as f:
        json.dump(gov_reports, f, ensure_ascii=False, indent=2)

    return {"sources": len(sources), "reports": reports, "governance_reports": gov_reports}
